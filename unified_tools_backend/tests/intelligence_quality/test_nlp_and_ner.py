"""CI-runnable tests for ClassificationEngine, EntityExtractor (incl. date-backfill fix), and sentiment analysis.

Test type: Unit / local NLP evaluation tests (no external services).
Dataset coverage: PUB-001..PUB-025.
"""

from __future__ import annotations

import pytest

from agents import sentiment as sankalp_sentiment
from analysis.classification_engine import ClassificationEngine
from analysis.entity_extractor import EntityExtractor
from analysis.news_intelligence_service import NewsIntelligenceService

from .conftest import classification_metrics, entity_prf


def test_content_classification_accuracy_and_macro_f1(cases_by_subset):
    clf = ClassificationEngine()
    y_true, y_pred = [], []
    mismatches = []
    for case in cases_by_subset["public_news"]:
        inp = case["input"]
        exp_cat = case["expected"]["category"]
        pred_cat = clf.classify(f"Title:\n{inp['title']}\n\nContent:\n{inp['content']}")["primary_category"]
        y_true.append(exp_cat)
        y_pred.append(pred_cat)
        if pred_cat != exp_cat:
            mismatches.append(f"{case['case_id']}: expected={exp_cat}, actual={pred_cat}")

    metrics = classification_metrics(y_true, y_pred)
    assert metrics["accuracy"] == 1.0, f"Classification mismatches: {mismatches} ({metrics})"
    assert metrics["macro_f1"] == 1.0, f"Macro F1 below 1.0: {metrics}"


def test_sentiment_polarity_tone_and_word_boundaries(cases_by_subset):
    pol_true, pol_pred = [], []
    tone_true, tone_pred = [], []
    for case in cases_by_subset["public_news"]:
        inp = case["input"]
        exp = case["expected"]
        pol, conf, tone = sankalp_sentiment.analyze(f"{inp['title']}. {inp['content']}")
        assert 0.0 <= conf <= 1.0, case["case_id"]
        pol_true.append(exp["polarity"])
        pol_pred.append(pol)
        tone_true.append(exp["tone"])
        tone_pred.append(tone)

    pol_metrics = classification_metrics(pol_true, pol_pred)
    tone_metrics = classification_metrics(tone_true, tone_pred)
    assert pol_metrics["accuracy"] >= 0.80, f"Sentiment polarity accuracy regressed: {pol_metrics}"
    assert pol_metrics["macro_f1"] >= 0.80, f"Sentiment polarity macro F1 regressed: {pol_metrics}"
    assert tone_metrics["accuracy"] >= 0.90, f"Sentiment tone accuracy regressed: {tone_metrics}"

    # Regression checks for substring false positives ("bad" in "Hyderabad", "rise" in "enterprise")
    assert sankalp_sentiment.analyze("Policy meeting in Hyderabad")[0] == "neutral"
    assert sankalp_sentiment.analyze("Enterprise cloud architecture review")[0] == "neutral"
    assert sankalp_sentiment.analyze("Enterprise cloud architecture review")[2] == "calm"


def test_date_backfill_does_not_inflate_false_positives():
    nis = NewsIntelligenceService()
    out = nis.process({
        "title": "Sensex jumps on strong GDP and bank profit growth",
        "content": "India economy posted record stock market investment and bank revenue growth.",
        "source": "synthetic_public_wire",
        "publication_date": "December 15, 2026",
    })
    assert out["validated_entities"]["dates"] == [], (
        f"Metadata publication_date must not leak into NER dates: {out['validated_entities']['dates']}"
    )
    assert out["metadata"]["publication_date"] == "December 15, 2026"
    assert out["metadata"]["source"] == "synthetic_public_wire"


def test_entity_extractor_preserves_genuine_textual_date_and_rejects_metadata_labels():
    extractor = EntityExtractor()
    assert extractor._is_valid_date("December 12, 2026") is True
    assert extractor._is_valid_date("2026-12-12") is True
    assert extractor._is_valid_date("Published:") is False
    assert extractor._is_valid_date("Published: recently") is False
    assert extractor._is_valid_date("Updated yesterday") is False

    nis = NewsIntelligenceService()
    out = nis.process({
        "title": "Parliament passes new digital policy bill in Delhi",
        "content": "Lawmakers debated assembly reform in Delhi on December 12, 2026.",
        "source": "synthetic_public_wire",
        "publication_date": "December 15, 2026",
    })
    assert out["metadata"]["publication_date"] == "December 15, 2026"
    if "ner" in getattr(nis.extractor.nlp, "pipe_names", ()):
        assert "December 12, 2026" in out["validated_entities"]["dates"], (
            f"Genuine content date missing: {out['validated_entities']['dates']}"
        )
        assert "December 15, 2026" not in out["validated_entities"]["dates"], (
            f"Metadata date leaked alongside genuine content date: {out['validated_entities']['dates']}"
        )


def test_ner_evaluation_metrics_on_public_news(cases_by_subset):
    nis = NewsIntelligenceService()
    if "ner" not in getattr(nis.extractor.nlp, "pipe_names", ()):
        pytest.skip("spaCy trained NER model (e.g. en_core_web_sm) not installed in this environment")

    loc_pairs, org_pairs, date_pairs = [], [], []
    for case in cases_by_subset["public_news"]:
        inp = case["input"]
        exp_ent = case["expected"]["entities"]
        out = nis.process({
            "title": inp["title"],
            "content": inp["content"],
            "source": inp["source"],
            "publication_date": inp["publication_date"],
        })
        ve = out["validated_entities"]
        loc_pairs.append(({x.lower() for x in exp_ent["locations"]}, {x.lower() for x in ve["locations"]}))
        org_pairs.append(({x.lower() for x in exp_ent["organizations"]}, {x.lower() for x in ve["organizations"]}))
        date_pairs.append(({x.lower() for x in exp_ent["dates"]}, {x.lower() for x in ve["dates"]}))

    loc_m = entity_prf(loc_pairs)
    org_m = entity_prf(org_pairs)
    date_m = entity_prf(date_pairs)
    all_m = entity_prf(loc_pairs + org_pairs + date_pairs)

    assert loc_m["f1"] >= 0.80, f"Location NER F1 regressed: {loc_m}"
    assert org_m["f1"] >= 0.55, f"Organization NER F1 regressed: {org_m}"
    assert date_m["precision"] >= 0.90, f"Date precision regressed (backfill leak?): {date_m}"
    assert date_m["recall"] >= 0.90, f"Date recall regressed: {date_m}"
    assert date_m["f1"] >= 0.90, f"Date F1 regressed (baseline was 0.0769): {date_m}"
    assert all_m["f1"] >= 0.70, f"Combined NER F1 regressed (baseline was 0.5135): {all_m}"
