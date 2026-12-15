# GC Alignment - Governance, Boundaries & Execution Legitimacy

## Enforced Boundaries

1. **Authentication & Authorization (`auth/bhiv_auth.py` & `lib/bhivServerAuth.ts`):**
   - Unified `blackhole_token` cookie (`HttpOnly`) + `Bearer` HS256 JWT verification across FastAPI and Next.js routes.
   - Enforces `allowedApps` containing `"samachar"` and rejects revoked `lifecycle_status` (`SUSPENDED`, `WITHDRAWN`, `INACTIVE`, `REVOKED`) with HTTP `403`.
   - Supports Option A Guest Mode (`isGuest: true` reads allowed, writes blocked with `403 { "code": "signin_required" }`) and Option B Strict Mode (`BHIV_AUTH_STRICT=true`).
   - Wildcard `"*"` and `"null"` origins removed from credentialed CORS middleware in `main.py` and `next.config.js`.

2. **Public vs. Sensitive Data Governance (`governance/samachar_guptachar.py`):**
   - `require_guptachar_clearance` checks explicit role clearance (`GUPTACHAR_ALLOWED_ROLES`: default `admin, superadmin, guptachar, strategic_intel, analyst_cleared`) and returns `403 clearance_required` for standard Samachar users.
   - `POST /api/v1/samachar/query` hardcodes `public_only=True` server-side regardless of request payload.
   - Guptachar ingestion writes strictly to isolated `GUPTACHAR_STORAGE_ROOT` (`output_guptachar/`) and never enters public `OUTPUT_STORAGE_ROOT` or `GET /api/v1/live-feed`.

3. **Quantum Truth & Fallback Legitimacy (`quantum_bridge/`):**
   - Simulator runs are labeled explicitly (`is_simulator: true`, `physical_qpu_execution_verified: false`).
   - Requests with `requires_live_hardware=True` fail closed (`503 QUANTUM_HARDWARE_BLOCKED`) whenever live QPU backends are unavailable or if upstream QCG downgrades classification from `QUANTUM_LIVE`.
   - Classical fallback sets `classification: "CLASSICAL_FALLBACK"`, `counts: null`, and never fabricates measurement distributions.
