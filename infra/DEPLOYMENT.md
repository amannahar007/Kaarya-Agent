# Deployment, Custom Domain & Scaling Guide — Dukaan Voice

## 1. Easy Local / Single-VM Docker Hosting

```bash
cp .env.example .env
# Fill GEMINI_API_KEY, N8N_WEBHOOK_URL, N8N_SECRET, WS_AUTH_SECRET, and optional FIREBASE_DB_SECRET / service account
docker compose up --build -d
```

- Frontend runs on `:3000` (`http://localhost:3000`, includes `/`, `/privacy`, `/terms`, and SVG favicon `/icon.svg`).
- Backend runs on `:8000` (`GET /health`, `POST /api/session/token`, `GET /api/dashboard`, `GET /api/audit`, `WS /ws/voice`).

---

## 2. Google Cloud Run Deployment (Production)

### A. Deploy FastAPI Voice Backend

Set secrets in Google Secret Manager or pass via `--set-secrets` / env vars (never commit keys):

```bash
export PROJECT_ID="your-gcp-project"
export REGION="asia-south1"

gcloud builds submit --tag "gcr.io/${PROJECT_ID}/dukaan-voice-api" -f backend/Dockerfile .

gcloud run deploy dukaan-voice-api \
  --image "gcr.io/${PROJECT_ID}/dukaan-voice-api" \
  --region "${REGION}" \
  --platform managed \
  --allow-unauthenticated \
  --port 8000 \
  --timeout 900 \
  --session-affinity \
  --min-instances 1 \
  --concurrency 80 \
  --set-env-vars "ALLOWED_ORIGINS=https://dukaanvoice.in,READ_CACHE_TTL_SECONDS=15,MAX_SESSION_SECONDS=600" \
  --set-secrets "GEMINI_API_KEY=GEMINI_API_KEY:latest,N8N_WEBHOOK_URL=N8N_WEBHOOK_URL:latest,N8N_SECRET=N8N_SECRET:latest,WS_AUTH_SECRET=WS_AUTH_SECRET:latest"
```

Key flags for real-time WebSocket voice under crowd traffic:
- `--timeout 900`: keeps WebSocket sessions open for up to 15 minutes (`MAX_SESSION_SECONDS=600`).
- `--session-affinity`: routes reconnects cleanly and keeps per-session state sticky.
- `--min-instances 1`: eliminates cold starts on the first spoken turn.

### B. Deploy Next.js Frontend (Cloud Run or Vercel)

Option 1 — **Vercel** (zero-config custom domain + edge CDN):
1. Import `frontend/` root directory in Vercel.
2. Set environment variables:
   - `NEXT_PUBLIC_APP_NAME=Dukaan Voice`
   - `NEXT_PUBLIC_APP_DOMAIN=dukaanvoice.in`
   - `NEXT_PUBLIC_API_URL=https://api.dukaanvoice.in`
   - `NEXT_PUBLIC_WS_URL=wss://api.dukaanvoice.in/ws/voice`
3. Add your custom domain (`dukaanvoice.in`) in Vercel Domains and point your DNS `A` / `CNAME` records.

Option 2 — **Cloud Run**:
```bash
gcloud builds submit --tag "gcr.io/${PROJECT_ID}/dukaan-voice-web" \
  --build-arg NEXT_PUBLIC_API_URL=https://api.dukaanvoice.in \
  --build-arg NEXT_PUBLIC_WS_URL=wss://api.dukaanvoice.in/ws/voice \
  -f frontend/Dockerfile .

gcloud run deploy dukaan-voice-web \
  --image "gcr.io/${PROJECT_ID}/dukaan-voice-web" \
  --region "${REGION}" \
  --allow-unauthenticated \
  --port 3000
```

---

## 3. Custom Domain & Launch Pre-Flight Checklist

Do **not** open public crowd traffic until every item is checked:
1. Custom domain connected (`dukaanvoice.in` -> frontend, `api.dukaanvoice.in` -> FastAPI with TLS/WSS).
2. `ALLOWED_ORIGINS` updated on backend to exact `https://dukaanvoice.in` (remove localhost in prod).
3. Favicon (`/icon.svg`), Privacy Policy (`/privacy`), and Terms & Conditions (`/terms`) reachable over HTTPS.
4. `WS_AUTH_SECRET` and `N8N_SECRET` rotated to 32+ byte random secrets.
5. `USE_LOCAL_CSV_GATEWAY=false` in production; live `N8N_WEBHOOK_URL` verified with `scripts/test_n8n.py`.

---

## 4. Database Indexes, Caching & Crowd Scaling

- **Read Caching & Stampede Protection**: `GET /api/dashboard` (15s TTL) and `GET /api/audit` (5s TTL) use single-flight `asyncio.Lock` coalescing in `backend/app/main.py` plus per-tool `TTLReadCache` in `N8NClient`, automatically invalidated on confirmed writes (`add_credit_entry`, `create_reorder`).
- **Rate Limits**: Token issuance and WS JSON frames use `SlidingWindowRateLimiter` (`RATE_LIMIT_REQUESTS_PER_MINUTE=60`); binary PCM frames use `ByteRateLimiter` (`96,000 B/s` per session).
- **Load Testing**: Run `python scripts/load_test.py --base-url https://api.dukaanvoice.in --concurrency 25 --requests 150` against staging before launch.
- **PostgreSQL Index Upgrade Path** (when exceeding Google Sheets ~5,000 rows):
  - `CREATE UNIQUE INDEX idx_audit_idem ON audit_log (idempotency_key);`
  - `CREATE INDEX idx_ledger_customer_lower ON ledger (LOWER(customer));`
  - `CREATE INDEX idx_inventory_sku ON inventory (sku);`
