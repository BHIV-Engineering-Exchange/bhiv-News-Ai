from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator

from quantum_bridge.live_verifier import validate_counts_dict, verify_live_hardware_response


BRIDGE_SCHEMA_VERSION = "1.0.0"
CONTRACT_VERSION = "2.0.0"
DEFAULT_WORKLOAD_TYPE = "SAMACHAR_SIGNAL_RANKING"
PILOT_WORKLOAD_TYPE = "CLAIM_CONFLICT_MAXCUT"
LEGACY_MAXCUT_WORKLOAD_TYPE = "signal_correlation_maxcut"


class LifecycleState(str, Enum):
    """Canonical Samachar Quantum Bridge job lifecycle states."""

    SUBMITTED = "SUBMITTED"
    ACCEPTED = "ACCEPTED"
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    CANCELLED = "CANCELLED"


class ExecutionState(str, Enum):
    """Truthful execution outcome classification."""

    COMPLETED_SIMULATED = "COMPLETED_SIMULATED"
    COMPLETED_HARDWARE = "COMPLETED_HARDWARE"
    CLASSICAL_FALLBACK = "CLASSICAL_FALLBACK"
    CLASSICAL_ONLY = "CLASSICAL_ONLY"
    BLOCKED = "BLOCKED"


class SignalInput(BaseModel):
    """Single intelligence signal item for classical-or-quantum ranking."""

    signal_id: str = Field(..., min_length=1, max_length=128)
    label: Optional[str] = Field(default=None, max_length=256)
    weight: float = Field(..., ge=-1000.0, le=1000.0)


class SignalCorrelation(BaseModel):
    """Pairwise correlation/coupling term between two signal indices."""

    source_index: int = Field(..., ge=0, le=3)
    target_index: int = Field(..., ge=0, le=3)
    coupling: float = Field(..., ge=-10.0, le=10.0)


class QuantumBridgeRequest(BaseModel):
    """Canonical input envelope for the Samachar -> BHIV QCG Quantum Bridge."""

    workload_type: str = Field(default=DEFAULT_WORKLOAD_TYPE)
    workload_id: Optional[str] = Field(default=None, max_length=128)
    signals: Optional[List[SignalInput]] = None
    correlations: Optional[List[SignalCorrelation]] = None
    qasm_payload: Optional[str] = None
    circuit_format: str = Field(default="OPENQASM_3")
    num_qubits: Optional[int] = Field(default=None, ge=1, le=64)
    shots: int = Field(default=1024, ge=1, le=8192)
    target_backend: str = Field(default="aer_simulator", min_length=1, max_length=128)
    requires_live_hardware: bool = False
    classical_fallback_acceptable: bool = True
    source_trace_id: Optional[str] = Field(default=None, max_length=128)
    # Fail-closed public classification metadata (NEW-01 fix)
    classification: Optional[Dict[str, Any]] = None
    # Approved pilot (CLAIM_CONFLICT_MAXCUT) & legacy MaxCut compatibility fields
    claims: Optional[List[Dict[str, Any]]] = None
    registry_reference_id: Optional[str] = Field(default=None, max_length=128)
    num_nodes: Optional[int] = Field(default=None, ge=1, le=64)
    edges: Optional[List[Dict[str, Any]]] = None
    gamma: float = Field(default=0.785398)
    beta: float = Field(default=0.392699)
    seed: Optional[int] = Field(default=42)
    require_non_trivial_partition: bool = True
    anchor_constraints: Optional[Dict[int, int]] = None

    @field_validator("workload_type", "target_backend", "circuit_format")
    @classmethod
    def _strip_required_str(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank")
        return cleaned


class EligibilityResult(BaseModel):
    """Decision output of the classical-first eligibility gate."""

    eligible: bool
    reason: str
    workload_type: str
    estimated_qubits: Optional[int] = None
    has_explicit_qasm: bool = False
    stay_on_classical_path: bool = True


class TranslatedWorkload(BaseModel):
    """Deterministic OpenQASM 3.0/2.0 circuit payload and mapping metadata."""

    bridge_schema_version: str = BRIDGE_SCHEMA_VERSION
    contract_version: str = CONTRACT_VERSION
    workload_id: str
    workload_type: str
    circuit_format: str = "OPENQASM_3"
    qasm_payload: str
    num_qubits: int
    shots: int
    parameter_metadata: Dict[str, Any] = Field(default_factory=dict)


def extract_counts(qcg_payload: Dict[str, Any]) -> Optional[Dict[str, int]]:
    """
    Extract measurement counts from QCG's nested response envelope.

    Primary path:
    response.orchestrator_result.classified_result.result_payload.counts
    """
    if not isinstance(qcg_payload, dict):
        return None

    response = qcg_payload.get("response")
    if not isinstance(response, dict):
        return None

    orchestrator = response.get("orchestrator_result")
    if isinstance(orchestrator, dict):
        classified = orchestrator.get("classified_result")
        if isinstance(classified, dict):
            result_payload = classified.get("result_payload")
            if isinstance(result_payload, dict) and isinstance(result_payload.get("counts"), dict):
                return dict(result_payload["counts"])

    for fallback_key in ("counts", "measurement_counts"):
        if isinstance(response.get(fallback_key), dict):
            return dict(response[fallback_key])

    return None


def _resolve_field(primary: Any, secondary: Any = None, default: Any = None) -> Any:
    if primary is not None:
        return primary
    if secondary is not None:
        return secondary
    return default


def normalize_qcg_response(
    *,
    samachar_trace_id: str,
    execution_id: str,
    input_fingerprint: str,
    translated: TranslatedWorkload,
    qcg_payload: Dict[str, Any],
    contract_verdict: Optional[Dict[str, Any]] = None,
    certificate_payload: Optional[Dict[str, Any]] = None,
    certificate_error: Optional[str] = None,
    backends_snapshot: Optional[Dict[str, Any]] = None,
    source_trace_id: Optional[str] = None,
    classification_metadata: Optional[Dict[str, Any]] = None,
    classical_baseline: Optional[Dict[str, Any]] = None,
    decoded_result: Optional[Dict[str, Any]] = None,
    intelligence_summary: Optional[Dict[str, Any]] = None,
    lifecycle_history: Optional[List[str]] = None,
    formulation_metadata: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Normalize a validated BHIV QCG /hybrid/submit response honestly (fixes NEW-03)."""
    response = qcg_payload.get("response") if isinstance(qcg_payload.get("response"), dict) else {}
    raw_evidence = qcg_payload.get("evidence") if isinstance(qcg_payload.get("evidence"), dict) else {}
    cert = certificate_payload if isinstance(certificate_payload, dict) else {}
    cert_evidence = cert.get("evidence") if isinstance(cert.get("evidence"), dict) else {}

    classification = str(response.get("classification") or "UNKNOWN").upper()
    execution_path = str(response.get("execution_path") or qcg_payload.get("status") or "UNKNOWN").upper()
    provider_id = response.get("provider_id")
    counts = extract_counts(qcg_payload)
    counts_valid, _ = validate_counts_dict(counts)

    qcg_trace_id = _resolve_field(
        raw_evidence.get("trace_id"),
        _resolve_field(cert.get("trace_id"), qcg_payload.get("invocation_id")),
    )
    merkle_root = _resolve_field(
        cert.get("merkle_root"),
        _resolve_field(cert_evidence.get("merkle_root"), raw_evidence.get("merkle_root")),
    )
    evidence_chain_head = _resolve_field(
        cert.get("evidence_chain_head"),
        _resolve_field(cert_evidence.get("evidence_chain_head"), raw_evidence.get("evidence_chain_head")),
    )

    verdict = contract_verdict or {}
    exec_state = verdict.get("execution_state")
    is_live_qpu = False
    is_simulator = False
    live_details: Dict[str, Any] = {}

    if not exec_state:
        if classification == "QUANTUM_LIVE" and execution_path == "LIVE":
            live_ok, _, live_details = verify_live_hardware_response(response)
            if live_ok:
                exec_state = ExecutionState.COMPLETED_HARDWARE.value
                is_live_qpu = True
            else:
                exec_state = ExecutionState.BLOCKED.value
        elif classification in {"QUANTUM_SIMULATED", "QUANTUM_LOCAL"} and counts_valid:
            exec_state = ExecutionState.COMPLETED_SIMULATED.value
            is_simulator = True
        elif classification == "HYBRID" and execution_path in {"LOCAL", "SIMULATED"} and counts_valid:
            exec_state = ExecutionState.COMPLETED_SIMULATED.value
            is_simulator = True
        elif classification == "HYBRID" and execution_path == "LIVE":
            live_ok, _, live_details = verify_live_hardware_response(response)
            if live_ok:
                exec_state = ExecutionState.COMPLETED_HARDWARE.value
                is_live_qpu = True
            else:
                exec_state = ExecutionState.BLOCKED.value
        elif classification == "CLASSICAL" and execution_path == "FALLBACK":
            exec_state = ExecutionState.CLASSICAL_FALLBACK.value
        else:
            exec_state = ExecutionState.BLOCKED.value
    else:
        is_live_qpu = bool(verdict.get("is_live_hardware", exec_state == ExecutionState.COMPLETED_HARDWARE.value))
        is_simulator = bool(verdict.get("is_simulator", exec_state == ExecutionState.COMPLETED_SIMULATED.value))
        live_details = dict(verdict.get("live_details") or {})

    lifecycle_state = (
        LifecycleState.BLOCKED.value
        if exec_state == ExecutionState.BLOCKED.value
        else LifecycleState.COMPLETED.value
    )
    resolved_history = list(lifecycle_history or [
        LifecycleState.SUBMITTED.value,
        LifecycleState.ACCEPTED.value,
        LifecycleState.RUNNING.value,
        lifecycle_state,
    ])
    public_classification = classification_metadata or {
        "route": "samachar",
        "sensitivity_level": "public",
        "is_sensitive": False,
    }

    return {
        "schema_version": BRIDGE_SCHEMA_VERSION,
        "bridge_schema_version": BRIDGE_SCHEMA_VERSION,
        "contract_version": CONTRACT_VERSION,
        "trace_id": samachar_trace_id,
        "execution_id": execution_id,
        "source_trace_id": source_trace_id,
        "parent_trace_id": samachar_trace_id,
        "qcg_trace_id": qcg_trace_id,
        "trace_correlation_verified": bool(verdict.get("trace_correlation_verified", False)),
        "parent_trace_correlation": verdict.get("parent_trace_correlation", "UNVERIFIED"),
        "input_fingerprint": input_fingerprint,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "classification": public_classification,
        "bridge_status": exec_state,
        "execution_state": exec_state,
        "lifecycle_state": lifecycle_state,
        "lifecycle_history": resolved_history,
        "classical_first_preserved": True,
        "eligible": True,
        "workload_id": translated.workload_id,
        "workload_type": translated.workload_type,
        "circuit_format": translated.circuit_format,
        "num_qubits": translated.num_qubits,
        "shots": translated.shots,
        "qasm_payload": translated.qasm_payload,
        "parameter_metadata": translated.parameter_metadata,
        "formulation": formulation_metadata,
        "classical_baseline": classical_baseline,
        "decoded_result": decoded_result,
        "intelligence_summary": intelligence_summary,
        "qcg": {
            "invocation_id": qcg_payload.get("invocation_id"),
            "status": qcg_payload.get("status"),
            "trust_method": qcg_payload.get("trust_method"),
            "classification": classification,
            "execution_path": execution_path,
            "provider_id": provider_id,
            "backend_identity": live_details.get("backend_identity") or provider_id,
            "job_id": live_details.get("job_id"),
            "qcg_execution_id": live_details.get("qcg_execution_id"),
            "result_hash": live_details.get("result_hash") or response.get("result_hash"),
            "counts": counts if counts_valid else None,
            "raw_counts_preserved": counts if counts_valid else None,
            "is_simulator": is_simulator,
            "is_live_hardware": is_live_qpu,
            "physical_qpu_execution_verified": is_live_qpu,
            "frequency_is_calibrated_confidence": False,
        },
        "evidence": {
            "trace_id": qcg_trace_id,
            "parent_trace_id": raw_evidence.get("parent_trace_id"),
            "merkle_root": merkle_root,
            "evidence_chain_head": evidence_chain_head,
            "certificate_fetched": certificate_payload is not None,
            "certificate_error": certificate_error,
            "certificate_key_pinning_verified": False,
            "certificate": certificate_payload,
        },
        "backends_snapshot": backends_snapshot,
        "replay": {"status": "MISS", "input_fingerprint": input_fingerprint},
    }
