<div align="center">

# 🎬 Realtime Subtitles

### Watch anything, in any of 30 languages, with English subtitles.

Movies in VLC. Videos in your browser. Calls with people who speak another language.<br>
**Free, and it all happens on your own PC. No account. No subscription. Nothing uploaded.**

<a href="https://github.com/Preygle/realtime-subtitles/releases/latest"><img src="docs/download_button.svg" alt="Download for Windows" width="300"></a>

[How to install](#-get-started-in-3-steps) · [Will it run on my PC?](#-will-it-run-on-my-pc) · [Questions](#-questions-people-ask)

<img src="docs/browser_demo.gif" alt="A Japanese video playing on a web page in Chrome, with English subtitles appearing on the picture" width="800">

[![Downloads](https://img.shields.io/github/downloads/Preygle/realtime-subtitles/total?label=downloads&color=2ea44f)](https://github.com/Preygle/realtime-subtitles/releases)
[![Version](https://img.shields.io/github/v/release/Preygle/realtime-subtitles?label=version&color=6f42c1)](https://github.com/Preygle/realtime-subtitles/releases/latest)
[![Tests](https://github.com/Preygle/realtime-subtitles/actions/workflows/tests.yml/badge.svg)](https://github.com/Preygle/realtime-subtitles/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/open_source-MIT-blue.svg)](LICENSE)

</div>

---

## ✨ Three ways to use it

### 🌐 1. Videos in your browser

**Press play. Subtitles appear.** That's what you see at the top of this page.

Works on YouTube, Bilibili, Niconico, X, Facebook, BBC, TED and [many more sites](#which-sites-work), in Chrome and Edge.
The app listens **ahead** of where you are, so each subtitle is ready before the words are spoken.

### 🎞️ 2. Movies and shows on your PC

**Open the file. Subtitles appear.** Nothing to set up in the player, no subtitle files to hunt for.

<img src="docs/player_demo.gif" alt="A Japanese film playing in VLC, with English subtitles appearing on the picture" width="800">

Works in **VLC**, in a window or fullscreen, and in Windows 11's **Media Player**. [Other players →](docs/video-players.md)

### 🗣️ 3. Video calls, and anything else with sound

**They speak. You read it in English.** Press **Start**, and subtitles float over whatever is on your screen.

<img src="docs/call_demo.gif" alt="A video call with someone speaking Spanish, with live English subtitles floating over the call" width="800">

The app listens to your PC's sound, so it doesn't matter which program it comes from: calls, games, live streams, online classes.
It can also [save what was said](#can-i-keep-a-written-record-of-a-call) as a text file.

<sub>The film and the call are drawings made for this page. The subtitles are the app's real output.</sub>

---

## 💻 Will it run on my PC?

| You need | How to check |
|---|---|
| **Windows 10 or 11** | You almost certainly have this |
| **A graphics card with 8 GB of memory** (the app uses about 6 GB) | Press **Ctrl + Shift + Esc**, open **Performance**, click **GPU**, and read **Dedicated GPU memory** |
| **About 6 GB of free disk space** | For the app and a one-time 5 GB download |

It's made for AMD, NVIDIA and Intel cards, but so far it has only been tested on Windows 11 with an AMD RX 6700M.
If you try it on another card, [tell me how it went](https://github.com/Preygle/realtime-subtitles/discussions). That helps everyone.

---

## 🚀 Get started in 3 steps

### Step 1: Install the app

1. Open the **[download page](https://github.com/Preygle/realtime-subtitles/releases/latest)**.
2. Under **Assets**, click the file ending in **`Setup.exe`**.
3. Open the file and follow the installer.

> [!NOTE]
> **Windows says "Windows protected your PC"?** This appears for apps from small developers who haven't bought a signing certificate.
> Click **More info**, then **Run anyway**. All the code is [here on GitHub](https://github.com/Preygle/realtime-subtitles) if you or a friend want to check it first.

### Step 2: Let it download what it needs

The first time you open the app, a download window appears.

1. Tick the last three boxes as well: **ffmpeg**, **yt-dlp** and **Deno**. They're small, and they're needed for browser videos and video files.
2. Click **Download selected**.

<img src="docs/models_window.png" alt="The download window: 1, tick ffmpeg, yt-dlp and Deno; 2, click Download selected" width="640">

This is about 5 GB, and you only do it once. If your internet drops, it carries on where it stopped.

### Step 3: Watch something

| I want subtitles on... | Do this |
|---|---|
| 🎞️ **A video file** | Leave the app open, then open the video in VLC or Media Player. |
| 🗣️ **A call, a game, anything else** | Press **Start** in the app. |
| 🌐 **Videos in my browser** | Add the browser extension first ([2 minutes, below](#-browser-extension)). Then just press play. |

**The first subtitles take about half a minute**, while the app warms up. After that they keep up with you.

<details>
<summary><b>The app's window looks complicated. What do I need to touch?</b></summary>
<br>

Only two things. The rest can stay as it is.

1. **Languages:** *Spoken language* can stay on *Auto-detect*. *Subtitle language* is what you want to read.
2. **Start:** for calls and anything else on your screen. You don't need it for video files or the browser.

<img src="docs/control_panel.png" alt="The app's main window: 1, the subtitle language; 2, the Start button" width="560">

</details>

---

## 🌐 Browser extension

You do this once. It isn't in the Chrome Web Store yet, so there are a few extra clicks.

1. In Chrome, type **`chrome://extensions`** in the address bar and press Enter. (In Edge: `edge://extensions`.)
2. Turn on **Developer mode**. In Chrome the switch is at the top right.
3. Click **Load unpacked**. A folder window opens.
4. Copy this line, paste it into the folder window's address bar, press Enter, then click **Select Folder**:

   ```
   %LOCALAPPDATA%\Programs\Realtime Subtitles\extension
   ```

5. Open a video and press play. The app starts by itself.

To change the language, or turn it off for a site, click the extension's button next to the address bar.
If you don't see it, click the puzzle piece first.

### Which sites work

These 37 were tried in Chrome in December 2026, and the subtitles matched the video:

| | |
|---|---|
| **Video** | YouTube, Bilibili, Niconico, AcFun, Twitch (past broadcasts), Odysee, PeerTube, Internet Archive, Wikimedia Commons, Loom |
| **Social** | X (Twitter), Facebook, Bluesky, Substack |
| **News** | BBC, The Guardian, Al Jazeera, DW, Euronews, PBS NewsHour, CBS News, NBC News, CNBC, NDTV, Democracy Now! |
| **TV and culture** | NHK World, ARTE, ARD Mediathek, NASA+, UN Web TV, IGN |
| **Learning** | TED, Khan Academy, MIT OpenCourseWare, Microsoft Learn, Apple Developer, media.ccc.de |

Many other sites work too. **Netflix, Prime Video, Disney+ and live streams** can't be prepared ahead, so there you click the
extension's button and choose **Start live captions**. Subtitles then appear about a second after the words.

[Full browser guide, privacy details and fixes →](docs/browser-extension.md)

---

## 💬 Questions people ask

#### Is it really free?
Yes. No trial, no paid version, no ads. It runs on your own graphics card, so there are no servers to pay for.

#### Is it private?
Your audio and subtitles never leave your PC. The app only goes online to download its parts, and to fetch the sound of the web video you're watching.

#### Which languages does it understand?
30, including Japanese, Korean, Chinese, Spanish, French, German, Hindi and Arabic. It works out which one by itself.
You can read the subtitles in English or pick another language.

#### How good are the subtitles?
Good enough to follow a conversation, but not perfect. On an hour of natural Japanese conversation it got
**89.5% of the characters right**, compared with a transcript written by a person ([full test](docs/technical.md#benchmark-1-hour-of-real-japanese-conversation)).
Clear speech works best. Loud music, heavy accents and people talking over each other are harder.

#### On a call, does it subtitle me too?
No, only the other people. It listens to what comes out of your speakers or headphones, not your microphone.

#### Can I keep a written record of a call?
Yes. Tick **Save finished lines to disk** before you press **Start**. Please ask the other people first; in many places you have to.

#### Can I make a subtitle file for a video?
Yes. Click **Subtitle a file...** and choose the video. You get an `.srt` file next to it, ready to use or share.

#### How do I remove it?
Uninstall it like any other app. To get back the 5 GB as well, delete the folder `%LOCALAPPDATA%\RealtimeSubtitles`.

---

## 🛟 If something doesn't work

| What you see | Try this |
|---|---|
| **No subtitles on a call or game** | Check that you pressed **Start**, and that the call uses the same speakers or headphones as Windows. In the app, the **Speech** bar should move when someone talks. |
| **No subtitles in VLC** | Unmute VLC and Windows, and play at normal speed. The app follows VLC by its sound. Low volume is fine. |
| **No subtitles in the browser** | Reload the page. If that doesn't help, click the extension's button; it tells you what's missing. |
| **Subtitles are slow or fall behind** | Close games and other heavy programs. On a laptop, plug in the charger. |
| **The words keep changing on a call** | Set **Live line** to *Off*. Each sentence then appears once, when it's finished. |
| **The subtitles are in the way** | To move them, untick **Click-through** in the app and drag them. To hide them, click the app's window and press **Ctrl + Shift + S**. |
| **Two sets of subtitles** | Turn off the player's or website's own subtitles. |

Still stuck? **[Ask here](https://github.com/Preygle/realtime-subtitles/discussions)**. No question is too basic.

---

## ⭐ If it helps you

[**Give it a star**](https://github.com/Preygle/realtime-subtitles) (top right of this page) and send it to someone who watches foreign shows.
I make this in my own time, and that's how other people find it.

---

## 🛠️ For developers

It uses [Confucius4-R2T2](https://github.com/netease-youdao/Confucius4-R2T2) for speech recognition and a local LLM for translation, both on
[llama.cpp](https://github.com/ggml-org/llama.cpp) with Vulkan, so it needs no CUDA or ROCm. The app is Python and PySide6; the extension is plain Manifest V3.

- [Technical guide](docs/technical.md): run from source, architecture, models, command line, benchmarks, comparison with other tools
- [Browser extension](docs/browser-extension.md) and [video players](docs/video-players.md): how each one works and stays in sync

**Next up:** Chrome Web Store and Edge listings, captions for a single app, Linux, and lower live delay.
Ideas and pull requests are welcome; please open an issue first for anything large.

## 📄 License and credits

The code is [MIT](LICENSE). The models keep their own licenses:
Confucius4-R2T2 ([NetEase Model Use License](https://huggingface.co/netease-youdao/Confucius4-R2T2)), Qwen3 (Apache 2.0), Silero VAD (MIT), Whisper (MIT).

Built on [llama.cpp](https://github.com/ggml-org/llama.cpp), [Confucius4-R2T2](https://github.com/netease-youdao/Confucius4-R2T2) by NetEase Youdao,
[Qwen3](https://github.com/QwenLM/Qwen3), [Silero VAD](https://github.com/snakers4/silero-vad) and [PySide6](https://doc.qt.io/qtforpython-6/).
Benchmark audio and transcript © Okkei Japanese / Japanese with Shun, used for evaluation only and not redistributed.
