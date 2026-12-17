"""Chrome/Edge native-messaging host: how the extension starts the app.

The browser launches this program (``RealtimeSubtitles.exe`` with the
extension's origin as its argument) and talks to it over stdin/stdout, one
length-prefixed JSON message at a time. The host makes sure the background
service is running -- starting it if needed -- and answers with its port and
token. Only the extension listed in the host manifest's ``allowed_origins``
can launch it.

``register()`` writes the host manifest and the per-user registry keys that
tell Chrome, Edge and Chromium where it is; the installer runs it.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

from .. import __version__
from ..config import DATA_ROOT, PROJECT_ROOT
from .server import EXTENSION_ID, STATE_FILE, read_state

log = logging.getLogger(__name__)

HOST_NAME = "io.github.preygle.realtime_subtitles"
HOST_DIR = DATA_ROOT / "native_host"
_BROWSER_KEYS = (
    r"Software\Google\Chrome\NativeMessagingHosts",
    r"Software\Microsoft\Edge\NativeMessagingHosts",
    r"Software\Chromium\NativeMessagingHosts",
)
_CREATE_NO_WINDOW = 0x08000000
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_CREATE_BREAKAWAY_FROM_JOB = 0x01000000


# ---------------------------------------------------------------- service
def service_alive(state_file: Path = STATE_FILE) -> dict | None:
    """The running service's details, or None if there is none."""
    state = read_state(state_file)
    if not state or not state.get("port"):
        return None
    try:
        with socket.create_connection(("127.0.0.1", int(state["port"])), timeout=0.5) as sock:
            sock.sendall(b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
            sock.settimeout(2.0)
            if sock.recv(64).startswith(b"HTTP/1.1 200"):
                return state
    except OSError:
        pass
    return None


def _service_command() -> tuple[list[str], dict[str, str]]:
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        return [sys.executable, "--service"], env
    python = Path(sys.executable)
    windowless = python.with_name("pythonw.exe")
    exe = windowless if windowless.is_file() else python
    src = str(Path(__file__).resolve().parents[2])
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [src, env.get("PYTHONPATH")]))
    return [str(exe), "-m", "rtsubs", "--service"], env


def start_service(timeout: float = 30.0, state_file: Path = STATE_FILE) -> dict:
    """Return the running service's details, starting it if needed."""
    state = service_alive(state_file)
    if state:
        return state
    cmd, env = _service_command()
    flags = _CREATE_NO_WINDOW | _CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    kwargs = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                  stderr=subprocess.DEVNULL, close_fds=True, env=env, cwd=str(DATA_ROOT))
    DATA_ROOT.mkdir(parents=True, exist_ok=True)
    try:
        # The browser runs native hosts in a job that is killed with them;
        # the service has to outlive this short-lived host.
        subprocess.Popen(cmd, creationflags=flags | _CREATE_BREAKAWAY_FROM_JOB, **kwargs)
    except OSError:
        subprocess.Popen(cmd, creationflags=flags, **kwargs)
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        state = service_alive(state_file)
        if state:
            return state
        time.sleep(0.2)
    raise RuntimeError("the subtitle service did not start (see logs in %s)" % (DATA_ROOT / "logs"))


# ---------------------------------------------------------------- messaging
def _std_streams():
    """Binary stdin/stdout, also in the windowed app where sys.stdin is None."""
    if sys.stdin is not None and sys.stdout is not None:
        return sys.stdin.buffer, sys.stdout.buffer
    import ctypes
    import msvcrt

    kernel32 = ctypes.windll.kernel32
    kernel32.GetStdHandle.restype = ctypes.c_void_p
    fd_in = msvcrt.open_osfhandle(kernel32.GetStdHandle(-10), os.O_RDONLY | os.O_BINARY)
    fd_out = msvcrt.open_osfhandle(kernel32.GetStdHandle(-11), os.O_WRONLY | os.O_BINARY)
    return os.fdopen(fd_in, "rb", buffering=0), os.fdopen(fd_out, "wb", buffering=0)


def read_message(stream) -> dict | None:
    header = stream.read(4)
    if len(header) < 4:
        return None
    (length,) = struct.unpack("<I", header)
    if length > 1024 * 1024:
        return None
    return json.loads(stream.read(length).decode("utf-8"))


def write_message(stream, message: dict) -> None:
    data = json.dumps(message).encode("utf-8")
    stream.write(struct.pack("<I", len(data)) + data)
    stream.flush()


def handle(message: dict | None) -> dict:
    if not message or message.get("type") != "connect":
        return {"ok": False, "error": "unknown request"}
    try:
        state = start_service()
    except Exception as exc:  # noqa: BLE001 - reported in the extension
        log.exception("could not start the service")
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "port": state["port"], "token": state["token"],
            "version": state.get("version", __version__)}


def run_host() -> int:
    """Entry point when the browser launches the app as a native host."""
    stdin, stdout = _std_streams()
    try:
        message = read_message(stdin)
    except (ValueError, OSError):
        message = None
    write_message(stdout, handle(message))
    return 0


# ---------------------------------------------------------------- registration
def _host_program() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable)
    # Running from source: a small batch file starts Python for the browser.
    HOST_DIR.mkdir(parents=True, exist_ok=True)
    bat = HOST_DIR / "rtsubs_host.bat"
    bat.write_text(
        "@echo off\r\n"
        f'set "PYTHONPATH={PROJECT_ROOT / "src"}"\r\n'
        f'"{sys.executable}" -m rtsubs --native-host %*\r\n',
        encoding="utf-8",
    )
    return bat


def register(extension_id: str = EXTENSION_ID) -> Path:
    """Tell Chrome, Edge and Chromium how to start the host (current user)."""
    import winreg

    HOST_DIR.mkdir(parents=True, exist_ok=True)
    manifest = HOST_DIR / f"{HOST_NAME}.json"
    manifest.write_text(json.dumps({
        "name": HOST_NAME,
        "description": "Realtime Subtitles",
        "path": str(_host_program()),
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{extension_id}/"],
    }, indent=2), encoding="utf-8")
    for base in _BROWSER_KEYS:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{base}\{HOST_NAME}") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(manifest))
    return manifest


def unregister() -> None:
    import winreg

    for base in _BROWSER_KEYS:
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{base}\{HOST_NAME}")
        except OSError:
            pass
    for path in HOST_DIR.glob("*"):
        try:
            path.unlink()
        except OSError:
            pass
