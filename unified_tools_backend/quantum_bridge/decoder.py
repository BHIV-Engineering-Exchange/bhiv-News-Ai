"""Canonical quantum measurement count decoder (WP-04).

Strict invariants:
- Preserves raw QCG counts verbatim.
- Corrects Qiskit little-endian bit ordering via ``bitstring[::-1]``.
- Independently validates constraints and rejects infeasible candidates.
- Independently recomputes objective values from the domain objective function.
- Never treats raw measurement frequency as calibrated confidence.
- Never assumes the most frequent (modal) bitstring is optimal or feasible.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Dict, List, Optional, Tuple


def _validate_counts_and_map(
    counts: Dict[str, int],
    variable_map: Dict[int, Dict[str, Any]],
) -> Tuple[int, int]:
    if not isinstance(variable_map, dict) or not variable_map:
        raise ValueError("variable_map must be a non-empty dict indexed 0..N-1")
    n = len(variable_map)
    expected_keys = set(range(n))
    if set(variable_map.keys()) != expected_keys:
        raise ValueError(f"variable_map keys must be contiguous 0..{n - 1}")
    if not isinstance(counts, dict) or not counts:
        raise ValueError("counts must be a non-empty dict")

    total_shots = 0
    for raw_bits, freq in counts.items():
        if not isinstance(raw_bits, str) or len(raw_bits) != n or any(ch not in "01" for ch in raw_bits):
            raise ValueError(f"Invalid bitstring {raw_bits!r} for {n}-variable problem")
        if not isinstance(freq, int) or isinstance(freq, bool) or freq < 0:
            raise ValueError(f"Invalid shot count {freq!r} for bitstring {raw_bits!r}")
        total_shots += freq

    if total_shots <= 0:
        raise ValueError("Total shot count must be strictly positive")
    return n, total_shots


def _assign_variables(
    assignment: Tuple[int, ...],
    variable_map: Dict[int, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    decoded: List[Dict[str, Any]] = []
    for idx, bit in enumerate(assignment):
        meta = dict(variable_map[idx])
        meta["index"] = idx
        meta["value"] = bit
        decoded.append(meta)
    return decoded


def decode_quantum_counts(
    counts: Dict[str, int],
    variable_map: Dict[int, Dict[str, Any]],
    objective_fn: Callable[[Tuple[int, ...]], float],
    constraint_fn: Optional[Callable[[Tuple[int, ...]], bool]] = None,
    *,
    reverse_bitstring: bool = True,
    classical_baseline: Optional[Dict[str, Any]] = None,
    maximize: bool = True,
) -> Dict[str, Any]:
    """
    Decode raw quantum measurement counts into verified domain candidates.

    Parameters
    ----------
    counts:
        Raw measurement histogram mapping bitstrings -> integer shot counts.
    variable_map:
        Mapping from domain variable index ``0..N-1`` to metadata dict.
    objective_fn:
        Callable taking domain assignment tuple ``(x_0, ..., x_{N-1})`` and
        returning a finite float objective value.
    constraint_fn:
        Optional feasibility predicate taking ``(x_0, ..., x_{N-1})``.
        Defaults to always-feasible when omitted.
    reverse_bitstring:
        When True (default), applies ``bitstring[::-1]`` to convert Qiskit's
        little-endian string (``q_{n-1}...q_0``) into domain order ``x_0..x_{n-1}``.
    classical_baseline:
        Optional exact baseline dict containing ``optimal_objective`` and
        ``optimal_bitstrings`` (in domain order) for comparison metrics.
    maximize:
        When True (default), higher objective is better (e.g., MaxCut).
    """
    _, total_shots = _validate_counts_and_map(counts, variable_map)
    raw_counts = dict(counts)
    check_feasible = constraint_fn or (lambda _x: True)

    feasible_candidates: List[Dict[str, Any]] = []
    infeasible_candidates: List[Dict[str, Any]] = []
    all_candidates: List[Dict[str, Any]] = []

    expected_objective = 0.0
    feasible_weighted_sum = 0.0
    feasible_shots = 0

    for raw_bits, freq in raw_counts.items():
        if freq == 0:
            continue
        domain_bits = raw_bits[::-1] if reverse_bitstring else raw_bits
        assignment = tuple(int(ch) for ch in domain_bits)
        obj_value = float(objective_fn(assignment))
        if not math.isfinite(obj_value):
            raise ValueError(f"Non-finite objective value computed for {domain_bits!r}")
        is_feasible = bool(check_feasible(assignment))
        sample_fraction = freq / total_shots

        expected_objective += sample_fraction * obj_value
        entry = {
            "raw_bitstring": raw_bits,
            "domain_bitstring": domain_bits,
            "assignment": list(assignment),
            "decoded_variables": _assign_variables(assignment, variable_map),
            "count": freq,
            "sample_fraction": round(sample_fraction, 6),
            "is_feasible": is_feasible,
            "objective_value": round(obj_value, 6),
        }
        all_candidates.append(entry)
        if is_feasible:
            feasible_shots += freq
            feasible_weighted_sum += freq * obj_value
            feasible_candidates.append(entry)
        else:
            infeasible_candidates.append(entry)

    def _objective_sort_key(item: Dict[str, Any]) -> Tuple[float, int, str]:
        score = -item["objective_value"] if maximize else item["objective_value"]
        return (score, -item["count"], item["domain_bitstring"])

    feasible_candidates.sort(key=_objective_sort_key)
    infeasible_candidates.sort(key=lambda item: (-item["count"], item["domain_bitstring"]))
    all_candidates.sort(key=lambda item: (-item["count"], item["domain_bitstring"]))

    modal_candidate = all_candidates[0] if all_candidates else None
    best_feasible = feasible_candidates[0] if feasible_candidates else None

    expected_feasible_obj = (
        round(feasible_weighted_sum / feasible_shots, 6)
        if feasible_shots > 0
        else None
    )
    feasible_prob = round(feasible_shots / total_shots, 6)

    exact_opt: Optional[float] = None
    optimal_prob: Optional[float] = None
    approx_ratio: Optional[float] = None
    matches_classical_opt: Optional[bool] = None
    gap_to_classical: Optional[float] = None

    if isinstance(classical_baseline, dict) and classical_baseline.get("optimal_objective") is not None:
        exact_opt = float(classical_baseline["optimal_objective"])
        if exact_opt != 0.0:
            if maximize and exact_opt > 0.0:
                approx_ratio = round(expected_objective / exact_opt, 6)
            elif not maximize and expected_objective != 0.0:
                approx_ratio = round(exact_opt / expected_objective, 6)
        tol = 1e-6
        opt_shots = sum(
            cand["count"]
            for cand in feasible_candidates
            if abs(cand["objective_value"] - exact_opt) <= tol
        )
        optimal_prob = round(opt_shots / total_shots, 6)
        if best_feasible is not None:
            diff = (
                exact_opt - best_feasible["objective_value"]
                if maximize
                else best_feasible["objective_value"] - exact_opt
            )
            gap_to_classical = round(diff, 6)
            matches_classical_opt = abs(diff) <= tol

    return {
        "bit_order_correction": "reversed_qiskit_little_endian" if reverse_bitstring else "unchanged",
        "total_shots": total_shots,
        "raw_counts": raw_counts,
        "exact_classical_optimum": exact_opt,
        "best_sampled_feasible_solution": best_feasible,
        "modal_bitstring": modal_candidate,
        "expected_objective": round(expected_objective, 6),
        "expected_feasible_objective": expected_feasible_obj,
        "approximation_ratio": approx_ratio,
        "feasible_solution_probability": feasible_prob,
        "optimal_solution_probability": optimal_prob,
        "matches_classical_optimum": matches_classical_opt,
        "gap_to_classical_optimum": gap_to_classical,
        "feasible_candidate_count": len(feasible_candidates),
        "infeasible_candidate_count": len(infeasible_candidates),
        "feasible_candidates": feasible_candidates,
        "infeasible_candidates": infeasible_candidates,
        "frequency_is_calibrated_confidence": False,
        "note": (
            "Raw measurement frequencies represent empirical shot proportions, "
            "not calibrated ML confidence. Modal bitstrings are not assumed optimal or feasible."
        ),
    }
