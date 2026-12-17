// Realtime Subtitles: live captions from a tab's own audio.
//
// Only used where pre-generation is impossible (DRM-protected video, live
// streams). Capturing a tab silences it, so the audio is played straight back
// at full quality; a separate 16 kHz copy goes to the app for captioning.

const captures = new Map(); // tabId -> { stream, player, context, ws }

chrome.runtime.onMessage.addListener((msg) => {
  if (msg.target !== "offscreen") return;
  if (msg.type === "capture-start") start(msg).catch((err) => report(msg.tabId, "error", err.message));
  if (msg.type === "capture-stop") stop(msg.tabId);
});

function report(tabId, state, message = "") {
  chrome.runtime.sendMessage({ type: "live-status", tabId, state, message });
}

async function start({ tabId, streamId, port, token, language, spoken }) {
  stop(tabId);
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { mandatory: { chromeMediaSource: "tab", chromeMediaSourceId: streamId } },
    video: false,
  });
  const player = new Audio();
  player.srcObject = stream;
  await player.play();

  const ws = new WebSocket(`ws://127.0.0.1:${port}/?live=1&token=${encodeURIComponent(token)}`);
  ws.binaryType = "arraybuffer";
  await new Promise((resolve, reject) => {
    ws.onopen = resolve;
    ws.onerror = () => reject(new Error("Could not reach the app."));
  });
  ws.send(JSON.stringify({ type: "live-start", target: language, spoken }));

  const context = new AudioContext({ sampleRate: 16000 });
  await context.resume();
  await context.audioWorklet.addModule("capture-worklet.js");
  const node = new AudioWorkletNode(context, "rtsubs-capture");
  node.port.onmessage = (e) => { if (ws.readyState === WebSocket.OPEN) ws.send(e.data); };
  context.createMediaStreamSource(stream).connect(node);

  ws.onmessage = (event) => {
    const msg = JSON.parse(event.data);
    if (msg.type === "live") {
      chrome.runtime.sendMessage({ type: "live-event", tabId, id: msg.id, text: msg.text, final: msg.final });
    } else if (msg.type === "live-status") {
      report(tabId, msg.state, msg.message || "");
    }
  };
  ws.onclose = () => { if (captures.get(tabId)?.ws === ws) stop(tabId, true); };
  captures.set(tabId, { stream, player, context, ws });
  report(tabId, "starting", "Loading the models...");
}

function stop(tabId, closedByApp = false) {
  const c = captures.get(tabId);
  if (!c) return;
  captures.delete(tabId);
  c.stream.getTracks().forEach((t) => t.stop());
  c.player.srcObject = null;
  c.context.close();
  if (c.ws.readyState === WebSocket.OPEN) c.ws.close();
  report(tabId, "stopped", closedByApp ? "The app stopped live captions." : "");
}
