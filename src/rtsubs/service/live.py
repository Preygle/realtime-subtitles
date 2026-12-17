"""Live captions from a browser tab's own audio.

Used where pre-generation is impossible: DRM-protected video (whose stream
the app never reads), live streams, and players that hide their stream. The
extension captures the tab's sound with the user's permission and sends it
here as 16 kHz mono PCM; the desktop app's real-time pipeline turns it into
captions exactly as it does for system audio.
"""

from __future__ import annotations

import copy
import logging
from typing import Callable

import numpy as np

from ..audio.capture import AudioSource
from ..config import AppConfig
from ..pipeline import SubtitleEvent, SubtitlePipeline

log = logging.getLogger(__name__)


class PushSource(AudioSource):
    """Audio handed in from outside (the browser tab) instead of a device."""

    def __init__(self) -> None:
        super().__init__()
        self.description = "browser tab"

    def _run(self) -> None:
        self._stop.wait()

    def push(self, pcm16: bytes) -> None:
        samples = np.frombuffer(pcm16[: len(pcm16) // 2 * 2], dtype="<i2")
        self._emit(samples.astype(np.float32) / 32768.0)


class LiveSession:
    def __init__(self, cfg: AppConfig, target: str, spoken: str,
                 send: Callable[[dict], None]) -> None:
        cfg = copy.deepcopy(cfg)
        cfg.asr.language = spoken
        cfg.export.enabled = False
        if target == "original":
            cfg.overlay.live_line = "original"
            cfg.translate.backend = "passthrough"
        else:
            cfg.overlay.live_line = "translated"
            cfg.translate.target_language = target or cfg.translate.target_language
        self.source = PushSource()

        def on_event(event: SubtitleEvent) -> None:
            send({"type": "live", "id": event.utterance_id, "text": event.text,
                  "final": event.is_final})

        self.pipeline = SubtitlePipeline(cfg, on_event=on_event, source=self.source)

    def start(self) -> None:
        self.pipeline.start()

    def push(self, pcm16: bytes) -> None:
        self.source.push(pcm16)

    def stop(self) -> None:
        self.pipeline.stop()
