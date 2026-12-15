# Input / Output Comparison — Sprint 2



**Owner:** Tanishka Rajkiran Vinodiya

**Repository:** `BHIV-Engineering-Exchange/bhiv-News-Ai`

**Branch:** `tanishka/samachar-validation`

**Reviewed commit:** `b0933a1`

**Status:** Partial comparison; shared IDs verified, full field equality pending.



## 1. Files compared



- Input/export A: `sankalp-insight-node/exports/weekly_report.csv`

- Input/export B: `sankalp-insight-node/exports/weekly_report.json`



The JSON export has top-level keys `generated_at` and `items`.



## 2. Observed structural comparison



| Check | CSV | JSON |

|---|---:|---:|

| Records | 10 rows | 10 items |

| Identifier field | `id` | `id` |

| Shared identifiers | 10 | 10 |

| Null/empty checks | No nulls in CSV columns | Full JSON null audit not recorded |



All 10 CSV IDs were present in the JSON item list. This confirms identifier overlap, not complete equality of record contents.



## 3. CSV field profile



CSV columns:

- `id`

- `title`

- `category`

- `language`

- `polarity`

- `tone`

- `trend_score`

- `priority_score`

- `timestamp`



The JSON item schema contains additional fields in the inspected first item, including:

- `url`

- `source`

- `summary_short`

- `summary_medium`

- `audio_path`

- `audio_duration`

- `voice_used`

- `synthesis_status`

- `avatar`



The JSON export therefore appears to carry a richer output shape than the CSV report.



## 4. Comparison not yet completed



A field-by-field comparison by ID has not been run. Specifically, the following remain unknown:

- Whether title/category/language/polarity/tone values match exactly.

- Whether timestamps use identical formatting and timezone semantics.

- Whether score values match exactly or have rounding differences.

- Whether JSON contains duplicate IDs or null values in fields not represented in CSV.

- Whether URL/source/summary/audio fields are valid and traceable to source articles.



## 5. Suggested reproducible comparison



Run the following from the repository root using the active project environment. It reports common-field mismatches without assuming that extra JSON fields are errors.



```python

import json

import pandas as pd



csv_path = "sankalp-insight-node/exports/weekly_report.csv"

json_path = "sankalp-insight-node/exports/weekly_report.json"



df = pd.read_csv(csv_path)

with open(json_path, encoding="utf-8") as f:

    payload = json.load(f)



items = payload["items"]

json_by_id = {str(item["id"]): item for item in items}



common_fields = [c for c in df.columns if c != "id"]

mismatches = []



for _, row in df.iterrows():

    key = str(row["id"])

    item = json_by_id.get(key)

    if item is None:

        mismatches.append((key, "MISSING_JSON_RECORD", None, None))

        continue

    for field in common_fields:

        left = row[field]

        right = item.get(field)

        if pd.isna(left):

            equal = right is None

        elif isinstance(left, (int, float)):

            try:

                equal = float(left) == float(right)

            except (TypeError, ValueError):

                equal = False

        else:

            equal = str(left) == str(right)

        if not equal:

            mismatches.append((key, field, left, right))



print("CSV rows:", len(df))

print("JSON items:", len(items))

print("CSV IDs missing from JSON:", sorted(set(df["id"].astype(str)) - set(json_by_id)))

print("Field mismatches:", len(mismatches))

for mismatch in mismatches:

    print(mismatch)

```



If the CSV and JSON use different field names or intended transformations, document the mapping rather than treating every difference as a defect.



## 6. Result



**10/10 IDs overlap.** Full input/output equivalence is not yet established. Attach the script output after running it and review any mismatches before declaring the export consistent.





## CSV/JSON export comparison update



- CSV records: 10

- JSON records: 10

- Matching IDs: 10

- IDs missing from either export: 0

- Title mismatches: 2



The mismatches are:

1. BBC article `cy4zejgz3z9o#0`: spacing and punctuation differ between CSV and JSON.

2. BBC article `czezydp4l97o#0`: `270 000` in CSV versus `270,000` in JSON.



The source of the differences has not been established; neither export is assumed to be authoritative.


## Classical text pipeline smoke-test comparison

Controlled input: sample Microsoft AI research article.

Observed output:
- Technology classification with Business as secondary category.
- Four matched keywords.
- No extracted names or organizations.
- Publication date returned as December 10, 2026.
- Empty evidence object.
- Confidence score: 57.0.

The service returned all expected output sections and a successful processing trace. Entity extraction and evidence completeness require further validation.

## Real repository article input/output validation

Input: BBC article record `scraped_1770450108161_afgz7ifpg`.

- Stored description length: 150 characters
- Recorded original content length: 10,237 characters
- Pipeline execution: SUCCESS
- Classification: Unclassified
- Classification confidence: 0.0
- Extracted entities: none
- Evidence: empty
- All six processing stages completed.

The short stored description produced no classification keywords or extracted entities. Full article text was unavailable, so full-content processing remains unverified.

## Frontend response retention comparison — 10 December 2026

Backend processing input:
- The unified workflow uses the full scraped article content for vetting and summarization.
- The final workflow response's `scraped_data` object contains metadata and content length, not the original article body.

Frontend mapping:
- `mapToWorkflowResult()` reconstructs `scraped_data` with title, content_length, author and date.
- The original content field is not copied into the mapped frontend result.
- `AnalyzeClient.tsx` stores the mapped result in component state.

Persistence:
- `saveScrapedNews()` stores its supplied `scrapedData` argument and truncates the separate description field to 200 characters.
- The API route forwards the supplied `scrapedData` JSON to Prisma.
- No invocation of `saveScrapedNews()` was found in the repository-wide TypeScript search.

Conclusion:
The inspected analysis response path does not retain the full article body. The exact path used to create the existing BBC saved-news record remains unverified. The 150-character-description pipeline test must not be treated as a full-article validation.
