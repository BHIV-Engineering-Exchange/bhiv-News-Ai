# TANISHKA WORKLOAD FORMULATION AND RESULT DECODING
**Assignment ID:** `BHIV-TAN-QUANTUM-INTEGRATION-002`  
**Work Packages:** `WP-03` (Formulation) & `WP-04` (Result Decoding) — Priority: **P0**  
**Phase / Gate:** Phase B — Gate B (Design Specification — **Pilot Use Case Awaiting Ganesh Approval Before WP-03 Code Implementation**)  
**Date:** 2026-12-24  

---

## 1. Pilot Use Case Alternatives (Decision Required from Ganesh)

Per assignment rules, **arbitrary news text is NEVER submitted directly to QUBO/QCG**. The pilot is strictly bounded to **`N ∈ [2, 4]` (max `6`) binary decision variables**, sourced only from verified public Samachar records (`route="samachar"`, `sensitivity_level="public"`, `is_sensitive=False`, `truth_level >= 2`).

| Option | Pilot Use Case | Existing Samachar Input | Mathematical Problem | Constraint | Recommendation |
| :---: | :--- | :--- | :--- | :--- | :--- |
| **A (Recommended)** | **Claim-Conflict Resolution** | `truth_intelligence/conflict_detector.py` (`ConflictDetector` pairs on shared `registry_reference_id`) | Weighted conflict graph `G=(V,E,w)`: vertices = competing claims (`N=2..4/6`), edges = verified contradictions (`w_uv > 0`). Maximize consistent subset / MaxCut partition separating mutually contradicting claims. | Optional cardinality / anchor-source pinning (`x_anchor = 1` for verified primary source) | **Recommended** — directly reuses existing `ConflictDetector` (7 conflict types already verified in repo) |
| **B** | **Source-Corroboration Graph Partitioning** | Multiple public articles referencing the same event | Signed correlation graph: corroborating edges (`+c_uv`), contradicting edges (`-c_uv`). MaxCut / correlation clustering into agreeing vs opposing clusters. | Non-trivial partition (`0 < ∑x_u < N`) | Viable alternative if claim-level features are sparse |
| **C** | **QUBO-Based Intelligence Selection** | Ranked public Samachar alerts (`signals`, `correlations`) | Select top-k high-value non-redundant alerts maximizing relevance minus redundancy penalty: `min -∑ r_u x_u + λ ∑ c_uv x_u x_v + P(∑x_u - k)^2`. | Exact budget `∑x_u = k` | Closest to existing Impl A `SignalInput` schema, weakest narrative tie to `ConflictDetector` |

> **Ownership boundary:** Samachar constructs the **problem graph / QUBO dict + metadata** (`variable_map`, `objective_fn`, `constraint_fn`, classical baseline). Samachar **does NOT duplicate QAL's `qubo_to_ising` mapper** inside production bridge code. (Any QUBO-to-Ising arithmetic used in standalone verification scripts is strictly for Gate D numerical testing.)

---

## 2. Deterministic Formulation Spec (Option A — Claim-Conflict Resolution)

Given a cluster of `N` public claims (`2 <= N <= 6`) sharing a `registry_reference_id`:

1. **Feature extraction (deterministic, reproducible):**
   - Each claim `u ∈ {0, ..., N-1}` gets a canonical `variable_map[u] = {"claim_id": ..., "event_id": ..., "source_hash": ..., "source_credibility": s_u, "truth_level": t_u}`.
   - Pairwise edge weight `w_uv` between claims `u < v` is computed deterministically from `ConflictDetector` output (conflict count & severity type: `factual_contradiction`, `opposing_claim`, `numeric_incompatibility`, `timeline_inconsistency`, `location_inconsistency`, `policy_contradiction`, `semantic_contradiction`).
   - All weights must be finite floats (`math.isfinite`). Normalize `(u, v)` to canonical upper-triangular order `u < v`.
2. **Decision variables:**
   - Binary vector `x = (x_0, x_1, ..., x_{N-1}) ∈ {0, 1}^N`, where `x_u = 0` places claim `u` in Partition A and `x_u = 1` places claim `u` in Partition B (separating conflicting claims across the cut).
3. **Objective function (MaxCut — maximize):**
   $$C(x) = \sum_{(u,v) \in E,\, u < v} w_{uv} \cdot \mathbb{1}[x_u \neq x_v] = \sum_{(u,v) \in E,\, u < v} w_{uv} (x_u + x_v - 2 x_u x_v)$$
4. **Constraints:**
   - Bounded size: `2 <= N <= 6`, non-empty edge set `|E| >= 1`, no self-loops `u != v`, all `w_uv > 0` finite.
   - Optional feasibility predicate `constraint_fn(x)` (e.g., anchor separation `x_a != x_b` or non-empty partition `0 < sum(x) < N`). Any bitstring violating `constraint_fn` is **rejected as infeasible**.
5. **Eligibility gate:**
   - If `N < 2`, `N > 6`, `|E| == 0`, non-finite weights, or non-public classification → stays on classical pipeline (`CLASSICAL_ONLY` or `403 BLOCKED` for classification failures).
6. **Reproducible exact classical baseline (`N <= 6`):**
   - Exhaustively enumerate all `2^N <= 64` binary assignments `x ∈ {0, 1}^N`.
   - Record:
     - `optimal_bitstrings` (all tied global optima in canonical **domain order** `x_0 x_1 ... x_{N-1}`)
     - `optimal_objective` (exact maximum feasible `C(x)`)
     - `feasible_count` / `total_states` (`2^N`)
     - `algorithm = "exact_brute_force_maxcut"`

---

## 3. Quantum Result Decoder Specification (WP-04)

### Required Interface

```python
def decode_quantum_counts(
    counts: Dict[str, int],
    variable_map: Dict[int, Dict[str, Any]],
    objective_fn: Callable[[Tuple[int, ...]], float],
    constraint_fn: Optional[Callable[[Tuple[int, ...]], bool]] = None,
    *,
    reverse_bitstring: bool = True,   # Qiskit little-endian -> domain order x_0..x_{n-1}
    classical_baseline: Optional[Dict[str, Any]] = None,
    maximize: bool = True,
) -> Dict[str, Any]:
```

### Mandatory Decoding Steps & Invariants

1. **Preserve raw counts verbatim:** Store untouched `raw_counts = dict(counts)` alongside `total_shots = sum(counts.values())`. Reject empty counts, negative values, booleans, non-integer counts, or bitstrings whose length `!= len(variable_map)` or containing chars outside `{'0', '1'}`.
2. **Correct Qiskit little-endian bit ordering:**
   - Qiskit returns bitstrings as `"q_{n-1}...q_1 q_0"` (rightmost char is qubit `0`).
   - Apply **`domain_bits = raw_bitstring[::-1]`** when `reverse_bitstring=True`, so `x_u = int(domain_bits[u])` maps cleanly to `variable_map[u]`.
   - **Asymmetric sanity example (`N=4`):** Raw Qiskit string `"1000"` means `q_3=1, q_2=0, q_1=0, q_0=0`. After `[::-1]` → `"0001"` → `x = (0, 0, 0, 1)` (variable `3` selected, **not** variable `0`!).
3. **Map bits to domain variables:** Attach human-readable `decoded_variables` mapping each `variable_map[u]` entry to its binary assignment `x_u`.
4. **Validate constraints independently:** Evaluate `constraint_fn(x)` on every unique bitstring. **Reject infeasible candidates** from ranked feasible winners; record `infeasible_counts` and `feasible_solution_probability = feasible_shots / total_shots`.
5. **Recompute objective independently:** Call `objective_fn(x)` directly from the problem formulation — never trust pre-computed energy/cut fields returned by QCG/QAL.
6. **Rank feasible candidates deterministically:**
   - Primary key: recomputed objective (`-obj` if `maximize=True`, else `obj`).
   - Deterministic tie-breaker: descending shot count, then lexicographical `domain_bitstring`.
7. **Compute & separate all required metrics (never conflate):**
   - `exact_classical_optimum` (from `classical_baseline`)
   - `best_sampled_feasible_solution` (best objective observed among **feasible** sampled shots — may differ from modal!)
   - `modal_bitstring` (most frequent raw bitstring, reported **with** its own `is_feasible` & `objective` — never assumed optimal or feasible!)
   - `expected_objective` = `sum((count / total_shots) * objective_fn(x) for all sampled states)`
   - `expected_feasible_objective` (conditional on feasible shots, or `None` if 0 feasible shots)
   - `approximation_ratio` = `expected_objective / exact_classical_optimum` (for maximization with `opt > 0`; `None` if undefined/zero)
   - `feasible_solution_probability` = `feasible_shots / total_shots`
   - `optimal_solution_probability` = `optimal_feasible_shots / total_shots`
   - **Hard honesty rule:** Raw sample frequency `count / total_shots` is **NEVER** labeled as calibrated ML confidence.
8. **Persistence & Restart Durability:**
   - Persist **both** `raw_counts` and `decoded_result` (plus `trace_id`, `source_trace_id`, `parent_trace_id`, `qcg_trace_id`, `classification`, `execution_state`, `lifecycle_state`) in `OutputStore` under the fresh `SAM-QBG-*` `trace_id` and in scoped `ReplayStore`.
   - Confirm decoded object round-trips identically after clearing in-memory caches / process restart.

---

## 4. Planned Asymmetric & Edge-Case Decoder Tests (Gate D)

1. **Asymmetric 4-qubit bit ordering:** Raw Qiskit `"1000"` (`q_3=1`) decodes to `domain_bitstring="0001"` (`x=(0,0,0,1)`), matching asymmetric objective weights where `w(3) != w(0)`.
2. **Modal ≠ Optimal & Modal Infeasible:** Counts where `"1111"` has `700/1024` shots (infeasible!) and `"0101"` has `100/1024` shots (feasible optimal). Verify decoder reports `modal_bitstring` as infeasible, rejects it from feasible rankings, and selects `"0101"` as `best_sampled_feasible_solution`.
3. **Independent objective mismatch:** Inject bogus objective value in mock QCG payload; verify decoder ignores it and recomputes exact value from `objective_fn`.
4. **C4 reference counts check:** Verify raw bitstrings `0101` & `1010` evaluate to cut `4.0` (note C4 optimal cuts are palindromes under reversal? Wait — `"0101"[::-1] == "1010"`, so both remain optimal cuts of `4.0`, which is why the asymmetric test #1 above is mandatory!).
5. **All-infeasible counts:** Returns `best_sampled_feasible_solution=None`, `feasible_solution_probability=0.0`, without crashing.
6. **Zero/negative/bool/wrong-length counts:** Raises explicit `ValueError` (fail closed).
