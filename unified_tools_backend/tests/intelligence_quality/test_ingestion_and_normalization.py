"""CI-runnable tests for data ingestion correctness, deduplication, text normalization, and MAL-003.

Test type: Unit / local component integration tests (no external services).
Dataset coverage: DUP-001..DUP-010, MAL-001..MAL-010, MM-001..MM-009 (excluding live Vision MM-010), ML-001..ML-010.
"""

from __future__ import annotations

import hashlib
from unittest.mock import Mock

import pytest
try:
    from bs4 import BeautifulSoup
except ImportError:  # minimal CI environment without beautifulsoup4
    BeautifulSoup = None

from analysis.classification_engine import ClassificationEngine
from analysis.manual_intelligence_service import ManualIntelligenceService
from analysis.news_intelligence_service import NewsIntelligenceService
from analysis.satellite_intelligence_service import SatelliteIntelligenceService
from analysis.vision_intelligence_service import VisionIntelligenceService
from geo_normalizer import GeoNormalizer
try:
    from ingestion.adapters.document_pdf_adapter import DocumentPdfAdapter
except ImportError:  # minimal CI environment without pypdf
    DocumentPdfAdapter = None
from ingestion.adapters.markdown_adapter import MarkdownAdapter
from ingestion.adapters.structured_adapter import StructuredAdapter
from ingestion.adapters.text_adapter import TextAdapter
from intelligence_query import query_engine
from runtime.replay_store import ReplayStore
from source_hash_generator import normalize_dedup_key


@pytest.fixture(autouse=True)
def _isolate_replay_store(tmp_path, monkeypatch):
    """Redirect ReplayStore persistence and env config away from local/prod state."""
    replay_file = tmp_path / "replay_store.json"
    replay_db = tmp_path / "replay_store.db"
    output_root = tmp_path / "output"
    monkeypatch.setenv("REPLAY_STORE_PATH", str(replay_file))
    monkeypatch.setenv("SAMACHAR_REPLAY_DB_PATH", str(replay_db))
    monkeypatch.setenv("OUTPUT_STORAGE_ROOT", str(output_root))
    monkeypatch.setattr(ReplayStore, "_records", {})
    monkeypatch.setattr(ReplayStore, "_loaded_path", None)
    ReplayStore.clear()
    yield
    ReplayStore.clear()


def test_dataset_composition_integrity(evaluation_cases, cases_by_subset):
    expected_counts = {
        "public_news": 25,
        "synthetic_restricted": 15,
        "duplicates": 10,
        "malformed": 10,
        "conflicting": 10,
        "multilingual": 10,
        "multimodal_docs_geo": 10,
        "search_retrieval": 10,
    }
    actual_counts = {k: len(v) for k, v in cases_by_subset.items()}
    assert actual_counts == expected_counts, f"Dataset subset counts drifted: {actual_counts}"
    assert len(evaluation_cases) == 100


def test_malformed_cases_all_pass(cases_by_subset):
    nis = NewsIntelligenceService()
    sat = SatelliteIntelligenceService()
    failures = []

    for case in cases_by_subset["malformed"]:
        cid = case["case_id"]
        inp = case["input"]
        kind = case["expected"]["kind"]
        expect_error = case["expected"]["expect_error"]
        errored = False
        ok = False
        detail = ""

        try:
            if kind in ("empty_text", "whitespace_only"):
                TextAdapter.extract(inp["content"].encode("utf-8"), "empty.txt")
                detail = "accepted empty/whitespace text"
            elif kind == "missing_title_and_source":
                nis.process({
                    "title": inp.get("title"),
                    "source": inp.get("source"),
                    "content": inp["content"],
                    "publication_date": "",
                })
                detail = "accepted record missing both title and source"
            elif kind in ("invalid_timestamp", "naive_timestamp_no_tz"):
                sat.process(feed_id=inp["feed_id"], timestamp_utc=inp["timestamp_utc"])
                detail = "accepted invalid/naive satellite timestamp"
            elif kind == "invalid_coordinates":
                geo = GeoNormalizer.normalize_location(inp["location"])
                valid = GeoNormalizer.validate_geo_normalized(
                    {"country_code": "IN", "lat": inp["lat"], "lon": inp["lon"], "confidence": 0.9}
                )
                ok = (geo is None) and (valid is False)
                detail = f"geo={geo!r}, valid={valid!r}"
            elif kind == "html_and_whitespace":
                if BeautifulSoup is None:
                    ok = True
                    detail = "skipped bs4 check (beautifulsoup4 not installed)"
                else:
                    cleaned = " ".join(BeautifulSoup(inp["title"], "html.parser").get_text(" ").split())
                    ok = "<script>" not in cleaned and "<b>" not in cleaned and "Breaking News" in cleaned
                    detail = f"cleaned={cleaned!r}"
            elif kind == "binary_control_chars":
                ent = nis.extractor.extract(inp["content"])
                ok = isinstance(ent, dict) and set(ent.keys()) >= {"names", "organizations", "locations", "dates"}
                detail = f"entities={ent!r}"
            elif kind == "malformed_json":
                StructuredAdapter.extract_json(inp["raw_bytes"].encode("utf-8"), "bad.json")
                detail = "accepted malformed JSON"
            elif kind == "empty_csv_bytes":
                StructuredAdapter.extract_csv(inp["raw_bytes"].encode("utf-8"), "empty.csv")
                detail = "accepted empty CSV"
            else:
                pytest.fail(f"Unhandled malformed case kind: {kind} ({cid})")
        except ValueError as exc:
            errored = True
            ok = expect_error
            detail = f"ValueError: {exc}"

        if expect_error and not errored and kind != "invalid_coordinates":
            ok = False
        if not ok:
            failures.append(f"{cid} ({kind}): {detail}")

    assert not failures, "Malformed input validation failures:\n" + "\n".join(failures)


@pytest.mark.parametrize(
    "payload",
    [
        {"title": None, "source": None, "content": "Body only"},
        {"title": "", "source": "", "content": "Body only"},
        {"title": "   \t\n", "source": "   ", "content": "Body only"},
        {"content": "Body with omitted metadata keys"},
    ],
)
def test_mal_003_rejects_missing_both_title_and_source(payload):
    nis = NewsIntelligenceService()
    with pytest.raises(ValueError, match="missing both 'title' and 'source'"):
        nis.process(payload)


@pytest.mark.parametrize(
    "payload,expected_source",
    [
        ({"title": "Valid Headline Only", "source": None, "content": "Parliament passed a policy bill."}, None),
        ({"title": "", "source": "reuters", "content": "Markets opened higher on strong growth."}, "reuters"),
        ({"title": None, "source_url": "https://example.org/news", "content": "Cyclone alert issued."}, "https://example.org/news"),
        ({"title": "   ", "url": "https://example.org/story", "content": "University exam update."}, "https://example.org/story"),
    ],
)
def test_mal_003_preserves_records_with_title_or_source(payload, expected_source):
    nis = NewsIntelligenceService()
    result = nis.process(payload)
    assert result["processing_trace"]["status"] == "SUCCESS"
    assert result["metadata"]["source"] == expected_source


def test_mal_003_manual_and_vision_services_supply_source():
    manual = ManualIntelligenceService()
    manual_result = manual.process(
        content="Authorities issued a port advisory in Mumbai.",
        source="operator_desk",
    )
    assert manual_result["processing_trace"]["status"] == "SUCCESS"
    assert manual_result["intelligence"]["metadata"]["source"] == "operator_desk"

    vision = VisionIntelligenceService.__new__(VisionIntelligenceService)
    vision.vision_client = Mock()
    vision.vision_client.analyze_image.return_value = {
        "replay_id": "vis-mal003-test",
        "detections": [],
        "ocr_results": [{"text": "Vessel docked in Chennai port", "confidence": 0.99}],
    }
    vision.intelligence_service = NewsIntelligenceService()
    vision.svacs_mapper = Mock()
    vision.svacs_mapper.map.return_value = {}
    vision_result = vision.process(
        image_bytes=b"synthetic-image-bytes-mal003",
        filename="harbor.png",
        execution_context={"execution_id": "EXEC-MAL003", "trace_id": "SAM-MAL003"},
    )
    assert vision_result["processing_trace"]["status"] == "SUCCESS"
    assert vision_result["intelligence"]["metadata"]["source"] == "vision_runtime:harbor.png"


def test_duplicate_detection_canonical_normalization(cases_by_subset):
    """Verify canonical dedup handles URL slash/utm/whitespace while preserving RFC 3986 path case."""
    results = {}
    for case in cases_by_subset["duplicates"]:
        cid = case["case_id"]
        a = case["input"]["item_a"]
        b = case["input"]["item_b"]
        kind = case["input"]["kind"]
        if kind == "identical_event_id_identical_payload":
            joined = query_engine._unique_records_by_event_id(
                [{"event_id": a, "x": 1}, {"event_id": b, "x": 1}]
            )
            detected = len(joined) == 1
        else:
            ha = hashlib.sha256(normalize_dedup_key(a).encode("utf-8")).hexdigest()
            hb = hashlib.sha256(normalize_dedup_key(b).encode("utf-8")).hexdigest()
            detected = ha == hb
        results[cid] = (detected, case["expected"]["is_duplicate"])

    # DUP-003 intentionally preserves RFC 3986 case-sensitive URL paths.
    for cid, (detected, expected) in results.items():
        if cid == "DUP-003":
            assert detected is False, "RFC 3986 path case sensitivity should be preserved for DUP-003"
        else:
            assert detected == expected, f"{cid}: expected duplicate={expected}, got {detected}"


def test_normalize_dedup_key_text_and_url_edge_cases():
    assert normalize_dedup_key("  IMD   predicts   monsoon  ") == "IMD predicts monsoon"
    assert normalize_dedup_key("HTTPS://EXAMPLE.ORG/news/?utm_source=x&a=1&b=2") == (
        "https://example.org/news?a=1&b=2"
    )
    assert normalize_dedup_key("https://example.org/News/A") != normalize_dedup_key("https://example.org/news/a")


def test_multimodal_adapters_and_satellite_offline_cases(cases_by_subset):
    sat = SatelliteIntelligenceService()
    for case in cases_by_subset["multimodal_docs_geo"]:
        cid = case["case_id"]
        inp = case["input"]
        kind = inp["kind"]
        exp_ok = case["expected"]["expect_success"]

        if kind == "image_no_runtime":
            # Live Vision Runtime validation belongs in staging/live checks, not offline CI.
            continue

        if kind == "text":
            out = TextAdapter.extract(inp["content"].encode("utf-8"), inp["filename"])
            assert bool(out["content"]["text"]) == exp_ok, cid
        elif kind == "markdown":
            out = MarkdownAdapter.extract(inp["content"].encode("utf-8"), inp["filename"])
            assert bool(out["content"]["text"]) == exp_ok, cid
        elif kind == "json":
            out = StructuredAdapter.extract_json(inp["content"].encode("utf-8"), inp["filename"])
            assert bool(out["content"]["text"]) == exp_ok, cid
        elif kind == "csv":
            out = StructuredAdapter.extract_csv(inp["content"].encode("utf-8"), inp["filename"])
            assert bool(out["content"]["text"]) == exp_ok, cid
            assert out["content"]["metadata"]["row_count"] == 2, cid
        elif kind == "unsupported_ext":
            with pytest.raises(ValueError):
                StructuredAdapter.extract(inp["content"].encode("utf-8"), inp["filename"])
        elif kind == "pdf_missing_dep":
            if DocumentPdfAdapter is None:
                continue
            with pytest.raises(ValueError):
                DocumentPdfAdapter.extract(inp["content"].encode("utf-8"), inp["filename"])
        elif kind == "satellite_valid":
            out = sat.process(
                feed_id=inp["feed_id"],
                timestamp_utc=inp["timestamp_utc"],
                image_reference=inp["image_reference"],
                metadata=inp["metadata"],
            )
            assert out["processing_trace"]["status"] == "SUCCESS", cid
        elif kind == "satellite_bad_ts":
            with pytest.raises(ValueError):
                sat.process(feed_id=inp["feed_id"], timestamp_utc=inp["timestamp_utc"], metadata=inp["metadata"])
        elif kind == "satellite_nan_meta":
            with pytest.raises(ValueError):
                sat.process(
                    feed_id=inp["feed_id"],
                    timestamp_utc=inp["timestamp_utc"],
                    metadata={"cloud_cover": float("nan")},
                )
        else:
            pytest.fail(f"Unhandled multimodal case kind: {kind} ({cid})")


def test_multilingual_inputs_do_not_crash(cases_by_subset):
    clf = ClassificationEngine()
    nis = NewsIntelligenceService()
    for case in cases_by_subset["multilingual"]:
        text = case["input"]["text"]
        cls_out = clf.classify(text)
        ent_out = nis.extractor.extract(text)
        assert isinstance(cls_out["primary_category"], str), case["case_id"]
        assert isinstance(ent_out, dict), case["case_id"]
