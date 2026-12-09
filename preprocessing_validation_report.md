# Preprocessing Validation Report — Sprint 2

**Owner:** Tanishka Rajkiran Vinodiya  
**Repository:** `BHIV-Engineering-Exchange/bhiv-News-Ai`  
**Branch:** `tanishka/samachar-validation`  
**Reviewed commit:** `b0933a1`  
**Status:** Source inspection completed; raw-to-clean transformation tests are still required.

## 1. Scope

Reviewed preprocessing-related excerpts in:
- `unified_tools_backend/analysis/news_intelligence_service.py`
- `unified_tools_backend/analysis/entity_extractor.py`
- `unified_tools_backend/ingestion/adapters/structured_adapter.py`
- `unified_tools_backend/ingestion_pipeline.py`

The checks below distinguish code-inspection findings from measured dataset checks. No claim is made that a representative live article was processed end to end.

## 2. Source-level findings

### News text cleanup
The news intelligence service:
- Reads title, content and publication date from the scraped-data dictionary.
- Uses a regular expression for English month abbreviations/names followed by day and year.
- Removes possessive patterns with a regular expression.
- Removes a configured list of scraper-noise phrases using string replacement.

Potential limitations:
- Noise replacement is case-sensitive in the reviewed code.
- Date parsing shown is limited to English month-name formats.
- No evidence in the excerpt that broad whitespace normalization, language-aware cleanup or HTML cleanup occurs in this service.

### Entity input normalization
The entity extractor:
- Decodes byte input using UTF-8 with replacement.
- Converts CRLF/CR to LF.
- Removes selected control characters.
- Preserves original text for resume-header heuristics and creates a whitespace-cleaned copy for NLP.

Potential limitations:
- spaCy falls back to `spacy.blank("en")` when both `en_core_web_lg` and `en_core_web_sm` are unavailable. A blank pipeline does not provide pretrained NER labels by itself.
- The source excerpt includes skills/email/phone patterns, but these should not be reported as returned/exposed fields unless the final return contract includes them.
- Some entity validation/filter helpers appear in the code, but the exact path of every helper should be verified before asserting all are applied.

### Structured JSON/CSV adapter
- Decodes structured input using UTF-8 with BOM handling (`utf-8-sig`).
- Rejects empty or invalid JSON/CSV content.
- Skips fully blank CSV rows.
- Preserves headers and row arrays and builds a text representation.
- Infers format from explicit type or file extension.

Potential CSV gaps visible in the excerpt:
- No demonstrated duplicate-header validation.
- No demonstrated consistent-row-length/schema validation.
- Rows longer than headers receive generated `Column_N` names in the normalized text representation.

### Truth ingestion
- Validates required URL/content/registry-reference fields.
- Generates source hash.
- Normalizes location.
- Classifies source truth level.
- Generates event ID.
- Detects conflicts against in-memory events.
- Validates the assembled record schema near the end of the method.

The docstring phase order does not match the reviewed execution order. Current ingestion timestamp means the entire event record is not fully deterministic even if the event ID is deterministic.

## 3. Measured data checks

On `sankalp-insight-node/exports/weekly_report.csv`:
- 10 rows and 9 columns.
- No nulls.
- No duplicate rows, IDs or titles.
- No invalid timestamps detected.
- `trend_score` range 0.85–1.00; no values outside 0–1.
- `priority_score` range 0.712–0.8396; no values outside 0–1.

These are structural checks on this one small export. They do not prove that preprocessing works correctly on raw scraped input.

## 4. Validation cases still to run

| Case | Expected behavior to verify | Status |
|---|---|---|
| Empty text | Safe empty result or explicit validation error | Not run |
| Whitespace-only text | No crash; predictable empty handling | Not run |
| UTF-8 BOM JSON/CSV | Correct decode | Source path supports BOM handling; runtime test pending |
| Invalid JSON | Explicit parse error | Source path raises; runtime test pending |
| Invalid CSV encoding | Clear validation error | Source path raises; runtime test pending |
| Blank CSV rows | Ignored | Source path filters fully blank rows; runtime test pending |
| CSV inconsistent row widths | Explicitly handled or rejected | Gap to verify |
| Duplicate CSV headers | Explicitly handled or rejected | Gap to verify |
| Mixed-case scraper noise | Removed consistently | Potential case-sensitivity issue |
| Non-English publication date | Parsed or documented as unsupported | Current regex appears English-specific |
| Missing spaCy model | Fallback behavior recorded; NER quality checked | Source fallback exists; runtime model state not recorded |

## 5. Result

The reviewed code contains basic normalization and format parsing safeguards. The main validation risks are model availability, case-sensitive scraper-noise removal, narrow date parsing, and incomplete CSV structural validation. Runtime tests using controlled raw inputs are required before declaring preprocessing validated.
