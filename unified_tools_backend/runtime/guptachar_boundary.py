"""
guptachar_boundary.py — Controlled Activation of Guptachar Boundary & Query Wiring

Wires the existing standalone `intelligence_query/query_engine.py` into
`unified_tools_backend` and enforces strict public (Samachar) vs restricted
(Guptachar) access boundaries without creating a duplicate platform or
requiring any quantum backend.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from runtime.output_store import OutputIntegrityError, OutputNotFoundError, OutputStore

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_REPO_ROOT = _BACKEND_DIR.parent
_QUERY_ENGINE_PATH = _REPO_ROOT / "intelligence_query" / "query_engine.py"
_DEFAULT_DATA_DIR = _REPO_ROOT / "intelligence_query" / "data"

ALLOWED_GUPTACHAR_ROLES = {"guptachar", "admin"}


def _load_query_engine():
    spec = importlib.util.spec_from_file_location("samachar_intelligence_query_engine", _QUERY_ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load query_engine from {_QUERY_ENGINE_PATH}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_QUERY_ENGINE = _load_query_engine()


# ---------------------------------------------------------------------------
# Fail-Closed Classification Helpers
# ---------------------------------------------------------------------------

def _normalize_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes"}:
            return True
        if lowered in {"false", "0", "no"}:
            return False
    return None


def _to_int(value: Any) -> Optional[int]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def classify_intelligence_record(record: Dict[str, Any]) -> Dict[str, Any]:
    """
    Determine canonical public ('samachar') vs restricted ('guptachar') route.
    Fails closed to 'guptachar' if classification metadata is missing, malformed,
    marked sensitive, or has truth_level <= 1.
    """
    if not isinstance(record, dict):
        return {"route": "guptachar", "sensitivity_level": "restricted", "is_sensitive": True, "reason": "invalid_record"}

    meta = record.get("classification") if isinstance(record.get("classification"), dict) else record
    explicit_route = str(meta.get("route") or "").strip().lower()
    sensitivity_level = str(meta.get("sensitivity_level") or "").strip().lower()
    is_sensitive = _normalize_bool(meta.get("is_sensitive"))
    truth_level = _to_int(meta.get("truth_level"))

    if explicit_route == "guptachar" or sensitivity_level == "restricted" or is_sensitive is True:
        return {
            "route": "guptachar",
            "sensitivity_level": "restricted",
            "is_sensitive": True,
            "truth_level": truth_level if truth_level is not None else 1,
            "reason": "explicit_restricted",
        }

    # Fail closed on missing or invalid classification metadata
    if is_sensitive is None or truth_level is None or truth_level <= 1:
        return {
            "route": "guptachar",
            "sensitivity_level": "restricted",
            "is_sensitive": True,
            "truth_level": truth_level,
            "reason": "fail_closed_missing_or_low_truth",
        }

    return {
        "route": "samachar",
        "sensitivity_level": "public",
        "is_sensitive": False,
        "truth_level": truth_level,
        "reason": "verified_public",
    }


def is_restricted_record(record: Dict[str, Any]) -> bool:
    return classify_intelligence_record(record)["route"] != "samachar"


def is_public_retrieval_blocked(record: Optional[Dict[str, Any]], trace_id: str) -> bool:
    """
    Enforce public retrieval boundary on GET /api/intelligence/{trace_id}.
    Blocks any GUP-* trace, any record with restricted/guptachar/sensitive/low-truth
    classification, or any record with malformed classification metadata, while
    preserving backward compatibility for legacy unlabelled SAM-* fixtures.
    """
    if trace_id.upper().startswith("GUP-"):
        return True
    if not isinstance(record, dict):
        return False
    has_classification = any(
        k in record for k in ("classification", "is_sensitive", "sensitivity_level", "route", "truth_level")
    )
    if not has_classification:
        return False
    return is_restricted_record(record)


def project_public_query_response(
    *,
    query: Dict[str, Any],
    registry: str = "demo",
    data_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Execute query_engine with server-enforced public-only projection.
    Restricted ('guptachar') and malformed records are stripped BEFORE
    results, signals, and summary are constructed.
    """
    base_dir = data_dir or os.getenv("INTELLIGENCE_QUERY_DATA_DIR") or str(_DEFAULT_DATA_DIR)
    events = _QUERY_ENGINE.load_intel_events(registry=registry, base_dir=base_dir)
    signals = _QUERY_ENGINE.load_signals(registry=registry, base_dir=base_dir)
    joined = _QUERY_ENGINE.join_events_signals(events, signals)
    filtered = _QUERY_ENGINE.filter_events(
        joined,
        geo=query.get("geo"),
        start_time=query.get("start_time") or query.get("time_from"),
        end_time=query.get("end_time") or query.get("time_to"),
        min_truth_level=query.get("min_truth_level") if query.get("min_truth_level") is not None else query.get("truth_level"),
        signal_type=query.get("signal_type") or query.get("event_type"),
        conflict_flag=query.get("conflict_flag"),
    )
    return _QUERY_ENGINE.build_response(query=query, filtered_results=filtered, public_only=True)


def execute_guptachar_query(
    *,
    query: Dict[str, Any],
    registry: str = "demo",
    data_dir: Optional[str] = None,
    restricted_only: bool = False,
) -> Dict[str, Any]:
    """Authorized query path returning restricted (or mixed) routed records."""
    base_dir = data_dir or os.getenv("INTELLIGENCE_QUERY_DATA_DIR") or str(_DEFAULT_DATA_DIR)
    events = _QUERY_ENGINE.load_intel_events(registry=registry, base_dir=base_dir)
    signals = _QUERY_ENGINE.load_signals(registry=registry, base_dir=base_dir)
    joined = _QUERY_ENGINE.join_events_signals(events, signals)
    filtered = _QUERY_ENGINE.filter_events(
        joined,
        geo=query.get("geo"),
        start_time=query.get("start_time") or query.get("time_from"),
        end_time=query.get("end_time") or query.get("time_to"),
        min_truth_level=query.get("min_truth_level") if query.get("min_truth_level") is not None else query.get("truth_level"),
        signal_type=query.get("signal_type") or query.get("event_type"),
        conflict_flag=query.get("conflict_flag"),
    )
    if restricted_only:
        filtered = [item for item in filtered if _QUERY_ENGINE._route_for_result(item) == "guptachar"]
    return _QUERY_ENGINE.build_response(query=query, filtered_results=filtered)


# ---------------------------------------------------------------------------
# Append-Only Audit Log (Metadata Only — Never Logs Secrets or Content)
# ---------------------------------------------------------------------------

def append_guptachar_audit_event(
    *,
    actor: str,
    role: str,
    action: str,
    outcome: str,
    trace_id: str = "",
    detail: str = "",
) -> Dict[str, Any]:
    store = OutputStore()
    audit_path = store.root / "guptachar_audit.jsonl"
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "actor": actor,
        "role": role,
        "action": action,
        "trace_id": trace_id,
        "outcome": outcome,
        "detail": detail,
    }
    with open(audit_path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, separators=(",", ":")) + "\n")
    return entry


# ---------------------------------------------------------------------------
# FastAPI Router Factory (Reuses main.py JWT verify_token)
# ---------------------------------------------------------------------------

class IntelligenceQueryRequest(BaseModel):
    geo: Optional[str] = None
    event_type: Optional[str] = None
    truth_level: Optional[int] = None
    time_from: Optional[str] = None
    time_to: Optional[str] = None
    conflict_flag: Optional[bool] = None
    registry: str = Field(default="demo")
    restricted_only: bool = Field(default=False)


class GuptacharIngestRequest(BaseModel):
    text: str = Field(..., min_length=1)
    source_name: str = Field(default="guptachar_field_report")
    source_type: str = Field(default="guptachar_manual")
    truth_level: int = Field(default=1, ge=0, le=4)
    geo: Optional[str] = None
    is_sensitive: bool = Field(default=True)


def create_guptachar_router(verify_token_fn, manual_service_cls) -> APIRouter:
    router = APIRouter(tags=["Samachar & Guptachar Intelligence"])
    bearer_scheme = HTTPBearer(auto_error=False)

    def require_guptachar_auth(
        credentials: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
    ) -> Dict[str, Any]:
        if credentials is None or not credentials.credentials:
            append_guptachar_audit_event(
                actor="anonymous",
                role="none",
                action="auth_check",
                outcome="DENIED_401",
                detail="missing_bearer_token",
            )
            raise HTTPException(status_code=401, detail="Authentication required for Guptachar access")

        claims = verify_token_fn(credentials)
        role = str(claims.get("role") or "").strip().lower()
        actor = str(claims.get("sub") or "unknown")
        if role not in ALLOWED_GUPTACHAR_ROLES:
            append_guptachar_audit_event(
                actor=actor,
                role=role or "public",
                action="auth_check",
                outcome="DENIED_403",
                detail="insufficient_role_for_guptachar",
            )
            raise HTTPException(
                status_code=403,
                detail="Forbidden: Guptachar clearance role required",
            )
        return claims

    @router.post("/api/v1/intelligence/query")
    async def public_samachar_query(req: IntelligenceQueryRequest):
        """Public Samachar query: server-enforced public_only projection."""
        query = req.model_dump(exclude={"registry", "restricted_only"}, exclude_none=True)
        resp = project_public_query_response(query=query, registry=req.registry)
        resp["access_scope"] = "public_samachar_only"
        return resp

    @router.get("/api/v1/intelligence/query")
    async def public_samachar_query_get(
        geo: Optional[str] = Query(default=None),
        event_type: Optional[str] = Query(default=None),
        truth_level: Optional[int] = Query(default=None),
        registry: str = Query(default="demo"),
    ):
        """Public Samachar GET query: server-enforced public_only projection."""
        query = {
            k: v
            for k, v in {"geo": geo, "event_type": event_type, "truth_level": truth_level}.items()
            if v is not None
        }
        resp = project_public_query_response(query=query, registry=registry)
        resp["access_scope"] = "public_samachar_only"
        return resp

    @router.post("/api/v1/guptachar/ingest")
    async def guptachar_restricted_ingest(
        req: GuptacharIngestRequest,
        principal: Dict[str, Any] = Depends(require_guptachar_auth),
    ):
        """Authorized Guptachar restricted ingestion (classical pipeline, durable OutputStore)."""
        actor = str(principal.get("sub") or "unknown")
        role = str(principal.get("role") or "guptachar")
        service = manual_service_cls()
        scoped_source = f"guptachar:{actor}:{req.source_name}"
        canonical = service.process(
            content=req.text,
            source=scoped_source,
        )
        trace_id = canonical.get("trace_id") or f"GUP-{uuid.uuid4().hex[:12]}"
        canonical["trace_id"] = trace_id
        canonical["classification"] = {
            "route": "guptachar",
            "sensitivity_level": "restricted",
            "is_sensitive": True,
            "truth_level": req.truth_level,
            "geo": req.geo,
            "ingested_by": actor,
        }
        canonical["execution_domain"] = "CLASSICAL_INTELLIGENCE"

        execution_id = f"exec-gup-{uuid.uuid4().hex[:12]}"
        input_fp = canonical.get("input_fingerprint") or (
            f"sha256:{hashlib.sha256(req.text.encode('utf-8')).hexdigest()}"
        )
        store = OutputStore()
        manifest = store.write_result(
            canonical_intelligence=canonical,
            execution_id=execution_id,
            input_fingerprint=input_fp,
        )
        append_guptachar_audit_event(
            actor=actor,
            role=role,
            action="guptachar_ingest",
            outcome="ALLOWED",
            trace_id=trace_id,
            detail=f"truth_level={req.truth_level}",
        )
        return {
            "status": "SUCCESS",
            "trace_id": trace_id,
            "execution_id": execution_id,
            "route": "guptachar",
            "sensitivity_level": "restricted",
            "output_reference": manifest["output_reference"],
            "output_sha256": manifest["output_sha256"],
            "classification": canonical["classification"],
        }

    @router.post("/api/v1/guptachar/query")
    async def guptachar_restricted_query(
        req: IntelligenceQueryRequest,
        principal: Dict[str, Any] = Depends(require_guptachar_auth),
    ):
        """Authorized Guptachar query returning restricted/routed intelligence records."""
        actor = str(principal.get("sub") or "unknown")
        role = str(principal.get("role") or "guptachar")
        query = req.model_dump(exclude={"registry", "restricted_only"}, exclude_none=True)
        resp = execute_guptachar_query(
            query=query,
            registry=req.registry,
            restricted_only=req.restricted_only,
        )
        resp["access_scope"] = "guptachar_authorized"
        append_guptachar_audit_event(
            actor=actor,
            role=role,
            action="guptachar_query",
            outcome="ALLOWED",
            detail=f"result_count={len(resp.get('results', []))}",
        )
        return resp

    @router.get("/api/v1/guptachar/intelligence/{trace_id}")
    async def guptachar_get_intelligence(
        trace_id: str,
        principal: Dict[str, Any] = Depends(require_guptachar_auth),
    ):
        """Authorized direct retrieval of restricted Guptachar records from OutputStore."""
        actor = str(principal.get("sub") or "unknown")
        role = str(principal.get("role") or "guptachar")
        store = OutputStore()
        try:
            payload, manifest = store.read_by_trace_id(trace_id.strip())
        except OutputNotFoundError:
            append_guptachar_audit_event(
                actor=actor,
                role=role,
                action="guptachar_retrieve",
                outcome="NOT_FOUND",
                trace_id=trace_id,
            )
            raise HTTPException(status_code=404, detail=f"No Guptachar record for trace_id '{trace_id}'")
        except OutputIntegrityError as exc:
            append_guptachar_audit_event(
                actor=actor,
                role=role,
                action="guptachar_retrieve",
                outcome="INTEGRITY_ERROR",
                trace_id=trace_id,
            )
            raise HTTPException(status_code=500, detail=f"Integrity check failed: {exc}")

        append_guptachar_audit_event(
            actor=actor,
            role=role,
            action="guptachar_retrieve",
            outcome="ALLOWED",
            trace_id=trace_id,
        )
        return {
            "trace_id": trace_id,
            "execution_id": manifest.get("execution_id"),
            "route": classify_intelligence_record(payload)["route"],
            "classification": payload.get("classification"),
            "canonical_intelligence": payload,
            "manifest": manifest,
        }

    return router
