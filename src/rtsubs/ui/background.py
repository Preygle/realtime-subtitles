"""Staying around: one copy of the app, in the tray, started with Windows."""

from __future__ import annotations

import logging
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from ..config import PROJECT_ROOT

log = logging.getLogger(__name__)

_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_RUN_NAME = "RealtimeSubtitles"
_CHANNEL = "io.github.preygle.realtime_subtitles.window"


def _start_command() -> str:
    if getattr(sys, "frozen", False):
        return subprocess.list2cmdline([sys.executable, "--tray"])
    python = Path(sys.executable).with_name("pythonw.exe")
    code = f"import sys; sys.path.insert(0, {str(PROJECT_ROOT / 'src')!r}); " \
           "from rtsubs.__main__ import main; main(['--tray'])"
    return subprocess.list2cmdline([str(python), "-c", code])


def start_with_windows(enabled: bool) -> None:
    """Add or remove the current user's startup entry."""
    if sys.platform != "win32":
        return
    import winreg

    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
        if enabled:
            winreg.SetValueEx(key, _RUN_NAME, 0, winreg.REG_SZ, _start_command())
        else:
            try:
                winreg.DeleteValue(key, _RUN_NAME)
            except FileNotFoundError:
                pass


class SingleInstance(QObject):
    """The first copy listens; later ones ask it to show its window and leave."""

    show_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._server: QLocalServer | None = None

    def claim(self, show: bool = True) -> bool:
        """False if another copy is running (it was asked to show itself)."""
        socket = QLocalSocket()
        socket.connectToServer(_CHANNEL)
        if socket.waitForConnected(500):
            if show:
                socket.write(b"show")
                socket.waitForBytesWritten(500)
            socket.disconnectFromServer()
            return False
        QLocalServer.removeServer(_CHANNEL)
        self._server = QLocalServer(self)
        self._server.setSocketOptions(QLocalServer.UserAccessOption)
        self._server.newConnection.connect(self._on_connection)
        self._server.listen(_CHANNEL)
        return True

    def _on_connection(self) -> None:
        socket = self._server.nextPendingConnection()
        # The request may have arrived already, so don't wait for a signal.
        if socket.bytesAvailable() or socket.waitForReadyRead(300):
            if bytes(socket.readAll()) == b"show":
                self.show_requested.emit()
        socket.deleteLater()

    def release(self) -> None:
        if self._server is not None:
            self._server.close()
            self._server = None
