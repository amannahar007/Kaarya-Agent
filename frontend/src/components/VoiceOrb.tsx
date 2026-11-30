"use client";

import { motion } from "framer-motion";
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  Mic,
  MicOff,
  Radio,
  Volume2,
  Wrench,
} from "lucide-react";
import type { VoiceOrbState } from "@/lib/types";

interface VoiceOrbProps {
  state: VoiceOrbState;
  connected: boolean;
  muted: boolean;
  activeTool: string | null;
  inputLevel: number;
  outputLevel: number;
  onToggleSession: () => void;
  onToggleMute: () => void;
}

const STATE_META: Record<
  VoiceOrbState,
  { label: string; sublabel: string; ringClass: string; badgeClass: string }
> = {
  idle: {
    label: "Idle",
    sublabel: "Press Start Voice to connect microphone",
    ringClass: "border-[#2D323C]",
    badgeClass: "border-[#2D323C] bg-[#181A1F] text-[#9CA3AF]",
  },
  connecting: {
    label: "Connecting",
    sublabel: "Opening authenticated Gemini Live audio channel",
    ringClass: "border-amber-500/50",
    badgeClass: "border-amber-500/40 bg-amber-500/10 text-amber-400",
  },
  listening: {
    label: "Listening",
    sublabel: "Speak in Hinglish, Hindi, or English",
    ringClass: "border-amber-500/80",
    badgeClass: "border-amber-500/40 bg-amber-500/10 text-amber-400",
  },
  thinking: {
    label: "Thinking",
    sublabel: "Processing request",
    ringClass: "border-amber-400/70",
    badgeClass: "border-amber-400/40 bg-amber-400/10 text-amber-300",
  },
  "tool-running": {
    label: "Tool Running",
    sublabel: "Querying n8n Tool Gateway",
    ringClass: "border-amber-500",
    badgeClass: "border-amber-500/50 bg-amber-500/15 text-amber-300",
  },
  speaking: {
    label: "Speaking",
    sublabel: "Speak anytime to interrupt",
    ringClass: "border-emerald-500/80",
    badgeClass: "border-emerald-500/40 bg-emerald-500/10 text-emerald-400",
  },
  interrupted: {
    label: "Interrupted",
    sublabel: "Playback queue flushed on barge-in",
    ringClass: "border-amber-400",
    badgeClass: "border-amber-400/50 bg-amber-400/15 text-amber-300",
  },
  confirm: {
    label: "Confirm",
    sublabel: "Say haan / yes or use the confirmation card",
    ringClass: "border-amber-500",
    badgeClass: "border-amber-500/50 bg-amber-500/15 text-amber-300",
  },
  error: {
    label: "Error",
    sublabel: "Session encountered an error",
    ringClass: "border-red-500/80",
    badgeClass: "border-red-500/40 bg-red-500/10 text-red-400",
  },
};

function StateIcon({ state, muted }: { state: VoiceOrbState; muted: boolean }) {
  if (state === "connecting" || state === "thinking") {
    return <Loader2 className="h-7 w-7 animate-spin text-amber-400" />;
  }
  if (state === "tool-running") {
    return <Wrench className="h-7 w-7 text-amber-400" />;
  }
  if (state === "speaking") {
    return <Volume2 className="h-7 w-7 text-emerald-400" />;
  }
  if (state === "confirm") {
    return <CheckCircle2 className="h-7 w-7 text-amber-400" />;
  }
  if (state === "error") {
    return <AlertTriangle className="h-7 w-7 text-red-400" />;
  }
  if (muted) {
    return <MicOff className="h-7 w-7 text-[#9CA3AF]" />;
  }
  if (state === "listening" || state === "interrupted") {
    return <Radio className="h-7 w-7 text-amber-400" />;
  }
  return <Mic className="h-7 w-7 text-[#9CA3AF]" />;
}

export function VoiceOrb({
  state,
  connected,
  muted,
  activeTool,
  inputLevel,
  outputLevel,
  onToggleSession,
  onToggleMute,
}: VoiceOrbProps) {
  const meta = STATE_META[state];
  // Strictly driven by real RMS audio level from mic/playback AudioWorklet (0 when idle/silent)
  const rawAmplitude =
    state === "speaking" ? outputLevel : connected && !muted ? inputLevel : 0;
  const clamped = Math.min(1, Math.max(0, rawAmplitude * 4.5));
  const scale = 1 + clamped * 0.22;

  const barWeights = [0.45, 0.72, 1.0, 0.8, 0.55, 0.9, 0.65, 0.4];

  return (
    <section
      aria-label="Voice control"
      className="flex flex-col items-center justify-between rounded-lg border border-[#272B33] bg-[#17191D] p-6"
    >
      <div className="flex w-full items-center justify-between">
        <span
          data-testid="orb-state-badge"
          className={`inline-flex items-center gap-2 rounded-md border px-2.5 py-1 text-xs font-medium uppercase tracking-wider ${meta.badgeClass}`}
        >
          <span
            className={`h-1.5 w-1.5 rounded-sm ${
              connected ? "bg-current" : "bg-[#6B7280]"
            }`}
          />
          {meta.label}
        </span>

        {activeTool ? (
          <span className="rounded-md border border-[#2B303A] bg-[#1E2127] px-2.5 py-1 font-mono text-xs text-amber-400">
            {activeTool}
          </span>
        ) : (
          <span className="font-mono text-xs text-[#6B7280]">16kHz PCM IN / 24kHz OUT</span>
        )}
      </div>

      {/* Central Real-State Voice Orb */}
      <div className="relative my-8 flex h-44 w-44 items-center justify-center">
        <motion.div
          animate={{ scale }}
          transition={{ type: "spring", stiffness: 280, damping: 24 }}
          className={`absolute inset-0 rounded-full border-2 bg-[#14161A] transition-colors ${meta.ringClass}`}
        />
        <motion.div
          animate={{ scale: 0.76 + clamped * 0.14 }}
          transition={{ type: "spring", stiffness: 300, damping: 26 }}
          className="relative z-10 flex h-28 w-28 items-center justify-center rounded-full border border-[#2D323C] bg-[#1B1E24]"
        >
          <StateIcon state={state} muted={muted} />
        </motion.div>
      </div>

      {/* Real Audio Level Meter (0px height when mic/output is silent) */}
      <div
        aria-label="Audio level meter"
        className="mb-4 flex h-8 items-end justify-center gap-1.5"
      >
        {barWeights.map((weight, idx) => {
          const pct = Math.round(clamped * weight * 100);
          const heightPx = clamped > 0.01 ? Math.max(4, Math.round((pct / 100) * 28)) : 2;
          return (
            <div
              key={idx}
              style={{ height: `${heightPx}px` }}
              className={`w-1.5 rounded-sm transition-[height] duration-75 ${
                state === "speaking"
                  ? "bg-emerald-500"
                  : clamped > 0.01
                    ? "bg-amber-500"
                    : "bg-[#272B33]"
              }`}
            />
          );
        })}
      </div>

      <p className="mb-5 text-center text-sm text-[#9CA3AF]">{meta.sublabel}</p>

      {/* Rectangular / sharp-radius utilitarian controls (no pill buttons) */}
      <div className="flex w-full gap-3">
        <button
          type="button"
          onClick={onToggleSession}
          className={`flex flex-1 items-center justify-center gap-2 rounded-md px-4 py-2.5 text-sm font-medium transition-colors ${
            connected
              ? "border border-red-500/40 bg-red-500/10 text-red-300 hover:bg-red-500/20"
              : "bg-amber-600 text-[#111215] hover:bg-amber-500"
          }`}
        >
          {connected ? (
            <>
              <MicOff className="h-4 w-4" />
              Stop Session
            </>
          ) : (
            <>
              <Mic className="h-4 w-4" />
              Start Voice
            </>
          )}
        </button>

        {connected && (
          <button
            type="button"
            onClick={onToggleMute}
            className={`flex items-center justify-center gap-2 rounded-md border px-4 py-2.5 text-sm font-medium transition-colors ${
              muted
                ? "border-amber-500/50 bg-amber-500/10 text-amber-300"
                : "border-[#2D323C] bg-[#1E2127] text-[#E5E7EB] hover:border-[#3E4552]"
            }`}
          >
            {muted ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
            {muted ? "Unmute" : "Mute"}
          </button>
        )}
      </div>
    </section>
  );
}
