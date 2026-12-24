import hashlib
import json
import os
import uuid
from typing import Any, Dict, List, Optional, Tuple

from quantum_bridge.decoder import decode_quantum_counts
from quantum_bridge.eligibility import EligibilityGate, validate_public_export_boundary
from quantum_bridge.fallback import ClassicalFallbackRunner
from quantum_bridge.formulation import (
    FormulationError,
    build_maxcut_objective,
    build_partition_constraint,
    build_qubo_dict,
    build_variable_map_for_edges,
    formulate_claim_conflict_graph,
    interpret_conflict_partition,
    solve_maxcut_baseline,
    solve_signal_ranking_exact,
)
from quantum_bridge.models import (
    BRIDGE_SCHEMA_VERSION,
    CONTRACT_VERSION,
    ExecutionState,
    LEGACY_MAXCUT_WORKLOAD_TYPE,
    LifecycleState,
    PILOT_WORKLOAD_TYPE,
    QuantumBridgeRequest,
    normalize_qcg_response,
)
from quantum_bridge.qcg_client import (
    QCGAuthError,
    QCGClient,
    QCGContractError,
    QCGError,
    QCGHardwareBlockedError,
    QCGUnavailableError,
    QCGValidationError,
)
from quantum_bridge.translator import TranslationError, WorkloadTranslator
from runtime.output_store import OutputStore
from runtime.replay_store import ReplayStore


def _build_signal_objective(request: QuantumBridgeRequest):
    signals = request.signals or []
    correlations = request.correlations or []

    def _objective(assignment: Tuple[int, ...]) -> float:
        score = sum(float(signals[idx].weight) for idx in range(len(signals)) if assignment[idx] == 1)
        for corr in correlations:
            if assignment[corr.source_index] == 1 and assignment[corr.target_index] == 1:
                score += float(corr.coupling)
        return score

    return _objective


class QuantumBridgeService:
    """
    Canonical classical-first orchestrator connecting Samachar to BHIV QCG Gateway.

    Lifecycle:
      Guptachar/Classification Guard (NEW-01)
      -> ReplayStore dedup
      -> EligibilityGate (2-4 qubit approved pilot)
      -> Formulation + Exact Classical Baseline (WP-03)
      -> OpenQASM 3.0 Translation
      -> QCG Discovery / Validate / Submit / Certificate (WP-02)
      -> Quantum Count Decoding + Bit-Order Fix + Verification (WP-04)
      -> Atomic OutputStore (fresh SAM-QBG-* ID, NEW-04) + ReplayStore
         + optional Bucket + optional Cyber-Kavach
    """

    REPLAY_SCOPE = ("quantum_bridge", BRIDGE_SCHEMA_VERSION)

    def __init__(
        self,
        *,
        qcg_client: Optional[QCGClient] = None,
        output_store: Optional[OutputStore] = None,
        require_stored_source: bool = False,
        skip_preflight: bool = False,
    ):
        self.qcg_client = qcg_client or QCGClient()
        self.output_store = output_store or OutputStore()
        self.require_stored_source = require_stored_source
        self.skip_preflight = skip_preflight

    @staticmethod
    def compute_input_fingerprint(request: QuantumBridgeRequest) -> str:
        payload = {
            "bridge_schema_version": BRIDGE_SCHEMA_VERSION,
            "workload_type": request.workload_type,
            "source_trace_id": (request.source_trace_id or "").strip() or None,
            "signals": [s.model_dump() for s in (request.signals or [])],
            "correlations": [c.model_dump() for c in (request.correlations or [])],
            "claims": request.claims,
            "registry_reference_id": request.registry_reference_id,
            "num_nodes": request.num_nodes,
            "edges": request.edges,
            "gamma": round(float(request.gamma), 6),
            "beta": round(float(request.beta), 6),
            "seed": request.seed,
            "require_non_trivial_partition": request.require_non_trivial_partition,
            "anchor_constraints": request.anchor_constraints,
            "qasm_payload": request.qasm_payload.strip() if request.qasm_payload else None,
            "circuit_format": request.circuit_format,
            "num_qubits": request.num_qubits,
            "shots": request.shots,
            "target_backend": request.target_backend,
            "requires_live_hardware": request.requires_live_hardware,
        }
        serialized = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return "sha256:" + hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    @staticmethod
    def _emit_optional_integrations(result: Dict[str, Any]) -> Dict[str, Any]:
        bucket_url = os.getenv("BUCKET_URL", "").strip()
        if bucket_url:
            try:
                from analysis.bucket_client import BucketClient

                bucket_resp = BucketClient().store_artifact(result)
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
                from runtime.cyber_kavach_client import (
                    CyberKavachClient,
                    build_canonical_security_event,
                )

                ev = build_canonical_security_event(
                    trace_id=result["trace_id"],
                    action="quantum_bridge_execute",
                    resource_type="quantum_bridge",
                    resource_id=result.get("execution_id") or result["trace_id"],
                    status="SUCCESS" if result.get("execution_state") != ExecutionState.BLOCKED.value else "DENIED",
                    severity="info",
                    classification_route="samachar",
                    message=f"Quantum Bridge execution state={result.get('execution_state')}",
                )
                delivery = CyberKavachClient().emit_events([ev])
                result["cyber_kavach_status"] = delivery.get("status")
            except Exception as exc:
                result["cyber_kavach_status"] = f"FAILED: {exc}"

        return result

    def _persist_output(
        self,
        result: Dict[str, Any],
        *,
        execution_id: str,
        input_fingerprint: str,
        cache_in_replay: bool,
        input_type: str,
    ) -> Dict[str, Any]:
        # Always write under a fresh SAM-QBG-* trace_id so source_trace_id is never overwritten (NEW-04).
        manifest = self.output_store.write_result(
            result,
            execution_id=execution_id,
            input_fingerprint=input_fingerprint,
        )
        result["output_manifest"] = manifest
        result["output_reference"] = manifest["output_reference"]
        result["output_sha256"] = manifest["output_sha256"]
        self._emit_optional_integrations(result)

        if cache_in_replay:
            saved = ReplayStore.save(
                input_fingerprint=input_fingerprint,
                trace_id=result["trace_id"],
                input_type=input_type,
                schema_version=BRIDGE_SCHEMA_VERSION,
                result=result,
                scope=self.REPLAY_SCOPE,
            )
            if saved["trace_id"] != result["trace_id"]:
                replayed = dict(saved["result"])
                replayed["replay"] = {
                    "status": "HIT",
                    "input_fingerprint": input_fingerprint,
                    "original_trace_id": saved["trace_id"],
                }
                return replayed

        return result

    def _prepare_formulation_and_baseline(
        self,
        request: QuantumBridgeRequest,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], Optional[List[Dict[str, Any]]], Optional[int]]:
        """Build formulation metadata, variable_map, QUBO dict & exact baseline."""
        if request.workload_type in {PILOT_WORKLOAD_TYPE, LEGACY_MAXCUT_WORKLOAD_TYPE}:
            if request.claims is not None:
                formulated = formulate_claim_conflict_graph(
                    claims=request.claims,
                    registry_reference_id=request.registry_reference_id or "",
                    require_non_trivial_partition=request.require_non_trivial_partition,
                    anchor_constraints=request.anchor_constraints,
                )
                return formulated, formulated["classical_baseline"], formulated["edges"], formulated["num_nodes"]

            edges = list(request.edges or [])
            num_nodes = int(request.num_nodes or 0)
            baseline = solve_maxcut_baseline(
                num_nodes=num_nodes,
                edges=edges,
                require_non_trivial_partition=request.require_non_trivial_partition,
                anchor_constraints=request.anchor_constraints,
            )
            formulated = {
                "workload_type": request.workload_type,
                "num_nodes": num_nodes,
                "edges": edges,
                "variable_map": build_variable_map_for_edges(num_nodes),
                "qubo": build_qubo_dict(num_nodes, edges),
                "classical_baseline": baseline,
                "constraints": {
                    "require_non_trivial_partition": request.require_non_trivial_partition,
                    "anchor_constraints": dict(request.anchor_constraints or {}),
                },
            }
            return formulated, baseline, edges, num_nodes

        if request.workload_type == "SAMACHAR_SIGNAL_RANKING" and request.signals:
            baseline = solve_signal_ranking_exact(
                signals=request.signals,
                correlations=request.correlations or [],
                allow_empty=True,
            )
            variable_map = {
                idx: {
                    "signal_id": sig.signal_id,
                    "label": sig.label or sig.signal_id,
                    "weight": float(sig.weight),
                }
                for idx, sig in enumerate(request.signals)
            }
            formulated = {
                "workload_type": request.workload_type,
                "num_nodes": len(request.signals),
                "variable_map": variable_map,
                "classical_baseline": baseline,
            }
            return formulated, baseline, None, None

        return None, None, None, None

    def _decode_if_supported(
        self,
        *,
        request: QuantumBridgeRequest,
        counts: Optional[Dict[str, int]],
        formulated: Optional[Dict[str, Any]],
        baseline: Optional[Dict[str, Any]],
    ) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        if not counts or not formulated:
            return None, None

        variable_map = formulated.get("variable_map")
        if not variable_map:
            return None, None

        if request.workload_type in {PILOT_WORKLOAD_TYPE, LEGACY_MAXCUT_WORKLOAD_TYPE}:
            edges = formulated["edges"]
            num_nodes = formulated["num_nodes"]
            constraints = formulated.get("constraints") or {}
            objective_fn = build_maxcut_objective(edges)
            constraint_fn = build_partition_constraint(
                num_nodes,
                require_non_trivial_partition=bool(constraints.get("require_non_trivial_partition", True)),
                anchor_constraints=constraints.get("anchor_constraints"),
            )
            decoded = decode_quantum_counts(
                counts=counts,
                variable_map=variable_map,
                objective_fn=objective_fn,
                constraint_fn=constraint_fn,
                reverse_bitstring=True,
                classical_baseline=baseline,
                maximize=True,
            )
            summary = None
            best = decoded.get("best_sampled_feasible_solution")
            if best is not None:
                summary = interpret_conflict_partition(
                    assignment=tuple(best["assignment"]),
                    variable_map=variable_map,
                )
                summary["best_sampled_objective"] = best["objective_value"]
                summary["exact_classical_optimum"] = decoded["exact_classical_optimum"]
                summary["matches_classical_optimum"] = decoded["matches_classical_optimum"]
            return decoded, summary

        if request.workload_type == "SAMACHAR_SIGNAL_RANKING" and request.signals:
            decoded = decode_quantum_counts(
                counts=counts,
                variable_map=variable_map,
                objective_fn=_build_signal_objective(request),
                constraint_fn=None,
                reverse_bitstring=True,
                classical_baseline=baseline,
                maximize=True,
            )
            return decoded, None

        return None, None

    def execute(self, request: QuantumBridgeRequest) -> Dict[str, Any]:
        """Run full guarded lifecycle and persist raw + decoded evidence."""
        lifecycle_history: List[str] = [LifecycleState.SUBMITTED.value]
        source_trace_id = (request.source_trace_id or "").strip() or None

        # Pre-check explicit GUP- prefix on ALL workload types (fail closed immediately).
        if source_trace_id and source_trace_id.upper().startswith("GUP-"):
            raise PermissionError("Restricted Guptachar records cannot be exported to Quantum Bridge")
        if (request.workload_id or "").strip().upper().startswith("GUP-"):
            raise PermissionError("Restricted Guptachar records cannot be exported to Quantum Bridge")

        input_fingerprint = self.compute_input_fingerprint(request)
        samachar_trace_id = f"SAM-QBG-{uuid.uuid4().hex[:12]}"
        execution_id = f"EXEC-QBG-{uuid.uuid4().hex[:12].upper()}"

        # Layer 1: Classical-first Eligibility Gate (unsupported text never reaches QCG)
        eligibility = EligibilityGate.evaluate(request)
        if not eligibility.eligible:
            if (
                request.signals
                and request.classical_fallback_acceptable
                and not request.requires_live_hardware
                and request.classification is not None
            ):
                ok, reason, eff_cls = validate_public_export_boundary(
                    request,
                    self.output_store,
                    require_stored_source=self.require_stored_source,
                )
                if not ok:
                    raise PermissionError(reason)
                fallback_result = ClassicalFallbackRunner.run(
                    samachar_trace_id=samachar_trace_id,
                    execution_id=execution_id,
                    input_fingerprint=input_fingerprint,
                    request=request,
                    reason=eligibility.reason,
                    eligible=False,
                    classification_metadata=eff_cls,
                    lifecycle_history=[*lifecycle_history, LifecycleState.COMPLETED.value],
                )
                return self._persist_output(
                    fallback_result,
                    execution_id=execution_id,
                    input_fingerprint=input_fingerprint,
                    cache_in_replay=False,
                    input_type="quantum_bridge_classical_fallback",
                )
            return {
                "schema_version": BRIDGE_SCHEMA_VERSION,
                "bridge_schema_version": BRIDGE_SCHEMA_VERSION,
                "contract_version": CONTRACT_VERSION,
                "trace_id": samachar_trace_id,
                "execution_id": execution_id,
                "source_trace_id": source_trace_id,
                "parent_trace_id": samachar_trace_id,
                "input_fingerprint": input_fingerprint,
                "bridge_status": ExecutionState.CLASSICAL_ONLY.value,
                "execution_state": ExecutionState.CLASSICAL_ONLY.value,
                "lifecycle_state": LifecycleState.COMPLETED.value,
                "lifecycle_history": [*lifecycle_history, LifecycleState.COMPLETED.value],
                "classical_first_preserved": True,
                "eligible": False,
                "reason": eligibility.reason,
                "workload_type": request.workload_type,
                "is_simulator": False,
                "is_live_hardware": False,
                "qcg": {
                    "classification": "CLASSICAL",
                    "execution_path": "CLASSICAL_PRIMARY",
                    "counts": None,
                    "is_simulator": False,
                    "is_live_hardware": False,
                    "physical_qpu_execution_verified": False,
                },
            }

        # Layer 2: Fail-closed Guptachar & Public OutputStore Boundary (NEW-01 fix)
        ok, boundary_reason, effective_classification = validate_public_export_boundary(
            request,
            self.output_store,
            require_stored_source=self.require_stored_source,
        )
        if not ok:
            raise PermissionError(boundary_reason)

        # Layer 3: ReplayStore Idempotency / Duplicate Submission Check
        replay_record = ReplayStore.get(input_fingerprint, scope=self.REPLAY_SCOPE)
        if replay_record is not None:
            replayed = dict(replay_record["result"])
            replayed["replay"] = {
                "status": "HIT",
                "input_fingerprint": input_fingerprint,
                "original_trace_id": replay_record["trace_id"],
            }
            return replayed

        # Layer 4: Problem Formulation + Exact Classical Baseline (WP-03)
        try:
            formulated, baseline, formulated_edges, formulated_num_nodes = (
                self._prepare_formulation_and_baseline(request)
            )
        except FormulationError as exc:
            raise TranslationError(str(exc)) from exc

        # Layer 5: Versioned Deterministic OpenQASM 3.0 Translation
        translated = WorkloadTranslator.translate(
            request,
            formulated_edges=formulated_edges,
            formulated_num_nodes=formulated_num_nodes,
        )
        lifecycle_history.append(LifecycleState.ACCEPTED.value)

        # Layer 6: Server-to-Server QCG Gateway Execution (WP-02)
        backends_snapshot = None
        lifecycle_history.append(LifecycleState.RUNNING.value)
        try:
            if not self.skip_preflight:
                backends_snapshot = self.qcg_client.get_backends()
                if request.requires_live_hardware and not backends_snapshot.get("live_qpu_available"):
                    raise QCGHardwareBlockedError(
                        "requires_live_hardware=True cannot run: no live IBM QPU backend is reported available by QCG"
                    )

                selected_backend = request.target_backend
                if not request.requires_live_hardware and "ibm" in selected_backend.lower():
                    if not backends_snapshot.get("live_qpu_available"):
                        raise QCGHardwareBlockedError(
                            f"Requested hardware backend '{selected_backend}' is not available on QCG"
                        )

                self.qcg_client.validate_qasm(
                    translated.qasm_payload,
                    circuit_format=translated.circuit_format,
                )

            qcg_payload = self.qcg_client.submit_hybrid(
                workload_id=translated.workload_id,
                qasm_payload=translated.qasm_payload,
                problem_size=translated.num_qubits,
                shots=translated.shots,
                target_backend=request.target_backend,
                requires_live_hardware=request.requires_live_hardware,
                classical_fallback_acceptable=request.classical_fallback_acceptable,
                parent_trace_id=samachar_trace_id,
                seed=request.seed,
            )

            # Strict WP-02 validation (raises QCGHardwareBlockedError on HTTP 200/503 BLOCKED — NEW-02!)
            contract_verdict = __import__(
                "quantum_bridge.qcg_client", fromlist=["validate_qcg_response_envelope"]
            ).validate_qcg_response_envelope(
                qcg_payload,
                expected_parent_trace_id=samachar_trace_id,
                requires_live_hardware=request.requires_live_hardware,
            )

            if contract_verdict["execution_state"] == ExecutionState.CLASSICAL_FALLBACK.value:
                if not request.classical_fallback_acceptable or request.requires_live_hardware:
                    raise QCGHardwareBlockedError(
                        "QCG used classical fallback but Samachar fallback is forbidden"
                    )
                fallback_result = ClassicalFallbackRunner.run(
                    samachar_trace_id=samachar_trace_id,
                    execution_id=execution_id,
                    input_fingerprint=input_fingerprint,
                    request=request,
                    reason="QCG used its classical fallback",
                    translated=translated,
                    eligible=True,
                    classification_metadata=effective_classification,
                    classical_baseline=baseline,
                    qcg_trace_id=contract_verdict["qcg_trace_id"],
                    trace_correlation_verified=True,
                    parent_trace_correlation=contract_verdict["parent_trace_correlation"],
                    formulation_metadata=formulated,
                    lifecycle_history=[*lifecycle_history, LifecycleState.COMPLETED.value],
                )
                return self._persist_output(
                    fallback_result,
                    execution_id=execution_id,
                    input_fingerprint=input_fingerprint,
                    cache_in_replay=True,
                    input_type="quantum_bridge_classical_fallback",
                )

            qcg_trace_id = contract_verdict["qcg_trace_id"]
            certificate_payload = None
            certificate_error = None
            if not self.skip_preflight:
                try:
                    certificate_payload = self.qcg_client.get_certificate(str(qcg_trace_id))
                except QCGError as cert_exc:
                    certificate_error = str(cert_exc)

            # Layer 7: Decode Quantum Measurement Counts (WP-04)
            counts = __import__("quantum_bridge.models", fromlist=["extract_counts"]).extract_counts(qcg_payload)
            decoded_result, intelligence_summary = self._decode_if_supported(
                request=request,
                counts=counts,
                formulated=formulated,
                baseline=baseline,
            )

            # Layer 8: Normalize Truthfully + Persist Independently (NEW-03 & NEW-04)
            lifecycle_history.append(LifecycleState.COMPLETED.value)
            normalized = normalize_qcg_response(
                samachar_trace_id=samachar_trace_id,
                execution_id=execution_id,
                input_fingerprint=input_fingerprint,
                translated=translated,
                qcg_payload=qcg_payload,
                contract_verdict=contract_verdict,
                certificate_payload=certificate_payload,
                certificate_error=certificate_error,
                backends_snapshot=backends_snapshot,
                source_trace_id=source_trace_id,
                classification_metadata=effective_classification,
                classical_baseline=baseline,
                decoded_result=decoded_result,
                intelligence_summary=intelligence_summary,
                lifecycle_history=lifecycle_history,
                formulation_metadata=formulated,
            )
            return self._persist_output(
                normalized,
                execution_id=execution_id,
                input_fingerprint=input_fingerprint,
                cache_in_replay=True,
                input_type="quantum_bridge",
            )

        except (QCGValidationError, QCGHardwareBlockedError):
            raise

        except QCGAuthError as exc:
            raise QCGHardwareBlockedError(
                str(exc),
                blocked_reason=str(exc),
                details=exc.details,
            ) from exc

        except (QCGUnavailableError, QCGContractError) as exc:
            qcg_trace_id = getattr(exc, "qcg_trace_id", None)
            trace_verified = bool(getattr(exc, "trace_correlation_verified", False))
            if request.requires_live_hardware or not request.classical_fallback_acceptable:
                raise QCGHardwareBlockedError(
                    str(exc),
                    blocked_reason=str(exc),
                    details=getattr(exc, "details", None),
                ) from exc

            fallback_result = ClassicalFallbackRunner.run(
                samachar_trace_id=samachar_trace_id,
                execution_id=execution_id,
                input_fingerprint=input_fingerprint,
                request=request,
                reason=str(exc),
                translated=translated,
                eligible=True,
                classification_metadata=effective_classification,
                classical_baseline=baseline,
                qcg_trace_id=qcg_trace_id,
                trace_correlation_verified=trace_verified,
                parent_trace_correlation="MISMATCH" if isinstance(exc, QCGContractError) else "NOT_APPLICABLE",
                formulation_metadata=formulated,
                lifecycle_history=[*lifecycle_history, LifecycleState.COMPLETED.value],
            )
            return self._persist_output(
                fallback_result,
                execution_id=execution_id,
                input_fingerprint=input_fingerprint,
                cache_in_replay=False,
                input_type="quantum_bridge_classical_fallback",
            )
