from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from quantum_bridge.models import (
    BRIDGE_SCHEMA_VERSION,
    QuantumBridgeRequest,
    TranslatedWorkload,
)


def _score_signals_exact(request: QuantumBridgeRequest) -> Dict[str, Any]:
    signals = request.signals or []
    correlations = request.correlations or []
    n = len(signals)
    if n == 0:
        return {
            "ranked_signals": [],
            "optimal_bitstring": None,
            "optimal_score": None,
            "selected_signal_ids": [],
        }

    ranked = sorted(
        (
            {
                "index": idx,
                "signal_id": sig.signal_id,
                "label": sig.label,
                "weight": float(sig.weight),
            }
            for idx, sig in enumerate(signals)
        ),
        key=lambda item: (-item["weight"], item["signal_id"]),
    )

    best_score = float("-inf")
    best_mask = 0
    for mask in range(1, 1 << n):
        score = sum(
            float(signals[idx].weight)
            for idx in range(n)
            if (mask >> idx) & 1
        )
        for corr in correlations:
            if ((mask >> corr.source_index) & 1) and ((mask >> corr.target_index) & 1):
                score += float(corr.coupling)
        if score > best_score:
            best_score = score
            best_mask = mask

    bitstring = "".join("1" if ((best_mask >> (n - 1 - idx)) & 1) else "0" for idx in range(n))
    selected_ids = [
        signals[idx].signal_id
        for idx in range(n)
        if (best_mask >> idx) & 1
    ]
    return {
        "ranked_signals": ranked,
        "optimal_bitstring": bitstring,
        "optimal_score": round(best_score, 6),
        "selected_signal_ids": selected_ids,
    }


class ClassicalFallbackRunner:
    """
    Deterministic classical fallback for Samachar Quantum Bridge v1.

    Explicitly marks output as CLASSICAL_FALLBACK and never fabricates
    quantum measurement counts.
    """

    @staticmethod
    def run(
        *,
        samachar_trace_id: str,
        execution_id: str,
        input_fingerprint: str,
        request: QuantumBridgeRequest,
        reason: str,
        translated: Optional[TranslatedWorkload] = None,
        eligible: bool = True,
    ) -> Dict[str, Any]:
        classical_result = _score_signals_exact(request)
        return {
            "schema_version": BRIDGE_SCHEMA_VERSION,
            "bridge_schema_version": BRIDGE_SCHEMA_VERSION,
            "trace_id": samachar_trace_id,
            "execution_id": execution_id,
            "source_trace_id": request.source_trace_id,
            "input_fingerprint": input_fingerprint,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "bridge_status": "CLASSICAL_FALLBACK",
            "classical_first_preserved": True,
            "eligible": eligible,
            "fallback_reason": reason,
            "workload_id": translated.workload_id if translated else request.workload_id,
            "workload_type": request.workload_type,
            "circuit_format": translated.circuit_format if translated else None,
            "num_qubits": translated.num_qubits if translated else request.num_qubits,
            "shots": translated.shots if translated else request.shots,
            "qasm_payload": translated.qasm_payload if translated else None,
            "parameter_metadata": translated.parameter_metadata if translated else {},
            "classical_result": classical_result,
            "qcg": {
                "invocation_id": None,
                "status": "CLASSICAL_FALLBACK",
                "trust_method": "CLASSICAL_EXACT_SCORING",
                "classification": "CLASSICAL_FALLBACK",
                "execution_path": "CLASSICAL_FALLBACK",
                "provider_id": "samachar_classical_fallback",
                "confidence": 1.0 if classical_result["ranked_signals"] else None,
                "result_hash": None,
                "counts": None,
                "is_simulator": False,
                "physical_qpu_execution_verified": False,
            },
            "evidence": {
                "trace_id": samachar_trace_id,
                "merkle_root": None,
                "evidence_chain_head": None,
                "certificate_fetched": False,
                "certificate_error": reason,
                "certificate": None,
            },
            "replay": {
                "status": "BYPASSED_FALLBACK",
                "input_fingerprint": input_fingerprint,
            },
        }
