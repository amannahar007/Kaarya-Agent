# Dukaan Voice

Real-time Hinglish voice assistant for kirana and small-shop owners, powered by the Gemini Live API, FastAPI, Next.js, n8n, and Google Sheets.

> **Prototype Disclaimer:** Dukaan Voice is an experimental prototype built for operational convenience in small shops. It is **not** a certified accounting, tax, or financial product. Always verify ledger balances and supplier reorders before settling payments.

## Architecture

```
Browser (Next.js + Web Audio API)
   │  WebSocket (short-lived signed token): 16 kHz PCM audio + UI events
FastAPI Backend (holds GEMINI_API_KEY & N8N_SECRET)
   │  Gemini Live API session (native audio in/out, tool calling, barge-in)
   │  TTL read cache + deterministic idempotency keys + Pydantic validation
   │  POST {N8N_WEBHOOK_URL} with X-API-Key
n8n "Tool Gateway" (n8n/dukaan_voice_tool_gateway.n8n.json)
   │  Header auth, validation, idempotency check, confirmation gate, audit log
Google Sheets (Inventory, Ledger, Reorders, AuditLog)
```

## Project Structure

```
.
├── .env.example
├── .gitignore
├── README.md
├── n8n/
│   └── dukaan_voice_tool_gateway.n8n.json
├── sheets/
│   ├── SCHEMA.md
│   ├── Inventory.csv
│   ├── Ledger.csv
│   ├── Reorders.csv
│   └── AuditLog.csv
├── scripts/
│   ├── test_n8n.sh
│   └── mock_n8n_gateway.py
├── backend/
│   └── ... (M2+)
├── frontend/
│   └── ... (M3+)
└── infra/
    └── ... (M6 deployment & load testing)
```

## M1 Setup: Google Sheets + n8n Tool Gateway

### 1. Create the Google Sheet

1. Create a new Google Sheet named **Dukaan Voice DB**.
2. Create four tabs with the exact names: `Inventory`, `Ledger`, `Reorders`, `AuditLog`.
3. Import the corresponding CSV files from `sheets/` into each tab (`File -> Import -> Upload -> Replace current sheet`).
4. Copy the Sheet ID from the URL (`https://docs.google.com/spreadsheets/d/<YOUR_SHEET_ID>/edit`).
5. See [sheets/SCHEMA.md](sheets/SCHEMA.md) for column definitions and lookup/index performance notes.

### 2. Import and Configure the n8n Workflow

1. Open your n8n instance (n8n Cloud or self-hosted).
2. Go to **Workflows -> Import from File** and select `n8n/dukaan_voice_tool_gateway.n8n.json`.
3. Open **every** Google Sheets node (`Idempotency Lookup`, `Read Inventory`, `Read Ledger`, `Append Ledger Entry`, `Append Reorder`, `Write Audit Log`) and:
   - Replace `YOUR_SHEET_ID` with your actual Google Sheet ID.
   - Attach your **Google Sheets OAuth2** credential.
4. Open the **Voice Tool Webhook** node:
   - Create a **Header Auth** credential with Header Name `X-API-Key` and a strong random secret value (same value as `N8N_SECRET` in `.env`).
5. **Activate** the workflow (toggle top-right to Active) and copy the **Production Webhook URL** into `N8N_WEBHOOK_URL`.

### 3. Run the n8n Curl Test Suite

```bash
export N8N_WEBHOOK_URL="https://your-n8n-instance/webhook/voice-tool"
export N8N_SECRET="your-secret"
bash scripts/test_n8n.sh
```

To test the exact curl suite offline against the local contract harness before connecting live n8n:

```bash
python scripts/mock_n8n_gateway.py --port 5678
```
Then run `scripts/test_n8n.sh` against `http://localhost:5678/webhook/voice-tool`.

## Milestones

- **M1:** Repo scaffold, Sheet schema & seed CSVs, n8n workflow & curl test suite.
- **M2:** FastAPI backend + verified Gemini Live API session (text then native audio).
- **M3:** Next.js frontend + Web Audio AudioWorklet mic/playback, real-time barge-in, orb states, legal pages (`/privacy`, `/terms`), custom domain/favicon readiness.
- **M4:** Tool calling wired to n8n, server-enforced confirmation gate, all 4 tools end-to-end.
- **M5:** Reconnects, TTL read caching, rate limits, AuditLog panel, automated backend/frontend tests, load test script.
- **M6:** Docker + Cloud Run deployment, custom domain setup, demo script, known limitations.
