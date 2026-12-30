"""The background service the browser extension talks to.

It listens on a random localhost port and accepts WebSocket connections only
from the extension (its origin) carrying a random per-run token, which the
extension gets from the native-messaging host (``host.py``). Websites can't
reach it: they have neither the token nor the extension's origin.

Messages are JSON. From the extension::

    {"type": "open", "sid", "page_url", "media_urls", "headers", "duration",
     "position", "target", "spoken"}
    {"type": "position", "sid", "time"}
    {"type": "language", "sid", "target"?, "spoken"?}
    {"type": "close", "sid"}
    {"type": "ping"}

A second kind of connection (``?live=1``) carries a tab's own audio for live
captions where pre-generation is impossible (DRM, live streams): one JSON
``{"type": "live-start", "target", "spoken"}``, then binary 16 kHz mono
16-bit PCM; it answers ``{"type": "live", "id", "text", "final"}`` events.

To the extension::

    {"type": "status", "sid", "state", "message", "tier", "title",
     "duration", "ready_until", "language"}
    {"type": "cues", "sid", "language", "cues": [[start, end, text], ...]}

The service exits after ten minutes with no browser connected, which also
stops the model servers and frees the GPU.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import math
import os
import secrets
import time
from http import HTTPStatus
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import numpy as np

from .. import __version__
from ..config import DATA_ROOT, AppConfig

log = logging.getLogger(__name__)

#: The extension's ID, fixed by the public key in extension/manifest.json.
EXTENSION_ID = "memdjaofohaafiicdpamdokncjnmpjmi"
#: The desktop app, subtitling files in other players. No website can claim this
#: origin, and like the extension it needs the token.
DESKTOP_ORIGIN = "app://realtime-subtitles"
ALLOWED_ORIGINS = frozenset({f"chrome-extension://{EXTENSION_ID}", DESKTOP_ORIGIN})
STATE_FILE = DATA_ROOT / "service.json"
IDLE_EXIT_SECONDS = 600
_MAX_TEXT = 8192


def read_state(path: Path = STATE_FILE) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _text(value, limit: int = _MAX_TEXT) -> str:
    return value[:limit] if isinstance(value, str) else ""


def _number(value, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) and number >= 0 else default


class Service:
    def __init__(self, cfg: AppConfig, engine=None, state_file: Path = STATE_FILE,
                 idle_exit: float = IDLE_EXIT_SECONDS, allowed_origins=ALLOWED_ORIGINS) -> None:
        self.cfg = cfg
        self.token = secrets.token_urlsafe(24)
        self.state_file = state_file
        self.idle_exit = idle_exit
        self.allowed_origins = allowed_origins
        self.port = 0
        self._owners: dict[str, object] = {}
        self._clients: set = set()
        self._last_client = time.monotonic()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._servers = None
        if engine is None:
            from ..servers import ServerManager
            from .engine import Engine

            self._servers = ServerManager()
            engine = Engine(cfg, self._send_threadsafe, self._servers)
        self.engine = engine

    # -- engine -> browser ------------------------------------------------------
    def _send_threadsafe(self, sid: str, message: dict) -> None:
        if self._loop is not None:
            self._loop.call_soon_threadsafe(self._send, sid, message)

    def _send(self, sid: str, message: dict) -> None:
        ws = self._owners.get(sid)
        if ws is not None:
            asyncio.ensure_future(self._safe_send(ws, json.dumps({**message, "sid": sid})))

    @staticmethod
    async def _safe_send(ws, data: str) -> None:
        try:
            await ws.send(data)
        except Exception:  # the tab went away mid-send
            pass

    # -- connections -----------------------------------------------------------
    def _authorize(self, connection, request):
        if urlsplit(request.path).path == "/health":
            # Lets the native host check the service is up; reveals nothing.
            return connection.respond(HTTPStatus.OK, "ok\n")
        origin = request.headers.get("Origin", "")
        token = parse_qs(urlsplit(request.path).query).get("token", [""])[0]
        if origin not in self.allowed_origins or not hmac.compare_digest(token, self.token):
            log.warning("rejected a connection from %r", origin)
            return connection.respond(HTTPStatus.FORBIDDEN, "Forbidden\n")
        return None

    async def _handler(self, ws) -> None:
        self._clients.add(ws)
        if "live" in parse_qs(urlsplit(ws.request.path).query):
            try:
                await self._live(ws)
            finally:
                self._clients.discard(ws)
                self._last_client = time.monotonic()
            return
        try:
            async for raw in ws:
                try:
                    message = json.loads(raw)
                except (TypeError, ValueError):
                    continue
                if isinstance(message, dict):
                    await self._handle(ws, message)
        except Exception:  # noqa: BLE001 - a dropped connection
            log.debug("connection closed", exc_info=True)
        finally:
            self._clients.discard(ws)
            self._last_client = time.monotonic()
            for sid in [s for s, owner in self._owners.items() if owner is ws]:
                del self._owners[sid]
                self.engine.close(sid)

    async def _live(self, ws) -> None:
        from .live import LiveSession

        try:
            start = json.loads(await ws.recv())
        except (TypeError, ValueError):
            return
        if not isinstance(start, dict) or start.get("type") != "live-start":
            return
        ok, error = await asyncio.to_thread(self.engine.ensure_models)
        if not ok:
            await ws.send(json.dumps({"type": "live-status", "state": "error", "message": error}))
            return
        loop = asyncio.get_running_loop()

        def send(message: dict) -> None:
            data = json.dumps(message)
            loop.call_soon_threadsafe(lambda: asyncio.ensure_future(self._safe_send(ws, data)))

        session = LiveSession(self.cfg, _text(start.get("target"), 64),
                              _text(start.get("spoken"), 64), send)
        await asyncio.to_thread(session.start)
        await ws.send(json.dumps({"type": "live-status", "state": "running"}))
        received = 0
        peak = 0
        try:
            async for data in ws:
                if isinstance(data, bytes):
                    session.push(data)
                    received += len(data)
                    if len(data) >= 2:
                        peak = max(peak, int(np.abs(np.frombuffer(data[: len(data) // 2 * 2], "<i2")).max()))
                else:
                    break  # any text message means stop
        except Exception:  # noqa: BLE001 - the tab closed
            pass
        finally:
            await asyncio.to_thread(session.stop)
            # A silent tab (peak 0) is the usual reason for no captions.
            log.info("live captions ended after %.0f s of tab audio (peak level %d)",
                     received / 32000, peak)

    async def _handle(self, ws, msg: dict) -> None:
        kind = msg.get("type")
        sid = _text(msg.get("sid"), 64)
        if kind == "ping":
            await ws.send(json.dumps({"type": "pong", "version": __version__}))
        elif kind == "open" and sid:
            self._owners[sid] = ws
            urls = msg.get("media_urls") if isinstance(msg.get("media_urls"), list) else []
            headers = msg.get("headers") if isinstance(msg.get("headers"), dict) else {}
            self.engine.open(
                sid,
                page_url=_text(msg.get("page_url")),
                media_urls=[_text(u) for u in urls[:20] if isinstance(u, str)],
                headers={_text(k, 64): _text(v, 2048) for k, v in list(headers.items())[:10]
                         if k in ("Referer", "User-Agent", "Origin")},
                duration=_number(msg.get("duration")),
                position=_number(msg.get("position")),
                target=_text(msg.get("target"), 64),
                spoken=_text(msg.get("spoken"), 64),
            )
        elif sid not in self._owners or self._owners[sid] is not ws:
            return  # only the tab that opened a session may steer it
        elif kind == "position":
            self.engine.seek(sid, _number(msg.get("time")))
        elif kind == "language":
            target = msg.get("target")
            spoken = msg.get("spoken")
            self.engine.set_language(
                sid,
                target=_text(target, 64) if isinstance(target, str) else None,
                spoken=_text(spoken, 64) if isinstance(spoken, str) else None,
            )
        elif kind == "close":
            self._owners.pop(sid, None)
            self.engine.close(sid)

    # -- lifecycle --------------------------------------------------------------
    async def serve(self) -> None:
        from websockets.asyncio.server import serve

        self._loop = asyncio.get_running_loop()
        self.engine.start()
        async with serve(self._handler, "127.0.0.1", 0, process_request=self._authorize,
                         max_size=2**20) as server:
            self.port = server.sockets[0].getsockname()[1]
            self._write_state()
            log.info("browser service listening on 127.0.0.1:%d", self.port)
            try:
                while True:
                    await asyncio.sleep(5)
                    idle = time.monotonic() - self._last_client
                    if not self._clients and idle > self.idle_exit:
                        log.info("no browser connected for %d s; exiting", int(idle))
                        break
            finally:
                self._remove_state()

    def _write_state(self) -> None:
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.state_file.with_suffix(".tmp")
        temp.write_text(json.dumps({
            "pid": os.getpid(), "port": self.port, "token": self.token, "version": __version__,
        }), encoding="utf-8")
        os.replace(temp, self.state_file)

    def _remove_state(self) -> None:
        state = read_state(self.state_file)
        if state and state.get("pid") == os.getpid():
            try:
                self.state_file.unlink()
            except OSError:
                pass

    def shutdown(self) -> None:
        self.engine.stop()
        if self._servers is not None:
            self._servers.stop(self.cfg)


def run_service(cfg: AppConfig) -> int:
    """Entry point for ``--service``."""
    from .host import service_alive

    if service_alive():
        log.info("a browser service is already running")
        return 0
    service = Service(cfg)
    try:
        asyncio.run(service.serve())
    except KeyboardInterrupt:
        pass
    finally:
        service.shutdown()
    return 0
