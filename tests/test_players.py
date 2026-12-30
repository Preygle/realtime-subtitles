"""Subtitles for files in desktop players: following, finding and reading them."""

from __future__ import annotations

import queue
import sys
import time
from pathlib import Path

import numpy as np
import pytest

if sys.platform != "win32":
    pytest.skip("desktop players are a Windows feature", allow_module_level=True)

from rtsubs.audio import dsp
from rtsubs.config import SAMPLE_RATE
from rtsubs.offline import find_ffmpeg
from rtsubs.players import audiosync, detect
from rtsubs.players.smtc import Timeline
from rtsubs.players.watch import timeline_for

needs_ffmpeg = pytest.mark.skipif(not find_ffmpeg(), reason="ffmpeg not installed")


def soundtrack(seconds: float, seed: int = 7) -> np.ndarray:
    """Noise bursts of changing loudness and colour: never the same twice."""
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal(int(seconds * SAMPLE_RATE)).astype(np.float32)
    smooth = np.convolve(noise, np.ones(9) / 9, mode="same")
    level = np.repeat(rng.uniform(0.1, 1.0, int(seconds * 5) + 1), SAMPLE_RATE // 5)[: noise.size]
    return (smooth * level * 0.5).astype(np.float32)


class FakePlayer:
    """Plays an array like speakers would, with pause and seek."""

    def __init__(self, sound: np.ndarray) -> None:
        self.sound, self.position, self.paused = sound, 0.0, False
        self._last = time.monotonic()
        self.hiss = np.random.default_rng(1)

    def start(self): self._last = time.monotonic()
    def stop(self): pass

    def read(self, timeout=0.5):
        time.sleep(0.03)
        now = time.monotonic()
        passed, self._last = now - self._last, now
        if self.paused:
            return np.zeros(int(passed * SAMPLE_RATE), np.float32)
        start = int(self.position * SAMPLE_RATE)
        self.position += passed
        block = self.sound[start: int(self.position * SAMPLE_RATE)]
        # Quieter than the file, with something else faintly playing too.
        return block * 0.3 + self.hiss.standard_normal(block.size).astype(np.float32) * 0.004


def wait_for_soundtrack(clock) -> None:
    """On a busy PC ffmpeg can take many seconds just to start."""
    deadline = time.monotonic() + 60
    while not clock.track.finished:
        assert time.monotonic() < deadline, "ffmpeg never delivered the soundtrack"
        time.sleep(0.05)


def settle(clock, player, within=0.15, timeout=15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        now = clock.now()
        if now is not None and clock.sure and abs(now - player.position) < within:
            return True
        time.sleep(0.05)
    return False


@needs_ffmpeg
def test_position_is_followed_through_seek_and_pause(tmp_path):
    sound = soundtrack(90)
    path = tmp_path / "film.wav"
    path.write_bytes(dsp.encode_wav(sound, SAMPLE_RATE))
    player = FakePlayer(sound)
    player.position = 20.0
    clock = audiosync.AudioClock(path, 90.0, source=player)
    try:
        wait_for_soundtrack(clock)
        assert settle(clock, player), "found from a cold start in the middle"
        player.position = 70.0
        time.sleep(0.1)
        assert settle(clock, player), "found again after a jump"
        player.paused = True
        time.sleep(1.5)
        held = clock.now()
        assert not clock.playing and abs(held - player.position) < 0.3
        time.sleep(0.5)
        assert clock.now() == held
        player.paused = False
        assert settle(clock, player), "picks up after a pause"
    finally:
        clock.close()


@needs_ffmpeg
def test_other_sound_is_not_mistaken_for_the_film(tmp_path):
    path = tmp_path / "film.wav"
    path.write_bytes(dsp.encode_wav(soundtrack(60), SAMPLE_RATE))
    clock = audiosync.AudioClock(path, 60.0, source=FakePlayer(soundtrack(60, seed=99)))
    try:
        wait_for_soundtrack(clock)
        time.sleep(5)
        assert clock.now() is None
    finally:
        clock.close()


def test_match_finds_a_quieter_noisy_copy():
    film = soundtrack(30)[::4]
    clip = film[40000:46000] * 0.2 + np.random.default_rng(3).standard_normal(6000) * 0.003
    place, score, rival = audiosync.match(film, clip.astype(np.float32))
    assert place == 40000 and score > 0.8 and score > 3 * rival


def test_a_reported_position_runs_on_the_clock_only_while_playing():
    base = dict(app="mpv.exe", position=10.0, at=time.monotonic() - 2, duration=100.0, rate=1.5)
    assert Timeline(playing=True, **base).now() == pytest.approx(13.0, abs=0.05)
    assert Timeline(playing=False, **base).now() == 10.0


def test_each_player_is_matched_to_its_own_media_controls():
    def line(app, duration=60.0):
        return Timeline(app, 0.0, 0.0, duration, True, 1.0)

    def window(exe):
        return detect.PlayerWindow(1, 2, exe, "")

    lines = [line("Chrome"), line("Microsoft.ZuneMusic_8wekyb3d8bbwe!Microsoft.ZuneMusic"), line("mpv.exe")]
    assert timeline_for(window("microsoft.media.player.exe"), lines) is lines[1]
    assert timeline_for(window("mpv.exe"), lines) is lines[2]
    assert timeline_for(window("vlc.exe"), lines) is None  # never someone else's position
    assert timeline_for(window("mpv.exe"), [line("mpv.exe", 0.0)]) is None


def test_the_open_video_is_found(tmp_path):
    import os

    video = tmp_path / "Näme with spaces #1.mkv"
    video.write_bytes(b"x")
    with video.open("rb"):
        assert detect.open_video(os.getpid(), "") == video
    assert detect.open_video(os.getpid(), "") is None


@needs_ffmpeg
def test_a_local_file_is_a_source(tmp_path):
    from rtsubs.service.sources import SourceError, decode_range, resolve

    path = tmp_path / "Folge 1 #2? 日本.wav".replace("?", "")
    path.write_bytes(dsp.encode_wav(soundtrack(12), SAMPLE_RATE))
    source = resolve(path.as_uri(), [], {}, 0.0)
    assert source.tier == "file" and source.duration == pytest.approx(12, abs=0.1)
    assert decode_range(source, 3, 2).size == 2 * SAMPLE_RATE
    with pytest.raises(SourceError, match="can't be opened"):
        resolve((tmp_path / "gone.mp4").as_uri(), [], {}, 0.0)


@needs_ffmpeg
def test_client_gets_subtitles_for_a_file_from_the_service(tmp_path, monkeypatch):
    """Client -> real service -> engine (mock models) -> cues back."""
    import asyncio
    import threading

    from rtsubs import components
    from rtsubs.config import AppConfig
    from rtsubs.players.client import ServiceClient
    from rtsubs.service import cache, host
    from rtsubs.service.server import Service

    monkeypatch.setattr(components, "missing", lambda cfg, browser=False: [])
    monkeypatch.setattr(cache, "CACHE_DIR", tmp_path / "cache")
    cfg = AppConfig()
    cfg.asr.backend, cfg.translate.backend, cfg.vad.engine = "mock", "passthrough", "energy"
    from test_pipeline import speech_like

    path = tmp_path / "talk.wav"
    path.write_bytes(dsp.encode_wav(
        np.concatenate([speech_like(2), np.zeros(SAMPLE_RATE, np.float32), speech_like(2)]), SAMPLE_RATE))
    service = Service(cfg, state_file=tmp_path / "service.json")
    threading.Thread(target=lambda: asyncio.run(service.serve()), daemon=True).start()
    deadline = time.monotonic() + 10
    while not service.port and time.monotonic() < deadline:
        time.sleep(0.05)
    monkeypatch.setattr(host, "start_service", lambda: {"port": service.port, "token": service.token})

    got: queue.Queue = queue.Queue()
    client = ServiceClient(got.put)
    try:
        client.open(path, "English")
        while True:
            message = got.get(timeout=20)
            if message["type"] == "cues" and message["cues"]:
                break
            assert message.get("state") != "error", message
    finally:
        client.shutdown()
        service.engine.stop()


def test_files_dont_need_the_website_downloads(monkeypatch):
    from types import SimpleNamespace

    from rtsubs import components
    from rtsubs.config import AppConfig
    from rtsubs.service.engine import Engine, Session

    gaps = [SimpleNamespace(id="yt-dlp", label="yt-dlp"), SimpleNamespace(id="deno", label="deno")]
    monkeypatch.setattr(components, "missing", lambda cfg, browser=False: list(gaps))
    cfg = AppConfig()
    cfg.asr.backend, cfg.translate.backend, cfg.vad.engine = "mock", "passthrough", "energy"
    engine = Engine(cfg, lambda sid, m: None)
    engine.sessions["web"] = Session("web", "https://example.com/v", "English")
    assert engine.ensure_models()[0] is False
    engine.sessions = {"player": Session("player", "file:///C:/film.mkv", "English")}
    assert engine.ensure_models()[0] is True


def test_a_slow_answer_does_not_lose_the_video(tmp_path, monkeypatch):
    """While the disk is busy, asking about the very file being played can stall."""
    import os

    from rtsubs.players import handles

    video = tmp_path / "film.mkv"
    video.write_bytes(b"x")
    real, slow = handles._path, [True]

    def path(process, handle):
        found = real(process, handle)
        if slow[0] and found == video:
            time.sleep(1.0)
        return found

    monkeypatch.setattr(handles, "_path", path)
    with video.open("rb"):
        with pytest.raises(detect.Unsure):
            detect.open_video(os.getpid(), "")
        slow[0] = False
        time.sleep(1.2)
        assert detect.open_video(os.getpid(), "") == video


def test_a_known_video_is_kept_while_the_player_is_slow_to_answer(monkeypatch):
    from rtsubs.players.watch import PlayerWatcher

    watcher = PlayerWatcher.__new__(PlayerWatcher)
    watcher._files, watcher._clues, watcher._checked = {2: Path("C:/film.mkv")}, {}, {}

    def unsure(pid, title):
        raise detect.Unsure

    monkeypatch.setattr(detect, "open_video", unsure)
    watcher._find_file(detect.PlayerWindow(1, 2, "vlc.exe", "film"), None)
    assert watcher._files == {2: Path("C:/film.mkv")}
    monkeypatch.setattr(detect, "open_video", lambda pid, title: None)
    watcher._find_file(detect.PlayerWindow(1, 2, "vlc.exe", "VLC media player"), None)
    assert watcher._files == {}
