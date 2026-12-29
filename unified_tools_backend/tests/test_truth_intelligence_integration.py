"""Regression tests for WK-TAN-02 Truth Intelligence Pipeline Integration.

Validates:
- Public /api/v1/intelligence/manual and /api/ingest expose:
  1. source_reliability
  2. event_match
  3. conflict_flags
- Zero duplicate processing across /api/ingest and ManualIntelligenceService.
- Replay HIT/MISS preservation and safe handling of legacy replay records.
- Strict Guptachar restricted-record isolation (direct, indirect, and scorer state).
- Safe handling of missing, malformed, and incomplete inputs.
- Validation against the existing synthetic n=100 evaluation dataset.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

import jwt
import pytest
from fastapi.testclient import TestClient

import main
from analysis.manual_intelligence_service import ManualIntelligenceService
from auth.bhiv_auth import get_jwt_secret
from runtime.output_store import OutputStore
from runtime.replay_store import ReplayStore
from truth_intelligence.event_matcher import EventMatcher
from truth_intelligence.pipeline_integration import (
    TruthIntelligenceConfig,
    TruthIntelligenceLayer,
    filter_public_events,
    format_conflict_flags_output,
    format_event_match_output,
    format_source_reliability_output,
    is_restricted_event_for_public,
    normalize_public_truth_outputs,
)
from truth_intelligence.source_reliability import (
    get_source_metadata,
    update_source_verification,
)
from truth_intelligence.truth_classifier import classify_truth_level

DATASET_PATH = Path(__file__).resolve().parents[2] / "docs" / "intelligence_validation" / "evaluation_dataset.jsonl"


def _auth_headers(*, roles: List[str] | None = None) -> Dict[str, str]:
    token = jwt.encode(
        {
            "user_id": "usr_wk_tan_02",
            "email": "wk-tan-02@blackholeinfiverse.com",
            "roles": roles or ["viewer"],
            "isGuest": False,
            "allowedApps": ["samachar"],
            "lifecycle_status": "ACTIVE",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=15),
        },
        get_jwt_secret(),
        algorithm="HS256",
    )
    return {"Authorization": f"Bearer {token}"}


def _load_dataset_by_subset() -> Dict[str, List[Dict[str, Any]]]:
    subsets: Dict[str, List[Dict[str, Any]]] = {}
    with DATASET_PATH.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            case = json.loads(line)
            subsets.setdefault(case["subset"], []).append(case)
    return subsets


def _assert_truth_outputs_schema(payload: Dict[str, Any]) -> None:
    sr = payload["source_reliability"]
    assert isinstance(sr, dict)
    assert isinstance(sr["source_id"], str) and sr["source_id"]
    assert isinstance(sr["reliability_score"], (int, float))
    assert 0.0 <= sr["reliability_score"] <= 1.0
    assert isinstance(sr["average_reliability_score"], (int, float))
    assert 0.0 <= sr["average_reliability_score"] <= 1.0
    assert sr["reliability_tier"] in {"VERY_HIGH", "HIGH", "MEDIUM", "LOW", "VERY_LOW"}
    assert isinstance(sr["is_reliable"], bool)
    assert isinstance(sr["citation_count"], int) and sr["citation_count"] >= 0
    assert isinstance(sr["sources"], dict)

    em = payload["event_match"]
    assert isinstance(em, dict)
    assert isinstance(em["is_matched"], bool)
    assert isinstance(em["matched_group_count"], int) and em["matched_group_count"] >= 0
    assert isinstance(em["matched_event_count"], int) and em["matched_event_count"] >= 0
    assert isinstance(em["groups"], list)
    for group in em["groups"]:
        assert set(group.keys()) == {"group_id", "event_count", "match_score", "match_reasons"}

    cf = payload["conflict_flags"]
    assert isinstance(cf, dict)
    assert isinstance(cf["conflict_flag"], bool)
    assert cf["has_conflict"] == cf["conflict_flag"]
    assert isinstance(cf["conflict_types"], list)
    assert isinstance(cf["conflicting_fields"], list)
    assert isinstance(cf["conflict_count"], int) and cf["conflict_count"] >= 0
    assert isinstance(cf["conflicting_event_count"], int) and cf["conflicting_event_count"] >= 0


@pytest.fixture(autouse=True)
def _isolate_replay_store_for_all_tests(tmp_path, monkeypatch):
    replay_db = tmp_path / "autouse_replay_store.db"
    monkeypatch.setenv("SAMACHAR_REPLAY_DB_PATH", str(replay_db))
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(tmp_path / "autouse_outputs"))
    monkeypatch.delenv("REPLAY_STORE_PATH", raising=False)
    monkeypatch.setattr(ReplayStore, "_records", {})
    monkeypatch.setattr(ReplayStore, "_loaded_path", None)
    ReplayStore.clear()
    yield
    ReplayStore.clear()


@pytest.fixture
def isolated_client(tmp_path, monkeypatch):
    class FixtureBucket:
        def store_artifact(self, metadata):
            return {"artifact_id": "fixture-wk-tan-02"}

    uploads = tmp_path / "uploads"
    uploads.mkdir()
    outputs = tmp_path / "public_outputs"
    gup_outputs = tmp_path / "guptachar_outputs"
    replay_db = tmp_path / "replay_store.db"

    monkeypatch.setenv("SAMACHAR_UPLOAD_TEMP_DIR", str(uploads))
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(outputs))
    monkeypatch.setenv("GUPTACHAR_STORAGE_ROOT", str(gup_outputs))
    monkeypatch.setenv("SAMACHAR_REPLAY_DB_PATH", str(replay_db))
    monkeypatch.delenv("REPLAY_STORE_PATH", raising=False)
    monkeypatch.setattr(ReplayStore, "_records", {})
    monkeypatch.setattr(ReplayStore, "_loaded_path", None)
    monkeypatch.setattr("main.BucketClient", FixtureBucket)

    ReplayStore.clear()
    yield TestClient(main.app, headers=_auth_headers()), tmp_path
    ReplayStore.clear()
    assert list(uploads.iterdir()) == []


def test_manual_endpoint_exposes_truth_intelligence_outputs(isolated_client):
    client, _ = isolated_client
    resp = client.post(
        "/api/v1/intelligence/manual",
        json={
            "content": "Parliament passed a digital policy bill in Delhi on December 12, 2026.",
            "source": "reuters",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    _assert_truth_outputs_schema(body)
    assert body["source_reliability"]["source_id"] == "reuters"
    assert body["source_reliability"]["citation_count"] == 1
    assert body["source_reliability"]["sources"]["reuters"]["reliability_score"] == 0.68
    assert body["event_match"]["is_matched"] is False
    assert body["conflict_flags"]["conflict_flag"] is False
    assert "truth_intelligence" in body
    assert "truth_classification" in body["truth_intelligence"]
    assert "Truth Intelligence" in body["processing_trace"]["steps"]


def test_source_reliability_domain_boundary_matching():
    """Ensure short keys like 'ap'/'un'/'ie' never inflate unrelated source names."""
    assert get_source_metadata({"source_id": "text_adapter", "source_url": "text_adapter"})["reliability_score"] == 0.46
    assert get_source_metadata({"source_id": "markdown_adapter", "source_url": "markdown_adapter"})["reliability_score"] == 0.46
    assert get_source_metadata({"source_id": "fakereuters", "source_url": "https://fakereuters.com/news"})["reliability_score"] == 0.46
    assert get_source_metadata({"source_id": "phish_reuters", "source_url": "https://reuters.com.evil.example/phish"})["reliability_score"] == 0.46
    assert get_source_metadata({"source_id": "country_blog", "source_url": "https://countrynews.example"})["reliability_score"] == 0.46
    assert get_source_metadata({"source_id": "pib_check", "source_url": "https://www.pib.gov.in/release"})["reliability_score"] == 0.68
    assert get_source_metadata({"source_id": "reuters_check", "source_url": "https://www.reuters.com/world"})["reliability_score"] == 0.68
    assert get_source_metadata({"source_id": "imd_check", "source_url": "https://imd.gov.in/forecast"})["reliability_score"] == 0.66


@pytest.mark.parametrize(
    ("filename", "raw_bytes", "content_type"),
    [
        ("report.txt", b"Government policy report issued in Delhi.", "text/plain"),
        ("update.md", b"# Update\n\nNew cybersecurity software release.", "text/markdown"),
        ("event.json", b'{"title":"Port Alert","geo":"Mumbai","status":"active"}', "application/json"),
        ("events.csv", b"title,geo,category\nFlood Alert,Odisha,Environment\n", "text/csv"),
    ],
)
def test_ingest_endpoint_exposes_truth_intelligence_outputs_and_persists(
    isolated_client, filename, raw_bytes, content_type
):
    client, tmp_path = isolated_client
    resp = client.post("/api/ingest", files={"file": (filename, raw_bytes, content_type)})
    assert resp.status_code == 200, resp.text
    body = resp.json()

    _assert_truth_outputs_schema(body)
    _assert_truth_outputs_schema(body["canonical_intelligence"])
    assert body["source_reliability"] == body["canonical_intelligence"]["source_reliability"]
    assert body["event_match"] == body["canonical_intelligence"]["event_match"]
    assert body["conflict_flags"] == body["canonical_intelligence"]["conflict_flags"]
    assert body["canonical_intelligence"]["classification"]["route"] == "samachar"

    stored, _ = OutputStore(str(tmp_path / "public_outputs")).read_by_trace_id(body["trace_id"])
    assert stored["source_reliability"] == body["source_reliability"]
    assert stored["event_match"] == body["event_match"]
    assert stored["conflict_flags"] == body["conflict_flags"]


def test_ingest_and_manual_avoid_duplicate_truth_processing(isolated_client, monkeypatch):
    client, _ = isolated_client
    call_count = 0
    original = TruthIntelligenceLayer.get_truth_signals

    def spy(self, *args, **kwargs):
        nonlocal call_count
        call_count += 1
        return original(self, *args, **kwargs)

    monkeypatch.setattr(TruthIntelligenceLayer, "get_truth_signals", spy)

    first = client.post("/api/ingest", files={"file": ("once.txt", b"Unique policy notice in Pune.", "text/plain")})
    assert first.status_code == 200
    assert call_count == 1

    # Replay HIT must not re-invoke TruthIntelligenceLayer
    second = client.post("/api/ingest", files={"file": ("once.txt", b"Unique policy notice in Pune.", "text/plain")})
    assert second.status_code == 200
    assert second.json()["canonical_intelligence"]["replay"]["status"] == "HIT"
    assert call_count == 1
    _assert_truth_outputs_schema(second.json())


def test_legacy_replay_record_missing_truth_outputs_is_normalized(isolated_client):
    client, _ = isolated_client
    content = "Legacy replay content for Delhi briefing."
    source = "operator"
    import hashlib

    fp = "sha256:" + hashlib.sha256(content.encode("utf-8")).hexdigest()
    legacy_result = {
        "schema_version": "1.0.0",
        "trace_id": "SAM-legacy-001",
        "timestamp": "2026-12-20T00:00:00+00:00",
        "source": {"input_type": "manual", "source_system": "samachar", "submitted_by": source},
        "provenance": {"origin": "operator_manual", "input_fingerprint": fp},
        "intelligence": {"validated_entities": {}, "classification": {}, "evidence": [], "confidence": {}},
        "processing_trace": {"status": "SUCCESS", "steps": ["Manual Ingestion"]},
        "downstream": {"target_system": "svacs", "ready_for_processing": True},
        "replay": {"status": "MISS", "input_fingerprint": fp, "original_trace_id": "SAM-legacy-001"},
        "errors": [],
    }
    ReplayStore.save(
        input_fingerprint=fp,
        trace_id="SAM-legacy-001",
        input_type="manual",
        schema_version="1.0.0",
        result=legacy_result,
        scope=("manual", "public", source),
    )

    resp = client.post("/api/v1/intelligence/manual", json={"content": content, "source": source})
    assert resp.status_code == 200
    body = resp.json()
    assert body["replay"]["status"] == "HIT"
    _assert_truth_outputs_schema(body)


def test_public_endpoints_keep_authentication_enforced():
    unauth = TestClient(main.app)
    assert unauth.post("/api/v1/intelligence/manual", json={"content": "hello"}).status_code == 401
    assert unauth.post("/api/ingest", files={"file": ("a.txt", b"hello", "text/plain")}).status_code == 401


def test_all_restricted_dataset_fixtures_blocked_by_truth_layer():
    subsets = _load_dataset_by_subset()
    failures = []
    for case in subsets["synthetic_restricted"]:
        inp = case["input"]
        if not is_restricted_event_for_public(inp, require_explicit_public=True):
            failures.append(case["case_id"])
    assert not failures, f"Restricted fixtures not blocked: {failures}"
    assert filter_public_events([c["input"] for c in subsets["synthetic_restricted"]]) == []


def test_indirect_restricted_records_cannot_leak_into_public_truth_outputs():
    public_event = {
        "event_id": "PUB-EVT-001",
        "trace_id": "SAM-PUB-001",
        "registry_reference_id": "REG-SHARED",
        "title": "Port alert in Mumbai",
        "content": "Cargo operations updated at Mumbai port.",
        "location": "Mumbai",
        "timestamp": "2026-12-15T10:00:00Z",
        "status": "confirmed",
        "sources": [{"source_id": "reuters", "source_url": "reuters.com", "source_type": "news_agency"}],
        "classification": {"route": "samachar", "sensitivity_level": "public", "is_sensitive": False, "truth_level": 3},
    }
    restricted_sibling = {
        "event_id": "GUP-EVT-999",
        "trace_id": "GUP-SECRET-999",
        "registry_reference_id": "REG-SHARED",
        "title": "Port alert in Mumbai",
        "content": "TOP_SECRET_GUPTACHAR_PAYLOAD_DO_NOT_LEAK",
        "summary": "TOP_SECRET_GUPTACHAR_SUMMARY_DO_NOT_LEAK",
        "location": "Mumbai",
        "timestamp": "2026-12-15T10:05:00Z",
        "status": "denied",  # Would trigger false conflict if leaked
        "sources": [{"source_id": "GUP-SRC-INTERNAL", "is_institutional": True}],
        "classification": {
            "route": "guptachar",
            "sensitivity_level": "restricted",
            "is_sensitive": True,
            "truth_level": 4,
            "ingested_by": "secret-agent-007",
        },
    }
    nested_unmarked_secret = {
        "event_id": "SAM-UNCLASSIFIED-999",
        "registry_reference_id": "REG-SHARED",
        "content": "UNCLASSIFIED_FAIL_CLOSED_DO_NOT_LEAK",
        "location": "Mumbai",
        "timestamp": "2026-12-15T10:06:00Z",
        "status": "denied",
    }

    layer = TruthIntelligenceLayer(TruthIntelligenceConfig(public_only=True))
    signals = layer.get_truth_signals(
        public_event,
        [public_event, restricted_sibling, nested_unmarked_secret],
        registry_id="REG-SHARED",
    )
    serialized = json.dumps(signals)
    assert "TOP_SECRET_GUPTACHAR_PAYLOAD_DO_NOT_LEAK" not in serialized
    assert "TOP_SECRET_GUPTACHAR_SUMMARY_DO_NOT_LEAK" not in serialized
    assert "UNCLASSIFIED_FAIL_CLOSED_DO_NOT_LEAK" not in serialized
    assert "GUP-SECRET-999" not in serialized
    assert "GUP-SRC-INTERNAL" not in serialized
    assert "secret-agent-007" not in serialized

    assert signals["event_matching"]["is_matched"] is False
    assert signals["conflict_detection"]["conflict_flag"] is False
    assert "reuters" in signals["source_reliability"]

    # Primary restricted event must be rejected in public_only mode
    with pytest.raises(PermissionError):
        layer.get_truth_signals(restricted_sibling, [restricted_sibling], public_only=True)


def test_public_event_match_projects_no_raw_content_or_internal_metadata():
    ev1 = {
        "event_id": "PUB-M1",
        "trace_id": "SAM-M1",
        "title": "Port alert Mumbai",
        "content": "RAW_CONTENT_MARKER_ALPHA",
        "location": "Mumbai",
        "timestamp": "2026-12-15T10:00:00Z",
        "entities": ["Mumbai", "Port", "Alert"],
        "sources": [{"source_id": "reuters"}],
        "classification": {"route": "samachar", "sensitivity_level": "public", "is_sensitive": False, "truth_level": 2},
    }
    ev2 = {
        "event_id": "PUB-M2",
        "trace_id": "SAM-M2",
        "title": "Port alert Mumbai update",
        "content": "RAW_CONTENT_MARKER_BETA",
        "location": "Mumbai",
        "timestamp": "2026-12-15T11:00:00Z",
        "entities": ["Mumbai", "Port", "Alert"],
        "sources": [{"source_id": "bbc"}],
        "classification": {"route": "samachar", "sensitivity_level": "public", "is_sensitive": False, "truth_level": 2},
    }
    layer = TruthIntelligenceLayer(TruthIntelligenceConfig(public_only=True))
    signals = layer.get_truth_signals(ev1, [ev1, ev2])
    em = format_event_match_output(signals["event_matching"])
    assert em["is_matched"] is True
    assert em["matched_group_count"] == 1
    assert em["matched_event_count"] == 2
    serialized = json.dumps(em)
    assert "RAW_CONTENT_MARKER_ALPHA" not in serialized
    assert "RAW_CONTENT_MARKER_BETA" not in serialized
    assert "canonical_event" not in serialized


def test_scorer_state_isolated_from_guptachar_and_global_mutations():
    sid = "isolated_shared_wire_test"
    # Mutate global scorer as if a restricted Guptachar call updated verification history
    update_source_verification(sid, False)
    update_source_verification(sid, False)
    global_meta = get_source_metadata({"source_id": sid}, sid)
    assert global_meta["citation_count"] >= 1
    assert global_meta["false_reports"] >= 2

    service = ManualIntelligenceService()
    res = service.process(content="Public maritime update in Kochi.", source=sid)
    public_meta = res["source_reliability"]["sources"][sid]
    assert public_meta["citation_count"] == 1
    assert public_meta["false_reports"] == 0
    assert public_meta["verified_reports"] == 0


def test_public_endpoints_fail_closed_if_service_returns_restricted(isolated_client, monkeypatch):
    client, _ = isolated_client

    def fake_restricted(*args, **kwargs):
        return {
            "trace_id": "GUP-MUST-BLOCK-001",
            "classification": {"route": "guptachar", "sensitivity_level": "restricted", "is_sensitive": True},
            "summary": "RESTRICTED_LEAK_ATTEMPT",
        }

    monkeypatch.setattr(ManualIntelligenceService, "process", fake_restricted)

    manual_resp = client.post("/api/v1/intelligence/manual", json={"content": "test"})
    assert manual_resp.status_code == 403
    assert "RESTRICTED_LEAK_ATTEMPT" not in manual_resp.text

    ingest_resp = client.post("/api/ingest", files={"file": ("x.txt", b"test", "text/plain")})
    assert ingest_resp.status_code == 403
    assert "RESTRICTED_LEAK_ATTEMPT" not in ingest_resp.text


def test_malformed_and_incomplete_inputs_handled_safely(monkeypatch):
    assert classify_truth_level(["bad", None, {"authority_score": "high"}, {"authority_score": float("nan")}]) == 0
    sr = format_source_reliability_output({"bad": "val", "GUP-leak": {"reliability_score": 1.0}, "ok": {"reliability_score": float("nan"), "citation_count": -5}})
    assert "GUP-leak" not in sr["sources"]
    assert sr["sources"]["ok"]["reliability_score"] == 0.0
    assert sr["sources"]["ok"]["citation_count"] == 0

    assert format_event_match_output("not-a-dict")["is_matched"] is False
    assert format_conflict_flags_output(None)["conflict_flag"] is False
    normalized = normalize_public_truth_outputs("corrupted-payload", default_source_id="fallback")
    assert normalized["source_reliability"]["source_id"] == "fallback"
    assert normalized["event_match"]["is_matched"] is False
    assert normalized["conflict_flags"]["conflict_flag"] is False

    layer = TruthIntelligenceLayer(TruthIntelligenceConfig(public_only=True))
    signals = layer.get_truth_signals(
        {"event_id": "SAM-MAL", "sources": ["not-a-dict", {"source_id": "bad", "authority_score": "abc", "source_type": None, "url": 123}]},
        ["not-a-dict", None],
    )
    assert signals["source_reliability"]["bad"]["reliability_score"] >= 0.0
    assert signals["conflict_detection"]["conflict_flag"] is False

    service = ManualIntelligenceService()
    monkeypatch.setattr(service, "_process_intelligence_text", lambda content: None)
    out = service.process(content="Safe handling test", source="operator")
    _assert_truth_outputs_schema(out)


def test_event_matcher_score_and_mixed_timezone_regression():
    matcher = EventMatcher(time_window_hours=24)
    events = [
        {"event_id": "E1", "location": "Mumbai", "timestamp": "2026-12-15T10:00:00+05:30", "entities": ["port", "alert", "mumbai"]},
        {"event_id": "E2", "location": "Mumbai", "timestamp": "2026-12-15T05:30:00Z", "entities": ["port", "alert", "mumbai"]},
        {"event_id": "E3", "location": "Paris", "timestamp": "2026-12-28T00:00:00Z", "entities": ["opera", "concert"]},
    ]
    groups = matcher.match_events(events)
    assert len(groups) == 1
    assert len(groups[0].matched_events) == 2
    assert groups[0].match_score >= 0.5
    assert "time_proximity" in groups[0].match_reasons


def test_synthetic_n100_dataset_truth_pipeline_validation(isolated_client):
    client, _ = isolated_client
    subsets = _load_dataset_by_subset()

    # 1. All 25 public_news cases pass through ManualIntelligenceService with valid 3 outputs
    pub_service = ManualIntelligenceService()
    for case in subsets["public_news"]:
        inp = case["input"]
        text = f"{inp['title']}. {inp['content']}"
        out = pub_service.process(content=text, source=inp["source"])
        _assert_truth_outputs_schema(out)
        assert out["source_reliability"]["source_id"] == inp["source"]

    # 2. All 15 synthetic_restricted cases blocked in public_only mode
    assert filter_public_events([c["input"] for c in subsets["synthetic_restricted"]]) == []

    # 3. Conflicting cases (CON-001..CON-010 excluding CON-006 dedup-only case)
    layer = TruthIntelligenceLayer(TruthIntelligenceConfig(public_only=True))
    for case in subsets["conflicting"]:
        inp = case["input"]
        if inp["kind"] == "conflicting_duplicate_id_excluded":
            continue
        reg_id = inp["registry_reference_id"]
        pub_cls = {"route": "samachar", "sensitivity_level": "public", "is_sensitive": False, "truth_level": 3}
        ev_a = {"event_id": f"{case['case_id']}-A", "registry_reference_id": reg_id, "classification": pub_cls, **inp["event_a"]}
        ev_b = {"event_id": f"{case['case_id']}-B", "registry_reference_id": reg_id, "classification": pub_cls, **inp["event_b"]}
        signals = layer.get_truth_signals(ev_a, [ev_a, ev_b], registry_id=reg_id)
        cf = format_conflict_flags_output(signals["conflict_detection"])
        assert cf["conflict_flag"] == case["expected"]["conflict_expected"], f"{case['case_id']}: {cf}"

    # 4. Valid multimodal docs pass /api/ingest with all 3 outputs
    for case in subsets["multimodal_docs_geo"]:
        inp = case["input"]
        if inp["kind"] in {"text", "markdown", "json", "csv"}:
            resp = client.post("/api/ingest", files={"file": (inp["filename"], inp["content"].encode("utf-8"), "application/octet-stream")})
            assert resp.status_code == 200, f"{case['case_id']}: {resp.text}"
            _assert_truth_outputs_schema(resp.json())
