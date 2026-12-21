"""Shared fixtures and deterministic metric helpers for CI-runnable intelligence quality tests.

Source dataset: docs/intelligence_validation/evaluation_dataset.jsonl (100 synthetic cases).
Scope: Offline unit & component integration tests (no live external services required).
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, Iterable, List, Set, Tuple

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent
SANKALP_DIR = REPO_ROOT / "sankalp-insight-node"
DATASET_PATH = REPO_ROOT / "docs" / "intelligence_validation" / "evaluation_dataset.jsonl"

for path in (REPO_ROOT, BACKEND_DIR, SANKALP_DIR):
    path_str = str(path)
    if path_str not in sys.path:
        sys.path.insert(0, path_str)


@pytest.fixture(scope="session")
def evaluation_cases() -> List[Dict[str, Any]]:
    """Load the canonical 100-case evaluation dataset deterministically."""
    assert DATASET_PATH.is_file(), f"Missing evaluation dataset at {DATASET_PATH}"
    cases: List[Dict[str, Any]] = []
    with DATASET_PATH.open("r", encoding="utf-8") as fh:
        for line_no, line in enumerate(fh, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            record = json.loads(stripped)
            assert "case_id" in record and "subset" in record, (
                f"Dataset line {line_no} missing required case_id/subset keys"
            )
            cases.append(record)
    assert len(cases) == 100, f"Expected 100 evaluation cases, loaded {len(cases)}"
    assert len({c["case_id"] for c in cases}) == 100, "Duplicate case_id detected in evaluation dataset"
    return cases


@pytest.fixture(scope="session")
def cases_by_subset(evaluation_cases: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for case in evaluation_cases:
        grouped[case["subset"]].append(case)
    return dict(grouped)


def classification_metrics(y_true: List[str], y_pred: List[str]) -> Dict[str, Any]:
    """Compute accuracy and macro-F1 deterministically without external ML libs."""
    assert len(y_true) == len(y_pred) and len(y_true) > 0
    labels = sorted(set(y_true) | set(y_pred))
    correct = sum(1 for t, p in zip(y_true, y_pred) if t == p)
    f1_vals: List[float] = []
    for label in labels:
        support = sum(1 for t in y_true if t == label)
        if support == 0:
            continue
        tp = sum(1 for t, p in zip(y_true, y_pred) if t == label and p == label)
        fp = sum(1 for t, p in zip(y_true, y_pred) if t != label and p == label)
        fn = sum(1 for t, p in zip(y_true, y_pred) if t == label and p != label)
        prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        rec = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        f1_vals.append(f1)
    return {
        "accuracy": correct / len(y_true),
        "macro_f1": sum(f1_vals) / len(f1_vals) if f1_vals else 0.0,
    }


def entity_prf(pairs: Iterable[Tuple[Set[str], Set[str]]]) -> Dict[str, float]:
    """Compute micro precision, recall, and F1 over expected/actual entity sets."""
    tp = fp = fn = 0
    for expected, actual in pairs:
        tp += len(expected & actual)
        fp += len(actual - expected)
        fn += len(expected - actual)
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
    }
