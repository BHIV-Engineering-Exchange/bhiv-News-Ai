"""
tantra_participant.py — TANTRA Gated Bridge Execution Participant for Samachar & Guptachar.

Exposes Samachar (public) and Guptachar (restricted) capabilities to the
TANTRA runtime (`Core -> Sarathi -> Bridge -> Execution -> Bucket`) while
preserving:
  1. Sarathi JWKS cryptographic verification (EdDSA + RS256), JTI replay guard,
     and immutable trace_id / execution_id / cet_hash continuity.
  2. Strict public (Samachar) vs restricted (Guptachar) separation: a TANTRA
     service token NEVER authorizes Guptachar; Guptachar capabilities require
     an explicit X-Guptachar-Authorization RS256 token with exact permissions,
     and only redacted metadata/references are returned to TANTRA/Bucket.
  3. MASTERDB-compatible capability descriptors & contracts.
  4. Classical-first intelligence execution with optional, eligibility-gated
     Quantum Bridge compatibility (never exporting restricted GUP-* records).
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import jwt
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from quantum_bridge.models import QuantumBridgeRequest
from quantum_bridge.service import QuantumBridgeService
from runtime.guptachar_boundary import (
    READ_ANY,
    _may_read_record,
    _restricted_store,
    _verify_issuer_token,
    append_guptachar_audit_event,
    execute_guptachar_query,
    project_public_query_response,
    require_guptachar_tenant,
)
from runtime.output_store import OutputNotFoundError, OutputStore


# ---------------------------------------------------------------------------
# JTI Replay Protection (In-Memory TTL + Optional SQLite Persistence)
# ---------------------------------------------------------------------------

class JtiReplayGuard:
    """Thread-safe, atomic SQLite-backed JTI replay guard (with in-memory fast path)."""

    def __init__(self, ttl_seconds: int = 3600, db_path: Optional[str] = None) -> None:
        self.ttl_seconds = ttl_seconds
        env_path = os.getenv("TANTRA_JTI_STORE_PATH", "").strip()
        if db_path:
            self.db_path: Optional[str] = db_path
        elif env_path:
            self.db_path = env_path
        else:
            self.db_path = str(OutputStore().root / "tantra_jti_replay.db")
        self._lock = threading.Lock()
        self._seen: Dict[str, float] = {}
        if self.db_path:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(self.db_path, timeout=10.0) as conn:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS tantra_jti_replay "
                    "(jti TEXT PRIMARY KEY, expires_at REAL NOT NULL)"
                )

    def check_and_record(self, jti: str) -> None:
        now = time.time()
        expires_at = now + self.ttl_seconds
        with self._lock:
            expired = [k for k, exp in self._seen.items() if exp <= now]
            for k in expired:
                del self._seen[k]

            if jti in self._seen:
                raise HTTPException(status_code=401, detail="Unauthorized: Token replay detected (jti)")

            if self.db_path:
                try:
                    with sqlite3.connect(self.db_path, timeout=10.0, isolation_level=None) as conn:
                        conn.execute("BEGIN IMMEDIATE")
                        conn.execute("DELETE FROM tantra_jti_replay WHERE expires_at <= ?", (now,))
                        conn.execute(
                            "INSERT INTO tantra_jti_replay (jti, expires_at) VALUES (?, ?)",
                            (jti, expires_at),
                        )
                        conn.execute("COMMIT")
                except sqlite3.IntegrityError:
                    raise HTTPException(status_code=401, detail="Unauthorized: Token replay detected (jti)")

            self._seen[jti] = expires_at


# ---------------------------------------------------------------------------
# Sarathi JWKS Fetcher & Token Verifier
# ---------------------------------------------------------------------------

class SarathiTokenVerifier:
    """Validates TANTRA Sarathi JWTs (EdDSA & RS256) against JWKS."""

    def __init__(self, replay_guard: Optional[JtiReplayGuard] = None) -> None:
        self.replay_guard = replay_guard or JtiReplayGuard()
        self._jwks_cache: Optional[List[Dict[str, Any]]] = None
        self._jwks_expiry: float = 0.0
        self._lock = threading.Lock()

    @staticmethod
    def _sarathi_jwks_url() -> str:
        explicit = os.getenv("SARATHI_JWKS_URL", "").strip()
        if explicit:
            return explicit
        base = os.getenv("SARATHI_URL", "http://localhost:3001").rstrip("/")
        return f"{base}/.well-known/jwks.json"

    def _get_jwks(self) -> List[Dict[str, Any]]:
        inline_json = os.getenv("TANTRA_SARATHI_JWKS_JSON", "").strip()
        if inline_json:
            parsed = json.loads(inline_json)
            keys = parsed.get("keys") if isinstance(parsed, dict) else parsed
            if not keys:
                raise HTTPException(status_code=503, detail="Sarathi JWKS empty")
            return keys

        now = time.time()
        ttl = int(os.getenv("TANTRA_JWKS_CACHE_TTL_SEC", "300"))
        with self._lock:
            if self._jwks_cache and now < self._jwks_expiry:
                return self._jwks_cache

        url = self._sarathi_jwks_url()
        try:
            req = urllib.request.Request(url, headers={"Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            keys = data.get("keys") or []
            if not keys:
                raise ValueError("Empty JWKS keyset")
            with self._lock:
                self._jwks_cache = keys
                self._jwks_expiry = now + ttl
            return keys
        except (urllib.error.URLError, ValueError, json.JSONDecodeError, OSError) as exc:
            with self._lock:
                if self._jwks_cache:
                    return self._jwks_cache
            raise HTTPException(
                status_code=503,
                detail=f"Sarathi JWKS authority unavailable: {type(exc).__name__}",
            )

    @staticmethod
    def _resolve_jwk(keys: List[Dict[str, Any]], kid: Optional[str]) -> Dict[str, Any]:
        if not kid:
            return keys[0]
        for k in keys:
            if k.get("kid") == kid:
                return k
        raise HTTPException(status_code=401, detail=f"Unauthorized: Unknown kid '{kid}'")

    def verify(self, token: str) -> Dict[str, Any]:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise HTTPException(status_code=401, detail="Unauthorized: Invalid JWT header")

        alg = header.get("alg")
        if alg not in {"EdDSA", "RS256"}:
            raise HTTPException(status_code=401, detail=f"Unauthorized: Unsupported algorithm '{alg}'")

        keys = self._get_jwks()
        jwk = self._resolve_jwk(keys, header.get("kid"))

        try:
            if alg == "EdDSA":
                key_obj = jwt.algorithms.OKPAlgorithm.from_jwk(json.dumps(jwk))
            else:
                key_obj = jwt.algorithms.RSAAlgorithm.from_jwk(json.dumps(jwk))

            expected_issuer = os.getenv("TANTRA_JWT_ISSUER", "tantra-sarathi")
            expected_audience = os.getenv("TANTRA_JWT_AUDIENCE", "tantra-bridge")
            claims = jwt.decode(
                token,
                key_obj,
                algorithms=[alg],
                issuer=expected_issuer,
                audience=expected_audience,
                leeway=300,
                options={"require": ["exp", "iat", "iss", "aud", "jti"]},
            )
        except jwt.PyJWTError as exc:
            raise HTTPException(status_code=401, detail=f"Unauthorized: Invalid Sarathi token ({type(exc).__name__})")

        now = int(time.time())
        iat = claims.get("iat")
        if isinstance(iat, (int, float)) and iat > now + 300:
            raise HTTPException(status_code=401, detail="Unauthorized: Token issued in the future")

        if not claims.get("trace_id") or not claims.get("execution_id"):
            raise HTTPException(status_code=401, detail="Unauthorized: Missing trace_id or execution_id claim")

        actor = claims.get("actor") or claims.get("sub")
        allowed_actors = {"tantra-execution", "tantra-bridge", "tantra-sdk"}
        if actor not in allowed_actors:
            raise HTTPException(status_code=403, detail=f"Forbidden: Untrusted Sarathi actor '{actor}'")

        self.replay_guard.check_and_record(str(claims["jti"]))
        return claims


# ---------------------------------------------------------------------------
# MASTERDB-Compatible Capability Catalog
# ---------------------------------------------------------------------------

CAPABILITY_CATALOG: Dict[str, Dict[str, Any]] = {
    "cap-samachar-intelligence-query": {
        "capability_id": "cap-samachar-intelligence-query",
        "capability_name": "Samachar Public Intelligence Query",
        "description": "Query public Samachar intelligence records and signals with server-enforced Guptachar stripping.",
        "dataset_id": "ds-samachar-public-intelligence",
        "source_id": "src-samachar-backend",
        "purpose": "public_intelligence_query",
        "capability_version": "1.0.0",
        "contract_version": "1.0.0",
        "domain": "intelligence",
        "schema_version": "v1.0",
        "status": "ACTIVE",
        "interface": "REST/TANTRA",
        "boundary": "samachar",
        "quantum_eligible": False,
        "requires_guptachar_clearance": False,
        "required_purpose": "public_intelligence_query",
        "supported_access_methods": ["QUERY", "RETRIEVE"],
        "authorization_requirements": {
            "required_roles": ["ecosystem-reader"],
            "allowed_consumers": ["*"],
        },
        "inputs": [{"name": "query_params", "type": "object", "required": False}],
        "outputs": [{"name": "results", "type": "array"}, {"name": "access_scope", "type": "string"}],
        "provenance": {"owner": "samachar", "classification": "public"},
    },
    "cap-samachar-manual-ingest": {
        "capability_id": "cap-samachar-manual-ingest",
        "capability_name": "Samachar Public Manual Intelligence Ingest",
        "description": "Process and persist public manual intelligence text via ManualIntelligenceService.",
        "dataset_id": "ds-samachar-manual-intelligence",
        "source_id": "src-samachar-backend",
        "purpose": "public_intelligence_ingest",
        "capability_version": "1.0.0",
        "contract_version": "1.0.0",
        "domain": "intelligence",
        "schema_version": "v1.0",
        "status": "ACTIVE",
        "interface": "REST/TANTRA",
        "boundary": "samachar",
        "quantum_eligible": False,
        "requires_guptachar_clearance": False,
        "required_purpose": "public_intelligence_ingest",
        "supported_access_methods": ["EXECUTE", "RETRIEVE"],
        "authorization_requirements": {
            "required_roles": ["ecosystem-reader"],
            "allowed_consumers": ["*"],
        },
        "inputs": [{"name": "text", "type": "string", "required": True}],
        "outputs": [{"name": "samachar_trace_id", "type": "string"}, {"name": "output_reference", "type": "string"}],
        "provenance": {"owner": "samachar", "classification": "public"},
    },
    "cap-samachar-quantum-bridge": {
        "capability_id": "cap-samachar-quantum-bridge",
        "capability_name": "Samachar Optional Quantum Bridge",
        "description": "Eligibility-gated classical-first Quantum Bridge orchestration (QCG optional; Guptachar records blocked).",
        "dataset_id": "ds-samachar-quantum-bridge",
        "source_id": "src-samachar-backend",
        "purpose": "quantum_bridge_analysis",
        "capability_version": "1.0.0",
        "contract_version": "1.0.0",
        "domain": "quantum_intelligence",
        "schema_version": "v1.0",
        "status": "ACTIVE",
        "interface": "REST/TANTRA",
        "boundary": "samachar",
        "quantum_eligible": True,
        "requires_guptachar_clearance": False,
        "required_purpose": "quantum_bridge_analysis",
        "supported_access_methods": ["EXECUTE", "RETRIEVE"],
        "authorization_requirements": {
            "required_roles": ["ecosystem-reader"],
            "allowed_consumers": ["*"],
        },
        "inputs": [
            {"name": "workload_type", "type": "string", "required": True},
            {"name": "allow_quantum", "type": "boolean", "required": False},
        ],
        "outputs": [{"name": "bridge_status", "type": "string"}, {"name": "samachar_trace_id", "type": "string"}],
        "provenance": {"owner": "samachar", "classification": "public"},
    },
    "cap-guptachar-ingest": {
        "capability_id": "cap-guptachar-ingest",
        "capability_name": "Guptachar Restricted Intelligence Ingest",
        "description": "Restricted Guptachar intelligence intake. Requires explicit Guptachar RS256 clearance; returns metadata only.",
        "dataset_id": "ds-guptachar-restricted",
        "source_id": "src-guptachar-boundary",
        "purpose": "restricted_intelligence_ingest",
        "capability_version": "1.0.0",
        "contract_version": "1.0.0",
        "domain": "restricted_intelligence",
        "schema_version": "v1.0",
        "status": "ACTIVE",
        "interface": "REST/TANTRA",
        "boundary": "guptachar",
        "quantum_eligible": False,
        "requires_guptachar_clearance": True,
        "required_permission": "guptachar:ingest",
        "required_purpose": "restricted_intelligence_ingest",
        "supported_access_methods": ["EXECUTE"],
        "authorization_requirements": {
            "required_roles": ["guptachar"],
            "required_permissions": ["guptachar:ingest"],
            "allowed_consumers": ["authorized-guptachar-principals"],
        },
        "inputs": [{"name": "text", "type": "string", "required": True}],
        "outputs": [{"name": "samachar_trace_id", "type": "string"}, {"name": "redacted", "type": "boolean"}],
        "provenance": {"owner": "guptachar", "classification": "restricted"},
    },
    "cap-guptachar-query": {
        "capability_id": "cap-guptachar-query",
        "capability_name": "Guptachar Restricted Intelligence Query",
        "description": "Restricted Guptachar query. Requires explicit Guptachar RS256 clearance; returns redacted metadata only to TANTRA.",
        "dataset_id": "ds-guptachar-restricted",
        "source_id": "src-guptachar-boundary",
        "purpose": "restricted_intelligence_query",
        "capability_version": "1.0.0",
        "contract_version": "1.0.0",
        "domain": "restricted_intelligence",
        "schema_version": "v1.0",
        "status": "ACTIVE",
        "interface": "REST/TANTRA",
        "boundary": "guptachar",
        "quantum_eligible": False,
        "requires_guptachar_clearance": True,
        "required_permission": "guptachar:query",
        "required_purpose": "restricted_intelligence_query",
        "supported_access_methods": ["QUERY"],
        "authorization_requirements": {
            "required_roles": ["guptachar"],
            "required_permissions": ["guptachar:query"],
            "allowed_consumers": ["authorized-guptachar-principals"],
        },
        "inputs": [{"name": "query_params", "type": "object", "required": False}],
        "outputs": [{"name": "result_count", "type": "integer"}, {"name": "redacted", "type": "boolean"}],
        "provenance": {"owner": "guptachar", "classification": "restricted"},
    },
    "cap-guptachar-retrieve": {
        "capability_id": "cap-guptachar-retrieve",
        "capability_name": "Guptachar Restricted Record Retrieval",
        "description": "Verify and audit restricted Guptachar trace reference. Requires explicit Guptachar RS256 clearance.",
        "dataset_id": "ds-guptachar-restricted",
        "source_id": "src-guptachar-boundary",
        "purpose": "restricted_intelligence_retrieve",
        "capability_version": "1.0.0",
        "contract_version": "1.0.0",
        "domain": "restricted_intelligence",
        "schema_version": "v1.0",
        "status": "ACTIVE",
        "interface": "REST/TANTRA",
        "boundary": "guptachar",
        "quantum_eligible": False,
        "requires_guptachar_clearance": True,
        "required_permission": "guptachar:retrieve",
        "required_purpose": "restricted_intelligence_retrieve",
        "supported_access_methods": ["RETRIEVE"],
        "authorization_requirements": {
            "required_roles": ["guptachar"],
            "required_permissions": ["guptachar:retrieve"],
            "allowed_consumers": ["authorized-guptachar-principals"],
        },
        "inputs": [{"name": "target_trace_id", "type": "string", "required": True}],
        "outputs": [{"name": "samachar_trace_id", "type": "string"}, {"name": "redacted", "type": "boolean"}],
        "provenance": {"owner": "guptachar", "classification": "restricted"},
    },
}


# ---------------------------------------------------------------------------
# Request / Response Models & Continuity Helpers
# ---------------------------------------------------------------------------

class TantraExecuteRequest(BaseModel):
    workload: Any
    trace_id: str = Field(..., min_length=1)
    execution_id: str = Field(..., min_length=1)
    cet_hash: Optional[str] = None
    bridge_signature: Optional[str] = None


def _extract_bearer(raw: Optional[str]) -> Optional[str]:
    if not raw or not isinstance(raw, str):
        return None
    stripped = raw.strip()
    if stripped.lower().startswith("bearer "):
        return stripped[7:].strip()
    return stripped


def _enforce_continuity(req: TantraExecuteRequest, request: Request, claims: Dict[str, Any]) -> Optional[str]:
    token_trace = claims["trace_id"]
    token_exec = claims["execution_id"]
    token_cet = claims.get("cet_hash")

    if req.trace_id != token_trace or req.execution_id != token_exec:
        raise HTTPException(status_code=400, detail="ID mutation forbidden")

    hdr_trace = request.headers.get("x-sarathi-trace-id")
    hdr_exec = request.headers.get("x-sarathi-execution-id")
    hdr_cet = request.headers.get("x-sarathi-cet-hash")

    if hdr_trace and hdr_trace != token_trace:
        raise HTTPException(status_code=400, detail="X-Sarathi-Trace-Id header mismatch")
    if hdr_exec and hdr_exec != token_exec:
        raise HTTPException(status_code=400, detail="X-Sarathi-Execution-Id header mismatch")

    expected_cet = hashlib.sha256(f"{token_trace}:{token_exec}".encode("utf-8")).hexdigest()
    if token_cet:
        if token_cet != expected_cet:
            raise HTTPException(status_code=400, detail="cet_hash integrity mismatch")
        if req.cet_hash is not None and req.cet_hash != token_cet:
            raise HTTPException(status_code=400, detail="cet_hash mismatch: body does not match token")
        if hdr_cet is not None and hdr_cet != token_cet:
            raise HTTPException(status_code=400, detail="X-Sarathi-Cet-Hash header mismatch")
    return token_cet or req.cet_hash or expected_cet


def _authorize_guptachar_clearance(
    request: Request,
    required_permission: str,
    tantra_trace_id: str,
    capability_id: str,
) -> Dict[str, Any]:
    raw_header = request.headers.get("x-guptachar-authorization")
    token = _extract_bearer(raw_header)
    if not token:
        append_guptachar_audit_event(
            actor="tantra-bridge-unauthenticated-guptachar",
            role="none",
            action=f"tantra:{capability_id}",
            outcome="DENIED_401",
            trace_id=tantra_trace_id,
            request_id=getattr(request.state, "request_id", ""),
            detail="Missing X-Guptachar-Authorization header",
        )
        raise HTTPException(status_code=401, detail="Guptachar clearance token required")

    claims = _verify_issuer_token(token)
    if claims is None:
        append_guptachar_audit_event(
            actor="invalid-guptachar-token",
            role="none",
            action=f"tantra:{capability_id}",
            outcome="DENIED_401",
            trace_id=tantra_trace_id,
            request_id=getattr(request.state, "request_id", ""),
            detail="Invalid or expired Guptachar RS256 token",
        )
        raise HTTPException(status_code=401, detail="Invalid Guptachar clearance token")

    if required_permission not in claims.get("permissions", []):
        append_guptachar_audit_event(
            actor=claims["sub"],
            role=claims.get("role", "none"),
            action=f"tantra:{capability_id}",
            outcome="DENIED_403",
            trace_id=tantra_trace_id,
            request_id=getattr(request.state, "request_id", ""),
            detail=f"Missing permission {required_permission}",
        )
        raise HTTPException(status_code=403, detail="Insufficient Guptachar permission")

    require_guptachar_tenant(claims)
    return claims


# ---------------------------------------------------------------------------
# Router Factory
# ---------------------------------------------------------------------------

def create_tantra_router(manual_service_cls: Any, verifier: Optional[SarathiTokenVerifier] = None) -> APIRouter:
    router = APIRouter(prefix="/api/v1/tantra", tags=["TANTRA Execution Participant"])
    token_verifier = verifier or SarathiTokenVerifier()

    @router.get("/health")
    async def tantra_participant_health():
        return {
            "service": "samachar-tantra-participant",
            "status": "healthy",
            "capabilities_count": len(CAPABILITY_CATALOG),
            "sarathi_jwks_url": token_verifier._sarathi_jwks_url(),
            "guptachar_isolation": "enforced",
        }

    @router.get("/capabilities")
    async def list_tantra_capabilities(
        request: Request,
        domain: Optional[str] = Query(default=None),
        boundary: Optional[str] = Query(default=None),
        include_restricted: bool = Query(default=False),
    ):
        caps = [c for c in CAPABILITY_CATALOG.values() if c["boundary"] == "samachar"]
        wants_restricted = include_restricted or boundary == "guptachar"
        if wants_restricted:
            raw_gup = request.headers.get("x-guptachar-authorization")
            gup_tok = _extract_bearer(raw_gup)
            gup_claims = _verify_issuer_token(gup_tok) if gup_tok else None
            if gup_claims is None:
                raise HTTPException(status_code=403, detail="Guptachar clearance required to discover restricted capabilities")
            caps = list(CAPABILITY_CATALOG.values())

        if domain:
            caps = [c for c in caps if c["domain"] == domain]
        if boundary:
            caps = [c for c in caps if c["boundary"] == boundary]
        return {"capabilities": caps, "total": len(caps)}

    @router.get("/capabilities/{capability_id}/contract")
    async def get_tantra_capability_contract(capability_id: str, request: Request):
        cap = CAPABILITY_CATALOG.get(capability_id)
        if not cap:
            raise HTTPException(status_code=404, detail=f"Capability '{capability_id}' not found")
        if cap["boundary"] == "guptachar":
            _authorize_guptachar_clearance(
                request=request,
                required_permission=cap["required_permission"],
                tantra_trace_id="",
                capability_id=f"contract:{capability_id}",
            )
        return {
            **cap,
            "licensing_metadata": {
                "software_licence": "BHIV-INTERNAL",
                "dataset_licence": "GOVERNED",
                "source_licence": "VERIFIED",
            },
            "access_endpoint": "/api/v1/tantra/execute",
            "provenance_reference": cap["provenance"],
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }

    @router.post("/execute")
    async def execute_tantra_workload(req: TantraExecuteRequest, request: Request):
        raw_sig = req.bridge_signature or request.headers.get("authorization")
        token = _extract_bearer(raw_sig)
        if not token:
            raise HTTPException(status_code=401, detail="Unauthorized: Missing bridge signature")

        claims = token_verifier.verify(token)
        cet_hash = _enforce_continuity(req, request, claims)

        workload = req.workload
        if isinstance(workload, str):
            capability_id = workload if workload in CAPABILITY_CATALOG else None
            params: Dict[str, Any] = {}
        elif isinstance(workload, dict):
            capability_id = workload.get("capability_id")
            params = workload.get("query_params") if isinstance(workload.get("query_params"), dict) else workload
        else:
            raise HTTPException(status_code=400, detail="Invalid workload payload")

        if not capability_id or capability_id not in CAPABILITY_CATALOG:
            raise HTTPException(status_code=400, detail=f"Unsupported or unknown capability_id: {capability_id}")

        cap = CAPABILITY_CATALOG[capability_id]
        trace_id = req.trace_id
        execution_id = req.execution_id

        # ---- Public Samachar Capabilities ----
        if capability_id == "cap-samachar-intelligence-query":
            registry = str(params.get("registry") or "demo")
            query = {
                k: v
                for k, v in params.items()
                if k in {"geo", "event_type", "truth_level", "time_from", "time_to", "conflict_flag"} and v is not None
            }
            resp = project_public_query_response(query=query, registry=registry)
            resp["access_scope"] = "public_samachar_only"
            return {
                "workload": workload,
                "capability_id": capability_id,
                "boundary": "samachar",
                "trace_id": trace_id,
                "execution_id": execution_id,
                "cet_hash": cet_hash,
                "samachar_trace_id": f"SAM-TNT-{trace_id[:8]}",
                "status": "completed",
                "output": resp,
            }

        if capability_id == "cap-samachar-manual-ingest":
            text = str(params.get("text") or "").strip()
            if not text:
                raise HTTPException(status_code=422, detail="text is required for cap-samachar-manual-ingest")
            source_name = str(params.get("source_name") or "tantra_manual_ingest")
            canonical = manual_service_cls().process(
                content=text,
                source=source_name,
                access_scope=("samachar", "tantra", str(claims.get("actor", "tantra-execution"))),
            )
            samachar_trace_id = f"SAM-TNT-{uuid.uuid4().hex[:12]}"
            canonical["trace_id"] = samachar_trace_id
            canonical["parent_trace_id"] = trace_id
            canonical["tantra_execution_id"] = execution_id
            canonical["classification"] = {
                "route": "samachar",
                "sensitivity_level": "public",
                "is_sensitive": False,
                "truth_level": int(params.get("truth_level", 2)),
            }
            input_fp = canonical.get("provenance", {}).get("input_fingerprint") or (
                f"sha256:{hashlib.sha256(text.encode('utf-8')).hexdigest()}"
            )
            manifest = OutputStore().write_result(
                canonical_intelligence=canonical,
                execution_id=execution_id,
                input_fingerprint=input_fp,
            )
            return {
                "workload": workload,
                "capability_id": capability_id,
                "boundary": "samachar",
                "trace_id": trace_id,
                "execution_id": execution_id,
                "cet_hash": cet_hash,
                "samachar_trace_id": samachar_trace_id,
                "output_reference": manifest["output_reference"],
                "output_sha256": manifest["output_sha256"],
                "status": "completed",
                "output": canonical,
            }

        if capability_id == "cap-samachar-quantum-bridge":
            qb_payload = dict(params.get("quantum_request") if isinstance(params.get("quantum_request"), dict) else params)
            allow_quantum = params.get("allow_quantum", qb_payload.get("allow_quantum", True))
            if allow_quantum is not True:
                raise HTTPException(status_code=422, detail="Quantum Bridge capability requires allow_quantum=true")
            qb_payload.pop("allow_quantum", None)
            qb_payload.pop("capability_id", None)
            qb_payload.pop("purpose", None)
            qb_payload.pop("application_id", None)
            try:
                qb_req = QuantumBridgeRequest(**qb_payload)
                result = QuantumBridgeService().execute(qb_req)
            except PermissionError as exc:
                raise HTTPException(status_code=403, detail=str(exc))
            except Exception as exc:
                raise HTTPException(status_code=422, detail=f"Quantum Bridge execution failed: {exc}")

            return {
                "workload": workload,
                "capability_id": capability_id,
                "boundary": "samachar",
                "trace_id": trace_id,
                "execution_id": execution_id,
                "cet_hash": cet_hash,
                "samachar_trace_id": result.get("trace_id"),
                "qcg_trace_id": (result.get("qcg") or {}).get("qcg_trace_id"),
                "bridge_status": result.get("bridge_status"),
                "classical_first_preserved": result.get("classical_first_preserved", True),
                "status": "completed",
                "output": result,
            }

        # ---- Restricted Guptachar Capabilities (Dual-Layer Auth + Metadata-Only Return) ----
        principal = _authorize_guptachar_clearance(
            request=request,
            required_permission=cap["required_permission"],
            tantra_trace_id=trace_id,
            capability_id=capability_id,
        )
        actor = principal["sub"]
        role = principal["role"]

        if capability_id == "cap-guptachar-ingest":
            text = str(params.get("text") or "").strip()
            if not text:
                raise HTTPException(status_code=422, detail="Restricted intake text is required")
            source_name = str(params.get("source_name") or "guptachar_tantra_ingest")
            source_type = str(params.get("source_type") or "guptachar_manual")
            truth_level = int(params.get("truth_level", 1))
            geo = params.get("geo")

            canonical = manual_service_cls().process(
                content=text,
                source=source_name,
                access_scope=("guptachar", principal["tenant_id"], actor, source_type, str(truth_level), str(geo or "")),
            )
            gup_trace_id = f"GUP-{uuid.uuid4()}"
            canonical["trace_id"] = gup_trace_id
            canonical["parent_trace_id"] = trace_id
            canonical["tantra_execution_id"] = execution_id
            canonical["classification"] = {
                "route": "guptachar",
                "sensitivity_level": "restricted",
                "is_sensitive": True,
                "truth_level": truth_level,
                "geo": geo,
                "ingested_by": actor,
                "tenant_id": principal["tenant_id"],
            }
            canonical["execution_domain"] = "CLASSICAL_INTELLIGENCE"
            input_fp = canonical.get("provenance", {}).get("input_fingerprint") or (
                f"sha256:{hashlib.sha256(text.encode('utf-8')).hexdigest()}"
            )
            manifest = _restricted_store().write_result(
                canonical_intelligence=canonical,
                execution_id=execution_id,
                input_fingerprint=input_fp,
            )
            append_guptachar_audit_event(
                actor=actor,
                role=role,
                action="tantra:cap-guptachar-ingest",
                outcome="ALLOWED",
                trace_id=gup_trace_id,
                request_id=getattr(request.state, "request_id", ""),
                detail=f"tantra_trace={trace_id} tantra_exec={execution_id}",
            )
            return {
                "workload": {"capability_id": capability_id, "redacted": True},
                "capability_id": capability_id,
                "boundary": "guptachar",
                "sensitivity_level": "restricted",
                "redacted": True,
                "trace_id": trace_id,
                "execution_id": execution_id,
                "cet_hash": cet_hash,
                "samachar_trace_id": gup_trace_id,
                "output_reference": manifest["output_reference"],
                "output_sha256": manifest["output_sha256"],
                "status": "completed",
                "output": {
                    "redacted": True,
                    "reason": "Guptachar restricted content isolated from TANTRA Bucket",
                    "guptachar_trace_id": gup_trace_id,
                    "output_reference": manifest["output_reference"],
                    "output_sha256": manifest["output_sha256"],
                },
            }

        if capability_id == "cap-guptachar-query":
            registry = str(params.get("registry") or "demo")
            restricted_only = bool(params.get("restricted_only", False))
            query = {
                k: v
                for k, v in params.items()
                if k in {"geo", "event_type", "truth_level", "time_from", "time_to", "conflict_flag"} and v is not None
            }
            resp = execute_guptachar_query(
                query=query,
                registry=registry,
                restricted_only=restricted_only,
                principal=principal,
            )
            append_guptachar_audit_event(
                actor=actor,
                role=role,
                action="tantra:cap-guptachar-query",
                outcome="ALLOWED",
                trace_id=trace_id,
                request_id=getattr(request.state, "request_id", ""),
                detail=f"tantra_exec={execution_id} count={len(resp.get('results', []))}",
            )
            return {
                "workload": {"capability_id": capability_id, "redacted": True},
                "capability_id": capability_id,
                "boundary": "guptachar",
                "sensitivity_level": "restricted",
                "redacted": True,
                "trace_id": trace_id,
                "execution_id": execution_id,
                "cet_hash": cet_hash,
                "status": "completed",
                "output": {
                    "redacted": True,
                    "reason": "Guptachar restricted query results isolated from TANTRA Bucket",
                    "result_count": len(resp.get("results", [])),
                    "access_scope": "guptachar_authorized",
                },
            }

        if capability_id == "cap-guptachar-retrieve":
            target_trace_id = str(params.get("target_trace_id") or "").strip()
            if not target_trace_id or not OutputStore.TRACE_ID_PATTERN.fullmatch(target_trace_id):
                raise HTTPException(status_code=400, detail="Invalid target_trace_id")
            try:
                record, manifest = _restricted_store().read_by_trace_id(target_trace_id)
            except OutputNotFoundError:
                raise HTTPException(status_code=404, detail="Restricted intelligence record not found")
            if not _may_read_record(record, principal):
                append_guptachar_audit_event(
                    actor=actor,
                    role=role,
                    action="tantra:cap-guptachar-retrieve",
                    outcome="DENIED_403",
                    trace_id=target_trace_id,
                    request_id=getattr(request.state, "request_id", ""),
                )
                raise HTTPException(status_code=403, detail="Insufficient Guptachar record scope")
            append_guptachar_audit_event(
                actor=actor,
                role=role,
                action="tantra:cap-guptachar-retrieve",
                outcome="ALLOWED",
                trace_id=target_trace_id,
                request_id=getattr(request.state, "request_id", ""),
                detail=f"tantra_trace={trace_id} tantra_exec={execution_id}",
            )
            return {
                "workload": {"capability_id": capability_id, "redacted": True},
                "capability_id": capability_id,
                "boundary": "guptachar",
                "sensitivity_level": "restricted",
                "redacted": True,
                "trace_id": trace_id,
                "execution_id": execution_id,
                "cet_hash": cet_hash,
                "samachar_trace_id": target_trace_id,
                "output_reference": manifest["output_reference"],
                "output_sha256": manifest["output_sha256"],
                "status": "completed",
                "output": {
                    "redacted": True,
                    "guptachar_trace_id": target_trace_id,
                    "output_reference": manifest["output_reference"],
                    "output_sha256": manifest["output_sha256"],
                },
            }

        raise HTTPException(status_code=400, detail=f"Unhandled capability: {capability_id}")

    return router
