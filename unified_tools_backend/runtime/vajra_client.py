"""Governed VAJRA TrustStore client for Samachar provenance anchoring and verification."""

from __future__ import annotations

from datetime import datetime, timezone
import os
from typing import Any, Dict, List, Literal, Optional, Tuple
import uuid

import httpx
from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from runtime.guptachar_boundary import is_public_retrieval_blocked
from runtime.output_store import OutputNotFoundError, OutputStore, OutputStoreError

_PLACEHOLDER_PREFIXES = (
    "replace_",
    "placeholder",
    "your_",
    "<vajra",
    "vajra_url",
)

_FORBIDDEN_METADATA_KEYS = {
    "raw_content",
    "raw_payload",
    "raw_telemetry",
    "content",
    "payload",
    "pii",
    "email",
    "phone",
    "mobile",
    "password",
    "secret",
    "token",
    "jwt",
    "authorization",
    "pqc",
    "unsigned_pqc",
    "pqc_claim",
}


def _clean_optional_url(raw_value: Optional[str]) -> Optional[str]:
    text = (raw_value or "").strip().rstrip("/")
    if not text:
        return None
    lowered = text.lower()
    if any(lowered.startswith(prefix) for prefix in _PLACEHOLDER_PREFIXES):
        return None
    if not lowered.startswith(("http://", "https://")):
        return None
    return text


def _clean_optional_secret(raw_value: Optional[str]) -> Optional[str]:
    text = (raw_value or "").strip()
    if not text:
        return None
    lowered = text.lower()
    if any(lowered.startswith(prefix) for prefix in _PLACEHOLDER_PREFIXES):
        return None
    return text


def _resolve_vajra_url(explicit_url: Optional[str] = None) -> Optional[str]:
    raw = explicit_url if explicit_url is not None else os.getenv("VAJRA_BASE_URL", "")
    return _clean_optional_url(raw)


def _resolve_vajra_secret(explicit_secret: Optional[str] = None) -> Optional[str]:
    raw = explicit_secret if explicit_secret is not None else os.getenv("VAJRA_TANTRA_SECRET", "")
    return _clean_optional_secret(raw)


def _resolve_timeout(explicit_timeout: Optional[float] = None) -> float:
    if explicit_timeout is not None and explicit_timeout > 0:
        return float(explicit_timeout)
    raw = (os.getenv("VAJRA_TIMEOUT_SECONDS", "") or "").strip()
    if raw:
        try:
            parsed = float(raw)
            if parsed > 0:
                return parsed
        except ValueError:
            pass
    return 15.0


def _sanitize_metadata(metadata: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Strip raw payloads, PII, secrets, and unsigned PQC keys before sending to VAJRA."""
    if not isinstance(metadata, dict):
        return None
    cleaned: Dict[str, Any] = {}
    for key, val in metadata.items():
        key_str = str(key).strip()
        if not key_str or key_str.lower() in _FORBIDDEN_METADATA_KEYS:
            continue
        cleaned[key_str] = val
    return cleaned or None


class VajraProvenanceRequest(BaseModel):
    trace_id: str = Field(min_length=1, max_length=128)
    actor_id: str = Field(min_length=1, max_length=128)
    capability_id: str = Field(min_length=1, max_length=128)
    dataset_id: str = Field(min_length=1, max_length=128)
    workflow_id: Optional[str] = Field(default=None, max_length=128)
    access_grant_ref: Optional[str] = Field(default=None, max_length=256)
    content_digest: Optional[str] = Field(default=None, max_length=256)
    record_count: Optional[int] = Field(default=None, ge=0)
    retrieval_outcome: Literal["SUCCESS", "PARTIAL", "EMPTY", "DENIED"] = "SUCCESS"
    metadata: Optional[Dict[str, Any]] = None


class VajraClient:
    """Async client for VAJRA TrustStore health, integrity verification, and provenance anchoring."""

    def __init__(
        self,
        *,
        base_url: Optional[str] = None,
        secret: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        output_store: Optional[OutputStore] = None,
    ):
        self.base_url = _resolve_vajra_url(base_url)
        self.secret = _resolve_vajra_secret(secret)
        self.timeout_seconds = _resolve_timeout(timeout_seconds)
        self.output_store = output_store or OutputStore()

    def _assert_public_record(self, identifier: str, label: str) -> Optional[Dict[str, Any]]:
        clean_id = self.output_store.validate_trace_id((identifier or "").strip())
        if clean_id.upper().startswith("GUP-"):
            raise PermissionError(f"Restricted Guptachar {label} cannot be anchored in public VAJRA provenance")

        try:
            stored_result, manifest = self.output_store.read_by_trace_id(clean_id)
        except OutputNotFoundError:
            return None

        if not isinstance(stored_result, dict) or (
            stored_result.get("boundary") == "guptachar"
            or stored_result.get("route") == "guptachar"
            or (
                "classification" in stored_result
                and is_public_retrieval_blocked(stored_result, clean_id)
            )
        ):
            raise PermissionError(f"Restricted Guptachar {label} cannot be anchored in public VAJRA provenance")
        return manifest

    async def check_health(self) -> Dict[str, Any]:
        if not self.base_url:
            return {
                "status": "not_configured",
                "service": "vajra-truststore",
                "configured": False,
                "secret_configured": bool(self.secret),
                "message": "Set VAJRA_BASE_URL to enable VAJRA checks",
            }
        try:
            async with httpx.AsyncClient(timeout=min(8.0, self.timeout_seconds)) as client:
                resp = await client.get(f"{self.base_url}/api/health")
            data = resp.json() if resp.content else {}
            if resp.status_code == 200 and isinstance(data, dict):
                return {
                    "status": "online",
                    "service": "vajra-truststore",
                    "configured": True,
                    "secret_configured": bool(self.secret),
                    "base_url": self.base_url,
                    "upstream_status": data.get("status", "healthy"),
                    "data": data.get("data"),
                }
            return {
                "status": "unavailable",
                "service": "vajra-truststore",
                "configured": True,
                "secret_configured": bool(self.secret),
                "base_url": self.base_url,
                "upstream_status_code": resp.status_code,
            }
        except Exception as exc:
            return {
                "status": "unavailable",
                "service": "vajra-truststore",
                "configured": True,
                "secret_configured": bool(self.secret),
                "base_url": self.base_url,
                "error": str(exc),
            }

    async def check_chain_integrity(self) -> Tuple[int, Dict[str, Any]]:
        if not self.base_url:
            return 503, {
                "status": "BLOCKED",
                "error_code": "VAJRA_NOT_CONFIGURED",
                "message": "VAJRA_BASE_URL is not configured",
            }
        try:
            async with httpx.AsyncClient(timeout=min(10.0, self.timeout_seconds)) as client:
                resp = await client.get(f"{self.base_url}/api/tantra/chain-integrity")
            data = resp.json() if resp.content else {}
            if resp.status_code == 200 and isinstance(data, dict):
                return 200, {
                    "status": "success",
                    "base_url": self.base_url,
                    **data,
                }
            return 503, {
                "status": "BLOCKED",
                "error_code": "VAJRA_UNAVAILABLE",
                "upstream_status_code": resp.status_code,
            }
        except Exception as exc:
            return 503, {
                "status": "BLOCKED",
                "error_code": "VAJRA_UNAVAILABLE",
                "message": str(exc),
            }

    async def list_records(self, trace_id: Optional[str] = None) -> Tuple[int, Dict[str, Any]]:
        if not self.base_url:
            return 503, {
                "status": "BLOCKED",
                "error_code": "VAJRA_NOT_CONFIGURED",
                "message": "VAJRA_BASE_URL is not configured",
            }
        clean_filter = trace_id.strip() if isinstance(trace_id, str) and trace_id.strip() else None
        if clean_filter and clean_filter.upper().startswith("GUP-"):
            return 403, {
                "status": "BLOCKED",
                "error_code": "VAJRA_RESTRICTED_BLOCKED",
                "message": "Restricted Guptachar records are not accessible via VAJRA proxy",
            }
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.get(f"{self.base_url}/api/tantra/records")
            if resp.status_code != 200:
                return 503, {
                    "status": "BLOCKED",
                    "error_code": "VAJRA_UNAVAILABLE",
                    "upstream_status_code": resp.status_code,
                }
            data = resp.json() if resp.content else {}
            records = data.get("records") if isinstance(data, dict) else []
            if not isinstance(records, list):
                records = []
            if clean_filter:
                matched = [r for r in records if isinstance(r, dict) and r.get("trace_id") == clean_filter]
                return 200, {
                    "status": "success",
                    "trace_id": clean_filter,
                    "matched": len(matched) > 0,
                    "count": len(matched),
                    "records": matched,
                }
            return 200, {
                "status": "success",
                "count": data.get("count", len(records)) if isinstance(data, dict) else len(records),
                "records": records,
            }
        except Exception as exc:
            return 503, {
                "status": "BLOCKED",
                "error_code": "VAJRA_UNAVAILABLE",
                "message": str(exc),
            }

    async def anchor_provenance(self, req: VajraProvenanceRequest) -> Tuple[int, Dict[str, Any]]:
        try:
            trace_manifest = self._assert_public_record(req.trace_id, "trace_id")
            dataset_manifest = self._assert_public_record(req.dataset_id, "dataset_id")
        except PermissionError as exc:
            return 403, {
                "status": "BLOCKED",
                "error_code": "VAJRA_RESTRICTED_BLOCKED",
                "message": str(exc),
                "trace_id": req.trace_id,
            }
        except OutputStoreError as exc:
            return 400, {
                "status": "FAILED",
                "error_code": "INVALID_VAJRA_IDENTIFIER",
                "message": str(exc),
            }

        if not self.base_url:
            return 503, {
                "status": "BLOCKED",
                "error_code": "VAJRA_NOT_CONFIGURED",
                "message": "VAJRA_BASE_URL is not configured",
                "trace_id": req.trace_id,
            }

        if not self.secret:
            return 503, {
                "status": "BLOCKED",
                "error_code": "VAJRA_SECRET_MISSING",
                "message": "VAJRA_TANTRA_SECRET is not configured for write operations",
                "trace_id": req.trace_id,
            }

        resolved_digest = req.content_digest
        if not resolved_digest:
            manifest = dataset_manifest or trace_manifest
            if isinstance(manifest, dict) and manifest.get("output_sha256"):
                resolved_digest = str(manifest["output_sha256"])

        payload: Dict[str, Any] = {
            "trace_id": req.trace_id.strip(),
            "actor_id": req.actor_id.strip(),
            "capability_id": req.capability_id.strip(),
            "dataset_id": req.dataset_id.strip(),
            "retrieval_outcome": req.retrieval_outcome,
        }
        if req.workflow_id and req.workflow_id.strip():
            payload["workflow_id"] = req.workflow_id.strip()
        if req.access_grant_ref and req.access_grant_ref.strip():
            payload["access_grant_ref"] = req.access_grant_ref.strip()
        if resolved_digest and resolved_digest.strip():
            payload["content_digest"] = resolved_digest.strip()
        if req.record_count is not None:
            payload["record_count"] = req.record_count
        sanitized_meta = _sanitize_metadata(req.metadata)
        if sanitized_meta:
            payload["metadata"] = sanitized_meta

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(
                    f"{self.base_url}/api/vajra/provenance/retrieval",
                    headers={"Authorization": f"Bearer {self.secret}"},
                    json=payload,
                )
        except Exception as exc:
            return 503, {
                "status": "BLOCKED",
                "error_code": "VAJRA_UNAVAILABLE",
                "message": f"VAJRA request failed: {exc}",
                "trace_id": req.trace_id,
            }

        if resp.status_code == 409:
            return 409, {
                "status": "conflict",
                "error_code": "VAJRA_TRACE_CONFLICT",
                "idempotent_duplicate": True,
                "message": "VAJRA rejected duplicate trace_id (409 Conflict); use a unique trace_id",
                "trace_id": req.trace_id,
                "upstream_body": resp.text[:500],
            }

        if resp.status_code in (401, 403):
            return 503, {
                "status": "BLOCKED",
                "error_code": "VAJRA_AUTH_REJECTED",
                "message": f"VAJRA rejected authorization ({resp.status_code})",
                "trace_id": req.trace_id,
            }

        if resp.status_code >= 400:
            return 503, {
                "status": "BLOCKED",
                "error_code": "VAJRA_UPSTREAM_REJECTED",
                "message": f"VAJRA returned HTTP {resp.status_code}",
                "upstream_status": resp.status_code,
                "upstream_body": resp.text[:500],
                "trace_id": req.trace_id,
            }

        try:
            resp_json = resp.json() if resp.content else {}
        except ValueError:
            return 503, {
                "status": "BLOCKED",
                "error_code": "VAJRA_INVALID_RESPONSE",
                "message": "VAJRA returned non-JSON response",
                "trace_id": req.trace_id,
            }

        anchor_trace_id = f"SAM-VAJ-{uuid.uuid4().hex[:12]}"
        anchor_exec_id = f"EXEC-VAJ-{uuid.uuid4().hex[:12].upper()}"
        fingerprint = resolved_digest or f"sha256:vajra:{req.trace_id.strip()}"
        anchor_doc = {
            "trace_id": anchor_trace_id,
            "execution_id": anchor_exec_id,
            "schema_version": "1.0.0",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "classification": {
                "route": "samachar",
                "sensitivity_level": "public",
                "is_sensitive": False,
            },
            "boundary": "samachar",
            "artifact_type": "vajra_provenance_anchor",
            "anchored_trace_id": payload["trace_id"],
            "actor_id": payload["actor_id"],
            "capability_id": payload["capability_id"],
            "dataset_id": payload["dataset_id"],
            "retrieval_outcome": payload["retrieval_outcome"],
            "vajra_endpoint": f"{self.base_url}/api/vajra/provenance/retrieval",
            "vajra_response": resp_json,
        }
        self.output_store.write_result(
            anchor_doc,
            execution_id=anchor_exec_id,
            input_fingerprint=fingerprint,
        )

        return 200, {
            "status": "anchored",
            "trace_id": payload["trace_id"],
            "anchor_trace_id": anchor_trace_id,
            "vajra_response": resp_json,
        }


def create_vajra_router(
    *,
    read_dependencies: Optional[List[Any]] = None,
    write_dependencies: Optional[List[Any]] = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/vajra", tags=["VAJRA"])

    @router.get("/health", dependencies=read_dependencies or [])
    async def vajra_health():
        return await VajraClient().check_health()

    @router.get("/chain-integrity", dependencies=read_dependencies or [])
    async def vajra_chain_integrity():
        status_code, body = await VajraClient().check_chain_integrity()
        if status_code != 200:
            return JSONResponse(status_code=status_code, content=body)
        return body

    @router.get("/records", dependencies=read_dependencies or [])
    async def vajra_records(trace_id: Optional[str] = Query(default=None)):
        status_code, body = await VajraClient().list_records(trace_id=trace_id)
        if status_code != 200:
            return JSONResponse(status_code=status_code, content=body)
        return body

    @router.post("/provenance/retrieval", dependencies=write_dependencies or [])
    async def vajra_anchor_provenance(req: VajraProvenanceRequest):
        status_code, body = await VajraClient().anchor_provenance(req)
        if status_code != 200:
            return JSONResponse(status_code=status_code, content=body)
        return body

    return router
