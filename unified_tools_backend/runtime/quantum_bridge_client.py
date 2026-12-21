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
import re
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

    # 2. Eligibility gate: unsupported workloads never reach QCG.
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

    # 3. Strict export boundary: eligible workloads require explicit public metadata
    #    and a verified public Samachar record in OutputStore.
    classification = req.classification
    truth_level_valid = True
    if isinstance(classification, dict) and "truth_level" in classification:
        truth_level = classification.get("truth_level")
        truth_level_valid = (
            isinstance(truth_level, (int, float))
            and not isinstance(truth_level, bool)
            and math.isfinite(float(truth_level))
            and truth_level >= 2
        )
    explicit_public = (
        isinstance(classification, dict)
        and classification.get("route") == "samachar"
        and classification.get("sensitivity_level") == "public"
        and classification.get("is_sensitive") is False
        and truth_level_valid
    )

    probe_record = {"classification": classification} if isinstance(classification, dict) else {}
    if (
        trace_id.upper().startswith("GUP-")
        or not explicit_public
        or is_public_retrieval_blocked(probe_record, trace_id)
    ):
        return 403, {
            "status": "BLOCKED",
            "execution_state": "BLOCKED",
            "trace_id": trace_id,
            "reason": "Missing, invalid, or restricted classification cannot be exported to Quantum Bridge",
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
        "parent_trace_id": trace_id,
        "workload": {
            "workload_id": f"qb-{trace_id}",
            "trace_id": trace_id,
            "qasm_payload": qasm_str,
        },
    }

    def classical_fallback(
        reason: str,
        qcg_trace_id=None,
        trace_correlation_verified: bool = False,
    ):
        classical = solve_maxcut_classical(
            num_nodes=req.num_nodes,
            edges=req.edges,
        )
        return 200, _record_bridge_evidence({
            "status": "SUCCESS",
            "execution_state": "CLASSICAL_FALLBACK",
            "trace_id": trace_id,
            "parent_trace_id": trace_id,
            "qcg_trace_id": qcg_trace_id,
            "trace_correlation_verified": trace_correlation_verified,
            "schema_version": BRIDGE_SCHEMA_VERSION,
            "qasm_sha256": qasm_sha256,
            "backend_identity": "samachar_classical_maxcut",
            "is_simulator": False,
            "is_live_hardware": False,
            "fallback_reason": reason,
            "classical_result": classical,
            "counts": None,
        })

    def blocked_response(
        reason: str,
        qcg_trace_id=None,
        trace_correlation_verified: bool = False,
        extra: Optional[Dict[str, Any]] = None,
    ):
        payload: Dict[str, Any] = {
            "status": "BLOCKED",
            "execution_state": "BLOCKED",
            "trace_id": trace_id,
            "parent_trace_id": trace_id,
            "qcg_trace_id": qcg_trace_id,
            "trace_correlation_verified": trace_correlation_verified,
            "schema_version": BRIDGE_SCHEMA_VERSION,
            "reason": reason,
            "is_simulator": False,
            "is_live_hardware": False,
        }
        if extra:
            payload.update(extra)
        return 503, payload

    try:
        resp = requests.post(
            f"{base_url}/hybrid/submit",
            json=submit_payload,
            timeout=timeout_seconds,
        )
    except Exception as exc:
        if req.allow_classical_fallback and not req.require_live_hardware:
            return classical_fallback(f"QCG unreachable: {exc}")
        return blocked_response(
            f"QCG unreachable and classical fallback forbidden: {exc}"
        )

    try:
        data = resp.json()
    except ValueError:
        data = None

    if not isinstance(data, dict):
        reason = (
            f"QCG outage HTTP {resp.status_code}"
            if resp.status_code >= 500
            else "QCG returned a malformed response envelope"
        )
        if req.allow_classical_fallback and not req.require_live_hardware:
            return classical_fallback(reason)
        return blocked_response(reason)

    qcg_resp = data.get("response")
    evidence = data.get("evidence")
    if not isinstance(qcg_resp, dict):
        qcg_resp = {}
    if not isinstance(evidence, dict):
        evidence = {}

    orch = qcg_resp.get("orchestrator_result", {}) if isinstance(qcg_resp.get("orchestrator_result"), dict) else {}
    clf = orch.get("classified_result", {}) if isinstance(orch.get("classified_result"), dict) else {}

    invocation_id = data.get("invocation_id")
    evidence_trace_id = evidence.get("trace_id")
    evidence_parent_trace = evidence.get("parent_trace_id")
    response_parent_trace = qcg_resp.get("parent_trace_id")

    ids_valid = (
        isinstance(invocation_id, str)
        and bool(invocation_id.strip())
        and isinstance(evidence_trace_id, str)
        and bool(evidence_trace_id.strip())
        and invocation_id == evidence_trace_id
    )
    parent_trace_valid = (
        isinstance(evidence_parent_trace, str)
        and evidence_parent_trace.strip() == trace_id
        and (
            response_parent_trace is None
            or (
                isinstance(response_parent_trace, str)
                and response_parent_trace.strip() == trace_id
            )
        )
    )

    qcg_trace_id = invocation_id if ids_valid else orch.get("trace_id")
    qcg_status = data.get("status")
    classification = qcg_resp.get("classification") or clf.get("classification")
    exec_path = qcg_resp.get("execution_path") or clf.get("execution_path")
    explicit_reason = (
        clf.get("blocked_reason")
        or data.get("error")
        or qcg_resp.get("error")
    )

    # HTTP 503 (or >=400) carrying explicit QCG BLOCKED / FAILED payload must fail closed as BLOCKED
    if resp.status_code >= 400 and (
        exec_path == "BLOCKED" or (qcg_status == "FAILED" and bool(explicit_reason))
    ):
        reason = str(explicit_reason or "QCG execution blocked")
        return blocked_response(
            reason,
            qcg_trace_id,
            parent_trace_valid,
            extra={
                "blocked_reason": reason,
                "error": reason,
                "backend_identity": qcg_resp.get("provider_id"),
            },
        )

    if (
        resp.status_code >= 400
        or qcg_status != "SUCCESS"
        or exec_path == "BLOCKED"
    ):
        reason = str(explicit_reason or "QCG reported a failed or blocked execution")
        if req.allow_classical_fallback and not req.require_live_hardware:
            return classical_fallback(reason, qcg_trace_id, parent_trace_valid)
        return blocked_response(reason, qcg_trace_id, parent_trace_valid)

    if not ids_valid:
        reason = "QCG response is missing valid matching invocation evidence IDs"
        if req.allow_classical_fallback and not req.require_live_hardware:
            return classical_fallback(reason)
        return blocked_response(reason)

    if not parent_trace_valid:
        reason = "QCG response is missing or mismatched parent_trace_id correlation"
        if req.allow_classical_fallback and not req.require_live_hardware:
            return classical_fallback(reason, qcg_trace_id, False)
        return blocked_response(reason, qcg_trace_id, False)

    if classification == "CLASSICAL" and exec_path == "FALLBACK":
        if req.allow_classical_fallback and not req.require_live_hardware:
            return classical_fallback(
                "QCG used its classical fallback",
                qcg_trace_id,
                True,
            )
        return blocked_response(
            "QCG used classical fallback but Samachar fallback is forbidden",
            qcg_trace_id,
            True,
        )

    if classification == "QUANTUM_LIVE" and exec_path == "LIVE":
        live_ok, live_reason, live_details = _validate_live_hardware_response(qcg_resp)
        if live_ok:
            return 200, _record_bridge_evidence({
                "status": "SUCCESS",
                "execution_state": "HARDWARE",
                "trace_id": trace_id,
                "parent_trace_id": trace_id,
                "qcg_trace_id": qcg_trace_id,
                "qcg_execution_id": live_details["qcg_execution_id"],
                "trace_correlation_verified": True,
                "schema_version": BRIDGE_SCHEMA_VERSION,
                "qasm_sha256": qasm_sha256,
                "backend_identity": live_details["backend_identity"],
                "job_id": live_details["job_id"],
                "is_simulator": False,
                "is_live_hardware": True,
                "shots": live_details["shots"] or req.shots,
                "counts": live_details["counts"],
                "result_hash": live_details["result_hash"],
            })
        reason = f"Unverified QUANTUM_LIVE response: {live_reason}"
    else:
        reason = (
            f"Unverified QCG execution response: "
            f"classification={classification!r}, execution_path={exec_path!r}"
        )

    if req.allow_classical_fallback and not req.require_live_hardware:
        return classical_fallback(reason, qcg_trace_id, True)

    return blocked_response(reason, qcg_trace_id, True)


_SIMULATOR_IDENTITY_RE = re.compile(
    r"(aer|simulator|emulated|mock|local|ibmsim|\bsim\b)",
    re.IGNORECASE,
)


def _validate_live_hardware_response(
    qcg_resp: Dict[str, Any],
) -> Tuple[bool, str, Dict[str, Any]]:
    """Verify hardware provenance before accepting a QUANTUM_LIVE / LIVE result."""
    orch = qcg_resp.get("orchestrator_result")
    if not isinstance(orch, dict):
        orch = {}
    clf = orch.get("classified_result")
    if not isinstance(clf, dict):
        clf = {}
    r_payload = clf.get("result_payload")
    if not isinstance(r_payload, dict):
        r_payload = {}
    provenance = orch.get("provenance")
    if not isinstance(provenance, dict):
        provenance = {}

    resp_live = qcg_resp.get("is_live_hardware")
    payload_live = r_payload.get("is_live_hardware")
    if resp_live is False or payload_live is False:
        return False, "is_live_hardware is False", {}
    if resp_live is not True and payload_live is not True:
        return False, "missing explicit is_live_hardware=True flag", {}

    job_id = qcg_resp.get("job_id") or r_payload.get("job_id")
    if not isinstance(job_id, str) or not job_id.strip():
        return False, "missing non-empty hardware job_id", {}
    job_id_clean = job_id.strip()
    if job_id_clean.lower().startswith(("aer-sim-", "ibmsim-")):
        return False, f"simulator job_id rejected: {job_id_clean}", {}

    identity_candidates = [
        qcg_resp.get("backend_device"),
        r_payload.get("backend_device"),
        qcg_resp.get("provider"),
        r_payload.get("provider"),
        qcg_resp.get("provider_id"),
        clf.get("provider_id"),
    ]
    non_empty_identities = [
        val.strip()
        for val in identity_candidates
        if isinstance(val, str) and val.strip()
    ]
    if not non_empty_identities:
        return False, "missing hardware backend identity", {}
    for ident in non_empty_identities:
        if _SIMULATOR_IDENTITY_RE.search(ident):
            return False, f"simulator/mock backend identity rejected: {ident}", {}

    counts = (
        qcg_resp.get("counts")
        if isinstance(qcg_resp.get("counts"), dict)
        else r_payload.get("counts")
    )
    if (
        not isinstance(counts, dict)
        or not counts
        or not all(
            isinstance(k, str)
            and isinstance(v, int)
            and not isinstance(v, bool)
            and v >= 0
            for k, v in counts.items()
        )
        or sum(counts.values()) <= 0
    ):
        return False, "missing or invalid measurement counts", {}

    result_hash = qcg_resp.get("result_hash") or clf.get("result_hash")
    if not isinstance(result_hash, str) or not result_hash.strip():
        return False, "missing result_hash", {}

    shots = qcg_resp.get("shots") or r_payload.get("shots") or sum(counts.values())
    return True, "", {
        "backend_identity": non_empty_identities[0],
        "job_id": job_id_clean,
        "counts": counts,
        "shots": shots,
        "result_hash": result_hash.strip(),
        "qcg_execution_id": provenance.get("execution_id"),
    }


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


def create_quantum_bridge_router(dependencies: Optional[List[Any]] = None) -> APIRouter:
    router = APIRouter(tags=["Quantum Bridge"])

    @router.post("/api/v1/intelligence/quantum-bridge", dependencies=dependencies or [])
    async def run_quantum_bridge(req: QuantumBridgeRequest):
        status_code, body = execute_quantum_bridge(req)
        if status_code != 200:
            return JSONResponse(status_code=status_code, content=body)
        return body

    return router
