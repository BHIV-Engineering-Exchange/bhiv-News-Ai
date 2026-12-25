from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from quantum_bridge.formulation import solve_maxcut_baseline, solve_signal_ranking_exact
from quantum_bridge.models import (
    BRIDGE_SCHEMA_VERSION,
    CONTRACT_VERSION,
    ExecutionState,
    LEGACY_MAXCUT_WORKLOAD_TYPE,
    LifecycleState,
    PILOT_WORKLOAD_TYPE,
    QuantumBridgeRequest,
    TranslatedWorkload,
)


def _score_signals_exact(request: QuantumBridgeRequest) -> Dict[str, Any]:
    """Exact signal-ranking scorer (fixes NEW-09 by allowing empty selection)."""
    return solve_signal_ranking_exact(
        signals=request.signals or [],
        correlations=request.correlations or [],
        allow_empty=True,
    )


class ClassicalFallbackRunner:
    """
    Deterministic classical fallback for Samachar Quantum Bridge.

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
        classification_metadata: Optional[Dict[str, Any]] = None,
        classical_baseline: Optional[Dict[str, Any]] = None,
        qcg_trace_id: Optional[str] = None,
        trace_correlation_verified: bool = False,
        parent_trace_correlation: str = "NOT_APPLICABLE",
        formulation_metadata: Optional[Dict[str, Any]] = None,
        lifecycle_history: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        if classical_baseline is not None:
            classical_result = dict(classical_baseline)
        elif request.workload_type in {PILOT_WORKLOAD_TYPE, LEGACY_MAXCUT_WORKLOAD_TYPE} and request.num_nodes and request.edges:
            classical_result = solve_maxcut_baseline(
                num_nodes=request.num_nodes,
                edges=request.edges,
                require_non_trivial_partition=request.require_non_trivial_partition,
                anchor_constraints=request.anchor_constraints,
            )
        else:
            classical_result = _score_signals_exact(request)

        public_classification = classification_metadata or {
            "route": "samachar",
            "sensitivity_level": "public",
            "is_sensitive": False,
        }
        resolved_history = list(lifecycle_history or [
            LifecycleState.SUBMITTED.value,
            LifecycleState.COMPLETED.value,
        ])

        return {
            "schema_version": BRIDGE_SCHEMA_VERSION,
            "bridge_schema_version": BRIDGE_SCHEMA_VERSION,
            "contract_version": CONTRACT_VERSION,
            "trace_id": samachar_trace_id,
            "execution_id": execution_id,
            "source_trace_id": request.source_trace_id,
            "parent_trace_id": samachar_trace_id,
            "qcg_trace_id": qcg_trace_id,
            "trace_correlation_verified": trace_correlation_verified,
            "parent_trace_correlation": parent_trace_correlation,
            "input_fingerprint": input_fingerprint,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "classification": public_classification,
            "bridge_status": ExecutionState.CLASSICAL_FALLBACK.value,
            "execution_state": ExecutionState.CLASSICAL_FALLBACK.value,
            "lifecycle_state": LifecycleState.COMPLETED.value,
            "lifecycle_history": resolved_history,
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
            "formulation": formulation_metadata,
            "classical_baseline": classical_result,
            "classical_result": classical_result,
            "decoded_result": None,
            "qcg": {
                "invocation_id": qcg_trace_id,
                "status": ExecutionState.CLASSICAL_FALLBACK.value,
                "trust_method": "CLASSICAL_EXACT_SCORING",
                "classification": ExecutionState.CLASSICAL_FALLBACK.value,
                "execution_path": ExecutionState.CLASSICAL_FALLBACK.value,
                "provider_id": "samachar_classical_fallback",
                "confidence": None,
                "result_hash": None,
                "counts": None,
                "is_simulator": False,
                "is_live_hardware": False,
                "physical_qpu_execution_verified": False,
            },
            "evidence": {
                "trace_id": qcg_trace_id or samachar_trace_id,
                "merkle_root": None,
                "evidence_chain_head": None,
                "certificate_fetched": False,
                "certificate_error": reason,
                "certificate_key_pinning_verified": False,
                "certificate": None,
            },
            "replay": {
                "status": "BYPASSED_FALLBACK",
                "input_fingerprint": input_fingerprint,
            },
        }
