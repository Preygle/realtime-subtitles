[← Back to the README](../README.md)

# Video players: full guide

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


