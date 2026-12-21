# Next Tasks (Post-Convergence Closure Roadmap)

## Priority 1 — Close Live External SSO & Classical Environment Items
- **Owner:** Ganesh Vishwakarma + Kanishk Singh (with Pravesh Auth Owner)
- **Actions:**
  1. *(Local HS256 `blackhole_auth` verified 21 Dec 2026: `6/6` unit + `25/25` E2E against `:8080`/`:5173`/`:8000`/`:3000`.)* Remaining: inject shared live remote `JWT_SECRET` & RS256 Guptachar keys, deploy/map Samachar under `https://samachar.blackholeinfiverse.com`, and execute the remote Pravesh SSO cookie E2E checklist. Also complete interactive browser popup check and Option B (`BHIV_AUTH_STRICT=true`) live run.
  2. *(Update 21 Dec 2026: `python-docx==1.2.0` is installed in `.venv`.)* Stream non-PDF ingestion adapters, fix `BucketClient` stale `parent_hash` retry when live `BUCKET_URL` is connected, resolve the local `:8080` collision between `blackhole_auth` and Vision Runtime, and configure `DATABASE_URL`/`DIRECT_URL` if testing Next.js `/api/scraped-news` CRUD.
  3. Commit & PR all local convergence changes (`quantum_bridge/`, `governance/`, `auth/`, updated `main.py`, frontend updates, DEP/Evidence Packet) without committing `.env`, `.db`, or test JSON artifacts.

## Priority 2 — Ecosystem & Live QPU Verification
- **Owner:** Ganesh Vishwakarma + Ishan Shirode
- **Actions:**
  1. Verify live `BUCKET_URL`, `VISION_RUNTIME_URL`, `TANTRA`, `VAJRA`, `InsightFlow`, and `MASTERDB` links once target URLs/tokens are provisioned.
  2. Re-run `POST /api/v1/quantum/bridge` with `requires_live_hardware=true` once QCG connects an active IBM Runtime backend to verify `QUANTUM_LIVE`.
  3. Protect/proxy auxiliary services (`sankalp-insight-node/scripts/api_server.py` `:8001` and `api/samachar_api.py`).

## Priority 3 — Team Enablement & Human Sign-off
- **Owner:** Ganesh Vishwakarma, Tanishka Rajkiran Vinodiya, Kanishk Singh, Ishan Shirode
- **Actions:**
  1. Collect Tanishka's AI/ML pipeline walkthrough & validation fixtures report.
  2. Complete human lead sign-off in `unified_tools_backend/evidence_packet/review_packet.md`.
