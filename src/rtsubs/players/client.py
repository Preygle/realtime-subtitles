"""Talks to the background service: the same one the browser extension uses.

Sharing it means one set of models on the GPU, one queue of work and one cache,
whichever way a video is being watched.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

SID = "player"


def hold_service(released: threading.Event) -> None:
    """Keep a running service from going idle until ``released`` is set.

    The live captions may be using model servers the service started, and it
    stops those when it exits.
    """
    from websockets.sync.client import connect

    from ..service.host import service_alive
    from ..service.server import DESKTOP_ORIGIN

    state = service_alive()
    if state is None:
        return
    try:
        with connect(f"ws://127.0.0.1:{state['port']}/?token={state['token']}",
                     origin=DESKTOP_ORIGIN, proxy=None) as ws:
            while not released.wait(20):
                ws.send('{"type": "ping"}')
                ws.recv(timeout=5)
    except Exception as exc:  # noqa: BLE001 - the service went away by itself
        log.info("lost the subtitle service: %s", exc)


class ServiceClient:
    """One video at a time. ``on_message`` is called from a worker thread."""

    def __init__(self, on_message: Callable[[dict], None]) -> None:
        self._on_message = on_message
        self._open: dict | None = None
        self._position = 0.0
        self._ws = None
        self._changed = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="rtsubs-player-client", daemon=True)
        self._thread.start()

    def open(self, path: Path, target: str) -> None:
        self._position = 0.0
        self._open = {"type": "open", "sid": SID, "page_url": path.as_uri(), "target": target}
        self._hang_up()

    def close(self) -> None:
        """Stop working on the video; the service frees the GPU when idle."""
        self._open = None
        self._hang_up()

    def shutdown(self) -> None:
        self._stop.set()
        self.close()

    def position(self, seconds: float) -> None:
        self._position = seconds
        self._send({"type": "position", "sid": SID, "time": seconds})

    def language(self, target: str) -> None:
        if self._open is not None:
            self._open["target"] = target
            self._send({"type": "language", "sid": SID, "target": target})

    # -- worker ------------------------------------------------------------
    def _send(self, message: dict) -> None:
        ws = self._ws
        if ws is not None:
            try:
                ws.send(json.dumps(message))
            except Exception:  # noqa: BLE001 - the worker reconnects
                pass

    def _hang_up(self) -> None:
        self._changed.set()
        ws = self._ws
        if ws is not None:
            threading.Thread(target=ws.close, daemon=True).start()

    def _run(self) -> None:
        while not self._stop.is_set():
            self._changed.wait()
            self._changed.clear()
            while (request := self._open) is not None and not self._stop.is_set():
                try:
                    self._serve(request)
                except Exception as exc:  # noqa: BLE001 - shown to the viewer
                    log.warning("subtitle service: %s", exc)
                    if self._open is request:
                        self._on_message({"type": "status", "state": "error", "message": str(exc)})
                if self._open is request and self._changed.wait(3):
                    self._changed.clear()

    def _serve(self, request: dict) -> None:
        from websockets.exceptions import ConnectionClosed
        from websockets.sync.client import connect

        from ..service.host import start_service
        from ..service.server import DESKTOP_ORIGIN

        state = start_service()
        url = f"ws://127.0.0.1:{state['port']}/?token={state['token']}"
        with connect(url, origin=DESKTOP_ORIGIN, max_size=None, proxy=None) as ws:
            self._ws = ws
            try:
                if self._open is not request:
                    return
                ws.send(json.dumps({**request, "position": self._position}))
                for raw in ws:
                    if self._open is not request:
                        return
                    self._on_message(json.loads(raw))
            except ConnectionClosed:
                pass
            finally:
                self._ws = None
