import os
from typing import Any, Dict, List, Optional
import httpx

from quantum_bridge.live_verifier import validate_counts_dict, verify_live_hardware_response
from quantum_bridge.models import ExecutionState, extract_counts


DEFAULT_QCG_BASE_URL = "https://qsutra.blackholeinfiverse.com"
DEFAULT_QCG_TIMEOUT_SECONDS = 15.0


class QCGError(RuntimeError):
    """Base error for BHIV QCG Gateway communication."""


class QCGValidationError(QCGError):
    """Raised when QCG rejects OpenQASM syntax or compilation (HTTP 422)."""

    def __init__(self, message: str, *, status_code: int = 422, details: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.details = details


class QCGAuthError(QCGError):
    """Raised when QCG rejects authentication/authorization (HTTP 401/403)."""

    def __init__(self, message: str, *, status_code: int = 401, details: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.details = details


class QCGUnavailableError(QCGError):
    """Raised when QCG times out, cannot be reached, returns non-JSON outage, or HTTP 5xx."""


class QCGContractError(QCGError):
    """Raised when QCG returns a malformed, mismatched-trace, or invalid-mode envelope."""

    def __init__(
        self,
        message: str,
        *,
        qcg_trace_id: Optional[str] = None,
        trace_correlation_verified: bool = False,
        details: Any = None,
    ):
        super().__init__(message)
        self.qcg_trace_id = qcg_trace_id
        self.trace_correlation_verified = trace_correlation_verified
        self.details = details


class QCGHardwareBlockedError(QCGError):
    """Raised when QCG explicitly blocks execution or live QPU is unavailable."""

    def __init__(self, message: str, *, blocked_reason: Optional[str] = None, details: Any = None):
        super().__init__(message)
        self.blocked_reason = blocked_reason or message
        self.details = details


def _resolve_qcg_base_url(explicit_url: Optional[str] = None) -> str:
    candidate = (
        explicit_url
        if explicit_url is not None
        else (os.getenv("QCG_BASE_URL") or os.getenv("QCG_URL") or "")
    ) or ""
    cleaned = candidate.strip().rstrip("/")
    return cleaned or DEFAULT_QCG_BASE_URL


def extract_qcg_blocked_reason(payload: Any) -> Optional[str]:
    """
    Extract explicit QCG BLOCKED reason from a parsed JSON response body.

    Triggers on ANY HTTP status code when execution_path=='BLOCKED',
    classification=='BLOCKED', or status=='FAILED' with error/blocked_reason.
    """
    if not isinstance(payload, dict):
        return None

    qcg_resp = payload.get("response") if isinstance(payload.get("response"), dict) else {}
    orch = qcg_resp.get("orchestrator_result") if isinstance(qcg_resp.get("orchestrator_result"), dict) else {}
    clf = orch.get("classified_result") if isinstance(orch.get("classified_result"), dict) else {}

    exec_path = str(qcg_resp.get("execution_path") or clf.get("execution_path") or "").strip().upper()
    classification = str(qcg_resp.get("classification") or clf.get("classification") or "").strip().upper()
    status = str(payload.get("status") or "").strip().upper()
    reason = str(
        clf.get("blocked_reason")
        or payload.get("error")
        or qcg_resp.get("error")
        or payload.get("detail")
        or ""
    ).strip()

    if exec_path == "BLOCKED" or classification == "BLOCKED":
        return reason or "QCG execution blocked"
    if status == "FAILED" and reason:
        return reason
    return None


def validate_qcg_response_envelope(
    qcg_payload: Any,
    *,
    expected_parent_trace_id: Optional[str] = None,
    requires_live_hardware: bool = False,
) -> Dict[str, Any]:
    """
    Validate a QCG /hybrid/submit response against the canonical WP-02 contract.

    Enforces:
    - Dict JSON envelope.
    - Explicit BLOCKED (HTTP 200 or 503) ALWAYS raises QCGHardwareBlockedError (NEW-02).
    - ``status == "SUCCESS"``.
    - Mandatory ``invocation_id == evidence.trace_id`` (non-empty strings).
    - Optional ``parent_trace_id``: accepted if absent/null; rejected if present and mismatched.
    - Strict allow-list for ``(classification, execution_path)``.
    - Truthful simulator vs live QPU classification (NEW-03).
    """
    if not isinstance(qcg_payload, dict):
        raise QCGContractError("QCG /hybrid/submit returned a non-object JSON payload")

    explicit_blocked = extract_qcg_blocked_reason(qcg_payload)
    if explicit_blocked is not None:
        raise QCGHardwareBlockedError(
            explicit_blocked,
            blocked_reason=explicit_blocked,
            details=qcg_payload,
        )

    qcg_resp = qcg_payload.get("response")
    evidence = qcg_payload.get("evidence")
    if not isinstance(qcg_resp, dict) or not isinstance(evidence, dict):
        raise QCGContractError(
            "QCG response is missing required 'response' or 'evidence' object",
            details=qcg_payload,
        )

    if qcg_payload.get("status") != "SUCCESS":
        raise QCGContractError(
            f"QCG returned non-SUCCESS status: {qcg_payload.get('status')!r}",
            details=qcg_payload,
        )

    invocation_id = qcg_payload.get("invocation_id")
    evidence_trace_id = evidence.get("trace_id")
    ids_valid = (
        isinstance(invocation_id, str)
        and bool(invocation_id.strip())
        and isinstance(evidence_trace_id, str)
        and bool(evidence_trace_id.strip())
        and invocation_id.strip() == evidence_trace_id.strip()
    )
    if not ids_valid:
        raise QCGContractError(
            "QCG response is missing valid matching invocation_id and evidence.trace_id",
            qcg_trace_id=None,
            trace_correlation_verified=False,
            details=qcg_payload,
        )
    qcg_trace_id = invocation_id.strip()

    # parent_trace_id is OPTIONAL unless present in the response/evidence.
    ev_parent = evidence.get("parent_trace_id")
    resp_parent = qcg_resp.get("parent_trace_id")
    parent_trace_correlation = "ABSENT_OPTIONAL"
    if expected_parent_trace_id:
        for label, val in (("evidence.parent_trace_id", ev_parent), ("response.parent_trace_id", resp_parent)):
            if val is not None:
                if not isinstance(val, str) or val.strip() != expected_parent_trace_id.strip():
                    raise QCGContractError(
                        f"QCG response has mismatched {label}: {val!r} != {expected_parent_trace_id!r}",
                        qcg_trace_id=qcg_trace_id,
                        trace_correlation_verified=False,
                        details=qcg_payload,
                    )
                parent_trace_correlation = "VERIFIED"

    orch = qcg_resp.get("orchestrator_result") if isinstance(qcg_resp.get("orchestrator_result"), dict) else {}
    clf = orch.get("classified_result") if isinstance(orch.get("classified_result"), dict) else {}
    classification = str(qcg_resp.get("classification") or clf.get("classification") or "").strip().upper()
    execution_path = str(qcg_resp.get("execution_path") or clf.get("execution_path") or "").strip().upper()

    if classification == "CLASSICAL" and execution_path == "FALLBACK":
        if requires_live_hardware:
            raise QCGHardwareBlockedError(
                "requires_live_hardware=True refused QCG classical fallback",
                details=qcg_payload,
            )
        return {
            "execution_state": ExecutionState.CLASSICAL_FALLBACK.value,
            "is_simulator": False,
            "is_live_hardware": False,
            "qcg_trace_id": qcg_trace_id,
            "trace_correlation_verified": True,
            "parent_trace_correlation": parent_trace_correlation,
            "classification": classification,
            "execution_path": execution_path,
            "live_details": {},
        }

    if classification in {"QUANTUM_LOCAL", "QUANTUM_SIMULATED"} and execution_path in {"LOCAL", "SIMULATED"}:
        if requires_live_hardware:
            raise QCGHardwareBlockedError(
                f"requires_live_hardware=True refused non-live QCG classification '{classification}'",
                details=qcg_payload,
            )
        counts = extract_counts(qcg_payload)
        counts_ok, counts_err = validate_counts_dict(counts)
        if not counts_ok:
            raise QCGContractError(
                f"QCG simulator response has invalid counts: {counts_err}",
                qcg_trace_id=qcg_trace_id,
                trace_correlation_verified=True,
                details=qcg_payload,
            )
        return {
            "execution_state": ExecutionState.COMPLETED_SIMULATED.value,
            "is_simulator": True,
            "is_live_hardware": False,
            "qcg_trace_id": qcg_trace_id,
            "trace_correlation_verified": True,
            "parent_trace_correlation": parent_trace_correlation,
            "classification": classification,
            "execution_path": execution_path,
            "live_details": {},
        }

    if classification == "HYBRID" and execution_path in {"LOCAL", "SIMULATED"}:
        if requires_live_hardware:
            raise QCGHardwareBlockedError(
                "requires_live_hardware=True refused non-live HYBRID execution",
                details=qcg_payload,
            )
        counts = extract_counts(qcg_payload)
        counts_ok, counts_err = validate_counts_dict(counts)
        if not counts_ok:
            raise QCGContractError(
                f"QCG hybrid simulator response has invalid counts: {counts_err}",
                qcg_trace_id=qcg_trace_id,
                trace_correlation_verified=True,
                details=qcg_payload,
            )
        return {
            "execution_state": ExecutionState.COMPLETED_SIMULATED.value,
            "is_simulator": True,
            "is_live_hardware": False,
            "qcg_trace_id": qcg_trace_id,
            "trace_correlation_verified": True,
            "parent_trace_correlation": parent_trace_correlation,
            "classification": classification,
            "execution_path": execution_path,
            "live_details": {},
        }

    if (classification == "QUANTUM_LIVE" and execution_path == "LIVE") or (
        classification == "HYBRID" and execution_path == "LIVE"
    ):
        live_ok, live_reason, live_details = verify_live_hardware_response(qcg_resp)
        if not live_ok:
            raise QCGHardwareBlockedError(
                f"Unverified {classification} response rejected: {live_reason}",
                blocked_reason=f"Unverified {classification} response: {live_reason}",
                details=qcg_payload,
            )
        return {
            "execution_state": ExecutionState.COMPLETED_HARDWARE.value,
            "is_simulator": False,
            "is_live_hardware": True,
            "qcg_trace_id": qcg_trace_id,
            "trace_correlation_verified": True,
            "parent_trace_correlation": parent_trace_correlation,
            "classification": classification,
            "execution_path": execution_path,
            "live_details": live_details,
        }

    raise QCGContractError(
        f"Invalid or unsupported QCG execution mode: classification={classification!r}, execution_path={execution_path!r}",
        qcg_trace_id=qcg_trace_id,
        trace_correlation_verified=True,
        details=qcg_payload,
    )


def _resolve_auth_token(explicit_token: Optional[str] = None) -> Optional[str]:
    candidate = explicit_token if explicit_token is not None else os.getenv("INSIGHT_EXECUTION_TOKEN", "")
    cleaned = str(candidate or "").strip()
    return cleaned or None


def _resolve_strict_auth(explicit_strict: Optional[bool] = None) -> bool:
    if explicit_strict is not None:
        return bool(explicit_strict)
    return (os.getenv("ENVIRONMENT") or "development").strip().lower() == "production"


def _resolve_timeout(explicit_timeout: Optional[float] = None) -> float:
    if explicit_timeout is not None and explicit_timeout > 0:
        return float(explicit_timeout)
    raw = (os.getenv("QCG_TIMEOUT_SECONDS", "") or "").strip()
    if raw:
        try:
            parsed = float(raw)
            if parsed > 0:
                return parsed
        except ValueError:
            pass
    return DEFAULT_QCG_TIMEOUT_SECONDS


def summarize_backends(raw_payload: Any) -> Dict[str, Any]:
    """Summarize backend honesty flags from /quantum/backends without over-claiming."""
    entries: List[Any] = []
    if isinstance(raw_payload, list):
        entries = raw_payload
    elif isinstance(raw_payload, dict):
        if isinstance(raw_payload.get("backends"), list):
            entries = raw_payload["backends"]
        elif isinstance(raw_payload.get("available_backends"), list):
            entries = raw_payload["available_backends"]

    available_backends: List[str] = []
    simulator_backends: List[str] = []
    ibm_qpu_backends: List[str] = []

    for entry in entries:
        if isinstance(entry, str):
            name = entry.strip()
            if not name:
                continue
            available_backends.append(name)
            lowered = name.lower()
            if any(tok in lowered for tok in ("aer", "sim", "local")):
                simulator_backends.append(name)
            elif "ibm" in lowered:
                ibm_qpu_backends.append(name)
            continue

        if not isinstance(entry, dict):
            continue

        name = str(
            entry.get("name")
            or entry.get("backend_name")
            or entry.get("id")
            or ""
        ).strip()
        if not name:
            continue

        status_text = str(entry.get("status") or "").strip().lower()
        explicit_available = entry.get("available")
        if explicit_available is None:
            explicit_available = entry.get("enabled")
        is_available = (
            bool(explicit_available)
            if explicit_available is not None
            else status_text in {"", "online", "available", "ready", "operational"}
        )
        if not is_available:
            continue

        available_backends.append(name)
        is_sim = bool(entry.get("is_simulator")) or any(
            tok in (name + " " + str(entry.get("provider") or "") + " " + str(entry.get("type") or "")).lower()
            for tok in ("aer", "simulator", "sim", "local")
        )
        if is_sim:
            simulator_backends.append(name)
        elif any(
            tok in (name + " " + str(entry.get("provider") or "") + " " + str(entry.get("type") or "")).lower()
            for tok in ("ibm", "qpu", "hardware")
        ):
            ibm_qpu_backends.append(name)

    return {
        "available_backends": available_backends,
        "simulator_backends": simulator_backends,
        "ibm_qpu_backends": ibm_qpu_backends,
        "aer_simulator_available": any("aer" in b.lower() for b in simulator_backends),
        "live_qpu_available": len(ibm_qpu_backends) > 0,
        "raw": raw_payload,
    }


class QCGClient:
    """Server-to-server HTTP client for the external BHIV QCG Gateway."""

    def __init__(
        self,
        *,
        base_url: Optional[str] = None,
        timeout_seconds: Optional[float] = None,
        http_client: Optional[httpx.Client] = None,
        auth_token: Optional[str] = None,
        strict_auth: Optional[bool] = None,
    ):
        self.base_url = _resolve_qcg_base_url(base_url)
        self.timeout_seconds = _resolve_timeout(timeout_seconds)
        self._injected_client = http_client
        self._auth_token = _resolve_auth_token(auth_token)
        self.strict_auth = _resolve_strict_auth(strict_auth)

    def _build_auth_headers(self) -> Dict[str, str]:
        if self._auth_token:
            return {"Authorization": f"Bearer {self._auth_token}"}
        if self.strict_auth:
            raise QCGAuthError(
                "QCG strict production authentication requires INSIGHT_EXECUTION_TOKEN",
                status_code=401,
            )
        return {}

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: Optional[Dict[str, Any]] = None,
        fail_closed_422: bool = False,
    ) -> Any:
        url = f"{self.base_url}{path}"
        headers = self._build_auth_headers()
        try:
            if self._injected_client is not None:
                response = self._injected_client.request(
                    method,
                    url,
                    json=json_body,
                    headers=headers or None,
                    timeout=self.timeout_seconds,
                )
            else:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    response = client.request(
                        method,
                        url,
                        json=json_body,
                        headers=headers or None,
                    )
        except httpx.TimeoutException as exc:
            raise QCGUnavailableError(f"QCG request timed out calling {path}") from exc
        except httpx.RequestError as exc:
            raise QCGUnavailableError(f"QCG unreachable at {path}: {exc}") from exc

        try:
            parsed_body = response.json()
        except ValueError:
            parsed_body = None

        if response.status_code in (401, 403):
            raise QCGAuthError(
                f"QCG authentication/authorization failed at {path} (HTTP {response.status_code})",
                status_code=response.status_code,
                details=parsed_body,
            )

        if response.status_code == 422:
            detail = parsed_body.get("detail") if isinstance(parsed_body, dict) else (parsed_body or response.text)
            raise QCGValidationError(
                f"QCG rejected circuit payload at {path}: {detail}",
                status_code=422,
                details=parsed_body,
            )

        if response.status_code >= 500:
            blocked_reason = extract_qcg_blocked_reason(parsed_body)
            if blocked_reason is not None:
                raise QCGHardwareBlockedError(
                    blocked_reason,
                    blocked_reason=blocked_reason,
                    details=parsed_body,
                )
            raise QCGUnavailableError(
                f"QCG returned HTTP {response.status_code} from {path}"
            )

        if response.status_code >= 400:
            if fail_closed_422:
                raise QCGValidationError(
                    f"QCG rejected request at {path} with HTTP {response.status_code}",
                    status_code=response.status_code,
                    details=parsed_body,
                )
            raise QCGError(
                f"QCG returned HTTP {response.status_code} from {path}: {parsed_body if parsed_body is not None else response.text}"
            )

        if parsed_body is None:
            raise QCGContractError(
                f"QCG returned malformed non-JSON body from {path}",
                details={"raw_text": response.text[:500]},
            )
        return parsed_body

    def get_backends(self) -> Dict[str, Any]:
        """Call GET /quantum/backends and return backend honesty metadata."""
        payload = self._request_json("GET", "/quantum/backends")
        return summarize_backends(payload)

    def validate_qasm(
        self,
        qasm_payload: str,
        circuit_format: str = "OPENQASM_3",
    ) -> Dict[str, Any]:
        """Call POST /quantum/validate and fail closed on HTTP 422 or invalid=False."""
        payload = self._request_json(
            "POST",
            "/quantum/validate",
            json_body={
                "qasm_payload": qasm_payload,
                "circuit_format": circuit_format,
            },
            fail_closed_422=True,
        )
        if isinstance(payload, dict) and payload.get("valid") is False:
            raise QCGValidationError(
                f"QCG validation failed: {payload.get('errors') or payload}",
                status_code=422,
                details=payload,
            )
        return payload if isinstance(payload, dict) else {"valid": True, "raw": payload}

    def submit_hybrid(
        self,
        *,
        workload_id: str,
        qasm_payload: str,
        problem_size: int,
        shots: int = 1024,
        target_backend: str = "aer_simulator",
        requires_live_hardware: bool = False,
        classical_fallback_acceptable: bool = True,
        parent_trace_id: Optional[str] = None,
        seed: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Call POST /hybrid/submit using QCG's OpenQASM hybrid envelope."""
        workload_obj: Dict[str, Any] = {
            "workload_id": workload_id,
            "qasm_payload": qasm_payload,
            "shots": shots,
        }
        if parent_trace_id:
            workload_obj["trace_id"] = parent_trace_id
        if seed is not None:
            workload_obj["seed"] = seed

        request_body: Dict[str, Any] = {
            "workload": workload_obj,
            "workload_type": "QUANTUM",
            "problem_size": problem_size,
            "shots": shots,
            "target_backend": target_backend,
            "is_qubo_compatible": True,
            "requires_entanglement": True,
            "requires_live_hardware": requires_live_hardware,
            "classical_fallback_acceptable": classical_fallback_acceptable,
        }
        if parent_trace_id:
            request_body["parent_trace_id"] = parent_trace_id

        payload = self._request_json("POST", "/hybrid/submit", json_body=request_body)
        if not isinstance(payload, dict):
            raise QCGContractError("QCG /hybrid/submit returned a non-object JSON payload")
        return payload

    def get_certificate(self, trace_id: str) -> Dict[str, Any]:
        """Call GET /evidence/certificate/{trace_id} for ECDSA + Merkle evidence."""
        clean_trace = str(trace_id or "").strip()
        if not clean_trace:
            raise QCGError("trace_id is required to fetch QCG evidence certificate")
        payload = self._request_json("GET", f"/evidence/certificate/{clean_trace}")
        if not isinstance(payload, dict):
            raise QCGContractError("QCG certificate endpoint returned a non-object JSON payload")
        return payload
