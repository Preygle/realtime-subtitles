"""Downloadable parts of the app: the llama.cpp runtime, models and ffmpeg.

The installer ships only the app itself. Everything large is fetched from
inside the app (the Models window) on first run, so the download is visible,
resumable and optional where possible.

Each component knows where it comes from, where it goes, and when it is
needed: the runtime, VAD and speech-recognition model always; a translator
model only when that translator is selected; ffmpeg only for subtitling video
files; yt-dlp and a JavaScript runtime only for the browser extension.
"""

from __future__ import annotations

import logging
import os
import shutil
import threading
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import requests

from .config import DATA_ROOT, MODELS_DIR, AppConfig

log = logging.getLogger(__name__)

RUNTIME_DIR = DATA_ROOT / "runtime"

#: Pinned so the app's behaviour can't change under users; tested with R2T2.
LLAMA_CPP_BUILD = "b12818"

_HF = "https://huggingface.co"


@dataclass(frozen=True)
class Component:
    id: str
    label: str
    #: What it is for, shown in the Models window.
    purpose: str
    url: str
    #: Approximate download size, for display before the download starts.
    size_mb: int
    #: File name in MODELS_DIR, or for archives the folder in RUNTIME_DIR.
    target: str
    #: For archives: the executable that must exist after extraction.
    executable: str = ""

    @property
    def is_archive(self) -> bool:
        return self.url.endswith(".zip")

    @property
    def path(self) -> Path:
        tool = self.is_archive or self.target.endswith(".exe")
        return (RUNTIME_DIR if tool else MODELS_DIR) / self.target

    def installed(self) -> bool:
        if self.is_archive:
            return find_in(self.path, self.executable) is not None
        return self.path.is_file()


COMPONENTS: tuple[Component, ...] = (
    Component(
        "llama-runtime",
        "llama.cpp runtime (Vulkan)",
        "Runs the models on your GPU (AMD, NVIDIA or Intel)",
        f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_CPP_BUILD}/"
        f"llama-{LLAMA_CPP_BUILD}-bin-win-vulkan-x64.zip",
        39,
        "llama.cpp",
        "llama-server.exe",
    ),
    Component(
        "vad",
        "Silero VAD",
        "Detects when someone is speaking",
        "https://github.com/snakers4/silero-vad/raw/master/src/silero_vad/data/silero_vad.onnx",
        2,
        "silero_vad.onnx",
    ),
    Component(
        "asr",
        "Confucius4-R2T2 speech recognition",
        "Turns speech into text (30 languages)",
        f"{_HF}/netease-youdao/Confucius4-R2T2-GGUF/resolve/main/Confucius4-R2T2-Q8_0.gguf",
        1834,
        "Confucius4-R2T2-Q8_0.gguf",
    ),
    Component(
        "asr-audio",
        "R2T2 audio encoder",
        "Lets the recognizer hear audio (needed with the model above)",
        f"{_HF}/netease-youdao/Confucius4-R2T2-GGUF/resolve/main/mmproj-Confucius4-R2T2-f16.gguf",
        642,
        "mmproj-Confucius4-R2T2-f16.gguf",
    ),
    Component(
        "translator-qwen",
        "Qwen3-4B translator",
        "General-purpose translator (Translator: LLM via llama.cpp)",
        f"{_HF}/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
        2497,
        "Qwen3-4B-Instruct-2507-Q4_K_M.gguf",
    ),
    Component(
        "translator-index",
        "Index-Translate-2B translator",
        "Dedicated translator, more accurate in our tests (Translator: Index-Translate)",
        f"{_HF}/IndexTeam/Index-Translate-2B-GGUF/resolve/main/Index-Translate-2B.Q8_0.gguf",
        2077,
        "Index-Translate-2B.Q8_0.gguf",
    ),
    Component(
        "ffmpeg",
        "ffmpeg",
        "Reads video and audio files for 'Subtitle a file' (WAV works without it)",
        "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
        "ffmpeg-n8.1-latest-win64-lgpl-shared-8.1.zip",
        81,
        "ffmpeg",
        "ffmpeg.exe",
    ),
    Component(
        "yt-dlp",
        "yt-dlp",
        "Finds the audio stream of videos on websites (browser extension)",
        # Not pinned: sites change often and only a current yt-dlp keeps up.
        "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe",
        24,
        "yt-dlp.exe",
    ),
    Component(
        "deno",
        "Deno JavaScript runtime",
        "Lets yt-dlp read YouTube (browser extension; not needed if Node.js is installed)",
        "https://github.com/denoland/deno/releases/latest/download/"
        "deno-x86_64-pc-windows-msvc.zip",
        44,
        "deno",
        "deno.exe",
    ),
)

BY_ID = {c.id: c for c in COMPONENTS}


def needed(cfg: AppConfig) -> list[Component]:
    """Components live captioning needs with the current settings."""
    from .translate.registry import server_model_file

    ids = ["vad"]
    if cfg.asr.backend == "llamacpp":
        ids += ["asr", "asr-audio"]
    translator_file = server_model_file(cfg.translate)
    ids += [c.id for c in COMPONENTS if c.target == translator_file]
    if len(ids) > 1:  # at least one llama.cpp server will run
        ids.insert(0, "llama-runtime")
    return [BY_ID[i] for i in ids]


def needed_for_browser(cfg: AppConfig) -> list[Component]:
    """Components the browser extension's pre-generation needs."""
    return needed(cfg) + [BY_ID["ffmpeg"], BY_ID["yt-dlp"], BY_ID["deno"]]


def find_tool(component_id: str) -> str | None:
    """A downloaded tool, or the same tool already installed on this PC."""
    comp = BY_ID[component_id]
    exe = comp.executable or comp.target
    if comp.is_archive:
        found = find_in(comp.path, exe)
    else:
        found = comp.path if comp.path.is_file() else None
    if found is not None:
        return str(found)
    if component_id == "deno":
        # yt-dlp can use Node.js instead.
        return shutil.which("deno") or shutil.which("node")
    return shutil.which(exe)


def missing(cfg: AppConfig, browser: bool = False) -> list[Component]:
    from .servers import find_llama_server

    gaps = []
    for comp in needed_for_browser(cfg) if browser else needed(cfg):
        if comp.installed():
            continue
        # A llama.cpp already on this PC (PATH or winget) works just as well.
        if comp.id == "llama-runtime" and find_llama_server():
            continue
        if comp.id in ("ffmpeg", "yt-dlp", "deno") and find_tool(comp.id):
            continue
        gaps.append(comp)
    return gaps


def find_in(folder: Path, executable: str) -> Path | None:
    """First file called ``executable`` anywhere under ``folder``."""
    if not executable or not folder.is_dir():
        return None
    return next(iter(folder.rglob(executable)), None)


# ---------------------------------------------------------------------------
# Downloading

ProgressFn = Callable[[int, int], None]  # (bytes done, bytes total; 0 = unknown)


class DownloadError(RuntimeError):
    pass


class Cancelled(Exception):
    pass


def _fetch(url: str, dest: Path, progress: ProgressFn, cancel: threading.Event) -> None:
    """Download ``url`` to ``dest``, resuming from ``dest.partial``.

    Retries dropped connections (slow or flaky links lose them mid-file), and
    only renames into place once the size matches what the server reported,
    so a half-finished file can never be mistaken for a complete one.
    """
    partial = dest.with_name(dest.name + ".partial")
    dest.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    attempts = 0
    while True:
        if cancel.is_set():
            raise Cancelled()
        have = partial.stat().st_size if partial.exists() else 0
        headers = {"Range": f"bytes={have}-"} if have else {}
        try:
            with requests.get(url, headers=headers, stream=True, timeout=(15, 60)) as r:
                if r.status_code == 416 and have:  # already complete
                    total = have
                    break
                r.raise_for_status()
                if have and r.status_code != 206:
                    have = 0  # server ignored the range: start over
                if r.status_code == 206:
                    total = int(r.headers.get("Content-Range", "/0").rsplit("/", 1)[-1] or 0)
                else:
                    total = int(r.headers.get("Content-Length") or 0)
                with partial.open("ab" if have else "wb") as f:
                    done = have
                    for chunk in r.iter_content(chunk_size=1 << 20):
                        if cancel.is_set():
                            raise Cancelled()
                        f.write(chunk)
                        done += len(chunk)
                        progress(done, total)
            if not total or partial.stat().st_size >= total:
                break
        except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError) as exc:
            attempts += 1
            if attempts > 50:
                raise DownloadError(f"connection keeps dropping: {exc}") from exc
            log.warning("download interrupted (%s); resuming", exc)
            time.sleep(min(30, 2 * attempts))
        except requests.HTTPError as exc:
            raise DownloadError(f"server refused the download: {exc}") from exc

    size = partial.stat().st_size
    if total and size != total:
        raise DownloadError(f"incomplete download: {size} of {total} bytes")
    os.replace(partial, dest)


def install(
    component: Component,
    progress: ProgressFn = lambda done, total: None,
    cancel: threading.Event | None = None,
) -> Path:
    """Download (and for archives, extract) one component."""
    cancel = cancel or threading.Event()
    if component.installed():
        return component.path
    if not component.is_archive:
        _fetch(component.url, component.path, progress, cancel)
        return component.path

    archive = RUNTIME_DIR / Path(component.url).name
    _fetch(component.url, archive, progress, cancel)
    target = component.path
    staging = target.with_name(target.name + ".extracting")
    shutil.rmtree(staging, ignore_errors=True)
    try:
        with zipfile.ZipFile(archive) as z:
            z.extractall(staging)
    except zipfile.BadZipFile as exc:
        archive.unlink(missing_ok=True)
        raise DownloadError(f"{archive.name} is corrupt, please retry") from exc
    if find_in(staging, component.executable) is None:
        shutil.rmtree(staging, ignore_errors=True)
        raise DownloadError(f"{component.executable} not found in {archive.name}")
    shutil.rmtree(target, ignore_errors=True)
    os.replace(staging, target)
    archive.unlink(missing_ok=True)
    return target


def import_from(folder: Path) -> list[str]:
    """Reuse model files already on disk instead of downloading them again.

    Hard-links when the folder is on the same drive (instant, no extra space),
    copies otherwise. Returns the names of the files imported.
    """
    imported = []
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for c in COMPONENTS:
        if c.is_archive or c.installed():
            continue
        source = Path(folder) / c.target
        if not source.is_file():
            continue
        try:
            os.link(source, c.path)
        except OSError:
            shutil.copy2(source, c.path)
        imported.append(c.target)
    return imported
