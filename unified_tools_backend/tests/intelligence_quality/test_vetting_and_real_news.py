"""CI-runnable tests for Deliverable A (30-article real news benchmark) and Deliverable C (VettingService audit fixes).

Test type: Offline deterministic regression tests (zero live network access).
Minimal CI safe: VettingService runtime tests skip cleanly if main.py optional deps are absent.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from unittest.mock import patch

import pytest

from analysis.classification_engine import ClassificationEngine
from analysis.news_intelligence_service import NewsIntelligenceService

BENCH_DIR = Path(__file__).resolve().parent / "real_news_benchmark"
ARTICLES_PATH = BENCH_DIR / "real_news_articles.jsonl"
MANIFEST_PATH = BENCH_DIR / "collection_manifest.json"
LLM_BENCH_PATH = BENCH_DIR / "llm_vetting_benchmark.jsonl"
BACKEND_MAIN_PATH = Path(__file__).resolve().parents[2] / "main.py"

HTML_NOISE_RE = re.compile(r"<[a-zA-Z/][^>]*>|&(?:amp|lt|gt|quot|nbsp|#\d+);")


def _load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_real_news_benchmark_manifest_and_fixtures_integrity():
    assert ARTICLES_PATH.is_file()
    assert MANIFEST_PATH.is_file()
    assert LLM_BENCH_PATH.is_file()

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    articles = _load_jsonl(ARTICLES_PATH)
    llm_cases = _load_jsonl(LLM_BENCH_PATH)

    assert 25 <= len(articles) <= 30
    assert manifest["article_count"] == len(articles)
    assert manifest["synthetic"] is False
    assert len(llm_cases) == len(articles)
    assert len({a["case_id"] for a in articles}) == len(articles)
    assert len({a["provenance"]["url"] for a in articles}) == len(articles)

    domains = {a["provenance"]["domain"] for a in articles}
    for required_domain in ("thehindu.com", "indianexpress.com", "bbc.co.uk", "techcrunch.com"):
        assert required_domain in domains, f"Missing required publisher domain: {required_domain}"

    for art in articles:
        assert art["synthetic"] is False
        assert art["provenance"]["url"].startswith("https://")
        assert art["ground_truth"]["label_status"] == "manually_reviewed_independent_of_model"
        assert art["input"]["title"].strip()
        assert len(art["input"]["content"]) >= 200


def test_real_news_offline_pipeline_cleanliness_and_determinism():
    articles = _load_jsonl(ARTICLES_PATH)
    clf = ClassificationEngine()
    nis = NewsIntelligenceService()

    for art in articles:
        inp = art["input"]
        cid = art["case_id"]
        text = f"Title:\n{inp['title']}\n\nContent:\n{inp['content']}"
        c1 = clf.classify(text)
        c2 = clf.classify(text)
        assert c1 == c2, f"Non-deterministic classification on {cid}"

        out = nis.process({
            "title": inp["title"],
            "content": inp["content"],
            "source": inp["source"],
            "publication_date": inp["publication_date"],
        })
        assert out["processing_trace"]["status"] == "SUCCESS", cid
        ve = out["validated_entities"]
        for group in ("organizations", "locations", "names", "dates"):
            vals = ve.get(group, [])
            lowered = [v.lower().strip() for v in vals]
            assert len(lowered) == len(set(lowered)), f"Duplicate entity in {cid}/{group}: {vals}"
            for v in vals:
                assert not HTML_NOISE_RE.search(v), f"HTML noise leaked in {cid}/{group}: {v!r}"
                assert "\n" not in v and not v.endswith("-"), f"Malformed entity in {cid}/{group}: {v!r}"


def test_vetting_service_has_no_duplicate_audited_methods_in_ast():
    tree = ast.parse(BACKEND_MAIN_PATH.read_text(encoding="utf-8"))
    vetting_cls = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == "VettingService"
    )
    method_counts: dict[str, int] = {}
    for node in vetting_cls.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            method_counts[node.name] = method_counts.get(node.name, 0) + 1

    assert method_counts.get("analyze_source_credibility") == 1, method_counts
    assert method_counts.get("detect_bias_and_sentiment") == 1, method_counts
    assert method_counts.get("enhanced_rule_based_analysis") == 1, method_counts
    assert method_counts.get("cross_verify_claims") == 1, method_counts
    assert method_counts.get("_domain_matches") == 1, method_counts
    assert method_counts.get("_reason_claims_with_llm") == 1, method_counts


def _import_backend_main():
    pytest.importorskip("fastapi", reason="fastapi not installed in minimal CI environment")
    pytest.importorskip("pypdf", reason="pypdf not installed in minimal CI environment")
    import main as backend_main

    return backend_main


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url,expected_score,expected_label",
    [
        ("https://www.bbc.co.uk/news/articles/c9m228j70d4go", 90, "HIGH"),
        ("bbc.co.uk/news/world", 90, "HIGH"),
        ("https://www.thehindu.com/news/national/article.ece", 90, "HIGH"),
        ("https://indianexpress.com/article/india/story/", 90, "HIGH"),
        ("https://www.theguardian.com/world/story", 90, "HIGH"),
        ("https://techcrunch.com/2026/12/23/story/", 75, "MEDIUM"),
        ("https://fakereuters.com/fake", 55, "UNKNOWN"),
        ("https://reuters.com.evil.example/phish", 55, "UNKNOWN"),
        ("", 55, "UNKNOWN"),
    ],
)
async def test_vetting_source_credibility_coverage_and_suffix_safety(url, expected_score, expected_label):
    backend_main = _import_backend_main()
    res = await backend_main.VettingService.analyze_source_credibility(url)
    assert res["score"] == expected_score, f"{url}: {res}"
    assert res["credibility"] == expected_label, f"{url}: {res}"


@pytest.mark.asyncio
async def test_vetting_bias_word_boundaries_sentiment_and_empty():
    backend_main = _import_backend_main()
    vs = backend_main.VettingService

    empty_res = await vs.detect_bias_and_sentiment("   ")
    assert empty_res["bias_level"] == "INSUFFICIENT_TEXT"

    # Substring false-positive regression: "illiberal" must not match "liberal"
    boundary_res = await vs.detect_bias_and_sentiment("An illiberal decree was discussed by historians.")
    assert boundary_res["bias_indicators"]["left_bias"] == 0
    assert boundary_res["bias_level"] == "NEUTRAL"

    pos_res = await vs.detect_bias_and_sentiment("Strong growth and record positive profit surge boosted confidence.")
    assert pos_res["sentiment"] == "positive"

    neg_res = await vs.detect_bias_and_sentiment("Deadly attack caused crisis, loss, and severe decline.")
    assert neg_res["sentiment"] == "negative"


@pytest.mark.asyncio
async def test_vetting_cross_verify_claims_reports_unavailable_not_mixed(monkeypatch):
    backend_main = _import_backend_main()
    monkeypatch.setattr(backend_main, "SERPER_API_KEY", None)
    with patch.object(backend_main.httpx, "AsyncClient", side_effect=OSError("offline")):
        res = await backend_main.VettingService.cross_verify_claims(
            "The Reserve Bank of India announced updated liquidity norms.",
            "RBI announces liquidity update",
        )
    assert res["verification_status"] == "UNAVAILABLE"
    assert res["verified_claims"] == 0


def test_vetting_assess_news_quality_counts_single_quote_pair_correctly():
    backend_main = _import_backend_main()
    vs = backend_main.VettingService
    base = "Officials met on Tuesday to discuss policy updates."
    one_quote = f'{base} "Progress continues," one delegate noted.'
    two_quotes = f'{base} "Progress continues," one noted. "More work remains," another replied.'
    assert vs.assess_news_quality(one_quote, "Policy delegates conclude Tuesday session") < vs.assess_news_quality(
        two_quotes, "Policy delegates conclude Tuesday session"
    )
