# Samachar Local Development Setup

## 1. Prerequisites
* Python 3.11+ with `unified_tools_backend/requirements.txt` installed (`pypdf`, `python-docx`, `PyJWT[crypto]`, `fastapi`, `httpx`, `pytest`).
* Node.js 20+ with `blackhole-frontend/node_modules` installed (`npm ci --include=dev`).
* Docker Desktop (running) or native PostgreSQL 15+ on port `5432` for Frontend Prisma routes.

## 2. Backend Setup (SQLite Local Fallback)
1. Copy `unified_tools_backend/.env.example` to `unified_tools_backend/.env` (never commit `.env`).
2. Leave `MONGODB_URL` unset and set:
   ```ini
   DATABASE_NAME=news_ai_db
   SQLITE_DB_PATH=news_ai_local.db
   OUTPUT_STORAGE_ROOT=output
   GUPTACHAR_STORAGE_ROOT=output/guptachar
   SAMACHAR_ENABLE_DEMO_LOGIN=false
   JWT_SECRET=local-dev-samachar-jwt-secret-change-me
   ```
3. Start the backend from `unified_tools_backend/`:
   ```powershell
   python -m uvicorn main:app --host 127.0.0.1 --port 8000
   ```
4. Verify `GET http://127.0.0.1:8000/health` returns `"status": "healthy"` and `"type": "sqlite"`.

## 3. Frontend Setup (Local PostgreSQL + Prisma)
1. Start Docker Desktop, then provision an isolated persistent PostgreSQL container:
   ```powershell
   docker run -d --name samachar-postgres-local -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD=postgres -e POSTGRES_DB=samachar_local -p 5432:5432 -v samachar_pgdata:/var/lib/postgresql/data postgres:16
   ```
2. Create `blackhole-frontend/.env.local` (gitignored):
   ```ini
   DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:5432/samachar_local?schema=public
   DIRECT_URL=postgresql://postgres:postgres@127.0.0.1:5432/samachar_local?schema=public
   NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
   ```
3. Apply `prisma/schema.prisma` to the empty local DB (do **not** use the stale `20260907050315_init` migration) and generate the client:
   ```powershell
   cd blackhole-frontend
   npx prisma validate --schema=prisma/schema.prisma
   npx prisma db push --schema=prisma/schema.prisma
   npx prisma generate --schema=prisma/schema.prisma
   npm run dev
   ```

## 4. Shutdown & Troubleshooting
* Stop backend/frontend with `Ctrl+C`; stop PostgreSQL container with `docker stop samachar-postgres-local` (data persists in `samachar_pgdata`).
* If `/health` returns `"status": "degraded"`, check `services.database.error` (URIs are redacted automatically).
