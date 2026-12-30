"""Qt application glue: control panel + overlay + pipeline.

The pipeline emits from worker threads, so every callback is bounced through a
Qt signal. Qt queues cross-thread signal deliveries onto the GUI thread, which
is the only place widgets may be touched.
"""

from __future__ import annotations

import logging
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .. import __version__, components
from ..config import DEFAULT_CONFIG_PATH, AppConfig
from ..pipeline import SubtitleEvent, SubtitlePipeline
from ..players.client import hold_service
from ..servers import ServerManager
from .background import SingleInstance, start_with_windows
from .control_panel import ControlPanel, QtLogBridge
from .overlay import SubtitleOverlay
from .player_subtitles import PlayerSubtitles

log = logging.getLogger(__name__)


class _Bridge(QObject):
    """Thread-safe hop from pipeline worker threads to the GUI thread."""

    event = Signal(object)
    status = Signal(str, str)
    #: Servers finished starting; carries an error message, "" on success.
    servers_ready = Signal(str)


class SubtitleApp:
    def __init__(self, cfg: AppConfig, config_path=DEFAULT_CONFIG_PATH) -> None:
        self.cfg = cfg
        self.config_path = config_path

        self.qt_app = QApplication.instance() or QApplication(sys.argv)
        self.qt_app.setApplicationName("Realtime Subtitles")
        icon = Path(__file__).with_name("icon.ico")
        if icon.is_file():
            self.qt_app.setWindowIcon(QIcon(str(icon)))
        self.qt_app.setQuitOnLastWindowClosed(False)

        self.panel = ControlPanel(cfg)
        self.overlay = SubtitleOverlay(cfg.overlay)
        self.pipeline: SubtitlePipeline | None = None
        #: The llama.cpp servers this session started (stopped on exit).
        self.servers = ServerManager()
        self._starting = False
        self._models_dialog = None
        self._told_about_tray = False

        #: Subtitles on videos open in VLC, Media Player... They leave the
        #: screen to the live captions while those run.
        self.players = PlayerSubtitles(cfg, busy=lambda: self.pipeline is not None or self._starting)
        self.players.status.connect(self._on_status)
        self._instance = SingleInstance()
        self._instance.show_requested.connect(self._show_panel)
        self._tray: QSystemTrayIcon | None = None

        self._bridge = _Bridge()
        self._bridge.event.connect(self._on_event, Qt.QueuedConnection)
        self._bridge.status.connect(self._on_status, Qt.QueuedConnection)
        self._bridge.servers_ready.connect(self._on_servers_ready, Qt.QueuedConnection)

        self.panel.models_requested.connect(lambda: self.open_models())
        self.panel.start_requested.connect(self.start)
        self.panel.stop_requested.connect(self.stop)
        self.panel.overlay_settings_changed.connect(self._apply_overlay_settings)
        self.panel.clear_requested.connect(self.overlay.clear)
        self.panel.subtitle_file_requested.connect(self._open_file_dialog)
        self.panel.players_settings_changed.connect(self._apply_players_settings)
        self.panel.hidden_to_tray.connect(self._on_hidden)
        self.panel.bind_stats(self._stats)
        # closeEvent fires while the C++ objects are still alive; `destroyed`
        # fires after deletion, which makes touching the overlay a crash.
        self.panel.closed.connect(self._on_panel_closed)

        # Ctrl+Shift+S hides/shows captions without stopping recognition.
        self._toggle = QShortcut(QKeySequence("Ctrl+Shift+S"), self.panel)
        self._toggle.setContext(Qt.ApplicationShortcut)
        self._toggle.activated.connect(self._toggle_overlay)

        logging.getLogger().addHandler(QtLogBridge(self._bridge.status.emit))

    # ------------------------------------------------------------------
    def run(self, in_tray: bool = False) -> int:
        if not self._instance.claim(show=not in_tray):
            return 0  # already running; its window was brought up instead
        if self.cfg.players.background:
            self._show_tray()
        if not (in_tray and self._tray is not None):
            self.panel.show()
        self.overlay.show()
        self.panel.append_log("info", f"Realtime Subtitles {__version__}. Press Start to begin captioning.")
        self.players.set_enabled(self.cfg.players.enabled)
        # First run: nothing is downloaded yet, so lead with the Models window.
        if components.missing(self.cfg) and self.panel.isVisible():
            QTimer.singleShot(400, lambda: self.open_models(
                "Welcome! The app needs a few downloads before it can caption: the "
                "llama.cpp runtime and the speech and translation models (about 5 GB). "
                "The needed items are ticked. Downloads resume if interrupted."
            ))
        try:
            return self.qt_app.exec()
        finally:
            self.players.stop()
            self.stop()
            self.servers.stop(self.cfg)
            self._save_config()
            self._instance.release()

    # -- staying in the tray -------------------------------------------------
    def _show_tray(self) -> None:
        if self._tray is not None or not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self._tray_menu = menu = QMenu()
        menu.addAction("Open Realtime Subtitles", self._show_panel)
        self._tray_players = menu.addAction("Subtitles in video players")
        self._tray_players.setCheckable(True)
        self._tray_players.setChecked(self.cfg.players.enabled)
        self._tray_players.toggled.connect(self.panel.players_check.setChecked)
        menu.addSeparator()
        menu.addAction("Quit", self._on_panel_closed)
        self._tray = QSystemTrayIcon(self.qt_app.windowIcon(), self.panel)
        self._tray.setToolTip("Realtime Subtitles")
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(
            lambda reason: self._show_panel() if reason == QSystemTrayIcon.Trigger else None)
        self._tray.show()

    def _show_panel(self) -> None:
        self.panel.showNormal()
        self.panel.raise_()
        self.panel.activateWindow()

    def _on_hidden(self) -> None:
        self._save_config()
        if self._tray is None:  # nowhere to come back from: really close
            self._on_panel_closed()
        elif not self._told_about_tray:
            self._told_about_tray = True
            self._tray.showMessage("Realtime Subtitles is still running",
                                   "Subtitles keep working in your video players. "
                                   "Use this icon to open or quit the app.")

    def _apply_players_settings(self) -> None:
        players = self.cfg.players
        self.players.set_enabled(players.enabled)
        if players.background:
            self._show_tray()
        elif self._tray is not None:
            self._tray.hide()
            self._tray = None
        if self._tray is not None:
            self._tray_players.setChecked(players.enabled)
        if self.config_path is not None:  # not in tests
            try:
                start_with_windows(players.background)
            except OSError as exc:
                self.panel.append_log("warn", f"Could not change the startup setting: {exc}")
        self._save_config()

    def open_models(self, intro: str = "") -> None:
        from .models_dialog import ModelsDialog

        if self._models_dialog is None:
            self._models_dialog = ModelsDialog(self.cfg, self.panel, intro)
            self._models_dialog.finished.connect(
                lambda *_: setattr(self, "_models_dialog", None))
        else:
            self._models_dialog.refresh()
        self._models_dialog.show()
        self._models_dialog.raise_()
        self._models_dialog.activateWindow()

    # ------------------------------------------------------------------
    def start(self) -> None:
        if self.pipeline is not None or self._starting:
            return
        # Settings may have just changed the translator, and with it the model.
        self.panel.commit_to_config()
        missing = components.missing(self.cfg)
        if missing:
            self.panel.append_log(
                "warn", "Missing: " + ", ".join(c.label for c in missing))
            self.open_models("Download these before starting: "
                             + ", ".join(c.label for c in missing) + ".")
            return

        # Loading models onto the GPU takes ~10-20 s; keep the window responsive.
        self._starting = True
        self.panel.set_starting(True)

        def ensure() -> None:
            try:
                self.servers.ensure(
                    self.cfg, on_status=lambda msg: self._bridge.status.emit("info", msg))
                self._bridge.servers_ready.emit("")
            except Exception as exc:  # noqa: BLE001 - shown to the user
                log.exception("could not start model servers")
                self._bridge.servers_ready.emit(str(exc))

        threading.Thread(target=ensure, name="rtsubs-servers", daemon=True).start()

    def _on_servers_ready(self, error: str) -> None:
        self._starting = False
        self.panel.set_starting(False)
        if error:
            self.panel.append_log("error", error)
            self.panel.show_error("Could not start the models", error)
            return
        self._start_pipeline()

    def _start_pipeline(self) -> None:
        self.overlay.clear()
        self.panel.append_log("info", "Starting pipeline...")

        pipeline = SubtitlePipeline(
            self.cfg,
            on_event=self._bridge.event.emit,
            on_status=self._bridge.status.emit,
        )
        try:
            pipeline.start()
        except Exception as exc:
            log.exception("failed to start pipeline")
            self.panel.append_log("error", f"Start failed: {exc}")
            self.panel.show_error("Could not start", str(exc))
            try:
                pipeline.stop()
            except Exception:
                pass
            return

        self.pipeline = pipeline
        self._released = threading.Event()
        threading.Thread(target=hold_service, args=(self._released,), daemon=True).start()
        self.panel.set_running(True)
        self._save_config()

    def stop(self) -> None:
        if self.pipeline is None:
            return
        pipeline, self.pipeline = self.pipeline, None
        self._released.set()
        try:
            pipeline.stop()
        except Exception:
            log.exception("error while stopping pipeline")
        self.panel.set_running(False)

    # ------------------------------------------------------------------
    def _on_event(self, event: SubtitleEvent) -> None:
        if event.is_final:
            self.overlay.push_final(event.text, event.source_text)
            detail = (
                f"[{event.language or '?'}] {event.text}"
                f"   ({event.total_latency * 1000:.0f} ms)"
            )
            self.panel.append_log("final", detail)
        else:
            self.overlay.push_partial(event.text, event.source_text)

    def _on_status(self, level: str, message: str) -> None:
        self.panel.append_log(level, message)

    def _open_file_dialog(self) -> None:
        """Open (or re-focus) the window that subtitles an existing file."""
        from .file_dialog import FileSubtitleDialog

        if getattr(self, "_file_dialog", None) is None:
            self._file_dialog = FileSubtitleDialog(self.cfg, self.panel, self.servers)
            self._file_dialog.finished.connect(lambda *_: setattr(self, "_file_dialog", None))
        if self.pipeline is not None:
            self.panel.append_log(
                "warn",
                "Live captioning is running: it and the file job share the GPU, "
                "so both will be slower.",
            )
        self._file_dialog.show()
        self._file_dialog.raise_()
        self._file_dialog.activateWindow()

    def _apply_overlay_settings(self) -> None:
        self.overlay.apply_config(self.cfg.overlay)

    def _toggle_overlay(self) -> None:
        self.overlay.setVisible(not self.overlay.isVisible())

    def _stats(self):
        if self.pipeline is None:
            return 0.0, {}
        segmenter = getattr(self.pipeline, "_segmenter", None)
        probability = getattr(segmenter, "last_probability", 0.0) if segmenter else 0.0
        return probability, self.pipeline.stats.snapshot()

    def _on_panel_closed(self) -> None:
        self.players.stop()
        self.stop()
        # Stopping first also restores any port that had to move, so a
        # temporary port never ends up in the saved settings.
        self.servers.stop(self.cfg)
        self._save_config()
        try:
            self.overlay.close()
        except RuntimeError:
            # Qt may already have torn the overlay down during shutdown.
            pass
        self.qt_app.quit()

    def _save_config(self) -> None:
        # config_path is None when the app is driven programmatically (tests).
        if self.config_path is None:
            return
        try:
            self.cfg.save(self.config_path)
        except (OSError, TypeError):
            log.warning("could not save config to %s", self.config_path)


def run_app(cfg: AppConfig, config_path=DEFAULT_CONFIG_PATH, in_tray: bool = False) -> int:
    return SubtitleApp(cfg, config_path).run(in_tray)
