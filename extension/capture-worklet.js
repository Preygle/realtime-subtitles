// Runs on the audio thread: batches the (already 16 kHz, mono) samples into
// ~100 ms chunks of 16-bit PCM and hands them to the offscreen page.
class Capture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.buffer = new Int16Array(1600);
    this.length = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input.length) return true;
    const channels = input.length;
    const frames = input[0].length;
    for (let i = 0; i < frames; i++) {
      let sum = 0;
      for (let c = 0; c < channels; c++) sum += input[c][i];
      const v = Math.max(-1, Math.min(1, sum / channels));
      this.buffer[this.length++] = v < 0 ? v * 0x8000 : v * 0x7fff;
      if (this.length === this.buffer.length) {
        this.port.postMessage(this.buffer.buffer, [this.buffer.buffer]);
        this.buffer = new Int16Array(1600);
        this.length = 0;
      }
    }
    return true;
  }
}

registerProcessor("rtsubs-capture", Capture);
