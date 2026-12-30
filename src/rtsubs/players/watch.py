"""Notice when a desktop player opens a video, and follow it."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import detect
from .detect import PlayerWindow
from .smtc import MediaControls, Timeline

log = logging.getLogger(__name__)

#: Store apps go by a package name instead of their program's name.
_PACKAGES = {"microsoft.media.player.exe": "microsoft.zunemusic", "video.ui.exe": "microsoft.zunevideo"}
LOOK_EVERY = 0.3
#: How often to look again at which file a player has open (at once when its
#: title or the length of what it plays changes).
RECHECK = 5.0
RECHECK_EMPTY = 1.0


@dataclass(frozen=True)
class Playing:
    window: PlayerWindow
    path: Path
    #: What Windows knows about the position; None for players that don't tell.
    timeline: Timeline | None


def timeline_for(window: PlayerWindow, timelines: list[Timeline]) -> Timeline | None:
    name = _PACKAGES.get(window.exe, window.exe.removesuffix(".exe"))
    for timeline in timelines:
        if name in timeline.app.lower() and timeline.duration > 0:
            return timeline
    return None


class PlayerWatcher:
    """Calls ``on_look(Playing | None)`` from its own thread, on every look."""

    def __init__(self, on_look: Callable[[Playing | None], None]) -> None:
        self._on_look = on_look
        self._stop = threading.Event()
        self._files: dict[int, Path] = {}
        self._clues: dict[int, tuple] = {}
        self._checked: dict[int, float] = {}
        threading.Thread(target=self._run, name="rtsubs-players", daemon=True).start()

    def stop(self) -> None:
        self._stop.set()

    def _run(self) -> None:
        try:
            controls = MediaControls()
        except Exception as exc:  # noqa: BLE001 - every player then goes by sound
            log.info("Windows media controls unavailable: %s", exc)
            controls = None
        while not self._stop.wait(LOOK_EVERY):
            try:
                self._on_look(self._look(controls))
            except Exception:  # noqa: BLE001 - keep watching
                log.exception("looking for players failed")

    def _look(self, controls: MediaControls | None) -> Playing | None:
        windows = detect.player_windows()
        timelines = controls.timelines() if controls and windows else []
        # A player can have several windows (VLC's fullscreen one): the largest
        # is the picture. Players stay in front-to-back order.
        players: dict[int, PlayerWindow] = {}
        for window in windows:
            other = players.get(window.pid)
            if other is None or _area(window) > _area(other):
                players[window.pid] = window
        for pid in [p for p in self._files if p not in players]:
            for known in (self._files, self._clues, self._checked):
                known.pop(pid, None)
        for window in players.values():
            timeline = timeline_for(window, timelines)
            self._find_file(window, timeline)
            path = self._files.get(window.pid)
            if path is not None:
                return Playing(window, path, timeline)
        return None

    def _find_file(self, window: PlayerWindow, timeline: Timeline | None) -> None:
        now = time.monotonic()
        pid = window.pid
        clue = (window.title, round(timeline.duration) if timeline else 0)
        wait = RECHECK if pid in self._files else RECHECK_EMPTY
        if clue != self._clues.get(pid) or now - self._checked.get(pid, 0.0) > wait:
            self._clues[pid] = clue
            self._checked[pid] = now
            try:
                path = detect.open_video(pid, window.title)
            except detect.Unsure:  # keep what is known; ask again soon
                self._checked[pid] = now - wait + RECHECK_EMPTY
                return
            if path is None:
                self._files.pop(pid, None)
            else:
                self._files[pid] = path


def _area(window: PlayerWindow) -> int:
    _, _, width, height = detect.client_rect(window.hwnd)
    return width * height
