# Kurokeep Database Schema (Parity Spec)

Source commit: `bc347fc99895fa6383f613ebb22f6578591220cd` (`../kuro-keep/migrations/`).

Migrations span 44 files (`0001_control.sql` through `2033_route_lowest_latency.sql`), producing **51 active tables** (plus 1 dropped intermediate table `paid_period_totals`, created in `2010_paid_period_totals.sql` and dropped in `2011_paid_app_period_totals.sql`). PostgreSQL is the system of record. SQLx tracks applied versions in `_sqlx_migrations`.

---

## Area: Kernel (Control Records, Grants, Groups, Keys, Audit)

### `principals` (`0001_control.sql:4-13`, `1002_principal_disabled.sql:8`)
Authenticated identities (OIDC `(issuer, subject)` pairs).
- `id uuid PK`
- `issuer text NOT NULL`
- `subject text NOT NULL`
- `display_name text`
- `is_operator boolean NOT NULL DEFAULT false`
- `created_at timestamptz NOT NULL DEFAULT now()`
- `last_login_at timestamptz`
- `disabled_at timestamptz` (NULL = enabled; added in `1002`)
- **Invariants**: `UNIQUE (issuer, subject)`.

### `apps` (`0001_control.sql:15-26`, `2020_threads.sql:5-7`)
Registered internal apps with visibility, response header policy, active frontend release, and thread opt-in.
- `id text PK CHECK (id ~ '^[a-z][a-z0-9-]{1,39}$')`
- `display_name text NOT NULL`
- `enabled boolean NOT NULL DEFAULT true`
- `asset_visibility text NOT NULL DEFAULT 'protected' CHECK (asset_visibility IN ('public', 'protected'))`
- `header_policy jsonb NOT NULL DEFAULT '{}'::jsonb`
- `active_release text`
- `release_version bigint NOT NULL DEFAULT 0`
- `store_threads boolean NOT NULL DEFAULT false` (`2020`)
- `threads_generation bigint NOT NULL DEFAULT 0` (`2020`)
- `created_at timestamptz NOT NULL DEFAULT now()`
- `updated_at timestamptz NOT NULL DEFAULT now()`

### `app_publishers` (`0001_control.sql:28-34`, `0002`, `0003`)
Principals permitted to stage, activate, and retire releases for an app.
- `app_id text NOT NULL REFERENCES apps(id) ON DELETE CASCADE`
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `granted_by uuid REFERENCES principals(id)`
- `granted_at timestamptz NOT NULL DEFAULT now()`
- **Keys/Indexes**: `PK (app_id, principal_id)`, `app_publishers_granted (granted_at, app_id, principal_id)`, `app_publishers_principal (principal_id, app_id)`.

### `user_app_access` (`0001_control.sql:36-42`, `0002`)
Direct principal access to an app.
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `app_id text NOT NULL REFERENCES apps(id) ON DELETE CASCADE`
- `granted_by uuid REFERENCES principals(id)`
- `granted_at timestamptz NOT NULL DEFAULT now()`
- **Keys/Indexes**: `PK (principal_id, app_id)`, `user_app_access_granted (granted_at, principal_id, app_id)`.

### `resources` (`0001_control.sql:44-52`)
Governed resource records (SQL, vector, or model).
- `id text PK CHECK (id ~ '^[a-z][a-z0-9-]{1,39}$')`
- `kind text NOT NULL CHECK (kind IN ('sql', 'vector', 'model'))`
- `display_name text NOT NULL`
- `enabled boolean NOT NULL DEFAULT true`
- `current_revision integer NOT NULL DEFAULT 1`
- `created_at timestamptz NOT NULL DEFAULT now()`
- `updated_at timestamptz NOT NULL DEFAULT now()`

### `resource_revisions` (`0001_control.sql:54-62`, `2005`)
Immutable configuration revisions for a resource. Credentials are stored only as `SecretRef` strings.
- `resource_id text NOT NULL REFERENCES resources(id) ON DELETE CASCADE`
- `revision integer NOT NULL`
- `config jsonb NOT NULL`
- `capabilities text[] NOT NULL`
- `created_by uuid REFERENCES principals(id)`
- `created_at timestamptz NOT NULL DEFAULT now()`
- **Keys**: `PK (resource_id, revision)`.

### `app_resource_grants` (`0001_control.sql:64-71`, `0002`, `2003`, `2005`)
Grants letting an app call an operation on a resource.
- `app_id text NOT NULL REFERENCES apps(id) ON DELETE CASCADE`
- `resource_id text NOT NULL REFERENCES resources(id) ON DELETE CASCADE`
- `operation text NOT NULL CHECK (operation IN ('sql.query', 'vector.search', 'search.query', 'model.generate', 'model.embed', 'model.decide'))`
- `granted_by uuid REFERENCES principals(id)`
- `granted_at timestamptz NOT NULL DEFAULT now()`
- **Keys/Indexes**: `PK (app_id, resource_id, operation)`, `app_resource_grants_granted (granted_at, app_id, resource_id, operation)`.

### `user_resource_grants` (`0001_control.sql:73-80`, `0002`, `2003`, `2005`)
Direct principal grants to call an operation on a resource.
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `resource_id text NOT NULL REFERENCES resources(id) ON DELETE CASCADE`
- `operation text NOT NULL CHECK (operation IN ('sql.query', 'vector.search', 'search.query', 'model.generate', 'model.embed', 'model.decide'))`
- `granted_by uuid REFERENCES principals(id)`
- `granted_at timestamptz NOT NULL DEFAULT now()`
- **Keys/Indexes**: `PK (principal_id, resource_id, operation)`, `user_resource_grants_granted (granted_at, principal_id, resource_id, operation)`.

### `audit_events` (`0001_control.sql:82-94`, `0003`)
Append-only metadata log of actor actions (pruned by `retention_days`).
- `id bigserial PK`
- `at timestamptz NOT NULL DEFAULT now()`
- `actor_principal uuid` (NULL for CLI actions)
- `action text NOT NULL`
- `target_kind text NOT NULL`
- `target_id text NOT NULL`
- `outcome text NOT NULL CHECK (outcome IN ('success', 'refused', 'failed'))`
- `request_id uuid`
- `detail jsonb NOT NULL DEFAULT '{}'::jsonb`
- **Indexes**: `audit_events_at (at)`, `audit_events_target (target_kind, target_id, at)`, `audit_events_action (action, id)`, `audit_events_actor (actor_principal, id)`, `audit_events_outcome (outcome, id)`.

### `api_keys` (`0004_api_keys.sql:5-22`, `2017_usage_quotas.sql:3-5`, `2021_api_key_prefix.sql:2-4`)
Virtual API keys bound to `(principal_id, app_id)` for `/v1/*` and `/mcp`.
- `id uuid PK`
- `name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 80)`
- `key_prefix text NOT NULL UNIQUE CHECK (key_prefix ~ '^(?:kkp|kgk)_[A-Za-z0-9_-]{8}$')` (updated in `2021`; runtime auth accepts `kkp_` only)
- `secret_hash text NOT NULL CHECK (secret_hash ~ '^[0-9a-f]{64}$')`
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `app_id text NOT NULL REFERENCES apps(id) ON DELETE CASCADE`
- `scopes text[] NOT NULL DEFAULT ARRAY['model.generate', 'model.embed']::text[]`
- `rpm_limit integer CHECK (rpm_limit IS NULL OR (rpm_limit >= 1 AND rpm_limit <= 100000))`
- `tpm_limit integer CHECK (tpm_limit IS NULL OR (tpm_limit >= 1 AND tpm_limit <= 100000000))` (`2017`)
- `monthly_budget_micros bigint CHECK (monthly_budget_micros IS NULL OR monthly_budget_micros >= 0)`
- `expires_at timestamptz`
- `revoked_at timestamptz`
- `last_used_at timestamptz`
- `created_by uuid REFERENCES principals(id)`
- `created_at timestamptz NOT NULL DEFAULT now()`
- **Indexes**: `api_keys_app_created (app_id, created_at DESC, id DESC)`, `api_keys_principal (principal_id, created_at DESC)`.

### `groups` (`2018_groups.sql:4-9`)
Named principal groups for RBAC and optional OIDC group sync.
- `id text PK CHECK (id ~ '^[a-z][a-z0-9-]{1,39}$')`
- `display_name text NOT NULL CHECK (char_length(trim(display_name)) BETWEEN 1 AND 200)`
- `created_by uuid REFERENCES principals(id)`
- `created_at timestamptz NOT NULL DEFAULT now()`

### `group_members` (`2018_groups.sql:11-20`)
Group memberships tagged as `manual` or `oidc` (OIDC sync never touches `manual` rows).
- `group_id text NOT NULL REFERENCES groups(id) ON DELETE CASCADE`
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `source text NOT NULL DEFAULT 'manual' CHECK (source IN ('manual', 'oidc'))`
- `added_by uuid REFERENCES principals(id)`
- `added_at timestamptz NOT NULL DEFAULT now()`
- **Keys/Indexes**: `PK (group_id, principal_id)`, `group_members_principal_idx (principal_id, group_id)`.

### `group_app_access` (`2018_groups.sql:22-31`)
Group-level app access grants.
- `group_id text NOT NULL REFERENCES groups(id) ON DELETE CASCADE`
- `app_id text NOT NULL REFERENCES apps(id) ON DELETE CASCADE`
- `granted_by uuid REFERENCES principals(id)`
- `granted_at timestamptz NOT NULL DEFAULT now()`
- **Keys/Indexes**: `PK (group_id, app_id)`, `group_app_access_granted (granted_at, group_id, app_id)`, `group_app_access_app_idx (app_id, group_id)`.

### `group_resource_grants` (`2018_groups.sql:33-43`)
Group-level resource operation grants.
- `group_id text NOT NULL REFERENCES groups(id) ON DELETE CASCADE`
- `resource_id text NOT NULL REFERENCES resources(id) ON DELETE CASCADE`
- `operation text NOT NULL` (note: no SQL CHECK constraint on `operation`, unlike `app_resource_grants` and `user_resource_grants`)
- `granted_by uuid REFERENCES principals(id)`
- `granted_at timestamptz NOT NULL DEFAULT now()`
- **Keys/Indexes**: `PK (group_id, resource_id, operation)`, `group_resource_grants_granted`, `group_resource_grants_res_op_idx`.

---

## Area: Access (Sessions, Login Flows, Operator Tokens)

### `sessions` (`1000_access.sql:4-19`, `1001_sessions_revoked_index.sql:3`)
Server-side host-bound cookie sessions (token stored as SHA-256 hex digest).
- `id uuid PK`
- `token_hash text NOT NULL UNIQUE`
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `kind text NOT NULL CHECK (kind IN ('management', 'app', 'preview'))`
- `app_id text REFERENCES apps(id) ON DELETE CASCADE`
- `host text NOT NULL`
- `csrf_token text NOT NULL`
- `created_at timestamptz NOT NULL DEFAULT now()`
- `expires_at timestamptz NOT NULL`
- `last_seen_at timestamptz NOT NULL DEFAULT now()`
- `revoked_at timestamptz`
- **Invariants**: `CHECK ((kind = 'app') = (app_id IS NOT NULL) OR kind = 'preview')`.
- **Indexes**: `sessions_expires_at (expires_at)`, `sessions_principal (principal_id)`, partial `sessions_revoked_at (revoked_at) WHERE revoked_at IS NOT NULL`.

### `login_flows` (`1000_access.sql:22-35`)
Single-use OIDC PKCE login state rows (consumed with `DELETE ... RETURNING`).
- `state_hash text PK`
- `binding_hash text NOT NULL`
- `nonce text NOT NULL`
- `pkce_verifier text NOT NULL`
- `return_to text NOT NULL`
- `host text NOT NULL`
- `kind text NOT NULL CHECK (kind IN ('management', 'app'))`
- `app_id text`
- `created_at timestamptz NOT NULL DEFAULT now()`
- `expires_at timestamptz NOT NULL`
- **Indexes**: `login_flows_expires_at (expires_at)`.

### `operator_tokens` (`2032_operator_tokens.sql:5-21`)
Scoped operator bearer tokens (`kko_...`) for management-origin automation and CLI.
- `id uuid PK`
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `name text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 80)`
- `token_prefix text NOT NULL UNIQUE CHECK (token_prefix ~ '^kko_[A-Za-z0-9_-]{8}$')`
- `secret_hash text NOT NULL CHECK (secret_hash ~ '^[0-9a-f]{64}$')`
- `scopes text[] NOT NULL CHECK (cardinality(scopes) >= 1)`
- `expires_at timestamptz NOT NULL`
- `revoked_at timestamptz`
- `last_used_at timestamptz`
- `created_by uuid REFERENCES principals(id)`
- `created_at timestamptz NOT NULL DEFAULT now()`
- **Indexes**: `operator_tokens_principal_created (principal_id, created_at DESC, id DESC)`, `operator_tokens_expires_at (expires_at)`, partial `operator_tokens_revoked_at (revoked_at) WHERE revoked_at IS NOT NULL`.

---

## Area: Releases (Frontend Releases, Public Egress, Previews)

### `releases` (`1100_releases.sql:5-22`, `1101_release_activation.sql:4`, `1102_release_last_activation.sql:6`)
Frontend archive upload records and lifecycle state.
- `upload_id uuid PK`
- `app_id text NOT NULL REFERENCES apps(id) ON DELETE CASCADE`
- `release_id text`
- `state text NOT NULL CHECK (state IN ('staged', 'validated', 'retired', 'rejected'))`
- `manifest jsonb`
- `file_count integer`
- `unpacked_bytes bigint`
- `archive_sha256 text`
- `reason text`
- `uploaded_by uuid REFERENCES principals(id) ON DELETE SET NULL`
- `created_at timestamptz NOT NULL DEFAULT now()`
- `validated_at timestamptz`
- `retired_at timestamptz`
- `activated_at timestamptz` (first activation; gates `/_r/<release>/` serving; `1101`)
- `last_activated_at timestamptz` (latest activation including rollbacks; `1102`)
- **Invariants**: `CHECK (state = 'rejected' OR release_id IS NOT NULL)`. Partial `UNIQUE INDEX releases_app_release (app_id, release_id) WHERE state <> 'rejected'`. Index `releases_app_upload (app_id, upload_id DESC)`.

### `public_egress` (`1100_releases.sql:25-30`)
Anonymous static-file transfer byte totals per app per UTC month.
- `app_id text NOT NULL REFERENCES apps(id) ON DELETE CASCADE`
- `month date NOT NULL`
- `bytes bigint NOT NULL DEFAULT 0 CHECK (bytes >= 0)`
- **Keys**: `PK (app_id, month)`.

### `preview_tokens` (`1100_releases.sql:34-41`)
Single-use 60-second preview exchange tokens (stored as SHA-256 hex digest).
- `token_hash text PK`
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `app_id text NOT NULL REFERENCES apps(id) ON DELETE CASCADE`
- `release_id text NOT NULL`
- `expires_at timestamptz NOT NULL`
- `used_at timestamptz`

### `preview_access` (`1100_releases.sql:43-51`)
Active 30-minute operator preview sessions opened after token exchange.
- `access_hash text PK`
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `app_id text NOT NULL REFERENCES apps(id) ON DELETE CASCADE`
- `release_id text NOT NULL`
- `created_at timestamptz NOT NULL DEFAULT now()`
- `expires_at timestamptz NOT NULL`
- **Indexes**: `preview_access_release (release_id, expires_at)`.

---

## Area: Resources (Requests, Ledger, Budgets, Connections, Guardrails, Prompts, Routes, Ingest, Threads, Responses, MCP Upstreams)

### `resource_requests` (`2000_resources.sql:5-20`, `2004`, `2013`, `2017`, `2028`, `2031`)
Metadata-only log of resource and gateway calls (never prompts, results, rows, or model text).
- `id uuid PK`
- `app_id text NOT NULL`
- `release text`
- `principal_id uuid NOT NULL`
- `resource_id text NOT NULL`
- `resource_revision integer`
- `operation text NOT NULL`
- `outcome text NOT NULL`
- `native_finish_reason text CHECK (native_finish_reason ~ '^[A-Za-z0-9_]{1,64}$')` (`2004`)
- `api_key_id uuid REFERENCES api_keys(id) ON DELETE SET NULL` (`2013`)
- `route_id text` (`2031`)
- `parent_request_id uuid` (`2031`)
- `started_at timestamptz NOT NULL DEFAULT now()`
- `finished_at timestamptz`
- `duration_ms bigint`
- **Indexes**: `resource_requests_app (app_id, id)`, `resource_requests_started (started_at)`, partial `resource_requests_api_key (api_key_id, started_at DESC) WHERE api_key_id IS NOT NULL` (`resource_requests_api_key_idx` from `2017` dropped in `2028`), partial `resource_requests_parent_idx (parent_request_id) WHERE parent_request_id IS NOT NULL` (`2031`).

### `app_budgets` (`2000_resources.sql:23-31`)
Per-app monthly UTC allowance and concurrency limit. No row means no paid work allowed.
- `app_id text PK REFERENCES apps(id) ON DELETE CASCADE`
- `token_limit bigint NOT NULL CHECK (token_limit >= 0)`
- `cost_limit_micros bigint CHECK (cost_limit_micros >= 0)` (NULL = no monetary cap)
- `max_concurrent integer NOT NULL CHECK (max_concurrent > 0)`
- `updated_by uuid REFERENCES principals(id)`
- `updated_at timestamptz NOT NULL DEFAULT now()`

### `principal_budgets` (`2017_usage_quotas.sql:7-15`)
Optional per-principal monthly token and microdollar cap within an app.
- `app_id text NOT NULL REFERENCES apps(id) ON DELETE CASCADE`
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `token_limit bigint NOT NULL CHECK (token_limit >= 0)`
- `cost_limit_micros bigint CHECK (cost_limit_micros IS NULL OR cost_limit_micros >= 0)`
- `updated_by uuid REFERENCES principals(id)`
- `updated_at timestamptz NOT NULL DEFAULT now()`
- **Keys**: `PK (app_id, principal_id)`.

### `paid_operations` (`2000_resources.sql:33-57`, `2003`, `2007`, `2009`, `2017`, `2029`)
Durable hold/settle/release/unresolved ledger for paid operations.
- `request_id uuid PK REFERENCES resource_requests(id)`
- `app_id text NOT NULL`
- `principal_id uuid NOT NULL`
- `resource_id text NOT NULL`
- `resource_revision integer NOT NULL`
- `operation text NOT NULL CHECK (operation IN ('model.generate', 'model.embed', 'model.decide', 'search.query'))` (`2007`)
- `period date NOT NULL`
- `state text NOT NULL CHECK (state IN ('reserved', 'dispatched', 'settled', 'released_no_charge', 'unresolved'))`
- `est_tokens bigint NOT NULL`
- `est_cost_micros bigint`
- `input_tokens bigint`
- `output_tokens bigint`
- `cost_micros bigint`
- `unresolved_reason text`
- `reserved_at timestamptz NOT NULL DEFAULT now()`
- `dispatched_at timestamptz`
- `finished_at timestamptz`
- `reconciled_by uuid REFERENCES principals(id)`
- `reconcile_reason text`
- `reconciled_at timestamptz`
- **Indexes**: partial `paid_operations_open (app_id, state) WHERE state IN ('reserved', 'dispatched', 'unresolved')`, `paid_operations_state (state, request_id)` (`2009`), partial `paid_operations_principal_period_idx (app_id, principal_id, period) WHERE state IN ('settled', 'reserved', 'dispatched', 'unresolved')` (`2017`). (`paid_operations_period` from `2000` was dropped in `2029`.)

### `paid_app_period_totals` (`2011_paid_app_period_totals.sql:6-13`)
Materialized settled totals per `(app_id, period)` updated atomically in the same CTE as `paid_operations -> settled`. Replaces dropped `paid_period_totals` (`2010`).
- `app_id text NOT NULL`
- `period date NOT NULL`
- `settled_tokens bigint NOT NULL`
- `settled_cost_micros bigint NOT NULL`
- **Keys/Indexes**: `PK (app_id, period)`, `paid_app_period_totals_period (period)`.

### `idempotency_keys` (`2000_resources.sql:62-71`, `2008`)
Replay/deduplication records per `(app_id, principal_id, key_hash)`.
- `app_id text NOT NULL`
- `principal_id uuid NOT NULL`
- `key_hash text NOT NULL`
- `request_hash text NOT NULL`
- `request_id uuid NOT NULL`
- `expires_at timestamptz NOT NULL`
- **Keys/Indexes**: `PK (app_id, principal_id, key_hash)`, `idempotency_keys_expiry (expires_at)`, `idempotency_keys_request (request_id)`.

### `app_corpus_grants` (`2000_resources.sql:75-82`, `2012`)
- `app_id text NOT NULL REFERENCES apps(id) ON DELETE CASCADE`
- `resource_id text NOT NULL REFERENCES resources(id) ON DELETE CASCADE`
- `corpus text NOT NULL`
- `granted_by uuid REFERENCES principals(id)`
- `granted_at timestamptz NOT NULL DEFAULT now()`
- **Keys/Indexes**: `PK (app_id, resource_id, corpus)`, `app_corpus_grants_resource (resource_id, corpus, app_id)`.

### `user_corpus_grants` (`2000_resources.sql:84-91`, `2012`)
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `resource_id text NOT NULL REFERENCES resources(id) ON DELETE CASCADE`
- `corpus text NOT NULL`
- `granted_by uuid REFERENCES principals(id)`
- `granted_at timestamptz NOT NULL DEFAULT now()`
- **Keys/Indexes**: `PK (principal_id, resource_id, corpus)`, `user_corpus_grants_resource (resource_id, corpus, principal_id)`.

### `group_corpus_grants` (`2018_groups.sql:45-54`)
- `group_id text NOT NULL REFERENCES groups(id) ON DELETE CASCADE`
- `resource_id text NOT NULL REFERENCES resources(id) ON DELETE CASCADE`
- `corpus text NOT NULL CHECK (char_length(corpus) BETWEEN 1 AND 64)`
- `granted_by uuid REFERENCES principals(id)`
- `granted_at timestamptz NOT NULL DEFAULT now()`
- **Keys/Indexes**: `PK (group_id, resource_id, corpus)`, `group_corpus_grants_res_corpus_idx (resource_id, corpus, group_id)`.

### `document_grants` (`2000_resources.sql:93-101`, `2012`)
Per-document read grants for restricted corpus documents.
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `resource_id text NOT NULL REFERENCES resources(id) ON DELETE CASCADE`
- `corpus text NOT NULL`
- `document_id text NOT NULL`
- `granted_by uuid REFERENCES principals(id)`
- `granted_at timestamptz NOT NULL DEFAULT now()`
- **Keys/Indexes**: `PK (principal_id, resource_id, corpus, document_id)`, `document_grants_resource (resource_id, corpus, principal_id, document_id)`.

### `connections` (`2001_connections.sql:6-20`, `2002`, `2005`, `2006`, `2007`)
Vendor endpoint definitions for model and search resources.
- `id text PK CHECK (id ~ '^[a-z][a-z0-9-]{1,39}$')`
- `display_name text NOT NULL`
- `protocol text NOT NULL CHECK (protocol IN ('openai_compatible', 'bedrock', 'anthropic', 'gemini', 'cohere', 'qdrant', 'opensearch', 'elasticsearch', 'chroma', 'weaviate', 'milvus', 'pinecone', 'redis', 'azure_ai_search', 'bedrock_kb', 'vertex_ai_search'))` (`2007`)
- `preset text`
- `base_url text`
- `region text`
- `api_version text`
- `auth jsonb NOT NULL DEFAULT '{"kind": "none"}'::jsonb` (stores `SecretRef`, never secret value)
- `allow_private_network boolean NOT NULL DEFAULT false`
- `enabled boolean NOT NULL DEFAULT true`
- `created_by uuid REFERENCES principals(id)`
- `created_at timestamptz NOT NULL DEFAULT now()`
- `updated_at timestamptz NOT NULL DEFAULT now()`

### `guardrail_policies` (`2014_guardrails.sql:4-18`, `2025_guardrail_policy_generation.sql:22-24`)
Configured input/output guardrail policies (global when `app_id IS NULL`).
- `id text PK CHECK (id ~ '^[a-z0-9][a-z0-9_-]{0,63}$')`
- `display_name text NOT NULL CHECK (char_length(display_name) BETWEEN 1 AND 80)`
- `app_id text REFERENCES apps(id) ON DELETE CASCADE`
- `stage text NOT NULL CHECK (stage IN ('input', 'output', 'both'))`
- `action text NOT NULL CHECK (action IN ('block', 'redact', 'audit'))`
- `priority integer NOT NULL DEFAULT 100 CHECK (priority BETWEEN 0 AND 10000)`
- `enabled boolean NOT NULL DEFAULT true`
- `rules jsonb NOT NULL`
- `hit_limit jsonb`
- `created_by uuid REFERENCES principals(id)`
- `created_at timestamptz NOT NULL DEFAULT now()`
- `updated_at timestamptz NOT NULL DEFAULT now()`
- **Indexes**: `guardrail_policies_scope (enabled, app_id, priority, id)`.
- **Trigger (`2025`)**: `guardrail_policy_generation_changed AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON guardrail_policies FOR EACH STATEMENT EXECUTE FUNCTION advance_guardrail_policy_generation()`.

### `guardrail_policy_generation` (`2025_guardrail_policy_generation.sql:4-8`)
Singleton cache-invalidation version counter incremented by the `guardrail_policies` trigger.
- `id bigint PK CHECK (id = 1)`
- `generation bigint NOT NULL CHECK (generation >= 0)` (seeded with `(1, 0)`)

### `guardrail_hits` (`2014_guardrails.sql:20-34`, `2031`)
Metadata-only guardrail match records (never stores prompt or completion text).
- `id uuid PK`
- `policy_id text NOT NULL REFERENCES guardrail_policies(id) ON DELETE CASCADE`
- `request_id uuid`
- `app_id text NOT NULL REFERENCES apps(id) ON DELETE CASCADE`
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `api_key_id uuid REFERENCES api_keys(id) ON DELETE SET NULL`
- `stage text NOT NULL CHECK (stage IN ('input', 'output'))`
- `rule_kind text NOT NULL`
- `action text NOT NULL CHECK (action IN ('block', 'redact', 'audit'))`
- `match_count integer NOT NULL CHECK (match_count >= 1)`
- `created_at timestamptz NOT NULL DEFAULT now()`
- **Indexes**: `guardrail_hits_window (policy_id, principal_id, app_id, created_at DESC)`, `guardrail_hits_created (created_at DESC, id DESC)`, partial `guardrail_hits_request_idx (request_id, created_at, id) WHERE request_id IS NOT NULL` (`2031`).

### `guardrail_locks` (`2014_guardrails.sql:36-49`)
Rolling lockouts applied when `hit_limit` threshold is reached.
- `id uuid PK`
- `policy_id text NOT NULL REFERENCES guardrail_policies(id) ON DELETE CASCADE`
- `app_id text NOT NULL REFERENCES apps(id) ON DELETE CASCADE`
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `reason text NOT NULL`
- `locked_until timestamptz NOT NULL`
- `cleared_at timestamptz`
- `cleared_by uuid REFERENCES principals(id)`
- `created_at timestamptz NOT NULL DEFAULT now()`
- **Indexes**: partial `guardrail_locks_active (principal_id, app_id, locked_until DESC) WHERE cleared_at IS NULL`.

### `prompts` (`2015_prompts.sql:3-15`)
Versioned prompt template headers (global when `app_id IS NULL`).
- `id text PK CHECK (id ~ '^[a-z0-9][a-z0-9_-]{0,63}$')`
- `display_name text NOT NULL CHECK (char_length(display_name) BETWEEN 1 AND 80)`
- `description text NOT NULL DEFAULT '' CHECK (char_length(description) <= 500)`
- `app_id text REFERENCES apps(id) ON DELETE CASCADE`
- `tags text[] NOT NULL DEFAULT ARRAY[]::text[]`
- `current_version integer NOT NULL CHECK (current_version >= 1)`
- `enabled boolean NOT NULL DEFAULT true`
- `created_by uuid REFERENCES principals(id)`
- `created_at timestamptz NOT NULL DEFAULT now()`
- `updated_at timestamptz NOT NULL DEFAULT now()`
- **Indexes**: `prompts_scope (app_id, enabled, id)`.

### `prompt_revisions` (`2015_prompts.sql:17-28`)
Immutable prompt template revisions.
- `prompt_id text NOT NULL REFERENCES prompts(id) ON DELETE CASCADE`
- `version integer NOT NULL CHECK (version >= 1)`
- `system_template text NOT NULL DEFAULT ''`
- `user_template text NOT NULL DEFAULT ''`
- `variables jsonb NOT NULL DEFAULT '[]'::jsonb`
- `default_model text`
- `default_max_tokens integer CHECK (default_max_tokens IS NULL OR default_max_tokens >= 1)`
- `created_by uuid REFERENCES principals(id)`
- `created_at timestamptz NOT NULL DEFAULT now()`
- **Keys**: `PK (prompt_id, version)`.

### `model_routes` (`2016_model_routes.sql:4-15`, `2033_route_lowest_latency.sql:5-10`)
Model routing aliases across granted model resources.
- `id text PK CHECK (id ~ '^[a-z0-9][a-z0-9_-]{0,63}$')`
- `display_name text NOT NULL CHECK (char_length(display_name) BETWEEN 1 AND 80)`
- `app_id text REFERENCES apps(id) ON DELETE CASCADE`
- `strategy text NOT NULL CHECK (strategy IN ('failover', 'weighted', 'lowest_latency'))` (`2033`)
- `targets jsonb NOT NULL`
- `enabled boolean NOT NULL DEFAULT true`
- `created_by uuid REFERENCES principals(id)`
- `created_at timestamptz NOT NULL DEFAULT now()`
- `updated_at timestamptz NOT NULL DEFAULT now()`
- **Indexes**: `model_routes_scope (enabled, app_id, id)`.

### `corpus_mutable_stores` (`2019_corpus_ingest.sql:5-11`)
Exclusive ownership lock binding a physical `(store_system_id, store_database, store_schema)` to one resource for runtime ingest.
- `store_system_id bigint NOT NULL`
- `store_database text NOT NULL`
- `store_schema text NOT NULL`
- `resource_id text NOT NULL REFERENCES resources(id) ON DELETE CASCADE`
- **Keys**: `PK (store_system_id, store_database, store_schema)`.

### `corpus_document_generations` (`2019_corpus_ingest.sql:13-19`)
Monotonic generation fence per ingested document.
- `resource_id text NOT NULL REFERENCES resources(id) ON DELETE CASCADE`
- `corpus text NOT NULL`
- `document_id text NOT NULL`
- `generation bigint NOT NULL DEFAULT 0`
- **Keys**: `PK (resource_id, corpus, document_id)`.

### `corpus_ingest_jobs` (`2019_corpus_ingest.sql:21-52`)
Durable runtime document ingestion jobs separating embedding billing from vector persistence.
- `request_id uuid PK REFERENCES paid_operations(request_id) ON DELETE CASCADE`
- `resource_id text NOT NULL REFERENCES resources(id) ON DELETE CASCADE`
- `resource_revision integer NOT NULL`
- `store_system_id bigint NOT NULL`, `store_database text NOT NULL`, `store_schema text NOT NULL`
- `doc_generation bigint NOT NULL`
- `app_id text NOT NULL`, `corpus text NOT NULL`, `corpus_title text`
- `embedding_resource text NOT NULL`, `embedding_model text NOT NULL`, `model_version text NOT NULL`, `dimension integer NOT NULL`
- `document_id text NOT NULL`, `title text NOT NULL`, `source_ref text NOT NULL`
- `visibility text NOT NULL CHECK (visibility IN ('corpus', 'restricted'))`
- `chunks_count integer NOT NULL CHECK (chunks_count > 0)`
- `state text NOT NULL CHECK (state IN ('pending', 'embedded', 'committed', 'failed'))`
- `pending_chunks jsonb`, `pending_vectors jsonb`, `usage_json jsonb`
- `error_code text`, `error_message text`
- `updated_at timestamptz NOT NULL DEFAULT now()`
- **Indexes**: partial `corpus_ingest_jobs_pending_idx (updated_at) WHERE state IN ('pending', 'embedded')`.

### `corpus_document_deletions` (`2019_corpus_ingest.sql:54-65`)
Destination-bound tombstones for deleted corpus documents.
- `resource_id text NOT NULL REFERENCES resources(id) ON DELETE CASCADE`
- `resource_revision integer NOT NULL`
- `store_system_id bigint NOT NULL`, `store_database text NOT NULL`, `store_schema text NOT NULL`
- `corpus text NOT NULL`, `document_id text NOT NULL`
- `grants_removed bigint NOT NULL DEFAULT 0`
- `requested_at timestamptz NOT NULL DEFAULT now()`
- **Keys**: `PK (resource_id, corpus, document_id)`.

### `threads` (`2020_threads.sql:9-27`)
Opt-in persisted conversation threads owned by `(app_id, principal_id)`.
- `id uuid PK`
- `app_id text NOT NULL REFERENCES apps(id) ON DELETE CASCADE`
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND 200)`
- `system_prompt text`
- `default_model text`
- `active_turn_id uuid`
- `active_turn_expires_at timestamptz`
- `created_at timestamptz NOT NULL DEFAULT now()`
- `updated_at timestamptz NOT NULL DEFAULT now()`
- **Invariants**: `CHECK ((active_turn_id IS NULL) = (active_turn_expires_at IS NULL))`.
- **Indexes**: `threads_owner_updated_idx (app_id, principal_id, updated_at DESC, id DESC)`, `threads_updated_at_idx (updated_at)`.

### `thread_messages` (`2020_threads.sql:29-55`, `2026_drop_redundant_thread_index.sql:10`)
Ordered branching messages within a thread (always storage-redacted).
- `id uuid PK`
- `thread_id uuid NOT NULL REFERENCES threads(id) ON DELETE CASCADE`
- `parent_id uuid`
- `seq integer NOT NULL CHECK (seq >= 0)`
- `role text NOT NULL CHECK (role IN ('user', 'assistant'))`
- `content text NOT NULL`
- `request_id uuid`, `resource_id text`, `finish_reason text`
- `input_tokens bigint CHECK (input_tokens IS NULL OR input_tokens >= 0)`
- `output_tokens bigint CHECK (output_tokens IS NULL OR output_tokens >= 0)`
- `created_at timestamptz NOT NULL DEFAULT now()`
- **Invariants**: `UNIQUE (thread_id, seq)`, `UNIQUE (thread_id, id)`, `CHECK (parent_id IS NULL OR parent_id <> id)`, `FOREIGN KEY (thread_id, parent_id) REFERENCES thread_messages (thread_id, id) ON DELETE CASCADE`.
- **Indexes**: partial `thread_messages_parent_idx (parent_id) WHERE parent_id IS NOT NULL`. (`thread_messages_thread_seq_idx` dropped in `2026` as redundant with `UNIQUE (thread_id, seq)`.)

### `responses` (`2022_responses.sql:5-47`, `2030_drop_unused_responses_owner_created_index.sql:13`)
Opt-in persisted `/v1/responses` state with bounded chaining and generation fencing.
- `id uuid PK`
- `app_id text NOT NULL REFERENCES apps(id) ON DELETE CASCADE`
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `api_key_id uuid REFERENCES api_keys(id) ON DELETE SET NULL`
- `request_id uuid NOT NULL`
- `previous_response_id uuid`
- `chain_depth int NOT NULL CHECK (chain_depth BETWEEN 1 AND 64)`
- `threads_generation bigint NOT NULL`
- `status text NOT NULL CHECK (status IN ('completed', 'incomplete', 'failed'))`
- `model text NOT NULL`, `resource_id text NOT NULL`, `finish_reason text`, `instructions text`
- `input_items jsonb NOT NULL`, `output_items jsonb NOT NULL`, `tools jsonb NOT NULL DEFAULT '[]'`
- `tool_choice jsonb`, `parallel_tool_calls boolean`, `max_output_tokens int NOT NULL`
- `text_format jsonb`, `reasoning jsonb`, `metadata jsonb NOT NULL DEFAULT '{}'`, `usage jsonb NOT NULL`
- `incomplete_details jsonb`, `error jsonb`
- `created_at timestamptz NOT NULL DEFAULT now()`
- **Invariants**: `CHECK (previous_response_id IS NULL OR previous_response_id <> id)`, `UNIQUE (app_id, principal_id, id)`, `FOREIGN KEY (app_id, principal_id, previous_response_id) REFERENCES responses (app_id, principal_id, id) ON DELETE SET NULL (previous_response_id)`.
- **Indexes**: partial `responses_prev_idx (app_id, principal_id, previous_response_id) WHERE previous_response_id IS NOT NULL`, `responses_created_at_idx (created_at)`. (`responses_owner_created_idx` dropped in `2030`.)

### `mcp_upstreams` (`2023_mcp_upstreams.sql:6-16`, `2024_mcp_upstream_tools.sql:7`, `2027_mcp_upstream_protocol_version.sql:7`)
Registered external MCP servers.
- `id text PK`
- `display_name text NOT NULL`
- `endpoint_url text NOT NULL`
- `auth jsonb NOT NULL DEFAULT '{"kind":"none"}'::jsonb`
- `allow_private_network boolean NOT NULL DEFAULT false`
- `enabled boolean NOT NULL DEFAULT false` (`CHECK (enabled = false)` from `2023` dropped in `2024`)
- `negotiated_protocol_version text` (`2027`)
- `created_by uuid NOT NULL REFERENCES principals(id)`
- `created_at timestamptz NOT NULL DEFAULT now()`
- `updated_at timestamptz NOT NULL DEFAULT now()`

### `mcp_upstream_tools` (`2024_mcp_upstream_tools.sql:9-25`)
Pinned upstream MCP tool definitions with SHA-256 approval fence.
- `upstream_id text NOT NULL REFERENCES mcp_upstreams(id) ON DELETE CASCADE`
- `tool_name text NOT NULL`
- `title text`, `description text NOT NULL DEFAULT ''`, `input_schema jsonb NOT NULL`, `annotations jsonb`
- `definition_sha256 text NOT NULL`
- `approved boolean NOT NULL DEFAULT false`, `approved_sha256 text`, `approved_by uuid REFERENCES principals(id)`, `approved_at timestamptz`
- `last_discovered_at timestamptz NOT NULL DEFAULT now()`
- `removed_upstream boolean NOT NULL DEFAULT false`
- **Keys/Indexes**: `PK (upstream_id, tool_name)`, `mcp_upstream_tools_approved (upstream_id, approved)`.

### `app_mcp_tool_grants` (`2024_mcp_upstream_tools.sql:27-36`)
- `app_id text NOT NULL REFERENCES apps(id) ON DELETE CASCADE`
- `upstream_id text NOT NULL`, `tool_name text NOT NULL`
- `granted_by uuid NOT NULL REFERENCES principals(id)`, `created_at timestamptz NOT NULL DEFAULT now()`
- **Keys/Indexes**: `PK (app_id, upstream_id, tool_name)`, `FK (upstream_id, tool_name) -> mcp_upstream_tools ON DELETE CASCADE`, `app_mcp_tool_grants_tool (upstream_id, tool_name)`.

### `user_mcp_tool_grants` (`2024_mcp_upstream_tools.sql:38-47`)
- `principal_id uuid NOT NULL REFERENCES principals(id) ON DELETE CASCADE`
- `upstream_id text NOT NULL`, `tool_name text NOT NULL`
- `granted_by uuid NOT NULL REFERENCES principals(id)`, `created_at timestamptz NOT NULL DEFAULT now()`
- **Keys/Indexes**: `PK (principal_id, upstream_id, tool_name)`, `FK (upstream_id, tool_name) -> mcp_upstream_tools ON DELETE CASCADE`, `user_mcp_tool_grants_tool (upstream_id, tool_name)`.

### `group_mcp_tool_grants` (`2024_mcp_upstream_tools.sql:49-58`)
- `group_id text NOT NULL REFERENCES groups(id) ON DELETE CASCADE`
- `upstream_id text NOT NULL`, `tool_name text NOT NULL`
- `granted_by uuid NOT NULL REFERENCES principals(id)`, `created_at timestamptz NOT NULL DEFAULT now()`
- **Keys/Indexes**: `PK (group_id, upstream_id, tool_name)`, `FK (upstream_id, tool_name) -> mcp_upstream_tools ON DELETE CASCADE`, `group_mcp_tool_grants_tool (upstream_id, tool_name)`.
