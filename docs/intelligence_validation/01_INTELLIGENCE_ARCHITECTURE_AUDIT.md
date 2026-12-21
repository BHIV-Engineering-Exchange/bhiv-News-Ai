# 01 — Intelligence Architecture Audit

- **Assignment:** BHIV-SAM-GUP-AIML-01
- **Repository / Branch / Commit:** `BHIV-Engineering-Exchange/bhiv-News-Ai` · `tanishka/intelligence-validation-dec2026` · `31382ba54000be764b40b0f368ff1780d8a389c1`
- **Date:** 19 December 2026 · **Owner:** Tanishka Rajkiran Vinodiya · **Lead:** Ganesh

## 1. Branch & Workspace Discovery

- Original checkout `tanishka/samachar-validation` (`435af73`) was **0 ahead / 24 behind `origin/main` (`31382ba`)**, missing PRs #8–#11 (Kavach, ReplayStore, Bucket, BIQOS baseline, Guptachar staging assurance, bounded uploads, Quantum Bridge v1).
- New validation branch `tanishka/intelligence-validation-dec2026` was branched from `origin/main` (`31382ba`) without modifying `tanishka/samachar-validation` or untracked files.
- Nested git worktree `bhiv-News-Ai-quantum-audit/` is checked out at `audit/samachar-qcg-p0-fixes` (`df4c199`, 4 commits ahead of `origin/main`).
- `BHIV_Tanishka_Intelligence_Validation_Task.pdf` is **not** present in the repository workspace.

## 2. Actual Subsystems & Entry Points

| Subsystem | Entry File | Runtime Role | Status |
| --- | --- | --- | --- |
| Standalone Samachar Text API | `api/samachar_api.py` | `POST /api/samachar/process` (`ThreadingHTTPServer`) wrapping `sankalp-insight-node` | **BLOCKED** (`langdetect` missing in `.venv`) |
| Unified Tools Backend | `unified_tools_backend/main.py` | Primary FastAPI server (scraping, vetting, NLP, multimodal intake, telemetry, Guptachar, Quantum Bridge) | **BLOCKED** at import (`pypdf` missing in `.venv`) |
| News Intelligence Pipeline | `unified_tools_backend/analysis/news_intelligence_service.py` | Entity extraction → validation → classification → evidence → confidence → trace | **VERIFIED** (runs, degraded NER) |
| Manual / Satellite / Vision Intake | `unified_tools_backend/analysis/{manual,satellite,vision}_intelligence_service.py` | Canonical intake with `ReplayStore` + `OutputStore` + SVACS validation | **PARTIAL** (Vision blocked without `VISION_RUNTIME_URL`) |
| Truth Intelligence Layer | `truth_intelligence/` | Deterministic truth level, source reliability, event matcher, conflict detector, truth state | **VERIFIED** (rule-based; test runner bug in `test_truth_intelligence.py`) |
| Deterministic Retrieval Engine | `intelligence_query/query_engine.py` | JSON join/filter/route (`samachar` vs `guptachar`) | **VERIFIED** (3/3 contract tests + 10/10 eval queries; TZ bug found) |
| Guptachar Boundary (Path A) | `governance/samachar_guptachar.py` + `auth/bhiv_auth.py` | HS256 JWT + role allowlist; `output_guptachar/` | **PARTIAL** (diverges from Path B) |
| Guptachar Boundary (Path B) | `runtime/guptachar_boundary.py` | RS256 issuer JWT + permissions; `OutputStore/guptachar/` | **VERIFIED** (15/15 unit boundary checks) |
| Quantum Bridge (Path A) | `quantum_bridge/service.py` (`POST /api/v1/quantum/bridge`) | 6-layer QCG client, `MAX_QUBITS=4`, auth-gated | **PARTIAL** (no Guptachar check on `source_trace_id`) |
| Quantum Bridge (Path B) | `runtime/quantum_bridge_client.py` (`POST /api/v1/intelligence/quantum-bridge`) | Thin QCG client, `MAX_QUBITS=6`, Guptachar-gated | **PARTIAL** (no auth dependency on router) |
| Cyber-Kavach Producer | `runtime/cyber_kavach_client.py` | Canonical Security Event v1.0.0 emitter (`POST /api/v1/events`) | **PARTIAL** (unit-tested; live URL unconfigured) |
| Frontend / Dashboard | `blackhole-frontend/app/` | Next.js 14 dashboard, live feed, feed, ingest, analyze, STT, TTV | **PARTIAL** (updated to `/api/v1/telemetry` & `/api/v1/live-feed`) |
| Sankalp Insight Node | `sankalp-insight-node/` | RSS/GNews/NewsData, cleaner, keyword sentiment, summarizer, trend, TTS | **PARTIAL** (`langdetect` missing; broken `_uniguru` env keys) |

## 3. Architectural Defects Identified

- **DEF-ARCH-01 (P0):** Dual divergent Guptachar auth/storage implementations mounted simultaneously in `main.py` (`HS256` roles vs `RS256` permissions; two separate directories). Owner: Ganesh / Ishan.
- **DEF-ARCH-02 (P0):** Dual divergent Quantum Bridge implementations mounted simultaneously (`MAX_QUBITS=4` with auth but no Guptachar check vs `MAX_QUBITS=6` with Guptachar check but no auth). Owner: Ganesh / QCG owner.
- **DEF-ARCH-03 (P1):** `unified_tools_backend/main.py:42` imports `pypdf` unconditionally via `DocumentPdfAdapter`, preventing server startup and causing 14 pytest collection errors when `pypdf` is missing. Owner: Ganesh / Kanishk.
- **DEF-ARCH-04 (P1):** `workflow_result.scraped_data` and frontend `mapToWorkflowResult()` drop the full article body (`content`), retaining only `content_length`. Owner: Backend & Frontend owners.
- **DEF-ARCH-05 (P2):** `sankalp-insight-node` (`:8001`) and `api/samachar_api.py` lack BHIV Auth middleware. Owner: Ganesh / Kanishk.
