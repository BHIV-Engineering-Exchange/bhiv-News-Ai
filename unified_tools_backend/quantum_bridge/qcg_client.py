import os
from typing import Any, Dict, List, Optional
import httpx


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


class QCGUnavailableError(QCGError):
    """Raised when QCG times out, cannot be reached, or returns HTTP 5xx."""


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

    Returns a non-empty reason string when QCG explicitly reports
    execution_path=='BLOCKED' or status=='FAILED' with error/blocked_reason.
    Returns None for non-dict payloads or non-BLOCKED responses.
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
    ):
        self.base_url = _resolve_qcg_base_url(base_url)
        self.timeout_seconds = _resolve_timeout(timeout_seconds)
        self._injected_client = http_client

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        json_body: Optional[Dict[str, Any]] = None,
        fail_closed_422: bool = False,
    ) -> Any:
        url = f"{self.base_url}{path}"
        try:
            if self._injected_client is not None:
                response = self._injected_client.request(
                    method,
                    url,
                    json=json_body,
                    timeout=self.timeout_seconds,
                )
            else:
                with httpx.Client(timeout=self.timeout_seconds) as client:
                    response = client.request(method, url, json=json_body)
        except httpx.TimeoutException as exc:
            raise QCGUnavailableError(f"QCG request timed out calling {path}") from exc
        except httpx.RequestError as exc:
            raise QCGUnavailableError(f"QCG unreachable at {path}: {exc}") from exc

        try:
            parsed_body = response.json()
        except ValueError:
            parsed_body = None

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

        return parsed_body if parsed_body is not None else {"raw_text": response.text}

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
    ) -> Dict[str, Any]:
        """Call POST /hybrid/submit using QCG's OpenQASM hybrid envelope."""
        request_body = {
            "workload": {
                "workload_id": workload_id,
                "qasm_payload": qasm_payload,
                "shots": shots,
            },
            "workload_type": "QUANTUM",
            "problem_size": problem_size,
            "shots": shots,
            "target_backend": target_backend,
            "is_qubo_compatible": True,
            "requires_entanglement": True,
            "requires_live_hardware": requires_live_hardware,
            "classical_fallback_acceptable": classical_fallback_acceptable,
        }
        payload = self._request_json("POST", "/hybrid/submit", json_body=request_body)
        if not isinstance(payload, dict):
            raise QCGError("QCG /hybrid/submit returned a non-object JSON payload")
        return payload

    def get_certificate(self, trace_id: str) -> Dict[str, Any]:
        """Call GET /evidence/certificate/{trace_id} for ECDSA + Merkle evidence."""
        clean_trace = str(trace_id or "").strip()
        if not clean_trace:
            raise QCGError("trace_id is required to fetch QCG evidence certificate")
        payload = self._request_json("GET", f"/evidence/certificate/{clean_trace}")
        if not isinstance(payload, dict):
            raise QCGError("QCG certificate endpoint returned a non-object JSON payload")
        return payload
