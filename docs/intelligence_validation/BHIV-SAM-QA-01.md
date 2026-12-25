# BHIV-SAM-QA-01 | Pre-deploy assurance

Owner Ishan Shirode, reviewer Kanishk Singh, accountable lead Ganesh.
Base 070f930, the merge of PR #16. Checks performed December 24, 2026.
The attached team mandate supplied context for separating live evidence from
fixtures. This review implements the assigned assurance scope.

## Contract evidence

Requested eleven-module suite reported 163 passed and 1 skipped. The full
updated CI backend selection reported 176 passed and 1 skipped. Both skips
are the same loopback Cyber-Kavach test, which requires a separate
bhiv-cybersecurity checkout. On December 25, the Cyber-Kavach module was rerun with the companion
repository at commit ffbf999de63408bd9ee836f6fe0275019ee10b16.
All four tests passed, including the previously skipped loopback HTTP test.
This verifies local service-to-service delivery. Production delivery remains
unverified. The CI run without the companion checkout still skips that case.

Local Python 3.11 run in a fresh virtual environment using the backend and
test requirements. The checkout contains no local .env. Retain the explicit
test-only JWT_SECRET in CI because multiple modules require it. The HTTP
contract module also installs its own scoped fixture and passed independently
with both JWT environment variables unset (29 passed).

Run from unified_tools_backend with a disposable test-only signing key.

```bash
JWT_SECRET=samachar-local-test-key python -m pytest -q -rs \
  tests/test_intelligence_http_contract.py \
  tests/test_guptachar_boundary.py \
  tests/test_convergence_boundaries.py \
  tests/test_bhiv_auth.py \
  tests/test_output_store.py \
  tests/test_cyber_kavach_and_durability.py \
  tests/test_quantum_bridge.py \
  tests/test_quantum_bridge_qcg.py \
  tests/test_stt_proxy.py \
  tests/test_database_health.py \
  tests/test_samachar_svacs_integration.py
```

The added strict-mode tests use production environment settings and verify
401 for no token and 403 for guest, wrong-app, and revoked tokens on the
listed routes. Option A permits public and guest feed reads. The feed
refresh POST and ingest POST require a real user in both modes. The two
public intelligence query routes retain the public-only projection in strict
mode. Guptachar truth routes require clearance, while the other Guptachar
routes verify issuer permissions. Existing boundary tests exercise
projection and clearance separation. The production login returns 404
with both demo flag values. A mocked Bucket failure returns governed
500 BUCKET_PERSISTENCE_ERROR with both fallback flag values in production.

## Ecosystem evidence

Run these GET probes without credentials for reachability and schema
checks. Use the deployment guide for authenticated verification.

| Integration | Probe and observation | Classification and remaining verification |
| --- | --- | --- |
| Pravesh contract | GET https://pravesh.blackholeinfiverse.com/api/auth/contract returned 200 JSON with required JWT claims, cookie configuration, and allowed apps. | Live contract verified. |
| Pravesh session | GET https://pravesh.blackholeinfiverse.com/api/sso/session?app=samachar returned 200 JSON with authenticated=true and guest=true. | Live guest session verified. Real-user browser session and cross-origin cookie behavior still require deployed Samachar and a test account. |
| Q-Sutra | GET https://qsutra.blackholeinfiverse.com/health returned 200, UP and READY. GET /quantum/backends returned qiskit-aer-local with is_simulator=true. | Live simulator advertisement verified. Samachar 503 BLOCKED propagation, timeout fallback, and rejection of fabricated QPU results were exercised with fixtures. No hardware execution claim. |
| STT | GET http://163.128.209.18:8020/health returned 200 and healthy. The Samachar hostname for GET /api/v1/stt/health failed DNS resolution. | Direct upstream live. Proxy health and transcribe tested with fixtures. Live proxy blocked. |
| Bucket | GET http://163.128.209.18:8012/health and /openapi.json returned 200. POST /bucket/artifact is advertised. GET /bucket/schema-info lists the six required fields. Samachar sends all six, plus the allowed payload and parent_hash fields. | Live envelope shape verified. Mocked HTTP 400 Invalid parent_hash makes one write attempt and leaves the chain head unchanged. Shared-chain commit remains blocked pending an approved current parent or isolated chain. No shared write attempted. |
| Samachar deployment | GET https://samachar.blackholeinfiverse.com/health, /api/v1/news-feed and /api/v1/stt/health failed DNS resolution from the test runner (curl exit 6, HTTP 000). | Live strict auth, market freshness, UI, and end-to-end ecosystem flows remain blocked. Alay and Platform/API should confirm the HTTPS origins before rerunning Section 5. |

Section 5 uses the actual FastAPI paths and separates HTTP success from
feed freshness, real-user SSO, and persistence. Release sign-off still
requires those live checks and Bucket owner confirmation of the write chain.


## Active FastAPI routes

54 application routes from the mounted FastAPI router. FastAPI also exposes public documentation routes (/docs, /docs/oauth2-redirect, /redoc, /openapi.json).

| Method | Route | Access gate |
| --- | --- | --- |
| GET | `/` | Public |
| POST | `/api/validate-url` | require_real_user |
| POST | `/api/scrape` | require_real_user |
| POST | `/api/summarize` | require_real_user |
| POST | `/api/vet` | require_real_user |
| POST | `/api/pipeline` | require_real_user |
| POST | `/api/prompt` | require_real_user |
| POST | `/api/video-search` | require_real_user |
| POST | `/api/news-analysis` | require_real_user |
| POST | `/api/authenticity-check` | require_real_user |
| POST | `/api/comprehensive-news-analysis` | require_real_user |
| POST | `/api/news-summary-enhanced` | require_real_user |
| POST | `/api/video-search-enhanced` | require_real_user |
| POST | `/api/random-video` | require_real_user |
| POST | `/api/validate-video` | require_real_user |
| POST | `/api/video-generation-prompts` | require_real_user |
| POST | `/api/generate-video-prompts` | require_real_user |
| GET | `/api/video-prompt-status` | require_read_access |
| POST | `/api/create-video-playlist` | require_real_user |
| POST | `/api/unified` | require_real_user |
| POST | `/api/fast-news-workflow` | require_read_access |
| POST | `/api/unified-news-workflow` | require_read_access |
| GET | `/exports/weekly_report.json` | require_read_access |
| GET | `/exports/sample_integration.json` | require_read_access |
| GET | `/api/scraped-news` | require_read_access |
| POST | `/api/scraped-news` | require_real_user |
| DELETE | `/api/scraped-news` | require_real_user |
| POST | `/api/v1/intelligence/image` | require_real_user |
| POST | `/api/v1/intelligence/manual` | require_real_user |
| POST | `/api/v1/intelligence/satellite` | require_real_user |
| POST | `/api/login` | Demo flag and production guard |
| GET | `/health` | Public |
| POST | `/api/ingest` | require_real_user |
| GET | `/api/intelligence/{trace_id}` | require_read_access |
| GET | `/api/v1/quantum/backends` | require_read_access |
| POST | `/api/v1/quantum/bridge` | require_real_user |
| GET | `/api/v1/quantum/bridge/{trace_id}` | require_read_access |
| GET | `/api/v1/telemetry` | require_read_access |
| GET | `/api/v1/news-feed/sources` | require_read_access |
| GET | `/api/v1/news-feed` | require_read_access |
| POST | `/api/v1/news-feed/refresh` | require_real_user |
| GET | `/api/v1/live-feed` | require_read_access |
| POST | `/api/v1/samachar/query` | require_read_access |
| POST | `/api/v1/guptachar/truth-ingest` | require_guptachar_clearance |
| POST | `/api/v1/guptachar/truth-query` | require_guptachar_clearance |
| GET | `/api/v1/guptachar/records/{trace_id}` | require_guptachar_clearance |
| POST | `/api/v1/intelligence/query` | Public projection |
| GET | `/api/v1/intelligence/query` | Public projection |
| POST | `/api/v1/guptachar/ingest` | Guptachar bearer + route permission |
| POST | `/api/v1/guptachar/query` | Guptachar bearer + route permission |
| GET | `/api/v1/guptachar/intelligence/{trace_id}` | Guptachar bearer + route permission |
| POST | `/api/v1/intelligence/quantum-bridge` | require_real_user |
| GET | `/api/v1/stt/health` | require_read_access |
| POST | `/api/v1/stt/transcribe` | require_real_user |
