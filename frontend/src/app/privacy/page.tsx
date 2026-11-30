import Link from "next/link";
import { ArrowLeft, ShieldCheck } from "lucide-react";

export const metadata = {
  title: "Privacy Policy | Dukaan Voice",
};

export default function PrivacyPage() {
  return (
    <main className="mx-auto max-w-3xl px-4 py-10 sm:px-6">
      <Link
        href="/"
        className="inline-flex items-center gap-2 rounded-md border border-[#272B33] bg-[#17191D] px-3 py-1.5 text-sm text-[#9CA3AF] hover:border-[#3A404B] hover:text-[#F2F4F7]"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to Dukaan Voice
      </Link>

      <header className="mt-6 border-b border-[#272B33] pb-5">
        <div className="flex items-center gap-2 text-amber-500">
          <ShieldCheck className="h-5 w-5" />
          <span className="text-xs font-medium uppercase tracking-wider">Privacy Policy</span>
        </div>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight text-[#F2F4F7]">
          Dukaan Voice Data & Audio Handling
        </h1>
        <p className="mt-1 text-sm text-[#9CA3AF]">Last updated: November 29, 2026</p>
      </header>

      <section className="mt-6 space-y-6 text-sm leading-6 text-[#D1D5DB]">
        <div>
          <h2 className="text-base font-medium text-[#F2F4F7]">1. Audio Capture & Storage</h2>
          <p className="mt-1.5 text-[#9CA3AF]">
            Microphone audio is streamed as 16 kHz PCM frames over an authenticated WebSocket directly
            to the backend relay and the Gemini Live API session only while a voice session is active.
            Dukaan Voice does not record or persist raw audio files to disk or cloud storage.
          </p>
        </div>

        <div>
          <h2 className="text-base font-medium text-[#F2F4F7]">2. Transcripts & Operational Records</h2>
          <p className="mt-1.5 text-[#9CA3AF]">
            Live transcripts are displayed in your browser session for clarity and confirmation.
            Server-side transcript persistence is disabled by default (`STORE_TRANSCRIPTS=false`).
            When you confirm an inventory reorder or credit ledger update, only the structured tool
            arguments, deterministic idempotency key, and execution status are logged to the AuditLog
            in Google Sheets and mirrored to Firebase Realtime Database for operational visibility.
          </p>
        </div>

        <div>
          <h2 className="text-base font-medium text-[#F2F4F7]">3. Credentials & Browser Isolation</h2>
          <p className="mt-1.5 text-[#9CA3AF]">
            API keys (`GEMINI_API_KEY`, `N8N_SECRET`, and database credentials) remain strictly on the
            server. Your browser receives only a short-lived signed session token for WebSocket
            authentication.
          </p>
        </div>

        <div>
          <h2 className="text-base font-medium text-[#F2F4F7]">4. Prototype Notice</h2>
          <p className="mt-1.5 text-[#9CA3AF]">
            Dukaan Voice is an operational prototype for small shops and is not a certified financial
            or accounting system. Please avoid speaking sensitive personal identification numbers or
            banking passwords during voice sessions.
          </p>
        </div>
      </section>
    </main>
  );
}
