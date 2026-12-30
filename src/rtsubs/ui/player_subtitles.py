"""Subtitles drawn on the video in a desktop player, prepared ahead of playback.

The browser extension's experience for files on disk: open a video in VLC,
Media Player or another player and whole translated sentences appear on it, in
time with it. The player needs no setup and isn't modified; the text is a
click-through window that keeps itself directly above the player's.
"""

from __future__ import annotations

import ctypes
import logging
import time
from bisect import bisect_right
from ctypes import wintypes

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from ..config import AppConfig
from ..players import detect
from ..players.audiosync import AudioClock
from ..players.client import ServiceClient
from ..players.smtc import Timeline
from ..players.watch import PlayerWatcher, Playing
from .overlay import _set_click_through

log = logging.getLogger(__name__)

_BUSY = {"starting", "loading", "working", "downloading"}
_user32 = ctypes.WinDLL("user32")
_user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
_user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
_user32.GetWindow.restype = wintypes.HWND
_GW_HWNDPREV = 3
_SWP_NOACTIVATE = 0x0010
#: Seconds an error stays on the video.
_ERROR_SECONDS = 10
#: Seconds of hearing nothing before saying so.
_DEAF_SECONDS = 12


class VideoText(QWidget):
    """The subtitle, sized and placed like the extension's."""

    def __init__(self) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowTransparentForInput
                         | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.text = ""
        self.notice = ""
        self._controls_inside = False
        self._placed: tuple | None = None

    def showEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        super().showEvent(event)
        _set_click_through(self, True)
        self._placed = None

    def set_content(self, text: str, notice: str) -> None:
        if (text, notice) != (self.text, self.notice):
            self.text, self.notice = text, notice
            self.update()

    def place(self, player: int, rect: detect.Rect, controls_inside: bool) -> None:
        """Cover the picture, directly above the player's window and below
        whatever the viewer puts on top of it."""
        self._controls_inside = controls_inside
        me = int(self.winId())
        above = _user32.GetWindow(player, _GW_HWNDPREV)
        if above == me and self._placed == rect:
            return
        if above == me:
            above = _user32.GetWindow(me, _GW_HWNDPREV)
        _user32.SetWindowPos(me, above, *rect, _SWP_NOACTIVATE)
        self._placed = rect

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt naming)
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        if self.text:
            self._paint_text(painter)
        if self.notice:
            self._paint_notice(painter)
        painter.end()

    def _paint_text(self, painter: QPainter) -> None:
        font = QFont("Segoe UI")
        font.setWeight(QFont.DemiBold)
        font.setPixelSize(max(14, round(self.height() * 0.048)))
        metrics = QFontMetricsF(font)
        lines = self.text.split("\n")
        spacing = metrics.height() * 0.95
        # Players that draw their controls over the picture need more room.
        margin = self.height() * (0.16 if self._controls_inside else 0.07)
        y = self.height() - margin - spacing * (len(lines) - 1) - metrics.descent()
        for line in lines:
            path = QPainterPath()
            path.addText((self.width() - metrics.horizontalAdvance(line)) / 2, y, font, line)
            for width, alpha in ((0.30, 45), (0.20, 90), (0.11, 255)):  # soft edge, then outline
                pen = QPen(QColor(0, 0, 0, alpha), font.pixelSize() * width)
                pen.setJoinStyle(Qt.RoundJoin)
                painter.strokePath(path, pen)
            painter.fillPath(path, QColor("#FFFFFF"))
            y += spacing

    def _paint_notice(self, painter: QPainter) -> None:
        font = QFont("Segoe UI")
        font.setPixelSize(13)
        painter.setFont(font)
        metrics = QFontMetricsF(font)
        room = self.width() * 0.9 - 24
        text = metrics.elidedText(self.notice, Qt.ElideRight, room)
        box = QRectF(self.width() * 0.025, self.height() * 0.03, metrics.horizontalAdvance(text) + 24, 28)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(20, 24, 34, 200))
        painter.drawRoundedRect(box, 14, 14)
        painter.setPen(QColor("#DFE6F3"))
        painter.drawText(box, Qt.AlignCenter, text)


class _ReportedClock:
    """The position of a player that reports it to Windows."""

    sure = True

    def __init__(self, timeline: Timeline) -> None:
        self.timeline = timeline

    def now(self) -> float:
        return self.timeline.now()

    def close(self) -> None:
        pass


class PlayerSubtitles(QObject):
    """Watches the desktop players and keeps subtitles on the one in use."""

    #: (level, message) for the app's log.
    status = Signal(str, str)
    _looked = Signal(object)
    _message = Signal(object)

    def __init__(self, cfg: AppConfig, busy=lambda: False) -> None:
        super().__init__()
        self.cfg = cfg
        self._busy = busy  # live captions are running: leave the screen to them
        self._watcher: PlayerWatcher | None = None
        self._client: ServiceClient | None = None
        self._window = VideoText()
        self._playing: Playing | None = None
        self._clock: AudioClock | _ReportedClock | None = None
        self._cues: list[list] = []
        self._starts: list[float] = []
        self._state: dict = {}
        self._target = ""
        self._state_since = self._deaf_since = 0.0
        self._sent = (0.0, -10.0)
        self._looked.connect(self._on_look, Qt.QueuedConnection)
        self._message.connect(self._on_message, Qt.QueuedConnection)
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)

    # -- lifecycle ---------------------------------------------------------
    def set_enabled(self, enabled: bool) -> None:
        if enabled and self._watcher is None:
            self._watcher = PlayerWatcher(self._looked.emit)
        elif not enabled and self._watcher is not None:
            self.stop()

    def stop(self) -> None:
        if self._watcher is not None:
            self._watcher.stop()
            self._watcher = None
        self._leave()
        if self._client is not None:
            self._client.shutdown()
            self._client = None

    # -- the player --------------------------------------------------------
    def _on_look(self, playing: Playing | None) -> None:
        if self._watcher is None:
            return
        if playing is None or self._busy():
            self._leave()
            return
        if self._playing is None or playing.path != self._playing.path \
                or playing.window.pid != self._playing.window.pid:
            self._leave()
            self._enter(playing)
        self._playing = playing
        if isinstance(self._clock, _ReportedClock) and playing.timeline is not None:
            self._clock.timeline = playing.timeline
        target = self.cfg.translate.target_language
        if target != self._target and self._client is not None:
            self._target = target
            self._client.language(target)

    def _enter(self, playing: Playing) -> None:
        self.status.emit("info", f"Subtitling {playing.path.name} in {playing.window.name}")
        self._playing = playing
        self._state = {"state": "starting", "message": "Preparing subtitles..."}
        self._state_since = self._deaf_since = time.monotonic()
        self._target = self.cfg.translate.target_language
        if self._client is None:
            self._client = ServiceClient(self._message.emit)
        self._client.open(playing.path, self._target)
        self._timer.start()

    def _leave(self) -> None:
        if self._playing is None:
            return
        self._playing = None
        self._timer.stop()
        self._window.hide()
        self._cues, self._starts, self._state = [], [], {}
        if self._clock is not None:
            self._clock.close()
            self._clock = None
        if self._client is not None:
            self._client.close()

    # -- the service -------------------------------------------------------
    def _on_message(self, message: dict) -> None:
        if self._playing is None:
            return
        if message["type"] == "cues":
            self._cues = message["cues"]
            self._starts = [cue[0] for cue in self._cues]
        elif message["type"] == "status":
            if message["state"] in ("error", "unsupported") and message != self._state:
                self.status.emit("warn", message["message"])
            if message["state"] != self._state.get("state"):
                self._state_since = time.monotonic()
            self._state = message
            duration = message.get("duration") or 0.0
            if self._clock is None and duration > 0:
                self._clock = self._make_clock(duration)

    def _make_clock(self, duration: float):
        timeline = self._playing.timeline
        if timeline is not None and abs(timeline.duration - duration) < max(3.0, duration * 0.02):
            return _ReportedClock(timeline)
        log.info("%s doesn't report its position; following its sound", self._playing.window.name)
        self._deaf_since = time.monotonic()
        return AudioClock(self._playing.path, duration)

    # -- drawing -----------------------------------------------------------
    def _cue_at(self, t: float) -> str:
        i = bisect_right(self._starts, t) - 1
        return self._cues[i][2] if i >= 0 and t < self._cues[i][1] else ""

    def _tick(self) -> None:
        hwnd = self._playing.window.hwnd
        if not detect.is_shown(hwnd):
            self._window.hide()
            return
        now = time.monotonic()
        position = self._clock.now() if self._clock is not None else None
        text = ""
        if position is not None:
            self._deaf_since = now
            if self._clock.sure:
                text = self._cue_at(position)
            at, sent = self._sent
            if now - at > 1 or abs(position - sent) > 2:
                self._sent = (now, position)
                self._client.position(position)
        self._window.set_content(text, "" if text else self._notice(now))
        if not self._window.isVisible():
            self._window.show()
        self._window.place(hwnd, *detect.picture_rect(hwnd))

    def _notice(self, now: float) -> str:
        state = self._state.get("state", "")
        if state in ("error", "unsupported"):
            shown = now - self._state_since < _ERROR_SECONDS
            return f"Subtitles: {self._state.get('message', state)}" if shown else ""
        position = self._clock.now() if self._clock is not None else None
        ready = position is not None and self._state.get("ready_until", 0.0) > position
        if state in _BUSY and not ready:
            return self._state.get("message") or "Preparing subtitles..."
        if self._clock is not None and now - self._deaf_since > _DEAF_SECONDS:
            return "Subtitles follow the player's sound: press play, and check it isn't muted"
        return ""
