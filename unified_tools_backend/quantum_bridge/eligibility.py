import math
import os
import re
from typing import Optional

from quantum_bridge.models import (
    DEFAULT_WORKLOAD_TYPE,
    EligibilityResult,
    QuantumBridgeRequest,
)


SUPPORTED_WORKLOAD_TYPES = {
    DEFAULT_WORKLOAD_TYPE,
    "EXPLICIT_OPENQASM",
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


class EligibilityGate:
    """Classical-first eligibility gate for Quantum Bridge v1."""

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
                    "Supported types: SAMACHAR_SIGNAL_RANKING, EXPLICIT_OPENQASM"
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
                        f"Problem size {qubit_count} qubits is outside Quantum Bridge v1 "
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
