"""
cyber_kavach_client.py — Bounded Canonical Security Event Producer for Cyber-Kavach

Emits Canonical Security Event v1.0.0 telemetry from Samachar / QCG workflows
to `POST {CYBER_KAVACH_URL}/api/v1/events` with `X-API-Key` authentication.

Security rules:
- Never include raw Guptachar intelligence text, credentials, or private keys.
- Never silently mutate intelligence classification or PQC truth if Cyber-Kavach
  is unreachable or returns an error.
"""

from __future__ import annotations

import hashlib
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import requests


def _utc_now_z() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _client_ip(actor_id: str) -> str:
    digest = hashlib.sha256(actor_id.encode("utf-8")).digest()
    return f"10.{digest[0]}.{digest[1]}.{digest[2] % 250 + 2}"


def build_canonical_security_event(
    *,
    trace_id: str,
    action: str,
    actor_id: str = "samachar-runtime",
    actor_type: str = "service",
    role: str = "system",
    authenticated: bool = True,
    resource_type: str = "intelligence",
    resource_id: Optional[str] = None,
    status: str = "SUCCESS",
    reason_code: str = "OPERATION_COMPLETED",
    message: str = "Samachar/Q-SUTRA telemetry",
    event_type: Optional[str] = None,
    severity: str = "info",
    classification_route: str = "samachar",
    pqc_profile: Optional[str] = None,
    verification_outcome: Optional[str] = None,
    anomaly_type: Optional[str] = None,
    timestamp: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a non-sensitive Canonical Security Event v1.0.0 object."""
    safe_route = "guptachar" if str(trace_id).upper().startswith("GUP-") else classification_route
    metadata: Dict[str, Any] = {
        "client_ip": _client_ip(actor_id),
        "severity": severity,
        "classification_route": safe_route,
    }
    if pqc_profile is not None:
        metadata["pqc_profile"] = pqc_profile
    if verification_outcome is not None:
        metadata["verification_outcome"] = verification_outcome
    if anomaly_type is not None:
        metadata["anomaly_type"] = anomaly_type

    return {
        "schema_version": "1.0.0",
        "event_id": str(uuid.uuid4()),
        "event_type": event_type or f"{resource_type}.{action}",
        "timestamp": timestamp or _utc_now_z(),
        "source_system": "samachar",
        "trace_id": trace_id,
        "actor": {
            "actor_id": actor_id,
            "actor_type": actor_type,
            "role": role,
            "authenticated": authenticated,
            "auth_method": "bearer_jwt" if authenticated else "none",
        },
        "action": action,
        "resource": {
            "resource_type": resource_type,
            "resource_id": resource_id or trace_id,
        },
        "outcome": {
            "status": status,
            "reason_code": reason_code,
            "message": message,
        },
        "metadata": metadata,
    }


class CyberKavachClient:
    """HTTP client for emitting Canonical Security Events to Cyber-Kavach."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout_seconds: float = 5.0,
    ) -> None:
        self.base_url = (base_url if base_url is not None else os.getenv("CYBER_KAVACH_URL", "")).strip().rstrip("/")
        self.api_key = (api_key if api_key is not None else os.getenv("CYBER_KAVACH_API_KEY", "")).strip()
        self.timeout_seconds = timeout_seconds

    def emit_events(
        self,
        events: List[Dict[str, Any]],
        baseline_events: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """Emit events to POST /api/v1/events without altering caller truth on failure."""
        if not self.base_url or not self.api_key:
            return {
                "status": "UNCONFIGURED",
                "delivered": False,
                "http_status": 0,
                "error": "CYBER_KAVACH_URL or CYBER_KAVACH_API_KEY not configured",
            }

        try:
            resp = requests.post(
                f"{self.base_url}/api/v1/events",
                json={"events": events, "baseline_events": baseline_events or []},
                headers={"X-API-Key": self.api_key},
                timeout=self.timeout_seconds,
            )
        except Exception as exc:
            return {
                "status": "FAILED",
                "delivered": False,
                "http_status": 0,
                "error": str(exc),
            }

        if resp.status_code in (401, 403):
            return {
                "status": "UNAUTHORIZED",
                "delivered": False,
                "http_status": resp.status_code,
                "error": resp.text,
            }
        if resp.status_code != 200:
            return {
                "status": "FAILED",
                "delivered": False,
                "http_status": resp.status_code,
                "error": resp.text,
            }

        return {
            "status": "DELIVERED",
            "delivered": True,
            "http_status": resp.status_code,
            "response": resp.json(),
        }
