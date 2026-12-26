"""
quantum_bridge_client.py — Thin Backward-Compatible Legacy Route Adapter (WP-01)

Delegates ALL execution to the canonical ``quantum_bridge.QuantumBridgeService``
so both ``/api/v1/quantum/bridge`` and ``/api/v1/intelligence/quantum-bridge``
share one security boundary, one QCG contract validator, one decoder, and one
OutputStore / ReplayStore persistence path.

Fixes:
- GAP-001: Eliminates competing bridge implementation.
- GAP-002: Accepts valid QUANTUM_LOCAL / QUANTUM_SIMULATED simulator runs as COMPLETED_SIMULATED.
- NEW-02: Preserves HTTP 503 BLOCKED regardless of QCG HTTP status or fallback flag.
- NEW-04: Never overwrites the original classical Samachar OutputStore record (returns fresh SAM-QBG-* trace_id).
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from quantum_bridge.formulation import solve_maxcut_baseline
from quantum_bridge.models import (
    BRIDGE_SCHEMA_VERSION,
    CONTRACT_VERSION,
    ExecutionState,
    LifecycleState,
    QuantumBridgeRequest as CanonicalQuantumBridgeRequest,
)
from quantum_bridge.qcg_client import (
    QCGClient,
    QCGHardwareBlockedError,
    QCGValidationError,
)
from quantum_bridge.service import QuantumBridgeService
from quantum_bridge.translator import TranslationError, _build_maxcut_qaoa_qasm3

SUPPORTED_WORKLOAD_TYPE = "signal_correlation_maxcut"
MIN_QUBITS = 2
MAX_QUBITS = 4
MAX_SHOTS = 4096


class EdgeSpec(BaseModel):
    u: int = Field(..., ge=0)
    v: int = Field(..., ge=0)
    weight: float = Field(default=1.0)


class QuantumBridgeRequest(BaseModel):
    """Legacy request model preserved for /api/v1/intelligence/quantum-bridge."""

    trace_id: Optional[str] = None
    schema_version: str = Field(default=BRIDGE_SCHEMA_VERSION)
    workload_type: str = Field(default=SUPPORTED_WORKLOAD_TYPE)
    num_nodes: Optional[int] = Field(default=None)
    edges: List[EdgeSpec] = Field(default_factory=list)
    gamma: float = Field(default=0.785398)
    beta: float = Field(default=0.392699)
    shots: int = Field(default=128, ge=1, le=MAX_SHOTS)
    allow_classical_fallback: bool = Field(default=True)
    require_live_hardware: bool = Field(default=False)
    target_backend: Optional[str] = None
    classification: Optional[Dict[str, Any]] = None


def translate_correlation_graph_to_qasm(
    *,
    num_nodes: int,
    edges: List[EdgeSpec],
    gamma: float,
    beta: float,
) -> str:
    """Deprecated compatibility wrapper emitting canonical OpenQASM 3.0."""
    qasm, _ = _build_maxcut_qaoa_qasm3(
        num_nodes=num_nodes,
        edges=[e.model_dump() for e in edges],
        gamma=gamma,
        beta=beta,
    )
    return qasm + "\n"


def solve_maxcut_classical(*, num_nodes: int, edges: List[EdgeSpec]) -> Dict[str, Any]:
    """Compatibility wrapper calling canonical exact brute-force MaxCut baseline."""
    res = solve_maxcut_baseline(
        num_nodes=num_nodes,
        edges=[e.model_dump() for e in edges],
        require_non_trivial_partition=False,
    )
    return {
        "best_bitstring": res["best_bitstring"],
        "optimal_bitstrings": res["optimal_bitstrings"],
        "cut_value": res["cut_value"],
        "algorithm": res["algorithm"],
    }


def _project_legacy_response(canonical: Dict[str, Any], source_trace_id: Optional[str]) -> Dict[str, Any]:
    exec_state = canonical.get("execution_state") or canonical.get("bridge_status") or ExecutionState.CLASSICAL_ONLY.value
    qcg = canonical.get("qcg") if isinstance(canonical.get("qcg"), dict) else {}
    return {
        "status": "BLOCKED" if exec_state == ExecutionState.BLOCKED.value else (
            "CLASSICAL_ONLY" if exec_state == ExecutionState.CLASSICAL_ONLY.value else "SUCCESS"
        ),
        "execution_state": exec_state,
        "lifecycle_state": canonical.get("lifecycle_state", LifecycleState.COMPLETED.value),
        "trace_id": canonical.get("trace_id"),
        "source_trace_id": source_trace_id,
        "parent_trace_id": canonical.get("parent_trace_id"),
        "qcg_trace_id": canonical.get("qcg_trace_id") or qcg.get("invocation_id"),
        "qcg_execution_id": qcg.get("qcg_execution_id"),
        "trace_correlation_verified": bool(canonical.get("trace_correlation_verified", False)),
        "parent_trace_correlation": canonical.get("parent_trace_correlation"),
        "schema_version": BRIDGE_SCHEMA_VERSION,
        "contract_version": CONTRACT_VERSION,
        "backend_identity": qcg.get("backend_identity") or qcg.get("provider_id"),
        "job_id": qcg.get("job_id"),
        "shots": canonical.get("shots"),
        "is_simulator": bool(qcg.get("is_simulator", False)),
        "is_live_hardware": bool(qcg.get("is_live_hardware", False)),
        "counts": qcg.get("counts"),
        "result_hash": qcg.get("result_hash"),
        "decoded_result": canonical.get("decoded_result"),
        "classical_result": canonical.get("classical_result") or canonical.get("classical_baseline"),
        "classical_baseline": canonical.get("classical_baseline"),
        "fallback_reason": canonical.get("fallback_reason"),
        "reason": canonical.get("reason") or canonical.get("fallback_reason"),
        "output_reference": canonical.get("output_reference"),
        "output_sha256": canonical.get("output_sha256"),
        "replay": canonical.get("replay"),
        "bucket_status": canonical.get("bucket_status"),
        "cyber_kavach_status": canonical.get("cyber_kavach_status"),
        **({"bucket_artifact_id": canonical["bucket_artifact_id"]} if "bucket_artifact_id" in canonical else {}),
        **({"bucket_hash": canonical["bucket_hash"]} if "bucket_hash" in canonical else {}),
        **({"bucket_error": canonical["bucket_error"]} if "bucket_error" in canonical else {}),
    }


def execute_quantum_bridge(
    req: QuantumBridgeRequest,
    *,
    qcg_url: Optional[str] = None,
    timeout_seconds: float = 10.0,
    http_client: Optional[httpx.Client] = None,
) -> Tuple[int, Dict[str, Any]]:
    """Thin adapter delegating legacy requests to canonical QuantumBridgeService."""
    source_trace_id = (req.trace_id or "").strip() or None

    if req.schema_version != BRIDGE_SCHEMA_VERSION:
        return 200, {
            "status": "CLASSICAL_ONLY",
            "execution_state": ExecutionState.CLASSICAL_ONLY.value,
            "lifecycle_state": LifecycleState.COMPLETED.value,
            "trace_id": source_trace_id,
            "source_trace_id": source_trace_id,
            "schema_version": BRIDGE_SCHEMA_VERSION,
            "reason": f"Unsupported bridge schema_version '{req.schema_version}'",
            "backend_identity": None,
            "is_simulator": False,
            "is_live_hardware": False,
        }

    canonical_req = CanonicalQuantumBridgeRequest(
        workload_type=req.workload_type,
        source_trace_id=source_trace_id,
        num_nodes=req.num_nodes,
        edges=[e.model_dump() for e in req.edges],
        gamma=req.gamma,
        beta=req.beta,
        shots=req.shots,
        target_backend=(req.target_backend or "aer_simulator").strip() or "aer_simulator",
        requires_live_hardware=req.require_live_hardware,
        classical_fallback_acceptable=req.allow_classical_fallback,
        classification=req.classification,
        require_non_trivial_partition=False,
    )

    resolved_base = (
        qcg_url
        or os.getenv("QCG_BASE_URL")
        or os.getenv("QCG_URL")
        or "https://qsutra.blackholeinfiverse.com"
    )
    qcg_client = QCGClient(
        base_url=resolved_base,
        timeout_seconds=timeout_seconds,
        http_client=http_client,
    )
    service = QuantumBridgeService(
        qcg_client=qcg_client,
        require_stored_source=True,
        skip_preflight=True,
    )

    try:
        canonical = service.execute(canonical_req)
        return 200, _project_legacy_response(canonical, source_trace_id)
    except PermissionError as exc:
        return 403, {
            "status": "BLOCKED",
            "execution_state": ExecutionState.BLOCKED.value,
            "lifecycle_state": LifecycleState.BLOCKED.value,
            "trace_id": source_trace_id,
            "source_trace_id": source_trace_id,
            "reason": str(exc),
            "is_simulator": False,
            "is_live_hardware": False,
        }
    except (QCGValidationError, TranslationError) as exc:
        return 422, {
            "status": "FAILED",
            "execution_state": ExecutionState.BLOCKED.value,
            "lifecycle_state": LifecycleState.FAILED.value,
            "trace_id": source_trace_id,
            "source_trace_id": source_trace_id,
            "reason": str(exc),
            "is_simulator": False,
            "is_live_hardware": False,
        }
    except QCGHardwareBlockedError as exc:
        reason = getattr(exc, "blocked_reason", str(exc))
        return 503, {
            "status": "BLOCKED",
            "execution_state": ExecutionState.BLOCKED.value,
            "lifecycle_state": LifecycleState.BLOCKED.value,
            "trace_id": source_trace_id,
            "source_trace_id": source_trace_id,
            "parent_trace_id": source_trace_id,
            "schema_version": BRIDGE_SCHEMA_VERSION,
            "reason": reason,
            "blocked_reason": reason,
            "error": reason,
            "is_simulator": False,
            "is_live_hardware": False,
        }


def create_quantum_bridge_router(dependencies: Optional[List[Any]] = None) -> APIRouter:
    router = APIRouter(tags=["Quantum Bridge"])

    @router.post("/api/v1/intelligence/quantum-bridge", dependencies=dependencies or [])
    async def run_quantum_bridge(req: QuantumBridgeRequest):
        status_code, body = execute_quantum_bridge(req)
        if status_code != 200:
            return JSONResponse(status_code=status_code, content=body)
        return body

    return router
