# Dukaan Voice

Real-time Hinglish voice agent for kirana and small-shop owners, powered by the **Gemini Live API** (`google-genai`), **FastAPI**, **Next.js App Router**, **Web Audio (`AudioWorklet`)**, **n8n**, **Google Sheets**, and **Firebase Realtime Database**.

> **Prototype Disclaimer:** Dukaan Voice is an experimental operational prototype and is **not** a certified accounting, GST billing, or regulated financial product. Shop owners must verify udhaar ledger entries and supplier reorders before settling accounts.

---

## Architecture

```
Browser (Next.js App Router + Web Audio AudioWorklets)
   │  WebSocket (short-lived HMAC token): 16 kHz PCM16 in / 24 kHz PCM16 out + JSON events
FastAPI Backend (holds GEMINI_API_KEY, N8N_SECRET, Firebase auth server-side)
   │  Gemini Live API (`gemini-2.5-flash-native-audio-preview-12-2025`, barge-in, tools)
   │  Pydantic validation + ConfirmationGate + single-flight TTL cache + rate limiters
   │  POST {N8N_WEBHOOK_URL} with X-API-Key
n8n "Tool Gateway" (`n8n/dukaan_voice_tool_gateway.n8n.json`)
   │  Header auth, validation, AuditLog idempotency check, confirmation gate
Google Sheets (`Inventory`, `Ledger`, `Reorders`, `AuditLog`)
   └── Optional mirror: Firebase RTDB (`https://kaarya-agent-default-rtdb.firebaseio.com`)
```

---

## Project Tree

```text
.
├── .dockerignore
├── .env.example
├── .gitignore
├── README.md
├── docker-compose.yml
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py                  # FastAPI app, /health, /api/session/token, /api/dashboard, /api/audit, WS /ws/voice
│   │   ├── config.py                # Pydantic settings from .env
│   │   ├── schemas.py               # Strict Pydantic tool arg & n8n contract validation
│   │   ├── security.py              # HMAC-SHA256 WS tokens, SlidingWindowRateLimiter, ByteRateLimiter
│   │   ├── agent/
│   │   │   ├── prompt.py            # Hinglish voice persona & 4 tool declarations
│   │   │   └── confirmation.py      # Server-enforced ConfirmationGate + deterministic idempotency keys
│   │   └── services/
│   │       ├── cache.py             # Async TTLReadCache with prefix invalidation
│   │       ├── firebase_rtdb.py     # Firebase RTDB REST client (audit mirror & metrics)
│   │       ├── gemini_live.py       # Gemini Live session bridge, multi-turn receive, tool gating
│   │       └── n8n_client.py        # 8s timeout, 1 retry on reads only, never auto-retries writes
│   └── tests/
│       ├── test_agent_flow.py
│       ├── test_api_and_ws.py
│       ├── test_n8n_client.py
│       └── test_validation_and_idempotency.py
├── frontend/
│   ├── Dockerfile
│   ├── .env.local.example
│   ├── next.config.ts
│   ├── package.json
│   ├── public/worklets/
│   │   ├── capture-processor.js     # Mono capture -> 16 kHz PCM16 + real RMS
│   │   └── playback-processor.js    # 24 kHz jitter ring buffer + instant flush on barge-in
│   └── src/
│       ├── app/
│       │   ├── icon.svg             # Geometric favicon
│       │   ├── layout.tsx           # Metadata + canonical domain setup
│       │   ├── page.tsx             # Single-screen Dukaan Voice console
│       │   ├── privacy/page.tsx     # Privacy Policy
│       │   └── terms/page.tsx       # Terms & Conditions
│       ├── components/
│       │   ├── ConfirmationCard.tsx
│       │   ├── DashboardPanels.tsx
│       │   ├── MetricsStrip.tsx
│       │   ├── TranscriptPanel.tsx
│       │   └── VoiceOrb.tsx
│       ├── lib/
│       │   ├── audioEngine.ts       # VoiceSessionClient with bounded WS reconnect
│       │   ├── types.ts
│       │   └── voiceState.ts        # Pure state reducer & smart transcript chunk spacing
│       └── test/
│           ├── components.test.tsx
│           ├── setup.ts
│           └── voiceState.test.ts
├── docs/
│   └── DEMO_SCRIPT.md
├── infra/
│   └── DEPLOYMENT.md
├── n8n/
│   └── dukaan_voice_tool_gateway.n8n.json
├── scripts/
│   ├── load_test.py                 # Concurrent crowd load test
│   ├── mock_n8n_gateway.py          # Offline contract mirror for sheets/*.csv
│   ├── probe_live_and_firebase.py
│   ├── test_n8n.py                  # Full 17-case live n8n HTTP suite
│   ├── test_n8n.sh                  # Quick curl smoke test
│   ├── verify_m1_contract.py
│   ├── verify_m2_live_ws.py
│   └── verify_m4_e2e.py
└── sheets/
    ├── SCHEMA.md
    ├── Inventory.csv
    ├── Ledger.csv
    ├── Reorders.csv
    └── AuditLog.csv
```

---

## Setup & Run Commands

### 1. Environment Configuration
Copy `.env.example` to `.env` (server-side only; never commit `.env`) and `frontend/.env.local.example` to `frontend/.env.local`:

```bash
cp .env.example .env
cp frontend/.env.local.example frontend/.env.local
```

### 2. Google Sheets & n8n Import
1. Create a Google Sheet with 4 exact tabs (`Inventory`, `Ledger`, `Reorders`, `AuditLog`) and import the CSVs from [sheets/](sheets/SCHEMA.md).
2. In n8n, go to **Workflows -> Import from File** and select `n8n/dukaan_voice_tool_gateway.n8n.json`.
3. Open all 6 Google Sheets nodes, replace `YOUR_SHEET_ID` with your Sheet ID, and attach your Google Sheets OAuth2 credential.
4. Create a Header Auth credential (`X-API-Key` matching `N8N_SECRET`) on **Voice Tool Webhook** and **Activate** the workflow.
5. Set `N8N_WEBHOOK_URL` (Production URL) and `N8N_SECRET` in `.env`, then verify:
   ```bash
   python scripts/test_n8n.py
   ```

### 3. Run Locally (Development)
```bash
# Terminal 1: FastAPI backend
pip install -r backend/requirements.txt
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# Terminal 2: Next.js frontend
cd frontend
npm install
npm run dev
```
Open `http://localhost:3000`.

### 4. Run with Docker Compose (Easy Hosting)
```bash
docker compose up --build -d
```

For Google Cloud Run, Vercel, custom domain DNS (`dukaanvoice.in`), database indexes, and crowd scaling, see [infra/DEPLOYMENT.md](infra/DEPLOYMENT.md).

---

## Verified Automated Checks (Real Outputs Observed)

| Check | Status | Observed Result |
|---|---|---|
| `python scripts/verify_m1_contract.py` | `VERIFIED` | `11/11 checks passed.` (local contract harness) |
| `python scripts/test_n8n.py` (against local gateway mirror `:5678`) | `VERIFIED` | `17/17 passed` over real HTTP |
| `python -m pytest backend/tests -v` | `VERIFIED` | `26 passed in 2.71s` |
| `cd frontend && npm run lint && npm test && npm run build` | `VERIFIED` | `tsc` exit `0`, Vitest `8/8` passed, `next build` static routes built |
| `python -u scripts/verify_m4_e2e.py` (real Gemini Live API + all 4 tools) | `VERIFIED` | All 4 tools + confirmation gate + dashboard audit log passed |
| `python scripts/load_test.py --concurrency 25 --requests 150` | `VERIFIED` | `150/150` 200 OK in `1.08s` (`138.4 req/s`, `p50=63.8 ms`, `p95=765.8 ms`, `148` cache hits) |
| Live Chromium Playwright session (`http://localhost:3000`) | `VERIFIED` | Mic granted, `WS CONNECTED`, `check_stock` + Confirmation Card `add_credit_entry`, `/privacy`, `/terms`, `0` console errors |

---

## Known Limitations
1. **Google Sheets Scale Ceiling:** Google Sheets works cleanly for single-shop prototypes and judge inspection, but lacks native SQL indexes and hits API quotas at high write volume. Migrate the 4 tabs to PostgreSQL with the indexes listed in [infra/DEPLOYMENT.md](infra/DEPLOYMENT.md) before multi-shop scale.
2. **In-Memory Cache & Audit Ring Buffer:** `TTLReadCache` and `app.state.audit_log` are per-instance; multi-instance Cloud Run scaling requires Cloud Run `--session-affinity` and Firebase RTDB (with credentials configured) or Redis for shared state.
3. **Ephemeral Voice Sessions:** Gemini Live connections have session caps (~10 min); `GeminiLiveBridge` enables `SessionResumptionConfig` and `SlidingWindow` context compression plus bounded reconnects, while `MAX_SESSION_SECONDS` defaults to `600`.
4. **Noisy-Shop & Mobile Network Tuning:** Server-side VAD thresholds are default Gemini Live settings; extreme background bazaar noise may require hardware directional mic or push-to-talk tuning.

---

## Demo Script
Follow the 90–120 second end-to-end walkthrough in [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).

---

## `NEEDS HUMAN` Pre-Launch Checklist
- [ ] **Live n8n + Google Sheets Verification:** Configure live `N8N_WEBHOOK_URL` and `N8N_SECRET` in `.env` and run `python scripts/test_n8n.py` against your real Sheet.
- [ ] **Firebase RTDB Credentials:** Add `FIREBASE_SERVICE_ACCOUNT_PATH` or `FIREBASE_DB_SECRET` in `.env` so Firebase RTDB audit mirroring returns HTTP `200` instead of `401`.
- [ ] **Real-Mic Hinglish Test:** Speak naturally in Hinglish (`"Bhaiya, cheeni kitni bachi hai?"`, `"Sharma ji ka hisaab batao"`) and verify ASR/Hinglish recognition accuracy.
- [ ] **Acoustic Barge-In Feel:** Interrupt Dukaan Voice mid-sentence while `Speaking` to verify playback stops cleanly and the orb flashes `Interrupted`.
- [ ] **Noisy-Shop & Mobile Data Latency Test:** Test on 4G/5G mobile data in realistic ambient shop noise.
- [ ] **Custom Domain & SSL:** Connect your custom domain (e.g., `dukaanvoice.in`) and verify `HTTPS` / `WSS`, `ALLOWED_ORIGINS`, favicon, `/privacy`, and `/terms` before sharing publicly.
