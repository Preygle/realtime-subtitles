"""The Models window: download the runtime and models from inside the app."""

from __future__ import annotations

import logging
import os
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from .. import components
from ..config import MODELS_DIR, AppConfig

log = logging.getLogger(__name__)


class _Bridge(QObject):
    progress = Signal(str, int, int)  # component id, bytes done, bytes total
    finished = Signal(str, str)  # component id, error ("" = ok)
    all_done = Signal()


def _size(mb: int) -> str:
    return f"{mb / 1024:.1f} GB" if mb >= 1024 else f"{mb} MB"


class ModelsDialog(QDialog):
    """Lists every downloadable component and installs the selected ones."""

    #: Emitted after downloads finish, so the app can re-check what's missing.
    changed = Signal()

    def __init__(self, cfg: AppConfig, parent: QWidget | None = None, intro: str = "") -> None:
        super().__init__(parent)
        self.cfg = cfg
        self._cancel = threading.Event()
        self._worker: threading.Thread | None = None
        self._rows: dict[str, tuple[QCheckBox, QLabel, QProgressBar]] = {}

        self.setWindowTitle("Models and downloads")
        self.setMinimumSize(760, 440)
        layout = QVBoxLayout(self)

        self.intro = QLabel(intro)
        self.intro.setWordWrap(True)
        self.intro.setVisible(bool(intro))
        layout.addWidget(self.intro)

        self.table = QTableWidget(len(components.COMPONENTS), 4)
        self.table.setHorizontalHeaderLabels(["", "Component", "Size", "Status"])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.Fixed)
        self.table.setColumnWidth(3, 190)

        for row, comp in enumerate(components.COMPONENTS):
            check = QCheckBox()
            check.stateChanged.connect(self._update_summary)
            holder = QWidget()
            box = QHBoxLayout(holder)
            box.setContentsMargins(8, 0, 0, 0)
            box.addWidget(check)
            self.table.setCellWidget(row, 0, holder)

            name = QLabel(f"<b>{comp.label}</b><br><span style='color:gray'>{comp.purpose}</span>")
            name.setContentsMargins(6, 4, 6, 4)
            self.table.setCellWidget(row, 1, name)
            size = QLabel(_size(comp.size_mb))
            size.setContentsMargins(6, 0, 6, 0)
            self.table.setCellWidget(row, 2, size)

            status_holder = QWidget()
            status_box = QVBoxLayout(status_holder)
            status_box.setContentsMargins(6, 2, 6, 2)
            status = QLabel()
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setTextVisible(False)
            bar.setFixedHeight(8)
            bar.setVisible(False)
            status_box.addWidget(status)
            status_box.addWidget(bar)
            self.table.setCellWidget(row, 3, status_holder)
            self.table.setRowHeight(row, 52)
            self._rows[comp.id] = (check, status, bar)
        layout.addWidget(self.table, stretch=1)

        self.summary = QLabel()
        layout.addWidget(self.summary)

        buttons = QHBoxLayout()
        self.download_button = QPushButton("Download selected")
        self.download_button.setMinimumHeight(32)
        self.download_button.clicked.connect(self._start_or_cancel)
        buttons.addWidget(self.download_button, stretch=2)
        import_button = QPushButton("Import from folder...")
        import_button.setToolTip("Reuse model files you already downloaded elsewhere")
        import_button.clicked.connect(self._import)
        buttons.addWidget(import_button)
        open_button = QPushButton("Open models folder")
        open_button.clicked.connect(self._open_folder)
        buttons.addWidget(open_button)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.close)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)
        self.import_button = import_button

        self._bridge = _Bridge()
        self._bridge.progress.connect(self._on_progress, Qt.QueuedConnection)
        self._bridge.finished.connect(self._on_finished, Qt.QueuedConnection)
        self._bridge.all_done.connect(self._on_all_done, Qt.QueuedConnection)
        self.refresh()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        needed = {c.id for c in components.needed(self.cfg)}
        missing = {c.id for c in components.missing(self.cfg)}
        browser = {c.id for c in components.needed_for_browser(self.cfg)} - needed
        browser_missing = {c.id for c in components.missing(self.cfg, browser=True)}
        for comp in components.COMPONENTS:
            check, status, bar = self._rows[comp.id]
            installed = comp.installed()
            # e.g. a llama.cpp installed with winget, or Node.js standing in
            # for deno: usable, so not pre-ticked.
            found_elsewhere = not installed and (
                (comp.id in needed and comp.id not in missing)
                or (comp.id in browser and comp.id not in browser_missing)
            )
            check.setEnabled(not installed and self._worker is None)
            check.setChecked(comp.id in missing)
            bar.setVisible(False)
            if installed:
                status.setText("<span style='color:#3fb950'>Installed</span>")
            elif found_elsewhere:
                status.setText("<span style='color:#3fb950'>Found on this PC</span>")
            elif comp.id in needed:
                status.setText("<span style='color:#d29922'>Needed - not downloaded</span>")
            elif comp.id in browser:
                status.setText("For the browser extension")
            else:
                status.setText("Optional")
        self._update_summary()

    def _selected(self) -> list[components.Component]:
        return [c for c in components.COMPONENTS
                if self._rows[c.id][0].isChecked() and not c.installed()]

    def _update_summary(self) -> None:
        missing = components.missing(self.cfg)
        selected = self._selected()
        total = sum(c.size_mb for c in selected)
        if not missing:
            text = "Everything live captioning needs is installed."
        else:
            text = f"{len(missing)} needed item(s) missing."
        if selected:
            text += f"  Selected: {len(selected)} item(s), {_size(total)}."
        text += f"  Folder: {MODELS_DIR}"
        self.summary.setText(text)
        if self._worker is None:
            self.download_button.setEnabled(bool(selected))

    # ------------------------------------------------------------------
    def _start_or_cancel(self) -> None:
        if self._worker is not None:
            self._cancel.set()
            self.download_button.setEnabled(False)
            self.download_button.setText("Cancelling...")
            return
        queue = self._selected()
        if not queue:
            return
        self._cancel.clear()
        for check, _, _ in self._rows.values():
            check.setEnabled(False)
        self.import_button.setEnabled(False)
        self.download_button.setText("Cancel")
        for comp in queue:
            self._rows[comp.id][1].setText("Waiting...")

        def run() -> None:
            for comp in queue:
                if self._cancel.is_set():
                    break
                error = ""
                try:
                    components.install(
                        comp,
                        progress=lambda done, total, cid=comp.id: self._bridge.progress.emit(
                            cid, done, total),
                        cancel=self._cancel,
                    )
                except components.Cancelled:
                    error = "Cancelled - will resume next time"
                except Exception as exc:  # noqa: BLE001 - shown in the row
                    log.exception("download failed: %s", comp.id)
                    error = str(exc)
                self._bridge.finished.emit(comp.id, error)
            self._bridge.all_done.emit()

        self._worker = threading.Thread(target=run, name="rtsubs-download", daemon=True)
        self._worker.start()

    def _on_progress(self, cid: str, done: int, total: int) -> None:
        _, status, bar = self._rows[cid]
        bar.setVisible(True)
        if total:
            bar.setValue(int(done * 1000 / total))
            status.setText(f"{done / 1e6:,.0f} of {total / 1e6:,.0f} MB")
        else:
            status.setText(f"{done / 1e6:,.0f} MB")

    def _on_finished(self, cid: str, error: str) -> None:
        _, status, bar = self._rows[cid]
        bar.setVisible(False)
        if error:
            status.setText(f"<span style='color:#f85149'>{error}</span>")
            status.setToolTip(error)
        else:
            status.setText("<span style='color:#3fb950'>Installed</span>")

    def _on_all_done(self) -> None:
        self._worker = None
        self.download_button.setText("Download selected")
        self.import_button.setEnabled(True)
        errors = {cid: self._rows[cid][1].text() for cid in self._rows}
        self.refresh()
        # Keep error messages visible after the refresh.
        for cid, text in errors.items():
            if "f85149" in text or "Cancelled" in text:
                self._rows[cid][1].setText(text)
        self.changed.emit()

    # ------------------------------------------------------------------
    def _import(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Folder with model files")
        if not folder:
            return
        names = components.import_from(folder)
        self.refresh()
        self.summary.setText(
            (f"Imported {len(names)} file(s): {', '.join(names)}" if names
             else "No matching model files found in that folder.")
        )
        if names:
            self.changed.emit()

    def _open_folder(self) -> None:
        MODELS_DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(MODELS_DIR)  # Windows

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._worker is not None:
            self._cancel.set()
            self._worker.join(timeout=5)
        super().closeEvent(event)
