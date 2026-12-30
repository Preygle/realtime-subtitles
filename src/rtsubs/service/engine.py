"""Pre-generate subtitles ahead of the viewer, one session per playing video.

A single worker thread owns the GPU models and repeatedly picks the most
useful piece of work across all sessions:

1. translate sentences that are already transcribed but not yet in the
   viewer's language (after a language change), nearest the playhead first;
2. otherwise transcribe the next stretch of audio not yet covered, starting
   at the playhead and working forward -- a short first chunk so subtitles
   appear quickly, then a minute at a time, up to 15 minutes ahead.

A seek simply moves where "next" is. Each stretch is cut at a pause (the VAD
segmenter), recognized, merged into whole sentences, translated sentence by
sentence and laid out as professional subtitles (``rtsubs.cues``), so text on
screen is complete when it appears and never changes.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from .. import cues as cuelib
from ..asr import create_asr
from ..audio.segmenter import Segmenter
from ..audio.vad import create_vad
from ..config import SAMPLE_RATE, AppConfig
from ..languages import canonical_name, same_language
from ..translate import TranslationRequest, create_translator
from . import cache
from .sources import MediaSource, SourceError, decode_range, direct_source, resolve

log = logging.getLogger(__name__)

#: Decode failures in a row before a stream is given up on.
DECODE_ATTEMPTS = 3

#: Seconds of audio per unit of work; the first one is short so the first
#: subtitles appear within a few seconds of pressing play.
CHUNK = 60.0
FIRST_CHUNK = 20.0
#: Audio decoded past the chunk end, so a sentence crossing it is kept whole.
TAIL = 12.0
#: Don't run further ahead of the viewer than this.
AHEAD = 900.0
#: Sentences translated per unit after a language change.
TRANSLATE_BATCH = 8
#: "original" as the target means: show the transcript, untranslated.
ORIGINAL = "original"

Send = Callable[[str, dict], None]

_CJK_TARGETS = ("Japanese", "Chinese", "Cantonese", "Korean")


def _foreign_script(text: str, target: str) -> bool:
    """True when ``text`` is clearly not written in ``target``'s script.

    A recognizer told the wrong language still writes what it hears, but
    labels it with the language it was told -- don't trust the label then.
    """
    letters = [ch for ch in text if ch.isalpha()]
    if not letters or target in _CJK_TARGETS:
        return False
    cjk = sum(1 for ch in letters if ord(ch) >= 0x2E80)
    return cjk / len(letters) > 0.3


@dataclass
class Sentence:
    start: float
    end: float
    text: str
    language: str = ""

    @property
    def key(self) -> str:
        return f"{self.start:.2f}"


@dataclass
class Session:
    sid: str
    page_url: str
    target: str
    spoken: str = ""
    position: float = 0.0
    source: MediaSource | None = None
    duration: float = 0.0
    state: str = "starting"
    message: str = ""
    coverage: list[list[float]] = field(default_factory=list)
    sentences: list[Sentence] = field(default_factory=list)
    translations: dict[str, dict[str, str]] = field(default_factory=dict)
    touched: float = field(default_factory=time.monotonic)
    closed: bool = False
    #: True while the next stretch waits for its audio to download.
    waiting: bool = False
    #: What the player itself fetched, in case the site download fails.
    media_urls: list[str] = field(default_factory=list)
    headers: dict[str, str] = field(default_factory=dict)
    #: Stream addresses that failed, and decode failures in a row.
    failed_urls: set[str] = field(default_factory=set)
    failures: int = 0

    @property
    def live_hint(self) -> str:
        where = "press Start in the app" if self.page_url.startswith("file:") else "use the toolbar button"
        return f"Live captions still work: {where}."

    # -- coverage ---------------------------------------------------------
    def covered_until(self, t: float) -> float:
        """End of the covered stretch containing ``t`` (``t`` if none)."""
        for start, end in self.coverage:
            if start <= t + 0.01 and t < end:
                return end
        return t

    def next_gap(self) -> tuple[float, float] | None:
        """(start, limit) of the next stretch to transcribe, or None.

        Ahead of the viewer first; once everything to the end is done, any
        holes earlier in the video (from joining mid-way), so a saved
        subtitle file is complete.
        """
        ahead = self._gap_from(max(0.0, self.position - 1.0))
        if ahead is not None:
            return ahead if ahead[0] <= self.position + AHEAD else None
        return self._gap_from(0.0)

    def _gap_from(self, t: float) -> tuple[float, float] | None:
        while True:
            start = self.covered_until(t)
            if self.duration and start >= self.duration - 0.5:
                return None
            limit = self.duration or float("inf")
            for s, _ in self.coverage:
                if s > start:
                    limit = min(limit, s)
                    break
            if limit - start >= 1.0:
                return start, limit
            # A sliver between two stretches: nothing to hear there.
            self.add_coverage(start, limit)
            t = limit

    def add_coverage(self, start: float, end: float) -> None:
        spans = sorted(self.coverage + [[start, end]])
        merged: list[list[float]] = []
        for s, e in spans:
            if merged and s <= merged[-1][1] + 0.01:
                merged[-1][1] = max(merged[-1][1], e)
            else:
                merged.append([s, e])
        self.coverage = merged

    def add_sentences(self, new: list[Sentence]) -> list[Sentence]:
        added = []
        for sent in new:
            # Never show the same words twice where two stretches meet.
            if any(min(sent.end, o.end) - max(sent.start, o.start) > 0.3 for o in self.sentences):
                continue
            self.sentences.append(sent)
            added.append(sent)
        self.sentences.sort(key=lambda s: s.start)
        return added

    # -- output -----------------------------------------------------------
    def text_for(self, sentence: Sentence, target: str) -> str | None:
        if target == ORIGINAL:
            return sentence.text
        return self.translations.get(target, {}).get(sentence.key)

    def cues(self) -> list[list]:
        rows = []
        for sent in self.sentences:
            text = self.text_for(sent, self.target)
            if text:
                rows.append((sent.start, sent.end, text))
        language = self.target
        if self.target == ORIGINAL:
            langs = [s.language for s in self.sentences if s.language]
            language = max(set(langs), key=langs.count) if langs else ""
        return [c.as_list() for c in cuelib.layout(rows, language)]

    def ready_until(self) -> float:
        end = self.covered_until(self.position)
        pending = [
            s.start for s in self.sentences
            if self.position <= s.start < end and self.text_for(s, self.target) is None
        ]
        return min(pending) if pending else end

    def snapshot(self) -> dict:
        return {
            "duration": self.duration,
            "title": self.source.title if self.source else "",
            "coverage": self.coverage,
            "sentences": [[s.start, s.end, s.text, s.language] for s in self.sentences],
            "translations": self.translations,
        }

    def restore(self, data: dict) -> None:
        self.coverage = [list(map(float, c)) for c in data.get("coverage", [])]
        self.sentences = [Sentence(float(a), float(b), t, l) for a, b, t, l in data.get("sentences", [])]
        self.translations = {k: dict(v) for k, v in data.get("translations", {}).items()}


class Engine:
    """Owns the models and the worker thread; the server talks to this."""

    def __init__(self, cfg: AppConfig, send: Send, servers=None) -> None:
        self.cfg = cfg
        self._send = send
        self._servers = servers
        self.sessions: dict[str, Session] = {}
        self._cv = threading.Condition()
        self._stop = threading.Event()
        self._asr = None
        self._translator = None
        self._vad = None
        self._models_error = ""
        self._models_lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, name="rtsubs-engine", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._cv:
            self._cv.notify_all()
        self._thread.join(timeout=10)
        for session in list(self.sessions.values()):
            self._close(session)
        for backend in (self._asr, self._translator):
            if backend is not None:
                try:
                    backend.close()
                except Exception:
                    pass

    # -- requests from the browser ------------------------------------------
    def open(
        self,
        sid: str,
        page_url: str,
        media_urls: list[str],
        headers: dict[str, str],
        duration: float,
        position: float,
        target: str,
        spoken: str = "",
    ) -> None:
        old = self.sessions.get(sid)
        if old is not None:
            self._close(old)
        session = Session(sid, page_url, target or self.cfg.translate.target_language,
                          spoken=spoken, position=position, duration=duration,
                          media_urls=list(media_urls), headers=dict(headers))
        session.message = "Finding the video's audio..."
        self.sessions[sid] = session
        self._status(session)
        threading.Thread(
            target=self._resolve, args=(session, media_urls, headers), daemon=True
        ).start()
        self._wake()  # start loading the models meanwhile

    def seek(self, sid: str, position: float) -> None:
        session = self.sessions.get(sid)
        if session is not None:
            moved = abs(position - session.position) > 2
            session.position = position
            session.touched = time.monotonic()
            if moved:
                self._status(session)
                self._wake()

    def set_language(self, sid: str, target: str | None = None, spoken: str | None = None) -> None:
        session = self.sessions.get(sid)
        if session is None:
            return
        if target and target != session.target:
            session.target = target
            self._send(sid, {"type": "cues", "language": target, "cues": session.cues()})
        if spoken is not None and spoken != session.spoken:
            # Recognition in a different language means starting over.
            session.spoken = spoken
            session.coverage, session.sentences, session.translations = [], [], {}
            self._send(sid, {"type": "cues", "language": session.target, "cues": []})
        session.touched = time.monotonic()
        self._status(session)
        self._wake()

    def close(self, sid: str) -> None:
        session = self.sessions.pop(sid, None)
        if session is not None:
            self._close(session)

    def cues_for(self, sid: str) -> list[list]:
        session = self.sessions.get(sid)
        return session.cues() if session else []

    # -- internals ----------------------------------------------------------
    def _close(self, session: Session) -> None:
        session.closed = True
        if session.source is not None:
            self._save(session)
            session.source.close()

    def _wake(self) -> None:
        with self._cv:
            self._cv.notify_all()

    def _status(self, session: Session) -> None:
        tier = session.source.describe() if session.source else ""
        self._send(session.sid, {
            "type": "status",
            "state": session.state,
            "message": session.message,
            "tier": tier,
            "title": session.source.title if session.source else "",
            "duration": session.duration,
            "ready_until": round(session.ready_until(), 2),
            "language": session.target,
        })

    def _resolve(self, session: Session, media_urls: list[str], headers: dict[str, str]) -> None:
        try:
            source = resolve(session.page_url, media_urls, headers, session.duration)
        except SourceError as exc:
            session.state = "unsupported"
            session.message = f"Couldn't read this video's audio ({exc}). {session.live_hint}"
            self._status(session)
            return
        except Exception as exc:  # noqa: BLE001 - reported to the user
            log.exception("could not resolve %s", session.page_url)
            session.state, session.message = "error", str(exc)
            self._status(session)
            return
        if session.closed:
            source.close()
            return
        session.source = source
        session.duration = source.duration or session.duration
        cached = cache.load(f"{source.cache_key}|{session.spoken}")
        if cached:
            session.restore(cached)
            self._send(session.sid, {"type": "cues", "language": session.target, "cues": session.cues()})
        session.state, session.message = "working", ""
        self._status(session)
        self._wake()

    def _save(self, session: Session) -> None:
        if session.source is not None and session.sentences:
            cache.save(f"{session.source.cache_key}|{session.spoken}", session.snapshot())

    def ensure_models(self) -> tuple[bool, str]:
        """Make sure the models are loaded (any thread): (ok, error)."""
        ok = self._ensure_models()
        return ok, self._models_error

    def _ensure_models(self) -> bool:
        with self._models_lock:
            return self._load_models()

    def _load_models(self) -> bool:
        if self._asr is not None:
            return True
        from .. import components

        gaps = components.missing(self.cfg, browser=True)
        if all(s.page_url.startswith("file:") for s in list(self.sessions.values())):
            gaps = [c for c in gaps if c.id not in ("yt-dlp", "deno")]  # only for websites
        if gaps:
            self._models_error = (
                "Open Realtime Subtitles > Models... and download: "
                + ", ".join(c.label for c in gaps)
            )
            return False
        try:
            if self._servers is not None:
                self._broadcast("loading", "Loading the speech and translation models...")
                self._servers.ensure(self.cfg)
            asr = create_asr(self.cfg.asr)
            ok, detail = asr.health()
            if not ok:
                raise RuntimeError(detail)
            self._translator = create_translator(self.cfg.translate)
            self._vad = create_vad(self.cfg.vad)
            self._asr = asr
            self._models_error = ""
            return True
        except Exception as exc:  # noqa: BLE001 - reported to the user
            log.exception("models not ready")
            self._models_error = f"Models not ready: {exc}"
            return False

    def _reload_if_gone(self) -> None:
        """The model servers may belong to the desktop app, which was closed."""
        for backend in (self._asr, self._translator):
            if backend is not None and not backend.health()[0]:
                log.warning("a model server is gone; loading the models again")
                with self._models_lock:
                    self._asr = None
                return

    def _broadcast(self, state: str, message: str) -> None:
        for session in list(self.sessions.values()):
            if session.source is not None:
                session.state, session.message = state, message
                self._status(session)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                did_work = self._step()
            except Exception:  # noqa: BLE001 - keep serving other videos
                log.exception("pre-generation step failed")
                did_work = False
                self._reload_if_gone()
            if not did_work:
                with self._cv:
                    self._cv.wait(1.0)

    def _step(self) -> bool:
        if not self.sessions:
            return False
        # Load the models while the video's stream is still being found.
        if not self._ensure_models():
            for session in list(self.sessions.values()):
                if session.source is not None and session.message != self._models_error:
                    session.state, session.message = "error", self._models_error
                    self._status(session)
            return False
        ready = [s for s in self.sessions.values() if s.source is not None and not s.closed]
        if not ready:
            return False
        # The video the viewer touched last comes first.
        for session in sorted(ready, key=lambda s: -s.touched):
            if self._translate_pending(session) or self._transcribe_next(session):
                return True
            if session.source is None:
                continue  # its download failed; the error is already shown
            state, message = (
                ("downloading", "Downloading the audio...") if session.waiting else ("ready", "")
            )
            if (session.state, session.message) != (state, message):
                session.state, session.message = state, message
                self._status(session)
        return False

    def _translate_pending(self, session: Session) -> bool:
        if session.target == ORIGINAL:
            return False
        done = session.translations.setdefault(session.target, {})
        window_end = session.position + AHEAD
        todo = [s for s in session.sentences
                if s.key not in done and session.position - 30 <= s.start <= window_end]
        if not todo:
            return False
        todo.sort(key=lambda s: (s.start < session.position - 2, abs(s.start - session.position)))
        session.state, session.message = "working", ""
        self._translate(session, todo[:TRANSLATE_BATCH], session.target)
        self._publish(session)
        return True

    def _transcribe_next(self, session: Session) -> bool:
        gap = session.next_gap()
        if gap is None:
            return False
        start, limit = gap
        urgent = start - session.position < 10
        length = min((FIRST_CHUNK if urgent else CHUNK), limit - start)
        available = session.source.available_seconds()
        session.waiting = available < min(start + length, session.duration or start + length)
        if session.waiting:
            download = session.source.download
            if download is not None and download.error:
                self._source_failed(session, f"the download failed: {download.error}")
            return False
        session.state, session.message = "working", ""

        reaches_end = bool(session.duration) and start + length >= session.duration - 0.5
        decode_len = min(length + TAIL, limit - start, max(0.0, available - start))
        try:
            audio = decode_range(session.source, start, decode_len)
        except SourceError as exc:
            session.failures += 1
            log.warning("reading %s failed (%d): %s", session.source.url[:120], session.failures, exc)
            if session.failures >= DECODE_ATTEMPTS:
                self._source_failed(session, str(exc))
            return False
        session.failures = 0
        segments = self._segment(audio)
        kept = [s for s in segments if s.start_time < length or reaches_end]
        end = start + length
        if reaches_end or audio.size / SAMPLE_RATE < decode_len - 1.0:
            end = session.duration or start + audio.size / SAMPLE_RATE
        for seg in kept:
            end = max(end, start + seg.start_time + seg.duration)
        end = min(end, limit)

        # The extension has its own spoken-language setting ("" = detect);
        # the desktop app's choice is for whatever it was last captioning.
        language = session.spoken
        pieces = []
        for seg in kept:
            if session.closed:
                return True
            transcript = self._asr.transcribe(seg.audio, language=language,
                                              context=self.cfg.asr.context_prompt)
            text = transcript.text.strip()
            if text:
                pieces.append(cuelib.Segment(
                    start + seg.start_time, start + seg.start_time + seg.duration, text,
                    canonical_name(transcript.language, default=""),
                ))
        new = session.add_sentences([
            Sentence(m.start, m.end, m.text, m.language) for m in cuelib.merge_segments(pieces)
        ])
        if session.target != ORIGINAL:
            self._translate(session, new, session.target)
        session.add_coverage(start, end)
        self._save(session)
        self._publish(session)
        return True

    def _source_failed(self, session: Session, error: str) -> None:
        """Move on to another stream the player loaded, or give up and say so."""
        old = session.source
        log.warning("giving up on %s: %s", old.url[:120], error)
        if old.tier == "direct":
            session.failed_urls.add(old.url)
        remaining = [u for u in session.media_urls
                     if u.startswith(("http://", "https://")) and u not in session.failed_urls]
        problems: list[str] = []
        replacement = direct_source(remaining, session.headers, session.duration,
                                    old.cache_key, problems, title=old.title)
        session.failures = 0
        session.waiting = False
        if replacement is not None:
            session.source = replacement
            self._status(session)  # the popup shows which source is used
        else:
            session.state = "error"
            session.message = f"Couldn't read this video's audio ({error}). {session.live_hint}"
            session.source = None
            self._status(session)
        old.close()

    def _segment(self, audio):
        segmenter = Segmenter(self._vad, self.cfg.vad, self.cfg.segmenter)
        segmenter.reset()
        out = []
        for i in range(0, audio.size, 512):
            out += [s for s in segmenter.feed(audio[i : i + 512]) if s.is_final]
        return out + segmenter.flush()

    def _translate(self, session: Session, sentences: list[Sentence], target: str) -> None:
        done = session.translations.setdefault(target, {})
        for sent in sorted(sentences, key=lambda s: s.start):
            if session.closed or session.target != target:
                return
            if (
                self.cfg.translate.skip_if_target
                and same_language(sent.language, target)
                and not _foreign_script(sent.text, target)
            ):
                done[sent.key] = sent.text
                continue
            before = [s for s in session.sentences if s.start < sent.start and s.key in done]
            history = tuple((s.text, done[s.key]) for s in before[-self.cfg.translate.history_turns:])
            try:
                result = self._translator.translate(TranslationRequest(
                    text=sent.text, source_language=sent.language,
                    target_language=target, history=history, is_final=True,
                ))
                done[sent.key] = result.text or sent.text
            except Exception as exc:  # noqa: BLE001 - keep the transcript instead
                if not self._translator.health()[0]:
                    raise  # not this sentence's fault: try again once it's back
                log.warning("translation failed, showing the transcript: %s", exc)
                done[sent.key] = sent.text

    def _publish(self, session: Session) -> None:
        self._send(session.sid, {"type": "cues", "language": session.target, "cues": session.cues()})
        self._status(session)
