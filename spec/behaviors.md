# Kurokeep Testable Behaviors (Parity Spec)

Source commit: `bc347fc99895fa6383f613ebb22f6578591220cd` (the `greglum/kuro-keep` checkout).

Each rule below is one numbered, testable statement a rebuild must reproduce.

---

## 1. Authorize Decision

1. A resource operation is authorized only if the app exists and is enabled, the resource exists with matching `kind` and is enabled, an `app_resource_grants` row exists for `(app_id, resource_id, operation)`, the principal has app access via `user_app_access` or `group_members JOIN group_app_access`, and the principal has resource access via `user_resource_grants` or `group_members JOIN group_resource_grants` (`crates/kernel/src/authz.rs:84-119`).
2. `mcp.call` maps to kind `"mcp_upstream"`, which never satisfies `resources.kind` (`sql`, `vector`, `model`), so `authorize` always refuses `mcp.call` on resource tables (`crates/kernel/src/authz.rs:58-66`).
3. On authorization refusal, if the caller lacks app access or the app has no grant of any kind on the resource, the error returns plain `forbidden` without naming the missing grant so resource IDs cannot be probed (`crates/kernel/src/authz.rs:125-171`).
4. Protected app asset access requires only `has_app_access` (enabled app plus direct or group app access) (`crates/kernel/src/authz.rs:174-199`).
5. On `/v1/*` and `/mcp`, a virtual API key must additionally include the requested `Operation` in `api_keys.scopes`; an empty scope list fails closed (`crates/kernel/src/api_key.rs:146-148`).
6. On `/api/v1/*`, an `operator_tokens` (`kko_...`) bearer token passes only if the principal is currently enabled and `is_operator = true`, every stored scope parses cleanly, the scope list is non-empty, and `operator_bearer::route_allowed` matches the exact `(method, path)` template and required scope with no empty, `.`, `..`, leading-dot, or invalid percent-encoded segments (`crates/access/src/operator_bearer.rs:83-94`, `crates/access/src/operator_bearer.rs:277-397`).

## 2. Key Format and Hashing

7. Generated API keys and operator tokens have the form `<tag><8-char-base64url>.<32-char-base64url>` (prefix encodes 6 random bytes, secret encodes 24 random bytes) and store only `sha256_hex(full_token)` in `secret_hash` (`crates/access/src/lib.rs:208-216`).
8. Token parsing accepts `<prefix_tag><8 chars of [A-Za-z0-9_-]>.<16..=128 graphic ASCII chars>` (`crates/kernel/src/operator_token.rs:68-77`).
9. Runtime virtual API key authentication accepts only prefix `kkp_` (rejecting legacy `kgk_` and operator `kko_`) and compares SHA-256 hex digests in constant time (`crates/access/src/api_key_auth.rs:101-103`, `crates/access/src/api_key_auth.rs:256-257`).
10. On `/v1/messages` and `/v1/messages/count_tokens`, `x-api-key` and `Authorization: Bearer` are both accepted; on all other `/v1/*` and `/mcp` paths only `Authorization: Bearer` is accepted; duplicate or conflicting key headers are rejected with `401` (`crates/access/src/api_key_auth.rs:125-156`).
11. An API key bound to `app_id` is refused with `403 origin_mismatch` when used on a different app origin; preview origins return `404` for all `/v1/*` and `/mcp` paths (`crates/access/src/api_key_auth.rs:189-198`, `crates/access/src/api_key_auth.rs:321-331`).
12. `api_keys.last_used_at` and `operator_tokens.last_used_at` are refreshed at most once every 60 seconds (`crates/access/src/api_key_auth.rs:219`, `crates/access/src/operator_bearer.rs:314`).
13. Combining a session cookie and an `Authorization` header on a management bearer surface (`/api/v1/me` or `/api/v1/admin/*`) fails closed with `401` (`crates/access/src/session.rs:213-220`).
14. Operator bearer authentication failures are rate-limited per client IP (IPv6 `/64`) at 10 failures per 60 seconds without debiting valid traffic; refusal audit writes per token are throttled to 5 per 60 seconds (`crates/access/src/session.rs:38-46`, `crates/access/src/operator_bearer.rs:36-43`).

## 3. Session and CSRF Handling

15. Session tokens and CSRF tokens are 32 random bytes encoded as URL-safe base64 without padding; only `sha256_hex(session_token)` is stored in `sessions.token_hash` (`crates/access/src/lib.rs:201-205`, `crates/access/src/session.rs:94-110`).
16. Session cookie name is `__Host-mw_session` (or `mw_session` when `dev_insecure_cookies = true`) with attributes `Path=/; HttpOnly; SameSite=Lax; Max-Age=28800` plus `; Secure` when TLS cookies are active (`crates/access/src/session.rs:51-71`).
17. A session cookie is honored only if the row is unexpired, unrevoked, the principal is not disabled, `sessions.host == ctx.origin.host`, `sessions.kind == ctx.origin.kind`, and (for `app` sessions) `sessions.app_id == ctx.app_id()`; otherwise it yields no session (`crates/access/src/session.rs:132-150`).
18. Every `POST`, `PUT`, `PATCH`, or `DELETE` request authenticated by a session cookie must present `x-csrf-token` matching `session.csrf_token` in constant time AND an `Origin` header matching `ctx.origin.public_url` (ignoring trailing `/`); otherwise it returns `403 csrf_failed` (`crates/access/src/session.rs:185-241`).
19. OIDC login flows store `sha256_hex(state)` and `sha256_hex(binding_cookie)` in `login_flows` with a 600s TTL, capped at 10,000 open flows per origin host, and are consumed single-use via `DELETE ... RETURNING` requiring the matching binding cookie (`crates/access/src/login.rs:33`, `crates/access/src/login.rs:116-127`, `crates/access/src/login.rs:219-227`).
20. OIDC ID tokens must use `RS256`, verify against discovered JWKS (unknown `kid` triggers at most one refetch per 30s), match configured `issuer`, `client_id` in `aud`, valid `azp` for multi-aud tokens, non-empty `sub`, `iat <= now + 60s`, and constant-time matching `nonce` (`crates/access/src/oidc.rs:312-350`).
21. OIDC `return_to` accepts only relative paths starting with a single `/`, no `\\`, printable ASCII without spaces (`0x21..0x7f`), length `<= 2048` (`crates/access/src/login.rs:70-76`).
22. When `oidc.groups_claim` is set, sign-in reconciles only `group_members` rows with `source = 'oidc'` against pre-created `groups` (max 200 valid IDs from first 1000 elements); absent, null, or non-array claims revoke all `oidc` memberships (fail closed); `manual` memberships and operator flags are never changed (`crates/access/src/oidc.rs:133-163`, `crates/access/src/login.rs:335-380`).
23. On protected app origins, non-navigation subresource requests (`Sec-Fetch-Site: same-site|cross-site` and `Sec-Fetch-Mode != navigate`) are rejected with `403` even when a cookie is present (`crates/releases/src/app_origin.rs:81-84`, `crates/releases/src/app_origin.rs:120-122`).
24. Operator preview tokens expire in 60s (single-use), mint an isolated origin `pv-<first 32 hex of sha256("preview-label:" + token_hash)>.<preview_host>`, and exchange for a 30-minute preview cookie (`__Host-mw_preview` with `SameSite=Lax` for top-level, `__Host-mw_preview_frame` with `SameSite=None; Partitioned` for framed) (`crates/releases/src/preview.rs:36-62`, `crates/releases/src/preview.rs:129-130`).

## 4. Ledger Hold / Settle / Release / Reconcile

25. Paid operations follow the SQL-guarded state machine `reserved -> dispatched -> settled | released_no_charge | unresolved`, plus `dispatched -> released_no_charge` only on proof nothing was sent and `unresolved -> settled` when an owner task receives final usage or an operator calls `reconcile` (`crates/resources/src/ledger.rs:8-15`, `crates/resources/src/ledger.rs:178-221`).
26. Idempotency keys have the format `v1.<unix_seconds>.<16..=128 chars of [A-Za-z0-9_-]>` and must satisfy `now - idempotency_window_secs <= issued <= now + idempotency_future_skew_secs`, else return `key_expired` (`crates/resources/src/accounting/mod.rs:53-79`).
27. `request_hash` is `sha256_hex("<raw_key>\n<op>\n<input_hash>\n<resource_or_route>\n<revision_or_0>")`; repeating a key with a different hash returns `409 idempotency_conflict`, while an exact match returns the original `{duplicate: true, request_id, billing_state}` without redispatching (`crates/resources/src/accounting/mod.rs:82-154`).
28. Reservation locks `app_budgets FOR UPDATE`, checks `open < max_concurrent`, `used_tokens + est_tokens <= token_limit`, `used_cost + est_cost <= cost_limit_micros`, optional `principal_budgets`, optional deployment ceiling (`limits.model_monthly_cost_micros` under advisory lock `0x6d776365696c`), and optional `api_keys.monthly_budget_micros` (under per-key advisory lock), counting settled rows of the current UTC month plus all `reserved`, `dispatched`, and `unresolved` rows from any period (`crates/resources/src/accounting/mod.rs:161-320`).
29. Reservation and unresolved-hold cost pricing uses `max(input, cache_write, cache_read)` for input tokens and `max(output, reasoning)` for output tokens, rounded up once to whole integer microdollars (`(sum + 999_999) / 1_000_000`) (`crates/resources/src/accounting/pricing.rs:265-282`).
30. Settlement pricing clamps provider-reported cache-read, cache-write, and reasoning token breakdowns so they never exceed total input/output (prioritizing cache-write), and updates `paid_app_period_totals` inside the same CTE statement that transitions `paid_operations` to `settled` (`crates/resources/src/accounting/pricing.rs:284-319`, `crates/resources/src/ledger.rs:119-130`).
31. A call ending without final usage after dispatch intent becomes `unresolved` with a worst-case floor equal to `max(reported, request_input_bound)` and `max(reported, max_output_tokens)` (`crates/resources/src/ledger.rs:51-71`).
32. Dispatch intent (`reserved -> dispatched`) must commit before any upstream provider request is sent; if `mark_dispatched` affects 0 rows (`Stale`), dispatch aborts (`crates/resources/src/ledger.rs:95-110`).
33. Only proof that nothing reached the provider (`no_charge: true` and nothing streamed) transitions a hold to `released_no_charge`; unconfirmed release returns `503 unavailable` (`crates/resources/src/ledger.rs:416-434`, `crates/resources/src/paid.rs:321-333`).
34. At startup (`process_restart`) and end of shutdown (`shutdown`), all `reserved` and `dispatched` rows become `unresolved` (never silently released or redispatched); hourly retention releases stale `reserved` rows (dispatch intent never committed) to `released_no_charge` (`crates/resources/src/ledger.rs:323-355`).
35. Operator reconciliation transitions only `unresolved` rows to `settled` or `released_no_charge`, recording `reconciled_by`, `reconcile_reason`, and `reconciled_at`, and updates `paid_app_period_totals` atomically when settling (`crates/resources/src/ledger.rs:287-320`).
36. Model resources require positive pricing unless the connection is `openai_compatible`, `allow_private_network = true`, `auth.kind = none`, and the base URL resolves (at save and at admission, with private-only DNS pinning) only to private IP addresses (`crates/resources/src/connection/mod.rs:141-147`).

## 5. RPM / TPM / Monthly Limits

37. Per-key RPM and TPM limits and sign-in IP limits share an in-memory integer token bucket (`TokenBuckets`, max 10,000 entries, refilled-first then oldest eviction) that retains fractional credits across failed debits (`crates/kernel/src/ratelimit.rs:49-182`).
38. Virtual API key RPM limits debit 1 token per 60s window and return `429 rate_limit_exceeded` with `Retry-After`, `x-ratelimit-limit-requests`, `x-ratelimit-remaining-requests: 0`, and `x-kurokeep-request-id` when exhausted (`crates/access/src/api_key_auth.rs:334-370`).
39. Virtual API key TPM limits debit `est_tokens` provisionally inside reservation (skipped on failover retry attempts) and commit only after the reservation transaction commits; a single request larger than capacity fails with `ExceedsCap` (`crates/resources/src/paid/admission.rs:106-112`, `crates/kernel/src/ratelimit.rs:119-121`).
40. Monthly spend and token ceilings are enforced durably in PostgreSQL at four layers: deployment (`limits.model_monthly_cost_micros`), app (`app_budgets`), principal-in-app (`principal_budgets`), and API key (`api_keys.monthly_budget_micros`) (`crates/resources/src/accounting/mod.rs:277-305`).
41. Global HTTP concurrency is capped at `MAX_CONCURRENT_REQUESTS = 256` (returning `503 overloaded`), with 1 extra permit reserved strictly for credential-free `GET /healthz` with no query string (`crates/server/src/admission.rs:44-72`).

## 6. Routing (Failover, Weights, Lowest Latency, Circuit Breaker)

42. Route aliases support 1 to 10 unique model targets with weights `1..=1000` (`crates/resources/src/routing/mod.rs:32-33`, `crates/resources/src/routing/mod.rs:76-102`).
43. Route resolution filters targets to those authorized for `(principal_id, app_id, model.generate)` **before** weighted selection so ungranted targets never skew weights or trigger guardrails (`crates/resources/src/routing/runtime.rs:37-113`).
44. Strategy `failover` keeps declared target order; `weighted` chooses one primary target proportional to weight and appends the remaining targets in declared order as fallbacks; `lowest_latency` orders unmeasured targets first, then ascending EWMA latency (`alpha = 0.25`) (`crates/resources/src/routing/runtime.rs:115-179`).
45. The passive circuit breaker opens a target for 30 seconds after 3 consecutive upstream failures/timeouts, moves to `half_open` after cooldown, allows at most one concurrent probe (releasing `probe_until` on preflight drop), reopens for 30 seconds on probe failure, and closes on probe success (`crates/resources/src/routing/health.rs:16-19`, `crates/resources/src/routing/health.rs:124-213`).
46. Open targets (and half-open targets whose single probe slot is busy) are deferred behind eligible targets in route order, including when all targets are open (`crates/resources/src/routing/runtime.rs:126-148`).
47. On failover between targets in the same request, a `released_no_charge` prior attempt can atomically transfer its `idempotency_keys` row to the next attempt inside the reservation transaction (`crates/resources/src/accounting/mod.rs:212-231`).
48. Route and resource IDs share a namespace serialized via `pg_advisory_xact_lock(hashtextextended('route-resource-id:' || id, 0))` under `READ COMMITTED` (`crates/resources/src/routing/mod.rs:19-30`).

## 7. Guardrails

49. Guardrail policies execute in `(priority ASC, id ASC)` order for matching `stage` (`input`, `output`, or `both`) using linear-time `regex-lite` (256 KiB compiled size cap, at most 20 rules per policy) (`crates/resources/src/guardrails/patterns.rs:10-16`, `crates/resources/src/guardrails/hits.rs:84-93`).
50. Built-in detectors are: `pii:ssn` (`\b\d{3}-\d{2}-\d{4}\b` -> `[REDACTED:SSN]`), `pii:credit_card` (`(?:\d[ -]?){12,18}\d` with non-digit boundaries and Luhn check for 13..=19 non-all-zero digits -> `[REDACTED:CREDIT_CARD]`), `pii:email` (`\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b` -> `[REDACTED:EMAIL]`), `pii:phone` (`(?:\+?1[-.\s]?)?(?:\(\d{3}\)|\b\d{3})[-.\s]\d{3}[-.\s]\d{4}\b` -> `[REDACTED:PHONE]`), `pii:secret_key` (`kkp_`/`kgk_` tokens, `sk-`, `AKIA`, `ghp_` -> `[REDACTED:SECRET_KEY]`), and `prompt_injection` (case-insensitive phrase/marker regex -> `[REDACTED:INJECTION]`) (`crates/resources/src/guardrails/patterns.rs:27-72`, `crates/resources/src/guardrails/engine.rs:124-135`).
51. Custom `regex` rules replace matches with configured replacement (default `[REDACTED]`) when `action = redact` (`crates/resources/src/guardrails/engine/evaluate.rs:157-170`).
52. Guardrail evaluation uses a sound single-pass byte prefilter (`TextHints`) that is cleared after every redaction so a rewrite that creates PII or joins an injection phrase is rescanned by later policies (`crates/resources/src/guardrails/engine/evaluate.rs:100-150`, `crates/resources/src/guardrails/engine/evaluate.rs:170-198`).
53. Input or redacted output exceeding the byte budget (`MAX_EVAL_BYTES = 2 MiB`) fails closed (`blocked = true`, empty text) (`crates/resources/src/guardrails/engine/evaluate.rs:85-106`).
54. When a `block` policy matches, evaluation returns `blocked = true` immediately (`crates/resources/src/guardrails/engine/evaluate.rs:212-221`).
55. Multi-segment system prompts are also checked across `\n\n` boundaries so split PII or injection phrases cannot evade detection (`crates/resources/src/guardrails/runtime.rs:110-189`).
56. Guardrail hits are aggregated per `(policy_id, rule_kind, action)` and written metadata-only (never storing prompt/output text); when a policy's `hit_limit` (`max_hits` within `window_minutes`) is reached under advisory lock, a `guardrail_locks` row is inserted for `lock_minutes` and audited as `guardrail.lock` (`crates/resources/src/guardrails/hits.rs:101-265`).
57. A database trigger on `guardrail_policies` increments `guardrail_policy_generation` on every `INSERT`, `UPDATE`, `DELETE`, or `TRUNCATE` to invalidate in-process policy caches atomically (`migrations/2025_guardrail_policy_generation.sql:11-24`).

## 8. Prompt Templating

58. Prompt placeholders use `{{ name }}` with optional whitespace; variable names must match `[A-Za-z_][A-Za-z0-9_]*` (length `1..=64`), at most 50 variables per prompt (`crates/resources/src/prompts/template.rs:9-40`).
59. Unclosed `{{`, unmatched `}}`, nested `{{`, invalid placeholder names, and undeclared placeholders are rejected at save and render (`crates/resources/src/prompts/template.rs:42-155`).
60. Only scalar values (`string`, `number`, `bool`) may substitute; arrays and objects are rejected. Missing or `null` values fall back to `default`, fail if `required = true`, or render empty if optional without default (`crates/resources/src/prompts/template.rs:217-250`).
61. `system_template` and `user_template` share one combined character cap (`limits.model_max_input_chars`) enforced during rendering before over-allocating (`crates/resources/src/prompts/runtime.rs:133-138`, `crates/resources/src/prompts/template.rs:157-170`).

## 9. Threads Storage

62. Persistent conversation threads and `/v1/responses` storage are opt-in per app (`apps.store_threads = true`, default `false`); turning storage off increments `apps.threads_generation` so in-flight turns and pre-opt-out response chains cannot persist or be read even if re-enabled (`migrations/2020_threads.sql:5-7`, `crates/resources/src/threads/store.rs:267-285`).
63. Every persisted thread title, system prompt, user message, and assistant reply passes active guardrails AND mandatory storage PII/secret redaction (`PiiKind::ALL`); JSON values reject reserved serde keys and numeric/key PII matches (`crates/resources/src/threads/guard.rs:27-146`).
64. Each `(app_id, principal_id)` is capped at 100 threads, each thread at 200 messages, and system prompts at `min(model_max_input_chars, 16000)` chars (`crates/resources/src/threads/mod.rs:34-39`, `crates/resources/src/threads/mod.rs:88`).
65. Turn execution acquires a row lease (`active_turn_id`, `active_turn_expires_at = now() + model_timeout_secs + 60s`) before dispatch, commits `(user, assistant)` atomically while verifying `apps.threads_generation` and app access under `FOR SHARE`, and clears `active_turn_id` on startup restart (`crates/resources/src/threads/store.rs:210-396`, `crates/resources/src/lib.rs:143-151`).
66. Self-erasure (`DELETE /_mw/api/v1/threads`, `DELETE /_mw/api/v1/threads/{id}`, `DELETE /v1/responses/{id}`) remains allowed even when `store_threads = false` (`crates/resources/src/threads/mod.rs:235-251`, `crates/resources/src/responses_gateway/mod.rs:359-379`).

## 10. Release Activation Compare-and-Set

67. Release IDs must match `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`, manifest `schema` must be `1`, `base` must be `/_r/<release>/`, file paths must be relative with no empty/`.`/`..` segments, `\\`, or control chars (component `<= 255` bytes), and every file needs a 64-char lowercase hex SHA-256 (`crates/releases/src/manifest.rs:147-270`).
68. Activation locks `apps WHERE id = $1 FOR UPDATE`, requires the target release to be in `state = 'validated'`, requires `apps.release_version == expected_version` (else `409 conflict`), increments `release_version`, sets `activated_at = coalesce(activated_at, now())` and `last_activated_at = now()`, and writes `release.activate` audit inside the same transaction (`crates/releases/src/admin.rs:156-225`).
69. Retiring locks `apps FOR UPDATE`, refuses to retire the currently active release (`409`), transitions `validated -> retired`, and records `release.retire` audit (`crates/releases/src/admin.rs:242-298`).
70. Pinned `/_r/<release>/<key>` routes serve only releases that have been activated at least once (`activated_at IS NOT NULL`) and are not retired (`migrations/1101_release_activation.sql:1-4`, `crates/releases/src/app_origin.rs:200-210`).
71. Public app bytes (and cookieless preview assets) reserve capacity from `public_egress` (`served + in_flight <= public_egress_budget_bytes`), refund unyielded bytes on stream drop, and flush `served` to PostgreSQL every 15 seconds and on shutdown (`crates/releases/src/egress.rs:18-62`, `crates/releases/src/egress.rs:220-264`).
72. Startup clears `staging_dir` under the staging file lock, claims interrupted `staged` rows before deleting files, and moves them to `rejected` only after removal succeeds (`crates/releases/src/lib.rs:160-219`).

## 11. Egress Address Policy and DNS Pinning

73. Always refused IP addresses: IPv4 `0.0.0.0/8`, link-local (`169.254.0.0/16`), multicast (`224.0.0.0/4`), reserved (`>= 240.0.0.0`); IPv6 unspecified, link-local, multicast, AWS IPv6 IMDS (`fd00:ec2::254`), 6to4 (`2002::/16`), Teredo (`2001::/32`), IPv4-compatible (`::/96`), SIIT (`::ffff:0:0:0/96`), local-use NAT64 (`64:ff9b:1::/48`), site-local (`fec0::/10`) (`crates/egress/src/lib.rs:34-75`).
74. Refused unless `allow_private_network = true`: IPv4 RFC 1918 private, loopback (`127.0.0.0/8`), CGNAT shared (`100.64.0.0/10`); IPv6 loopback (`::1`), unique-local (`fc00::/7`). IPv4-mapped and well-known NAT64 (`64:ff9b::/96`) addresses are unwrapped and checked as IPv4 (`crates/egress/src/lib.rs:37-82`).
75. Connection URLs must use `https://` when carrying a credential (loopback IP literals excepted) or when `allow_private_network = false`; embedded userinfo, query strings, and fragments are always refused (`crates/egress/src/lib.rs:138-168`).
76. `redis://` and `rediss://` URLs refuse paths/DB numbers and non-canonical IP forms (e.g., trailing dot, hex/integer IP) before converting to `http`/`https` for validation (`crates/egress/src/lib.rs:95-128`).
77. Hostnames are resolved at connect time through `kurokeep_egress::Pinned`; if DNS returns an empty list or **any** single refused address (or any public address when `private_only = true`), the entire resolution fails closed and only checked addresses are handed to the connector (`crates/egress/src/lib.rs:219-260`).

## 12. Audit

78. `audit_events` records metadata only (never secrets, prompts, rows, documents, or model text) across 23 canonical `target_kind` values (`api_key`, `app`, `audit`, `connection`, `corpus`, `corpus_document`, `grant`, `group`, `guardrail_lock`, `guardrail_policy`, `mcp_upstream`, `mcp_upstream_tool`, `model_route`, `operator_token`, `origin`, `paid_operation`, `principal`, `principal_budget`, `prompt`, `release`, `requests`, `resource`, `session`) (`crates/kernel/src/audit.rs:10-34`).
79. CLI mutations record `actor_principal = NULL`, `request_id = NULL`, and `"source": "cli"` in `detail` (`crates/kernel/src/audit.rs:53-98`).
80. Refused mutations record `outcome = 'refused'` outside the rolled-back transaction (`crates/kernel/src/audit.rs:144-169`).

## 13. Metrics Names

81. `GET /api/v1/admin/metrics` exposes Prometheus text (`text/plain; version=0.0.4; charset=utf-8`) with bounded series cardinality (`MAX_SERIES = 4096`, overflow bucket `"_other"`) and a 5-second cached DB snapshot (`crates/resources/src/metrics.rs:245`, `crates/resources/src/metrics.rs:521-572`, `crates/resources/src/process_metrics.rs:11-12`):
    - Counters (process-lifetime): `kurokeep_requests_total`, `kurokeep_tokens_total`, `kurokeep_cost_micros_total`, `kurokeep_guardrail_events_total`, `kurokeep_telemetry_dropped_total`.
    - Gauges (retained/live): `kurokeep_retained_requests`, `kurokeep_retained_tokens`, `kurokeep_retained_cost_micros`, `kurokeep_retained_guardrail_events`, `kurokeep_active_api_keys`, `kurokeep_enabled_routes`, `kurokeep_enabled_prompts`, `kurokeep_stored_threads`, `kurokeep_request_duration_ms_sum`, `kurokeep_request_duration_ms_count`, `kurokeep_budget_utilization_ratio`, `kurokeep_target_circuit_open`, `kurokeep_target_ewma_ms`.
82. OTLP/HTTP JSON metrics export (`POST {endpoint}/v1/metrics`, `MAX_SERIES = 2048` per metric family, cumulative temporality `2`) exports: `gen_ai.client.token.usage` (`{token}`), `gen_ai.client.operation.duration` (`s`), `gen_ai.server.time_to_first_token` (`s`), and `kurokeep.cost.micros` (`{microdollar}`, monotonic sum) (`crates/resources/src/telemetry/otlp.rs:155-269`, `crates/resources/src/telemetry/histograms.rs:8-24`).

## 14. Telemetry

83. Every recognized-origin HTTP request parses at most one W3C v00 `traceparent` header (rejecting multiple headers, all-zero trace/span IDs, and uppercase hex) and sanitized `tracestate` (`<= 512` bytes, `<= 32` members); when `respect_parent_sampling = false`, inbound `sampled` is ANDed with server randomness at `sample_ratio` (`crates/kernel/src/trace_context.rs:95-190`, `crates/kernel/src/context.rs:158-167`).
84. Every response includes `x-mw-request-id` (UUIDv7) and `traceparent` with non-sampled flag bits cleared (`crates/kernel/src/context.rs:135-141`, `crates/kernel/src/context.rs:212-215`).
85. Structured JSON access logs emit at `DEBUG` for `GET /healthz` and `INFO` for all other routes, never logging headers, query strings, cookies, tokens, bodies, or raw `tracestate` (`crates/server/src/telemetry.rs:42-90`).
86. OTLP trace/metric export uses a non-blocking bounded queue (`telemetry.max_queue_size`, hard cap `16 MiB`), drops excess spans incrementing `kurokeep_telemetry_dropped_total`, validates collector URLs with the egress policy, and flushes on interval and shutdown (up to 5s grace) (`crates/resources/src/telemetry/mod.rs:34`, `crates/resources/src/telemetry/mod.rs:78-240`).
