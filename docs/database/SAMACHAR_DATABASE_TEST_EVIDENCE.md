# Samachar Database Test Evidence

**Date:** 2026-12-18  
**Branch:** `fix/samachar-local-db-activation`

| Check | Working Directory | Command | Outcome | Type |
|---|---|---|---|---|
| Backend DB, `/health`, persistence & Guptachar suite | `unified_tools_backend` | `python -m pytest -q tests/test_database_health.py tests/test_api.py tests/test_local_persistence_smoke.py tests/test_replay_store.py tests/test_guptachar_boundary.py tests/test_governance_and_telemetry.py tests/test_intelligence_http_contract.py` | **74 passed** (exit `0`, 6.44s) | Unit + FastAPI TestClient (real SQLite + mocked MongoDB) |
| Guptachar loopback HTTP & restart verification | `unified_tools_backend` | `python tests/verify_guptachar_local.py` | **PASS** (exit `0`; 9 HTTP checks + audit correlation across restart) | Real loopback Uvicorn E2E |
| Live E2E SQLite `/health` + `/api/scraped-news` + `/api/v1/samachar/query` across restart | `unified_tools_backend` | Ephemeral Uvicorn subprocess (`MONGODB_URL=""`, temp `SQLITE_DB_PATH`) | `/health` returned `{"connected": true, "initialized": true, "type": "sqlite", "error": null}`; `POST /api/scraped-news` + `POST /api/v1/samachar/query` returned `200`; `GET /api/scraped-news` after restart returned `{'success': True, 'data': [{'id': 'e2e-restart-1', ...}], 'count': 1}` | Real loopback Uvicorn E2E |
| Prisma schema validation & client generation | `blackhole-frontend` | `npx --no-install prisma validate --schema=prisma/schema.prisma` & `prisma generate` | **PASS** (exit `0`; Prisma Client `v6.19.2` generated) | Schema/CLI check (placeholder `DATABASE_URL`) |
| Live PostgreSQL connection & Prisma CRUD | `blackhole-frontend` | `docker ps -a` / `psql --version` / port `5432` | **BLOCKED** — Docker Desktop daemon not running; `psql` not installed; port `5432` closed | Environment check |
