"use client";

import type { SessionMetrics } from "@/lib/types";

interface MetricsStripProps {
  metrics: SessionMetrics | null;
}

export function MetricsStrip({ metrics }: MetricsStripProps) {
  const firstAudio =
    metrics?.time_to_first_audio_ms !== null && metrics?.time_to_first_audio_ms !== undefined
      ? `${Math.round(metrics.time_to_first_audio_ms)} ms`
      : "Unmeasured";

  const toolRate =
    metrics && metrics.tool_calls_total > 0
      ? `${metrics.tool_calls_succeeded}/${metrics.tool_calls_total}`
      : "0/0";

  const interruptions = metrics ? String(metrics.interruptions_handled) : "0";
  const reconnects = metrics ? String(metrics.reconnects) : "0";

  const cells = [
    { label: "First Audio", value: firstAudio },
    { label: "Tool Success", value: toolRate },
    { label: "Interruptions", value: interruptions },
    { label: "Reconnects", value: reconnects },
  ];

  return (
    <div
      aria-label="Real session metrics"
      className="grid grid-cols-2 gap-3 sm:grid-cols-4"
    >
      {cells.map((c) => (
        <div
          key={c.label}
          className="rounded-lg border border-[#272B33] bg-[#17191D] px-3.5 py-2.5"
        >
          <div className="text-[11px] uppercase tracking-wider text-[#9CA3AF]">
            {c.label}
          </div>
          <div className="mt-1 font-mono text-sm font-medium text-[#F2F4F7]">
            {c.value}
          </div>
        </div>
      ))}
    </div>
  );
}
