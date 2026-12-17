"""Professional subtitle layout for pre-generated subtitles.

When the audio is processed before it plays, every line can be laid out the
way broadcast subtitles are, instead of appearing word by word. The rules
follow the Netflix Timed Text Style Guide:

* at most two lines, each at most 42 characters (16 for Chinese and Korean,
  13 for Japanese), with the break placed where it reads naturally -- after
  punctuation, never straight after "the" or "of" -- and lines kept balanced;
* each subtitle stays up at least 5/6 s and at most 7 s, and long enough to
  read (a characters-per-second limit) when the next line leaves room;
* subtitles never overlap, keep a 2-frame gap, and tiny gaps are closed so
  the text doesn't blink.

Speech is first merged into whole sentences (``merge_segments``) so the
translator never sees a fragment; each translated sentence is then cut into
subtitles (``layout``), sharing out its time by length.
"""

from __future__ import annotations

from dataclasses import dataclass

#: Netflix uses 24 fps for frame-based rules.
FRAME = 1 / 24
MIN_GAP = 2 * FRAME
#: Gaps shorter than this are closed down to MIN_GAP.
CLOSE_GAP = 0.5
MIN_DURATION = 5 / 6
MAX_DURATION = 7.0
MAX_LINES = 2

_LINE_CHARS = {"Japanese": 13, "Chinese": 16, "Cantonese": 16, "Korean": 16}
_READING_CPS = {"Japanese": 7.0, "Chinese": 9.0, "Cantonese": 9.0, "Korean": 12.0}
DEFAULT_LINE_CHARS = 42
DEFAULT_CPS = 20.0

_TERMINAL = "。．.!?！？…"
_SOFT = ",，、;；:："
#: A line should not end on one of these: they belong with the next word.
_DANGLING = frozenset(
    "a an the of to in on at by for from with into onto about as and or but nor "
    "my your his her its our their this that these those i we you he she they "
    "is are was were be not no".split()
)
#: A line may start with one of these: they open a new phrase.
_PHRASE_START = frozenset(
    "and but or so because when while if although though which who that where "
    "after before until since than".split()
)


#: Japanese particles: a natural place to end a line.
_JA_PARTICLES = frozenset("はがをにでともへやねよのて")
#: Small kana and the long-vowel mark can't start a line.
_NO_LINE_START = frozenset("ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮー")


@dataclass
class Segment:
    """Recognized speech: one or more VAD segments, in media seconds."""

    start: float
    end: float
    text: str
    language: str = ""


@dataclass
class Cue:
    start: float
    end: float
    text: str

    def as_list(self) -> list:
        return [round(self.start, 3), round(self.end, 3), self.text]


def line_chars(language: str) -> int:
    return _LINE_CHARS.get(language, DEFAULT_LINE_CHARS)


def reading_cps(language: str) -> float:
    return _READING_CPS.get(language, DEFAULT_CPS)


def _spaced(text: str) -> bool:
    return " " in text.strip()


def _content(text: str) -> int:
    return sum(1 for ch in text if not ch.isspace())


# ---------------------------------------------------------------- merging
def merge_segments(
    segments: list[Segment], max_gap: float = 0.6, max_duration: float = 10.0
) -> list[Segment]:
    """Join speech fragments into sentences before they are translated.

    A pause can split one sentence across VAD segments ("が" / "欲しくて"), and a
    translator given a fragment invents its own ending. Consecutive segments
    are joined when the pause between them is short and the first one doesn't
    finish a sentence, or is too short to stand on its own.
    """
    merged: list[Segment] = []
    for seg in segments:
        text = seg.text.strip()
        if not text:
            continue
        if merged:
            prev = merged[-1]
            # A short leading fragment ("が。") belongs to what follows; a
            # short reply after a finished sentence ("Yes.") stands alone.
            short = _content(prev.text) < 6
            open_ended = prev.text.rstrip()[-1:] not in _TERMINAL
            if (
                seg.start - prev.end <= max_gap
                and seg.end - prev.start <= max_duration
                and (open_ended or short)
            ):
                head = prev.text.rstrip()
                # The recognizer ends every segment with a full stop; a short
                # fragment joined to the next is really mid-sentence.
                if not open_ended and _content(head) < 6:
                    head = head[:-1] + ("、" if not _spaced(head + text) else ",")
                sep = " " if _spaced(head) or _spaced(text) else ""
                merged[-1] = Segment(prev.start, seg.end, f"{head}{sep}{text}", prev.language)
                continue
        merged.append(Segment(seg.start, seg.end, text, seg.language))
    return merged


# ---------------------------------------------------------------- line breaks
def _break_cost(first: str, second: str, limit: int) -> float:
    a, b = first.rstrip(), second.lstrip()
    if not a or not b or len(a) > limit or len(b) > limit:
        return float("inf")
    cost = abs(len(a) - len(b))
    # Netflix prefers a bottom-heavy pyramid when the lines can't be equal.
    if len(a) > len(b):
        cost += 2
    last = a.rsplit(" ", 1)[-1].lower().strip("\"'")
    if a[-1] in _TERMINAL or a[-1] in _SOFT:
        cost -= 12
    elif last in _DANGLING:
        cost += 25
    if b.split()[0].lower() in _PHRASE_START:
        cost -= 6
    if " " not in first + second:
        # Unspaced scripts: break after a particle, never inside a word.
        if a[-1] in _JA_PARTICLES:
            cost -= 6
        if b[0] in _NO_LINE_START or a[-1] in "っッ":
            cost += 25
    return cost


def wrap(text: str, limit: int) -> list[str]:
    """Break ``text`` into at most two lines of ``limit`` characters.

    Returns one line when it fits. Text too long for two lines is returned
    as best-effort two lines; ``layout`` makes sure that doesn't happen.
    """
    text = " ".join(text.split()) if _spaced(text) else text.strip()
    if len(text) <= limit:
        return [text]
    if _spaced(text):
        points = [i for i, ch in enumerate(text) if ch == " "]
    else:
        # Unspaced scripts can break between any two characters, but not
        # before closing punctuation.
        points = [i for i in range(1, len(text)) if text[i] not in _TERMINAL + _SOFT + "」』）)"]
    best, best_cost = None, float("inf")
    for i in points:
        cost = _break_cost(text[:i], text[i:], limit)
        if cost < best_cost:
            best, best_cost = i, cost
    if best is None:
        mid = len(text) // 2
        best = min(points, key=lambda i: abs(i - mid)) if points else mid
    return [text[:best].rstrip(), text[best:].lstrip()]


# ---------------------------------------------------------------- splitting
def _pieces(text: str, capacity: int) -> list[str]:
    """Split a sentence into subtitle-sized pieces of at most ``capacity``."""
    text = text.strip()
    if len(text) <= capacity:
        return [text]
    spaced = _spaced(text)
    # Prefer sentence ends, then clause punctuation, then word gaps.
    for marks in (_TERMINAL, _SOFT):
        cuts = [i + 1 for i, ch in enumerate(text[:-1]) if ch in marks]
        cuts = [c for c in cuts if 0 < c < len(text)]
        if cuts:
            mid = len(text) / 2
            cut = min(cuts, key=lambda c: abs(c - mid))
            # Only take it if both halves are worth a subtitle of their own.
            if min(cut, len(text) - cut) >= capacity // 4:
                return _pieces(text[:cut], capacity) + _pieces(text[cut:], capacity)
    n = -(-len(text) // capacity)  # pieces needed
    target = len(text) / n
    if spaced:
        gaps = [i for i, ch in enumerate(text) if ch == " "]
        cut = min(gaps, key=lambda i: abs(i - target)) if gaps else int(target)
    else:
        cut = int(round(target))
    return _pieces(text[:cut], capacity) + _pieces(text[cut:], capacity)


def layout(
    sentences: list[tuple[float, float, str]],
    language: str = "English",
    max_cps: float | None = None,
) -> list[Cue]:
    """Turn timed sentences into professional subtitles.

    ``sentences`` are (start, end, text) in media seconds, in any order, in
    the subtitle language.
    """
    limit = line_chars(language)
    capacity = limit * MAX_LINES
    cps = max_cps or reading_cps(language)

    cues: list[Cue] = []
    for start, end, text in sorted(sentences, key=lambda s: s[0]):
        text = text.strip()
        if not text or end <= start:
            continue
        pieces = _pieces(text, capacity)
        total = sum(len(p) for p in pieces) or 1
        t = start
        for piece in pieces:
            share = (end - start) * len(piece) / total
            cues.append(Cue(t, t + share, "\n".join(wrap(piece, limit))))
            t += share
    return _fix_timing(cues, cps)


def _fix_timing(cues: list[Cue], cps: float) -> list[Cue]:
    for i, cue in enumerate(cues):
        nxt = cues[i + 1].start if i + 1 < len(cues) else float("inf")
        want = max(MIN_DURATION, _content(cue.text) / cps)
        if cue.end - cue.start < want:
            cue.end = cue.start + want  # trimmed against the next cue below
        cue.end = min(cue.end, cue.start + MAX_DURATION)
        if nxt - cue.end < CLOSE_GAP:
            cue.end = nxt - MIN_GAP
        # Too little room before the next line: keep the minimum on screen
        # by starting a touch early rather than flashing it.
        if cue.end - cue.start < MIN_DURATION and i > 0:
            prev_end = cues[i - 1].end
            cue.start = max(prev_end + MIN_GAP, cue.end - MIN_DURATION)
        if cue.end <= cue.start:
            cue.end = cue.start + FRAME
    return cues


# ---------------------------------------------------------------- files
def _stamp(seconds: float, sep: str) -> str:
    ms = int(round(max(0.0, seconds) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def to_srt(cues: list[Cue]) -> str:
    return "".join(
        f"{i}\n{_stamp(c.start, ',')} --> {_stamp(c.end, ',')}\n{c.text}\n\n"
        for i, c in enumerate(cues, 1)
    )


def to_vtt(cues: list[Cue]) -> str:
    body = "".join(
        f"{_stamp(c.start, '.')} --> {_stamp(c.end, '.')}\n{c.text}\n\n" for c in cues
    )
    return "WEBVTT\n\n" + body

