# Build from repository root so sibling packages (intelligence_query, truth_intelligence) are included:
#   docker build -f unified_tools_backend/Dockerfile .

FROM python:3.11-slim AS builder

WORKDIR /build

RUN apt-get update && \
    apt-get install -y --no-install-recommends build-essential && \
    rm -rf /var/lib/apt/lists/*

COPY unified_tools_backend/requirements.txt ./requirements.txt

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir --prefix=/install -r requirements.txt

FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OUTPUT_STORAGE_ROOT=/var/lib/samachar/output \
    GUPTACHAR_STORAGE_ROOT=/var/lib/samachar/output_guptachar \
    SAMACHAR_REPLAY_DB_PATH=/var/lib/samachar/replay/replay_store.db \
    SAMACHAR_UPLOAD_TEMP_DIR=/var/lib/samachar/upload-tmp

RUN apt-get update && \
    apt-get install -y --no-install-recommends curl && \
    rm -rf /var/lib/apt/lists/*

COPY --from=builder /install /usr/local

WORKDIR /app

COPY intelligence_query /app/intelligence_query
COPY truth_intelligence /app/truth_intelligence
COPY unified_tools_backend /app/unified_tools_backend

RUN groupadd --system samachar && \
    useradd --system --gid samachar --create-home --shell /bin/bash samachar && \
    mkdir -p /var/lib/samachar/output \
             /var/lib/samachar/output_guptachar \
             /var/lib/samachar/upload-tmp \
             /var/lib/samachar/replay \
             /app/unified_tools_backend/output \
             /app/unified_tools_backend/output_guptachar && \
    chown -R samachar:samachar /app /var/lib/samachar && \
    chmod 750 /var/lib/samachar /var/lib/samachar/output_guptachar

WORKDIR /app/unified_tools_backend

USER samachar

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Keep --workers 1 until ReplayStore and BucketClient._last_response_hash use shared cross-worker state.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
