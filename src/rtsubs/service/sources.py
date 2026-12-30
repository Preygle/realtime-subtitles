"""Find a stream the service can read ahead of the viewer.

A page plays video in one of several ways, and the service adapts to each:

1. **Site extractor (yt-dlp).** For the ~1,800 sites yt-dlp knows (YouTube,
   Vimeo, Twitch VODs, Dailymotion...) yt-dlp downloads the audio track in
   the background -- in chunks, which is how it avoids the speed limits
   sites put on a single long download -- and audio is decoded from the
   growing file. A low-bitrate audio track is plenty for speech recognition:
   an hour is about 25 MB.
2. **Direct media.** Otherwise the browser tells us what the player itself
   fetched: a progressive MP4/WebM file, or an HLS (.m3u8) or DASH (.mpd)
   playlist. ffmpeg reads it with the page's Referer and User-Agent and can
   seek anywhere in it.

DRM-protected streams (Netflix, Prime Video, Disney+...) are never read: the
extension detects them and doesn't ask.

``decode_range`` turns any of these into 16 kHz mono audio for one time range.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from urllib.request import url2pathname

import numpy as np
import requests

from ..components import find_tool
from ..config import DATA_ROOT, SAMPLE_RATE
from ..offline import find_ffmpeg

log = logging.getLogger(__name__)

#: Windows: don't flash a console window for each helper process.
_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
#: Durations differing by more than this mean yt-dlp found a different video.
_DURATION_SLACK = 3.0
#: Speech recognition needs 16 kHz mono; ~50-100 kbps audio is plenty and
#: downloads several times faster than the best track.
_AUDIO_FORMAT = "ba[abr<=96]/ba/b"
#: yt-dlp extractors that read any page's <video> tags rather than one site.
_PAGE_EXTRACTORS = frozenset({"generic", "html5mediaembed"})
DOWNLOAD_DIR = DATA_ROOT / "cache" / "media"
DOWNLOAD_ATTEMPTS = 3


class SourceError(RuntimeError):
    """No readable stream was found for the page."""


class SiteDownload:
    """yt-dlp downloading a page's audio track to a local file."""

    def __init__(self, page_url: str, folder: Path = DOWNLOAD_DIR) -> None:
        exe = find_tool("yt-dlp")
        if not exe:
            raise SourceError("yt-dlp is not installed (Models window)")
        folder.mkdir(parents=True, exist_ok=True)
        name = hashlib.sha1(page_url.encode("utf-8")).hexdigest()[:16]
        self.path = folder / f"{name}.audio"
        self.info: dict | None = None
        self.downloaded = 0
        self.total = 0
        self.finished = False
        self.error = ""
        self._info_ready = threading.Event()

        cmd = [
            exe, "-f", _AUDIO_FORMAT, "--no-playlist", "--playlist-items", "1",
            "--no-part", "--force-overwrites", "--newline", "--no-warnings",
            "--fixup", "never",  # ffmpeg reads the raw download fine; the repair needs a known extension
            "-O", "video:%()j", "--no-simulate", "--progress",
            "--progress-template",
            "download:PROGRESS %(progress.downloaded_bytes)s %(progress.total_bytes)s "
            "%(progress.total_bytes_estimate)s",
            "-o", str(self.path),
        ]
        runtime = find_tool("deno")
        if runtime:
            kind = "node" if Path(runtime).stem.lower() == "node" else "deno"
            cmd += ["--js-runtimes", f"{kind}:{runtime}"]
        self._cmd = cmd
        self._page_url = page_url
        self._closed = False
        self._proc = self._launch()
        threading.Thread(target=self._read, name="rtsubs-ytdlp", daemon=True).start()

    def _launch(self) -> subprocess.Popen:
        return subprocess.Popen(
            [*self._cmd, "--", self._page_url],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_NO_WINDOW,
        )

    def _read(self) -> None:
        for attempt in range(1, DOWNLOAD_ATTEMPTS + 1):
            code, error = self._read_one()
            if code == 0 and self.info is not None:
                self.finished = True
                self.downloaded = self.total = max(self.total, self.path.stat().st_size)
                break
            # Sites sometimes refuse one stream address (HTTP 403); a fresh run
            # gets new ones. No video info at all means there's no video.
            if self.info is None or self._closed or attempt == DOWNLOAD_ATTEMPTS:
                self.error = error or f"yt-dlp exited with code {code}"
                break
            log.info("yt-dlp download failed (%s); retrying", error)
            if "403" in error and "--http-chunk-size" not in self._cmd:
                # Some servers (Bilibili) only serve pieces, the way players ask.
                self._cmd += ["--http-chunk-size", "1M"]
            self.downloaded = 0
            self._proc = self._launch()
        self._info_ready.set()

    def _read_one(self) -> tuple[int, str]:
        last_error = ""
        assert self._proc.stdout is not None
        for line in self._proc.stdout:
            line = line.strip()
            if line.startswith("{") and self.info is None:
                try:
                    self.info = json.loads(line)
                except json.JSONDecodeError:
                    pass
                self._info_ready.set()
            elif line.startswith("PROGRESS"):
                parts = line.split()[1:]
                numbers = [int(float(p)) for p in parts if p not in ("NA", "None")]
                if numbers:
                    self.downloaded = numbers[0]
                    self.total = max(numbers[1:] or [self.total])
            elif line.startswith("ERROR"):
                last_error = line.removeprefix("ERROR: ")
        return self._proc.wait(), last_error

    def wait_info(self, timeout: float = 60) -> dict | None:
        """The video's details once yt-dlp has them; None if it found none."""
        self._info_ready.wait(timeout)
        return self.info

    def available_seconds(self, duration: float) -> float:
        """How much of the audio is on disk, in seconds (approximate)."""
        if self.finished:
            return float("inf")
        if not self.total or not duration:
            return 0.0
        # Audio tracks are close to constant bitrate; stay a little behind
        # the estimate so a decode never hits the end of the file.
        return max(0.0, duration * self.downloaded / self.total - 10.0)

    def close(self) -> None:
        self._closed = True
        if self._proc.poll() is None:
            self._proc.kill()
            try:
                self._proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        for _ in range(10):
            try:
                self.path.unlink(missing_ok=True)
                return
            except PermissionError:  # an ffmpeg still reading it
                time.sleep(0.3)


@dataclass
class MediaSource:
    #: "site" (yt-dlp), "direct" (what the player fetched) or "file" (on this PC).
    tier: str
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    duration: float = 0.0
    #: Identifies the video across visits, for the cache.
    cache_key: str = ""
    title: str = ""
    download: SiteDownload | None = None
    #: An HLS playlist (decoded with lenient segment rules, see decode_range).
    hls: bool = False

    def describe(self) -> str:
        if self.tier == "site":
            return "site extractor (whole video)"
        if self.tier == "file":
            return "file on this PC"
        return "direct stream"

    def available_seconds(self) -> float:
        """Up to where audio can be decoded right now."""
        if self.download is not None:
            return self.download.available_seconds(self.duration)
        return float("inf")

    def close(self) -> None:
        if self.download is not None:
            self.download.close()


def resolve(
    page_url: str,
    media_urls: list[str],
    headers: dict[str, str],
    duration: float,
) -> MediaSource:
    """Pick the best readable stream for a page's video."""
    if urlsplit(page_url).scheme == "file":
        return _from_file(page_url)
    problems: list[str] = []
    try:
        source = _from_site(page_url, duration)
        if source is not None:
            return source
    except SourceError as exc:
        problems.append(str(exc))

    candidates = [u for u in media_urls if urlsplit(u).scheme in ("http", "https")]
    source = direct_source(candidates, headers, duration,
                           f"{_strip(page_url)}|{round(duration)}", problems)
    if source is not None:
        return source
    if not candidates:
        problems.append("the player's stream address isn't visible to the extension")
    raise SourceError("; ".join(problems))


def _from_file(url: str) -> MediaSource:
    """A video on this PC, played by a desktop player or opened in the browser."""
    path = Path(url2pathname(url.split(":", 1)[1].split("#")[0].split("?")[0]))
    try:
        stat = path.stat()
    except OSError:
        raise SourceError(f"{path.name} can't be opened") from None
    info = _header(str(path))
    if ": Audio:" not in info:
        raise SourceError("the file has no sound" if info else "ffmpeg is not installed (Models window)")
    return MediaSource(tier="file", url=str(path), duration=_header_duration(info), title=path.stem,
                       cache_key=f"{path}|{stat.st_size}|{int(stat.st_mtime)}")


def direct_source(urls: list[str], headers: dict[str, str], duration: float,
                  cache_key: str, problems: list[str], title: str = "") -> MediaSource | None:
    """The first of the player's stream addresses that serves media."""
    for url in urls:
        kind = _probe(url, headers)
        problem = kind[4:] if kind.startswith("bad:") else (
            # Pages also load sound effects, previews and video-only tracks.
            _media_problem(url, headers, duration, hls=kind == "hls"))
        if problem:
            log.info("skipping %s: %s", url[:120], problem)
            problems.append(problem)
            continue
        log.info("reading the player's stream (%s): %s", kind, url[:160])
        return MediaSource(tier="direct", url=url, headers=dict(headers), duration=duration,
                           cache_key=cache_key, title=title, hls=kind == "hls")
    return None


def _probe(url: str, headers: dict[str, str]) -> str:
    """"hls", "media", or "bad:<reason>" for a stream address the player used."""
    try:
        with requests.get(url, headers={**headers, "Range": "bytes=0-2047"},
                          stream=True, timeout=15) as r:
            if r.status_code >= 400:
                return f"bad:the stream refused the request (HTTP {r.status_code})"
            head = next(r.iter_content(2048), b"")
            kind = r.headers.get("Content-Type", "").lower()
    except requests.RequestException as exc:
        return f"bad:the stream could not be reached ({type(exc).__name__})"
    text = head.lstrip()[:16].lower()
    if text.startswith(b"#extm3u"):
        return "hls"
    if "html" in kind or text.startswith((b"<!doctype", b"<html")):
        # Typically a bot check or an error page instead of the video.
        return "bad:the stream returned a web page instead of video"
    return "media"


def _header(url: str, headers: dict[str, str] | None = None, hls: bool = False) -> str:
    """What ffmpeg says about a file or stream; "" if it can't say."""
    exe = find_ffmpeg()
    if not exe:
        return ""  # decode_range reports the missing ffmpeg
    cmd = [exe, "-hide_banner", "-nostdin"]
    if hls:
        cmd += _lenient_hls_options(exe)
    if headers:
        cmd += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in headers.items())]
    try:
        return subprocess.run(cmd + ["-i", url], capture_output=True, timeout=30,
                              creationflags=_NO_WINDOW).stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return ""


def _header_duration(info: str) -> float:
    found = re.search(r"Duration: (\d+):(\d\d):(\d\d(?:\.\d+)?)", info)
    if not found:
        return 0.0
    h, m, sec = found.groups()
    return int(h) * 3600 + int(m) * 60 + float(sec)


def _media_problem(url: str, headers: dict[str, str], duration: float, hls: bool = False) -> str:
    """Why this can't be the video's sound, or "" if it has sound of the right length."""
    info = _header(url, headers, hls)
    if not info:
        return ""  # slow to answer, not wrong: let decoding decide
    streams = [line for line in info.splitlines() if line.strip().startswith("Stream #")]
    if not streams:
        return "the stream could not be opened"
    if not any(": Audio:" in line for line in streams):
        return "the stream has no sound (a video-only track)"
    found = _header_duration(info)
    if found and duration:
        if abs(found - duration) > max(_DURATION_SLACK, duration * 0.02):
            return f"a different clip ({found:.0f} s long, the video is {duration:.0f} s)"
    return ""


@lru_cache(maxsize=4)
def _lenient_hls_options(ffmpeg: str) -> tuple[str, ...]:
    """ffmpeg options that accept HLS segments named like other files.

    Many sites disguise segments as .css/.jpg/.webp to dodge filters; since
    ffmpeg 7.1 the HLS reader refuses those unless told otherwise. Older
    builds don't know the options, so ask the build which it has.
    """
    try:
        out = subprocess.run([ffmpeg, "-hide_banner", "-h", "demuxer=hls"], capture_output=True,
                             text=True, timeout=15, creationflags=_NO_WINDOW).stdout
    except (OSError, subprocess.SubprocessError):
        return ()
    opts: list[str] = []
    if "allowed_extensions" in out:
        opts += ["-allowed_extensions", "ALL"]
    if "extension_picky" in out:
        opts += ["-extension_picky", "0"]
    return tuple(opts)


def _strip(url: str) -> str:
    """The URL without its fragment, which never changes the video."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))


def _from_site(page_url: str, duration: float) -> MediaSource | None:
    if urlsplit(page_url).scheme not in ("http", "https"):
        return None
    # yt-dlp doesn't know the translated pages Bilibili redirects to.
    page_url = re.sub(r"^(https?://www\.bilibili\.com)/en/", r"\1/", page_url)
    download = SiteDownload(page_url)
    info = download.wait_info()
    if info is None:
        download.close()
        # "Unsupported URL" is the normal answer for most sites.
        if not download.error or "Unsupported URL" in download.error:
            return None
        raise SourceError(f"yt-dlp: {download.error}")
    if info.get("is_live"):
        download.close()
        raise SourceError("live streams can't be read ahead")

    found = float(info.get("duration") or 0)
    generic = (info.get("extractor_key") or "").lower() == "generic"
    wrong_clip = duration and found and abs(found - duration) > _DURATION_SLACK
    if generic and (wrong_clip or info.get("ext") in ("html", "unknown_video")):
        # It picked a different video on the page, or the page itself.
        download.close()
        return None
    extractor = info.get("extractor_key") or "site"
    title = info.get("title") or ""
    if extractor.lower() in _PAGE_EXTRACTORS or not info.get("id"):
        # These name videos after the page ("index-1"): not unique across sites.
        key = f"{_strip(page_url)}|{round(found or duration)}"
        title = re.sub(r" \(\d+\)$", "", title)  # "Page title (1)": the 1st video on it
    else:
        key = f"{extractor}:{info['id']}"  # same video from any URL or embed
    return MediaSource(
        tier="site",
        url=str(download.path),
        duration=found or duration,
        cache_key=key,
        title=title,
        download=download,
    )


def decode_range(
    source: MediaSource, start: float, seconds: float, ffmpeg: str | None = None
) -> np.ndarray:
    """Decode ``seconds`` of audio from ``start`` to 16 kHz mono float32."""
    exe = ffmpeg or find_ffmpeg()
    if not exe:
        raise SourceError("ffmpeg is not installed (Models window)")
    cmd = [exe, "-nostdin", "-loglevel", "error"]
    if source.url.startswith(("http://", "https://")):
        cmd += ["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "4"]
        if source.headers:
            cmd += ["-headers", "".join(f"{k}: {v}\r\n" for k, v in source.headers.items())]
    if source.hls:
        cmd += list(_lenient_hls_options(exe))
    # -ss before -i seeks in the container (fast: HTTP ranges, playlist index).
    cmd += ["-ss", f"{max(0.0, start):.3f}", "-i", source.url, "-t", f"{seconds:.3f}",
            "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "-"]
    try:
        result = subprocess.run(
            cmd, capture_output=True, timeout=max(90.0, seconds * 3), creationflags=_NO_WINDOW
        )
    except subprocess.TimeoutExpired:
        raise SourceError("reading the stream timed out") from None
    if result.returncode != 0 and not result.stdout:
        lines = result.stderr.decode("utf-8", "replace").strip().splitlines()
        raise SourceError(f"ffmpeg could not read the stream: {lines[-1] if lines else '?'}")
    pcm = np.frombuffer(result.stdout[: len(result.stdout) // 2 * 2], dtype="<i2")
    return pcm.astype(np.float32) / 32768.0
