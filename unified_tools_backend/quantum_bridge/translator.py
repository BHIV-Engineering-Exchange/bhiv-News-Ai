import hashlib
import json
import math
from typing import Any, Dict, List, Optional

from quantum_bridge.eligibility import MAX_QUBITS, MIN_QUBITS, infer_qasm_qubits
from quantum_bridge.models import (
    BRIDGE_SCHEMA_VERSION,
    LEGACY_MAXCUT_WORKLOAD_TYPE,
    PILOT_WORKLOAD_TYPE,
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


def _build_maxcut_qaoa_qasm3(
    *,
    num_nodes: int,
    edges: List[Dict[str, Any]],
    gamma: float,
    beta: float,
) -> tuple[str, Dict[str, Any]]:
    if num_nodes < MIN_QUBITS or num_nodes > MAX_QUBITS:
        raise TranslationError(f"num_nodes must be between {MIN_QUBITS} and {MAX_QUBITS}, got {num_nodes}")
    if not edges:
        raise TranslationError("edges must be non-empty for MaxCut QAOA circuit")

    lines = [
        "OPENQASM 3.0;",
        'include "stdgates.inc";',
        f"qubit[{num_nodes}] q;",
        f"bit[{num_nodes}] c;",
    ]
    for idx in range(num_nodes):
        lines.append(f"h q[{idx}];")

    edge_meta = []
    for edge in edges:
        u = int(edge["u"])
        v = int(edge["v"])
        weight = float(edge.get("weight", 1.0))
        if u < 0 or v < 0 or u >= num_nodes or v >= num_nodes or u == v:
            raise TranslationError(f"Invalid edge ({u}, {v}) for {num_nodes} nodes")
        if not math.isfinite(weight) or weight <= 0.0:
            raise TranslationError("Edge weights must be finite positive numbers")
        angle = round(2.0 * float(gamma) * weight, 6)
        lines.append(f"cx q[{u}], q[{v}];")
        lines.append(f"rz({angle}) q[{v}];")
        lines.append(f"cx q[{u}], q[{v}];")
        edge_meta.append({"u": u, "v": v, "weight": weight, "angle": angle})

    mixer_angle = round(2.0 * float(beta), 6)
    for idx in range(num_nodes):
        lines.append(f"rx({mixer_angle}) q[{idx}];")

    lines.append("c = measure q;")
    return "\n".join(lines), {
        "mapping": "claim_conflict_maxcut_qaoa_p1_v1",
        "num_nodes": num_nodes,
        "edges": edge_meta,
        "gamma": float(gamma),
        "beta": float(beta),
        "mixer_angle": mixer_angle,
    }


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
    """Versioned deterministic translator for Samachar -> QCG OpenQASM 3.0 circuits."""

    @classmethod
    def translate(
        cls,
        request: QuantumBridgeRequest,
        *,
        formulated_edges: Optional[List[Dict[str, Any]]] = None,
        formulated_num_nodes: Optional[int] = None,
    ) -> TranslatedWorkload:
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

        if request.workload_type in {PILOT_WORKLOAD_TYPE, LEGACY_MAXCUT_WORKLOAD_TYPE}:
            edges = formulated_edges if formulated_edges is not None else (request.edges or [])
            num_nodes = formulated_num_nodes if formulated_num_nodes is not None else (request.num_nodes or 0)
            qasm_payload, metadata = _build_maxcut_qaoa_qasm3(
                num_nodes=num_nodes,
                edges=edges,
                gamma=request.gamma,
                beta=request.beta,
            )
            workload_id = request.workload_id or _deterministic_workload_id(
                {
                    "bridge_schema_version": BRIDGE_SCHEMA_VERSION,
                    "workload_type": request.workload_type,
                    "num_nodes": num_nodes,
                    "edges": edges,
                    "gamma": round(float(request.gamma), 6),
                    "beta": round(float(request.beta), 6),
                    "shots": request.shots,
                }
            )
            return TranslatedWorkload(
                bridge_schema_version=BRIDGE_SCHEMA_VERSION,
                workload_id=workload_id,
                workload_type=request.workload_type,
                circuit_format="OPENQASM_3",
                qasm_payload=qasm_payload,
                num_qubits=num_nodes,
                shots=request.shots,
                parameter_metadata=metadata,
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
