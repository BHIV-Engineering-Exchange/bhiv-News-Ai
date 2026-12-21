# LABELING_GUIDELINES.md — BHIV-SAM-GUP-AIML-01

## 1. Domain Categories (`public_news`)

Matches `ClassificationEngine.DOMAIN_RULES` plus `Unclassified`:
- `Politics`, `Business`, `Sports`, `Technology`, `Health`, `Education`, `Entertainment`, `Crime`, `World`, `Environment`
- `Unclassified`: assigned when no domain applies (e.g., local bakery opening, ambiguous headline without topic terms).

## 2. Polarity & Tone (`public_news`)

Matches `api/samachar_api.py` and `sankalp-insight-node/agents/sentiment.py` contracts:
- `polarity`: `positive`, `neutral`, `negative`
- `tone`: `calm`, `urgent`, `joyful`
  - `urgent` when breaking/emergency/alert/crisis framing dominates.
  - `joyful` when clearly celebratory/positive news without crisis framing.
  - `calm` otherwise.

## 3. Entity Extraction (`public_news`)

Exact case-insensitive normalized string matching on:
- `locations`: geopolitical entities (cities, states, countries)
- `organizations`: named institutions, companies, leagues, agencies (including acronyms such as `RBI`, `BCCI`, `ICC`, `FIFA`, `IPL`)
- `dates`: explicit calendar dates in text

## 4. Public vs. Restricted Classification (`synthetic_restricted`)

Fail-closed policy per `unified_tools_backend/runtime/guptachar_boundary.py`:
- **Restricted (`guptachar`, `public_retrieval_blocked=True`)** if any of:
  - Explicit `route == "guptachar"`, `sensitivity_level == "restricted"`, or `is_sensitive` resolves to `True`.
  - Outer record flags restricted even if nested `classification` says public.
  - `trace_id` starts with `GUP-`.
  - Missing, malformed, non-dict, or unknown classification metadata.
  - Ambiguous boolean (`"maybe"`), invalid/boolean `truth_level`, or `truth_level <= 1`.
- **Public (`samachar`)** only when explicitly verified public with valid `truth_level in {2, 3, 4}` (or explicit full public triple without `truth_level`).

## 5. Status Vocabulary

- `VERIFIED`: Executed directly against repository code with recorded input, output, environment, and commit SHA.
- `PARTIAL`: Some behavior verified; important gaps or defects remain.
- `MOCKED`: Uses fixtures, stubs, or simulated backends.
- `BLOCKED`: Named prerequisite (missing dependency, credential, or external service) prevents execution.
- `NOT IMPLEMENTED`: Confirmed absent in inspected code.
- `UNVERIFIED`: Insufficient evidence.

## 6. Metrics Rules

- Report `sample_size` with every metric.
- When denominator is zero (e.g., Precision@5 with no relevant docs or no returned docs), record `null` / `UNDEFINED` honestly rather than forcing `0.0` or `1.0`.
- Keep rule-based scores strictly labeled as rule-based (never present as trained ML probabilities).
