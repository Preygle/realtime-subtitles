"""Follow a player's position by listening to it.

VLC and many other players tell other programs nothing about where they are.
But the app can hear them (the same loopback capture the live captions use)
and it has the file, so it looks for the last moments of sound in the file's
own soundtrack. One and a half seconds of speech is enough to place it to a
few hundredths of a second, anywhere in a film.

Between looks the position runs on the clock. Sound stopping where the file
isn't silent means the player was paused; sound that no longer matches means
it jumped, and the whole file is searched again.
"""

from __future__ import annotations

import logging
import subprocess
import threading
import time
from collections import deque
from pathlib import Path

import numpy as np

from ..audio.capture import create_source
from ..config import SAMPLE_RATE, AudioConfig
from ..offline import find_ffmpeg

log = logging.getLogger(__name__)

#: Rate for matching: speech and music carry plenty below 2 kHz.
RATE = 4000
_NO_WINDOW = 0x08000000

LOOK_EVERY = 0.4        # seconds between looks
CHECK_WINDOW = 1.2      # sound compared with the expected place
SEARCH_WINDOW = 3.0     # sound looked for in the whole file
MIN_WINDOW = 0.7
SLACK = 0.5             # how far from the expected place a check looks
CHECK_SCORE = 0.22      # match needed at the expected place
SEARCH_SCORE = 0.25     # match needed anywhere...
SEARCH_MARGIN = 1.7     # ...and how much better than the next best place
SILENT = 2e-4           # peak level that counts as no sound at all
PAUSE_AFTER = 0.35      # seconds of unexpected silence
LOST_AFTER = 6.0        # seconds without a match before giving up the place
_BLOCK = 1 << 21        # samples searched at a time (about 9 minutes)


def _edges(x: np.ndarray) -> np.ndarray:
    """Flatten the spectrum a little, so hum and bass don't dominate."""
    return np.diff(x, prepend=x[:1])


def _to_rate(sound: np.ndarray) -> np.ndarray:
    """SAMPLE_RATE -> RATE with a small low-pass (scipy isn't in the packaged app)."""
    step = SAMPLE_RATE // RATE
    n = np.arange(-24, 25)
    taps = np.sinc(n * 0.9 / step) * np.hamming(n.size)
    return np.convolve(sound, taps / taps.sum(), mode="same")[::step].astype(np.float32)


def match(reference: np.ndarray, clip: np.ndarray) -> tuple[int, float, float]:
    """Best place of ``clip`` in ``reference``: (offset, score, next best score)."""
    clip = clip - clip.mean()
    places = reference.size - clip.size + 1
    energy = float(np.linalg.norm(clip))
    if places < 1 or energy < 1e-6:
        return 0, 0.0, 0.0
    size = 1 << int(np.ceil(np.log2(reference.size + clip.size)))
    raw = np.fft.irfft(np.fft.rfft(reference, size) * np.conj(np.fft.rfft(clip, size)), size)[:places]
    power = np.concatenate([[0.0], np.cumsum(reference.astype(np.float64) ** 2)])
    local = np.sqrt(np.maximum(power[clip.size:] - power[:-clip.size], 1e-4))
    scores = raw / (local * energy)
    best = int(scores.argmax())
    top = float(scores[best])
    near = RATE // 4  # the same peak's shoulders are not a rival
    scores[max(0, best - near): best + near] = 0.0
    return best, top, float(scores.max())


class Soundtrack:
    """The file's audio at a low rate, filled in from the start."""

    def __init__(self, path: Path, duration: float) -> None:
        self.data = np.zeros(int((duration + 5) * RATE), dtype=np.int16)
        self.ready = 0
        self.finished = False
        self._process: subprocess.Popen | None = None
        self._closed = False
        threading.Thread(target=self._read, args=(path,), name="rtsubs-soundtrack", daemon=True).start()

    def _read(self, path: Path) -> None:
        exe = find_ffmpeg()
        if not exe:
            log.warning("ffmpeg is not installed: can't follow the player")
            return
        self._process = process = subprocess.Popen(
            [exe, "-nostdin", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(RATE),
             "-f", "s16le", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW)
        assert process.stdout is not None
        while not self._closed and (chunk := process.stdout.read(RATE * 2 * 10)):
            samples = np.frombuffer(chunk[: len(chunk) // 2 * 2], dtype="<i2")
            room = self.data.size - self.ready
            self.data[self.ready: self.ready + samples.size] = samples[:room]
            self.ready += min(samples.size, room)
        process.kill()
        self.finished = True

    def part(self, start: float, end: float) -> np.ndarray:
        a, b = max(0, int(start * RATE)), min(self.ready, int(end * RATE))
        return self.data[a:max(a, b)].astype(np.float32) / 32768.0

    def loud(self, start: float, end: float) -> bool:
        """Whether something should be heard there."""
        part = self.part(start, end)
        return part.size > 0 and float(np.abs(part).max()) > 0.02

    def close(self) -> None:
        self._closed = True
        if self._process is not None:
            self._process.kill()


class AudioClock:
    """The player's position, from what it sounds like."""

    def __init__(self, path: Path, duration: float, source=None) -> None:
        self.duration = duration
        self.track = Soundtrack(path, duration)
        self._source = source
        self._own_source = source is None
        #: (time heard, samples), with None for a silence in between.
        self._blocks: deque[tuple[float, np.ndarray | None]] = deque()
        self._lock = threading.Lock()
        self._place: float | None = None   # position...
        self._at = 0.0                     # ...at this time.monotonic()
        self._paused = False
        self._matched = 0.0                # when a look last succeeded
        self._misses = 0                   # looks in a row that didn't
        self._stop = threading.Event()
        for target, name in ((self._listen, "listen"), (self._follow, "follow")):
            threading.Thread(target=target, name=f"rtsubs-{name}", daemon=True).start()

    # -- result ------------------------------------------------------------
    def now(self) -> float | None:
        with self._lock:
            return self._expected(time.monotonic())

    @property
    def playing(self) -> bool:
        return self._place is not None and not self._paused

    @property
    def sure(self) -> bool:
        """False while the sound contradicts the position (it probably jumped)."""
        return self._place is not None and self._misses < 2

    def _expected(self, at: float) -> float | None:
        if self._place is None:
            return None
        if self._paused:
            return self._place
        return min(self._place + at - self._at, self.duration)

    def close(self) -> None:
        self._stop.set()
        self.track.close()

    # -- hearing -----------------------------------------------------------
    def _listen(self) -> None:
        while not self._stop.is_set():
            source = self._source
            try:
                if source is None:
                    source = create_source(AudioConfig())  # what the speakers play
                source.start()
                quiet_since = time.monotonic()
                while not self._stop.is_set():
                    block = source.read(timeout=0.25)
                    now = time.monotonic()
                    if block is not None and float(np.abs(block).max()) > SILENT:
                        quiet_since = now
                        self._blocks.append((now, block))
                        while self._blocks and self._blocks[0][0] < now - SEARCH_WINDOW - 1:
                            self._blocks.popleft()
                        continue
                    if self._blocks and self._blocks[-1][1] is not None:
                        self._blocks.append((now, None))
                    if self._own_source and now - quiet_since > 10 and not self._paused:
                        break  # headphones plugged in? Listen to the new default
            except Exception as exc:  # noqa: BLE001 - retried
                log.warning("can't listen to the speakers: %s", exc)
                self._stop.wait(5)
            finally:
                if source is not None:
                    # stop() can wait on a silent device; don't hold up a restart.
                    threading.Thread(target=source.stop, daemon=True).start()
            if not self._own_source:
                return

    def _heard(self, seconds: float) -> tuple[np.ndarray, float]:
        """The last unbroken stretch of sound (at RATE), and when it ended."""
        blocks = list(self._blocks)
        if blocks and blocks[-1][1] is None:
            blocks.pop()
        if not blocks:
            return np.zeros(0, np.float32), 0.0
        end = blocks[-1][0]
        kept: list[np.ndarray] = []
        size = 0
        for _, block in reversed(blocks):
            if block is None or size >= seconds * SAMPLE_RATE:
                break
            kept.append(block)
            size += block.size
        sound = np.concatenate(kept[::-1])[-int(seconds * SAMPLE_RATE):]
        return _to_rate(sound), end

    # -- following ---------------------------------------------------------
    def _follow(self) -> None:
        while not self._stop.wait(LOOK_EVERY):
            try:
                self._look()
            except Exception:  # noqa: BLE001 - keep following
                log.exception("following the player failed")

    def _look(self) -> None:
        now = time.monotonic()
        sound, heard = self._heard(CHECK_WINDOW)
        if now - heard > PAUSE_AFTER:
            self._silence(now, heard)
            return
        if sound.size < MIN_WINDOW * RATE:
            return
        if self._place is not None and self._check(sound, heard):
            return
        sound, heard = self._heard(SEARCH_WINDOW)
        if sound.size >= 1.4 * RATE and self._search(sound, heard):
            return
        self._misses += 1
        if self._place is not None and now - self._matched > LOST_AFTER:
            log.info("lost the player's position")
            with self._lock:
                self._place = None

    def _silence(self, now: float, heard: float) -> None:
        if self._place is None or self._paused:
            return
        stopped = self._expected(heard) or 0.0
        if self.track.loud(stopped + 0.1, stopped + now - heard):
            with self._lock:  # there should have been sound: paused
                self._place, self._paused = stopped, True

    def _check(self, sound: np.ndarray, heard: float) -> bool:
        expected = self._expected(heard)
        length = sound.size / RATE
        # After a pause, the sound continues from where it stopped.
        ahead = SLACK + (length if self._paused else 0.0)
        start = max(0.0, expected - length - SLACK)
        offset, score, _ = match(_edges(self.track.part(start, expected + ahead)), _edges(sound))
        if score < CHECK_SCORE:
            return False
        self._set(start + offset / RATE + length, heard, score)
        return True

    def _search(self, sound: np.ndarray, heard: float) -> bool:
        clip = _edges(sound)
        step = _BLOCK - clip.size
        starts = list(range(0, max(1, self.track.ready - clip.size), step))
        here = (self._expected(heard) or 0.0) * RATE
        starts.sort(key=lambda s: abs(s + step / 2 - here))
        best = (0.0, 0)
        rival = 0.0
        for start in starts:
            part = self.track.part(start / RATE, (start + _BLOCK) / RATE)
            offset, score, second = match(_edges(part), clip)
            if score > best[0]:
                rival, best = max(rival, best[0], second), (score, start + offset)
            else:
                rival = max(rival, score)
            if best[0] > 0.4 and best[0] > 2.2 * rival:
                break  # beyond doubt; no need to read the rest of the film
        if best[0] < SEARCH_SCORE or best[0] < SEARCH_MARGIN * rival:
            return False
        self._set((best[1] + clip.size) / RATE, heard, best[0])
        return True

    def _set(self, place: float, at: float, score: float) -> None:
        with self._lock:
            before = self._expected(at)
            jumped = before is None or self._paused or abs(place - before) > 0.12
            # Small differences are measuring noise: ease into them.
            self._place = place if jumped else before + 0.3 * (place - before)
            self._at = at
            self._paused = False
            self._matched = time.monotonic()
            self._misses = 0
        if before is None or abs(place - before) > 1:
            log.info("player is at %.1f s (match %.2f)", place, score)
