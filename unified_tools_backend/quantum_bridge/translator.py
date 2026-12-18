import hashlib
import json
import math
from typing import Dict, List

from quantum_bridge.eligibility import MAX_QUBITS, MIN_QUBITS, infer_qasm_qubits
from quantum_bridge.models import (
    BRIDGE_SCHEMA_VERSION,
    QuantumBridgeRequest,
    SignalCorrelation,
    SignalInput,
    TranslatedWorkload,
)


class TranslationError(ValueError):
    """Raised when an input workload cannot be validly mapped to OpenQASM."""


def _deterministic_workload_id(payload: Dict[str, object]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]
    return f"SAM-QBG-{digest}"


def _build_signal_ranking_qasm(
    signals: List[SignalInput],
    correlations: List[SignalCorrelation],
) -> tuple[str, Dict[str, object]]:
    n = len(signals)
    if n < MIN_QUBITS or n > MAX_QUBITS:
        raise TranslationError(f"Signal count must be between {MIN_QUBITS} and {MAX_QUBITS}, got {n}")

    weights = [float(sig.weight) for sig in signals]
    max_abs = max((abs(w) for w in weights), default=1.0) or 1.0
    normalized_weights = [w / max_abs for w in weights]
    phase_angles = [round(math.pi * (0.25 + 0.75 * ((nw + 1.0) / 2.0)), 6) for nw in normalized_weights]

    lines = [
        "OPENQASM 3.0;",
        'include "stdgates.inc";',
        f"qubit[{n}] q;",
        f"bit[{n}] c;",
    ]

    for idx in range(n):
        lines.append(f"h q[{idx}];")

    for idx, theta in enumerate(phase_angles):
        lines.append(f"rz({theta}) q[{idx}];")

    coupling_meta = []
    for corr in correlations:
        if (
            corr.source_index < 0
            or corr.target_index < 0
            or corr.source_index >= n
            or corr.target_index >= n
            or corr.source_index == corr.target_index
        ):
            raise TranslationError(
                f"Invalid correlation indices ({corr.source_index}, {corr.target_index}) for {n} signals"
            )
        if not math.isfinite(corr.coupling):
            raise TranslationError("Correlation coupling must be finite")
        phi = round(float(corr.coupling) * (math.pi / 4.0), 6)
        i, j = corr.source_index, corr.target_index
        lines.append(f"cx q[{i}], q[{j}];")
        lines.append(f"rz({phi}) q[{j}];")
        lines.append(f"cx q[{i}], q[{j}];")
        coupling_meta.append({"pair": [i, j], "coupling": float(corr.coupling), "phi": phi})

    # Add nearest-neighbor entanglement when no explicit correlations were supplied
    # so the circuit always exercises multi-qubit entanglement deterministically.
    if not correlations:
        for idx in range(n - 1):
            lines.append(f"cx q[{idx}], q[{idx + 1}];")

    mixer_angle = round(math.pi / 4.0, 6)
    for idx in range(n):
        lines.append(f"rx({mixer_angle}) q[{idx}];")

    lines.append("c = measure q;")
    qasm_payload = "\n".join(lines)

    metadata = {
        "mapping": "signal_ranking_qubo_ansatz_v1",
        "signal_ids": [sig.signal_id for sig in signals],
        "weights": weights,
        "phase_angles": phase_angles,
        "couplings": coupling_meta,
        "mixer_angle": mixer_angle,
    }
    return qasm_payload, metadata


class WorkloadTranslator:
    """Versioned deterministic translator for Samachar -> QCG OpenQASM circuits."""

    @classmethod
    def translate(cls, request: QuantumBridgeRequest) -> TranslatedWorkload:
        if request.qasm_payload is not None:
            qasm = request.qasm_payload.strip()
            if not qasm:
                raise TranslationError("Explicit qasm_payload cannot be empty")
            if "OPENQASM" not in qasm:
                raise TranslationError("qasm_payload must contain an OPENQASM header")
            if "measure" not in qasm:
                raise TranslationError("qasm_payload must include a measure instruction")

            inferred = infer_qasm_qubits(qasm)
            num_qubits = request.num_qubits if request.num_qubits is not None else inferred
            if num_qubits is None or num_qubits < MIN_QUBITS or num_qubits > MAX_QUBITS:
                raise TranslationError(
                    f"Explicit OpenQASM qubit count must be between {MIN_QUBITS} and {MAX_QUBITS}"
                )

            workload_id = request.workload_id or _deterministic_workload_id(
                {
                    "bridge_schema_version": BRIDGE_SCHEMA_VERSION,
                    "workload_type": request.workload_type,
                    "qasm_payload": qasm,
                    "shots": request.shots,
                }
            )
            return TranslatedWorkload(
                bridge_schema_version=BRIDGE_SCHEMA_VERSION,
                workload_id=workload_id,
                workload_type=request.workload_type,
                circuit_format=request.circuit_format,
                qasm_payload=qasm,
                num_qubits=num_qubits,
                shots=request.shots,
                parameter_metadata={"mapping": "explicit_openqasm_v1"},
            )

        signals = request.signals or []
        correlations = request.correlations or []
        qasm_payload, metadata = _build_signal_ranking_qasm(signals, correlations)
        workload_id = request.workload_id or _deterministic_workload_id(
            {
                "bridge_schema_version": BRIDGE_SCHEMA_VERSION,
                "workload_type": request.workload_type,
                "signals": [sig.model_dump() for sig in signals],
                "correlations": [corr.model_dump() for corr in correlations],
                "shots": request.shots,
            }
        )
        return TranslatedWorkload(
            bridge_schema_version=BRIDGE_SCHEMA_VERSION,
            workload_id=workload_id,
            workload_type=request.workload_type,
            circuit_format="OPENQASM_3",
            qasm_payload=qasm_payload,
            num_qubits=len(signals),
            shots=request.shots,
            parameter_metadata=metadata,
        )
