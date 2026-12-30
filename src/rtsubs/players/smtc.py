"""Where Windows' own media controls say each player is.

Players that show up in the volume flyout (Media Player, Films & TV, mpv,
newer MPC builds) report their position to Windows. This reads it through the
WinRT API with plain ``ctypes``: a handful of read-only calls don't justify a
package of generated bindings.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import time
from ctypes import POINTER, byref, c_double, c_int32, c_int64, c_uint32, c_void_p
from dataclasses import dataclass

log = logging.getLogger(__name__)

_MANAGER = "Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager"
_IID_STATICS = "2050c4ee-11a0-57de-aed7-c97c70338245"
_IID_ASYNC_INFO = "00000036-0000-0000-c000-000000000046"
_PLAYING = 4
#: Between 1601 (WinRT dates) and 1970, in 100 ns ticks.
_EPOCH = 116444736000000000
_TICKS = 10_000_000


@dataclass(frozen=True)
class Timeline:
    app: str          #: the app's id: a package name, or "mpv.exe"
    position: float   #: seconds, at ``at``
    at: float         #: time.monotonic() when the position was true
    duration: float
    playing: bool
    rate: float

    def now(self) -> float:
        if not self.playing:
            return self.position
        moved = (time.monotonic() - self.at) * self.rate
        return min(self.position + moved, self.duration or float("inf"))


class _Com:
    """One COM pointer, released with the object."""

    def __init__(self, pointer: c_void_p) -> None:
        self.p = pointer

    def __bool__(self) -> bool:
        return bool(self.p)

    def call(self, slot: int, *args) -> None:
        table = ctypes.cast(self.p, POINTER(POINTER(c_void_p))).contents
        types = [c_void_p] + [c_uint32 if isinstance(a, int) else c_void_p for a in args]
        method = ctypes.WINFUNCTYPE(c_int32, *types)(table[slot])
        hr = method(self.p, *args)
        if hr < 0:
            raise OSError(f"WinRT call failed (0x{hr & 0xFFFFFFFF:08x})")

    def get(self, slot: int, kind=c_void_p, *args):
        value = kind()
        self.call(slot, *args, byref(value))
        return _Com(value) if kind is c_void_p else value.value

    def query(self, iid: str) -> "_Com":
        return self.get(0, c_void_p, byref(_guid(iid)))

    def __del__(self) -> None:
        if self.p and sys is not None:
            try:
                self.call(2)
            except Exception:  # noqa: BLE001 - interpreter shutdown
                pass


def _guid(text: str):
    import uuid

    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


class MediaControls:
    """Create and use from one thread."""

    def __init__(self) -> None:
        self._rt = ctypes.WinDLL("combase")
        self._rt.WindowsGetStringRawBuffer.restype = ctypes.c_wchar_p
        self._rt.WindowsGetStringRawBuffer.argtypes = [c_void_p, c_void_p]
        self._rt.WindowsDeleteString.argtypes = [c_void_p]
        self._rt.RoInitialize(1)  # multithreaded; harmless if already done
        name = c_void_p()
        self._rt.WindowsCreateString(ctypes.c_wchar_p(_MANAGER), len(_MANAGER), byref(name))
        factory = c_void_p()
        try:
            hr = self._rt.RoGetActivationFactory(name, byref(_guid(_IID_STATICS)), byref(factory))
        finally:
            self._rt.WindowsDeleteString(name)
        if hr < 0:
            raise OSError(f"media controls unavailable (0x{hr & 0xFFFFFFFF:08x})")
        self._manager = self._wait(_Com(factory).get(6))

    @staticmethod
    def _wait(operation: _Com, timeout: float = 5.0) -> _Com:
        info = operation.query(_IID_ASYNC_INFO)
        deadline = time.monotonic() + timeout
        while (status := info.get(7, c_int32)) == 0:
            if time.monotonic() > deadline:
                raise OSError("media controls did not answer")
            time.sleep(0.01)
        if status != 1:
            raise OSError("media controls refused")
        return operation.get(8)

    def _string(self, com: _Com, slot: int) -> str:
        handle = c_void_p()
        com.call(slot, byref(handle))
        try:
            return self._rt.WindowsGetStringRawBuffer(handle, None) or ""
        finally:
            self._rt.WindowsDeleteString(handle)

    def timelines(self) -> list[Timeline]:
        sessions = self._manager.get(7)
        found = []
        for index in range(sessions.get(7, c_uint32)):
            try:
                found.append(self._timeline(sessions.get(6, c_void_p, index)))
            except OSError:  # the player closed in between
                continue
        return found

    def _timeline(self, session: _Com) -> Timeline:
        times = session.get(8)
        info = session.get(9)
        playing = info.get(7, c_int32) == _PLAYING
        rate = info.get(10)
        # The position was true at LastUpdatedTime; players refresh it rarely.
        updated = times.get(11, c_int64) - _EPOCH
        age = max(0.0, time.time() - updated / _TICKS) if updated > 0 else 0.0
        return Timeline(
            app=self._string(session, 6),
            position=times.get(10, c_int64) / _TICKS,
            at=time.monotonic() - age,
            duration=(times.get(7, c_int64) - times.get(6, c_int64)) / _TICKS,
            playing=playing,
            rate=rate.get(6, c_double) if rate else 1.0,
        )
