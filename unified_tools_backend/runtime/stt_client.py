"""Production client/proxy for the Samachar-STT microservice."""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
from fastapi import HTTPException, UploadFile

DEFAULT_STT_SERVICE_URL = "http://127.0.0.1:8020"
SUPPORTED_AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".webm", ".ogg", ".flac"}


def _resolve_stt_url(explicit_url: Optional[str] = None) -> str:
    candidate = (explicit_url if explicit_url is not None else os.getenv("STT_SERVICE_URL", "")) or ""
    cleaned = candidate.strip().rstrip("/")
    return cleaned or DEFAULT_STT_SERVICE_URL


def _resolve_max_bytes() -> int:
    raw = (os.getenv("STT_MAX_UPLOAD_BYTES", "") or "").strip()
    if raw:
        try:
            parsed = int(raw)
            if parsed > 0:
                return parsed
        except ValueError:
            pass
    return 25 * 1024 * 1024


def _resolve_timeout() -> float:
    raw = (os.getenv("STT_TIMEOUT_SECONDS", "") or "").strip()
    if raw:
        try:
            parsed = float(raw)
            if parsed > 0:
                return parsed
        except ValueError:
            pass
    return 120.0


def _extract_error_message(payload: Any, fallback: str) -> str:
    if isinstance(payload, dict):
        err = payload.get("error")
        if isinstance(err, dict) and isinstance(err.get("message"), str) and err["message"].strip():
            return err["message"].strip()
        if isinstance(payload.get("detail"), str) and payload["detail"].strip():
            return payload["detail"].strip()
        if isinstance(payload.get("message"), str) and payload["message"].strip():
            return payload["message"].strip()
    return fallback


class STTClient:
    """Async HTTP client bridging Samachar backend to Samachar-STT."""

    def __init__(self, *, base_url: Optional[str] = None, timeout_seconds: Optional[float] = None):
        self.base_url = _resolve_stt_url(base_url)
        self.timeout_seconds = timeout_seconds or _resolve_timeout()
        self.max_upload_bytes = _resolve_max_bytes()

    async def check_health(self) -> Dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(f"{self.base_url}/health")
            if resp.status_code == 200:
                data = resp.json() if resp.content else {}
                return {
                    "status": "online",
                    "service": "samachar-stt",
                    "upstream_status": data.get("status", "healthy") if isinstance(data, dict) else "healthy",
                }
            return {
                "status": "unavailable",
                "service": "samachar-stt",
                "detail": f"Upstream returned HTTP {resp.status_code}",
            }
        except httpx.RequestError:
            return {
                "status": "unavailable",
                "service": "samachar-stt",
                "detail": "STT service is unreachable",
            }

    async def transcribe_upload(self, audio: UploadFile) -> Dict[str, Any]:
        if audio is None or not audio.filename:
            raise HTTPException(status_code=422, detail="Audio file is required.")

        filename = Path(audio.filename).name
        ext = Path(filename).suffix.lower()
        if ext not in SUPPORTED_AUDIO_EXTENSIONS:
            raise HTTPException(
                status_code=415,
                detail=f"Unsupported audio format '{ext or 'unknown'}'. Supported: MP3, WAV, M4A, WEBM, OGG, FLAC.",
            )

        import tempfile

        chunk_size = 256 * 1024
        total_bytes = 0
        tmp_path: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile(prefix="samachar_stt_", suffix=ext, delete=False) as tmp:
                tmp_path = Path(tmp.name)
                while True:
                    chunk = await audio.read(chunk_size)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > self.max_upload_bytes:
                        raise HTTPException(status_code=413, detail="Uploaded audio file exceeds the 25 MB size limit.")
                    tmp.write(chunk)

            if total_bytes == 0:
                raise HTTPException(status_code=422, detail="Uploaded audio file is empty.")

            content_type = (audio.content_type or "application/octet-stream").split(";", 1)[0].strip().lower()
            with open(tmp_path, "rb") as audio_stream:
                files = {"audio": (filename, audio_stream, content_type or "application/octet-stream")}
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    resp = await client.post(f"{self.base_url}/api/v1/transcribe", files=files)
        except httpx.TimeoutException as exc:
            raise HTTPException(status_code=504, detail="Speech-to-Text service timed out.") from exc
        except httpx.RequestError as exc:
            raise HTTPException(status_code=503, detail="Speech-to-Text service is currently unavailable.") from exc
        finally:
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

        try:
            payload = resp.json()
        except ValueError:
            payload = None

        if resp.status_code >= 400:
            raise HTTPException(
                status_code=resp.status_code,
                detail=_extract_error_message(payload, f"Transcription failed with status {resp.status_code}."),
            )

        if not isinstance(payload, dict) or "text" not in payload:
            raise HTTPException(status_code=502, detail="Speech-to-Text service returned an invalid response.")

        return {
            "success": True,
            "trace_id": f"SAM-STT-{uuid.uuid4().hex[:12]}",
            "text": payload.get("text", ""),
            "language": payload.get("language"),
            "duration": payload.get("duration"),
            "segments": payload.get("segments") or [],
        }
