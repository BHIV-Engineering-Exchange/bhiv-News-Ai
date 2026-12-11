# Guptachar release configuration

Guptachar accepts RS256 access tokens signed by the configured issuer. Set `GUPTACHAR_JWT_ISSUER`, `GUPTACHAR_JWT_AUDIENCE` and `GUPTACHAR_JWT_PUBLIC_KEY` on the backend. The PEM public key can contain literal newlines or escaped newline sequences. Issue tokens with `sub`, `iss`, `aud`, `exp` and a `permissions` array. Samachar's own tokens cannot grant Guptachar access. Keep `SAMACHAR_ENABLE_DEMO_LOGIN` disabled in deployed environments.

| Permission | Grants |
| --- | --- |
| `guptachar:ingest` | Submit a restricted record. The authenticated subject becomes its owner. |
| `guptachar:query` | Query the approved restricted registry and see owned intake results. |
| `guptachar:retrieve` | Read a restricted record owned by the authenticated subject. |
| `guptachar:read:any` | Extend query or retrieval to other owners when the principal also holds the corresponding operation permission. |

Set `OUTPUT_STORAGE_ROOT` to a private, persistent volume. New restricted outputs live under `guptachar/intelligence`. Restricted query projects integrity-checked metadata from that directory and the approved registry. Audit entries are in `guptachar_audit.jsonl` at the output root. Restrict access to both paths and ship the JSONL to the approved audit sink. Existing explicitly classified restricted records remain available by trace to their owner or an authorized cross-owner reader.

Set `INTELLIGENCE_QUERY_PUBLIC_REGISTRIES` and `INTELLIGENCE_QUERY_RESTRICTED_REGISTRIES` to comma-separated approved registry names under `INTELLIGENCE_QUERY_DATA_DIR`. The default is the checked-in `demo` registry. Confirm the deployed public and restricted registries before enabling traffic. Legacy public outputs without trustworthy classification require owner-approved backfill before public reads. Quantum Bridge forwarding requires an integrity-checked public output.

Before release, validate with the approved issuer, operation and cross-owner permissions, durable output storage, registry configuration and audit sink. Run both public-query methods, restricted ingest/query/retrieval, public trace denial, classical replay and the Bridge boundary with synthetic records. Confirm that audit requests correlate end to end and that registry, Bucket and static publishing policies match the approved release scope.
