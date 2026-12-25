"""Governed TANTRA Core client and OutputStore correlation mapping for Samachar."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple
import uuid

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from runtime.guptachar_boundary import is_public_retrieval_blocked
from runtime.output_store import (
    OutputIntegrityError,
    OutputNotFoundError,
    OutputStore,
    OutputStoreError,
)

_ID_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
_PLACEHOLDER_PREFIXES = ("replace_", "placeholder", "your_", "http://tantra_url", "tantra_url")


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


def _resolve_tantra_url(explicit_url: Optional[str] = None) -> Optional[str]:
    raw = explicit_url if explicit_url is not None else os.getenv("TANTRA_BASE_URL", "")
    return _clean_optional_url(raw)


def _resolve_tantra_bucket_url(explicit_url: Optional[str] = None) -> Optional[str]:
    raw = explicit_url if explicit_url is not None else os.getenv("TANTRA_BUCKET_URL", "")
    return _clean_optional_url(raw)


def _resolve_timeout(explicit_timeout: Optional[float] = None) -> float:
    if explicit_timeout is not None and explicit_timeout > 0:
        return float(explicit_timeout)
    raw = (os.getenv("TANTRA_TIMEOUT_SECONDS", "") or "").strip()
    if raw:
        try:
            parsed = float(raw)
            if parsed > 0:
                return parsed
        except ValueError:
            pass
    return 15.0


def _validate_external_id(value: Any, label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string")
    cleaned = value.strip()
    if not _ID_TOKEN_PATTERN.fullmatch(cleaned):
        raise ValueError(f"Invalid {label} format")
    return cleaned


def _extract_tantra_ids(payload: Any) -> Tuple[Optional[str], Optional[str]]:
    """Extract TANTRA-generated trace_id and execution_id from POST /initiate responses."""
    candidates: List[Dict[str, Any]] = []
    if isinstance(payload, dict):
        candidates.append(payload)
        for nested_key in ("data", "result", "execution"):
            nested = payload.get(nested_key)
            if isinstance(nested, dict):
                candidates.append(nested)

    trace_id: Optional[str] = None
    execution_id: Optional[str] = None
    for candidate in candidates:
        if not trace_id:
            for key in ("trace_id", "tantra_trace_id"):
                val = candidate.get(key)
                if isinstance(val, str) and val.strip():
                    trace_id = val.strip()
                    break
        if not execution_id:
            for key in ("execution_id", "tantra_execution_id"):
                val = candidate.get(key)
                if isinstance(val, str) and val.strip():
                    execution_id = val.strip()
                    break
    return trace_id, execution_id


class TantraInitiateRequest(BaseModel):
    workload: str = Field(default="samachar-intelligence-handoff", min_length=1, max_length=128)
    samachar_trace_id: str = Field(min_length=1, max_length=128)
    samachar_execution_id: Optional[str] = Field(default=None, max_length=128)
    input_fingerprint: Optional[str] = Field(default=None, max_length=256)
    boundary: str = Field(default="samachar", max_length=64)
    payload: Optional[Dict[str, Any]] = None
    metadata: Optional[Dict[str, Any]] = None
    force: bool = False


class TantraClient:
    """Async client for TANTRA Core `/initiate` with durable OutputStore ID mapping."""

    def __init__(
        self,
        *,
        base_url: Optional[str] = None,
        bucket_url: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        output_store: Optional[OutputStore] = None,
    ):
        self.base_url = _resolve_tantra_url(base_url)
        self.bucket_url = _resolve_tantra_bucket_url(bucket_url)
        self.timeout_seconds = _resolve_timeout(timeout_seconds)
        self.output_store = output_store or OutputStore()

    def _correlation_index_path(self, samachar_trace_id: str) -> Path:
        safe_id = self.output_store.validate_trace_id(samachar_trace_id)
        corr_dir = (self.output_store.root / "tantra_correlations").resolve()
        path = (corr_dir / f"{safe_id}.json").resolve()
        if path.parent != corr_dir:
            raise OutputStoreError("Unsafe TANTRA correlation path")
        return path

    def _assert_public_samachar_source(
        self,
        samachar_trace_id: str,
        boundary: str = "samachar",
    ) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        clean_id = self.output_store.validate_trace_id(samachar_trace_id.strip())
        if clean_id.upper().startswith("GUP-") or (boundary or "").strip().lower() == "guptachar":
            raise PermissionError("Restricted Guptachar records cannot be forwarded to external TANTRA")

        try:
            stored_result, manifest = self.output_store.read_by_trace_id(clean_id)
        except OutputNotFoundError:
            return None, None

        if not isinstance(stored_result, dict) or (
            stored_result.get("boundary") == "guptachar"
            or stored_result.get("route") == "guptachar"
            or (
                "classification" in stored_result
                and is_public_retrieval_blocked(stored_result, clean_id)
            )
        ):
            raise PermissionError("Restricted Guptachar records cannot be forwarded to external TANTRA")
        return stored_result, manifest

    def get_correlation(self, samachar_trace_id: str) -> Dict[str, Any]:
        clean_id = self.output_store.validate_trace_id((samachar_trace_id or "").strip())
        if clean_id.upper().startswith("GUP-"):
            raise PermissionError("Restricted Guptachar records are not accessible via TANTRA correlation")

        index_path = self._correlation_index_path(clean_id)
        if not index_path.is_file():
            raise OutputNotFoundError(f"TANTRA correlation not found for samachar_trace_id: {clean_id}")

        try:
            pointer = json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise OutputIntegrityError(f"Unable to read TANTRA correlation for {clean_id}") from exc

        correlation_trace_id = str(pointer.get("correlation_trace_id") or "").strip()
        if correlation_trace_id:
            stored_corr, _ = self.output_store.read_by_trace_id(correlation_trace_id)
            return stored_corr
        return pointer

    def _save_correlation(
        self,
        *,
        samachar_trace_id: str,
        samachar_execution_id: Optional[str],
        input_fingerprint: Optional[str],
        tantra_trace_id: str,
        tantra_execution_id: str,
        workload: str,
        tantra_response: Dict[str, Any],
    ) -> Dict[str, Any]:
        correlation_trace_id = f"SAM-TAN-{uuid.uuid4().hex[:12]}"
        correlation_exec_id = f"EXEC-TAN-{uuid.uuid4().hex[:12].upper()}"
        fingerprint = input_fingerprint or f"sha256:tantra:{samachar_trace_id}"
        now_iso = datetime.now(timezone.utc).isoformat()

        correlation_doc: Dict[str, Any] = {
            "trace_id": correlation_trace_id,
            "execution_id": correlation_exec_id,
            "schema_version": "1.0.0",
            "timestamp": now_iso,
            "classification": {
                "route": "samachar",
                "sensitivity_level": "public",
                "is_sensitive": False,
            },
            "boundary": "samachar",
            "artifact_type": "tantra_correlation",
            "workload": workload,
            "samachar_trace_id": samachar_trace_id,
            "samachar_execution_id": samachar_execution_id,
            "input_fingerprint": fingerprint,
            "tantra_trace_id": tantra_trace_id,
            "tantra_execution_id": tantra_execution_id,
            "tantra_endpoint": f"{self.base_url}/initiate" if self.base_url else None,
            "tantra_response": tantra_response,
        }

        manifest = self.output_store.write_result(
            correlation_doc,
            execution_id=correlation_exec_id,
            input_fingerprint=fingerprint,
        )

        pointer = {
            "samachar_trace_id": samachar_trace_id,
            "samachar_execution_id": samachar_execution_id,
            "input_fingerprint": fingerprint,
            "tantra_trace_id": tantra_trace_id,
            "tantra_execution_id": tantra_execution_id,
            "correlation_trace_id": correlation_trace_id,
            "correlation_output_reference": manifest["output_reference"],
            "created_at": now_iso,
        }
        OutputStore._atomic_write_json(self._correlation_index_path(samachar_trace_id), pointer)
        return correlation_doc

    async def check_health(self) -> Dict[str, Any]:
        if not self.base_url:
            return {
                "status": "not_configured",
                "service": "tantra-core",
                "configured": False,
                "bucket_configured": bool(self.bucket_url),
                "message": "Set TANTRA_BASE_URL to enable live TANTRA initiation",
            }
        try:
            async with httpx.AsyncClient(timeout=min(8.0, self.timeout_seconds)) as client:
                resp = await client.get(f"{self.base_url}/health")
                if resp.status_code == 404:
                    resp = await client.get(f"{self.base_url}/")
            if resp.status_code < 400:
                return {
                    "status": "online",
                    "service": "tantra-core",
                    "configured": True,
                    "base_url": self.base_url,
                    "bucket_configured": bool(self.bucket_url),
                    "upstream_status_code": resp.status_code,
                }
            return {
                "status": "unavailable",
                "service": "tantra-core",
                "configured": True,
                "base_url": self.base_url,
                "bucket_configured": bool(self.bucket_url),
                "upstream_status_code": resp.status_code,
            }
        except Exception as exc:
            return {
                "status": "unavailable",
                "service": "tantra-core",
                "configured": True,
                "base_url": self.base_url,
                "bucket_configured": bool(self.bucket_url),
                "error": str(exc),
            }

    async def retrieve_bucket_artifact(
        self,
        tantra_trace_id: str,
        tantra_execution_id: str,
    ) -> Dict[str, Any]:
        if not self.bucket_url:
            return {
                "status": "not_configured",
                "available": False,
                "message": "TANTRA_BUCKET_URL is not configured",
            }
        try:
            safe_trace = _validate_external_id(tantra_trace_id, "tantra_trace_id")
            safe_exec = _validate_external_id(tantra_execution_id, "tantra_execution_id")
        except ValueError as exc:
            return {
                "status": "invalid_ids",
                "available": False,
                "message": str(exc),
            }

        url = f"{self.bucket_url}/retrieve/{safe_trace}/{safe_exec}"
        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.get(url)
            if resp.status_code == 200:
                data = resp.json() if resp.content else {}
                return {
                    "status": "retrieved",
                    "available": True,
                    "url": url,
                    "data": data,
                }
            return {
                "status": "unavailable",
                "available": False,
                "http_status": resp.status_code,
                "url": url,
            }
        except Exception as exc:
            return {
                "status": "unavailable",
                "available": False,
                "url": url,
                "error": str(exc),
            }

    async def initiate(self, req: TantraInitiateRequest) -> Tuple[int, Dict[str, Any]]:
        try:
            stored_source, source_manifest = self._assert_public_samachar_source(
                req.samachar_trace_id,
                req.boundary,
            )
        except PermissionError as exc:
            return 403, {
                "status": "BLOCKED",
                "error_code": "TANTRA_RESTRICTED_BLOCKED",
                "message": str(exc),
                "samachar_trace_id": req.samachar_trace_id,
            }
        except OutputStoreError as exc:
            return 400, {
                "status": "FAILED",
                "error_code": "INVALID_SAMACHAR_TRACE_ID",
                "message": str(exc),
            }

        clean_sam_trace = req.samachar_trace_id.strip()
        resolved_exec_id = (
            req.samachar_execution_id
            or (source_manifest.get("execution_id") if source_manifest else None)
        )
        resolved_fingerprint = (
            req.input_fingerprint
            or (source_manifest.get("input_fingerprint") if source_manifest else None)
        )

        if not req.force:
            try:
                existing = self.get_correlation(clean_sam_trace)
                return 200, {
                    "status": "already_initiated",
                    "idempotent_hit": True,
                    "samachar_trace_id": existing.get("samachar_trace_id"),
                    "samachar_execution_id": existing.get("samachar_execution_id"),
                    "tantra_trace_id": existing.get("tantra_trace_id"),
                    "tantra_execution_id": existing.get("tantra_execution_id"),
                    "correlation_trace_id": existing.get("trace_id"),
                    "correlation": existing,
                }
            except OutputNotFoundError:
                pass

        if not self.base_url:
            return 503, {
                "status": "BLOCKED",
                "error_code": "TANTRA_NOT_CONFIGURED",
                "message": "TANTRA_BASE_URL is not configured",
                "samachar_trace_id": clean_sam_trace,
            }

        initiate_payload: Dict[str, Any] = {
            "workload": req.workload,
            "source_system": "bhiv-samachar",
            "boundary": "samachar",
            "samachar_trace_id": clean_sam_trace,
            **({"samachar_execution_id": resolved_exec_id} if resolved_exec_id else {}),
            **({"input_fingerprint": resolved_fingerprint} if resolved_fingerprint else {}),
        }
        if req.payload is not None:
            initiate_payload["payload"] = req.payload
        elif isinstance(stored_source, dict):
            initiate_payload["payload"] = {
                "trace_id": clean_sam_trace,
                "classification": stored_source.get("classification"),
                "summary": stored_source.get("summary") or stored_source.get("executive_summary"),
            }
        if req.metadata:
            initiate_payload["metadata"] = req.metadata

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                resp = await client.post(f"{self.base_url}/initiate", json=initiate_payload)
        except Exception as exc:
            return 503, {
                "status": "BLOCKED",
                "error_code": "TANTRA_UNAVAILABLE",
                "message": f"TANTRA Core request failed: {exc}",
                "samachar_trace_id": clean_sam_trace,
            }

        if resp.status_code >= 400:
            return 503, {
                "status": "BLOCKED",
                "error_code": "TANTRA_UPSTREAM_REJECTED",
                "message": f"TANTRA Core returned HTTP {resp.status_code}",
                "upstream_status": resp.status_code,
                "upstream_body": resp.text[:500],
                "samachar_trace_id": clean_sam_trace,
            }

        try:
            resp_json = resp.json()
        except ValueError:
            return 503, {
                "status": "BLOCKED",
                "error_code": "TANTRA_INVALID_RESPONSE",
                "message": "TANTRA Core returned non-JSON response",
                "samachar_trace_id": clean_sam_trace,
            }

        tantra_trace_id, tantra_execution_id = _extract_tantra_ids(resp_json)
        if not tantra_trace_id or not tantra_execution_id:
            return 503, {
                "status": "BLOCKED",
                "error_code": "TANTRA_MISSING_CORRELATION_IDS",
                "message": "TANTRA Core response did not contain both trace_id and execution_id",
                "upstream_response": resp_json,
                "samachar_trace_id": clean_sam_trace,
            }

        correlation = self._save_correlation(
            samachar_trace_id=clean_sam_trace,
            samachar_execution_id=resolved_exec_id,
            input_fingerprint=resolved_fingerprint,
            tantra_trace_id=tantra_trace_id,
            tantra_execution_id=tantra_execution_id,
            workload=req.workload,
            tantra_response=resp_json,
        )

        return 200, {
            "status": "initiated",
            "idempotent_hit": False,
            "samachar_trace_id": clean_sam_trace,
            "samachar_execution_id": resolved_exec_id,
            "tantra_trace_id": tantra_trace_id,
            "tantra_execution_id": tantra_execution_id,
            "correlation_trace_id": correlation["trace_id"],
            "correlation": correlation,
        }


def create_tantra_client_router(
    *,
    read_dependencies: Optional[List[Any]] = None,
    write_dependencies: Optional[List[Any]] = None,
) -> APIRouter:
    router = APIRouter(prefix="/api/v1/tantra", tags=["TANTRA"])

    @router.get("/core-health", dependencies=read_dependencies or [])
    async def tantra_core_health():
        return await TantraClient().check_health()

    @router.post("/initiate", dependencies=write_dependencies or [])
    async def tantra_initiate(req: TantraInitiateRequest):
        status_code, body = await TantraClient().initiate(req)
        if status_code != 200:
            return JSONResponse(status_code=status_code, content=body)
        return body

    @router.get("/correlation/{samachar_trace_id}", dependencies=read_dependencies or [])
    async def tantra_correlation(
        samachar_trace_id: str,
        include_bucket: bool = Query(default=False),
    ):
        client = TantraClient()
        try:
            correlation = client.get_correlation(samachar_trace_id)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except OutputNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (OutputIntegrityError, OutputStoreError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        result: Dict[str, Any] = {
            "status": "success",
            "samachar_trace_id": correlation.get("samachar_trace_id"),
            "samachar_execution_id": correlation.get("samachar_execution_id"),
            "tantra_trace_id": correlation.get("tantra_trace_id"),
            "tantra_execution_id": correlation.get("tantra_execution_id"),
            "correlation_trace_id": correlation.get("trace_id"),
            "correlation": correlation,
        }
        if include_bucket:
            result["tantra_bucket"] = await client.retrieve_bucket_artifact(
                str(correlation.get("tantra_trace_id") or ""),
                str(correlation.get("tantra_execution_id") or ""),
            )
        return result

    return router
