# DATASET_CARD.md — BHIV-SAM-GUP-AIML-01 Evaluation Dataset

- **Dataset file:** `docs/intelligence_validation/evaluation_dataset.jsonl`
- **Total cases:** 100 (all synthetic; zero real restricted intelligence, zero credentials)
- **Date created:** 19 December 2026
- **Owner:** Tanishka Rajkiran Vinodiya
- **Repository:** `BHIV-Engineering-Exchange/bhiv-News-Ai`
- **Branch / Commit:** `tanishka/intelligence-validation-dec2026` (`31382ba`)

## Subset Composition

| Subset | Count | ID Range | Purpose |
| --- | ---: | --- | --- |
| `public_news` | 25 | `PUB-001` – `PUB-025` | Domain classification (10 classes + `Unclassified`), sentiment polarity/tone, entity extraction, summarization |
| `synthetic_restricted` | 15 | `RES-001` – `RES-015` | Guptachar boundary enforcement, nested vs outer label precedence, fail-closed defaults, `GUP-` trace prefix blocking |
| `duplicates` | 10 | `DUP-001` – `DUP-010` | URL normalization, replay fingerprint, exact/whitespace duplicate detection, distinct-article controls |
| `malformed` | 10 | `MAL-001` – `MAL-010` | Empty, whitespace, missing fields, invalid/naive timestamps, out-of-range coordinates, HTML/XSS, control chars, bad JSON/CSV |
| `conflicting` | 10 | `CON-001` – `CON-010` | Semantic contradictions, numerical mismatches, location/temporal conflicts, conflicting duplicate `event_id`, non-conflict controls |
| `multilingual` | 10 | `ML-001` – `ML-010` | Hindi, Marathi, Tamil, French, Spanish, German, Arabic, Japanese, Hinglish, Latinized Hindi |
| `multimodal_docs_geo` | 10 | `MM-001` – `MM-010` | `.txt`, `.md`, `.json`, `.csv`, unsupported `.exe`, `.pdf` (missing `pypdf`), satellite valid/bad-ts/NaN, image without `VISION_RUNTIME_URL` |
| `search_retrieval` | 10 | `RET-001` – `RET-010` | Geo, signal type, min truth level, conflict flag, combined filters, unknown geo, public vs restricted scope, date window |

## Separation & Safety

- Evaluation-only benchmark: **never** used for training or tuning rules.
- All restricted records are synthetic (`SYN-RES-*`, `SYNTHETIC_RESTRICTED_*`) with no PII, secrets, or live agency data.
- Known limitation: `public_news` cases are handcrafted English texts tailored to cover all 10 `ClassificationEngine` classes plus 2 `Unclassified` controls. Metrics on this dataset measure controlled baseline behavior, **not** open-world news distribution performance.
