"""The browser-extension service: planning, security, framing, end to end."""

from __future__ import annotations

import asyncio
import functools
import http.server
import io
import json
import threading
import time

import numpy as np
import pytest

from rtsubs.audio import dsp
from rtsubs.config import SAMPLE_RATE, AppConfig
from rtsubs.service import cache
from rtsubs.service.engine import AHEAD, Engine, Sentence, Session
from rtsubs.service.host import handle, read_message, write_message

from test_pipeline import silence, speech_like


# ------------------------------------------------------------- planning
def test_work_starts_at_the_playhead_and_continues_forward():
    s = Session("a", "x", "English", position=100.0, duration=600.0)
    assert s.next_gap() == (99.0, 600.0)
    s.add_coverage(99.0, 160.0)
    assert s.next_gap() == (160.0, 600.0)


def test_a_seek_moves_the_work_and_stops_before_covered_ground():
    s = Session("a", "x", "English", position=0.0, duration=600.0)
    s.add_coverage(0.0, 60.0)
    s.add_coverage(300.0, 360.0)
    s.position = 200.0  # jumped forward into uncovered ground
    assert s.next_gap() == (199.0, 300.0)
    s.position = 320.0  # into covered ground: carry on after it
    assert s.next_gap() == (360.0, 600.0)


def test_nothing_left_at_the_end_or_too_far_ahead():
    s = Session("a", "x", "English", position=0.0, duration=600.0)
    s.add_coverage(0.0, 600.0)
    assert s.next_gap() is None
    long = Session("b", "x", "English", position=0.0, duration=10_000.0)
    long.add_coverage(0.0, AHEAD + 5)
    assert long.next_gap() is None


def test_coverage_merges_and_sentences_are_not_duplicated():
    s = Session("a", "x", "English")
    s.add_coverage(0, 60)
    s.add_coverage(60, 120)
    assert s.coverage == [[0, 120]]
    s.add_sentences([Sentence(10, 12, "hello")])
    added = s.add_sentences([Sentence(10.1, 12.2, "hello again"), Sentence(20, 22, "new")])
    assert [x.text for x in added] == ["new"]


def test_cues_use_the_viewer_language_and_ready_until_waits_for_translation():
    s = Session("a", "x", "French", position=0.0)
    s.add_coverage(0, 60)
    s.add_sentences([Sentence(1, 3, "hola"), Sentence(5, 7, "adios")])
    s.translations["French"] = {"1.00": "salut"}
    assert [c[2] for c in s.cues()] == ["salut"]
    assert s.ready_until() == 5  # the second line isn't translated yet
    s.target = "original"
    assert [c[2] for c in s.cues()] == ["hola", "adios"]


# ------------------------------------------------------------- native host
def test_native_messages_round_trip():
    buf = io.BytesIO()
    write_message(buf, {"type": "connect", "text": "字幕"})
    buf.seek(0)
    assert read_message(buf) == {"type": "connect", "text": "字幕"}
    assert read_message(io.BytesIO(b"")) is None


def test_native_host_rejects_unknown_requests():
    assert handle({"type": "format_disk"})["ok"] is False
    assert handle(None)["ok"] is False


# ------------------------------------------------------------- server security
class _FakeEngine:
    def __init__(self):
        self.calls = []

    def start(self):
        pass

    def stop(self):
        pass

    def open(self, sid, **kw):
        self.calls.append(("open", sid, kw))

    def seek(self, sid, t):
        self.calls.append(("seek", sid, t))

    def set_language(self, sid, **kw):
        self.calls.append(("language", sid, kw))

    def close(self, sid):
        self.calls.append(("close", sid))

    def ensure_models(self):
        return True, ""


ORIGIN = "chrome-extension://memdjaofohaafiicdpamdokncjnmpjmi"


@pytest.fixture
def service(tmp_path):
    pytest.importorskip("websockets")
    yield from _serve(AppConfig(), tmp_path)


def _serve(cfg, tmp_path):
    from rtsubs.service.server import Service

    engine = _FakeEngine()
    svc = Service(cfg, engine=engine, state_file=tmp_path / "service.json", idle_exit=3600)
    loop = asyncio.new_event_loop()
    task = loop.create_task(svc.serve())

    def run():
        try:
            loop.run_until_complete(task)
        except asyncio.CancelledError:
            pass
        loop.close()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not svc.port and time.time() < deadline:
        time.sleep(0.05)
    yield svc, engine
    loop.call_soon_threadsafe(task.cancel)
    thread.join(timeout=5)


async def _connect(svc, token=None, origin=ORIGIN):
    from websockets.asyncio.client import connect

    return await connect(
        f"ws://127.0.0.1:{svc.port}/?token={token or svc.token}", origin=origin
    )


def test_service_refuses_wrong_token_or_foreign_origin(service):
    from websockets.exceptions import InvalidStatus

    svc, _ = service

    async def attempt(**kw):
        try:
            ws = await _connect(svc, **kw)
        except InvalidStatus as exc:
            return exc.response.status_code
        await ws.close()
        return 101

    assert asyncio.run(attempt(token="guess")) == 403
    assert asyncio.run(attempt(origin="https://evil.example")) == 403
    assert asyncio.run(attempt()) == 101


def test_service_routes_requests_and_only_the_owner_can_steer(service):
    svc, engine = service

    async def run():
        owner = await _connect(svc)
        other = await _connect(svc)
        await owner.send(json.dumps({"type": "open", "sid": "t1", "page_url": "https://v/1",
                                     "media_urls": ["https://v/a.m3u8"], "duration": 90,
                                     "headers": {"Referer": "https://v/", "Cookie": "secret"}}))
        await other.send(json.dumps({"type": "position", "sid": "t1", "time": 50}))
        await owner.send(json.dumps({"type": "position", "sid": "t1", "time": 12.5}))
        await owner.send(json.dumps({"type": "ping"}))
        pong = json.loads(await owner.recv())
        svc._send_threadsafe("t1", {"type": "cues", "cues": [[1, 2, "hi"]]})
        cues = json.loads(await owner.recv())
        await owner.close()
        await other.close()
        return pong, cues

    pong, cues = asyncio.run(run())
    assert pong["type"] == "pong"
    assert cues == {"type": "cues", "cues": [[1, 2, "hi"]], "sid": "t1"}
    opened = engine.calls[0]
    assert opened[0] == "open" and opened[2]["headers"] == {"Referer": "https://v/"}
    assert ("seek", "t1", 12.5) in engine.calls
    assert ("seek", "t1", 50.0) not in engine.calls
    time.sleep(0.2)
    assert ("close", "t1") in engine.calls  # closing the tab ends its session


# ------------------------------------------------------------- end to end
@pytest.fixture
def media_server(tmp_path):
    from rtsubs.offline import find_ffmpeg

    if not find_ffmpeg():
        pytest.skip("ffmpeg not installed")
    parts = []
    for i in range(6):
        parts += [silence(1.0), speech_like(2.0 + 0.3 * i, freq=150 + 20 * i)]
    parts.append(silence(1.0))
    (tmp_path / "talk.wav").write_bytes(dsp.encode_wav(np.concatenate(parts), SAMPLE_RATE))
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(tmp_path))
    handler.log_message = lambda *a: None
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}/talk.wav", sum(p.size for p in parts) / SAMPLE_RATE
    httpd.shutdown()


def test_engine_pregenerates_a_direct_stream(media_server, tmp_path, monkeypatch):
    from rtsubs import components

    url, duration = media_server
    monkeypatch.setattr(components, "missing", lambda cfg, browser=False: [])
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path / "cache")
    cfg = AppConfig()
    cfg.asr.backend = "mock"
    cfg.translate.backend = "passthrough"
    cfg.vad.engine = "energy"

    messages = []
    engine = Engine(cfg, lambda sid, m: messages.append(m))
    engine.start()
    try:
        # A page URL that isn't http(s) skips the site extractor.
        engine.open("t", "test://page", [url], {}, duration, 0.0, "English", spoken="English")
        deadline = time.time() + 60
        while time.time() < deadline:
            states = [m["state"] for m in messages if m["type"] == "status"]
            if "ready" in states or "error" in states or "unsupported" in states:
                break
            time.sleep(0.2)
    finally:
        engine.stop()

    statuses = [m for m in messages if m["type"] == "status"]
    assert statuses[-1]["state"] == "ready", statuses[-1]
    assert statuses[-1]["tier"] == "direct stream"
    cues = [m for m in messages if m["type"] == "cues"][-1]["cues"]
    assert cues
    for start, end, text in cues:
        lines = text.split("\n")
        assert len(lines) <= 2 and all(len(line) <= 42 for line in lines)
        assert 5 / 6 - 0.01 <= end - start <= 7.0 + 1e-6
    for (_, e1, _), (s2, _, _) in zip(cues, cues[1:]):
        assert e1 <= s2  # never overlapping
    # Every stretch of speech has subtitles: the last one is near the end.
    assert cues[-1][1] > duration - 6
    # The whole video is cached for next time.
    assert list((tmp_path / "cache").glob("*.json"))


def test_holes_behind_the_viewer_are_filled_once_ahead_is_done():
    s = Session("a", "x", "English", position=50.0, duration=100.0)
    s.add_coverage(49.0, 100.0)  # joined mid-way, finished to the end
    assert s.next_gap() == (0.0, 49.0)
    s.add_coverage(0.0, 48.5)  # leaves a half-second sliver
    assert s.next_gap() is None
    assert s.coverage == [[0.0, 100.0]]


def test_live_tab_audio_is_captioned(tmp_path):
    """The live fallback: a tab's PCM in, the real-time pipeline's captions out."""
    pytest.importorskip("websockets")
    cfg = AppConfig()
    cfg.asr.backend = "mock"
    cfg.translate.backend = "passthrough"
    cfg.vad.engine = "energy"
    gen = _serve(cfg, tmp_path)
    svc, _ = next(gen)

    async def run():
        from websockets.asyncio.client import connect

        ws = await connect(f"ws://127.0.0.1:{svc.port}/?live=1&token={svc.token}", origin=ORIGIN)
        await ws.send(json.dumps({"type": "live-start", "target": "English", "spoken": ""}))
        assert json.loads(await ws.recv()) == {"type": "live-status", "state": "running"}
        audio = np.concatenate([silence(0.5), speech_like(2.0), silence(1.5)] * 2)
        pcm = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
        for i in range(0, len(pcm), 3200):  # 100 ms, as the extension sends
            await ws.send(pcm[i:i + 3200])
            await asyncio.sleep(0.01)
        finals = []
        try:
            while len(finals) < 2:
                msg = json.loads(await asyncio.wait_for(ws.recv(), 10))
                assert msg["type"] == "live"
                if msg["final"]:
                    finals.append(msg)
        finally:
            await ws.close()
        return finals

    try:
        finals = asyncio.run(run())
    finally:
        next(gen, None)
    assert [f["id"] for f in finals] == sorted({f["id"] for f in finals})
    assert all(f["text"] for f in finals)


def test_disguised_hls_segments_are_read_and_web_pages_skipped(media_server, tmp_path):
    """Sites rename HLS segments (.css, .webp...) and some URLs return bot checks."""
    import subprocess

    from rtsubs.offline import find_ffmpeg
    from rtsubs.service.sources import decode_range, resolve

    url, duration = media_server
    hls = tmp_path / "hls"
    hls.mkdir()
    subprocess.run([find_ffmpeg(), "-nostdin", "-loglevel", "error", "-i", str(tmp_path / "talk.wav"),
                    "-c:a", "aac", "-f", "hls", "-hls_time", "4", "-hls_playlist_type", "vod",
                    "-hls_segment_filename", str(hls / "seg%d.ts"), str(hls / "v.m3u8")], check=True)
    playlist = (hls / "v.m3u8").read_text()
    for seg in hls.glob("seg*.ts"):
        seg.rename(seg.with_suffix(".css"))
    (hls / "v.m3u8").write_text(playlist.replace(".ts", ".css"))
    (tmp_path / "blocked.m3u8").write_text("<!DOCTYPE html><title>Attention Required!</title>")

    base = url.rsplit("/", 1)[0]
    src = resolve("test://page", [f"{base}/blocked.m3u8", f"{base}/hls/v.m3u8"], {}, duration)
    assert src.url.endswith("/hls/v.m3u8") and src.hls
    audio = decode_range(src, 4.0, 6.0)
    assert abs(audio.size / SAMPLE_RATE - 6.0) < 0.5


def test_engine_reports_an_unreadable_stream_instead_of_retrying(media_server, tmp_path, monkeypatch):
    from rtsubs import components
    from rtsubs.service import sources

    url, duration = media_server
    monkeypatch.setattr(components, "missing", lambda cfg, browser=False: [])
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path / "cache")
    (tmp_path / "junk.mp4").write_bytes(b"\x00not a video" * 100)
    cfg = AppConfig()
    cfg.asr.backend = "mock"
    cfg.translate.backend = "passthrough"
    cfg.vad.engine = "energy"
    calls = []
    real = sources.decode_range

    def counting(*a, **kw):
        calls.append(1)
        return real(*a, **kw)

    monkeypatch.setattr("rtsubs.service.engine.decode_range", counting)
    # Get past the up-front check, so decoding is what fails.
    monkeypatch.setattr(sources, "_media_problem", lambda *a, **kw: "")
    messages = []
    engine = Engine(cfg, lambda sid, m: messages.append(m))
    engine.start()
    try:
        junk = url.rsplit("/", 1)[0] + "/junk.mp4"
        engine.open("t", "test://page", [junk], {}, duration, 0.0, "English", spoken="English")
        deadline = time.time() + 30
        while time.time() < deadline:
            if any(m["type"] == "status" and m["state"] == "error" for m in messages):
                break
            time.sleep(0.2)
        time.sleep(1.5)
    finally:
        engine.stop()
    errors = [m for m in messages if m["type"] == "status" and m["state"] == "error"]
    assert errors and "Live captions" in errors[-1]["message"]
    assert len(calls) == 3  # DECODE_ATTEMPTS, then it stops


def test_sound_effects_and_video_only_tracks_are_skipped(media_server, tmp_path):
    """Pages load UI sounds and separate video tracks; only the real audio will do."""
    import subprocess

    from rtsubs.offline import find_ffmpeg
    from rtsubs.service.sources import direct_source, resolve

    url, duration = media_server
    (tmp_path / "click.wav").write_bytes(dsp.encode_wav(speech_like(0.5), SAMPLE_RATE))
    subprocess.run([find_ffmpeg(), "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                    f"color=c=black:s=64x64:r=5:d={duration:.2f}", "-c:v", "mpeg4",
                    str(tmp_path / "video_only.mp4")], check=True)
    subprocess.run([find_ffmpeg(), "-nostdin", "-loglevel", "error", "-i", str(tmp_path / "video_only.mp4"),
                    "-c", "copy", "-f", "hls", "-hls_playlist_type", "vod",
                    str(tmp_path / "video_only.m3u8")], check=True)
    base = url.rsplit("/", 1)[0]
    others = [f"{base}/{name}" for name in ("click.wav", "video_only.mp4", "video_only.m3u8")]
    problems: list[str] = []
    assert direct_source(others, {}, duration, "k", problems) is None
    assert len(problems) == 3
    src = resolve("test://page", [*others, url], {}, duration)
    assert src.url == url


def test_a_web_page_offered_as_the_video_is_not_used(monkeypatch):
    """yt-dlp's page scan can return an embed page (ext "html"): use the player's stream."""
    from rtsubs.service import sources

    class FakeDownload:
        path, error, closed = "x.audio", "", False
        info = {"extractor_key": "Generic", "id": "player", "ext": "html", "duration": None}

        def __init__(self, page_url):
            pass

        def wait_info(self):
            return self.info

        def close(self):
            FakeDownload.closed = True

    monkeypatch.setattr(sources, "SiteDownload", FakeDownload)
    assert sources._from_site("https://example.com/en/video/1", 60.0) is None
    assert FakeDownload.closed
    FakeDownload.info = {**FakeDownload.info, "ext": "mp4", "duration": 60.0}
    assert sources._from_site("https://example.com/en/video/1", 60.0) is not None


def test_models_are_loaded_again_when_their_server_goes_away(media_server, tmp_path, monkeypatch):
    """The desktop app may own the model servers, and be closed at any time."""
    from rtsubs import components
    from rtsubs.asr.mock import MockAsr

    url, duration = media_server
    monkeypatch.setattr(components, "missing", lambda cfg, browser=False: [])
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path / "cache")
    cfg = AppConfig()
    cfg.asr.backend, cfg.translate.backend, cfg.vad.engine = "mock", "passthrough", "energy"
    made = []

    class Dying(MockAsr):
        def __init__(self, cfg):
            super().__init__(cfg)
            self.dead = False
            self.first = not made
            made.append(self)

        def transcribe(self, *a, **kw):
            if self.first:
                self.dead = True
                raise ConnectionError("server gone")
            return super().transcribe(*a, **kw)

        def health(self):
            return (not self.dead, "")

    monkeypatch.setattr("rtsubs.service.engine.create_asr", Dying)
    messages = []
    engine = Engine(cfg, lambda sid, m: messages.append(m))
    engine.start()
    try:
        engine.open("t", "test://page", [url], {}, duration, 0.0, "English", spoken="English")
        deadline = time.time() + 30
        while time.time() < deadline and not any(m["type"] == "cues" and m["cues"] for m in messages):
            time.sleep(0.1)
    finally:
        engine.stop()
    assert len(made) == 2
    assert any(m["type"] == "cues" and m["cues"] for m in messages)
