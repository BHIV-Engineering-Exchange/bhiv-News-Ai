"""Live hardware provenance verification & measurement count validation."""

from __future__ import annotations

import re
from typing import Any, Dict, Tuple


_SIMULATOR_IDENTITY_RE = re.compile(
    r"(aer|simulator|emulated|mock|local|ibmsim|\bsim\b)",
    re.IGNORECASE,
)


def validate_counts_dict(counts: Any) -> Tuple[bool, str]:
    """Validate a raw measurement counts mapping without altering it."""
    if not isinstance(counts, dict) or not counts:
        return False, "missing or empty measurement counts"
    total = 0
    for bitstring, count in counts.items():
        if not isinstance(bitstring, str) or not bitstring or any(ch not in "01" for ch in bitstring):
            return False, f"invalid bitstring key in counts: {bitstring!r}"
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            return False, f"invalid shot count for {bitstring!r}: {count!r}"
        total += count
    if total <= 0:
        return False, "total shot count must be positive"
    return True, ""


def verify_live_hardware_response(
    qcg_resp: Dict[str, Any],
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Strictly verify live QPU provenance before accepting QUANTUM_LIVE / HYBRID-LIVE.

    Rejects simulator/mock backend identities, simulator job IDs, missing
    is_live_hardware=True flags, invalid counts, or missing result_hash.
    """
    if not isinstance(qcg_resp, dict):
        return False, "response body is not a JSON object", {}

    orch = qcg_resp.get("orchestrator_result")
    if not isinstance(orch, dict):
        orch = {}
    clf = orch.get("classified_result")
    if not isinstance(clf, dict):
        clf = {}
    r_payload = clf.get("result_payload")
    if not isinstance(r_payload, dict):
        r_payload = {}
    provenance = orch.get("provenance")
    if not isinstance(provenance, dict):
        provenance = {}

    resp_live = qcg_resp.get("is_live_hardware")
    payload_live = r_payload.get("is_live_hardware")
    if resp_live is False or payload_live is False:
        return False, "is_live_hardware is False", {}
    if resp_live is not True and payload_live is not True:
        return False, "missing explicit is_live_hardware=True flag", {}

    job_id = qcg_resp.get("job_id") or r_payload.get("job_id")
    if not isinstance(job_id, str) or not job_id.strip():
        return False, "missing non-empty hardware job_id", {}
    job_id_clean = job_id.strip()
    if job_id_clean.lower().startswith(("aer-sim-", "ibmsim-")):
        return False, f"simulator job_id rejected: {job_id_clean}", {}

    identity_candidates = [
        qcg_resp.get("backend_device"),
        r_payload.get("backend_device"),
        qcg_resp.get("provider"),
        r_payload.get("provider"),
        qcg_resp.get("provider_id"),
        clf.get("provider_id"),
    ]
    non_empty_identities = [
        val.strip()
        for val in identity_candidates
        if isinstance(val, str) and val.strip()
    ]
    if not non_empty_identities:
        return False, "missing hardware backend identity", {}
    for ident in non_empty_identities:
        if _SIMULATOR_IDENTITY_RE.search(ident):
            return False, f"simulator/mock backend identity rejected: {ident}", {}

    counts = (
        qcg_resp.get("counts")
        if isinstance(qcg_resp.get("counts"), dict)
        else r_payload.get("counts")
    )
    counts_ok, counts_err = validate_counts_dict(counts)
    if not counts_ok:
        return False, counts_err, {}

    result_hash = qcg_resp.get("result_hash") or clf.get("result_hash")
    if not isinstance(result_hash, str) or not result_hash.strip():
        return False, "missing result_hash", {}

    shots = qcg_resp.get("shots") or r_payload.get("shots") or sum(counts.values())
    return True, "", {
        "backend_identity": non_empty_identities[0],
        "job_id": job_id_clean,
        "counts": dict(counts),
        "shots": int(shots),
        "result_hash": result_hash.strip(),
        "qcg_execution_id": provenance.get("execution_id"),
    }
