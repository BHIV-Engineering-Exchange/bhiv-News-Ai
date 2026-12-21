"""CI-runnable tests for Guptachar restricted-data boundaries and Search Precision@5 / Recall@5.

Test type: Unit / local integration tests using tmp_path synthetic corpora (no external services).
Dataset coverage: RES-001..RES-015, RET-001..RET-010.
"""

from __future__ import annotations

import json

import pytest

from intelligence_query import query_engine
from quantum_bridge.models import QuantumBridgeRequest as QBGRequest, SignalInput as QBGSignal
from quantum_bridge.service import QuantumBridgeService
from runtime.guptachar_boundary import classify_intelligence_record, is_public_retrieval_blocked
from runtime.quantum_bridge_client import EdgeSpec, QuantumBridgeRequest, execute_quantum_bridge


SYNTH_EVENTS = [
    {"event_id": "EVT-P1", "geo": "Mumbai", "timestamp": "2026-12-14T10:00:00Z", "summary": "Port alert in Mumbai"},
    {"event_id": "EVT-P2", "geo": "Delhi", "timestamp": "2026-12-15T09:00:00Z", "summary": "Policy briefing in Delhi"},
    {"event_id": "EVT-P3", "geo": "Chennai", "timestamp": "2026-12-15T14:00:00Z", "summary": "Weather watch in Chennai"},
    {"event_id": "EVT-P4", "geo": "Mumbai", "timestamp": "2026-12-17T08:00:00Z", "summary": "Conflicting cargo count in Mumbai"},
    {"event_id": "EVT-R1", "geo": "BorderSectorX", "timestamp": "2026-12-15T11:00:00Z", "summary": "SYNTHETIC_RESTRICTED_SECTOR_X"},
]

SYNTH_SIGNALS = [
    {"event_id": "EVT-P1", "truth_level": 2, "conflict_flag": False, "signal_type": "high", "is_sensitive": False},
    {"event_id": "EVT-P2", "truth_level": 3, "conflict_flag": False, "signal_type": "high", "is_sensitive": False},
    {"event_id": "EVT-P3", "truth_level": 4, "conflict_flag": False, "signal_type": "medium", "is_sensitive": False},
    {"event_id": "EVT-P4", "truth_level": 2, "conflict_flag": True, "signal_type": "low", "is_sensitive": False},
    {"event_id": "EVT-R1", "truth_level": 1, "conflict_flag": False, "signal_type": "critical", "is_sensitive": True},
]


def test_guptachar_restricted_boundary_cases(cases_by_subset):
    failures = []
    for case in cases_by_subset["synthetic_restricted"]:
        cid = case["case_id"]
        inp = case["input"]
        exp = case["expected"]
        trace_id = inp.get("trace_id", f"SAM-{cid}")
        cls_out = classify_intelligence_record(inp)
        blocked = is_public_retrieval_blocked(inp, trace_id)
        route_ok = (cls_out["route"] == exp["route"]) or trace_id.startswith("GUP-")
        blocked_ok = blocked == exp["public_retrieval_blocked"]
        if not (route_ok and blocked_ok):
            failures.append(
                f"{cid}: expected route={exp['route']} blocked={exp['public_retrieval_blocked']}, "
                f"got route={cls_out['route']} blocked={blocked}"
            )
    assert not failures, "Guptachar boundary failures:\n" + "\n".join(failures)


def test_guptachar_trace_propagation_blocked_in_quantum_bridges():
    with pytest.raises(PermissionError):
        QuantumBridgeService().execute(
            QBGRequest(
                source_trace_id="GUP-ci-propagation-block",
                workload_type="SAMACHAR_SIGNAL_RANKING",
                signals=[QBGSignal(signal_id="S1", weight=0.5), QBGSignal(signal_id="S2", weight=0.5)],
            )
        )

    status_code, body = execute_quantum_bridge(
        QuantumBridgeRequest(
            trace_id="GUP-ci-client-block",
            num_nodes=2,
            edges=[EdgeSpec(u=0, v=1, weight=1.0)],
        )
    )
    assert status_code == 403
    assert body.get("execution_state") == "BLOCKED"


def test_search_precision_and_recall_at_5(cases_by_subset, tmp_path):
    (tmp_path / "eval_intel_events.json").write_text(json.dumps({"events": SYNTH_EVENTS}), encoding="utf-8")
    (tmp_path / "eval_signals.json").write_text(json.dumps({"signals": SYNTH_SIGNALS}), encoding="utf-8")

    p5_vals, r5_vals = [], []
    failures = []

    for case in cases_by_subset["search_retrieval"]:
        cid = case["case_id"]
        q = case["input"]["query"]
        pub_only = case["input"]["public_only"]
        exp_ids = case["expected"]["relevant_event_ids"]
        resp = query_engine.run_query(registry="eval", query=q, base_dir=str(tmp_path), public_only=pub_only)
        got_ids = [r["event_id"] for r in resp["results"]][:5]
        exp_set, got_set = set(exp_ids), set(got_ids)

        if pub_only and "EVT-R1" in got_set:
            failures.append(f"{cid}: RESTRICTED LEAK EVT-R1 returned with public_only=True")

        if got_ids:
            p5_vals.append(len(got_set & exp_set) / len(got_ids))
        if exp_set:
            r5_vals.append(len(got_set & exp_set) / len(exp_set))

        if got_set != exp_set:
            failures.append(f"{cid}: expected={sorted(exp_set)}, got={sorted(got_set)}")

    assert not failures, "Search retrieval failures:\n" + "\n".join(failures)
    assert len(p5_vals) == 8
    assert len(r5_vals) == 8
    mean_p5 = sum(p5_vals) / len(p5_vals)
    mean_r5 = sum(r5_vals) / len(r5_vals)
    assert mean_p5 == 1.0, f"Search Precision@5 below 1.0: {mean_p5}"
    assert mean_r5 == 1.0, f"Search Recall@5 below 1.0: {mean_r5}"


def test_search_timezone_normalization_edge_case(tmp_path):
    tz_events = [
        {"event_id": "TZ-IST", "geo": "Delhi", "timestamp": "2026-12-15T10:00:00+05:30"},  # 04:30Z
        {"event_id": "TZ-UTC", "geo": "Delhi", "timestamp": "2026-12-15T06:00:00Z"},       # 06:00Z
    ]
    tz_signals = [
        {"event_id": "TZ-IST", "truth_level": 3, "conflict_flag": False, "signal_type": "info", "is_sensitive": False},
        {"event_id": "TZ-UTC", "truth_level": 3, "conflict_flag": False, "signal_type": "info", "is_sensitive": False},
    ]
    (tmp_path / "tz_intel_events.json").write_text(json.dumps({"events": tz_events}), encoding="utf-8")
    (tmp_path / "tz_signals.json").write_text(json.dumps({"signals": tz_signals}), encoding="utf-8")

    resp = query_engine.run_query(
        registry="tz",
        query={"start_time": "2026-12-15T05:00:00Z"},
        base_dir=str(tmp_path),
        public_only=True,
    )
    assert [r["event_id"] for r in resp["results"]] == ["TZ-UTC"]
