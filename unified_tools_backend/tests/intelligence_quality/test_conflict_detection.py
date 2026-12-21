"""CI-runnable tests for conflicting-source detection, including CON-005, CON-007, and CON-008 regressions.

Test type: Unit tests (no external services).
Dataset coverage: CON-001..CON-010.
"""

from __future__ import annotations

import pytest

from intelligence_query import query_engine
from truth_intelligence.conflict_detector import ConflictDetector, ConflictType


def test_conflicting_source_dataset_all_pass(cases_by_subset):
    detector = ConflictDetector()
    failures = []

    for case in cases_by_subset["conflicting"]:
        cid = case["case_id"]
        inp = case["input"]
        kind = inp["kind"]
        reg_id = inp["registry_reference_id"]
        ev_a = {"event_id": f"{cid}-A", "registry_reference_id": reg_id, **inp["event_a"]}
        ev_b = {"event_id": f"{cid}-B", "registry_reference_id": reg_id, **inp["event_b"]}

        if kind == "conflicting_duplicate_id_excluded":
            ev_b["event_id"] = ev_a["event_id"]
            uniq = query_engine._unique_records_by_event_id([ev_a, ev_b])
            detected = len(uniq) == 0
        else:
            detected = bool(detector.detect_conflicts(reg_id, [ev_a, ev_b]))

        expected = case["expected"]["conflict_expected"]
        if detected != expected:
            details = detector.detect_conflicts_with_details(reg_id, [ev_a, ev_b])
            failures.append(f"{cid} ({kind}): expected={expected}, actual={detected}, details={details}")

    assert not failures, "Conflicting-source detection failures:\n" + "\n".join(failures)


def test_con_005_location_conflict_and_normalization():
    detector = ConflictDetector()
    details = detector.detect_conflicts_with_details(
        "REG-LOC",
        [
            {"event_id": "A", "registry_reference_id": "REG-LOC", "location": "Delhi", "source": "wire_a"},
            {"event_id": "B", "registry_reference_id": "REG-LOC", "location": "Mumbai", "source": "wire_b"},
        ],
    )
    assert details["conflict_flag"] is True
    assert ConflictType.LOCATION_INCONSISTENCY.value in details["conflict_types"]
    assert "location" in details["conflicting_fields"]

    # geo field conflict
    geo_details = detector.detect_conflicts_with_details(
        "REG-GEO",
        [
            {"event_id": "A", "registry_reference_id": "REG-GEO", "geo": "Pune"},
            {"event_id": "B", "registry_reference_id": "REG-GEO", "geo": "Nagpur"},
        ],
    )
    assert geo_details["conflict_flag"] is True
    assert "geo" in geo_details["conflicting_fields"]

    # Same location with casing/whitespace differences or missing field must NOT trigger false conflict
    assert detector.detect_conflicts(
        "REG-LOC-OK",
        [
            {"event_id": "A", "registry_reference_id": "REG-LOC-OK", "location": "  Delhi  "},
            {"event_id": "B", "registry_reference_id": "REG-LOC-OK", "location": "delhi"},
            {"event_id": "C", "registry_reference_id": "REG-LOC-OK", "location": None},
        ],
    ) is False


@pytest.mark.parametrize(
    "pred_a,pred_b,expected_conflict",
    [
        ("normal", "above normal", True),
        ("normal", "above-normal", True),
        ("normal", "above_normal", True),
        ("normal", "below normal", True),
        ("normal", "drought", True),
        ("above normal", "below normal", True),
        ("normal", "normal", False),
        ("Normal", "  normal ", False),
    ],
)
def test_con_007_semantic_prediction_normalization(pred_a, pred_b, expected_conflict):
    detector = ConflictDetector()
    details = detector.detect_conflicts_with_details(
        "REG-SEM",
        [
            {"event_id": "A", "registry_reference_id": "REG-SEM", "prediction": pred_a},
            {"event_id": "B", "registry_reference_id": "REG-SEM", "prediction": pred_b},
        ],
    )
    assert details["conflict_flag"] is expected_conflict, f"{pred_a!r} vs {pred_b!r}: {details}"
    if expected_conflict:
        assert ConflictType.SEMANTIC_CONTRADICTION.value in details["conflict_types"]


def test_con_008_temporal_conflict_across_distinct_events():
    detector = ConflictDetector()
    details = detector.detect_conflicts_with_details(
        "REG-DATE",
        [
            {"event_id": "A", "registry_reference_id": "REG-DATE", "event_date": "2026-12-10", "source": "wire_a"},
            {"event_id": "B", "registry_reference_id": "REG-DATE", "event_date": "2026-12-18", "source": "wire_b"},
        ],
    )
    assert details["conflict_flag"] is True
    assert ConflictType.TIMELINE_INCONSISTENCY.value in details["conflict_types"]
    assert "event_date" in details["conflicting_fields"]

    # Same event_date in date vs ISO timestamp format must NOT trigger false conflict
    assert detector.detect_conflicts(
        "REG-DATE-SAME",
        [
            {"event_id": "A", "registry_reference_id": "REG-DATE-SAME", "event_date": "2026-12-10"},
            {"event_id": "B", "registry_reference_id": "REG-DATE-SAME", "event_date": "2026-12-10T00:00:00Z"},
        ],
    ) is False

    # Different event_time values across events DO conflict
    time_details = detector.detect_conflicts_with_details(
        "REG-TIME",
        [
            {"event_id": "A", "registry_reference_id": "REG-TIME", "event_time": "2026-12-10T09:00:00Z"},
            {"event_id": "B", "registry_reference_id": "REG-TIME", "event_time": "2026-12-10T15:00:00Z"},
        ],
    )
    assert time_details["conflict_flag"] is True
    assert "event_time" in time_details["conflicting_fields"]


def test_preserves_legitimate_source_distinctions_without_false_conflict():
    detector = ConflictDetector()
    events = [
        {
            "event_id": "SRC-1",
            "registry_reference_id": "REG-CORROB",
            "source": "reuters",
            "location": "Kolkata",
            "event_date": "2026-12-10",
            "published_at": "2026-12-10T08:00:00Z",
            "timestamp": "2026-12-10T08:05:00Z",
            "prediction": "normal",
        },
        {
            "event_id": "SRC-2",
            "registry_reference_id": "REG-CORROB",
            "source": "pti",
            "location": "Kolkata",
            "event_date": "2026-12-10",
            "published_at": "2026-12-10T12:30:00Z",
            "timestamp": "2026-12-10T12:35:00Z",
            "prediction": "normal",
        },
    ]
    assert detector.detect_conflicts("REG-CORROB", events) is False
