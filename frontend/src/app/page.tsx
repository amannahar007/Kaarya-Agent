"use client";

import { useCallback, useEffect, useReducer, useRef, useState } from "react";
import Link from "next/link";
import { AlertTriangle, Store } from "lucide-react";
import { VoiceSessionClient } from "@/lib/audioEngine";
import { initFirebaseBrowser } from "@/lib/firebaseClient";
import type { LowStockItem, RecentActionItem } from "@/lib/types";
import { initialVoiceState, voiceReducer } from "@/lib/voiceState";
import { ConfirmationCard } from "@/components/ConfirmationCard";
import { DashboardPanels } from "@/components/DashboardPanels";
import { MetricsStrip } from "@/components/MetricsStrip";
import { TranscriptPanel } from "@/components/TranscriptPanel";
import { VoiceOrb } from "@/components/VoiceOrb";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const WS_URL = process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000/ws/voice";
const APP_DOMAIN = process.env.NEXT_PUBLIC_APP_DOMAIN || "dukaanvoice.in";

export default function HomePage() {
  const [state, dispatch] = useReducer(voiceReducer, initialVoiceState);
  const [refreshing, setRefreshing] = useState(false);
  const clientRef = useRef<VoiceSessionClient | null>(null);

  const loadDashboard = useCallback(async () => {
    setRefreshing(true);
    try {
      const res = await fetch(`${API_URL}/api/dashboard`);
      if (!res.ok) return;
      const data = (await res.json()) as {
        low_stock?: LowStockItem[];
        recent_actions?: RecentActionItem[];
      };
      dispatch({
        type: "DASHBOARD_LOADED",
        lowStock: data.low_stock ?? [],
        recentActions: data.recent_actions ?? [],
      });
    } catch {
      // Backend offline; panels show empty state cleanly without faking numbers
    } finally {
      setRefreshing(false);
    }
  }, []);

  useEffect(() => {
    void initFirebaseBrowser();
    void loadDashboard();
    const timer = setInterval(() => {
      void loadDashboard();
    }, 15000);
    return () => {
      clearInterval(timer);
      clientRef.current?.stop();
    };
  }, [loadDashboard]);

  function handleToggleSession() {
    if (state.connected || state.orbState === "connecting") {
      clientRef.current?.stop();
      clientRef.current = null;
      return;
    }
    const client = new VoiceSessionClient({
      apiBaseUrl: API_URL,
      wsBaseUrl: WS_URL,
      dispatch,
    });
    clientRef.current = client;
    void client.start();
  }

  function handleToggleMute() {
    const nextMuted = !state.muted;
    clientRef.current?.setMuted(nextMuted);
  }

  return (
    <div className="mx-auto flex min-h-screen max-w-6xl flex-col px-4 py-6 sm:px-6">
      {/* Header */}
      <header className="flex flex-wrap items-center justify-between gap-4 border-b border-[#272B33] pb-4">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-md border border-amber-500/40 bg-[#1B1813] text-amber-500">
            <Store className="h-5 w-5" />
          </div>
          <div>
            <h1 className="text-lg font-semibold tracking-tight text-[#F2F4F7]">
              Dukaan Voice
            </h1>
            <p className="text-xs text-[#9CA3AF]">
              Kirana stock, udhaar ledger, and supplier reorders
            </p>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <span className="rounded-md border border-[#272B33] bg-[#17191D] px-2.5 py-1 font-mono text-xs text-[#9CA3AF]">
            {state.sessionId ? state.sessionId : APP_DOMAIN}
          </span>
          <span
            className={`rounded-md border px-2.5 py-1 font-mono text-xs ${
              state.connected
                ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-400"
                : "border-[#272B33] bg-[#17191D] text-[#9CA3AF]"
            }`}
          >
            {state.connected ? "WS CONNECTED" : "OFFLINE"}
          </span>
        </div>
      </header>

      {/* Error Banner */}
      {state.errorMessage && (
        <div
          role="alert"
          className="mt-4 flex items-center gap-2 rounded-md border border-red-500/40 bg-red-500/10 px-4 py-2.5 text-sm text-red-300"
        >
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>{state.errorMessage}</span>
        </div>
      )}

      {/* Main Single-Screen Workspace */}
      <main className="mt-6 flex-1 space-y-5">
        <div className="grid gap-5 lg:grid-cols-12">
          <div className="space-y-4 lg:col-span-5">
            <VoiceOrb
              state={state.orbState}
              connected={state.connected}
              muted={state.muted}
              activeTool={state.activeTool}
              inputLevel={state.inputLevel}
              outputLevel={state.outputLevel}
              onToggleSession={handleToggleSession}
              onToggleMute={handleToggleMute}
            />
            <ConfirmationCard
              pending={state.pendingConfirmation}
              onConfirm={(id) => clientRef.current?.confirmAction(id)}
              onCancel={(id) => clientRef.current?.cancelAction(id)}
            />
          </div>

          <div className="lg:col-span-7">
            <TranscriptPanel
              transcripts={state.transcripts}
              connected={state.connected}
              onSendText={(text) => clientRef.current?.sendText(text)}
            />
          </div>
        </div>

        <MetricsStrip metrics={state.metrics} />

        <DashboardPanels
          lowStock={state.lowStock}
          recentActions={state.recentActions}
          onRefresh={() => void loadDashboard()}
          refreshing={refreshing}
        />
      </main>

      {/* Footer with Prototype Notice and Legal Pages */}
      <footer className="mt-8 flex flex-wrap items-center justify-between gap-3 border-t border-[#272B33] pt-4 text-xs text-[#6B7280]">
        <span>
          Dukaan Voice prototype. Verify ledger and reorder entries before settlement.
        </span>
        <nav className="flex items-center gap-4">
          <Link href="/privacy" className="hover:text-[#D1D5DB]">
            Privacy Policy
          </Link>
          <Link href="/terms" className="hover:text-[#D1D5DB]">
            Terms &amp; Conditions
          </Link>
        </nav>
      </footer>
    </div>
  );
}
