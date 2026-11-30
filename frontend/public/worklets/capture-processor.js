/**
 * AudioWorkletProcessor: Captures mono microphone audio at context sampleRate,
 * resamples to 16,000 Hz 16-bit little-endian PCM, and computes real RMS amplitude.
 */
class CaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.targetRate = 16000;
    this.chunkSize = 640; // 40ms @ 16 kHz
    this.outBuffer = new Int16Array(this.chunkSize);
    this.outOffset = 0;
    this.srcFrac = 0;
    this.lastSample = 0;
    this.muted = false;
    this.frameCounter = 0;

    this.port.onmessage = (event) => {
      const msg = event.data;
      if (msg && msg.type === "set-muted") {
        this.muted = Boolean(msg.muted);
      }
    };
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0] || input[0].length === 0) {
      return true;
    }

    const channel = input[0];
    if (this.muted) {
      this.frameCounter += 1;
      if (this.frameCounter % 6 === 0) {
        this.port.postMessage({ type: "rms", rms: 0 });
      }
      return true;
    }

    let sumSq = 0;
    for (let i = 0; i < channel.length; i += 1) {
      const s = channel[i];
      sumSq += s * s;
    }
    const rms = Math.sqrt(sumSq / channel.length);

    const ratio = sampleRate / this.targetRate;
    let pos = this.srcFrac;

    while (pos < channel.length) {
      const idx0 = Math.floor(pos);
      const frac = pos - idx0;
      const s0 = idx0 < 0 ? this.lastSample : channel[idx0];
      const s1 = idx0 + 1 < channel.length ? channel[idx0 + 1] : s0;
      const sample = s0 + (s1 - s0) * frac;
      const clamped = Math.max(-1, Math.min(1, sample));
      this.outBuffer[this.outOffset] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
      this.outOffset += 1;

      if (this.outOffset >= this.chunkSize) {
        const copy = new Int16Array(this.outBuffer);
        this.port.postMessage(
          { type: "audio", buffer: copy.buffer, rms },
          [copy.buffer]
        );
        this.outOffset = 0;
      }
      pos += ratio;
    }

    this.srcFrac = pos - channel.length;
    this.lastSample = channel[channel.length - 1];
    return true;
  }
}

registerProcessor("dukaan-capture-processor", CaptureProcessor);
