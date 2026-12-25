"""
Register Samachar's public TANTRA capabilities in MASTERDB Capability Registry.

Usage:
  MASTERDB_URL=http://127.0.0.1:8080 MASTERDB_ADMIN_TOKEN=<jwt> python scripts/register_tantra_capabilities.py
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

_BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from runtime.tantra_participant import CAPABILITY_CATALOG


def build_masterdb_capability_payloads(include_public_only: bool = True) -> list[dict]:
    payloads = []
    for cap in CAPABILITY_CATALOG.values():
        if include_public_only and cap["boundary"] != "samachar":
            continue
        payloads.append({
            "capability_id": cap["capability_id"],
            "capability_name": cap["capability_name"],
            "description": cap["description"],
            "dataset_id": cap["dataset_id"],
            "source_id": cap["source_id"],
            "purpose": cap["purpose"],
            "capability_version": cap["capability_version"],
            "contract_version": cap["contract_version"],
            "domain": cap["domain"],
            "schema_version": cap["schema_version"],
            "status": "ACTIVE",
            "inputs": cap["inputs"],
            "outputs": cap["outputs"],
            "interface": cap["interface"],
            "supported_access_methods": cap["supported_access_methods"],
            "required_purpose": cap["required_purpose"],
            "authorization_requirements": cap["authorization_requirements"],
            "provenance": cap["provenance"],
            "registration_authority_confirmed": True,
        })
    return payloads


def register_all(masterdb_url: str, admin_token: str) -> list[dict]:
    results = []
    base = masterdb_url.rstrip("/")
    for payload in build_masterdb_capability_payloads(include_public_only=True):
        req = urllib.request.Request(
            f"{base}/capabilities/register",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {admin_token}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                results.append({"capability_id": payload["capability_id"], "status": resp.status})
        except urllib.error.HTTPError as exc:
            results.append({"capability_id": payload["capability_id"], "status": exc.code, "detail": exc.read().decode("utf-8", errors="ignore")})
    return results


if __name__ == "__main__":
    url = os.getenv("MASTERDB_URL", "http://127.0.0.1:8080")
    token = os.getenv("MASTERDB_ADMIN_TOKEN", "")
    if not token:
        print("ERROR: MASTERDB_ADMIN_TOKEN is required", file=sys.stderr)
        sys.exit(2)
    print(json.dumps(register_all(url, token), indent=2))
