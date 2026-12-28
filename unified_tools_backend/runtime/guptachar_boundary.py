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
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import jwt
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Security
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from runtime.output_store import OutputNotFoundError, OutputStore, OutputStoreError

_BACKEND_DIR = Path(__file__).resolve().parent.parent
_REPO_ROOT = _BACKEND_DIR.parent
_QUERY_ENGINE_PATH = _REPO_ROOT / "intelligence_query" / "query_engine.py"
_DEFAULT_DATA_DIR = _REPO_ROOT / "intelligence_query" / "data"

READ_ANY = "guptachar:read:any"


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
    if isinstance(value, bool) or not isinstance(value, (int, str)):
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

    nested = record.get("classification")
    if "classification" in record and not isinstance(nested, dict):
        return {"route": "guptachar", "sensitivity_level": "restricted", "is_sensitive": True, "reason": "invalid_classification"}
    meta = nested if isinstance(nested, dict) else record
    explicit_route = str(meta.get("route") or "").strip().lower()
    sensitivity_level = str(meta.get("sensitivity_level") or "").strip().lower()
    is_sensitive = _normalize_bool(meta.get("is_sensitive"))
    truth_level = _to_int(meta.get("truth_level"))

    outer_restricted = (
        str(record.get("route") or "").strip().lower() == "guptachar"
        or str(record.get("sensitivity_level") or "").strip().lower() == "restricted"
        or _normalize_bool(record.get("is_sensitive")) is True
    )
    if outer_restricted or explicit_route == "guptachar" or sensitivity_level == "restricted" or is_sensitive is True:
        return {
            "route": "guptachar",
            "sensitivity_level": "restricted",
            "is_sensitive": True,
            "truth_level": truth_level if truth_level is not None else 1,
            "reason": "explicit_restricted",
        }

    # Fail closed on missing or invalid classification metadata
    explicit_public = (
        explicit_route == "samachar" and sensitivity_level == "public"
        and is_sensitive is False and "truth_level" not in meta
    )
    if (
        explicit_route not in ("", "samachar")
        or sensitivity_level not in ("", "public")
        or (not explicit_public and (is_sensitive is None or truth_level not in (2, 3, 4)))
    ):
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
    """Require a public classification before exposing a stored record."""
    return trace_id.upper().startswith("GUP-") or is_restricted_record(record)


def _registry_directory(registry: str, setting: str, data_dir: Optional[str]) -> str:
    allowed = {name.strip() for name in os.getenv(setting, "demo").split(",")}
    if registry not in allowed or not re.fullmatch(r"[A-Za-z0-9_-]+", registry):
        raise HTTPException(status_code=400, detail="Unknown intelligence registry")
    directory = Path(data_dir or os.getenv("INTELLIGENCE_QUERY_DATA_DIR") or _DEFAULT_DATA_DIR).resolve()
    for suffix in ("_intel_events.json", "_signals.json"):
        if (directory / f"{registry}{suffix}").resolve().parent != directory:
            raise HTTPException(status_code=400, detail="Unknown intelligence registry")
    return str(directory)


def _restricted_store() -> OutputStore:
    return OutputStore(str(OutputStore().root / "guptachar"))


def _may_read_record(record: Dict[str, Any], principal: Dict[str, Any]) -> bool:
    classification = record.get("classification")
    return (
        isinstance(classification, dict)
        and classification.get("route") == "guptachar"
        and classification.get("sensitivity_level") == "restricted"
        and classification.get("is_sensitive") is True
        and bool(principal.get("tenant_id"))
        and classification.get("tenant_id") == principal["tenant_id"]
        and (classification.get("ingested_by") == principal["sub"] or READ_ANY in principal["permissions"])
    )


def _persisted_query_rows(principal: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows = []
    store = _restricted_store()
    for path in store.intelligence_root.glob("*/manifest.json"):
        try:
            record, _ = store.read_by_trace_id(path.parent.name)
        except OutputNotFoundError:
            continue
        if not _may_read_record(record, principal):
            continue
        classification = record["classification"]
        rows.append({
            "event_id": record["trace_id"],
            "geo": classification.get("geo") or "unspecified",
            "timestamp": record["timestamp"],
            "truth_level": classification["truth_level"],
            "conflict_flag": False,
            "signal_type": "info",
            "is_sensitive": True,
        })
    return rows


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
    base_dir = _registry_directory(registry, "INTELLIGENCE_QUERY_PUBLIC_REGISTRIES", data_dir)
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
    principal: Dict[str, Any],
) -> Dict[str, Any]:
    """Authorized query path returning restricted (or mixed) routed records."""
    base_dir = _registry_directory(registry, "INTELLIGENCE_QUERY_RESTRICTED_REGISTRIES", data_dir)
    events = _QUERY_ENGINE.load_intel_events(registry=registry, base_dir=base_dir)
    signals = _QUERY_ENGINE.load_signals(registry=registry, base_dir=base_dir)
    tenant_id = principal.get("tenant_id")
    joined = _QUERY_ENGINE.join_events_signals(
        [event for event in events if event.get("tenant_id") == tenant_id and tenant_id],
        [signal for signal in signals if signal.get("tenant_id") == tenant_id and tenant_id],
    ) + _persisted_query_rows(principal)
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
    request_id: str = "",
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
        "request_id": request_id,
        "outcome": outcome,
        "detail": detail,
    }
    with open(audit_path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry, separators=(",", ":")) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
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


class GuptacharAuditRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()
        if not self.path.startswith("/api/v1/guptachar/"):
            return handler

        async def audited(request: Request):
            try:
                return await handler(request)
            except RequestValidationError as exc:
                errors = [{"loc": error["loc"], "type": error["type"]} for error in exc.errors()]
                error = HTTPException(status_code=422, detail=errors)
            except HTTPException as exc:
                error = exc
            except (OutputStoreError, OSError):
                error = HTTPException(status_code=500, detail="Intelligence storage unavailable")
            principal = getattr(request.state, "guptachar_principal", {})
            trace_id = request.path_params.get("trace_id", "")
            append_guptachar_audit_event(
                actor=principal.get("sub", "anonymous"),
                role=principal.get("role", "none"),
                action=self.name,
                outcome=f"DENIED_{error.status_code}",
                trace_id=trace_id if OutputStore.TRACE_ID_PATTERN.fullmatch(trace_id) else "",
                request_id=getattr(request.state, "request_id", ""),
            )
            raise error

        return audited


def _verify_issuer_token(token: str) -> Optional[Dict[str, Any]]:
    key = os.getenv("GUPTACHAR_JWT_PUBLIC_KEY", "").replace("\\n", "\n")
    issuer = os.getenv("GUPTACHAR_JWT_ISSUER")
    audience = os.getenv("GUPTACHAR_JWT_AUDIENCE")
    if not (key and issuer and audience):
        return None
    try:
        claims = jwt.decode(
            token, key, algorithms=["RS256"], issuer=issuer, audience=audience,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
    except (jwt.PyJWTError, TypeError, ValueError):
        return None
    actor = claims["sub"]
    if not isinstance(actor, str) or not actor.strip() or len(actor) > 256:
        return None
    permissions = claims.get("permissions")
    claims["permissions"] = (
        permissions if isinstance(permissions, list) and all(isinstance(item, str) for item in permissions) else []
    )
    claims["role"] = "guptachar"
    return claims


def _has_guptachar_tenant(principal: Dict[str, Any]) -> bool:
    tenant_id = principal.get("tenant_id")
    return isinstance(tenant_id, str) and bool(tenant_id.strip())


def require_guptachar_tenant(principal: Dict[str, Any]) -> None:
    if not _has_guptachar_tenant(principal):
        raise HTTPException(status_code=403, detail="Guptachar tenant required")


def _has_guptachar_access(principal: Dict[str, Any], permission: str) -> bool:
    return permission in principal["permissions"] and _has_guptachar_tenant(principal)


def _is_issuer_rs256_configured() -> bool:
    return bool(
        os.getenv("GUPTACHAR_JWT_PUBLIC_KEY", "").strip()
        and os.getenv("GUPTACHAR_JWT_ISSUER", "").strip()
        and os.getenv("GUPTACHAR_JWT_AUDIENCE", "").strip()
    )


def require_governed_guptachar_access(permission: str, fallback_clearance_fn):
    """
    Unified Guptachar authorization dependency for governance Set B routes.

    When GUPTACHAR_JWT_PUBLIC_KEY / ISSUER / AUDIENCE are configured, enforces
    strict RS256 + issuer + audience + permission verification (fail-closed, never
    accepting HS256-only tokens). Otherwise falls back to BHIV Auth clearance.
    All allowed and denied decisions are recorded to Guptachar's metadata-only audit log.
    """
    bearer_scheme = HTTPBearer(auto_error=False)

    def authorize(
        request: Request,
        credentials: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
    ) -> Dict[str, Any]:
        request_id = getattr(request.state, "request_id", "") or request.headers.get("X-Request-ID", "")
        trace_id = request.path_params.get("trace_id", "")
        safe_trace_id = trace_id if OutputStore.TRACE_ID_PATTERN.fullmatch(trace_id) else ""

        if _is_issuer_rs256_configured():
            if not credentials or not credentials.credentials:
                append_guptachar_audit_event(
                    actor="anonymous",
                    role="none",
                    action=f"governed_{permission}",
                    outcome="DENIED_401",
                    trace_id=safe_trace_id,
                    request_id=request_id,
                )
                raise HTTPException(status_code=401, detail="Authentication required for Guptachar access")
            claims = _verify_issuer_token(credentials.credentials)
            if claims is None:
                append_guptachar_audit_event(
                    actor="invalid_token",
                    role="none",
                    action=f"governed_{permission}",
                    outcome="DENIED_403",
                    trace_id=safe_trace_id,
                    request_id=request_id,
                )
                raise HTTPException(status_code=403, detail="Insufficient Guptachar permission")
            request.state.guptachar_principal = claims
            if not _has_guptachar_access(claims, permission):
                append_guptachar_audit_event(
                    actor=claims.get("sub", "unknown"),
                    role=claims.get("role", "guptachar"),
                    action=f"governed_{permission}",
                    outcome="DENIED_403",
                    trace_id=safe_trace_id,
                    request_id=request_id,
                )
                raise HTTPException(status_code=403, detail="Insufficient Guptachar permission")
            return claims

        try:
            user = fallback_clearance_fn(request=request)
            require_guptachar_tenant(user)
            return user
        except HTTPException as exc:
            append_guptachar_audit_event(
                actor="bhiv_auth_denied",
                role="none",
                action=f"governed_{permission}",
                outcome=f"DENIED_{exc.status_code}",
                trace_id=safe_trace_id,
                request_id=request_id,
            )
            raise

    return authorize


def create_guptachar_router(verify_token_fn, manual_service_cls) -> APIRouter:
    router = APIRouter(tags=["Samachar & Guptachar Intelligence"], route_class=GuptacharAuditRoute)
    bearer_scheme = HTTPBearer(auto_error=False)

    def require_permission(permission: str):
        def authorize(
            request: Request,
            credentials: Optional[HTTPAuthorizationCredentials] = Security(bearer_scheme),
        ) -> Dict[str, Any]:
            if not credentials:
                raise HTTPException(status_code=401, detail="Authentication required for Guptachar access")
            claims = _verify_issuer_token(credentials.credentials)
            if claims is None:
                local = verify_token_fn(credentials)
                claims = {"sub": local.get("sub", "unknown"), "role": "public", "permissions": []}
            request.state.guptachar_principal = claims
            if not _has_guptachar_access(claims, permission):
                raise HTTPException(status_code=403, detail="Insufficient Guptachar permission")
            return claims

        return authorize

    @router.post("/api/v1/intelligence/query")
    async def public_samachar_query(req: IntelligenceQueryRequest):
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
        request: Request,
        principal: Dict[str, Any] = Depends(require_permission("guptachar:ingest")),
    ):
        actor = principal["sub"]
        role = principal["role"]
        if not req.text.strip():
            raise HTTPException(status_code=422, detail="Restricted intake text is required")
        canonical = manual_service_cls().process(
            content=req.text,
            source=req.source_name,
            access_scope=("guptachar", principal["tenant_id"], actor, req.source_type, str(req.truth_level), req.geo or ""),
        )
        trace_id = f"GUP-{uuid.uuid4()}"
        canonical["trace_id"] = trace_id
        if canonical.get("replay", {}).get("status") == "MISS":
            canonical["replay"]["original_trace_id"] = trace_id
        canonical["classification"] = {
            "route": "guptachar",
            "sensitivity_level": "restricted",
            "is_sensitive": True,
            "truth_level": req.truth_level,
            "geo": req.geo,
            "ingested_by": actor,
            "tenant_id": principal["tenant_id"],
        }
        canonical["execution_domain"] = "CLASSICAL_INTELLIGENCE"

        execution_id = f"exec-{trace_id.lower()}"
        input_fp = canonical.get("provenance", {}).get("input_fingerprint") or (
            f"sha256:{hashlib.sha256(req.text.strip().encode('utf-8')).hexdigest()}"
        )
        manifest = _restricted_store().write_result(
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
            request_id=request.state.request_id,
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
        request: Request,
        principal: Dict[str, Any] = Depends(require_permission("guptachar:query")),
    ):
        query = req.model_dump(exclude={"registry", "restricted_only"}, exclude_none=True)
        resp = execute_guptachar_query(
            query=query,
            registry=req.registry,
            restricted_only=req.restricted_only,
            principal=principal,
        )
        resp["access_scope"] = "guptachar_authorized"
        append_guptachar_audit_event(
            actor=principal["sub"],
            role=principal["role"],
            action="guptachar_query",
            outcome="ALLOWED",
            request_id=request.state.request_id,
            detail=f"result_count={len(resp['results'])}",
        )
        return resp

    @router.get("/api/v1/guptachar/intelligence/{trace_id}")
    async def guptachar_get_intelligence(
        trace_id: str,
        request: Request,
        principal: Dict[str, Any] = Depends(require_permission("guptachar:retrieve")),
    ):
        trace_id = trace_id.strip()
        if not OutputStore.TRACE_ID_PATTERN.fullmatch(trace_id):
            raise HTTPException(status_code=404, detail="No Guptachar record")
        store = _restricted_store() if trace_id.startswith("GUP-") else OutputStore()
        try:
            payload, manifest = store.read_by_trace_id(trace_id)
        except OutputNotFoundError:
            raise HTTPException(status_code=404, detail="No Guptachar record")
        if not _may_read_record(payload, principal):
            raise HTTPException(status_code=403, detail="Guptachar access denied")

        append_guptachar_audit_event(
            actor=principal["sub"],
            role=principal["role"],
            action="guptachar_retrieve",
            outcome="ALLOWED",
            trace_id=trace_id,
            request_id=request.state.request_id,
        )
        return {
            "trace_id": trace_id,
            "execution_id": manifest.get("execution_id"),
            "route": "guptachar",
            "classification": payload["classification"],
            "canonical_intelligence": payload,
            "manifest": manifest,
        }

    return router
