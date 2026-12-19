# Samachar & Guptachar Database Architecture

## 1. Three Persistence Layers
1. **Backend Database (`unified_tools_backend/database.py`):**
   * **SQLite mode (local default when `MONGODB_URL` is unset):** Uses `SQLITE_DB_PATH` (default `news_ai_local.db`). Auto-creates `scraped_news`, `api_usage`, and `user_sessions`.
   * **MongoDB mode (when `MONGODB_URL` is set):** Connects via `PyMongo` (`maxPoolSize=50`, `minPoolSize=10`, `retryWrites=True`) to `DATABASE_NAME` (`news_ai_db`). Does **not** silently fall back to SQLite if `MONGODB_URL` is configured but unreachable (prevents split-brain writes).
2. **Frontend Database (`blackhole-frontend/prisma/schema.prisma`):**
   * **PostgreSQL via Prisma ORM (`6.19.2`):** Models `User`, `Session`, `ScrapedNews` (decoupled from `User` FK, indexed on `userId` and `tenantId`), `EmailVerification`, and `PasswordReset`.
3. **File / Embedded Persistence (`unified_tools_backend/runtime/`):**
   * **`OutputStore` (`runtime/output_store.py`):** Atomic JSON + SHA-256 `manifest.json` under `OUTPUT_STORAGE_ROOT/intelligence/{trace_id}/`.
   * **`ReplayStore` (`runtime/replay_store.py`):** WAL SQLite (`replay_store.db`) or atomic JSON (`REPLAY_STORE_PATH`).
   * **Guptachar (`runtime/guptachar_boundary.py`, `governance/samachar_guptachar.py`):** Strictly isolated under `GUPTACHAR_STORAGE_ROOT` (`output/guptachar/`), `guptachar_audit.jsonl`, and JSON registries.

## 2. Hosted-Database Transition
* **Backend:** Set `MONGODB_URL` and `DATABASE_NAME` in deployment secrets; export/import SQLite rows if migrating local fixtures.
* **Frontend:** Set `DATABASE_URL` and `DIRECT_URL` to target PostgreSQL; generate a clean baseline Prisma migration from `schema.prisma` before running `prisma migrate deploy`.
