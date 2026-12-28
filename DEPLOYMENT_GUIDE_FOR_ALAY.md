# BHIV Samachar (`bhiv-News-Ai`) — Deployment Handoff Guide (For Alay)

> **Security Note:** No real API keys or secrets are stored in this document. Share secret values (`JWT_SECRET`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `FINNHUB_API_KEY`, `MARKETAUX_API_KEY`, `VAJRA_TANTRA_SECRET`, `GUPTACHAR_JWT_PUBLIC_KEY`, DB connection strings) separately via your secure secrets manager / Render/VM dashboard.
> **Pre-Deploy Repo Note:** Before deploying from `main`, confirm all latest TANTRA Participant (`tantra_participant.py`), TANTRA Core / VAJRA client (`tantra_client.py`, `vajra_client.py`), Quantum Bridge, and frontend `/ttv-proxy` commits are pushed. [render.yaml](render.yaml) is aligned with this guide.

---

## 1. Architecture Overview (2 Services + External Endpoints)

| Service | Root Directory | Stack | Default Port | Health Check |
| :--- | :--- | :--- | :---: | :--- |
| **Samachar Backend** | `unified_tools_backend` | Python 3.11+ / FastAPI / Uvicorn | `8000` (`$PORT`) | `GET /health` → HTTP `200` |
| **Samachar Frontend** | `blackhole-frontend` | Node.js 20+ / Next.js 14 (`14.2.35`) | `3000` (`$PORT`) | `GET /` → HTTP `200` |

### Already-Deployed Ecosystem Endpoints
- **Pravesh SSO (Prod)**: `https://pravesh.blackholeinfiverse.com`
- **Samachar-STT VM**: `http://163.128.209.18:8020` *(proxied server-side via Backend `/api/v1/stt/*`)*
- **Samachar-TTV VM**: `http://163.128.209.18:8019` *(proxied via Frontend Next.js rewrite `/ttv-proxy/*` when `NEXT_PUBLIC_TTV_API_URL=/ttv-proxy`)*
- **BHIV Bucket VM**: `http://163.128.209.18:8012` *(check with Siddesh on isolated vs shared chain before enabling `/api/ingest` writes in prod)*
- **Q-Sutra (Quantum Bridge)**: `https://qsutra.blackholeinfiverse.com`
- **VAJRA TrustStore**: `https://vajra.blackholeinfiverse.com`
- **TANTRA Core**: staging URL/Bucket URL to be confirmed with Ranjit/Alay (`http://163.128.209.18:3009` was previously referenced)

---

## 2. Backend Service Deployment (`unified_tools_backend/`)

### Build & Start Commands
```bash
cd unified_tools_backend
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port $PORT
```
*(Run with a single Uvicorn worker if using local SQLite, `tantra_jti_replay.db`, or in-process feed cache/Bucket chain lock. Multi-replica deployments require `MONGODB_URL` plus shared storage/Redis for replay state.)*

### Environment Variables (`unified_tools_backend`)
```env
ENVIRONMENT=production
HOST=0.0.0.0
PORT=8000

# CORS (include deployed frontend origin & Pravesh origin)
ALLOWED_ORIGINS=https://samachar.blackholeinfiverse.com,https://pravesh.blackholeinfiverse.com

# BHIV Auth / Pravesh SSO (must match Pravesh & Frontend JWT_SECRET; required in production)
JWT_SECRET=<SET_SHARED_HS256_JWT_SECRET>
JWT_SECRET_KEY=<SET_SAME_OR_BACKEND_SECRET>
BHIV_APP_KEY=samachar
BHIV_COOKIE_NAME=blackhole_token
BHIV_AUTH_STRICT=true
SAMACHAR_ENABLE_DEMO_LOGIN=false

# Database (recommended: set MONGODB_URL in production; blank falls back to SQLite)
MONGODB_URL=<SET_PROD_MONGODB_URI_OR_LEAVE_UNSET_WITH_PERSISTENT_DISK>
DATABASE_NAME=news_ai_db
SQLITE_DB_PATH=news_ai_local.db

# Isolated Storage & Bounded Upload Limits (1 MiB)
OUTPUT_STORAGE_ROOT=output
GUPTACHAR_STORAGE_ROOT=output/guptachar
MAX_UPLOAD_SIZE_BYTES=1048576

# AI Summarization & Vetting (Cloud APIs — no Ollama needed)
GROQ_API_KEY=<SET_GROQ_API_KEY>
GROQ_MODEL=openai/gpt-oss-20b
GEMINI_API_KEY=<SET_GEMINI_API_KEY>
GEMINI_MODEL=gemini-flash-latest
# Optional internal Uniguru override (when available):
# UNIGURU_API_URL=
# UNIGURU_API_KEY=

# Live News & Market Feeds
FINNHUB_API_KEY=<SET_FINNHUB_API_KEY>
MARKETAUX_API_KEY=<SET_MARKETAUX_API_KEY>
SAMACHAR_RSS_CACHE_TTL_SECONDS=300
SAMACHAR_MARKETAUX_MIN_INTERVAL_SECONDS=1200
SAMACHAR_FEED_MAX_AGE_DAYS=7

# Ecosystem Integrations
STT_SERVICE_URL=http://163.128.209.18:8020
BUCKET_URL=http://163.128.209.18:8012
SAMACHAR_ALLOW_LOCAL_BUCKET_FALLBACK=false
QCG_BASE_URL=https://qsutra.blackholeinfiverse.com
QCG_TIMEOUT_SECONDS=15
QCG_ENABLE_QUANTUM_BRIDGE=true

# TANTRA Execution Participant (inbound Sarathi-verified /api/v1/tantra/execute)
SARATHI_JWKS_URL=<SET_STAGING_OR_PROD_SARATHI_JWKS_URL>
TANTRA_JWT_ISSUER=tantra-sarathi
TANTRA_JWT_AUDIENCE=tantra-bridge
TANTRA_JWKS_CACHE_TTL_SEC=300
TANTRA_JTI_STORE_PATH=output/tantra_jti_replay.db

# Outbound TANTRA Core & Bucket Correlation (/api/v1/tantra/initiate)
TANTRA_BASE_URL=<SET_CONFIRMED_TANTRA_CORE_URL>
TANTRA_BUCKET_URL=<SET_CONFIRMED_TANTRA_BUCKET_URL>
TANTRA_TIMEOUT_SECONDS=15

# VAJRA TrustStore (/api/v1/vajra/*)
VAJRA_BASE_URL=https://vajra.blackholeinfiverse.com
VAJRA_TANTRA_SECRET=<SET_VAJRA_BEARER_SECRET>
VAJRA_TIMEOUT_SECONDS=15

# Guptachar RS256 Isolation (optional unless Guptachar governed endpoints are enabled)
GUPTACHAR_JWT_ISSUER=<SET_GUPTACHAR_ISSUER>
GUPTACHAR_JWT_AUDIENCE=<SET_GUPTACHAR_AUDIENCE>
GUPTACHAR_JWT_PUBLIC_KEY=<SET_PEM_PUBLIC_KEY>
# VISION_RUNTIME_URL=<SET_IF_VISION_DEPLOYED>
```

The deployed inbound participant contract uses `POST /api/v1/tantra/execute`.
Send the Sarathi Bearer token with matching `trace_id`, `execution_id` and
`cet_hash`. The `workload` object selects the capability. The proposed
`/workload` route has no handler in Samachar.

For `cap-samachar-quantum-bridge`, set `workload.allow_quantum` to `true`
and supply the canonical Quantum Bridge request fields inline or under
`workload.quantum_request`. Existing calls that select this capability and
omit the flag continue to use the canonical bridge. Eligibility and the
request's classical fallback policy govern execution. Restricted Guptachar
capabilities require a separate `X-Guptachar-Authorization` token with the
requested permission and a `tenant_id` claim.

---

## 3. Frontend Service Deployment (`blackhole-frontend/`)

> **Important:** Next.js inlines `NEXT_PUBLIC_*` environment variables **at build time**, so configure all frontend env vars **before** running `npm run build` / `next build`.

### Build & Start Commands
```bash
cd blackhole-frontend
npm ci --include=dev
npx prisma@6.19.2 generate --schema=prisma/schema.prisma
npx next build
npm start
```

### Environment Variables (`blackhole-frontend`)
```env
NEXT_PUBLIC_ENV=production

# Deployed Backend HTTPS URL (server-side rewrite + browser API base)
BACKEND_INTERNAL_URL=https://<your-backend-domain>
NEXT_PUBLIC_API_URL=https://<your-backend-domain>
NEXT_PUBLIC_API_BASE_URL=https://<your-backend-domain>
NEXT_PUBLIC_NOOPUR_API_BASE=https://<your-backend-domain>
NEXT_PUBLIC_AUDIO_BASE_URL=https://<your-backend-domain>/data/audio

# BHIV Auth / Pravesh SSO
NEXT_PUBLIC_AUTH_API_URL=https://pravesh.blackholeinfiverse.com
NEXT_PUBLIC_AUTH_LAUNCHER_URL=https://pravesh.blackholeinfiverse.com
NEXT_PUBLIC_BHIV_APP_KEY=samachar
NEXT_PUBLIC_BHIV_AUTH_STRICT=true
BHIV_COOKIE_NAME=blackhole_token
JWT_SECRET=<SET_MATCHING_HS256_JWT_SECRET>

# External Media Endpoints
TTV_INTERNAL_URL=http://163.128.209.18:8019
NEXT_PUBLIC_TTV_API_URL=/ttv-proxy
VITE_STT_API_URL=http://163.128.209.18:8020

# Optional PostgreSQL (only used if Prisma DB features are enabled; read-only /feed uses FastAPI)
# DATABASE_URL=postgresql://...
# DIRECT_URL=postgresql://...
```

---

## 4. Critical Production Infra Notes (Read Before Going Live)

1. **Subdomain & SSO Cookie Requirement**:
   - Pravesh issues the `blackhole_token` cookie with `Domain=.blackholeinfiverse.com; Secure=true; SameSite=Lax`.
   - Therefore, deploy the frontend on **`https://samachar.blackholeinfiverse.com`** (HTTPS under `.blackholeinfiverse.com`) so browser SSO cookies work across Pravesh and Samachar.
   - Ensure user accounts intended for production have `"samachar"` in `allowedApps` on Pravesh.
   - Set `BHIV_AUTH_STRICT=false` / `NEXT_PUBLIC_BHIV_AUTH_STRICT=false` **only** if Guest Read-Only mode should be enabled initially; set both to `true` for strict login enforcement.
2. **Reverse Proxy / Load Balancer Timeouts**:
   - Set Nginx/Render/ALB request timeout to **≥ 120 seconds** on the backend. Live scraping + LLM vetting/summarization on long live-updates articles can take 15–80 seconds (frontend timeout is `120s`).
3. **HTTPS Mixed-Content Handling (STT & TTV)**:
   - STT routes browser → HTTPS backend (`/api/v1/stt/*`) → `http://163.128.209.18:8020`.
   - TTV defaults to `/ttv-proxy/*` (Next.js server-side rewrite → `TTV_INTERNAL_URL`, default `http://163.128.209.18:8019`), avoiding browser mixed-content errors over HTTPS.
4. **Disk Persistence (if `MONGODB_URL` is unset)**:
   - Mount persistent storage for `unified_tools_backend/output/` (`OUTPUT_STORAGE_ROOT`, `tantra_jti_replay.db`, Guptachar storage) and `unified_tools_backend/news_ai_local.db` (`SQLITE_DB_PATH`).
5. **TANTRA + VAJRA Cross-Owner Coordination**:
   - Register Samachar capabilities in staging/prod MASTERDB via `python unified_tools_backend/scripts/register_tantra_capabilities.py` once `SARATHI_JWKS_URL` and MASTERDB credentials are ready.
   - Confirm with Prakash/Ranjit whether production VAJRA provenance writes (`POST /api/vajra/provenance/retrieval`) should be triggered downstream by TANTRA Execution or directly from Samachar, to avoid duplicate writes.

---

## 5. Post-Deploy Smoke Checklist

Set `BACKEND_URL` to the deployed FastAPI HTTPS origin. Confirm it separately
from the frontend URL. For authenticated checks, use an approved Samachar
session cookie jar in `SAMACHAR_COOKIE_JAR`.

```bash
curl -sS -i "$BACKEND_URL/health"
curl -sS -i "$BACKEND_URL/api/v1/news-feed?category=markets&limit=10"
curl -sS -i -b "$SAMACHAR_COOKIE_JAR" "$BACKEND_URL/api/v1/news-feed?category=markets&limit=10"
curl -sS -i -b "$SAMACHAR_COOKIE_JAR" "$BACKEND_URL/api/v1/stt/health"
curl -sS -i "$BACKEND_URL/api/v1/tantra/health"
curl -sS -i "$BACKEND_URL/api/v1/tantra/capabilities"
curl -sS -i -b "$SAMACHAR_COOKIE_JAR" "$BACKEND_URL/api/v1/tantra/core-health"
curl -sS -i -b "$SAMACHAR_COOKIE_JAR" "$BACKEND_URL/api/v1/vajra/health"
curl -sS -i -b "$SAMACHAR_COOKIE_JAR" "$BACKEND_URL/api/v1/vajra/chain-integrity"
curl -sS -i https://pravesh.blackholeinfiverse.com/api/auth/contract
curl -sS -i -b "$SAMACHAR_COOKIE_JAR" 'https://pravesh.blackholeinfiverse.com/api/sso/session?app=samachar'
```

- Backend health should return HTTP 200 with `status=healthy`. In strict mode,
  the anonymous feed request should return 401 and a real Samachar session
  should return 200. Check timestamps and source metadata separately before
  declaring the feed fresh.
- STT health should return HTTP 200 with `status=online` when the upstream
  is reachable. Treat a proxy or upstream error as a failed smoke check.
- Pravesh must identify the session as authenticated with `guest=false`.
  A guest response verifies reachability only.
- Open the frontend, sign in, and check Markets, Trending and Analyze with AI
  for an approved article. Record the actual result for each check.
- Verify the shared Bucket chain or use an approved isolated test chain before
  an authorized ingest smoke. Record the receipt and trace ID. If Bucket rejects
  the parent hash, record the failure and avoid replaying the write blindly.
