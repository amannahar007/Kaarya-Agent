import type { VoiceAction } from "./voiceState";

export interface VoiceClientConfig {
  apiBaseUrl: string;
  wsBaseUrl: string;
  dispatch: (action: VoiceAction) => void;
}

const MAX_WS_RECONNECTS = 3;

/**
 * Manages the full browser microphone capture (AudioWorklet @ 16 kHz PCM16),
 * WebSocket transport with short-lived signed token auth and bounded auto-reconnect,
 * and jitter-buffered 24 kHz PCM16 playback with instant barge-in queue flushing.
 */
export class VoiceSessionClient {
  private readonly cfg: VoiceClientConfig;
  private ws: WebSocket | null = null;
  private captureCtx: AudioContext | null = null;
  private playbackCtx: AudioContext | null = null;
  private micStream: MediaStream | null = null;
  private captureNode: AudioWorkletNode | null = null;
  private playbackNode: AudioWorkletNode | null = null;
  private closing = false;
  private reconnectAttempt = 0;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(cfg: VoiceClientConfig) {
    this.cfg = cfg;
  }

  async start(): Promise<void> {
    this.closing = false;
    this.reconnectAttempt = 0;
    this.clearReconnectTimer();
    this.cfg.dispatch({ type: "CONNECT_START" });

    try {
      // 1. Request microphone access (mono, echo cancellation + noise suppression)
      this.micStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });

      // 2. Initialize capture and playback AudioContexts + AudioWorklets once
      this.captureCtx = new AudioContext();
      await this.captureCtx.audioWorklet.addModule("/worklets/capture-processor.js");
      const source = this.captureCtx.createMediaStreamSource(this.micStream);
      this.captureNode = new AudioWorkletNode(this.captureCtx, "dukaan-capture-processor");

      this.playbackCtx = new AudioContext({ sampleRate: 24000 });
      await this.playbackCtx.audioWorklet.addModule("/worklets/playback-processor.js");
      this.playbackNode = new AudioWorkletNode(this.playbackCtx, "dukaan-playback-processor");
      this.playbackNode.connect(this.playbackCtx.destination);

      this.playbackNode.port.onmessage = (event) => {
        if (event.data?.type === "rms") {
          this.cfg.dispatch({ type: "SET_LEVELS", outputLevel: Number(event.data.rms) || 0 });
        }
      };

      this.captureNode.port.onmessage = (event) => {
        const msg = event.data;
        if (!msg) return;
        if (typeof msg.rms === "number") {
          this.cfg.dispatch({ type: "SET_LEVELS", inputLevel: msg.rms });
        }
        if (msg.type === "audio" && msg.buffer && this.ws && this.ws.readyState === WebSocket.OPEN) {
          this.ws.send(msg.buffer);
        }
      };

      source.connect(this.captureNode);

      // 3. Open authenticated WebSocket
      await this.openSocket();
    } catch (err) {
      this.teardownMedia();
      const message = err instanceof Error ? err.message : "Could not start voice session.";
      this.cfg.dispatch({ type: "ERROR", message });
    }
  }

  private async openSocket(): Promise<void> {
    if (this.closing) return;

    const tokenRes = await fetch(`${this.cfg.apiBaseUrl}/api/session/token`, {
      method: "POST",
    });
    if (!tokenRes.ok) {
      const text = await tokenRes.text();
      throw new Error(`Session token rejected (${tokenRes.status}): ${text}`);
    }
    const { token } = (await tokenRes.json()) as { token: string };

    const wsUrl = `${this.cfg.wsBaseUrl}?token=${encodeURIComponent(token)}`;
    const ws = new WebSocket(wsUrl);
    ws.binaryType = "arraybuffer";
    this.ws = ws;

    ws.onmessage = (event) => {
      if (typeof event.data === "string") {
        this.handleServerEvent(event.data);
        return;
      }
      if (event.data instanceof ArrayBuffer && this.playbackNode) {
        if (this.playbackCtx && this.playbackCtx.state === "suspended") {
          void this.playbackCtx.resume();
        }
        this.playbackNode.port.postMessage(
          { type: "enqueue", buffer: event.data },
          [event.data]
        );
      }
    };

    ws.onerror = () => {
      if (!this.closing) {
        this.cfg.dispatch({ type: "ERROR", message: "WebSocket connection error." });
      }
    };

    ws.onclose = (ev) => {
      this.ws = null;
      const nonRetryable = ev.code === 1000 || ev.code === 4401 || ev.code === 4500;
      if (!this.closing && !nonRetryable && this.reconnectAttempt < MAX_WS_RECONNECTS) {
        this.reconnectAttempt += 1;
        this.playbackNode?.port.postMessage({ type: "flush" });
        this.cfg.dispatch({ type: "RECONNECTING", attempt: this.reconnectAttempt });
        const delayMs = Math.min(1000 * 2 ** (this.reconnectAttempt - 1), 4000);
        this.reconnectTimer = setTimeout(() => {
          void this.openSocket().catch((err) => {
            const msg = err instanceof Error ? err.message : "Reconnect failed.";
            this.teardownMedia();
            this.cfg.dispatch({ type: "ERROR", message: msg });
            this.cfg.dispatch({ type: "DISCONNECTED", preserveError: true });
          });
        }, delayMs);
        return;
      }

      if (!this.closing && ev.code !== 1000) {
        this.cfg.dispatch({
          type: "ERROR",
          message: ev.reason || `Connection closed (${ev.code}).`,
        });
        this.teardownMedia();
        this.cfg.dispatch({ type: "DISCONNECTED", preserveError: true });
        return;
      }

      this.teardownMedia();
      this.cfg.dispatch({ type: "DISCONNECTED" });
    };
  }

  private handleServerEvent(raw: string): void {
    try {
      const ev = JSON.parse(raw) as Record<string, unknown>;
      switch (ev.type) {
        case "session_ready":
          this.reconnectAttempt = 0;
          this.cfg.dispatch({
            type: "SESSION_READY",
            sessionId: String(ev.session_id ?? ""),
          });
          break;
        case "reconnecting":
          this.cfg.dispatch({
            type: "RECONNECTING",
            attempt: Number(ev.attempt ?? 1),
          });
          break;
        case "state":
          this.cfg.dispatch({
            type: "SERVER_STATE",
            state: ev.state as Parameters<typeof this.cfg.dispatch>[0] extends never ? never : never,
            tool: typeof ev.tool === "string" ? ev.tool : undefined,
          } as VoiceAction);
          break;
        case "interrupted":
          // Immediately flush audio playback queue on server barge-in signal
          this.playbackNode?.port.postMessage({ type: "flush" });
          this.cfg.dispatch({ type: "INTERRUPTED" });
          break;
        case "transcript":
          this.cfg.dispatch({
            type: "TRANSCRIPT",
            speaker: ev.speaker === "user" ? "user" : "agent",
            text: String(ev.text ?? ""),
            final: Boolean(ev.final),
          });
          break;
        case "confirm_pending":
          if (ev.pending && typeof ev.pending === "object") {
            this.cfg.dispatch({
              type: "CONFIRM_PENDING",
              pending: ev.pending as Extract<VoiceAction, { type: "CONFIRM_PENDING" }>["pending"],
            });
          }
          break;
        case "confirm_cleared":
          this.cfg.dispatch({ type: "CONFIRM_CLEARED" });
          break;
        case "tool_result":
          this.cfg.dispatch({
            type: "TOOL_RESULT",
            tool: String(ev.tool ?? ""),
            args: (ev.args as Record<string, unknown> | undefined) ?? undefined,
            result: (ev.result as Extract<VoiceAction, { type: "TOOL_RESULT" }>["result"]) ?? {},
          });
          break;
        case "metrics":
          if (ev.metrics && typeof ev.metrics === "object") {
            this.cfg.dispatch({
              type: "METRICS",
              metrics: ev.metrics as Extract<VoiceAction, { type: "METRICS" }>["metrics"],
            });
          }
          break;
        case "error":
          this.cfg.dispatch({
            type: "ERROR",
            message: String(ev.message ?? "Server error"),
          });
          break;
        default:
          break;
      }
    } catch {
      // Ignore malformed JSON frames safely
    }
  }

  setMuted(muted: boolean): void {
    this.captureNode?.port.postMessage({ type: "set-muted", muted });
    this.cfg.dispatch({ type: "SET_MUTED", muted });
  }

  sendText(text: string): void {
    const cleaned = text.trim();
    if (!cleaned || !this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.ws.send(JSON.stringify({ type: "text", text: cleaned }));
  }

  confirmAction(confirmationId: string): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.ws.send(JSON.stringify({ type: "confirm_action", confirmation_id: confirmationId }));
  }

  cancelAction(confirmationId: string): void {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.ws.send(JSON.stringify({ type: "cancel_action", confirmation_id: confirmationId }));
  }

  stop(): void {
    this.closing = true;
    this.clearReconnectTimer();
    if (this.ws) {
      try {
        this.ws.close(1000, "User stopped session");
      } catch {
        // ignore close race
      }
      this.ws = null;
    }
    this.teardownMedia();
    this.cfg.dispatch({ type: "DISCONNECTED" });
  }

  private clearReconnectTimer(): void {
    if (this.reconnectTimer !== null) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
  }

  private teardownMedia(): void {
    if (this.captureNode) {
      this.captureNode.disconnect();
      this.captureNode.port.onmessage = null;
      this.captureNode = null;
    }
    if (this.playbackNode) {
      this.playbackNode.port.postMessage({ type: "flush" });
      this.playbackNode.disconnect();
      this.playbackNode.port.onmessage = null;
      this.playbackNode = null;
    }
    if (this.micStream) {
      for (const track of this.micStream.getTracks()) {
        track.stop();
      }
      this.micStream = null;
    }
    if (this.captureCtx) {
      void this.captureCtx.close();
      this.captureCtx = null;
    }
    if (this.playbackCtx) {
      void this.playbackCtx.close();
      this.playbackCtx = null;
    }
  }
}
