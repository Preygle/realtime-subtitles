"""Tests for in-app downloads and server device selection."""

from __future__ import annotations

import io
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from rtsubs import components
from rtsubs.components import Component, DownloadError, install
from rtsubs.config import AppConfig

PAYLOAD = bytes(range(256)) * 4000  # ~1 MB


class _Files(BaseHTTPRequestHandler):
    files: dict[str, bytes] = {}
    #: Drop the connection after this many bytes once (simulates a flaky link).
    cut_after: int | None = None
    #: Claim a larger size than is sent (simulates a truncated server reply).
    lie_about_size = False
    requests_seen: list[str] = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        data = self.files.get(self.path)
        type(self).requests_seen.append(self.headers.get("Range", ""))
        if data is None:
            self.send_response(404)
            self.end_headers()
            return
        start = 0
        rng = self.headers.get("Range")
        if rng:
            start = int(rng.split("=")[1].split("-")[0])
            if start >= len(data):
                self.send_response(416)
                self.end_headers()
                return
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        else:
            self.send_response(200)
        body = data[start:]
        claimed = len(body) + (1000 if self.lie_about_size else 0)
        self.send_header("Content-Length", str(claimed))
        self.end_headers()
        if type(self).cut_after is not None and not rng:
            self.wfile.write(body[: type(self).cut_after])
            type(self).cut_after = None
            self.wfile.flush()
            self.connection.close()
            return
        self.wfile.write(body)


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(components, "MODELS_DIR", tmp_path / "models")
    monkeypatch.setattr(components, "RUNTIME_DIR", tmp_path / "runtime")
    monkeypatch.setattr(components.time, "sleep", lambda s: None)
    _Files.files, _Files.cut_after, _Files.lie_about_size = {}, None, False
    _Files.requests_seen = []
    srv = HTTPServer(("127.0.0.1", 0), _Files)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    srv.server_close()


def _model(url):
    return Component("m", "Model", "test", url + "/model.gguf", 1, "model.gguf")


def test_downloads_and_reports_progress(server):
    _Files.files["/model.gguf"] = PAYLOAD
    seen = []
    path = install(_model(server), progress=lambda d, t: seen.append((d, t)))
    assert path.read_bytes() == PAYLOAD
    assert seen[-1] == (len(PAYLOAD), len(PAYLOAD))
    assert not path.with_name("model.gguf.partial").exists()


def test_resumes_after_a_dropped_connection(server):
    # Larger than the 1 MB write chunk, so whole chunks are on disk at the drop.
    big = PAYLOAD * 4
    _Files.files["/model.gguf"] = big
    _Files.cut_after = 2_500_000
    path = install(_model(server))
    assert path.read_bytes() == big
    # The retry asked only for the bytes it didn't have yet.
    assert any(r.startswith("bytes=") and r != "bytes=0-" for r in _Files.requests_seen)


def test_resumes_a_partial_file_left_by_an_earlier_run(server, tmp_path):
    _Files.files["/model.gguf"] = PAYLOAD
    comp = _model(server)
    comp.path.parent.mkdir(parents=True)
    comp.path.with_name("model.gguf.partial").write_bytes(PAYLOAD[:500_000])
    install(comp)
    assert comp.path.read_bytes() == PAYLOAD
    assert _Files.requests_seen[0] == "bytes=500000-"


def test_short_download_is_never_installed(server):
    _Files.files["/model.gguf"] = PAYLOAD
    _Files.lie_about_size = True
    with pytest.raises(DownloadError):
        install(_model(server))
    assert not _model(server).path.exists()


def test_missing_file_is_a_clear_error(server):
    with pytest.raises(DownloadError, match="refused"):
        install(_model(server))


def test_cancel_stops_without_installing(server):
    _Files.files["/model.gguf"] = PAYLOAD
    cancel = threading.Event()
    cancel.set()
    with pytest.raises(components.Cancelled):
        install(_model(server), cancel=cancel)
    assert not _model(server).path.exists()


def _zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_archive_is_extracted_and_checked(server):
    _Files.files["/tool.zip"] = _zip({"build/bin/tool.exe": b"exe", "build/bin/lib.dll": b"dll"})
    comp = Component("t", "Tool", "test", server + "/tool.zip", 1, "tool", "tool.exe")
    install(comp)
    assert comp.installed()
    assert components.find_in(comp.path, "tool.exe").read_bytes() == b"exe"
    assert not (components.RUNTIME_DIR / "tool.zip").exists()  # archive cleaned up


def test_archive_without_the_executable_is_rejected(server):
    _Files.files["/tool.zip"] = _zip({"readme.txt": b"hi"})
    comp = Component("t", "Tool", "test", server + "/tool.zip", 1, "tool", "tool.exe")
    with pytest.raises(DownloadError, match="not found"):
        install(comp)
    assert not comp.installed()


def test_corrupt_archive_is_rejected(server):
    _Files.files["/tool.zip"] = b"not a zip"
    comp = Component("t", "Tool", "test", server + "/tool.zip", 1, "tool", "tool.exe")
    with pytest.raises(DownloadError, match="corrupt"):
        install(comp)


# --------------------------------------------------------------- catalog
def test_needed_follows_the_chosen_translator(server):
    cfg = AppConfig()
    ids = lambda: {c.id for c in components.needed(cfg)}  # noqa: E731
    base = {"llama-runtime", "vad", "asr", "asr-audio"}
    cfg.translate.backend = "llamacpp"
    assert ids() == base | {"translator-qwen"}
    cfg.translate.backend = "index"
    assert ids() == base | {"translator-index"}
    cfg.translate.backend = "passthrough"
    assert ids() == base


def test_no_server_setups_dont_ask_for_server_downloads(server):
    cfg = AppConfig()
    cfg.asr.backend = "whispercpp"  # its own server, not ours
    cfg.translate.backend = "passthrough"
    assert [c.id for c in components.needed(cfg)] == ["vad"]


def test_import_reuses_existing_model_files(server, tmp_path):
    existing = tmp_path / "old_models"
    existing.mkdir()
    (existing / "silero_vad.onnx").write_bytes(b"vad")
    (existing / "unrelated.bin").write_bytes(b"x")
    assert components.import_from(existing) == ["silero_vad.onnx"]
    assert components.BY_ID["vad"].installed()


# --------------------------------------------------------------- servers
def test_picks_the_gpu_with_the_most_memory(monkeypatch):
    """Device numbers aren't stable: this list is the test machine after a
    driver update, where the integrated GPU became Vulkan0."""
    from rtsubs import servers

    listing = (
        "Available devices:\n"
        "  Vulkan0: AMD Radeon(TM) Graphics (8133 MiB, 7726 MiB free)\n"
        "  Vulkan1: AMD Radeon RX 6700M (10224 MiB, 9426 MiB free)\n"
    )

    class Done:
        stdout, stderr = listing, ""

    monkeypatch.setattr(servers.subprocess, "run", lambda *a, **k: Done())
    assert servers.pick_device("llama-server") == "Vulkan1"


def test_no_gpu_means_let_llama_cpp_choose(monkeypatch):
    from rtsubs import servers

    class Done:
        stdout, stderr = "Available devices:\n", ""

    monkeypatch.setattr(servers.subprocess, "run", lambda *a, **k: Done())
    assert servers.pick_device("llama-server") == ""
