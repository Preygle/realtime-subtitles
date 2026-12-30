[← Back to the README](../README.md)

# Browser extension: full guide

<img src="extension_demo.png" alt="Spanish subtitles over a video with English narration, with the extension's popup open saying the whole video is ready" width="820">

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

## Set it up

**With the installed app** (Chrome or Edge):

1. Install the app ([Quick start](../README.md#-get-started-in-3-steps)). The installer also registers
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

**From source:** install the app as in [Run from source](technical.md#run-from-source).
Register the helper once, then load `extension\` from the repo as in step 2:

```powershell
python -m rtsubs --register-native-host     # undo with --unregister-native-host
```

## Using it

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

## Which sites work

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

## Live captions (DRM-protected video and live streams)

**DRM-protected streams are never decrypted or read.** For those, and for
anything else that can't be read ahead, the toolbar button offers **Start
live captions**:
- Chrome hands the extension the tab's sound (you keep hearing it as normal).
- The app captions it with the same real-time pipeline as the desktop overlay.
- Captions appear about a second after the speech, two lines at a time.
- **Stop live captions**, closing the tab, or going to another page ends them.

## Subtitle layout

Subtitles follow the Netflix Timed Text Style Guide:
- At most 2 lines of up to 42 characters (16 for Chinese and Korean, 13 for Japanese), broken at natural points.
- On screen between ⅚ s and 7 s, within reading speed (20 characters per second for English).
- A 2-frame gap between subtitles, and short gaps closed so subtitles don't flicker.
- Speech-recognition fragments are joined into whole sentences before
  translation, so the translator never sees half a sentence.

## Privacy

- Your speech models run on your PC. The only outside requests are yt-dlp and
  ffmpeg fetching the video's audio from the site you are watching.
- The app listens only on `127.0.0.1`.
- It accepts only this extension, which must present the extension's origin
  and a random per-session token. Other websites can't talk to it.
- Only the page address, the player's stream addresses, and the `Referer` and
  `User-Agent` headers are passed to the app. Cookies never are.

## When it doesn't work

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

