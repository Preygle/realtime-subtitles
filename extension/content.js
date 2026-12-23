// Realtime Subtitles: finds the page's main video, reports where the viewer
// is, and draws the pre-generated subtitles over it in sync with the video's
// own clock (so pausing, seeking and playback speed just work).
(() => {
  if (window.__rtsubsLoaded) return;
  window.__rtsubsLoaded = true;

  const MIN_AREA = 200 * 110; // ignore thumbnails and tiny previews
  const BUSY = new Set(["starting", "loading", "working", "downloading", "live-starting"]);
  const LIVE_LINES = 2;       // live captions on screen at once
  const LIVE_HOLD_MS = 6000;  // how long a finished live line stays up

  let port = null;
  let video = null;
  let videoKey = "";
  let encrypted = false;      // the stream announced DRM ("encrypted" event)
  let cues = [];
  let live = [];              // [{ id, text, final, at }], oldest first
  let status = {};
  let visible = true;
  let lastText = null;
  let lastNotice = null;
  let host = null;
  let box = null;
  let notice = null;
  let dead = false;

  // ---------------------------------------------------------- messaging
  function connectPort() {
    if (dead) return;
    try {
      port = chrome.runtime.connect({ name: "rtsubs-frame" });
    } catch {
      dead = true; // the extension was reloaded or removed
      return;
    }
    port.onMessage.addListener(onMessage);
    port.onDisconnect.addListener(() => {
      port = null;
      if (!chrome.runtime?.id) { dead = true; return; }
      // The background worker restarted: announce the video again (which
      // reconnects). Pages without a video never connect at all.
      setTimeout(() => { videoKey = ""; announce(); }, 500);
    });
  }

  function postMessage(message) {
    if (!port) connectPort();
    try { port?.postMessage(message); } catch { /* reconnecting */ }
  }

  function onMessage(msg) {
    if (msg.type === "cues") {
      cues = msg.cues || [];
      lastText = null;
    } else if (msg.type === "status") {
      status = msg.status || {};
    } else if (msg.type === "visible") {
      visible = msg.on;
    } else if (msg.type === "live") {
      onLive(msg);
    }
  }

  function onLive(msg) {
    if (msg.clear) { live = []; return; }
    if (!msg.text) return;
    const entry = live.find((e) => e.id === msg.id);
    if (entry) Object.assign(entry, { text: msg.text, final: msg.final, at: Date.now() });
    else live.push({ id: msg.id, text: msg.text, final: msg.final, at: Date.now() });
    live.sort((a, b) => a.id - b.id);
    live = live.slice(-LIVE_LINES);
  }

  function liveText() {
    const now = Date.now();
    live = live.filter((e) => !e.final || now - e.at < LIVE_HOLD_MS);
    return live.map((e) => e.text).join("\n");
  }

  // ---------------------------------------------------------- the video
  // Many sites build their player as a web component (<shreddit-player>,
  // <play-av>), whose <video> sits in a shadow tree the page search can't see.
  function shadowOf(el) {
    return el.localName.includes("-") ? chrome.dom.openOrClosedShadowRoot(el) : null;
  }

  function findVideos(root = document, found = []) {
    for (const el of root.querySelectorAll("*")) {
      if (el.localName === "video") found.push(el);
      else {
        const inner = shadowOf(el);
        if (inner) findVideos(inner, found);
      }
    }
    return found;
  }

  // Where the overlay has to live to be seen: the page, or the innermost
  // fullscreen element (the document only reports the component around it).
  function overlayParent() {
    let el = document.fullscreenElement;
    if (!el) return document.documentElement;
    for (let root = shadowOf(el); root; root = shadowOf(el)) {
      if (!root.fullscreenElement) return root;
      el = root.fullscreenElement;
    }
    return el;
  }

  function visibleArea(r) {
    const w = Math.min(r.right, innerWidth) - Math.max(r.left, 0);
    const h = Math.min(r.bottom, innerHeight) - Math.max(r.top, 0);
    return Math.max(0, w) * Math.max(0, h);
  }

  // The video being watched: one playing with sound (even scrolled away),
  // else the one filling most of the screen. Pages also hold previews, and
  // GIFs further down that can be larger than the main video.
  function pickVideo() {
    let best = null;
    let bestRank = [];
    for (const v of findVideos()) {
      const r = v.getBoundingClientRect();
      if (r.width * r.height < MIN_AREA) continue;
      const audible = !v.paused && !v.muted && v.volume > 0;
      const rank = [audible, visibleArea(r), r.width * r.height];
      const i = rank.findIndex((x, n) => x !== bestRank[n]);
      if (!best || (i >= 0 && rank[i] > bestRank[i])) {
        best = v;
        bestRank = rank;
      }
    }
    return best;
  }

  function pageUrl() {
    return location.href.split("#")[0];
  }

  function announce() {
    if (!video || video.readyState < 1 || !(video.duration > 0)) return;
    const src = video.currentSrc || "";
    // Players often attach their DRM keys after the metadata has loaded.
    const drm = encrypted || !!video.mediaKeys;
    const key = `${pageUrl()}|${src.startsWith("blob:") ? "" : src}|${drm}`;
    if (key === videoKey) return;
    videoKey = key;
    cues = [];
    status = {};
    lastText = null;
    postMessage({
      type: "video",
      page_url: pageUrl(),
      src,
      duration: video.duration,
      position: video.currentTime,
      drm,
    });
  }

  function reportPosition() {
    if (video && videoKey) postMessage({ type: "position", time: video.currentTime });
  }

  function onEncrypted() {
    encrypted = true;
    announce();
  }

  function watch(v) {
    if (v === video) return;
    if (video) {
      for (const e of ["loadedmetadata", "durationchange", "emptied"]) video.removeEventListener(e, announce);
      video.removeEventListener("encrypted", onEncrypted);
      video.removeEventListener("seeked", reportPosition);
      video.removeEventListener("play", reportPosition);
    }
    video = v;
    videoKey = "";
    encrypted = false;
    if (!v) return;
    for (const e of ["loadedmetadata", "durationchange", "emptied"]) v.addEventListener(e, announce);
    v.addEventListener("encrypted", onEncrypted);
    v.addEventListener("seeked", reportPosition);
    v.addEventListener("play", reportPosition);
    announce();
  }

  setInterval(() => {
    if (dead) return;
    watch(pickVideo());
    announce(); // catches single-page sites changing video without a reload
    if (video && !video.paused) reportPosition();
  }, 2000);

  // ---------------------------------------------------------- rendering
  function makeOverlay() {
    host = document.createElement("rtsubs-overlay");
    const root = host.attachShadow({ mode: "closed" });
    root.innerHTML = `
      <style>
        :host { all: initial; position: fixed; pointer-events: none; z-index: 2147483647;
                display: none; contain: layout style; }
        .box { position: absolute; left: 4%; right: 4%; text-align: center;
               font-family: "Netflix Sans", "Helvetica Neue", Helvetica, Arial, "Noto Sans",
                            "Yu Gothic UI", "Microsoft YaHei", "Malgun Gothic", sans-serif;
               font-weight: 600; color: #fff; line-height: 1.22; letter-spacing: 0.01em;
               text-shadow: 0 0 0.25em rgba(0,0,0,0.9), 0 0 0.08em #000, 0.04em 0.04em 0.08em #000; }
        .line { display: inline-block; white-space: pre; }
        .notice { position: absolute; top: 3%; left: 2.5%; padding: 0.35em 0.75em;
                  border-radius: 1em; background: rgba(20,24,34,0.78); color: #dfe6f3;
                  font: 500 13px "Segoe UI", system-ui, sans-serif; display: none; }
      </style>
      <div class="box"></div><div class="notice"></div>`;
    box = root.querySelector(".box");
    notice = root.querySelector(".notice");
  }

  function cueAt(t) {
    let lo = 0;
    let hi = cues.length - 1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (cues[mid][1] <= t) lo = mid + 1;
      else if (cues[mid][0] > t) hi = mid - 1;
      else return cues[mid];
    }
    return null;
  }

  function noticeText() {
    if (BUSY.has(status.state) && !cueAt(video.currentTime)) {
      return status.message || "Preparing subtitles...";
    }
    if (["error", "protected", "live", "unsupported", "disconnected"].includes(status.state)) {
      return `Subtitles: ${status.message || status.state}`;
    }
    return "";
  }

  function render() {
    requestAnimationFrame(render);
    if (dead || !video || !visible || !videoKey) {
      if (host) host.style.display = "none";
      return;
    }
    if (!host) makeOverlay();
    // A video that changed length is an ad playing in the same player.
    const ad = status.duration > 0 && Number.isFinite(video.duration) &&
               Math.abs(status.duration - video.duration) > 3;

    const parent = overlayParent();
    if (host.parentNode !== parent) parent.appendChild(host);
    const r = video.getBoundingClientRect();
    if (r.width < 50 || r.height < 30) { host.style.display = "none"; return; }
    host.style.display = "block";
    host.style.left = `${r.left}px`;
    host.style.top = `${r.top}px`;
    host.style.width = `${r.width}px`;
    host.style.height = `${r.height}px`;
    box.style.fontSize = `${Math.max(14, Math.round(r.height * 0.048))}px`;
    box.style.bottom = `${Math.round(r.height * 0.08)}px`;

    let text;
    if (status.state === "live-on") {
      text = liveText();
    } else {
      const cue = ad ? null : cueAt(video.currentTime);
      text = cue ? cue[2] : "";
    }
    if (text !== lastText) {
      box.replaceChildren();
      text.split("\n").forEach((line, i) => {
        if (i) box.appendChild(document.createElement("br"));
        const span = document.createElement("span");
        span.className = "line";
        span.textContent = line;
        box.appendChild(span);
      });
      lastText = text;
    }
    const message = ad ? "" : noticeText();
    if (message !== lastNotice) {
      notice.textContent = message;
      notice.style.display = message ? "block" : "none";
      lastNotice = message;
    }
  }

  watch(pickVideo());
  requestAnimationFrame(render);
})();
