# Samachar and Guptachar BIQOS baseline

**15 December 2026 IST · Production-candidate verdict: NOT READY**

The team message sets a 3–4 day production-candidate milestone. The attached one-day brief supplies the kickoff sequence and proposed acceptance criteria. Ganesh is accountable for integrated delivery. The repository and local application are baselined. Integrated staging certification, the consumer demonstration, and the 5,000-session performance run remain open.

## Repository and runtime

- `BHIV-Engineering-Exchange/bhiv-News-Ai` upstream `main` was fetched at `5366b35d46cb867cab97941e8ea7ecfa7bb195c9`. It includes PR #7 (`80aa973`, Guptachar release controls) and PR #8 (`5366b35`, Kavach producer, SQLite replay and Bucket handling). The original checkout was at `19ff0a3`. Checks ran from a detached worktree at the fetched revision.
- Backend startup is `uvicorn main:app` from `unified_tools_backend`. The local run used Windows, Python 3.11.9, an isolated storage directory, the installed spaCy English model and synthetic data. MongoDB and external AI providers were disabled for the HTTP smoke. Render config names separate frontend and backend services and uses `/health` for the backend.
- `News-Ai-main` is a gitlink at `b7e4e4ad47cac69bdb609cddb0890395bfdee2de` with no `.gitmodules` mapping in the fetched tree. The CI fallback runs the root query-contract tests and validator. Ganesh should confirm the authoritative Task2 source or explicitly retire the gitlink so the coverage is clear.
- Related local source references were ICR `8418571`, QAL `085ec16`, QCG `b4e20ed` and QR `2804974`. These are checkout references. Ganesh and the service owners need to identify the deployed revisions for the integrated run.

## Evidence and gaps

| Capability | Status and evidence |
| --- | --- |
| Samachar public query, manual ingestion and replay | **Verified locally.** Three root query-contract tests passed and the query validator passed. In two loopback HTTP smoke tests, manual ingestion returned 200, repeating the input preserved the original trace and returned a replay hit, and blank input returned a traced 400. The local backend suite also exercised public query filtering. |
| Guptachar restricted boundary | **Partial.** Local application tests cover synthetic RS256 issuer tokens, operation permissions, owner-scoped ingest/query/retrieval, public-path exclusion and audit. Approved staging issuer, deployment-specific storage and audit, and BIQOS tenant/delegation behavior remain to be demonstrated. |
| Replay durability and PR #8 | **Verified locally within test scope.** The selected backend suite passed 69 tests and skipped one. The replay regression reads the saved record in a fresh subprocess. The live Kavach test skipped because its companion checkout was absent at the required path. The local CI workflow edit adds the PR #8 regression file to the existing job. |
| Quantum Bridge | **Partial.** Local tests covered routing and classical fallback. The Bridge-to-Bucket assertions use mocked Bucket responses. A live approved workload through TANTRA, simulator execution, and authenticated physical-QPU execution still need separate evidence. |
| BIQOS and ecosystem | **Blocked for integrated proof.** The approved capability registry, identity/delegation contracts, TANTRA path and consumer environments are unconfirmed. Earlier InsightFlow handover evidence covers a separate local Core → Bridge → Flow test. The Samachar/Guptachar trace has yet to be correlated through the required services. |
| Staging readiness | **Blocked.** Gmail records prior local and CI validation for PR #7, with staging pending. No approved Samachar/Guptachar staging target, deployed revision, tenant test principals or load window was identified in the workspace or relevant Gmail results. The local `/health` response claimed connected PostgreSQL while the local startup used the SQLite fallback. The route returns fixed database metadata and cannot substantiate database connectivity. |
| 5,000 concurrent sessions | **Blocked.** No eligible staging run or measured concurrency ceiling. The two local runtime smoke tests and unit/contract results provide functional evidence only. |

## Integration ownership and closure

| Boundary | Accountable lead and collaborators | Evidence required to close |
| --- | --- | --- |
| Integrated baseline, BIQOS discovery, identity, delegation and TANTRA | Ganesh with the relevant BIQOS identity, policy and TANTRA owners. Kanishk supports adapters and connector review alongside his Brahmanda commitments. | Confirm each owner, approved contract and target revision. Trace an approved product from discovery and delegated policy through TANTRA to Samachar or Guptachar. Capture the correlated request, execution and trace IDs. |
| Security, contracts, staging and capacity | Ishan with the staging and identity owners, coordinated by Ganesh. | Obtain the staging target, workload window, representative tenant principals, issuer and audience details, and telemetry. Verify dependency readiness independently of `/health`, then run authorized public/restricted flows, wrong-owner and wrong-tenant cases, audit, retry and isolation checks. |
| Bucket, InsightFlow, MDU and MASTERDB | Kanishk coordinates interfaces under Ganesh. Ishan is the incoming technical owner for InsightFlow per Gmail, with production acceptance pending. Ganesh to confirm the named Bucket, MDU and MASTERDB owners. | Retrieve the Bucket artifact by trace, find correlated telemetry, validate MDU schema and provenance, and verify the approved MASTERDB retrieval contract. Use the service owners' approved interfaces and access. |
| Intelligence quality | Tanishka with Ishan on contract evidence. | Use approved inputs to demonstrate ingestion, NLP/classification, provenance and retrieval quality. Document unsupported inputs and failure responses. Preserve Gurukul and gradual quantum learning commitments. |
| Quantum Bridge | Ganesh with Kanishk and the QCG/runtime owners. Ishan validates the boundary. | Agree on a supported workload. Capture policy outcome, backend identity, job lifecycle, normalized output and fallback when the quantum backend is unavailable. Record simulator and physical-provider evidence separately. |
| Demonstration and handover | Ganesh with the four workstream owners. | Demonstrate one governed invocation and, where available, two product consumers. Package the actual traces, API samples, deployment and rollback notes, reviewed changes, test evidence and outstanding blockers. |

## Staging run and milestone evidence

After staging access is provisioned, agree on the workload mix, duration and acceptance thresholds. Ramp **100 → 500 → 1,000 → 2,500 → 5,000 concurrent sessions** with public reads, restricted reads and representative ingestion/replay. Capture session concurrency, request rate, correctness, p50/p95/p99 latency, failure rates, queue depth, resources, dependency saturation and recovery at each stage. Record the highest sustained stage and the limiting resource if the run stops early. Require verified isolation throughout. The brief proposes read p95 under 2 seconds, search p95 under 5 seconds and at least 99% request success. These thresholds await workload and owner agreement.

## Reproduction and source evidence

- From the repository root, run `python -m pytest -q intelligence_query/test_query_contract.py` and `python intelligence_query/validate_query_outputs.py`.
- From `unified_tools_backend`, run the backend pytest command in [the CI workflow](../../../.github/workflows/ci.yml).
- To reproduce the HTTP smoke locally, set `OUTPUT_STORAGE_ROOT` to a fresh temporary directory and leave external service credentials unset. Start `python -m uvicorn main:app --host 127.0.0.1 --port 8008` from `unified_tools_backend`. In a separate shell, set `ASSURANCE_SAMACHAR_URL=http://127.0.0.1:8008` and run `python -m pytest -q tests/test_local_integration_assurance.py -k 'test_classical_manual_uses_the_same_trace_on_replay or test_classical_blank_input_returns_a_traced_failure'` from the same directory.
- Source history includes [PR #7](https://github.com/BHIV-Engineering-Exchange/bhiv-News-Ai/pull/7) and [PR #8](https://github.com/BHIV-Engineering-Exchange/bhiv-News-Ai/pull/8). The team assignment and prior handover messages supplied delivery context.
