"use client";

import { useState } from "react";
import { MessageSquareText, Send } from "lucide-react";
import type { TranscriptEntry } from "@/lib/types";

interface TranscriptPanelProps {
  transcripts: TranscriptEntry[];
  connected: boolean;
  onSendText: (text: string) => void;
}

export function TranscriptPanel({ transcripts, connected, onSendText }: TranscriptPanelProps) {
  const [draft, setDraft] = useState("");

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const cleaned = draft.trim();
    if (!cleaned || !connected) return;
    onSendText(cleaned);
    setDraft("");
  }

  return (
    <section
      aria-label="Live transcript"
      className="flex h-full min-h-[340px] flex-col rounded-lg border border-[#272B33] bg-[#17191D]"
    >
      <div className="flex items-center justify-between border-b border-[#272B33] px-4 py-3">
        <div className="flex items-center gap-2">
          <MessageSquareText className="h-4 w-4 text-amber-500" />
          <h2 className="text-sm font-medium text-[#F2F4F7]">Live Transcript</h2>
        </div>
        <span className="font-mono text-[11px] text-[#6B7280]">
          Ephemeral session view
        </span>
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {transcripts.length === 0 ? (
          <p className="text-sm text-[#6B7280]">
            No turns yet. Start voice and ask about stock, customer udhaar, or supplier reorders.
          </p>
        ) : (
          transcripts.map((entry) => (
            <div
              key={entry.id}
              className={`rounded-md border px-3 py-2 text-sm ${
                entry.speaker === "user"
                  ? "border-[#2B303A] bg-[#1E2127] text-[#F2F4F7]"
                  : "border-[#272B33] bg-[#131519] text-[#D1D5DB]"
              }`}
            >
              <div className="mb-1 flex items-center justify-between text-[11px] uppercase tracking-wider text-[#9CA3AF]">
                <span>{entry.speaker === "user" ? "Owner" : "Dukaan Voice"}</span>
                {!entry.final && <span className="text-amber-400">Live</span>}
              </div>
              <p className="leading-relaxed">{entry.text}</p>
            </div>
          ))
        )}
      </div>

      <form onSubmit={handleSubmit} className="border-t border-[#272B33] p-3">
        <div className="flex gap-2">
          <input
            type="text"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            disabled={!connected}
            placeholder={
              connected
                ? "Optional typed command (e.g. cheeni kitni bachi hai?)"
                : "Start session to enable typed or voice input"
            }
            className="flex-1 rounded-md border border-[#2B303A] bg-[#111215] px-3 py-2 text-sm text-[#F2F4F7] placeholder:text-[#6B7280] focus:border-amber-500 focus:outline-none disabled:opacity-50"
          />
          <button
            type="submit"
            disabled={!connected || !draft.trim()}
            className="inline-flex items-center justify-center rounded-md border border-[#2B303A] bg-[#1E2127] px-3 py-2 text-sm text-[#F2F4F7] hover:border-amber-500/60 disabled:opacity-40"
            aria-label="Send message"
          >
            <Send className="h-4 w-4" />
          </button>
        </div>
      </form>
    </section>
  );
}
