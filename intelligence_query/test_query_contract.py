import json
from pathlib import Path

from intelligence_query.query_engine import join_events_signals, run_query
from intelligence_query.validate_query_outputs import validate_expected_file


DEMO_DATA = Path(__file__).parent / "data"


def test_public_query_filters_guptachar_before_building_response():
    internal = run_query("demo", {}, DEMO_DATA)
    assert internal["route"] == "guptachar"
    assert [row["route"] for row in internal["results"]] == [
        "samachar", "samachar", "guptachar", "guptachar"
    ]

    public = run_query("demo", {}, DEMO_DATA, public_only=True)
    expected_ids = ["evt_demo_001", "evt_demo_002"]
    assert [row["event_id"] for row in public["results"]] == expected_ids
    assert [row["event_id"] for row in public["signals"]] == expected_ids
    assert public["summary"] == public["tts_text"]
    assert public["summary"] == "2 events detected in Punjab with highest signal critical and 1 conflict."
    assert public["route"] == "samachar"

    restricted_region = run_query("demo", {"geo": "Maharashtra"}, DEMO_DATA, public_only=True)
    assert restricted_region["results"] == restricted_region["signals"] == []
    assert restricted_region["summary"] == "0 events detected."


def test_join_excludes_incomplete_and_ambiguous_records_independent_of_order():
    event = {"event_id": "sample", "timestamp": "2026-12-08T00:00:00Z", "geo": "Test Region"}
    signal = {
        "event_id": "sample", "truth_level": "3", "conflict_flag": "no",
        "signal_type": "high", "is_sensitive": "false",
    }
    assert len(join_events_signals([event, event.copy()], [signal, signal.copy()])) == 1
    assert join_events_signals([event], [{**signal, "is_sensitive": None}]) == []
    assert join_events_signals([event], [{**signal, "truth_level": True}]) == []
    assert join_events_signals([{**event, "geo": None}], [signal]) == []

    conflicting_signals = [signal, {**signal, "is_sensitive": True}]
    assert join_events_signals([event], conflicting_signals) == []
    assert join_events_signals([event], list(reversed(conflicting_signals))) == []
    assert join_events_signals([event, {**event, "geo": "Another Region"}], [signal]) == []


def test_output_validator_detects_signal_drift_and_legacy_flags(tmp_path):
    output = run_query("demo", {"geo": "Punjab"}, DEMO_DATA, public_only=True)
    output["results"][0]["is_sensitive"] = "false"
    output["signals"][0]["is_sensitive"] = "false"
    expected = tmp_path / "expected.json"

    def write_output():
        expected.write_text(json.dumps({"registry": "demo", "outputs": [output]}), encoding="utf-8")

    write_output()
    assert validate_expected_file(expected) == (True, [])

    output["results"][0]["route"] = []
    output["signals"][0]["truth_level"] = 2
    output["tts_text"] = "Different summary"
    write_output()
    valid, errors = validate_expected_file(expected)
    assert not valid
    assert any("route mismatch" in error for error in errors)
    assert any("ordered result projection" in error for error in errors)
    assert any("tts_text" in error for error in errors)


def test_filter_events_normalizes_mixed_timezones_and_rejects_empty_ts(tmp_path):
    events = [
        {"event_id": "TZ-IST", "geo": "Delhi", "timestamp": "2026-12-15T10:00:00+05:30"},  # 04:30Z
        {"event_id": "TZ-UTC", "geo": "Delhi", "timestamp": "2026-12-15T06:00:00Z"},       # 06:00Z
    ]
    signals = [
        {"event_id": "TZ-IST", "truth_level": 3, "conflict_flag": False, "signal_type": "info", "is_sensitive": False},
        {"event_id": "TZ-UTC", "truth_level": 3, "conflict_flag": False, "signal_type": "info", "is_sensitive": False},
    ]
    (tmp_path / "tz_intel_events.json").write_text(json.dumps({"events": events}), encoding="utf-8")
    (tmp_path / "tz_signals.json").write_text(json.dumps({"signals": signals}), encoding="utf-8")

    resp = run_query("tz", {"start_time": "2026-12-15T05:00:00Z"}, str(tmp_path), public_only=True)
    assert [r["event_id"] for r in resp["results"]] == ["TZ-UTC"]

    from intelligence_query.query_engine import filter_events
    assert filter_events([{"event_id": "NO-TS", "timestamp": ""}], start_time="2026-12-15T00:00:00Z") == []
