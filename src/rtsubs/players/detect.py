"""Find the video file a desktop player has open, and where its picture is."""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

import psutil

from .handles import open_files

log = logging.getLogger(__name__)

#: Executable (lower case) -> the name people know it by.
PLAYERS = {
    "vlc.exe": "VLC",
    "microsoft.media.player.exe": "Media Player",
    "video.ui.exe": "Films & TV",
    "wmplayer.exe": "Windows Media Player",
    "mpc-hc64.exe": "MPC-HC", "mpc-hc.exe": "MPC-HC",
    "mpc-be64.exe": "MPC-BE", "mpc-be.exe": "MPC-BE",
    "mpv.exe": "mpv", "mpvnet.exe": "mpv.net",
    "potplayermini64.exe": "PotPlayer", "potplayermini.exe": "PotPlayer",
    "potplayer64.exe": "PotPlayer", "potplayer.exe": "PotPlayer",
    "kmplayer64.exe": "KMPlayer", "kmplayer.exe": "KMPlayer",
    "gom.exe": "GOM Player", "gom64.exe": "GOM Player",
}
#: Video only: subtitling every song someone plays would be a nuisance.
VIDEO = frozenset(
    ".mp4 .m4v .mkv .webm .avi .mov .wmv .flv .ts .m2ts .mts .mpg .mpeg .3gp .ogv .vob".split()
)

Rect = tuple[int, int, int, int]  # left, top, width, height in physical pixels

_user32 = ctypes.WinDLL("user32")
_dwmapi = ctypes.WinDLL("dwmapi")
_ENUM = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = [_ENUM, wintypes.LPARAM]
_user32.EnumChildWindows.argtypes = [wintypes.HWND, _ENUM, wintypes.LPARAM]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
for _name in ("IsWindow", "IsWindowVisible", "IsIconic"):
    getattr(_user32, _name).argtypes = [wintypes.HWND]
_dwmapi.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
_CLOAKED = 14
_SMALLEST = 160  # pixels; smaller windows are tooltips and controllers


@dataclass(frozen=True)
class PlayerWindow:
    hwnd: int
    pid: int
    exe: str
    title: str

    @property
    def name(self) -> str:
        return PLAYERS.get(self.exe, self.exe)


def _pid(hwnd: int) -> int:
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _text(getter, hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(512)
    getter(hwnd, buffer, 512)
    return buffer.value


def _children(hwnd: int) -> list[int]:
    found: list[int] = []
    _user32.EnumChildWindows(hwnd, _ENUM(lambda h, _: found.append(h) or True), 0)
    return found


def is_shown(hwnd: int) -> bool:
    if not _user32.IsWindow(hwnd) or not _user32.IsWindowVisible(hwnd) or _user32.IsIconic(hwnd):
        return False
    cloaked = wintypes.DWORD()  # on another virtual desktop, or a suspended app
    _dwmapi.DwmGetWindowAttribute(hwnd, _CLOAKED, ctypes.byref(cloaked), 4)
    return not cloaked.value


def client_rect(hwnd: int) -> Rect:
    rect, origin = wintypes.RECT(), wintypes.POINT()
    _user32.GetClientRect(hwnd, ctypes.byref(rect))
    _user32.ClientToScreen(hwnd, ctypes.byref(origin))
    return origin.x, origin.y, rect.right, rect.bottom


def picture_rect(hwnd: int) -> tuple[Rect, bool]:
    """Where the picture is, and whether the controls are drawn over it.

    Classic players put the picture in a window of its own above the controls;
    modern ones draw everything into a single window.
    """
    whole = client_rect(hwnd)
    if _text(_user32.GetClassNameW, hwnd) == "ApplicationFrameWindow":
        return whole, True
    area = whole[2] * whole[3]
    best = None
    for child in _children(hwnd):
        if not _user32.IsWindowVisible(child):
            continue
        r = client_rect(child)
        size = r[2] * r[3]
        if area * 0.4 <= size < area * 0.98 and (best is None or size < best[2] * best[3]):
            best = r
    return (best, False) if best else (whole, True)


def player_windows() -> list[PlayerWindow]:
    """Visible windows of known players, front to back."""
    handles: list[int] = []
    _user32.EnumWindows(_ENUM(lambda h, _: handles.append(h) or True), 0)
    names: dict[int, str] = {}
    found = []
    for hwnd in handles:
        if not is_shown(hwnd):
            continue
        _, _, width, height = client_rect(hwnd)
        if width < _SMALLEST or height < _SMALLEST:
            continue
        pid = _pid(hwnd)
        if _text(_user32.GetClassNameW, hwnd) == "ApplicationFrameWindow":
            # Store apps are hosted by a frame that belongs to Windows.
            pid = next((p for c in _children(hwnd) if (p := _pid(c)) != pid), pid)
        if pid not in names:
            try:
                names[pid] = psutil.Process(pid).name().lower()
            except psutil.Error:
                names[pid] = ""
        if names[pid] in PLAYERS:
            found.append(PlayerWindow(hwnd, pid, names[pid], _text(_user32.GetWindowTextW, hwnd)))
    return found


class Unsure(Exception):
    """The player didn't answer in time about some of its files."""


def open_video(pid: int, title: str = "") -> Path | None:
    """The video file a process has open."""
    try:
        paths, complete = open_files(pid)
    except OSError as exc:
        log.debug("can't list files of %d: %s", pid, exc)
        return None
    videos = [p for p in paths if p.suffix.lower() in VIDEO]
    if not videos:
        if not complete:
            raise Unsure
        return None
    # A player may hold the next file of a playlist too: the title decides.
    named = [p for p in videos if p.stem.lower() in title.lower()]
    return max(named or videos, key=lambda p: p.stat().st_size if p.exists() else 0)
