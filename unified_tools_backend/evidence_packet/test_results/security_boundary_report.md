# Samachar and Guptachar data boundary

9 December 2026 · Owner Ishan Shirode · [Audited code and tests](https://github.com/blackholeinfiverse78-rgb/bhiv-News-Ai/commit/9678fec874f6969640ef115c80f6a5ff97ab757c)

| Required case | Evidence |
| --- | --- |
| Public Samachar query with public data | Synthetic public query returned `evt_demo_001` and `evt_demo_002`, and selected the `samachar` route. The local query contract tests check both result and signal lists. |
| Public query selecting a restricted region | Synthetic restricted-only selection with the public projection returned `results=[]`, `signals=[]`, route `samachar` and `0 events detected.` in the summary and TTS. |
| Restricted output entering the public path | Fixture includes public and restricted rows. The public projection excludes restricted rows before producing results, signals, summary and TTS. Incomplete or conflicting classification records are excluded. |
| Anonymous Guptachar request | Blocked. The audited checkout exposed no governed Guptachar endpoint to test. |
| Authorized restricted request | Blocked. The approved endpoint, role mapping and test account were unavailable. The mixed-scope function has no caller authentication and supplies routing evidence only. |
| Invalid authentication | Local `POST /api/news-analysis` with a synthetic invalid bearer returned `401 {"detail":"Invalid token"}`, request `SAM-REQ-d036e113-1488-4492-9763-012011b16165`. No bearer returned `403 {"detail":"Not authenticated"}`, request `SAM-REQ-72e86358-742f-47cd-b158-8ccdb32a294d`. These are Samachar JWT checks. |
| Invalid authorization for Guptachar | Blocked pending approved identities with and without the required restriction scope. |

The query tests invoke the repository function against synthetic demonstration registries. It has no HTTP status, trace ID or request audit log. The FastAPI service emitted `POST /api/news-analysis` 403 and 401 access-log entries and completion logs with the matching request IDs. The [local HTTP tests](../../tests/test_intelligence_http_contract.py) also capture request IDs and trace IDs from the manual processing logger. No restricted production data was queried or included.

Run `python -m pytest -q intelligence_query/test_query_contract.py` from the root, and `python -m pytest -q tests/test_intelligence_http_contract.py -k authenticated` from `unified_tools_backend`. Combined counts are in the [contract report](contract_validation_report.md).

**P0 exit criterion.** Ganesh Vishwakarma and Governance/GC identify the deployed public and restricted entry points, confirm server-side authorization, and supply synthetic data plus approved accounts. Ishan reruns the allowed/denied matrix and verifies matching audit events. Current evidence supports local projection and JWT checks only.
