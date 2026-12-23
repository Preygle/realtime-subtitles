// Realtime Subtitles: background service worker.
//
// Connects each video the content scripts find to the desktop app, which
// pre-generates subtitles ahead of the playhead. The app is started through
// native messaging (only this extension may launch it); after that all
// traffic goes over a localhost WebSocket that needs the token the app hands
// back. The worker also remembers which stream URLs each tab's player loads,
// for sites the app can't read by page address alone.
//
// Where nothing can be read ahead (DRM-protected video, live streams), the
// popup offers live captions instead: the tab's own sound is captured (only
// after the user clicks) and captioned in real time by the app.

const HOST = "io.github.preygle.realtime_subtitles";
const DEFAULTS = { enabled: true, target: "English", spoken: "", disabledSites: [] };

let ws = null;
let connecting = null;
let keepAlive = null;
let service = null; // { port, token } from the app

// tabIds with live captions running (or starting)
const liveTabs = new Set();

// sid ("tabId:frameId") -> { port, tabId, video, status, cues, language }
const sessions = new Map();
// tabId -> recent media/stream URLs requested by that tab's player
const mediaByTab = new Map();

// ------------------------------------------------------------ settings
async function settings() {
  return { ...DEFAULTS, ...(await chrome.storage.sync.get(DEFAULTS)) };
}

function siteOf(url) {
  try { return new URL(url).hostname; } catch { return ""; }
}

// ------------------------------------------------------------ stream URLs
const STREAM = /\.(m3u8|mpd)(\?|$)/i;
const MEDIA_FILE = /\.(mp4|m4a|m4v|webm|mov|mp3|aac|ogg|opus)(\?|$)/i;

const WATCHED = { urls: ["<all_urls>"], types: ["media", "xmlhttprequest", "other"] };
const WHOLE_FILE = 1_000_000; // bytes: smaller ranged files are init segments or sounds

function rememberMedia(details, manifest) {
  const list = mediaByTab.get(details.tabId) || [];
  if (list.some((e) => e.url === details.url)) return;
  // Playlists first: they cover the whole video, a media file may be one segment.
  list.push({ url: details.url, manifest, at: Date.now(), frameId: details.frameId });
  list.sort((a, b) => (b.manifest - a.manifest) || (b.at - a.at));
  mediaByTab.set(details.tabId, list.slice(0, 12));
}

chrome.webRequest.onBeforeRequest.addListener((details) => {
  if (details.tabId < 0 || !/^https?:/.test(details.url)) return;
  const manifest = STREAM.test(details.url);
  if (manifest || details.type === "media" || MEDIA_FILE.test(details.url)) rememberMedia(details, manifest);
}, WATCHED);

// Many players use addresses that don't look like media: go by what the server
// says it sent. A file fetched in ranges is the whole track, not one segment.
chrome.webRequest.onHeadersReceived.addListener((details) => {
  if (details.tabId < 0 || details.statusCode >= 300) return;
  const header = (name) => details.responseHeaders?.find((h) => h.name.toLowerCase() === name)?.value || "";
  const type = header("content-type").toLowerCase();
  if (/mpegurl|dash\+xml/.test(type)) {
    rememberMedia(details, true);
  } else if (/^(audio|video)\/(mp4|webm|mpeg|ogg)/.test(type)) {
    const total = Number(header("content-range").split("/")[1]);
    if (total >= WHOLE_FILE) rememberMedia(details, false);
  }
}, WATCHED, ["responseHeaders"]);

chrome.tabs.onRemoved.addListener((tabId) => mediaByTab.delete(tabId));

// ------------------------------------------------------------ the app
async function connect() {
  if (ws && ws.readyState === WebSocket.OPEN) return ws;
  if (connecting) return connecting;
  connecting = (async () => {
    let reply;
    try {
      reply = await chrome.runtime.sendNativeMessage(HOST, { type: "connect" });
    } catch (err) {
      throw new Error("The Realtime Subtitles app isn't installed (or needs reinstalling).");
    }
    if (!reply || !reply.ok) throw new Error(reply?.error || "The app could not start.");
    service = { port: reply.port, token: reply.token };
    const sock = new WebSocket(`ws://127.0.0.1:${reply.port}/?token=${encodeURIComponent(reply.token)}`);
    await new Promise((resolve, reject) => {
      sock.onopen = resolve;
      sock.onerror = () => reject(new Error("Could not reach the app."));
    });
    sock.onmessage = (event) => onServiceMessage(JSON.parse(event.data));
    sock.onclose = () => {
      ws = null;
      clearInterval(keepAlive);
      for (const s of sessions.values()) {
        updateStatus(s, { state: "disconnected", message: "The app stopped. It restarts when you play a video." });
      }
    };
    ws = sock;
    // An open WebSocket with traffic keeps the service worker alive.
    clearInterval(keepAlive);
    keepAlive = setInterval(() => send({ type: "ping" }), 20000);
    return sock;
  })();
  try {
    return await connecting;
  } finally {
    connecting = null;
  }
}

function send(message) {
  if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(message));
}

function onServiceMessage(msg) {
  const s = sessions.get(msg.sid);
  if (!s) return;
  if (msg.type === "status") {
    updateStatus(s, msg);
  } else if (msg.type === "cues") {
    s.cues = msg.cues;
    s.language = msg.language;
    post(s, { type: "cues", cues: msg.cues });
  }
}

function updateStatus(s, status) {
  s.status = { ...s.status, ...status };
  post(s, { type: "status", status: s.status });
}

function post(s, message) {
  try { s.port.postMessage(message); } catch { /* frame gone */ }
}

// ------------------------------------------------------------ videos
async function openSession(s) {
  const cfg = await settings();
  const video = s.video;
  if (!cfg.enabled || cfg.disabledSites.includes(siteOf(video.page_url))) {
    updateStatus(s, { state: "off", message: "Turned off for this site." });
    send({ type: "close", sid: s.sid });
    return;
  }
  if (liveTabs.has(s.tabId)) return; // live captions already cover this tab
  if (video.drm || !Number.isFinite(video.duration)) send({ type: "close", sid: s.sid });
  if (video.drm) {
    updateStatus(s, {
      state: "protected",
      message: "This video is DRM-protected, so it can't be read ahead. Live captions are available from the toolbar button.",
    });
    return;
  }
  if (!Number.isFinite(video.duration)) {
    updateStatus(s, { state: "live", message: "Live streams can't be read ahead. Live captions are available from the toolbar button." });
    return;
  }
  updateStatus(s, { state: "starting", message: "Starting Realtime Subtitles..." });
  try {
    await connect();
  } catch (err) {
    updateStatus(s, { state: "error", message: err.message });
    return;
  }
  // The video's own frame first: pages often embed ads with videos of their own.
  const frameId = Number(s.sid.split(":")[1]);
  const media = (mediaByTab.get(s.tabId) || [])
    .slice()
    .sort((a, b) => (b.frameId === frameId) - (a.frameId === frameId))
    .map((e) => e.url);
  if (video.src && /^https?:/.test(video.src) && !media.includes(video.src)) media.unshift(video.src);
  send({
    type: "open",
    sid: s.sid,
    page_url: video.page_url,
    media_urls: media,
    headers: { Referer: video.page_url, "User-Agent": navigator.userAgent },
    duration: video.duration,
    position: video.position,
    target: cfg.target,
    spoken: cfg.spoken,
  });
}

chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== "rtsubs-frame" || !port.sender?.tab) return;
  const tabId = port.sender.tab.id;
  const sid = `${tabId}:${port.sender.frameId || 0}`;
  const s = { sid, port, tabId, video: null, status: {}, cues: [], language: "" };
  sessions.set(sid, s);

  port.onMessage.addListener((msg) => {
    if (msg.type === "video") {
      s.video = msg;
      s.cues = [];
      openSession(s);
    } else if (msg.type === "position" && s.video) {
      s.video.position = msg.time;
      if (s.status.state === "disconnected") {
        // The app shut down while idle: playing again starts it again.
        s.status.state = "starting";
        openSession(s);
      } else {
        send({ type: "position", sid, time: msg.time });
      }
    }
  });
  port.onDisconnect.addListener(() => {
    sessions.delete(sid);
    send({ type: "close", sid });
  });
});

// ------------------------------------------------------------ live captions
function tabSessions(tabId) {
  return [...sessions.values()].filter((s) => s.tabId === tabId && s.video);
}

async function ensureOffscreen() {
  const existing = await chrome.runtime.getContexts({ contextTypes: ["OFFSCREEN_DOCUMENT"] });
  if (existing.length) return;
  await chrome.offscreen.createDocument({
    url: "offscreen.html",
    reasons: ["USER_MEDIA"],
    justification: "Captions the tab's sound for videos that can't be read ahead.",
  });
}

async function startLive(tabId, streamId) {
  const cfg = await settings();
  liveTabs.add(tabId);
  for (const s of tabSessions(tabId)) {
    send({ type: "close", sid: s.sid });
    s.cues = [];
    post(s, { type: "cues", cues: [] });
    updateStatus(s, { state: "live-starting", message: "Starting live captions...", ready_until: 0, tier: "live (tab audio)" });
  }
  try {
    await connect();
    await ensureOffscreen();
  } catch (err) {
    liveTabs.delete(tabId);
    for (const s of tabSessions(tabId)) updateStatus(s, { state: "error", message: err.message });
    return;
  }
  chrome.runtime.sendMessage({
    target: "offscreen", type: "capture-start", tabId, streamId,
    port: service.port, token: service.token, language: cfg.target, spoken: cfg.spoken,
  });
}

function stopLive(tabId) {
  if (!liveTabs.has(tabId)) return;
  chrome.runtime.sendMessage({ target: "offscreen", type: "capture-stop", tabId });
}

function onLiveStatus(tabId, state, message) {
  if (state === "stopped" || state === "error") liveTabs.delete(tabId);
  for (const s of tabSessions(tabId)) {
    post(s, { type: "live", clear: true });
    if (state === "running") {
      updateStatus(s, { state: "live-on", message: "" });
    } else if (state === "starting") {
      updateStatus(s, { state: "live-starting", message: message || "Starting live captions..." });
    } else if (state === "error") {
      updateStatus(s, { state: "error", message: message || "Live captions stopped." });
    } else {
      updateStatus(s, { state: "", message: "", tier: "" });
      openSession(s); // back to whatever this video supports
    }
  }
}

chrome.tabs.onRemoved.addListener((tabId) => stopLive(tabId));
chrome.tabs.onUpdated.addListener((tabId, change) => {
  if (change.url) stopLive(tabId); // a new page: its own video, its own choice
});

// ------------------------------------------------------------ popup
chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg.type === "popup-state") {
    const list = tabSessions(msg.tabId)
      .map((s) => ({ sid: s.sid, status: s.status, video: s.video, cueCount: s.cues.length }));
    reply({ sessions: list, live: liveTabs.has(msg.tabId) });
  } else if (msg.type === "popup-cues") {
    const s = sessions.get(msg.sid);
    reply({ cues: s ? s.cues : [], title: s?.status?.title || "", language: s?.language || "" });
  } else if (msg.type === "settings-changed") {
    applySettings(msg.previous);
  } else if (msg.type === "live-start") {
    startLive(msg.tabId, msg.streamId);
  } else if (msg.type === "live-stop") {
    stopLive(msg.tabId);
  } else if (msg.type === "live-event" && sender.url?.endsWith("/offscreen.html")) {
    for (const s of tabSessions(msg.tabId)) post(s, { type: "live", id: msg.id, text: msg.text, final: msg.final });
  } else if (msg.type === "live-status" && sender.url?.endsWith("/offscreen.html")) {
    onLiveStatus(msg.tabId, msg.state, msg.message);
  }
  return false;
});

async function applySettings(previous) {
  const cfg = await settings();
  for (const tabId of [...liveTabs]) {
    // Live captions use the settings they started with: restart to apply new ones.
    if (cfg.target !== previous.target || cfg.spoken !== previous.spoken || !cfg.enabled) stopLive(tabId);
  }
  for (const s of sessions.values()) {
    if (!s.video || liveTabs.has(s.tabId)) continue;
    const site = siteOf(s.video.page_url);
    const wasOn = previous.enabled && !previous.disabledSites.includes(site);
    const isOn = cfg.enabled && !cfg.disabledSites.includes(site);
    post(s, { type: "visible", on: isOn });
    if (isOn && !wasOn) {
      openSession(s);
    } else if (!isOn && wasOn) {
      send({ type: "close", sid: s.sid });
      updateStatus(s, { state: "off", message: "Turned off for this site." });
    } else if (isOn && (cfg.target !== previous.target || cfg.spoken !== previous.spoken)) {
      send({
        type: "language",
        sid: s.sid,
        target: cfg.target,
        ...(cfg.spoken !== previous.spoken ? { spoken: cfg.spoken } : {}),
      });
    }
  }
}
