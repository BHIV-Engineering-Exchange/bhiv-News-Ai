import math
import os
import re
from typing import Any, Dict, Optional, Tuple

from quantum_bridge.models import (
    DEFAULT_WORKLOAD_TYPE,
    LEGACY_MAXCUT_WORKLOAD_TYPE,
    PILOT_WORKLOAD_TYPE,
    EligibilityResult,
    QuantumBridgeRequest,
)
from runtime.guptachar_boundary import is_public_retrieval_blocked
from runtime.output_store import OutputNotFoundError, OutputStore, OutputStoreError


SUPPORTED_WORKLOAD_TYPES = {
    DEFAULT_WORKLOAD_TYPE,
    "EXPLICIT_OPENQASM",
    PILOT_WORKLOAD_TYPE,
    LEGACY_MAXCUT_WORKLOAD_TYPE,
}
MIN_QUBITS = 2
MAX_QUBITS = 4

_OPENQASM3_QUBIT_RE = re.compile(r"\bqubit\s*\[\s*(\d+)\s*\]")
_OPENQASM2_QREG_RE = re.compile(r"\bqreg\s+[A-Za-z_][A-Za-z0-9_]*\s*\[\s*(\d+)\s*\]")


def is_quantum_bridge_enabled() -> bool:
    raw = (os.getenv("QCG_ENABLE_QUANTUM_BRIDGE", "true") or "true").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def infer_qasm_qubits(qasm_payload: str) -> Optional[int]:
    """Infer total declared qubits from an OpenQASM 3.0 or 2.0 circuit."""
    qasm3_matches = _OPENQASM3_QUBIT_RE.findall(qasm_payload)
    if qasm3_matches:
        return sum(int(count) for count in qasm3_matches)
    qasm2_matches = _OPENQASM2_QREG_RE.findall(qasm_payload)
    if qasm2_matches:
        return sum(int(count) for count in qasm2_matches)
    return None


def _is_explicit_public_classification(classification: Any, trace_id: str) -> bool:
    """Strictly validate public Samachar classification metadata (fail closed)."""
    if not isinstance(classification, dict):
        return False
    truth_level_valid = True
    if "truth_level" in classification:
        truth_level = classification.get("truth_level")
        truth_level_valid = (
            isinstance(truth_level, (int, float))
            and not isinstance(truth_level, bool)
            and math.isfinite(float(truth_level))
            and truth_level >= 2
        )
    explicit_public = (
        classification.get("route") == "samachar"
        and classification.get("sensitivity_level") == "public"
        and classification.get("is_sensitive") is False
        and truth_level_valid
    )
    if not explicit_public:
        return False
    return not is_public_retrieval_blocked({"classification": classification}, trace_id)


def validate_public_export_boundary(
    request: QuantumBridgeRequest,
    output_store: OutputStore,
    *,
    require_stored_source: bool = False,
) -> Tuple[bool, str, Optional[Dict[str, Any]]]:
    """
    Fail-closed Guptachar & OutputStore boundary check (fixes NEW-01).

    Rules:
    1. Any ``GUP-`` prefix on ``source_trace_id`` or ``workload_id`` is blocked.
    2. Whenever ``source_trace_id`` is supplied, it MUST exist in OutputStore,
       contain valid public ``classification`` metadata, and pass
       ``is_public_retrieval_blocked()``.
    3. Whenever ``request.classification`` is supplied, it MUST be explicitly
       public Samachar metadata (``route=samachar``, ``sensitivity_level=public``,
       ``is_sensitive=False``, and ``truth_level >= 2`` if present).
    4. At least one of a verified public ``request.classification`` OR a verified
       public stored ``source_trace_id`` is REQUIRED (missing both fails closed!).
    5. When ``require_stored_source=True`` (legacy route behavior), a verified
       public OutputStore record matching ``source_trace_id`` is mandatory.
    """
    source_trace_id = (request.source_trace_id or "").strip()
    workload_id = (request.workload_id or "").strip()

    if source_trace_id.upper().startswith("GUP-") or workload_id.upper().startswith("GUP-"):
        return False, "Restricted Guptachar records cannot be exported to Quantum Bridge", None

    if request.classification is not None:
        probe_id = source_trace_id or "SAM-PUBLIC"
        if not _is_explicit_public_classification(request.classification, probe_id):
            return (
                False,
                "Missing, invalid, or restricted classification cannot be exported to Quantum Bridge",
                None,
            )

    stored_classification: Optional[Dict[str, Any]] = None
    if source_trace_id:
        try:
            stored_record, _ = output_store.read_by_trace_id(source_trace_id)
        except (OutputNotFoundError, OutputStoreError, OSError):
            return False, "Quantum Bridge requires a verified public Samachar record", None

        if not isinstance(stored_record, dict):
            return False, "Stored source record is malformed and cannot be exported", None
        if (
            stored_record.get("boundary") == "guptachar"
            or stored_record.get("route") == "guptachar"
            or not isinstance(stored_record.get("classification"), dict)
            or is_public_retrieval_blocked(stored_record, source_trace_id)
        ):
            return False, "Restricted or unclassified record cannot be exported to Quantum Bridge", None
        stored_classification = dict(stored_record["classification"])
    elif require_stored_source:
        return False, "Quantum Bridge requires a verified public Samachar record", None

    effective_classification = (
        dict(request.classification)
        if isinstance(request.classification, dict)
        else stored_classification
    )
    if effective_classification is None:
        return (
            False,
            "Missing, invalid, or restricted classification cannot be exported to Quantum Bridge",
            None,
        )

    return True, "VERIFIED_PUBLIC", effective_classification


class EligibilityGate:
    """Classical-first eligibility gate for Quantum Bridge (2-4 qubit pilot scope)."""

    @staticmethod
    def evaluate(request: QuantumBridgeRequest) -> EligibilityResult:
        if not is_quantum_bridge_enabled():
            return EligibilityResult(
                eligible=False,
                reason="Quantum Bridge is disabled by QCG_ENABLE_QUANTUM_BRIDGE",
                workload_type=request.workload_type,
                stay_on_classical_path=True,
            )

        if request.workload_type not in SUPPORTED_WORKLOAD_TYPES:
            return EligibilityResult(
                eligible=False,
                reason=(
                    f"Unsupported workload_type '{request.workload_type}'. "
                    f"Supported types: {', '.join(sorted(SUPPORTED_WORKLOAD_TYPES))}"
                ),
                workload_type=request.workload_type,
                stay_on_classical_path=True,
            )

        has_qasm = bool(request.qasm_payload and request.qasm_payload.strip())
        if request.workload_type == "EXPLICIT_OPENQASM" and not has_qasm:
            return EligibilityResult(
                eligible=False,
                reason="EXPLICIT_OPENQASM requires a non-empty qasm_payload",
                workload_type=request.workload_type,
                has_explicit_qasm=False,
                stay_on_classical_path=True,
            )

        if has_qasm:
            inferred = infer_qasm_qubits(request.qasm_payload or "")
            qubit_count = request.num_qubits if request.num_qubits is not None else inferred
            if qubit_count is None:
                return EligibilityResult(
                    eligible=False,
                    reason="Cannot determine qubit count from explicit qasm_payload; stay on classical path",
                    workload_type=request.workload_type,
                    has_explicit_qasm=True,
                    stay_on_classical_path=True,
                )
            if qubit_count < MIN_QUBITS or qubit_count > MAX_QUBITS:
                return EligibilityResult(
                    eligible=False,
                    reason=(
                        f"Problem size {qubit_count} qubits is outside approved pilot "
                        f"bounds ({MIN_QUBITS}-{MAX_QUBITS} qubits)"
                    ),
                    workload_type=request.workload_type,
                    estimated_qubits=qubit_count,
                    has_explicit_qasm=True,
                    stay_on_classical_path=True,
                )
            return EligibilityResult(
                eligible=True,
                reason="Eligible explicit OpenQASM workload",
                workload_type=request.workload_type,
                estimated_qubits=qubit_count,
                has_explicit_qasm=True,
                stay_on_classical_path=False,
            )

        if request.workload_type in {PILOT_WORKLOAD_TYPE, LEGACY_MAXCUT_WORKLOAD_TYPE}:
            if request.claims is not None:
                n_claims = len(request.claims)
                if n_claims < MIN_QUBITS or n_claims > MAX_QUBITS:
                    return EligibilityResult(
                        eligible=False,
                        reason=(
                            f"Claim count ({n_claims}) must be between {MIN_QUBITS} and {MAX_QUBITS} "
                            f"for {request.workload_type}; staying on classical path"
                        ),
                        workload_type=request.workload_type,
                        estimated_qubits=n_claims if n_claims > 0 else None,
                        stay_on_classical_path=True,
                    )
                if not (request.registry_reference_id or "").strip():
                    return EligibilityResult(
                        eligible=False,
                        reason="registry_reference_id is required when claims are supplied",
                        workload_type=request.workload_type,
                        estimated_qubits=n_claims,
                        stay_on_classical_path=True,
                    )
                return EligibilityResult(
                    eligible=True,
                    reason=f"Eligible {n_claims}-claim {request.workload_type} pilot workload",
                    workload_type=request.workload_type,
                    estimated_qubits=n_claims,
                    stay_on_classical_path=False,
                )

            num_nodes = request.num_nodes
            edges = request.edges or []
            if num_nodes is None or num_nodes < MIN_QUBITS or num_nodes > MAX_QUBITS:
                return EligibilityResult(
                    eligible=False,
                    reason=(
                        f"num_nodes must be between {MIN_QUBITS} and {MAX_QUBITS} "
                        f"for {request.workload_type}; staying on classical path"
                    ),
                    workload_type=request.workload_type,
                    estimated_qubits=num_nodes,
                    stay_on_classical_path=True,
                )
            if not edges:
                return EligibilityResult(
                    eligible=False,
                    reason=f"Non-empty edges list is required for {request.workload_type}",
                    workload_type=request.workload_type,
                    estimated_qubits=num_nodes,
                    stay_on_classical_path=True,
                )
            for edge in edges:
                try:
                    u = int(edge["u"])
                    v = int(edge["v"])
                    w = float(edge.get("weight", 1.0))
                except (KeyError, TypeError, ValueError):
                    return EligibilityResult(
                        eligible=False,
                        reason="Malformed edge specification",
                        workload_type=request.workload_type,
                        estimated_qubits=num_nodes,
                        stay_on_classical_path=True,
                    )
                if u < 0 or v < 0 or u >= num_nodes or v >= num_nodes or u == v or not math.isfinite(w) or w <= 0:
                    return EligibilityResult(
                        eligible=False,
                        reason=f"Invalid edge ({u}, {v}, weight={w}) for num_nodes={num_nodes}",
                        workload_type=request.workload_type,
                        estimated_qubits=num_nodes,
                        stay_on_classical_path=True,
                    )
            return EligibilityResult(
                eligible=True,
                reason=f"Eligible {num_nodes}-qubit {request.workload_type} workload",
                workload_type=request.workload_type,
                estimated_qubits=num_nodes,
                stay_on_classical_path=False,
            )

        signals = request.signals or []
        count = len(signals)
        if count < MIN_QUBITS or count > MAX_QUBITS:
            return EligibilityResult(
                eligible=False,
                reason=(
                    f"Signal count ({count}) must be between {MIN_QUBITS} and {MAX_QUBITS} "
                    "for SAMACHAR_SIGNAL_RANKING; staying on classical path"
                ),
                workload_type=request.workload_type,
                estimated_qubits=count if count > 0 else None,
                stay_on_classical_path=True,
            )

        for signal in signals:
            if not math.isfinite(signal.weight):
                return EligibilityResult(
                    eligible=False,
                    reason="Signal weights must be finite numbers",
                    workload_type=request.workload_type,
                    estimated_qubits=count,
                    stay_on_classical_path=True,
                )

        for corr in request.correlations or []:
            if (
                corr.source_index >= count
                or corr.target_index >= count
                or corr.source_index == corr.target_index
                or not math.isfinite(corr.coupling)
            ):
                return EligibilityResult(
                    eligible=False,
                    reason="Correlation pair index or coupling is invalid for the given signals",
                    workload_type=request.workload_type,
                    estimated_qubits=count,
                    stay_on_classical_path=True,
                )

        return EligibilityResult(
            eligible=True,
            reason=f"Eligible {count}-qubit SAMACHAR_SIGNAL_RANKING workload",
            workload_type=request.workload_type,
            estimated_qubits=count,
            has_explicit_qasm=False,
            stay_on_classical_path=False,
        )
