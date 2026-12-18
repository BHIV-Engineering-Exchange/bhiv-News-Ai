from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator


BRIDGE_SCHEMA_VERSION = "1.0.0"
DEFAULT_WORKLOAD_TYPE = "SAMACHAR_SIGNAL_RANKING"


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
    """Input envelope for the Samachar -> BHIV QCG Quantum Bridge v1."""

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
    certificate_payload: Optional[Dict[str, Any]] = None,
    certificate_error: Optional[str] = None,
    backends_snapshot: Optional[Dict[str, Any]] = None,
    source_trace_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Normalize a BHIV QCG /hybrid/submit + certificate response for Samachar."""
    response = qcg_payload.get("response") if isinstance(qcg_payload.get("response"), dict) else {}
    raw_evidence = qcg_payload.get("evidence") if isinstance(qcg_payload.get("evidence"), dict) else {}
    cert = certificate_payload if isinstance(certificate_payload, dict) else {}
    cert_evidence = cert.get("evidence") if isinstance(cert.get("evidence"), dict) else {}

    classification = str(response.get("classification") or "UNKNOWN")
    execution_path = str(response.get("execution_path") or qcg_payload.get("status") or "UNKNOWN")
    provider_id = response.get("provider_id")
    counts = extract_counts(qcg_payload)

    qcg_trace_id = _resolve_field(
        cert.get("trace_id"),
        _resolve_field(raw_evidence.get("trace_id"), qcg_payload.get("invocation_id")),
    )
    merkle_root = _resolve_field(
        cert.get("merkle_root"),
        _resolve_field(cert_evidence.get("merkle_root"), raw_evidence.get("merkle_root")),
    )
    evidence_chain_head = _resolve_field(
        cert.get("evidence_chain_head"),
        _resolve_field(cert_evidence.get("evidence_chain_head"), raw_evidence.get("evidence_chain_head")),
    )

    is_live_qpu = classification == "QUANTUM_LIVE"
    is_simulator = classification in {"QUANTUM_SIMULATED", "QUANTUM_LOCAL"} or (
        isinstance(provider_id, str) and "aer" in provider_id.lower()
    )

    return {
        "schema_version": BRIDGE_SCHEMA_VERSION,
        "bridge_schema_version": BRIDGE_SCHEMA_VERSION,
        "trace_id": samachar_trace_id,
        "execution_id": execution_id,
        "source_trace_id": source_trace_id,
        "input_fingerprint": input_fingerprint,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "bridge_status": "QUANTUM_EXECUTED" if classification.startswith("QUANTUM") else str(qcg_payload.get("status") or "COMPLETED"),
        "classical_first_preserved": True,
        "eligible": True,
        "workload_id": translated.workload_id,
        "workload_type": translated.workload_type,
        "circuit_format": translated.circuit_format,
        "num_qubits": translated.num_qubits,
        "shots": translated.shots,
        "qasm_payload": translated.qasm_payload,
        "parameter_metadata": translated.parameter_metadata,
        "qcg": {
            "invocation_id": qcg_payload.get("invocation_id"),
            "status": qcg_payload.get("status"),
            "trust_method": qcg_payload.get("trust_method"),
            "classification": classification,
            "execution_path": execution_path,
            "provider_id": provider_id,
            "confidence": response.get("confidence"),
            "result_hash": response.get("result_hash"),
            "counts": counts,
            "is_simulator": is_simulator,
            "physical_qpu_execution_verified": is_live_qpu,
        },
        "evidence": {
            "trace_id": qcg_trace_id,
            "merkle_root": merkle_root,
            "evidence_chain_head": evidence_chain_head,
            "certificate_fetched": certificate_payload is not None,
            "certificate_error": certificate_error,
            "certificate": certificate_payload,
        },
        "backends_snapshot": backends_snapshot,
        "replay": {"status": "MISS", "input_fingerprint": input_fingerprint},
    }
