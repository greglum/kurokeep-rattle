# Kurokeep Parity Specification

Source repository: the `greglum/kuro-keep` checkout at commit `bc347fc99895fa6383f613ebb22f6578591220cd`.

## Counts

| File | Contents | Count |
| --- | --- | --- |
| `surface.json` | HTTP routes (`.route()` calls / unique paths / `(method, path)` pairs / operator bearer rules / origin fallbacks) | 101 / 100 / 133 / 29 / 3 |
| `cli.json` | `kurokeep` subcommands / global flags | 13 / 1 |
| `config.json` | TOML keys / fixed runtime constants / environment variables | 62 / 6 / 26 |
| `schema.md` | Migrations / active tables (plus 1 dropped table `paid_period_totals`) | 44 / 51 |
| `connectors.md` | Model & embedder protocols (incl. `http_fixture`) / vector & managed search protocols / SQL engines / MCP upstream | 6 (7 w/ fixture) / 12 (9 vector + 3 managed) / 3 / 1 |
| `behaviors.md` | Numbered testable parity rules | 86 |
| `check_sources.py` | Source reference validator (stdlib Python) | 245 references verified across 3 JSON files (19 distinct source files) |

## Ambiguities and Contradictions Found Between Code and Docs

1. **Legacy `kgk_` API key prefix**: `migrations/2021_api_key_prefix.sql:4` allows `^(?:kkp|kgk)_[A-Za-z0-9_-]{8}$` and `crates/resources/src/guardrails/patterns.rs:58` redacts both prefixes, but runtime authentication in `crates/access/src/api_key_auth.rs:101-103` parses only `kkp_` and rejects `kgk_`.
2. **Scope delimiter mismatch vs `docs/GLOSSARY.md`**: `docs/GLOSSARY.md` writes scopes with colons (`model:generate`, `sql:query`), while Kurokeep uses dots everywhere (`model.generate`, `model.embed`, `model.decide`, `sql.query`, `vector.search`, `search.query`, `mcp.call`).
3. **`api_keys.scopes` vs `Operation::ALL`**: `crates/access/src/api_keys.rs:150-166` allows 6 operations on virtual API keys and excludes `model.decide`.
4. **`paid_operations` CHECK vs `Operation::ALL`**: `migrations/2007_search_managed.sql:16` allows `('model.generate', 'model.embed', 'model.decide', 'search.query')`; `sql.query`, `vector.search`, and `mcp.call` are never paid operations.
5. **Dual error status mapping for `Code::Overloaded` and validation errors**: Native `/api/v1` and `/_mw/api/v1` return `422` for validation/unsupported/key-expired/decision-invalid and `503` for `Overloaded`. OpenAI `/v1/*` maps validation to `400` and `Overloaded` to `429`. Anthropic `/v1/messages*` maps validation to `400` and `Overloaded` to `503`.
6. **Dual meaning of `egress`**: `crates/egress` implements outbound SSRF address blocking and DNS pinning; `crates/releases/src/egress.rs` and the `public_egress` table implement the monthly anonymous static-file transfer byte budget.
7. **`audit_events.outcome` CHECK vs Rust enum**: `migrations/0001_control.sql:89` permits `'success'`, `'refused'`, `'failed'`; `crates/kernel/src/audit.rs:36-39` defines only `Success` and `Refused`, and `admin_audit::list` rejects `'failed'`.
8. **`group_resource_grants.operation` lacks SQL CHECK**: Unlike `app_resource_grants` and `user_resource_grants`, `migrations/2018_groups.sql:36` defines `operation text NOT NULL` with no CHECK constraint.
9. **Missing connector kinds vs `docs/GLOSSARY.md`**: `docs/GLOSSARY.md` lists `blob` and `guard` kinds (plus generic HTTP function tools), but Kurokeep `bc347fc9` only has `sql`, `vector`, and `model` resource kinds, built-in regex/Luhn guardrails, and MCP upstreams.
10. **Default `connection_secrets_dir` naming**: `crates/kernel/src/config.rs:116` still defaults to `/etc/middleware/connections` (legacy `middleware` path name), alongside `KUROKEEP_*` primary env vars and `MW_*` / `MIDDLEWARE_*` compatibility aliases.
11. **`docs/openapi-operator.json` scope**: Covers all 96 `/api/v1/*` `(method, path)` pairs (`crates/server/src/openapi.rs`). The 37 non-`/api/v1` routes (`/healthz`, `/readyz`, `/auth/*`, `/_mw/*`, `/v1/*`, `/mcp`) and the 3 origin fallbacks are intentionally outside `docs/openapi-operator.json`.
12. **Release routes auth extractor**: `GET/POST /api/v1/admin/apps/{app}/releases`, `activate`, and `retire` use `ManagementSession` (not `Operator`) so non-operator publishers can call them with cookie sessions; bearer tokens (`kko_...`) are gated before the handler by `operator_bearer::route_allowed` (`crates/access/src/operator_bearer.rs:277`).
13. **Cookie-only operator token endpoints**: `GET/POST /api/v1/admin/operator-tokens` and `POST /api/v1/admin/operator-tokens/{id}/revoke` require `SessionAuth::Cookie` inside their handlers and are omitted from `ROUTE_RULES`; only `revoke-self` accepts bearer tokens.
14. **Non-positive limits**: `limits.idempotency_future_skew_secs` and `limits.min_free_disk_bytes` are not in the `positive` validation array in `crates/kernel/src/config/limits.rs:212-238`, so `0` is accepted for those two keys.
15. **CSV export buffering**: Both `POST /api/v1/admin/audit/export` and `POST /api/v1/admin/requests/export` stream rows from PostgreSQL into a bounded 4 MiB in-memory buffer before returning the HTTP response (not chunked HTTP streaming).

## Glossary Gaps

Terms used in Kurokeep's code that are absent from `docs/GLOSSARY.md`:

- `operator_token` (`kko_...`) and operator scopes (`admin.read`, `metrics.scrape`, `releases.publish`, `admin.ops`)
- `preset` (vendor defaults layered over a wire protocol)
- `protocol` (wire protocol identifier on `connections`)
- `revision` (`resource_revisions`, `prompt_revisions`)
- `capability` (operation supported by a resource revision)
- `corpus_grant` (`app_corpus_grants`, `user_corpus_grants`, `group_corpus_grants`)
- `document_grant` (`document_grants` for restricted corpus documents)
- `publisher` (`app_publishers`: principal allowed to manage releases for an app)
- `preview_token` and `preview_access` (ephemeral operator release preview origin `pv-<32hex>.<preview_host>`)
- `stage` (uploading and validating a release archive prior to activation)
- `retire` (marking a validated, non-active release as retired)
- `idempotency_key` (`v1.<unix_seconds>.<random>`)
- `unresolved` (paid-operation ledger state held at worst-case floor pending final usage or reconcile)
- `guardrail_hit` (metadata-only match record) and `guardrail_lock` (rolling lockout)
- `decide` (`model.decide`: typed structured decision on a model resource)
- `response` (`/v1/responses` persisted chained state)
- `target_health`, `circuit breaker`, `half_open`, `EWMA`, and `lowest_latency` (route health tracking and selection strategy)
- `origin` (`management`, `app`, `preview`)
- `session` (`__Host-mw_session`, `__Host-mw_login`, `__Host-mw_preview`, `__Host-mw_preview_frame`)
- `csrf` (`x-csrf-token` header and matching `Origin`)
- `egress` (outbound SSRF address policy & DNS pinning) vs `public_egress` (monthly anonymous static byte budget)
- `header_policy` (per-app operator response header override object)
- `asset_visibility` (`public` vs `protected` static app assets)
- `bootstrap_operator` (config-listed principal auto-promoted to operator on startup and first login)

## Acceptance Check Receipts

- `python3 -m json.tool` on `surface.json`, `cli.json`, `config.json`: exit `0`.
- `python3 spec/check_sources.py ../kuro-keep`: exit `0` (245 source references verified across 3 JSON files, 19 distinct source files).
- Router grep cross-check: 101 `.route()` calls, 100 unique paths in grep == 100 unique paths in `surface.json` (diff `[]` both ways); 96 `/api/v1/*` `(method, path)` pairs in `docs/openapi-operator.json` == 96 in `surface.json` (diff `[]` both ways).

## Corrections found while writing conformance cases

- Rule 84: not every response carries `traceparent`. A 421 for an unknown host has only `x-mw-request-id` (`crates/kernel/src/context.rs:143-155`).
- Rule 55: multi-segment system prompt scanning applies to `/v1/responses` only. Chat completions pass no separate system segments (`crates/resources/src/openai_gateway/chat.rs:104`).
