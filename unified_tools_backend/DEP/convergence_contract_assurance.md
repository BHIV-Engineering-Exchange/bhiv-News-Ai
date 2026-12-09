# Samachar and Guptachar contract assurance

**Assignment** Ishan Shirode, contract validation and integration assurance.

**Audit baseline** `BHIV-Engineering-Exchange/bhiv-News-Ai@b0933a1569778f40a79c4397d7e8611ec844c1b0`.

**Evidence date** 8 December 2026.

**Readiness** Local classical and producer-side contract checks are ready for review. Integrated deployment, authorization, and Quantum Bridge sign-off remain open. Ganesh Vishwakarma owns integrated delivery and the consolidated DEP. MDU owns schema and provenance changes.

## Interface inventory and baseline

| Producer → consumer | Status | Evidence and boundary |
| --- | --- | --- |
| Event and signal registry files → [local query engine](../../intelligence_query/query_engine.py) | Verified locally | The checked-in deterministic fixture is unchanged. The public-only caller option excludes sensitive and low-truth records from results, signals, summaries, and TTS. The default mixed-scope route remains available to trusted callers. |
| Manual API → classical intelligence and replay | Verified locally | FastAPI handled synthetic inputs without Vision, Bucket, or a quantum provider. A repeated submission reused its trace in the same process. After server restart it generated a new trace. |
| Satellite metadata API → canonical intake | Partial | The local endpoint returned a trace and `PENDING_CONTRACT` for the production adapter. The request exercised metadata handling. |
| Multipart upload → adapter and local result store | Verified in parts | DWG was rejected by the local server. Tests cover bounded reads, upload digest, partial cleanup, 17 MiB result storage, integrity failure, and retrieval in a fresh process. Live multimodal feeds and cross-host retrieval remain open. |
| Samachar image gateway → Vision Runtime | Implemented, provider unverified | The adapter and replay ID handling are in [Vision Runtime client](../analysis/vision_runtime_client.py) and [Vision service](../analysis/vision_intelligence_service.py). The governed timeout response was exercised with a stand-in for the provider. |
| Samachar image gateway → SVACS | Producer gate verified locally | The [frozen v1 contract](../contracts/svacs_intelligence_contract_v1.json) was used for mapper and validator checks. Route/source mismatch, trace disagreement and invalid values stop the gateway before Bucket publication. A live SVACS consumer acknowledgment is pending. |
| Samachar → Bucket → result retrieval | Client and output store verified locally | Client HTTP tests use stand-ins for Bucket. Local `OutputStore` preserves result hashes and trace metadata across processes. The upstream single-attempt write policy reports stale-parent rejection without advancing client chain state. |
| Samachar → TANTRA | Historical evidence, current integration unverified | The [prior execution record](../evidence_packet/execution_trace/execution_trace.md) identifies TANTRA. This checkout did not provide a current runnable producer-to-consumer trace. |
| Samachar → InsightFlow | Current integration unverified | Samachar emits request duration, status, and trace information in runtime logs. InsightFlow collection and a metrics-backed dashboard require a current consumer trace. |
| Samachar → VAJRA or MASTERDB/AKASHIC | No current contract or trace identified | Delivery status depends on confirmation of the intended consumer and its approved interface. |
| Classical intelligence → Quantum Bridge → simulator or IBM QPU | Blocked | The audited Samachar checkout has no versioned Bridge contract, wired backend adapter, or authenticated provider evidence. The successful classical run had no quantum dependency. |

## Compatibility and decisions

- The existing mixed-scope query output retains its keys, fixture hash, and routing rule. The public-only option must be supplied by a trusted caller. A deployed Guptachar authorization boundary still needs a governed caller and enforcement evidence.
- The join drops incomplete rows, collapses identical duplicates, and excludes IDs with competing event or signal records. This removes input-order dependence when classification conflicts. Recognized legacy Boolean strings and integer truth strings retain their original output representation.
- SVACS v1 remains frozen. The validator requires the documented nested types, finite scores, and a UTC timestamp. The image route compares the mapped source and trace to its route and canonical record so a replay can retain its original trace. Valid image mappings retain the existing best-effort Bucket behavior.
- Upload failure and cancellation close the temporary file before removing it. The existing size limit and SHA-256 output remain in use.
- The old stale-parent test expected an automatic retry. It failed on the baseline because `b0933a1` intentionally switched the client to a single write attempt. The revised regression checks rejection and an unchanged parent hash.

## Open dependencies and closure

| Priority | Owner | Required closure evidence |
| --- | --- | --- |
| P0 | Ganesh with GC and Ishan | Identify the production public and governed query entry points. Show permitted and denied access with synthetic records and trace evidence spanning results, signals, summaries, and downstream exports. |
| P0 | Ganesh with MDU, Ishan, and the Quantum Runtime owner | Supply the approved Bridge version and adapter checkout. Exercise classical default, unsupported workload/mapping, invalid lifecycle transition, timeout and fallback, stable result normalization, and provenance on one supported simulator workload. Verify IBM separately with an authenticated backend ID and job/result receipt when available. |
| P0 | Ganesh with TANTRA, Bucket, Vision Runtime, and SVACS owners | Provide approved local or staging endpoints. Carry one execution/trace ID through image validation, consumer acknowledgment, Bucket write and retrieval. Validate failures and retrieval after worker restart. |
| P1 | Ganesh with the runtime owner and MDU | Confirm replay retention, identity, and concurrency semantics and supply a durable replay adapter. Repeat a fixture across restarts and workers and verify the original trace and fingerprint. |
| P1 | Kanishk with integration owners and Ishan | Confirm InsightFlow, VAJRA, and MASTERDB/AKASHIC paths. Capture real InsightFlow metrics and dashboard parity, plus validation or registration/retrieval evidence for applicable consumers. |
| P1 | Ganesh with Tanishka and provider owners | Re-run public feed/dashboard, live satellite, and supported image/video/OCR tests. Confirm unsupported CAD/DWG/TLS behavior and large-payload closure against the deployed path. |

The 9 December review is the checkpoint for dependency owners to confirm availability and closure dates. Evidence and reproducible commands are in the [review record](../evidence_packet/test_results/convergence_contract_assurance.md). Codex assisted with code, tests, and this record. Human sign-off is pending.
