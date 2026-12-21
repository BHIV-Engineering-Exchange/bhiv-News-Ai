import hashlib
import json
import uuid
from typing import Any, Dict, Optional

from quantum_bridge.eligibility import EligibilityGate
from quantum_bridge.fallback import ClassicalFallbackRunner
from quantum_bridge.models import (
    BRIDGE_SCHEMA_VERSION,
    QuantumBridgeRequest,
    normalize_qcg_response,
)
from quantum_bridge.qcg_client import (
    QCGClient,
    QCGError,
    QCGHardwareBlockedError,
    QCGUnavailableError,
    QCGValidationError,
    extract_qcg_blocked_reason,
)
from quantum_bridge.translator import TranslationError, WorkloadTranslator
from runtime.guptachar_boundary import is_public_retrieval_blocked
from runtime.output_store import OutputNotFoundError, OutputStore
from runtime.replay_store import ReplayStore


class QuantumBridgeService:
    """
    6-layer classical-first orchestrator connecting Samachar to BHIV QCG Gateway.
    """

    REPLAY_SCOPE = ("quantum_bridge", BRIDGE_SCHEMA_VERSION)

    def __init__(
        self,
        *,
        qcg_client: Optional[QCGClient] = None,
        output_store: Optional[OutputStore] = None,
    ):
        self.qcg_client = qcg_client or QCGClient()
        self.output_store = output_store or OutputStore()

    @staticmethod
    def compute_input_fingerprint(request: QuantumBridgeRequest) -> str:
        payload = {
            "bridge_schema_version": BRIDGE_SCHEMA_VERSION,
            "workload_type": request.workload_type,
            "signals": [s.model_dump() for s in (request.signals or [])],
            "correlations": [c.model_dump() for c in (request.correlations or [])],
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

    def _persist_output(
        self,
        result: Dict[str, Any],
        *,
        execution_id: str,
        input_fingerprint: str,
        cache_in_replay: bool,
        input_type: str,
    ) -> Dict[str, Any]:
        manifest = self.output_store.write_result(
            result,
            execution_id=execution_id,
            input_fingerprint=input_fingerprint,
        )
        result["output_manifest"] = manifest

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

    def execute(self, request: QuantumBridgeRequest) -> Dict[str, Any]:
        """Run Eligibility -> Translation -> QCG Discovery/Validate/Submit/Certificate -> Persist."""
        source_trace_id = (request.source_trace_id or "").strip()
        if source_trace_id:
            if source_trace_id.upper().startswith("GUP-"):
                raise PermissionError(
                    "Restricted Guptachar records cannot be exported to Quantum Bridge"
                )
            try:
                stored_source, _ = self.output_store.read_by_trace_id(source_trace_id)
            except OutputNotFoundError:
                stored_source = None
            if stored_source is not None and (
                stored_source.get("boundary") == "guptachar"
                or stored_source.get("route") == "guptachar"
                or (
                    "classification" in stored_source
                    and is_public_retrieval_blocked(stored_source, source_trace_id)
                )
            ):
                raise PermissionError(
                    "Restricted Guptachar records cannot be exported to Quantum Bridge"
                )
        input_fingerprint = self.compute_input_fingerprint(request)
        samachar_trace_id = f"SAM-QBG-{uuid.uuid4().hex[:12]}"
        execution_id = f"EXEC-QBG-{uuid.uuid4().hex[:12].upper()}"

        replay_record = ReplayStore.get(input_fingerprint, scope=self.REPLAY_SCOPE)
        if replay_record is not None:
            replayed = dict(replay_record["result"])
            replayed["replay"] = {
                "status": "HIT",
                "input_fingerprint": input_fingerprint,
                "original_trace_id": replay_record["trace_id"],
            }
            return replayed

        # Layer 1: Classical-first Eligibility Gate
        eligibility = EligibilityGate.evaluate(request)
        if not eligibility.eligible:
            if request.signals and request.classical_fallback_acceptable and not request.requires_live_hardware:
                fallback_result = ClassicalFallbackRunner.run(
                    samachar_trace_id=samachar_trace_id,
                    execution_id=execution_id,
                    input_fingerprint=input_fingerprint,
                    request=request,
                    reason=eligibility.reason,
                    eligible=False,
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
                "trace_id": samachar_trace_id,
                "execution_id": execution_id,
                "source_trace_id": request.source_trace_id,
                "input_fingerprint": input_fingerprint,
                "bridge_status": "CLASSICAL_PATH_ONLY",
                "classical_first_preserved": True,
                "eligible": False,
                "reason": eligibility.reason,
                "workload_type": request.workload_type,
                "qcg": {
                    "classification": "CLASSICAL",
                    "execution_path": "CLASSICAL_PRIMARY",
                    "counts": None,
                    "is_simulator": False,
                    "physical_qpu_execution_verified": False,
                },
            }

        # Layer 2: Versioned Deterministic OpenQASM Translation
        try:
            translated = WorkloadTranslator.translate(request)
        except TranslationError:
            raise

        # Layer 3: Server-to-Server QCG Gateway Execution
        try:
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
                target_backend=selected_backend,
                requires_live_hardware=request.requires_live_hardware,
                classical_fallback_acceptable=request.classical_fallback_acceptable,
            )

            # Enforce honest hardware/blocking invariants even if QCG degrades silently.
            qcg_response = qcg_payload.get("response") if isinstance(qcg_payload.get("response"), dict) else {}
            classification = str(qcg_response.get("classification") or "")
            execution_path = str(qcg_response.get("execution_path") or "")
            explicit_blocked = extract_qcg_blocked_reason(qcg_payload)
            if explicit_blocked is not None or qcg_payload.get("status") == "FAILED" or execution_path == "BLOCKED" or classification == "BLOCKED":
                reason = explicit_blocked or f"QCG blocked execution: classification={classification}, execution_path={execution_path}"
                raise QCGHardwareBlockedError(
                    reason,
                    blocked_reason=reason,
                    details=qcg_payload,
                )
            if request.requires_live_hardware and classification != "QUANTUM_LIVE":
                raise QCGHardwareBlockedError(
                    f"requires_live_hardware=True refused non-live QCG classification '{classification}'"
                )

            qcg_evidence = qcg_payload.get("evidence") if isinstance(qcg_payload.get("evidence"), dict) else {}
            qcg_trace_id = (
                qcg_evidence.get("trace_id")
                or qcg_payload.get("invocation_id")
                or samachar_trace_id
            )
            certificate_payload = None
            certificate_error = None
            try:
                certificate_payload = self.qcg_client.get_certificate(str(qcg_trace_id))
            except QCGError as cert_exc:
                certificate_error = str(cert_exc)

            # Layer 4: Normalize QCG Response + Evidence + Persist Immediately
            normalized = normalize_qcg_response(
                samachar_trace_id=samachar_trace_id,
                execution_id=execution_id,
                input_fingerprint=input_fingerprint,
                translated=translated,
                qcg_payload=qcg_payload,
                certificate_payload=certificate_payload,
                certificate_error=certificate_error,
                backends_snapshot=backends_snapshot,
                source_trace_id=request.source_trace_id,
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

        except QCGUnavailableError as exc:
            # Layer 5: Classical Fallback on transient QCG outage when live QPU is not required
            if request.requires_live_hardware or not request.classical_fallback_acceptable:
                raise QCGHardwareBlockedError(
                    f"QCG unavailable ({exc}) and fallback is disallowed/live-hardware-required"
                ) from exc

            fallback_result = ClassicalFallbackRunner.run(
                samachar_trace_id=samachar_trace_id,
                execution_id=execution_id,
                input_fingerprint=input_fingerprint,
                request=request,
                reason=str(exc),
                translated=translated,
                eligible=True,
            )
            return self._persist_output(
                fallback_result,
                execution_id=execution_id,
                input_fingerprint=input_fingerprint,
                cache_in_replay=False,
                input_type="quantum_bridge_classical_fallback",
            )
