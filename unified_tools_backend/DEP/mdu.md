# MDU Alignment - Schemas, Provenance, Lineage & Replay Semantics

## Canonical Schemas & Versions

- **Quantum Bridge Envelope (`BRIDGE_SCHEMA_VERSION = "1.0.0"`):**
  - Translates supported 2–4 signal inputs deterministically into OpenQASM 3.0 (`circuit_format = "OPENQASM_3"`) with `workload_id` (`SAM-QBG-<hash>`), parameter angles, and coupling metadata.
  - Rejects empty QASM payloads or malformed inputs (`TranslationError` -> HTTP `422`) before dispatching to QCG.
- **Guptachar Intelligence Envelope (`SCHEMA_VERSION = "1.0.0"`):**
  - Attaches `trace_id` (`GUP-*`), `execution_id` (`EXEC-GUP-*`), `boundary = "guptachar"`, `route = "guptachar"`, `input_fingerprint` (`sha256:...`), `truth_intelligence` enrichment, and `actor` identity (`user_id`, `roles`, `tenant_id`).
- **SVACS v1 Validation Gate:** Preserves frozen SVACS contract (`SVACSContractValidator`) and cross-checks `trace_id` + `source_type` parity in `main.py`.

---

## Persistence, OutputStore & Replay Semantics

1. **SQLite / MongoDB Persistence (`database.py`):**
   - When `MONGODB_URL` is unset, `init_db()` initializes persistent SQLite (`SQLITE_DB_PATH` or `news_ai_local.db`) storing `scraped_news`, `api_usage`, and `user_sessions` across restarts.
2. **OutputStore (`runtime/output_store.py`):**
   - Stores atomic `result.json` + SHA-256 verified `manifest.json` keyed by `trace_id`.
   - Quantum Bridge persists both normalized QCG responses and fetched ECDSA/Merkle certificate JSON (`evidence.certificate`) immediately to `OutputStore`, protecting provenance even if the remote QCG VM restarts.
3. **ReplayStore (`runtime/replay_store.py`):**
   - Thread-safe atomic JSON persistence (`replay_store.json` / `REPLAY_STORE_PATH`) using `_make_key(input_fingerprint, scope)` so scoped keys (`("manual", source)`, `("quantum_bridge", "1.0.0")`) and unscoped fingerprints serialize safely and survive restarts.
   - **Important Replay Invariant:** Transient `CLASSICAL_FALLBACK` executions persist in `OutputStore` for traceability but bypass `ReplayStore` caching (`replay.status = "BYPASSED_FALLBACK"`) so subsequent requests can reach QCG once healthy.
