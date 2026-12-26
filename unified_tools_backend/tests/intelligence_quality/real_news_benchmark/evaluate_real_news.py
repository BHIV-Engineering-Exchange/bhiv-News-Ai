"""Deterministic, offline evaluation of Samachar on the 30-article real news benchmark.

Evaluates:
- ClassificationEngine (accuracy, macro-F1, per-category P/R/F1, unclassified rate)
- EntityExtractor / NewsIntelligenceService (micro P/R/F1 for orgs, locs, names, dates,
  acronym recognition rate, HTML noise leakage, duplicate/malformed entities)
- sankalp-insight-node/agents/sentiment.py (polarity & tone accuracy / macro-F1)
- VettingService (analyze_source_credibility, detect_bias_and_sentiment,
  cross_verify_claims offline behavior, assess_news_quality, analyze_news_authenticity,
  consistency, credibility distribution & calibration)

Usage (from repo root):
    .venv\\Scripts\\python.exe unified_tools_backend\\tests\\intelligence_quality\\real_news_benchmark\\evaluate_real_news.py
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch

BENCH_DIR = Path(__file__).resolve().parent
BACKEND_DIR = BENCH_DIR.parents[2]
REPO_ROOT = BACKEND_DIR.parent
SANKALP_DIR = REPO_ROOT / "sankalp-insight-node"

for p in (REPO_ROOT, BACKEND_DIR, SANKALP_DIR):
    ps = str(p)
    if ps not in sys.path:
        sys.path.insert(0, ps)

# Disable live external calls during deterministic offline evaluation
os.environ.setdefault("PYTEST_CURRENT_TEST", "offline_real_news_eval")
os.environ.setdefault("JWT_SECRET", "offline-eval-synthetic-secret-only")

from agents import sentiment as sankalp_sentiment  # noqa: E402
from analysis.classification_engine import ClassificationEngine  # noqa: E402
from analysis.news_intelligence_service import NewsIntelligenceService  # noqa: E402
import main as backend_main  # noqa: E402

DATASET_PATH = BENCH_DIR / "real_news_articles.jsonl"
DEFAULT_OUT = REPO_ROOT / "docs" / "intelligence_validation" / "real_news_evaluation_results.json"

HTML_NOISE_RE = re.compile(r"<[a-zA-Z/][^>]*>|&(?:amp|lt|gt|quot|nbsp|#\d+);")
ACRONYM_CHECK_SET = {
    "RBI", "BCCI", "ICC", "UN", "EU", "IMF",
    "WHO", "WTO", "BBC", "PTI", "NDA", "BSE", "NSE", "ITC", "NTPC",
    "US", "USA", "UK", "UAE", "FAA", "NHTSA", "BSNL", "NMC", "NCERT", "FOMC",
}


def load_articles() -> list[dict]:
    records = []
    with DATASET_PATH.open("r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if s:
                records.append(json.loads(s))
    return records


def per_class_metrics(y_true: list[str], y_pred: list[str]) -> dict:
    labels = sorted(set(y_true) | set(y_pred))
    correct = sum(1 for t, p in zip(y_true, y_pred) if t == p)
    per_cat = {}
    macro_f1_vals = []
    for label in labels:
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == label and p == label)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != label and p == label)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == label and p != label)
        support = tp + fn
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        per_cat[label] = {
            "support": support,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": round(prec, 4),
            "recall": round(rec, 4),
            "f1": round(f1, 4),
        }
        if support > 0:
            macro_f1_vals.append(f1)
    return {
        "accuracy": round(correct / len(y_true), 4) if y_true else 0.0,
        "macro_f1": round(sum(macro_f1_vals) / len(macro_f1_vals), 4) if macro_f1_vals else 0.0,
        "correct": correct,
        "total": len(y_true),
        "per_category": per_cat,
    }


def norm_ent(s: str) -> str:
    s = re.sub(r"\s+", " ", s.strip().lower())
    if s.startswith("the "):
        s = s[4:]
    return s


def micro_prf(pairs: list[tuple[set[str], set[str]]]) -> dict:
    tp = fp = fn = 0
    for exp, got in pairs:
        tp += len(exp & got)
        fp += len(got - exp)
        fn += len(exp - got)
    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
    }


async def evaluate(articles: list[dict]) -> dict:
    clf = ClassificationEngine()
    nis = NewsIntelligenceService()
    vs = backend_main.VettingService

    # 1. Classification
    y_true_cat, y_pred_cat = [], []
    cat_mismatches = []

    # 2. NER
    ent_pairs: dict[str, list[tuple[set[str], set[str]]]] = defaultdict(list)
    acronym_expected = 0
    acronym_found = 0
    acronym_detail = []
    html_noise_hits = []
    duplicate_entities = []
    malformed_entities = []

    # 3. Sentiment (sankalp)
    y_true_pol, y_pred_pol = [], []
    y_true_tone, y_pred_tone = [], []

    # 4. VettingService
    source_scores = []
    source_levels = Counter()
    by_domain_cred = {}
    bias_levels = Counter()
    bias_sentiments = Counter()
    auth_scores = []
    quality_scores = []
    tier_score_map: dict[str, list[float]] = defaultdict(list)
    vetting_inconsistencies = []
    per_article = []

    for art in articles:
        cid = art["case_id"]
        inp = art["input"]
        gt = art["ground_truth"]
        prov = art["provenance"]
        combined_text = f"Title:\n{inp['title']}\n\nContent:\n{inp['content']}"

        # Classification
        c_res = clf.classify(combined_text)
        pred_cat = c_res["primary_category"]
        y_true_cat.append(gt["category"])
        y_pred_cat.append(pred_cat)
        if pred_cat != gt["category"]:
            cat_mismatches.append({
                "case_id": cid,
                "expected": gt["category"],
                "predicted": pred_cat,
                "confidence": c_res["confidence_score"],
                "matched_keywords": c_res["matched_keywords"],
            })

        # NER via NIS
        nis_res = nis.process({
            "title": inp["title"],
            "content": inp["content"],
            "source": inp["source"],
            "publication_date": inp["publication_date"],
        })
        ve = nis_res["validated_entities"]

        # HTML noise / duplicates / malformed checks
        if HTML_NOISE_RE.search(inp["content"]) or HTML_NOISE_RE.search(inp["title"]):
            html_noise_hits.append({"case_id": cid, "where": "cleaned_input"})
        for group in ("organizations", "locations", "names", "dates"):
            vals = ve.get(group, [])
            lowered = [v.lower().strip() for v in vals]
            if len(lowered) != len(set(lowered)):
                duplicate_entities.append({"case_id": cid, "group": group, "values": vals})
            for v in vals:
                if HTML_NOISE_RE.search(v):
                    html_noise_hits.append({"case_id": cid, "where": f"entity:{group}", "value": v})
                if (
                    not v.strip()
                    or not re.search(r"[A-Za-z0-9]", v)
                    or "\n" in v
                    or v.endswith("-")
                ):
                    malformed_entities.append({"case_id": cid, "group": group, "value": v})

            exp_set = {norm_ent(x) for x in gt["entities"].get(group, [])}
            got_set = {norm_ent(x) for x in vals}
            ent_pairs[group].append((exp_set, got_set))

        # Acronym tracking (against ground truth orgs + locs that are tracked acronyms)
        gt_all = set(gt["entities"].get("organizations", [])) | set(gt["entities"].get("locations", []))
        got_all_upper = {x.upper() for x in ve.get("organizations", [])} | {x.upper() for x in ve.get("locations", [])}
        for ac in sorted(gt_all & ACRONYM_CHECK_SET):
            acronym_expected += 1
            hit = ac in got_all_upper
            if hit:
                acronym_found += 1
            acronym_detail.append({"case_id": cid, "acronym": ac, "recognized": hit})

        # Sentiment (sankalp)
        pol, s_conf, tone = sankalp_sentiment.analyze(f"{inp['title']}. {inp['content']}")
        y_true_pol.append(gt["polarity"])
        y_pred_pol.append(pol)
        y_true_tone.append(gt["tone"])
        y_pred_tone.append(tone)

        # VettingService (run twice for consistency check)
        src_res = await vs.analyze_source_credibility(inp["url"])
        src_res_2 = await vs.analyze_source_credibility(inp["url"])
        if src_res != src_res_2:
            vetting_inconsistencies.append({"case_id": cid, "issue": "non_deterministic_source_credibility"})

        bias_res = await vs.detect_bias_and_sentiment(inp["content"])
        bias_res_2 = await vs.detect_bias_and_sentiment(inp["content"])
        if bias_res != bias_res_2:
            vetting_inconsistencies.append({"case_id": cid, "issue": "non_deterministic_bias"})

        qual = vs.assess_news_quality(inp["content"], inp["title"])
        auth_res = await vs.analyze_news_authenticity(inp["content"], inp["title"], inp["url"])

        cred_label = src_res.get("credibility") or src_res.get("level") or "MISSING"
        source_scores.append(src_res.get("score", 0))
        source_levels[cred_label] += 1
        by_domain_cred[prov["domain"]] = {
            "score": src_res.get("score"),
            "label": cred_label,
            "key_used": "credibility" if "credibility" in src_res else ("level" if "level" in src_res else "none"),
            "expected_tier": gt["source_credibility_tier"],
        }
        bias_levels[bias_res.get("bias_level", "MISSING")] += 1
        bias_sentiments[bias_res.get("sentiment", "MISSING")] += 1
        quality_scores.append(qual)
        auth_scores.append(auth_res.get("authenticity_score", 0))
        tier_score_map[gt["source_credibility_tier"]].append(src_res.get("score", 0))

        if not (0 <= auth_res.get("authenticity_score", -1) <= 100):
            vetting_inconsistencies.append({"case_id": cid, "issue": "auth_score_out_of_range"})

        per_article.append({
            "case_id": cid,
            "publisher": prov["publisher"],
            "domain": prov["domain"],
            "gt_category": gt["category"],
            "pred_category": pred_cat,
            "clf_confidence": c_res["confidence_score"],
            "gt_polarity": gt["polarity"],
            "sankalp_polarity": pol,
            "sankalp_tone": tone,
            "vetting_source_score": src_res.get("score"),
            "vetting_source_label": cred_label,
            "vetting_bias_level": bias_res.get("bias_level"),
            "vetting_bias_score": bias_res.get("score"),
            "vetting_bias_sentiment": bias_res.get("sentiment"),
            "vetting_quality_score": qual,
            "vetting_authenticity_score": auth_res.get("authenticity_score"),
            "entity_counts": {k: len(ve.get(k, [])) for k in ("organizations", "locations", "names", "dates")},
        })

    # Test cross_verify_claims explicitly in offline (search unavailable) mode
    with patch.object(backend_main, "SERPER_API_KEY", None), patch.object(
        backend_main.httpx, "AsyncClient", side_effect=OSError("offline eval")
    ):
        offline_cv = await vs.cross_verify_claims(
            "The Reserve Bank of India announced updated liquidity norms.",
            "RBI announces liquidity update",
        )

    cls_metrics = per_class_metrics(y_true_cat, y_pred_cat)
    unclassified_count = sum(1 for p in y_pred_cat if p == "Unclassified")
    cls_metrics["unclassified_count"] = unclassified_count
    cls_metrics["unclassified_rate"] = round(unclassified_count / len(y_pred_cat), 4)
    cls_metrics["mismatches"] = cat_mismatches

    ner_by_type = {g: micro_prf(ent_pairs[g]) for g in ("organizations", "locations", "names", "dates")}
    all_pairs = ent_pairs["organizations"] + ent_pairs["locations"] + ent_pairs["names"] + ent_pairs["dates"]
    ner_combined = micro_prf(all_pairs)

    return {
        "article_count": len(articles),
        "has_spacy_ner": "ner" in getattr(nis.extractor.nlp, "pipe_names", ()),
        "classification": cls_metrics,
        "ner": {
            "combined": ner_combined,
            "by_type": ner_by_type,
            "acronyms": {
                "expected": acronym_expected,
                "recognized": acronym_found,
                "recognition_rate": round(acronym_found / acronym_expected, 4) if acronym_expected else None,
                "details": acronym_detail,
            },
            "html_noise_leakage_count": len(html_noise_hits),
            "html_noise_hits": html_noise_hits,
            "duplicate_entity_count": len(duplicate_entities),
            "duplicate_entities": duplicate_entities,
            "malformed_entity_count": len(malformed_entities),
            "malformed_entities": malformed_entities,
        },
        "sankalp_sentiment": {
            "polarity": per_class_metrics(y_true_pol, y_pred_pol),
            "tone": per_class_metrics(y_true_tone, y_pred_tone),
        },
        "vetting": {
            "source_credibility_distribution": {
                "min": min(source_scores),
                "max": max(source_scores),
                "mean": round(statistics.mean(source_scores), 2),
                "median": round(statistics.median(source_scores), 2),
                "labels": dict(source_levels),
                "by_domain": by_domain_cred,
                "by_expected_tier": {
                    tier: {
                        "count": len(vals),
                        "mean_score": round(statistics.mean(vals), 2),
                        "unique_scores": sorted(set(vals)),
                    }
                    for tier, vals in sorted(tier_score_map.items())
                },
            },
            "bias_and_sentiment": {
                "bias_levels": dict(bias_levels),
                "sentiments": dict(bias_sentiments),
            },
            "quality_score_distribution": {
                "min": round(min(quality_scores), 2),
                "max": round(max(quality_scores), 2),
                "mean": round(statistics.mean(quality_scores), 2),
                "median": round(statistics.median(quality_scores), 2),
            },
            "authenticity_score_distribution": {
                "min": round(min(auth_scores), 2),
                "max": round(max(auth_scores), 2),
                "mean": round(statistics.mean(auth_scores), 2),
                "median": round(statistics.median(auth_scores), 2),
            },
            "offline_cross_verify_claims": offline_cv,
            "consistency_issues": vetting_inconsistencies,
        },
        "per_article": per_article,
    }


def main() -> int:
    out_path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUT
    articles = load_articles()
    results = asyncio.run(evaluate(articles))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"Evaluated {results['article_count']} real articles (has_spacy_ner={results['has_spacy_ner']})")
    c = results["classification"]
    print(f"Classification: acc={c['accuracy']} macro_f1={c['macro_f1']} unclassified_rate={c['unclassified_rate']} ({c['correct']}/{c['total']})")
    n = results["ner"]
    print(f"NER combined: P={n['combined']['precision']} R={n['combined']['recall']} F1={n['combined']['f1']}")
    for g, m in n["by_type"].items():
        print(f"  {g:14s}: P={m['precision']} R={m['recall']} F1={m['f1']} (TP={m['tp']} FP={m['fp']} FN={m['fn']})")
    ac = n["acronyms"]
    print(f"Acronyms: {ac['recognized']}/{ac['expected']} (rate={ac['recognition_rate']})")
    print(f"Noise: html={n['html_noise_leakage_count']} dup={n['duplicate_entity_count']} malformed={n['malformed_entity_count']}")
    s = results["sankalp_sentiment"]
    print(f"Sankalp sentiment: polarity acc={s['polarity']['accuracy']} macro_f1={s['polarity']['macro_f1']} | tone acc={s['tone']['accuracy']}")
    v = results["vetting"]
    print(f"Vetting source cred labels: {v['source_credibility_distribution']['labels']} mean={v['source_credibility_distribution']['mean']}")
    print(f"Vetting bias levels: {v['bias_and_sentiment']['bias_levels']} | sentiments: {v['bias_and_sentiment']['sentiments']}")
    print(f"Vetting auth mean={v['authenticity_score_distribution']['mean']} | quality mean={v['quality_score_distribution']['mean']}")
    print(f"Offline cross_verify_claims: status={v['offline_cross_verify_claims'].get('verification_status')} score={v['offline_cross_verify_claims'].get('score')}")
    print(f"Saved -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
