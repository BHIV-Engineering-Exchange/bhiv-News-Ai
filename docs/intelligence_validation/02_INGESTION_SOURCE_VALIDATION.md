# 02 — Ingestion Source Validation

- **Assignment:** BHIV-SAM-GUP-AIML-01 · **Commit:** `31382ba` · **Timestamp:** `2026-12-19T09:27:22Z`
- **Evidence:** `docs/intelligence_validation/evaluation_results.json`

| Source / Adapter | File | Positive Test | Negative Test | Status |
| --- | --- | --- | --- | --- |
| Plain Text (`.txt`) | `ingestion/adapters/text_adapter.py` | `MM-001` (`chars=41`) PASS | `MAL-001` empty rejected PASS; **`MAL-002` whitespace-only rejected PASS (fixed)** | **VERIFIED** (local) |
| Markdown (`.md`) | `ingestion/adapters/markdown_adapter.py` | `MM-002` (`chars=45`) PASS | Covered via empty/limit checks in adapter | **VERIFIED** (local) |
| JSON (`.json`) | `ingestion/adapters/structured_adapter.py` | `MM-003` (`format=json`) PASS | `MAL-009` malformed JSON rejected PASS | **VERIFIED** (local) |
| CSV (`.csv`) | `ingestion/adapters/structured_adapter.py` | `MM-004` (`rows=2`) PASS | `MAL-010` empty CSV rejected PASS; `MM-005` `.exe` rejected PASS | **VERIFIED** (local) |
| PDF (`.pdf`) | `ingestion/adapters/document_pdf_adapter.py` | Valid 1-page PDF (`pages=1`) PASS; `BoundedText()` streaming fix applied (**DEF-ING-05**) | Empty PDF & corrupt PDF (`MM-006`) rejected cleanly via `pypdf==5.4.0` PASS | **VERIFIED** (local) |
| DOCX (`.docx`) | `ingestion/adapters/document_docx_adapter.py` | Paragraph + table extracted (`'BHIV intelligence briefing for Delhi.\nRegion | Delhi'`) PASS | Empty & non-zip corrupt bytes rejected cleanly PASS | **VERIFIED** (local) |
| Satellite Feed | `analysis/satellite_intelligence_service.py` | `MM-007` (`SAT-IN-01`, `replay=MISS`) PASS | `MAL-004` bad TS, `MAL-005`/`MM-008` naive TS, `MM-009` `NaN` metadata all rejected PASS | **VERIFIED** (envelope only; no imagery ML) |
| Manual Intelligence | `analysis/manual_intelligence_service.py` | Unit tests pass (`test_manual_intelligence_service.py`) | Empty input rejected | **VERIFIED** (local) |
| Image / Vision | `analysis/vision_intelligence_service.py` | — | `MM-010` raises `ValueError: VISION_RUNTIME_URL environment variable is not configured` | **BLOCKED** |
| Video | `blackhole-frontend/app/ttv/`, `main.py` video endpoints | Not executed live | — | **UNVERIFIED** (requires external APIs/live backend) |
| News / RSS (`sankalp-insight-node/ingest/`) | `rss_reader.py`, `gnews.py`, `newsdata.py`, `cleaner.py` | — | — | **BLOCKED** (`langdetect` missing; no network in sandbox) |
| Live APIs | `unified_tools_backend/main.py` | — | — | **BLOCKED** (requires `pypdf` + live keys/network) |

## Resolution Update

- Installed `pypdf==5.4.0`, `python-docx==1.2.0`, `langdetect==1.0.9`, `cryptography==51.0.1`, and `en_core_web_sm==3.8.0` into `.venv`.
- Fixed `DEF-ING-04` (`TextAdapter` rejects whitespace-only TXT → `MAL-002` PASS) and `DEF-ING-05` (`DocumentPdfAdapter.extract()` uses `BoundedText()`).
- Unblocked `api/samachar_api.py` and fixed duplicate first sentence in `process_text()` (`samachar_api.py:44`).
- External/network feeds (`rss_reader.py`, `gnews.py`, `newsdata.py`, `VISION_RUNTIME_URL`, video APIs) remain **BLOCKED / UNVERIFIED** locally without live URLs/keys.
