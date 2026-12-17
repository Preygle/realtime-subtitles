// Realtime Subtitles popup: settings, progress for the current tab, downloads.

const LANGUAGES = [
  "English", "Chinese", "Cantonese", "Japanese", "Korean", "Spanish", "French", "German",
  "Russian", "Portuguese", "Italian", "Arabic", "Hindi", "Indonesian", "Vietnamese", "Thai",
  "Turkish", "Dutch", "Polish", "Swedish", "Danish", "Finnish", "Czech", "Greek", "Romanian",
  "Hungarian", "Persian", "Malay", "Filipino", "Macedonian", "Ukrainian", "Hebrew", "Norwegian",
];
const DEFAULTS = { enabled: true, target: "English", spoken: "", disabledSites: [] };
const STATES = {
  starting: "Starting...",
  loading: "Loading the models...",
  working: "Preparing subtitles ahead of you",
  downloading: "Downloading the audio...",
  ready: "Subtitles ready",
  "live-starting": "Starting live captions...",
  "live-on": "Live captions on",
};
// Where reading ahead is impossible, live captions are offered instead.
const LIVE_OFFERED = new Set(["protected", "live", "error", "unsupported"]);

const $ = (id) => document.getElementById(id);
let tab = null;
let site = "";
let current = null;

function fill(select, options, value) {
  for (const [val, label] of options) select.add(new Option(label, val));
  select.value = value;
}

function clock(seconds) {
  if (!Number.isFinite(seconds)) return "--:--";
  const s = Math.max(0, Math.round(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${sec}` : `${m}:${sec}`;
}

async function getSettings() {
  return { ...DEFAULTS, ...(await chrome.storage.sync.get(DEFAULTS)) };
}

async function save(change) {
  const previous = await getSettings();
  await chrome.storage.sync.set(change);
  chrome.runtime.sendMessage({ type: "settings-changed", previous });
}

async function init() {
  [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  try { site = new URL(tab.url).hostname; } catch { site = ""; }
  const cfg = await getSettings();

  fill($("target"), [["original", "Original language (no translation)"], ...LANGUAGES.map((l) => [l, l])], cfg.target);
  fill($("spoken"), [["", "Auto-detect"], ...LANGUAGES.map((l) => [l, l])], cfg.spoken);
  $("enabled").checked = cfg.enabled;
  $("site").textContent = site || "this site";
  $("siteOn").checked = !cfg.disabledSites.includes(site);
  $("siteOn").disabled = !site;

  $("enabled").onchange = (e) => save({ enabled: e.target.checked });
  $("target").onchange = (e) => save({ target: e.target.value });
  $("spoken").onchange = (e) => save({ spoken: e.target.value });
  $("siteOn").onchange = async (e) => {
    const sites = new Set((await getSettings()).disabledSites);
    if (e.target.checked) sites.delete(site); else sites.add(site);
    save({ disabledSites: [...sites] });
  };
  $("srt").onclick = () => download("srt");
  $("vtt").onclick = () => download("vtt");
  $("live").onclick = toggleLive;

  refresh();
  setInterval(refresh, 1000);
}

async function refresh() {
  const { sessions, live } = await chrome.runtime.sendMessage({ type: "popup-state", tabId: tab.id });
  // The main video: the one with subtitles, else the longest.
  current = sessions.sort((a, b) => (b.cueCount - a.cueCount) || (b.video.duration - a.video.duration))[0] || null;
  if (!current) return;
  const { status, video } = current;
  const offerLive = live || LIVE_OFFERED.has(status.state);
  $("live").hidden = $("liveNote").hidden = !offerLive;
  $("live").textContent = live ? "Stop live captions" : "Start live captions";
  $("live").dataset.on = live ? "1" : "";
  const duration = status.duration || video.duration;
  $("videoTitle").textContent = status.title || site || "Video";
  $("state").textContent = status.message || STATES[status.state] || "Waiting for the app...";

  const ready = status.ready_until || 0;
  const position = video.position || 0;
  const showBar = Number.isFinite(duration) && duration > 0 && ready > 0;
  $("progress").hidden = !showBar;
  if (showBar) {
    const covered = Math.min(ready, duration);
    $("ready").style.left = `${(Math.min(position, covered) / duration) * 100}%`;
    $("ready").style.width = `${(Math.max(0, covered - position) / duration) * 100}%`;
    $("head").style.left = `${(position / duration) * 100}%`;
    const ahead = ready - position;
    $("detail").textContent = ready >= duration - 1
      ? `Whole video ready · ${status.tier || ""}`
      : `Ready to ${clock(ready)}${ahead > 0 ? ` (${clock(ahead)} ahead)` : ""} · ${status.tier || ""}`;
  } else {
    $("detail").textContent = status.tier || "";
  }
  $("srt").disabled = $("vtt").disabled = current.cueCount === 0;
}

async function toggleLive() {
  if ($("live").dataset.on) {
    chrome.runtime.sendMessage({ type: "live-stop", tabId: tab.id });
    return;
  }
  $("live").disabled = true;
  try {
    // Only allowed right after the user clicks the extension, hence here.
    const streamId = await chrome.tabCapture.getMediaStreamId({ targetTabId: tab.id });
    chrome.runtime.sendMessage({ type: "live-start", tabId: tab.id, streamId });
  } catch (err) {
    $("state").textContent = `Couldn't capture this tab: ${err.message}`;
  } finally {
    $("live").disabled = false;
  }
}

function stamp(seconds, sep) {
  const ms = Math.round(Math.max(0, seconds) * 1000);
  const h = String(Math.floor(ms / 3600000)).padStart(2, "0");
  const m = String(Math.floor((ms % 3600000) / 60000)).padStart(2, "0");
  const s = String(Math.floor((ms % 60000) / 1000)).padStart(2, "0");
  return `${h}:${m}:${s}${sep}${String(ms % 1000).padStart(3, "0")}`;
}

async function download(kind) {
  if (!current) return;
  const { cues, title, language } = await chrome.runtime.sendMessage({ type: "popup-cues", sid: current.sid });
  const body = kind === "srt"
    ? cues.map(([s, e, t], i) => `${i + 1}\n${stamp(s, ",")} --> ${stamp(e, ",")}\n${t}\n`).join("\n")
    : "WEBVTT\n\n" + cues.map(([s, e, t]) => `${stamp(s, ".")} --> ${stamp(e, ".")}\n${t}\n`).join("\n");
  const name = `${(title || site || "subtitles").replace(/[\\/:*?"<>|]+/g, " ").trim().slice(0, 80)}.${language || "subs"}.${kind}`;
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([body], { type: "text/plain;charset=utf-8" }));
  link.download = name;
  link.click();
}

init();
