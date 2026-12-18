"""
quantum_bridge_client.py — Thin, Optional Quantum Bridge v1 (Samachar -> bhiv-QCG)

Connects eligible Samachar classical correlation graphs to bhiv-QCG `POST /hybrid/submit`
without making quantum execution mandatory for ordinary Samachar intelligence.

Strict Rules:
  - Classical-first: arbitrary news/text remains CLASSICAL_ONLY.
  - Restricted Guptachar payloads are NEVER exported to QCG.
  - Simulator execution is labeled SIMULATED (never physical QPU).
  - Classical fallback executes a real MaxCut solver (never fabricates quantum counts).
"""

from __future__ import annotations

import hashlib
import math
import os
import uuid
from typing import Any, Dict, List, Optional, Tuple

import requests
from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from runtime.guptachar_boundary import is_public_retrieval_blocked
from runtime.output_store import OutputStore, OutputStoreError

BRIDGE_SCHEMA_VERSION = "1.0.0"
SUPPORTED_WORKLOAD_TYPE = "signal_correlation_maxcut"
MIN_QUBITS = 2
MAX_QUBITS = 6
MAX_SHOTS = 4096


class EdgeSpec(BaseModel):
    u: int = Field(..., ge=0)
    v: int = Field(..., ge=0)
    weight: float = Field(default=1.0)


class QuantumBridgeRequest(BaseModel):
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
    """Deterministically translate a small weighted graph into OpenQASM 2.0 (1-layer QAOA ansatz)."""
    lines = [
        "OPENQASM 2.0;",
        'include "qelib1.inc";',
        f"qreg q[{num_nodes}];",
        f"creg c[{num_nodes}];",
    ]
    for i in range(num_nodes):
        lines.append(f"h q[{i}];")
    for edge in edges:
        angle = 2.0 * float(gamma) * float(edge.weight)
        lines.append(f"cx q[{edge.u}],q[{edge.v}];")
        lines.append(f"rz({angle:.6f}) q[{edge.v}];")
        lines.append(f"cx q[{edge.u}],q[{edge.v}];")
    mixer_angle = 2.0 * float(beta)
    for i in range(num_nodes):
        lines.append(f"rx({mixer_angle:.6f}) q[{i}];")
    lines.append("measure q -> c;")
    return "\n".join(lines) + "\n"


def solve_maxcut_classical(*, num_nodes: int, edges: List[EdgeSpec]) -> Dict[str, Any]:
    """Exact classical MaxCut solver for small graphs (n <= 6) used on classical fallback."""
    best_bitstring = "0" * num_nodes
    best_cut = -math.inf
    for mask in range(1 << num_nodes):
        cut_val = 0.0
        for e in edges:
            bu = (mask >> e.u) & 1
            bv = (mask >> e.v) & 1
            if bu != bv:
                cut_val += float(e.weight)
        if cut_val > best_cut:
            best_cut = cut_val
            best_bitstring = format(mask, f"0{num_nodes}b")
    return {
        "best_bitstring": best_bitstring,
        "cut_value": round(best_cut, 6),
        "algorithm": "exact_classical_maxcut_enumeration",
    }


def _evaluate_eligibility(req: QuantumBridgeRequest) -> Tuple[bool, str]:
    if req.schema_version != BRIDGE_SCHEMA_VERSION:
        return False, f"Unsupported bridge schema_version '{req.schema_version}'"
    if req.workload_type != SUPPORTED_WORKLOAD_TYPE:
        return False, f"Workload type '{req.workload_type}' is not eligible for Quantum Bridge v1 (classical-only)"
    if req.num_nodes is None or req.num_nodes < MIN_QUBITS or req.num_nodes > MAX_QUBITS:
        return False, f"num_nodes must be between {MIN_QUBITS} and {MAX_QUBITS} for Quantum Bridge v1"
    if not req.edges:
        return False, "Non-empty edges list is required for signal_correlation_maxcut"
    for e in req.edges:
        if e.u == e.v or e.u >= req.num_nodes or e.v >= req.num_nodes:
            return False, f"Invalid edge ({e.u}, {e.v}) for num_nodes={req.num_nodes}"
        if not math.isfinite(e.weight):
            return False, "Edge weight must be finite"
    return True, "ELIGIBLE"


def execute_quantum_bridge(
    req: QuantumBridgeRequest,
    *,
    qcg_url: Optional[str] = None,
    timeout_seconds: float = 10.0,
) -> Tuple[int, Dict[str, Any]]:
    trace_id = (req.trace_id or f"SAM-QB-{uuid.uuid4().hex[:12]}").strip()

    # 1. Guptachar data boundary check: NEVER export restricted records to QCG
    if trace_id.upper().startswith("GUP-") or (
        req.classification is not None
        and is_public_retrieval_blocked({"classification": req.classification}, trace_id)
    ):
        return 403, {
            "status": "BLOCKED",
            "execution_state": "BLOCKED",
            "trace_id": trace_id,
            "reason": "Restricted Guptachar records cannot be exported to Quantum Bridge",
        }

    # 2. Eligibility gate
    eligible, reason = _evaluate_eligibility(req)
    if not eligible:
        return 200, {
            "status": "CLASSICAL_ONLY",
            "execution_state": "CLASSICAL_ONLY",
            "trace_id": trace_id,
            "schema_version": BRIDGE_SCHEMA_VERSION,
            "reason": reason,
            "backend_identity": None,
            "is_simulator": False,
            "is_live_hardware": False,
        }

    try:
        stored_record, _ = OutputStore().read_by_trace_id(trace_id)
    except (OutputStoreError, OSError):
        stored_record = None
    if is_public_retrieval_blocked(stored_record, trace_id):
        return 403, {
            "status": "BLOCKED",
            "execution_state": "BLOCKED",
            "trace_id": trace_id,
            "reason": "Quantum Bridge requires a verified public Samachar record",
        }

    assert req.num_nodes is not None
    qasm_str = translate_correlation_graph_to_qasm(
        num_nodes=req.num_nodes,
        edges=req.edges,
        gamma=req.gamma,
        beta=req.beta,
    )
    qasm_sha256 = hashlib.sha256(qasm_str.encode("utf-8")).hexdigest()

    base_url = (
        qcg_url
        or os.getenv("QCG_BASE_URL")
        or os.getenv("QCG_URL")
        or "https://qsutra.blackholeinfiverse.com"
    ).strip().rstrip("/") or "https://qsutra.blackholeinfiverse.com"
    submit_payload = {
        "workload_type": "QUANTUM",
        "problem_size": req.num_nodes,
        "shots": req.shots,
        "requires_entanglement": True,
        "requires_live_hardware": req.require_live_hardware,
        "classical_fallback_acceptable": req.allow_classical_fallback,
        "target_backend": req.target_backend,
        "workload": {
            "workload_id": f"qb-{trace_id}",
            "trace_id": trace_id,
            "qasm_payload": qasm_str,
        },
    }

    try:
        resp = requests.post(f"{base_url}/hybrid/submit", json=submit_payload, timeout=timeout_seconds)
    except Exception as exc:
        if req.allow_classical_fallback and not req.require_live_hardware:
            classical = solve_maxcut_classical(num_nodes=req.num_nodes, edges=req.edges)
            return 200, _record_bridge_evidence({
                "status": "SUCCESS",
                "execution_state": "CLASSICAL_FALLBACK",
                "trace_id": trace_id,
                "schema_version": BRIDGE_SCHEMA_VERSION,
                "qasm_sha256": qasm_sha256,
                "backend_identity": "samachar_classical_maxcut",
                "is_simulator": False,
                "is_live_hardware": False,
                "fallback_reason": f"QCG unreachable: {exc}",
                "classical_result": classical,
                "counts": None,
            })
        return 503, {
            "status": "BLOCKED",
            "execution_state": "BLOCKED",
            "trace_id": trace_id,
            "schema_version": BRIDGE_SCHEMA_VERSION,
            "reason": f"QCG unreachable and classical fallback forbidden: {exc}",
            "is_simulator": False,
            "is_live_hardware": False,
        }

    try:
        data = resp.json()
    except ValueError:
        data = None

    # Non-JSON 5xx outage triggers honest classical fallback when permitted
    if resp.status_code >= 500 and not isinstance(data, dict):
        if req.allow_classical_fallback and not req.require_live_hardware:
            classical = solve_maxcut_classical(num_nodes=req.num_nodes, edges=req.edges)
            return 200, _record_bridge_evidence({
                "status": "SUCCESS",
                "execution_state": "CLASSICAL_FALLBACK",
                "trace_id": trace_id,
                "schema_version": BRIDGE_SCHEMA_VERSION,
                "qasm_sha256": qasm_sha256,
                "backend_identity": "samachar_classical_maxcut",
                "is_simulator": False,
                "is_live_hardware": False,
                "fallback_reason": f"QCG outage HTTP {resp.status_code}",
                "classical_result": classical,
                "counts": None,
            })
        return 503, {
            "status": "BLOCKED",
            "execution_state": "BLOCKED",
            "trace_id": trace_id,
            "schema_version": BRIDGE_SCHEMA_VERSION,
            "reason": f"QCG returned HTTP {resp.status_code} and fallback is unavailable",
            "is_simulator": False,
            "is_live_hardware": False,
        }

    # Parse QCG InvocationResult
    qcg_resp = data.get("response", {}) if isinstance(data, dict) else {}
    orch = qcg_resp.get("orchestrator_result", {}) if isinstance(qcg_resp, dict) else {}
    clf = orch.get("classified_result", {}) if isinstance(orch, dict) else {}
    r_payload = clf.get("result_payload", {}) if isinstance(clf, dict) else {}
    exec_path = qcg_resp.get("execution_path") or clf.get("execution_path")
    classification = qcg_resp.get("classification") or clf.get("classification")
    explicit_reason = (
        clf.get("blocked_reason")
        or (data.get("error") if isinstance(data, dict) else None)
        or qcg_resp.get("error")
    )
    is_explicit_blocked = (
        exec_path == "BLOCKED"
        or (isinstance(data, dict) and data.get("status") == "FAILED" and bool(explicit_reason))
    )

    if is_explicit_blocked:
        reason = str(explicit_reason or "QCG execution blocked")
        return 503, {
            "status": "BLOCKED",
            "execution_state": "BLOCKED",
            "trace_id": trace_id,
            "qcg_trace_id": orch.get("trace_id"),
            "schema_version": BRIDGE_SCHEMA_VERSION,
            "blocked_reason": reason,
            "error": reason,
            "reason": reason,
            "backend_identity": qcg_resp.get("provider_id"),
            "is_simulator": False,
            "is_live_hardware": False,
        }

    if resp.status_code >= 400:
        if req.allow_classical_fallback and not req.require_live_hardware and resp.status_code >= 500:
            classical = solve_maxcut_classical(num_nodes=req.num_nodes, edges=req.edges)
            return 200, _record_bridge_evidence({
                "status": "SUCCESS",
                "execution_state": "CLASSICAL_FALLBACK",
                "trace_id": trace_id,
                "qcg_trace_id": orch.get("trace_id"),
                "schema_version": BRIDGE_SCHEMA_VERSION,
                "qasm_sha256": qasm_sha256,
                "backend_identity": "samachar_classical_maxcut",
                "is_simulator": False,
                "is_live_hardware": False,
                "fallback_reason": f"QCG HTTP {resp.status_code}",
                "classical_result": classical,
                "counts": None,
            })
        return 503 if resp.status_code >= 500 else resp.status_code, {
            "status": "BLOCKED",
            "execution_state": "BLOCKED",
            "trace_id": trace_id,
            "qcg_trace_id": orch.get("trace_id"),
            "schema_version": BRIDGE_SCHEMA_VERSION,
            "reason": str(explicit_reason or f"QCG returned HTTP {resp.status_code}"),
            "backend_identity": qcg_resp.get("provider_id"),
            "is_simulator": False,
            "is_live_hardware": False,
        }

    if exec_path == "FALLBACK":
        classical = solve_maxcut_classical(num_nodes=req.num_nodes, edges=req.edges)
        return 200, _record_bridge_evidence({
            "status": "SUCCESS",
            "execution_state": "CLASSICAL_FALLBACK",
            "trace_id": trace_id,
            "qcg_trace_id": orch.get("trace_id"),
            "schema_version": BRIDGE_SCHEMA_VERSION,
            "qasm_sha256": qasm_sha256,
            "backend_identity": qcg_resp.get("provider_id") or "samachar_classical_maxcut",
            "is_simulator": False,
            "is_live_hardware": False,
            "classical_result": classical,
            "counts": None,
        })

    is_live = classification == "QUANTUM_LIVE"
    return 200, _record_bridge_evidence({
        "status": "SUCCESS",
        "execution_state": "HARDWARE" if is_live else "SIMULATED",
        "trace_id": trace_id,
        "qcg_trace_id": orch.get("trace_id"),
        "qcg_execution_id": orch.get("provenance", {}).get("execution_id"),
        "schema_version": BRIDGE_SCHEMA_VERSION,
        "qasm_sha256": qasm_sha256,
        "backend_identity": r_payload.get("provider") or qcg_resp.get("provider_id"),
        "is_simulator": not is_live,
        "is_live_hardware": is_live,
        "shots": r_payload.get("shots", req.shots),
        "counts": r_payload.get("counts", {}),
        "result_hash": qcg_resp.get("result_hash"),
    })


def _record_bridge_evidence(result: Dict[str, Any]) -> Dict[str, Any]:
    store = OutputStore()
    payload = {
        "trace_id": result["trace_id"],
        "schema_version": BRIDGE_SCHEMA_VERSION,
        "classification": {"route": "samachar", "sensitivity_level": "public", "is_sensitive": False},
        **result,
    }
    manifest = store.write_result(
        canonical_intelligence=payload,
        execution_id=result.get("qcg_execution_id") or f"qb-exec-{result['trace_id']}",
        input_fingerprint=f"sha256:{result.get('qasm_sha256', '')}",
    )
    result["output_reference"] = manifest["output_reference"]
    result["output_sha256"] = manifest["output_sha256"]

    bucket_url = os.getenv("BUCKET_URL", "").strip()
    if bucket_url:
        try:
            from analysis.bucket_client import BucketClient

            bucket_resp = BucketClient().store_artifact(payload)
            if isinstance(bucket_resp, dict) and bucket_resp.get("artifact_id"):
                result["bucket_status"] = "PERSISTED"
                result["bucket_artifact_id"] = bucket_resp["artifact_id"]
                if bucket_resp.get("hash"):
                    result["bucket_hash"] = bucket_resp["hash"]
            else:
                result["bucket_status"] = "BUCKET_FAILED"
                result["bucket_error"] = "Bucket response missing artifact_id"
        except Exception as exc:
            result["bucket_status"] = "BUCKET_FAILED"
            result["bucket_error"] = str(exc)
    else:
        result["bucket_status"] = "LOCAL_ONLY"

    if os.getenv("CYBER_KAVACH_URL", "").strip() and os.getenv("CYBER_KAVACH_API_KEY", "").strip():
        try:
            from runtime.cyber_kavach_client import CyberKavachClient, build_canonical_security_event

            ev = build_canonical_security_event(
                trace_id=result["trace_id"],
                action="quantum_bridge_execute",
                resource_type="quantum_bridge",
                resource_id=result.get("qcg_execution_id") or result["trace_id"],
                status="SUCCESS" if result.get("status") == "SUCCESS" else "DENIED",
                severity="info" if result.get("status") == "SUCCESS" else "medium",
                classification_route="samachar",
                message=f"Quantum Bridge execution state={result.get('execution_state')}",
            )
            delivery = CyberKavachClient().emit_events([ev])
            result["cyber_kavach_status"] = delivery.get("status")
        except Exception as exc:
            result["cyber_kavach_status"] = f"FAILED: {exc}"

    return result


def create_quantum_bridge_router() -> APIRouter:
    router = APIRouter(tags=["Quantum Bridge"])

    @router.post("/api/v1/intelligence/quantum-bridge")
    async def run_quantum_bridge(req: QuantumBridgeRequest):
        status_code, body = execute_quantum_bridge(req)
        if status_code != 200:
            return JSONResponse(status_code=status_code, content=body)
        return body

    return router
