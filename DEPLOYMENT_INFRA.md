# BHIV Samachar + Guptachar — Docker & CI/CD Deployment Guide

## 1. Infrastructure Files

- `unified_tools_backend/Dockerfile` — Python 3.11 FastAPI/Uvicorn container (builds from repo root so `intelligence_query/` and `truth_intelligence/` are included, runs as non-root `samachar` with `--workers 1` and `/var/lib/samachar/*` storage).
- `blackhole-frontend/Dockerfile` — Node 20 Next.js 14 production container (runs Prisma Client generation, Next.js production build, and serves on port `3000` as non-root `nextjs`).
- `docker-compose.yml` — Local Docker Compose stack (`samachar-backend` on `8039:8000`, `samachar-frontend` on `3013:3000`).
- `docker-compose.production.template.yml` — Production Compose template (`IMG_TAG` placeholder, binds `127.0.0.1:8039:8000` and `127.0.0.1:3013:3000` behind Nginx, persistent named volumes for `OutputStore`, `Guptachar`, upload temp, and `ReplayStore`).
- `.github/workflows/cicd.yml` — 4-stage CI/CD pipeline (`validate` → `build` → `deploy` → `rollback`) on `push` to `main`.
- `deploy/vm/nginx-samachar.conf` — Host Nginx reverse proxy config for `https://samachar.blackholeinfiverse.com`.

---

## 2. Required GitHub Repository Secrets

Configure these under **Settings → Secrets and variables → Actions**:

| Secret Name | Purpose |
|---|---|
| `DOCKER_USERNAME` | Docker Hub username (`bhiv` namespace push/pull) |
| `DOCKER_PASSWORD` | Docker Hub access token / password |
| `VM_IP` | Production VM IP or hostname |
| `VM_PORT` | SSH port (e.g., `22`) |
| `VM_USERNAME` | SSH username on production VM |
| `VM_PASSWORD` | SSH password on production VM |
| `SAMACHAR_BACKEND_ENV_FILE` | Full contents of `unified_tools_backend/.env` (see `unified_tools_backend/.env.production.example`) |
| `SAMACHAR_FRONTEND_ENV_FILE` | Full contents of `blackhole-frontend/.env.production` (see `blackhole-frontend/.env.production.example`) |

### `SAMACHAR_BACKEND_ENV_FILE` Template

```ini
ENVIRONMENT=production
JWT_SECRET=<shared-live-pravesh-jwt-secret>
BHIV_COOKIE_NAME=blackhole_token
BHIV_APP_KEY=samachar
BHIV_AUTH_STRICT=true
SAMACHAR_ENABLE_DEMO_LOGIN=false
ALLOWED_ORIGINS=https://samachar.blackholeinfiverse.com,https://pravesh.blackholeinfiverse.com

MONGODB_URL=<mongodb+srv-connection-string>
DATABASE_NAME=news_ai_db

OUTPUT_STORAGE_ROOT=/var/lib/samachar/output
GUPTACHAR_STORAGE_ROOT=/var/lib/samachar/output_guptachar
SAMACHAR_REPLAY_DB_PATH=/var/lib/samachar/replay/replay_store.db
SAMACHAR_UPLOAD_TEMP_DIR=/var/lib/samachar/upload-tmp
MAX_UPLOAD_SIZE_BYTES=1048576

STT_SERVICE_URL=http://163.128.209.18:8020
QCG_BASE_URL=https://qsutra.blackholeinfiverse.com
QCG_ENABLE_QUANTUM_BRIDGE=true

GUPTACHAR_JWT_PUBLIC_KEY=
GUPTACHAR_JWT_ISSUER=
GUPTACHAR_JWT_AUDIENCE=

BUCKET_URL=
VISION_RUNTIME_URL=
CYBER_KAVACH_URL=
CYBER_KAVACH_API_KEY=
ENABLE_OPENAI=0
ENABLE_GROK=0
```

### `SAMACHAR_FRONTEND_ENV_FILE` Template

```ini
NODE_ENV=production
PORT=3000

BACKEND_INTERNAL_URL=http://samachar-backend:8000
NEXT_PUBLIC_API_URL=https://samachar.blackholeinfiverse.com
NEXT_PUBLIC_APP_URL=https://samachar.blackholeinfiverse.com

NEXT_PUBLIC_AUTH_API_URL=https://pravesh.blackholeinfiverse.com
NEXT_PUBLIC_AUTH_LAUNCHER_URL=https://pravesh.blackholeinfiverse.com
NEXT_PUBLIC_BHIV_APP_KEY=samachar
NEXT_PUBLIC_BHIV_AUTH_STRICT=true
BHIV_COOKIE_NAME=blackhole_token
JWT_SECRET=<same-shared-live-pravesh-jwt-secret>

NEXT_PUBLIC_TTV_API_URL=http://163.128.209.18:8019
VITE_STT_API_URL=http://163.128.209.18:8020
NEXT_PUBLIC_ENV=production

DATABASE_URL=<postgresql-pooled-connection-string>
DIRECT_URL=<postgresql-direct-connection-string>
```

> [!NOTE]
> `NEXT_PUBLIC_API_URL` is baked into the client-side Next.js bundle at build time. Keep it as `https://samachar.blackholeinfiverse.com` when running behind `deploy/vm/nginx-samachar.conf` so browser requests hit Nginx over HTTPS rather than `127.0.0.1`. Server-side Next.js `/api/*` rewrites use `BACKEND_INTERNAL_URL=http://samachar-backend:8000` inside the Docker network.

---

## 3. Initial Prisma Schema Push & Nginx Setup on VM

Run once when provisioning the PostgreSQL database:

```bash
cd blackhole-frontend
npx prisma@6.19.2 db push --schema=prisma/schema.prisma
```

Install the Nginx site configuration on the VM:

```bash
sudo cp deploy/vm/nginx-samachar.conf /etc/nginx/sites-available/samachar.blackholeinfiverse.com
sudo ln -sf /etc/nginx/sites-available/samachar.blackholeinfiverse.com /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```
