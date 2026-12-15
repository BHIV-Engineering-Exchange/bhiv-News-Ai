# Guptachar security verification

**15 December 2026 IST · `VERIFIED_LOCAL` for the checks below · `STAGING_VERIFICATION_PENDING`**

Tested on the engineering branch based on upstream `main` at `79d1678`. The release remains blocked on deployed staging evidence. The patch handles malformed JWT date claims as invalid credentials and requires the permissions claim to contain only strings.

## Configuration and data boundaries

The [release configuration guide](guptachar_release_configuration.md) describes `GUPTACHAR_JWT_PUBLIC_KEY`, `GUPTACHAR_JWT_ISSUER`, `GUPTACHAR_JWT_AUDIENCE`, `SAMACHAR_ENABLE_DEMO_LOGIN=false`, and private `OUTPUT_STORAGE_ROOT`. `INTELLIGENCE_QUERY_DATA_DIR`, `INTELLIGENCE_QUERY_PUBLIC_REGISTRIES` and `INTELLIGENCE_QUERY_RESTRICTED_REGISTRIES` identify the approved registries. Keep public exports and static mounts separate from the restricted output volume and replay database. Use approved identity and private storage procedures for staging. No keys, bearer values or credential configuration changes were needed for the local run.

| Surface | Local policy or evidence | Staging evidence still required |
| --- | --- | --- |
| Guptachar ingest, query and retrieval | Per-operation `guptachar:ingest`, `guptachar:query` and `guptachar:retrieve` permissions. Record access is keyed to the authenticated subject, with `guptachar:read:any` available only alongside the operation permission. | Deployed issuer and public, restricted, other-owner and authorized cross-owner identities. Owner scoping is verified locally. BIQOS tenant/delegation isolation needs its own staging evidence. |
| Public `/api/v1/intelligence/query` GET/POST and `/api/intelligence/{trace_id}` | Public projection filters restricted records. Direct lookup denies restricted records and fails closed for legacy results without trusted classification. | Approved staging registries, search/feed fixtures and representative legacy snapshot. |
| Manual, image, satellite and multipart `/api/ingest` | Samachar ingestion surfaces. Guptachar restricted intake uses its own authenticated route. | Product routing must keep restricted submissions on the approved Guptachar surface. |
| ReplayStore and restart | Replay scopes are separated in regression tests. Local HTTP owner retrieval and denial rules held after replacing the server process while keeping its storage directory. | Staging volume ACLs, restart behavior, backup and retention, and a scoped replay check on a synthetic dataset. |
| `/api/v1/intelligence/quantum-bridge` and Bucket artifacts | The app tests cover restricted export refusal and verified public classification before Bridge forwarding. Bucket classifier tests use a fixture, including legacy denial. | Verify Bucket artifact access through the approved service, with public and restricted fixture references and a shared audit trace. |
| Sankalp `/data` and `/exports`, diagnostics and deployment | Reviewed public/static export separation in source. The staging mount, log sink and infrastructure authority depend on deployment configuration. | Staging owner confirms static roots, export generation, proxy and diagnostic access and private audit storage. Exercise approved fixture exports. |

## Access and audit matrix

| Check | Observed |
| --- | --- |
| Restricted requests with a missing, invalid or expired identity | HTTP 401 |
| Valid JWT with wrong issuer or audience, a different signing key, a future `nbf` or an invalid date claim | HTTP 401 in application tests |
| Unexpected signing algorithm or unsigned token | HTTP 401 in application tests |
| Missing or malformed issuer key | HTTP 401 in application tests |
| Public token or properly signed token with insufficient or malformed permissions | HTTP 403 |
| Owner with operation permission | Restricted ingest and retrieval returned HTTP 200, including retrieval after restart |
| Other owner with retrieve permission | HTTP 404 |
| Cross-owner reviewer with the explicit additional permission | HTTP 200 in application tests |
| Public query and direct restricted trace | HTTP 200 for public query with no restricted marker, HTTP 403 for public lookup of a restricted trace |
| Demo login disabled | HTTP 404 over loopback |

The loopback runner verifies audit timestamps, actor, operation, decision, trace and correlation ID for allowed and denied requests, and checks that its synthetic input and bearer header are absent from the audit log. Historic unclassified records remain denied locally. Any backfill needs a staging snapshot, an owner-approved classification map, a restore point and pre/post validation before promotion.

## Reproduction and handoff

- From `unified_tools_backend`, run `python -m pytest -q -rs tests/test_guptachar_boundary.py tests/test_quantum_bridge.py tests/test_convergence_boundaries.py tests/test_output_store.py tests/test_replay_store.py tests/test_cyber_kavach_and_durability.py`. Local run produced 59 passed and one skip because the live Kavach companion checkout was unavailable.
- Run `python tests/verify_guptachar_local.py`. Nine loopback HTTP checks passed and their audit IDs were correlated across two backend processes. The runner uses synthetic data and ephemeral local signing material.
- **External blocker.** The approved staging URL, deployed revision, access workflow for scoped test identities, approved storage/export configuration and synthetic staging dataset have yet to be supplied. Ganesh and the staging/identity owners provide these, then Ishan records the actual HTTP matrix and audit correlation. Until that evidence is available, the release verdict is `STAGING_VERIFICATION_PENDING`.
