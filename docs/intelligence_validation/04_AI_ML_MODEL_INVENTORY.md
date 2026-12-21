# 04 — AI/ML Model Inventory

- **Assignment:** BHIV-SAM-GUP-AIML-01 · **Commit:** `31382ba` · **Python:** `3.12.10`
- **Honesty rule:** No model names, versions, or accuracy scores are invented.

| Capability | Implementation File & Function | Actual Mechanism | Model / Library / Version | Invoked at Runtime? | Type |
| --- | --- | --- | --- | --- | --- |
| Domain Classification (unified) | `unified_tools_backend/analysis/classification_engine.py` → `ClassificationEngine.classify()` | Weighted keyword regex (`+3` multi-word, `+1` single-word); fixed score buckets | Python `re` (stdlib) | Yes (`NewsIntelligenceService`) | **Rule-based** |
| Domain Classification (standalone) | `api/samachar_api.py` → `pick_category()` | Substring checks on title | Python stdlib | Yes (unblocked with `langdetect==1.0.9`) | **Keyword matching** (lowercase schema) |
| Named Entity Recognition | `unified_tools_backend/analysis/entity_extractor.py` → `EntityExtractor.extract()` | Attempts `en_core_web_lg` → `en_core_web_sm` → `spacy.blank("en")` + regex/filters | `spacy==3.8.11`; **initial: blank (`has_ner=False`); post-install: `en_core_web_sm==3.8.0` (`has_ner=True`)** | Yes (`NewsIntelligenceService`) | **ML (spaCy NER) + rule filters** |
| Event Extraction | `unified_tools_backend/analysis/news_intelligence_service.py`, `truth_intelligence/event_matcher.py` | Regex date extraction + heuristic event grouping (time/location) | Python stdlib | Yes | **Heuristic / rule-based** |
| Summarization (`sankalp`) | `sankalp-insight-node/agents/summarizer.py` → `summarize_short()`, `summarize_medium()` | Fixed env vars (`UNIGURU_URL` / `UNIGURU_API_KEY`) → first 2/4 sentence fallback when unset | `requests==2.32.3` + regex | Extractive fallback when unset | **External API + extractive fallback** |
| Summarization (`unified`) | `unified_tools_backend/main.py` | OpenAI / fallback pipelines (requires `OPENAI_API_KEY` + `pypdf`) | `openai==3.66.0` | **Blocked** in local audit | **External API** |
| Sentiment & Tone | `sankalp-insight-node/agents/sentiment.py` → `analyze()` | Substring check (`w in t`) against fixed `POS`/`NEG`/`URGENT` word sets | Python stdlib | Yes (`samachar_api.py` blocked) | **Keyword matching** |
| Embeddings / Semantic Search | — | Not found in inspected backend or query modules | None | No | **NOT IMPLEMENTED** |
| Source Trust / Reliability | `truth_intelligence/source_reliability.py`, `truth_classifier.py` | Deterministic priority rules (Levels 0–4) + static reliability weights | Python stdlib | Yes (`GuptacharGovernanceService`) | **Rule-based** |
| Anomaly / Trend Detection | `sankalp-insight-node/agents/trend.py` → `compute()` | 120-min time-bucket velocity (`0.7`) + density (`0.3`) heuristic | `python-dateutil==4.0.0` | Standalone script only | **Heuristic** |
| Cross-Event Correlation | `truth_intelligence/event_matcher.py` → `match_events()` | Time proximity + location/entity overlap scoring | Python stdlib | Yes (`TruthIntelligenceLayer`) | **Heuristic / rule-based** |
| Intelligence Fusion | `truth_intelligence/truth_state_engine.py`, `pipeline_integration.py` | Combines truth level, reliability, matching, conflicts | Python stdlib | Yes (`GuptacharGovernanceService`) | **Rule-based** |
| Conflict Detection | `truth_intelligence/conflict_detector.py` → `ConflictDetector` | Hardcoded antonym/status contradiction pairs per `registry_reference_id` | Python stdlib | Yes (`TruthIntelligenceLayer`) | **Rule-based** |
| Vision / Image Analysis | `unified_tools_backend/analysis/vision_intelligence_service.py` → `VisionRuntimeClient` | HTTP client to external Vision Runtime (`VISION_RUNTIME_URL`) | `requests` | **Blocked** (env unconfigured) | **External API** |
| Quantum Signal Ranking / MaxCut | `quantum_bridge/service.py`, `runtime/quantum_bridge_client.py` | OpenQASM translation → QCG Gateway (simulator) / exact classical enumeration | `requests` | Optional / gated | **External simulator + classical exact solver** |

## Environment Update

Initial audit found `en_core_web_lg`, `en_core_web_sm`, `pypdf`, `python-docx`, `langdetect`, and `cryptography` absent in `.venv`. Subsequently installed `pypdf==5.4.0`, `python-docx==1.2.0`, `langdetect==1.0.9`, `cryptography==51.0.1`, and `en_core_web_sm==3.8.0`. Remaining absent: `en_core_web_lg`, `motor`, `sklearn`, `qiskit`.
