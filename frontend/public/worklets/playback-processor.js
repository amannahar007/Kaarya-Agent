/**
 * AudioWorkletProcessor: 24,000 Hz jitter-buffered PCM16 playback with
 * instant queue flush on barge-in interruption and real output RMS telemetry.
 */
class PlaybackProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.inputRate = 24000;
    this.capacity = 240000; // 10s @ 24 kHz
    this.ring = new Float32Array(this.capacity);
    this.readIndex = 0;
    this.writeIndex = 0;
    this.buffered = 0;
    this.prebufferSamples = 1920; // 80ms jitter pre-roll @ 24 kHz
    this.buffering = true;
    this.srcFrac = 0;
    this.currentSample = 0;
    this.nextSample = 0;
    this.frameCounter = 0;

    this.port.onmessage = (event) => {
      const msg = event.data;
      if (!msg) return;
      if (msg.type === "flush") {
        this.readIndex = 0;
        this.writeIndex = 0;
        this.buffered = 0;
        this.buffering = true;
        this.srcFrac = 0;
        this.currentSample = 0;
        this.nextSample = 0;
        this.port.postMessage({ type: "rms", rms: 0 });
        return;
      }
      if (msg.type === "enqueue" && msg.buffer) {
        const pcm16 = new Int16Array(msg.buffer);
        for (let i = 0; i < pcm16.length; i += 1) {
          if (this.buffered >= this.capacity) {
            // Overwrite oldest sample to bound memory under extreme stall
            this.readIndex = (this.readIndex + 1) % this.capacity;
            this.buffered -= 1;
          }
          this.ring[this.writeIndex] = pcm16[i] / 32768;
          this.writeIndex = (this.writeIndex + 1) % this.capacity;
          this.buffered += 1;
        }
        if (this.buffering && this.buffered >= this.prebufferSamples) {
          this.buffering = false;
        }
      }
    };
  }

  _popSample() {
    if (this.buffered <= 0) {
      return 0;
    }
    const val = this.ring[this.readIndex];
    this.readIndex = (this.readIndex + 1) % this.capacity;
    this.buffered -= 1;
    return val;
  }

  process(_inputs, outputs) {
    const output = outputs[0];
    if (!output || !output[0]) {
      return true;
    }
    const channel = output[0];

    if (this.buffering || this.buffered === 0) {
      channel.fill(0);
      if (this.buffered === 0) {
        this.buffering = true;
      }
      this.frameCounter += 1;
      if (this.frameCounter % 8 === 0) {
        this.port.postMessage({ type: "rms", rms: 0 });
      }
      return true;
    }

    let sumSq = 0;
    const step = this.inputRate / sampleRate;

    if (Math.abs(step - 1) < 0.001) {
      for (let i = 0; i < channel.length; i += 1) {
        const s = this.buffered > 0 ? this._popSample() : 0;
        channel[i] = s;
        sumSq += s * s;
      }
    } else {
      for (let i = 0; i < channel.length; i += 1) {
        if (this.srcFrac >= 1 || (this.currentSample === 0 && this.nextSample === 0 && this.buffered > 0)) {
          while (this.srcFrac >= 1 && this.buffered > 0) {
            this.currentSample = this.nextSample;
            this.nextSample = this._popSample();
            this.srcFrac -= 1;
          }
        }
        const s = this.currentSample + (this.nextSample - this.currentSample) * this.srcFrac;
        channel[i] = s;
        sumSq += s * s;
        this.srcFrac += step;
      }
    }

    if (this.buffered === 0) {
      this.buffering = true;
    }

    this.frameCounter += 1;
    if (this.frameCounter % 6 === 0) {
      this.port.postMessage({
        type: "rms",
        rms: Math.sqrt(sumSq / channel.length),
      });
    }
    return true;
  }
}

registerProcessor("dukaan-playback-processor", PlaybackProcessor);
