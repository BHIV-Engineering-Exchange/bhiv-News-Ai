# Dataset Validation Report — Sprint 2

**Owner:** Tanishka Rajkiran Vinodiya  
**Repository:** `BHIV-Engineering-Exchange/bhiv-News-Ai`  
**Branch:** `tanishka/samachar-validation`  
**Reviewed commit:** `b0933a1`  
**Status:** Basic structural checks completed on the inspected export; provenance and semantic correctness remain unverified.

## 1. Dataset inventory

Potential data/fixture/export files identified during repository inventory:

| File | Observed contents | Interpretation |
|---|---|---|
| `sankalp-insight-node/exports/weekly_report.csv` | 10 rows, 9 columns | Small report export; provenance not established |
| `sankalp-insight-node/exports/weekly_report.json` | `generated_at` plus 10 `items` | JSON export with same 10 IDs as CSV |
| `sankalp-insight-node/exports/sample_integration.json` | 0 bytes | Empty file; not usable as a dataset |
| `blackhole-frontend/data/news-articles.json` | One BBC article record | Sample/demo-like article file; provenance not verified |
| `intelligence_query/data/demo_intel_events.json` | 4 events | Demo fixture |
| `intelligence_query/data/demo_signals.json` | 4 signals | Demo fixture |
| `intelligence_query/fixtures/sample_outputs.json` | 2 outputs | Test/sample fixture |
| `intelligence_query/fixtures/sample_queries.json` | 3 queries | Test/sample fixture |
| `truth_signals.json` | Truth-signal records | Fixture/reference data; not independently verified ground truth |

Do not label these files as a verified production dataset without source-owner confirmation.

## 2. CSV structural validation

File: `sankalp-insight-node/exports/weekly_report.csv`

| Check | Result |
|---|---:|
| Rows | 10 |
| Columns | 9 |
| Null values | 0 in every column |
| Duplicate full rows | 0 |
| Duplicate IDs | 0 |
| Duplicate titles | 0 |
| Invalid timestamps | 0 |
| `trend_score` range | 0.85–1.00 |
| `trend_score` outside 0–1 | 0 |
| `priority_score` range | 0.712–0.8396 |
| `priority_score` outside 0–1 | 0 |

Columns: `id`, `title`, `category`, `language`, `polarity`, `tone`, `trend_score`, `priority_score`, `timestamp`.

Observed pandas dtypes: object for text/ID/timestamp columns; float64 for `trend_score` and `priority_score`. Timestamp was parsed/checked successfully, but the stored column remained object/string in the initial dataframe inspection.

## 3. JSON export validation

File: `sankalp-insight-node/exports/weekly_report.json`

- Top-level keys: `generated_at`, `items`.
- Item count: 10.
- CSV/JSON ID overlap: 10 of 10.
- First item includes fields such as `id`, `title`, `url`, `source`, summaries, category, language, polarity, tone, timestamp, audio metadata, trend score and priority score.

**Important:** Matching IDs proves record-key overlap only. A complete field-by-field CSV-to-JSON equality comparison has not been recorded. Do not claim the exports are identical.

## 4. Data-quality interpretation

### Passed structural checks
- No nulls in the inspected 10-row CSV.
- No duplicate rows, IDs or titles in that CSV.
- All inspected timestamps parsed.
- Both score columns stayed within the expected numeric 0–1 range.
- JSON contained 10 items and all 10 CSV IDs appeared in JSON.

### Not validated
- Dataset origin, collection period and source licensing/provenance.
- Whether article labels (`category`, `polarity`, `tone`) are factually correct.
- Whether `trend_score` and `priority_score` are calculated correctly.
- Whether summaries accurately represent source articles.
- Whether the JSON values match CSV values field by field.
- Representativeness or class balance; 10 rows are too few for meaningful model-performance conclusions.

## 5. Recommended next checks

1. Ask the data owner to confirm whether `weekly_report` is a demo export, test artifact or production-derived sample.
2. Compare CSV and JSON field values by ID for every shared field.
3. Validate category/polarity/tone against manually reviewed examples.
4. Inspect score-generation code and document its formula/range.
5. Obtain a larger, provenance-documented dataset before making performance claims.

## 6. Result

**Structural validation of the 10-row CSV: passed for the checks listed above.** Dataset provenance, semantic correctness, score validity and full CSV/JSON equivalence are still open.


## CSV and JSON comparison update

The weekly report CSV and JSON exports each contain 10 records. All 10 IDs match. Two title-field differences were found:

- `https://www.bbc.co.uk/news/articles/cy4zejgz3z9o#0`: CSV has `ineast  but`; JSON has `in east, but`.
- `https://www.bbc.co.uk/news/articles/czezydp4l97o#0`: CSV has `270 000`; JSON has `270,000`.

No IDs were missing from either export. The cause and authoritative version of these title differences remain unverified.

## Real article record availability limitation

The BBC record in `blackhole-frontend/data/news-articles.json` reports an original scraped content length of 10,237 characters. However, the stored description used for this validation contains only 150 characters. The full article text was not available in the inspected record. The pipeline test therefore validates only the stored title and description, not the complete original article.
