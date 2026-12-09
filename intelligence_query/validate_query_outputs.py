"""Deterministic validator for query engine outputs.

Usage:
  python validate_query_outputs.py

Optional flags:
  --registry demo
  --queries sample_queries.json
  --expected sample_outputs.json
  --base-dir .
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from typing import Any, Dict, List, Tuple

if __package__:
    from .query_engine import _is_complete_joined_record, _route_for_result, run_queries_file
else:
    from query_engine import _is_complete_joined_record, _route_for_result, run_queries_file

ALLOWED_ROUTES = {"samachar", "guptachar"}
EXPECTED_RESULT_KEYS = [
    "event_id",
    "geo",
    "timestamp",
    "truth_level",
    "conflict_flag",
    "signal_type",
    "is_sensitive",
    "route",
]
EXPECTED_OUTPUT_KEYS = [
    "query",
    "results",
    "signals",
    "summary",
    "route",
    "tts_text",
]
SIGNAL_KEYS = ("event_id", "signal_type", "truth_level", "conflict_flag", "is_sensitive")


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def _validate_output_object(output: Dict[str, Any], idx: int) -> List[str]:
    errors: List[str] = []

    if sorted(output.keys()) != sorted(EXPECTED_OUTPUT_KEYS):
        errors.append(f"output[{idx}] keys mismatch: {sorted(output.keys())}")

    route = output.get("route")
    if not isinstance(route, str) or route not in ALLOWED_ROUTES:
        errors.append(f"output[{idx}] invalid route: {route}")
    if not isinstance(output.get("query"), dict):
        errors.append(f"output[{idx}].query must be an object")
    if not isinstance(output.get("summary"), str) or output.get("tts_text") != output.get("summary"):
        errors.append(f"output[{idx}].tts_text must match the text summary")

    results = output.get("results")
    signals = output.get("signals")

    if not isinstance(results, list):
        errors.append(f"output[{idx}].results must be list")
        return errors
    if not isinstance(signals, list):
        errors.append(f"output[{idx}].signals must be list")
        return errors

    result_event_ids = set()
    expected_signals = []
    any_guptachar = False

    for ridx, result in enumerate(results):
        if not isinstance(result, dict):
            errors.append(f"output[{idx}].results[{ridx}] must be object")
            continue

        if sorted(result.keys()) != sorted(EXPECTED_RESULT_KEYS):
            errors.append(
                f"output[{idx}].results[{ridx}] keys mismatch: {sorted(result.keys())}"
            )

        if not _is_complete_joined_record(result):
            errors.append(f"output[{idx}].results[{ridx}] has incomplete or invalid fields")
            continue

        result_route = result.get("route")
        if not isinstance(result_route, str) or result_route not in ALLOWED_ROUTES:
            errors.append(
                f"output[{idx}].results[{ridx}] invalid route: {result.get('route')}"
            )

        expected_route = _route_for_result(result)
        if result_route != expected_route:
            errors.append(
                "output[%d].results[%d] route mismatch: got=%s expected=%s"
                % (idx, ridx, result.get("route"), expected_route)
            )

        if expected_route == "guptachar":
            any_guptachar = True

        event_id = result["event_id"]
        if event_id in result_event_ids:
            errors.append(f"output[{idx}].results[{ridx}] repeats event_id: {event_id}")
        result_event_ids.add(event_id)
        expected_signals.append({key: result[key] for key in SIGNAL_KEYS})

    expected_overall_route = "guptachar" if any_guptachar else "samachar"
    if route != expected_overall_route:
        errors.append(
            f"output[{idx}] overall route mismatch: got={route} expected={expected_overall_route}"
        )

    if json.dumps(signals, sort_keys=True) != json.dumps(expected_signals, sort_keys=True):
        errors.append(f"output[{idx}].signals must match the ordered result projection")

    return errors


def validate_expected_file(expected_path: str) -> Tuple[bool, List[str]]:
    errors: List[str] = []

    if not os.path.exists(expected_path):
        return False, [f"expected output not found: {expected_path}"]

    try:
        with open(expected_path, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError) as exc:
        return False, [f"cannot read expected output: {exc}"]

    if not isinstance(payload, dict):
        return False, ["expected payload must be JSON object"]

    if "registry" not in payload or "outputs" not in payload:
        return False, ["expected payload must contain registry and outputs"]

    outputs = payload.get("outputs")
    if not isinstance(outputs, list):
        return False, ["expected outputs must be a list"]

    for idx, output in enumerate(outputs):
        if not isinstance(output, dict):
            errors.append(f"output[{idx}] must be object")
            continue
        errors.extend(_validate_output_object(output, idx))

    return len(errors) == 0, errors


def verify_determinism(
    registry: str,
    queries_path: str,
    expected_path: str,
    base_dir: str,
) -> Tuple[bool, str, str]:
    with tempfile.NamedTemporaryFile(delete=False, suffix=".json") as tmp:
        tmp_path = tmp.name

    try:
        run_queries_file(
            registry=registry,
            queries_path=queries_path,
            output_path=tmp_path,
            base_dir=base_dir,
        )
        expected_hash = _sha256_file(expected_path)
        actual_hash = _sha256_file(tmp_path)
        return expected_hash == actual_hash, expected_hash, actual_hash
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


def main() -> int:
    script_dir = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser(description="Validate deterministic query output")
    parser.add_argument("--registry", default="demo")
    parser.add_argument("--queries", default=os.path.join(script_dir, "fixtures", "sample_queries.json"))
    parser.add_argument("--expected", default=os.path.join(script_dir, "fixtures", "sample_outputs.json"))
    parser.add_argument("--base-dir", default=os.path.join(script_dir, "data"))
    args = parser.parse_args()

    valid, errors = validate_expected_file(args.expected)
    if not valid:
        print("VALIDATION: FAIL")
        for err in errors:
            print(f" - {err}")
        return 1

    deterministic, expected_hash, actual_hash = verify_determinism(
        registry=args.registry,
        queries_path=args.queries,
        expected_path=args.expected,
        base_dir=args.base_dir,
    )

    if not deterministic:
        print("VALIDATION: FAIL")
        print(f" - deterministic hash mismatch")
        print(f" - expected: {expected_hash}")
        print(f" - actual:   {actual_hash}")
        return 1

    print("VALIDATION: PASS")
    print(f" - schema/logic checks: OK")
    print(f" - deterministic hash:  {expected_hash}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
