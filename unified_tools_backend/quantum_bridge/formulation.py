"""Bounded Claim-Conflict Resolution formulation & exact classical baselines (WP-03).

Approved pilot scope:
- Use case: Claim-conflict resolution (leveraging existing ``ConflictDetector``).
- Qubit bounds: 2 <= N <= 4.
- Public Samachar records only (enforced upstream in EligibilityGate / Service).
- Does NOT duplicate QAL's ``qubo_to_ising`` implementation.
"""

from __future__ import annotations

import math
from pathlib import Path
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from truth_intelligence.conflict_detector import ConflictDetector  # noqa: E402


PILOT_MIN_NODES = 2
PILOT_MAX_NODES = 4

_CONFLICT_SEVERITY_WEIGHTS: Dict[str, float] = {
    "factual_contradiction": 2.0,
    "opposing_claim": 1.8,
    "numeric_incompatibility": 1.5,
    "timeline_inconsistency": 1.2,
    "location_inconsistency": 1.2,
    "policy_contradiction": 1.4,
    "semantic_contradiction": 1.0,
}


class FormulationError(ValueError):
    """Raised when intelligence inputs cannot form a valid bounded workload."""


def _normalize_edges(
    num_nodes: int,
    edges: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    if num_nodes < PILOT_MIN_NODES or num_nodes > PILOT_MAX_NODES:
        raise FormulationError(
            f"num_nodes ({num_nodes}) must be within approved pilot bounds "
            f"[{PILOT_MIN_NODES}, {PILOT_MAX_NODES}]"
        )
    if not edges:
        raise FormulationError("Non-empty edges list is required")

    aggregated: Dict[Tuple[int, int], float] = {}
    for edge in edges:
        u = int(edge["u"])
        v = int(edge["v"])
        weight = float(edge.get("weight", 1.0))
        if u < 0 or v < 0 or u >= num_nodes or v >= num_nodes or u == v:
            raise FormulationError(f"Invalid edge ({u}, {v}) for num_nodes={num_nodes}")
        if not math.isfinite(weight) or weight <= 0.0:
            raise FormulationError(f"Edge weight must be finite and positive, got {weight!r}")
        key = (u, v) if u < v else (v, u)
        aggregated[key] = round(aggregated.get(key, 0.0) + weight, 6)

    return [
        {"u": u, "v": v, "weight": w}
        for (u, v), w in sorted(aggregated.items())
    ]


def build_maxcut_objective(
    edges: List[Dict[str, Any]],
) -> Callable[[Tuple[int, ...]], float]:
    """Return independent MaxCut objective evaluator in domain order x_0..x_{N-1}."""
    def _objective(assignment: Tuple[int, ...]) -> float:
        cut_value = 0.0
        for edge in edges:
            if assignment[edge["u"]] != assignment[edge["v"]]:
                cut_value += float(edge["weight"])
        return cut_value

    return _objective


def build_partition_constraint(
    num_nodes: int,
    *,
    require_non_trivial_partition: bool = True,
    anchor_constraints: Optional[Dict[int, int]] = None,
) -> Callable[[Tuple[int, ...]], bool]:
    """Build deterministic feasibility predicate over domain assignments."""
    anchors: Dict[int, int] = {}
    if anchor_constraints:
        for k, v in anchor_constraints.items():
            idx = int(k)
            val = int(v)
            if idx < 0 or idx >= num_nodes or val not in (0, 1):
                raise FormulationError(f"Invalid anchor constraint {k}={v}")
            anchors[idx] = val

    def _is_feasible(assignment: Tuple[int, ...]) -> bool:
        if len(assignment) != num_nodes:
            return False
        if require_non_trivial_partition:
            total_ones = sum(assignment)
            if total_ones == 0 or total_ones == num_nodes:
                return False
        for idx, required in anchors.items():
            if assignment[idx] != required:
                return False
        return True

    return _is_feasible


def build_qubo_dict(
    num_nodes: int,
    edges: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """
    Build upper-triangular MaxCut minimization QUBO matrix Q for E(x) = -Cut(x).

    Does NOT perform Ising conversion (owned exclusively by QAL).
    """
    normalized = _normalize_edges(num_nodes, edges)
    q_upper: Dict[str, float] = {}
    for edge in normalized:
        u, v, w = edge["u"], edge["v"], float(edge["weight"])
        du, dv, uv = f"{u},{u}", f"{v},{v}", f"{u},{v}"
        q_upper[du] = round(q_upper.get(du, 0.0) - w, 6)
        q_upper[dv] = round(q_upper.get(dv, 0.0) - w, 6)
        q_upper[uv] = round(q_upper.get(uv, 0.0) + 2.0 * w, 6)
    return {
        "sense": "minimize",
        "constant": 0.0,
        "num_variables": num_nodes,
        "upper_triangular": q_upper,
        "relation_to_cut": "Cut(x) = -E_QUBO(x)",
    }


def solve_maxcut_baseline(
    *,
    num_nodes: int,
    edges: List[Dict[str, Any]],
    require_non_trivial_partition: bool = True,
    anchor_constraints: Optional[Dict[int, int]] = None,
) -> Dict[str, Any]:
    """
    Exact brute-force MaxCut baseline for bounded graphs (N <= 4 pilot, supports up to 6).

    Bitstrings are returned strictly in **domain order** ``x_0 x_1 ... x_{N-1}``.
    """
    if num_nodes < PILOT_MIN_NODES or num_nodes > 6:
        raise FormulationError(f"Exact baseline supports 2..6 nodes, got {num_nodes}")
    normalized_edges = _normalize_edges(num_nodes, edges) if num_nodes <= PILOT_MAX_NODES else [
        {
            "u": min(int(e["u"]), int(e["v"])),
            "v": max(int(e["u"]), int(e["v"])),
            "weight": float(e.get("weight", 1.0)),
        }
        for e in edges
    ]
    objective_fn = build_maxcut_objective(normalized_edges)
    constraint_fn = build_partition_constraint(
        num_nodes,
        require_non_trivial_partition=require_non_trivial_partition,
        anchor_constraints=anchor_constraints,
    )

    best_obj = -math.inf
    optimal_bitstrings: List[str] = []
    feasible_count = 0
    total_states = 1 << num_nodes

    for mask in range(total_states):
        assignment = tuple((mask >> idx) & 1 for idx in range(num_nodes))
        if not constraint_fn(assignment):
            continue
        feasible_count += 1
        obj = objective_fn(assignment)
        domain_bits = "".join(str(b) for b in assignment)
        if obj > best_obj + 1e-9:
            best_obj = obj
            optimal_bitstrings = [domain_bits]
        elif abs(obj - best_obj) <= 1e-9:
            optimal_bitstrings.append(domain_bits)

    if feasible_count == 0:
        return {
            "algorithm": "exact_brute_force_maxcut",
            "bit_order": "domain_order_x0_to_xn_minus_1",
            "optimal_objective": None,
            "optimal_bitstrings": [],
            "best_bitstring": None,
            "cut_value": None,
            "feasible_count": 0,
            "total_states": total_states,
        }

    optimal_bitstrings.sort()
    return {
        "algorithm": "exact_brute_force_maxcut",
        "bit_order": "domain_order_x0_to_xn_minus_1",
        "optimal_objective": round(best_obj, 6),
        "optimal_bitstrings": optimal_bitstrings,
        "best_bitstring": optimal_bitstrings[0],
        "cut_value": round(best_obj, 6),
        "feasible_count": feasible_count,
        "total_states": total_states,
    }


def formulate_claim_conflict_graph(
    *,
    claims: List[Dict[str, Any]],
    registry_reference_id: str,
    require_non_trivial_partition: bool = True,
    anchor_constraints: Optional[Dict[int, int]] = None,
) -> Dict[str, Any]:
    """
    Transform 2..4 verified public Samachar claims into a weighted conflict graph
    using ``ConflictDetector``, plus variable map, QUBO dict, and exact baseline.
    """
    ref_id = str(registry_reference_id or "").strip()
    if not ref_id:
        raise FormulationError("registry_reference_id is required for claim-conflict formulation")
    n = len(claims)
    if n < PILOT_MIN_NODES or n > PILOT_MAX_NODES:
        raise FormulationError(
            f"Claim count ({n}) must be between {PILOT_MIN_NODES} and {PILOT_MAX_NODES} for pilot"
        )

    detector = ConflictDetector()
    variable_map: Dict[int, Dict[str, Any]] = {}
    normalized_claims: List[Dict[str, Any]] = []

    for idx, claim in enumerate(claims):
        if not isinstance(claim, dict):
            raise FormulationError(f"Claim at index {idx} must be a dict")
        event = dict(claim)
        event["registry_reference_id"] = ref_id
        event_id = str(event.get("event_id") or event.get("claim_id") or f"CLM-{idx:02d}")
        event.setdefault("event_id", event_id)
        normalized_claims.append(event)
        variable_map[idx] = {
            "claim_id": event_id,
            "source_hash": event.get("source_hash"),
            "label": str(event.get("label") or event.get("summary") or event_id)[:160],
            "truth_level": event.get("truth_level"),
        }

    raw_edges: List[Dict[str, Any]] = []
    pair_details: List[Dict[str, Any]] = []
    for i in range(n):
        for j in range(i + 1, n):
            detail = detector.detect_conflicts_with_details(
                ref_id,
                [normalized_claims[i], normalized_claims[j]],
            )
            if detail.get("conflict_flag"):
                conflict_types = sorted(detail.get("conflict_types") or [])
                weight = round(
                    sum(_CONFLICT_SEVERITY_WEIGHTS.get(ct, 1.0) for ct in conflict_types) or 1.0,
                    6,
                )
                raw_edges.append({"u": i, "v": j, "weight": weight})
                pair_details.append({
                    "pair": [i, j],
                    "claim_ids": [variable_map[i]["claim_id"], variable_map[j]["claim_id"]],
                    "conflict_types": conflict_types,
                    "conflicting_fields": sorted(detail.get("conflicting_fields") or []),
                    "weight": weight,
                })

    if not raw_edges:
        raise FormulationError(
            "No contradictions detected among provided claims; workload stays classical-only"
        )

    edges = _normalize_edges(n, raw_edges)
    qubo = build_qubo_dict(n, edges)
    baseline = solve_maxcut_baseline(
        num_nodes=n,
        edges=edges,
        require_non_trivial_partition=require_non_trivial_partition,
        anchor_constraints=anchor_constraints,
    )
    return {
        "workload_type": "CLAIM_CONFLICT_MAXCUT",
        "registry_reference_id": ref_id,
        "num_nodes": n,
        "edges": edges,
        "conflict_details": pair_details,
        "variable_map": variable_map,
        "qubo": qubo,
        "classical_baseline": baseline,
        "constraints": {
            "require_non_trivial_partition": require_non_trivial_partition,
            "anchor_constraints": dict(anchor_constraints or {}),
        },
    }


def interpret_conflict_partition(
    *,
    assignment: Tuple[int, ...],
    variable_map: Dict[int, Dict[str, Any]],
) -> Dict[str, Any]:
    """Translate a binary partition assignment back into claim-group intelligence."""
    partition_a: List[Dict[str, Any]] = []
    partition_b: List[Dict[str, Any]] = []
    for idx, bit in enumerate(assignment):
        item = dict(variable_map[idx])
        item["index"] = idx
        if bit == 0:
            partition_a.append(item)
        else:
            partition_b.append(item)
    return {
        "partition_a_claims": partition_a,
        "partition_b_claims": partition_b,
        "summary": (
            f"Separated {len(partition_a)} claim(s) in Partition A vs "
            f"{len(partition_b)} claim(s) in Partition B to maximize contradiction separation."
        ),
    }


def build_variable_map_for_edges(num_nodes: int) -> Dict[int, Dict[str, Any]]:
    return {
        idx: {"claim_id": f"NODE-{idx}", "label": f"Signal node {idx}"}
        for idx in range(num_nodes)
    }


def solve_signal_ranking_exact(
    *,
    signals: List[Any],
    correlations: List[Any],
    allow_empty: bool = True,
) -> Dict[str, Any]:
    """
    Exact brute-force signal ranking scorer (fixes NEW-09 by including mask 0
    when ``allow_empty=True``).
    """
    n = len(signals)
    if n == 0:
        return {
            "ranked_signals": [],
            "optimal_bitstring": None,
            "optimal_score": None,
            "selected_signal_ids": [],
            "algorithm": "exact_brute_force_signal_ranking",
        }

    ranked = sorted(
        (
            {
                "index": idx,
                "signal_id": sig.signal_id,
                "label": sig.label,
                "weight": float(sig.weight),
            }
            for idx, sig in enumerate(signals)
        ),
        key=lambda item: (-item["weight"], item["signal_id"]),
    )

    best_score = float("-inf")
    best_mask = 0
    start_mask = 0 if allow_empty else 1
    for mask in range(start_mask, 1 << n):
        score = sum(
            float(signals[idx].weight)
            for idx in range(n)
            if (mask >> idx) & 1
        )
        for corr in correlations:
            if ((mask >> corr.source_index) & 1) and ((mask >> corr.target_index) & 1):
                score += float(corr.coupling)
        if score > best_score:
            best_score = score
            best_mask = mask

    domain_bitstring = "".join("1" if ((best_mask >> idx) & 1) else "0" for idx in range(n))
    selected_ids = [
        signals[idx].signal_id
        for idx in range(n)
        if (best_mask >> idx) & 1
    ]
    return {
        "ranked_signals": ranked,
        "optimal_bitstring": domain_bitstring,
        "optimal_objective": round(best_score, 6),
        "optimal_score": round(best_score, 6),
        "selected_signal_ids": selected_ids,
        "algorithm": "exact_brute_force_signal_ranking",
    }
