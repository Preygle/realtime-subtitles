<div align="center">

# 🎬 Realtime Subtitles

**Translated, Netflix-style subtitles for videos on almost any website and in VLC or Media Player — prepared before you reach them.**<br>
**Plus live captions for anything else playing on your PC. Fully local: no cloud, no account.**

A **Chrome / Edge extension** and a **Windows app**. Speech recognition with
[Confucius4-R2T2](https://github.com/netease-youdao/Confucius4-R2T2) and translation with a local LLM,
both running on your own GPU.

[![tests](https://github.com/Preygle/realtime-subtitles/actions/workflows/tests.yml/badge.svg)](https://github.com/Preygle/realtime-subtitles/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)
![Windows](https://img.shields.io/badge/platform-Windows-0078D6?logo=windows&logoColor=white)
![Chrome and Edge](https://img.shields.io/badge/extension-Chrome%20%7C%20Edge-4285F4?logo=googlechrome&logoColor=white)
![GPU](https://img.shields.io/badge/GPU-Vulkan%20(AMD%20%7C%20NVIDIA%20%7C%20Intel)-AC162C)
![Offline](https://img.shields.io/badge/cloud-none-2ea44f)

<img src="docs/player_demo.gif" alt="A Japanese animated film playing in VLC with translated English subtitles appearing on the picture" width="820">

<sub>A Japanese video in VLC: open it and English subtitles appear, prepared ahead of playback.</sub>

<img src="docs/extension_demo.png" alt="The browser extension showing two-line Spanish subtitles over a video with English narration, with its toolbar popup open saying the whole video is ready" width="820">

<sub>The browser extension: Spanish subtitles for an English video, prepared ahead of playback.</sub>

[![Total downloads](https://img.shields.io/github/downloads/Preygle/realtime-subtitles/total?style=for-the-badge&label=total%20downloads&color=2ea44f)](https://github.com/Preygle/realtime-subtitles/releases)
[![Latest release downloads](https://img.shields.io/github/downloads/Preygle/realtime-subtitles/latest/total?style=for-the-badge&label=latest%20release&color=0969da)](https://github.com/Preygle/realtime-subtitles/releases/latest)
[![Latest version](https://img.shields.io/github/v/release/Preygle/realtime-subtitles?style=for-the-badge&label=version&color=6f42c1)](https://github.com/Preygle/realtime-subtitles/releases/latest)

**[⬇️ Download the latest release](https://github.com/Preygle/realtime-subtitles/releases/latest)** · [Quick start](#-quick-start) · [Browser extension guide](#-browser-extension)

</div>

---

## Three ways to use it

| | 🌐 **Browser extension** | 🎬 **Video players** | 🖥️ **Desktop live captions** |
|---|---|---|---|
| **For** | Videos on websites: YouTube, Bilibili, Niconico, Twitch VODs, news sites and [many more](#which-sites-work) | Video files open in [VLC, Media Player and others](#-video-players-vlc-media-player) | Anything with sound: games, calls, streams, apps, local files |
| **How** | Reads the video's audio **ahead of where you are watching** | Reads the file **ahead of where you are watching** | Listens to your PC's audio as it plays |
| **Subtitles** | Whole sentences, ready before they are spoken, never change; Netflix layout, in sync with pause, seek and speed | The same, drawn on the player's picture | Appear 0.3–1 s after each sentence, in a click-through overlay on top of everything |
| **Also** | Live captions for DRM-protected video (Netflix, Prime Video...) and live streams; save `.srt` / `.vtt` | Works in fullscreen; no player setup | Save transcripts; subtitle video and audio files |
| **Start** | Install the app, add the extension, press play | Open the app, then open a video | Open the app, press **Start** |

<details>
<summary><b>Screenshot: desktop live captions</b></summary>
<br>
<img src="docs/demo.png" alt="English subtitles overlaid on a video whose audio is Japanese" width="820">
</details>

All three use the same models, downloaded once by the app.

---

## Why this exists

Most caption tools either send your audio to the cloud, only work inside one
app or site, or need an NVIDIA card. This one:

- 🌐 **Subtitles prepared ahead on any video site.** The browser extension reads the audio before you reach it, so each subtitle is a whole, translated sentence that appears on time and never changes, laid out to Netflix's subtitle rules ([guide](#-browser-extension)).
- 🔒 **Runs 100% locally.** No API keys, no accounts, no per-minute billing, nothing leaves your machine.
- 🖥️ **Captions anything.** Captures system audio (WASAPI loopback), so it works on YouTube, Netflix, games, Discord, Zoom, local files — anything with sound.
- 🌏 **30 languages → English.** Auto-detects the spoken language, or you pick one.
- 🟥 **Works on AMD GPUs.** Uses llama.cpp's Vulkan backend: no CUDA, no ROCm, no DirectML. Vulkan also covers NVIDIA and Intel GPUs (untested so far).
- 🪟 **Click-through overlay.** Subtitles float on top of everything and your mouse passes straight through them.
- 🎞️ **Subtitles existing files too.** Point it at a video or audio file and get `.srt` / `.vtt` / `.txt` back, many times faster than real time.
- 📝 **Saves transcripts.** Optionally records every line as `.srt` / `.vtt` subtitles or a timestamped `.txt` transcript — handy for meeting notes or summaries.
- 📜 **Stable text.** Committed lines never rewrite themselves — no flickering, no words changing while you read.
- 🧪 **Measured, not claimed.** Benchmarked against a human transcript of a full hour of real conversation ([below](#-benchmark-1-hour-of-real-japanese-conversation)).

## At a glance

| | |
|---|---|
| **Accuracy** | **89.5%** character accuracy on an hour of unscripted Japanese conversation |
| **Speed** | ASR runs **12× faster than real time**; live captions typically appear **0.3–1 s** after a sentence ends |
| **Browser extension** | First subtitles **~20–30 s** after you first press play (models loading), then prepared up to **15 min ahead** of you |
| **VRAM** | ~6 GB for recognition + translation together (fits a 10 GB card with room to spare) |
| **Tested on** | AMD Radeon RX 6700M (10 GB), Windows 11, Python 3.13 |

---

## 🚀 Quick start

### 1. Install the app

1. Download **`RealtimeSubtitles-<version>-Setup.exe`** from the
   [latest release](https://github.com/Preygle/realtime-subtitles/releases/latest)
   and run it. It installs for your user only — no administrator prompt.
2. On first launch the **Models** window opens. The items you need are already
   ticked (the llama.cpp GPU runtime plus speech and translation models,
   ~5 GB); click **Download selected**. Downloads resume if your connection
   drops. Already have the model files? Use **Import from folder...** instead.
3. For live captions of anything on your PC, press **Start** and play something.

The app starts and stops the model servers itself and picks your discrete GPU
automatically. Models, settings, logs and transcripts live in
`%LOCALAPPDATA%\RealtimeSubtitles` and are kept if you uninstall.

> **"Windows protected your PC"?** The installer isn't code-signed yet, so
> SmartScreen warns about it. Click **More info → Run anyway**. A portable
> `.zip` is on the release page too if you'd rather not install.

### 2. Add the browser extension (Chrome / Edge)

1. Open `chrome://extensions` (or `edge://extensions`) and turn on **Developer mode** (top right).
2. Click **Load unpacked** and choose `%LOCALAPPDATA%\Programs\Realtime Subtitles\extension`.
   That folder comes with the app. You can also use the extension zip from the release page.
3. In the app's **Models** window, download **ffmpeg**, **yt-dlp** and **deno**.
   They are marked *For the browser extension*.
4. Pin the extension, open a video on any site and press play. The app starts
   by itself in the background.

The [browser extension guide](#-browser-extension) covers which sites work,
live captions for DRM-protected video, and what to do when something doesn't work.

### Run from source

```powershell
git clone https://github.com/Preygle/realtime-subtitles.git
cd realtime-subtitles
pip install -e ".[gui,audio,fast,vad]"
python -m rtsubs
```

For the browser extension, also run `python -m rtsubs --register-native-host`
once and load the repo's `extension\` folder ([details](#set-it-up)).

The Models window handles the downloads here too (into the repo's `models\`
folder). If you prefer the command line, `scripts\download_models.ps1` and
`start_subtitles.bat` still work.

> Already have `onnxruntime-directml`? Leave out `vad`: it works for the VAD
> as-is, and installing both onnxruntime packages breaks them.

> **Try it before downloading anything:** `python -m rtsubs --asr mock --translate passthrough`
> runs the whole capture → VAD → overlay pipeline with a fake model, so you
> can confirm your audio device works first.

### Build the installer yourself

```powershell
pip install pyinstaller
winget install JRSoftware.InnoSetup
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

Output lands in `build\`: the installer, a portable zip, the browser
extension zip and the app folder.

<details>
<summary><b>Screenshot: control panel</b></summary>
<br>
<img src="docs/control_panel.png" alt="Control panel with audio, model and overlay settings" width="600">
</details>

---

## 🌐 Browser extension

The desktop overlay captions sound as it plays, so each sentence appears while
it is still being heard, and on Japanese the wording can change as the sentence
completes. On a web page the app can do better. The extension finds the
video, the app reads its audio **ahead of where you are watching**, and each
subtitle is ready before the line is spoken. Subtitles are whole translated
sentences laid out like Netflix's: they appear fully formed, never change,
and follow the player when you pause, seek or change speed.

```
 web page                       extension                        desktop app (background service)
 ────────                       ─────────                        ────────────────────────────────
 <video> ─► finds the video,  ─► starts the app (native     ─►  reads the audio ahead of you:
            playhead, streams    messaging), then talks          yt-dlp, or the player's own HLS/DASH stream
                                 over a localhost WebSocket      ─► VAD ─► R2T2 ─► whole sentences ─► translator
 overlay ◄── subtitles in sync ◄─────────────────────────────── ─► Netflix-style layout ─► cache
            with video time
```

### Set it up

**With the installed app** (Chrome or Edge):

1. Install the app ([Quick start](#-quick-start)). The installer also registers
   the small helper (a "native messaging host") that lets the extension start the app.
2. Open `chrome://extensions` (or `edge://extensions`) and turn on **Developer mode**.
   Click **Load unpacked** and pick the `extension` folder inside the app's
   folder: `%LOCALAPPDATA%\Programs\Realtime Subtitles\extension` for a default
   install. You can also unzip `RealtimeSubtitles-<version>-extension.zip`
   from the [release page](https://github.com/Preygle/realtime-subtitles/releases/latest)
   anywhere you like and pick that folder.
3. Open the app's **Models** window and download **ffmpeg** and **yt-dlp**,
   plus **deno** unless Node.js is installed. They are marked
   *For the browser extension*. The speech and translation models are the same
   ones the overlay uses.
4. Pin the extension (the puzzle-piece menu), then open any video and press play.

You don't need to start the app yourself: the extension starts it in the
background. It shuts down after 10 minutes with no browser connected, which
frees the GPU. The extension's ID is fixed, so it keeps working wherever the
folder is. After updating the app, click the reload icon on the extension in
`chrome://extensions`.

**From source:** install the app as in [Run from source](#run-from-source).
Register the helper once, then load `extension\` from the repo as in step 2:

```powershell
python -m rtsubs --register-native-host     # undo with --unregister-native-host
```

### Using it

Press play and subtitles appear over the video. The first video takes about
20–30 s while the models load. After that, the next minute is usually ready
within 5–10 s, and the app keeps working up to 15 minutes ahead of you.
Skipping ahead moves the work to the new position. Finished videos are cached,
so watching again, or switching to another subtitle language, needs no new
speech recognition.

The **toolbar button** shows:
- **Subtitles in**: the target language, or *Original language* for a transcript only.
- **Spoken language**: leave it on *Auto-detect* unless detection gets it wrong.
- **On this site**: turn the extension off for one site. The checkbox at the top turns it off everywhere.
- **Progress**: what is ready, for example *Ready to 12:34 (3:10 ahead)*, and where the audio comes from.
- **Save .srt / .vtt**: the subtitles prepared so far.
- **Start live captions**: offered when a video can't be read ahead (see below).

### Which sites work

**Tested and working.** Each site below was opened in Chrome with the real
extension (December 2026). It is listed only if the subtitle on screen was the
one for that moment of the video, and the audio the app read was as long as
the video.

| | Sites |
|---|---|
| **Video platforms** | YouTube, Bilibili, Niconico, AcFun, Twitch (past broadcasts), Odysee, PeerTube, Internet Archive, Wikimedia Commons, Loom |
| **Social** | X (Twitter), Facebook, Bluesky, Substack |
| **News** | BBC, The Guardian, Al Jazeera, DW, Euronews, PBS NewsHour, CBS News, NBC News, CNBC, NDTV, Democracy Now! |
| **TV and culture** | NHK World, ARTE, ARD Mediathek, NASA+, UN Web TV, IGN |
| **Talks and learning** | TED, Khan Academy, MIT OpenCourseWare, Microsoft Learn, Apple Developer, media.ccc.de |

One or two public videos were tried per site, signed out, so a particular
video can still fail. Sites also change their players; if one stops working,
please [open an issue](https://github.com/Preygle/realtime-subtitles/issues).

> [!NOTE]
> Bilibili, Niconico, Bluesky, Substack, BBC and the Internet Archive need
> version 1.2.0 or newer. If you have an older one, update it from the
> [latest release](https://github.com/Preygle/realtime-subtitles/releases/latest).

**Other sites** often work too, because the app reads most ordinary players:

| Kind of site | What you get |
|---|---|
| Other sites [yt-dlp supports](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md) (~1,800) | Usually prepared ahead |
| Pages with a plain `<video>`, or a player streaming HLS (`.m3u8`) or DASH (`.mpd`) | Usually prepared ahead |
| DRM-protected video (Netflix, Prime Video, Disney+ and similar) | Live captions only |
| Live streams | Live captions only |
| Players that hide their stream (Naver TV), and videos that need you to be signed in | Live captions only |

Not tested, because the site asked for a sign-in or a human check first:
Vimeo, Dailymotion, Reddit, Rumble, C-SPAN and IMDb.

The app reads streams itself, without your browser's cookies. That is why
members-only videos and paid courses usually need live captions.

> [!TIP]
> If you see two sets of subtitles, turn off the site's own captions.

### Live captions (DRM-protected video and live streams)

**DRM-protected streams are never decrypted or read.** For those, and for
anything else that can't be read ahead, the toolbar button offers **Start
live captions**:
- Chrome hands the extension the tab's sound (you keep hearing it as normal).
- The app captions it with the same real-time pipeline as the desktop overlay.
- Captions appear about a second after the speech, two lines at a time.
- **Stop live captions**, closing the tab, or going to another page ends them.

### Subtitle layout

Subtitles follow the Netflix Timed Text Style Guide:
- At most 2 lines of up to 42 characters (16 for Chinese and Korean, 13 for Japanese), broken at natural points.
- On screen between ⅚ s and 7 s, within reading speed (20 characters per second for English).
- A 2-frame gap between subtitles, and short gaps closed so subtitles don't flicker.
- Speech-recognition fragments are joined into whole sentences before
  translation, so the translator never sees half a sentence.

### Privacy

- Your speech models run on your PC. The only outside requests are yt-dlp and
  ffmpeg fetching the video's audio from the site you are watching.
- The app listens only on `127.0.0.1`.
- It accepts only this extension, which must present the extension's origin
  and a random per-session token. Other websites can't talk to it.
- Only the page address, the player's stream addresses, and the `Referer` and
  `User-Agent` headers are passed to the app. Cookies never are.

### When it doesn't work

| The popup or the video says | Do this |
|---|---|
| *The Realtime Subtitles app isn't installed* | Reinstall the app, or from source run `python -m rtsubs --register-native-host`. Then reload the extension. |
| *Open Realtime Subtitles > Models... and download: ...* | Download the listed items in the app's **Models** window. Subtitles start by themselves once they are in. |
| *Couldn't read this video's audio* | The site refused the app's requests. Use **Start live captions**. |
| *DRM-protected* or *Live streams can't be read ahead* | Use **Start live captions**. |
| Nothing happens on a page | Reload the page after installing or reloading the extension. Very small videos (under about 200×110) are ignored. |
| *The app stopped* | It shut down after being idle. Press play and it starts again. |

The app's logs are in `%LOCALAPPDATA%\RealtimeSubtitles\logs` (`logs\` in the
repo when run from source). `service.log` is the background service and
`native_host.log` is the helper. Include them when you
[open an issue](https://github.com/Preygle/realtime-subtitles/issues).

---

## 🎬 Video players (VLC, Media Player...)

Open a video file and translated subtitles appear on it, as they do in the
browser. There is nothing to set up in the player and no **Start** to press.

1. In the app's **Models** window, download **ffmpeg** if you haven't.
2. Leave the app open, or tick **Start with Windows and stay in the tray** so
   it is always ready. Models are only loaded while a video is open.
3. Open a video in your player. The first subtitles take about half a minute
   while the models load, and a few seconds after that.

The subtitle language is the app's **Subtitle language**. A video you have
opened before is remembered and starts at once.

| Player | Status |
|---|---|
| **VLC 3** | Tested, windowed and fullscreen |
| **Media Player** (Windows 11), **Films & TV** | Tested |
| Windows Media Player (legacy), MPC-HC, MPC-BE, mpv, PotPlayer, KMPlayer, GOM | Recognised and expected to work, not tested yet |

**How it stays in sync.** Media Player and Films & TV tell Windows where they
are in the file. VLC doesn't, so the app listens to your speakers and finds
that moment in the file's own soundtrack, much as song-recognition apps do.
That is accurate to about a tenth of a second and needs only 1–3 seconds of sound.

**Good to know**
- After you skip around in VLC, subtitles return within about three seconds.
- Players followed by sound (VLC) must be audible and at normal speed. If
  VLC or Windows itself is muted, or VLC is sped up, the app can't tell where
  it is. Turning the volume down is fine.
- Other sound playing at the same time is usually fine.
- If you see two sets of subtitles, turn off the player's own.
- While desktop live captions are running, they take over and these pause.
- Turn it off with **Show subtitles on videos I open** in the app.

---

## ⚙️ How the desktop live captions work

```
 system audio ──► Silero VAD ──► segmenter ──► R2T2 ASR ──► LLM translator ──► overlay
 (WASAPI loop-    (is anyone     (cuts at      (llama.cpp    (llama.cpp         (click-through,
  back, 16 kHz)    speaking?)     pauses)       :8090)        :8081)             always on top)
```

Four stages run on separate threads, so a slow model never stalls audio
capture. Between stages, **finished lines are queued and never dropped, but
in-progress lines are "latest wins"** — if the GPU falls behind, only the
newest partial survives, so subtitles track the live audio instead of drifting
further and further behind.

While someone is talking, the current sentence is translated as it grows and
shown as a dimmer **live line**; when they pause it's committed and never
changes again. The overlay keeps at most two lines, rolling the oldest off the
top like TV captions, and each line stays up for as long as it takes to read
(about 15 characters per second, between 2 and 6 seconds).

Languages that put the verb last — Japanese, Korean, Turkish, Hindi — make the
live English reword itself as the sentence completes. If that bothers you, set
**Live line** to *Off* in the control panel: each sentence then appears once,
unchanged, but only after the speaker pauses, so text shows up later.

---

## 🧪 Benchmark: 1 hour of real Japanese conversation

A test on real speech rather than clean read-aloud clips: a full, unscripted
two-person podcast episode, compared against the publisher's own human-written
transcript.

**Test case**

| | |
|---|---|
| Audio | [*1 Hour Real Japanese Conversation #72*](https://www.youtube.com/watch?v=MmvaYPjogwQ) — Okkei Japanese × Japanese with Shun (57:43) |
| Reference | [Official transcript](https://www.okkeijapanese.com/childhood-home-listening-okkei-japanese-72/) — 999 lines, 11,693 characters after normalization |
| Content | Natural conversation between two native speakers: childhood, money, friends, travel, language learning. Overlapping backchannels, laughter, loanwords, names. |
| Pipeline | The app's exact path: Silero VAD → segmenter → Confucius4-R2T2 Q8_0 on llama.cpp (Vulkan) |
| Hardware | AMD Radeon RX 6700M, 10 GB |

### Results

| Metric | Auto-detect language | Language set to Japanese |
|---|---|---|
| **Character accuracy (raw)** | 87.0% (CER 13.0%) | **87.3%** (CER 12.7%) |
| **Character accuracy (reading-normalized)** | 89.2% (CER 10.8%) | **89.5%** (CER 10.5%) |
| Language identified as Japanese | 824 / 883 segments (93.3%) | forced |
| Missed speech (deletion runs ≥ 10 chars) | 2 runs, 49 chars (0.4%) | 2 runs, 49 chars (0.4%) |
| Hallucinated text (insertion runs ≥ 10 chars) | 6 runs, 64 chars (0.5%) | 5 runs, 52 chars (0.4%) |
| ASR speed | — ¹ | **0.082 real-time factor** (≈12× faster than real time) |
| ASR latency per line | — ¹ | **0.32 s mean, 0.62 s p95** |

**Overall score: 8.5 / 10** — see the analysis below for how that breaks down.

¹ *The auto-detect run happened while a second copy of both model servers was
accidentally loaded, which pushed ~6 GB of model weights out of VRAM into
system RAM. Its accuracy is unaffected; its speed numbers were not
representative and are omitted. The forced-Japanese run used a clean GPU.*

### What the two CER numbers mean

Japanese has no spaces between words, so accuracy is measured per character
(**CER** = character error rate; accuracy = 1 − CER). Punctuation and spacing
are removed from both sides first.

The **reading-normalized** score converts both texts to hiragana before
comparing. Japanese can write the same word several ways — 私 / わたし, 子供 /
子ども, 分かる / わかる — and a transcriber's spelling choice isn't a recognition
error. This correction alone accounts for 2.2 points.

### Analysis

**1. Most of the remaining "errors" are style, not misrecognition.**
Over half of all edit operations are *insertions* (781 of 1,480), and the
most-inserted characters are exactly the kana that make up Japanese fillers
and backchannels: あ, う, そ, ん, の, ね (360 of those 781 insertions). The model
transcribes verbatim — "ahh", "yeah", "right, right" — while the published
transcript is an edited, reader-friendly version that leaves them out. If all
of those were fillers, CER would drop by about 3 more points, so the true
misrecognition rate is somewhere around **7.5–10.5%** for spontaneous
conversational speech.

**2. The substitutions that remain are mostly spelling conventions too.**
The top raw substitutions are: digits vs. kanji numerals (2 → 二, 5 → 五,
3 → 三…), kanji vs. kana (子供 → 子ども, 分かる → わかる, 時 → とき), and a speaker's
name written in kanji or katakana where the reference used hiragana. None of
these would confuse a reader.

**3. It almost never loses speech, and almost never makes things up.**
Only 2 stretches of ≥ 10 consecutive characters were missed across the whole
hour, and only 5–6 stretches of ≥ 10 invented characters appeared. The VAD
classified 52.1 of the 57.7 minutes as speech. Hallucination during silence — the classic
failure of Whisper-style models — didn't show up here.

**4. Auto-detect is safe to leave on.**
It labelled 59 of 883 segments as something other than Japanese (29 Cantonese,
15 English, 9 Chinese, 6 other), yet accuracy only dropped 0.3 points. The
misfires cluster on very short backchannels and English loanwords, where
there's little to get wrong. When a misdetected segment did come out as a
Chinese filler character, the translator still rendered it sensibly. If you
know the language, setting it is still marginally better.

**5. Translation: good, limited by fragments.**
There's no English reference for this episode, so 11 evenly spaced lines were
translated and reviewed for meaning: **8 fully correct, 2 weak but defensible, 1
wrong**. All three problems were short fragments — the VAD cuts at natural
pauses, so a line can be half a sentence. The one mistranslation was a long
clause cut mid-phrase whose subject got reassigned. This is a harsher test
than live use: the app passes the previous two lines to the translator as
context, and these samples were translated in isolation.

### Score breakdown

| Area | Score | Why |
|---|---|---|
| Transcription accuracy | 9 / 10 | 89.5% on unscripted two-speaker conversation; most residual error is filler words and spelling style |
| Robustness | 9 / 10 | Negligible missed speech and hallucination over a full hour |
| Speed | 9 / 10 | 12× real time, sub-second per line on a laptop GPU |
| Translation | 7 / 10 | Correct on complete sentences; fragments cut at pauses are the weak spot |
| **Overall** | **8.5 / 10** | |

**Caveats:** one episode, two speakers, studio-quality audio. Noisy game audio,
music-heavy content, or heavy accents will score lower. The translation review
is a small sample, judged without a professional translator.

### Reproduce it

The audio and transcript are copyrighted, so they aren't in this repo. Fetch
them yourself (the scoring script only needs the text of the transcript) and run:

```powershell
pip install rapidfuzz pykakasi
yt-dlp --js-runtimes node -f bestaudio -o bench/okkei72.m4a "https://www.youtube.com/watch?v=MmvaYPjogwQ"
ffmpeg -i bench/okkei72.m4a -ar 16000 -ac 1 bench/okkei72.wav
# save the transcript's dialogue lines as bench/okkei72_ref.txt, then:
python scripts/benchmark.py --audio bench/okkei72.wav --reference bench/okkei72_ref.txt --language Japanese --translate 12
```

`scripts/benchmark.py` works with any recording + reference transcript pair,
in any language.

---

## 🧠 Models

| Role | Model | Download | Runs on |
|---|---|---|---|
| Speech recognition | [Confucius4-R2T2](https://huggingface.co/netease-youdao/Confucius4-R2T2-GGUF) `Q8_0` + audio encoder | 2.5 GB | GPU (Vulkan) |
| Translation | [Qwen3-4B-Instruct-2507](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF) `Q4_K_M` | 2.5 GB | GPU (Vulkan) |
| Voice activity | [Silero VAD](https://github.com/snakers4/silero-vad) v5 | 2 MB | CPU |

**Why R2T2?** It's a streaming speech recognizer built on Qwen3-ASR and trained
to produce *append-only* output: once a word is emitted, it isn't revised.
For subtitles you read while watching, that stability matters more than
anything else. It covers 30 languages and is strongest on Chinese and English.

R2T2 only *transcribes* — it has no translation ability — so a second model
turns its output into English.

### Alternatives built in

| Swap | Command | Trade-off |
|---|---|---|
| **Index-Translate-2B** | pick it under **Translator**, or `--translate index` | A dedicated translation model: **more accurate** than the default in our test, ~0.9 GB less VRAM, same speed. See [below](#index-translate). |
| **Whisper, single pass** | `python -m rtsubs --asr whispercpp` | Transcribes *and* translates to English in one model (~1.5 GB VRAM), but may rewrite words already on screen. Needs a whisper.cpp server; see [below](#whisper-single-pass-mode). |
| **NLLB-200 on CPU** | `python -m rtsubs --translate nllb` | Frees the translator's VRAM entirely; 200 languages; weaker on idiom and no cross-line context. Run `scripts/convert_nllb.py` first. |
| **No translation** | `python -m rtsubs --translate passthrough` | Subtitles in the original language. |
| **Smaller ASR** | `scripts\run_asr_server.ps1 -Quant Q4_K_M` | 1.3 GB instead of 2.5 GB, slightly less accurate. |

### Index-Translate

[Index-Translate](https://github.com/bilibili/Index-Translate) (IndexTeam, Apache-2.0) is a
model trained only to translate, covering 150 languages. Suggested in
[Preygle/realtime-subtitles#1](https://github.com/Preygle/realtime-subtitles/issues/1).

```powershell
powershell -ExecutionPolicy Bypass -File scripts\download_models.ps1 -TranslatorOnly -TranslatorRepo IndexTeam/Index-Translate-2B-GGUF -TranslatorFile Index-Translate-2B.Q8_0.gguf
```

Then choose **Index-Translate** under **Translator** in the control panel.
`start_subtitles.bat` loads whichever model the chosen translator needs, so
nothing else changes.

**How it compares** — 200 sentences each from the WMT22 test sets, which come
with professional reference translations, scored with sacrebleu on an
RX 6700M. Both translators get isolated sentences, as in standard evaluation.

| | Qwen3-4B `Q4_K_M` (default) | Index-Translate-2B `Q8_0` |
|---|---|---|
| Japanese → English, BLEU / chrF | 18.3 / 44.5 | **21.6 / 46.9** |
| Chinese → English, BLEU / chrF | 16.2 / 48.6 | **20.3 / 53.0** |
| VRAM | 2.97 GB | **2.06 GB** |
| Time per line, ja / zh | 434 / 694 ms | 493 / 715 ms |
| Generation speed | 66 tokens/s | **77 tokens/s** |

All four quality gains are statistically significant (paired bootstrap,
p ≤ 0.005). It generates faster per token but writes fuller sentences —
Qwen's subtitle prompt asks it to keep lines short — so time per line ends up
about the same. Only Japanese and Chinese were measured; reproduce or extend
with `scripts/benchmark_translation.py`.

---

## 🎛️ Usage

```powershell
python -m rtsubs                                # GUI (what the .bat launches)
python -m rtsubs --console                      # headless, prints subtitles to the terminal
python -m rtsubs --devices                      # list capture devices
python -m rtsubs --check                        # verify models, servers and VAD
python -m rtsubs --source input                 # caption your microphone instead
python -m rtsubs --language Japanese            # skip auto-detect
python -m rtsubs --target Spanish               # subtitles in another language
python -m rtsubs --wav clip.wav                 # caption a recording
python -m rtsubs --save srt,txt                 # also save subtitles + a transcript
python -m rtsubs --file movie.mkv               # subtitle a file, then exit
python -m rtsubs --register-native-host         # let the browser extension start the app
python -m rtsubs --service                      # the extension's background service (started for you)
```

- **Ctrl + Shift + S** hides/shows the subtitles without stopping recognition.
- Uncheck **Click-through** in the control panel to drag the subtitles somewhere else.
- **Hotwords / context** takes names or jargon (e.g. a streamer's name, game terms) to improve recognition of them.
- All settings are saved to `config.json`; `config.example.json` lists every option.

### Subtitling a video or audio file

Live captioning is paced by the clock. To subtitle something you already have,
click **Subtitle a file...** in the control panel (or use `--file`) and the same
models run at full speed instead:

```powershell
python -m rtsubs --file "lecture.mp4"                 # writes lecture.srt beside it
python -m rtsubs --file talk.mkv --save srt,vtt,txt   # all three formats
python -m rtsubs --file interview.mp3 --language Japanese --target English
python -m rtsubs --file movie.mkv --out D:\subs      # write somewhere else
```

Subtitles are named after the media and saved next to it, so players pick them
up automatically. Anything ffmpeg can read works (mp4, mkv, mov, webm, mp3,
m4a, wav...); plain `.wav` files need no ffmpeg at all. The window shows a
progress bar with an ETA, lists lines as they are recognized, and can be
cancelled part-way — the lines already written are kept.

### Saving subtitles and transcripts

Turn on **Save transcript** in the control panel (or pass `--save srt,vtt,txt`)
and every finished line is written to `transcripts\` as it happens, one set of
files per session:

| Format | Use it for |
|---|---|
| `.srt` | Subtitles for VLC, MPC, video editors — load it alongside a recording made at the same time |
| `.vtt` | Subtitles for browsers and video platforms |
| `.txt` | A readable transcript with clock times, e.g. `[14:04:05] It might rain tomorrow.`, optionally with the original-language line underneath. Paste it into any AI to summarize a meeting. |

Lines are flushed to disk immediately, so a crash loses at most the sentence
being spoken; sessions with no speech leave no files behind. Saving is off by
default — it records other people's speech, so check that's OK where you are.
Long lines are split to the subtitle standard of two lines of 42 characters.

## 🔍 Troubleshooting

<details>
<summary><b>No subtitles appear</b></summary>

Run `python -m rtsubs --check`. Then watch the **Speech** meter in the control
panel while audio plays: if it doesn't move, the wrong capture device is
selected, or the source is very quiet (raise `audio.gain_db` in `config.json`).
</details>

<details>
<summary><b>Subtitles lag further and further behind</b></summary>

The GPU can't keep up. Check nothing else is competing for it — two copies of
the app sharing one pair of servers roughly triples latency, and two copies of
the servers running at once will spill weights into system RAM and slow everything
down roughly 10×. Otherwise use `-Quant Q4_K_M`, raise
`segmenter.partial_interval_ms`, or set the **Live line** to Off (the default).
</details>

<details>
<summary><b>Everything is slower than usual, but nothing else is using the GPU</b></summary>

On laptops the GPU can sit in a low-power state: model requests are short
bursts that keep the GPU only ~20% busy, which isn't enough for the driver to
raise its clocks, so each request runs slowly and the cycle continues. On the
test machine the same request varied between 0.3 s and 1.9 s depending on
power state, with the GPU, CPU and memory otherwise idle. Try switching Windows
to **Best performance** (Settings → System → Power) and your laptop vendor's
tool (MSI Center, Armoury Crate, Legion Vantage…) to its performance profile,
and keep the laptop plugged in.
</details>

<details>
<summary><b>"llama-server not found" right after installing llama.cpp</b></summary>

winget adds llama.cpp to your PATH, but programs that were already running keep
the old one until you sign out. The launch scripts find it anyway via
`scripts/find_llama_server.ps1`; if you run `llama-server` by hand, open a new
terminal first.
</details>

<details>
<summary><b>Port 8090 or 8081 is already in use</b></summary>

Pass `-Port` to `scripts\run_asr_server.ps1` / `run_translator_server.ps1` and
update `asr.base_url` / `translate.base_url` in `config.json` to match.
(8080, llama.cpp's usual default, is avoided because Oracle Database and many
dev servers use it.)
</details>

<details>
<summary><b>Garbage text during silence or music</b></summary>

Make sure Silero VAD is active (`--check` should say `VAD [OK] silero`). The
energy-based fallback VAD can't tell music from speech.
</details>

### Whisper single-pass mode

```powershell
powershell -ExecutionPolicy Bypass -File scripts\download_models.ps1 -WhisperOnly
powershell -ExecutionPolicy Bypass -File scripts\run_whisper_server.ps1
python -m rtsubs --asr whispercpp
```

whisper.cpp publishes no official Windows Vulkan binary: build it with
`cmake -B build -DGGML_VULKAN=ON` (needs the Vulkan SDK and MSVC), or pass
`-WhisperServer C:\path\to\whisper-server.exe`. Don't use a `turbo` model with
translation on — turbo variants were trained without translation data and
translate poorly.

---

## 🧭 How it compares

| | This project | [OBS LocalVocal](https://github.com/royshil/obs-localvocal) | Windows Live Captions | Cloud caption services |
|---|---|---|---|---|
| Subtitles prepared ahead of playback on video sites | ✅ browser extension | ❌ | ❌ | ❌ |
| Professional subtitle layout (Netflix rules), synced to the player | ✅ | ❌ | ❌ | varies |
| Captions any app, as an overlay | ✅ | ❌ inside OBS scenes | ✅ | varies |
| Translate 30 languages → English | ✅ | ✅ | ⚠️ Copilot+ PCs only | ✅ |
| Fully offline | ✅ | ✅ | ✅ | ❌ |
| AMD GPU acceleration on Windows | ✅ Vulkan | ✅ Vulkan | n/a | n/a |
| Append-only, non-flickering text | ✅ | ⚠️ partials can change | ❌ revises as it goes | varies |
| Free | ✅ | ✅ | ✅ | usually metered |

---

## 🗺️ Roadmap

- [ ] Native R2T2 streaming (`unfixed_token_num`) for 200–600 ms latency, once a llama.cpp-compatible path exists
- [ ] Per-app audio capture (caption one window while ignoring others)
- [ ] Linux support (PipeWire loopback)
- [x] Packaged installer
- [x] Browser extension with subtitles prepared ahead of playback
- [x] The same for files in VLC, Media Player and other desktop players
- [ ] Chrome Web Store / Edge Add-ons listing
- [ ] Read players that hide their stream (MSE `blob:` URLs on sites yt-dlp doesn't know)

Ideas and PRs are welcome — open an issue first for anything large.

## 🛠️ Development

```powershell
pip install -e ".[gui,audio,fast,vad]" pytest
python -m pytest tests/ -q
```

The test suite runs without models or a GPU (backends are exercised through a
mock and a stub whisper.cpp server). The code is split into `audio/` (capture,
VAD, segmentation), `asr/`, `translate/`, `ui/`, and `pipeline.py`, which wires
them together; `service/` and `cues.py` prepare subtitles ahead of playback,
`extension/` is the browser extension, and `players/` finds and follows desktop
video players. New ASR or translation engines only need to implement one small
interface (`asr/base.py`, `translate/base.py`).

## 📄 License and credits

Code: [MIT](LICENSE). Model weights keep their own licenses:
Confucius4-R2T2 — [NetEase Model Use License](https://huggingface.co/netease-youdao/Confucius4-R2T2) ·
Qwen3 — Apache 2.0 · Silero VAD — MIT · Whisper — MIT.

Built on [llama.cpp](https://github.com/ggml-org/llama.cpp),
[Confucius4-R2T2](https://github.com/netease-youdao/Confucius4-R2T2) by NetEase Youdao,
[Qwen3](https://github.com/QwenLM/Qwen3), [Silero VAD](https://github.com/snakers4/silero-vad) and
[PySide6](https://doc.qt.io/qtforpython-6/).
Benchmark audio and transcript © Okkei Japanese / Japanese with Shun, used for evaluation only and not redistributed.

<div align="center">
<br>
<b>If this saved you from squinting at untranslated videos, a ⭐ helps others find it.</b>
</div>
