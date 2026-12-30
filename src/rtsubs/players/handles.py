"""The files one program has open, asked of Windows directly.

``psutil`` can answer this too, but it goes through every handle of every
program on the PC, which takes several seconds; this looks at one program and
takes milliseconds.
"""

from __future__ import annotations

import ctypes
import queue
import threading
from ctypes import wintypes
from pathlib import Path

_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_ntdll = ctypes.WinDLL("ntdll")
_k32.OpenProcess.restype = wintypes.HANDLE
_k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.GetCurrentProcess.restype = wintypes.HANDLE
_k32.DuplicateHandle.argtypes = [wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE,
                                 ctypes.POINTER(wintypes.HANDLE), wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_k32.CloseHandle.argtypes = [wintypes.HANDLE]
_k32.GetFileType.argtypes = [wintypes.HANDLE]
_k32.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
_ntdll.NtQueryInformationProcess.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p,
                                             wintypes.ULONG, ctypes.POINTER(wintypes.ULONG)]
_ntdll.NtQueryInformationProcess.restype = wintypes.ULONG

_DUP_HANDLE, _QUERY_INFORMATION = 0x0040, 0x0400
_SAME_ACCESS = 2
_PROCESS_HANDLES = 51
_TOO_SMALL = 0xC0000004
_ON_DISK = 1
#: A pipe that is being read can make Windows wait forever for an answer. So can
#: a file, briefly, while its program waits for a slow disk.
_STUCK = 0.3
#: How often each (program, handle) got stuck in a row. After this many times
#: it is a pipe, and isn't asked again.
_stuck_before: dict[tuple[int, int], int] = {}
_GIVE_UP = 4


class _Entry(ctypes.Structure):
    _fields_ = [("handle", ctypes.c_void_p), ("handles", ctypes.c_size_t), ("pointers", ctypes.c_size_t),
                ("access", wintypes.ULONG), ("kind", wintypes.ULONG),
                ("attributes", wintypes.ULONG), ("reserved", wintypes.ULONG)]


def _entries(process: int) -> list[_Entry]:
    size = 1 << 16
    needed = wintypes.ULONG()
    while size <= 1 << 26:
        buffer = ctypes.create_string_buffer(size)
        status = _ntdll.NtQueryInformationProcess(process, _PROCESS_HANDLES, buffer, size, ctypes.byref(needed))
        if status == _TOO_SMALL:
            size = max(size * 2, needed.value + 4096)
            continue
        if status:
            break
        count = ctypes.c_size_t.from_buffer(buffer).value
        table = (_Entry * count).from_buffer(buffer, 2 * ctypes.sizeof(ctypes.c_size_t))
        return list(table)
    return []


def _path(process: int, handle: int) -> Path | None:
    mine = wintypes.HANDLE()
    if not _k32.DuplicateHandle(process, handle, _k32.GetCurrentProcess(), ctypes.byref(mine),
                                0, False, _SAME_ACCESS):
        return None
    try:
        if _k32.GetFileType(mine) != _ON_DISK:
            return None
        name = ctypes.create_unicode_buffer(32768)
        if not _k32.GetFinalPathNameByHandleW(mine, name, len(name), 0):
            return None
    finally:
        _k32.CloseHandle(mine)
    path = name.value
    if path.startswith("\\\\?\\UNC\\"):
        path = "\\\\" + path[8:]
    return Path(path.removeprefix("\\\\?\\"))


def open_files(pid: int) -> tuple[set[Path], bool]:
    """Files on disk (or a network share) that a program has open.

    The second value is False if some didn't answer in time, so that a file
    missing from the list may still be open.
    """
    process = _k32.OpenProcess(_DUP_HANDLE | _QUERY_INFORMATION, False, pid)
    if not process:
        raise OSError(ctypes.get_last_error(), f"can't look into program {pid}")
    handles = iter([e.handle for e in _entries(process) if e.handle and _stuck_before.get((pid, e.handle), 0) < _GIVE_UP])
    found: set[Path] = set()
    results: queue.Queue = queue.Queue()

    def work() -> None:
        for handle in handles:
            results.put(("asking", handle))
            path = _path(process, handle)
            results.put(("path", path))
            _stuck_before.pop((pid, handle), None)
        results.put(("done", None))

    # Asking can get stuck on a pipe; then a new thread takes the next handle.
    threading.Thread(target=work, daemon=True).start()
    stuck = 0
    asking = 0
    while True:
        try:
            what, value = results.get(timeout=_STUCK)
        except queue.Empty:
            stuck += 1
            _stuck_before[pid, asking] = _stuck_before.get((pid, asking), 0) + 1
            if stuck > 10:
                break
            threading.Thread(target=work, daemon=True).start()
            continue
        if what == "done":
            break
        if what == "asking":
            asking = value
        elif value is not None:
            found.add(value)
    if not stuck:  # a stuck thread still needs the process handle
        _k32.CloseHandle(process)
    return found, not stuck
