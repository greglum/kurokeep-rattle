# Kurokeep Vendor Connectors (Parity Spec)

Source commit: `bc347fc99895fa6383f613ebb22f6578591220cd` (`../kuro-keep/crates/resources/src/`).

All HTTP connectors send requests through `kurokeep_egress::Pinned` (no redirects, no retries, no ambient proxy) and attach W3C `traceparent` / `tracestate` headers when telemetry is enabled or an inbound trace was inherited (`crates/resources/src/model/auth.rs:64-90`). Credentials are resolved under `connection_secrets_dir` or `env:KUROKEEP_CONN_*` / `env:MW_CONN_*` (`crates/resources/src/connection/secrets.rs:34`).

---

## Model & Embedder Connectors (`kind = model`, `model.generate`, `model.decide`, `model.embed`)

| Protocol | Presets | Vendor API / Version | Endpoints Called | Auth Method | Streaming Behavior | Source |
| --- | --- | --- | --- | --- | --- | --- |
| `openai_compatible` | `openai`, `azure_openai`, `ollama`, `vllm`, `hf_tgi` (generate only), `hf_tei` (embed only), or custom | OpenAI Chat Completions & Embeddings (optional `?api-version=` query for Azure OpenAI) | `POST {base}/chat/completions`, `POST {base}/embeddings` | `none`, `bearer` (`Authorization: Bearer`), or `api_key_header` (`api-key` default for Azure OpenAI). `openai` requires `bearer`. | Generate sends `stream: true` and `stream_options: { include_usage: true }`, parses SSE deltas until final usage/done. Uses `max_completion_tokens` for `openai`/`azure_openai`, `max_tokens` for others. Embed is non-streaming JSON. | `crates/resources/src/model/openai.rs:1-85`, `crates/resources/src/connection/settings/presets.rs:39-67` |
| `anthropic` | `anthropic` | Anthropic Messages (`anthropic-version` header; default `2023-06-01`) | `POST {base}/v1/messages` | `api_key_header` (default `x-api-key`) | Always `stream: true` SSE. Parses `message_start`, `content_block_delta` (`text_delta`, tool deltas), `message_delta` (stop reason + cumulative output usage), `message_stop`. Emits usage only at `message_stop` when both counts arrived. Generate/decide only (no embeddings). | `crates/resources/src/model/anthropic.rs:1-60`, `crates/resources/src/connection/settings/presets.rs:69-75` |
| `gemini` | `gemini_api` | Gemini API (`v1beta` default) | `POST {base}/models/{model}:streamGenerateContent?alt=sse`, `POST {base}/models/{model}:batchEmbedContents` | `api_key_header` (default `x-goog-api-key`) | SSE stream with no end marker; last candidate carries `finishReason` (`STOP`, `MAX_TOKENS`, `SAFETY`, etc.) or `promptFeedback.blockReason`. Embed batches all inputs in one JSON call. | `crates/resources/src/model/gemini.rs:1-95`, `crates/resources/src/model/gemini_embed.rs:1-62` |
| `gemini` | `vertex_ai` | Vertex AI (`v1` or `v1beta1` project/location base path) | `POST {base}/publishers/google/models/{model}:streamGenerateContent?alt=sse`, `POST {base}/publishers/google/models/{model}:predict` | `bearer` (short-lived OAuth access token as static secret) | Generate streams SSE identically to Gemini API. Embed calls `:predict` **one input per HTTP request** (failure after first input is ambiguous). | `crates/resources/src/model/gemini.rs:1-95`, `crates/resources/src/model/gemini_embed.rs:64-80`, `crates/resources/src/connection/settings/presets.rs:84-88` |
| `cohere` | `cohere` | Cohere v2 | `POST {base}/v2/chat`, `POST {base}/v2/embed` | `bearer` | Generate sends `stream: true` SSE; reads `content-delta` and `message-end`. Bills `meta.billed_units` / `delta.usage.billed_units`. Sends `output_dimension` only for `embed-v{N}` with `N >= 4`. Tool calling is unsupported (`Shape::supports_tools` returns false). | `crates/resources/src/model/cohere.rs:1-155`, `crates/resources/src/connection/settings/presets.rs:90-95` |
| `bedrock` | inline `provider = "bedrock"` or `protocol = "bedrock"` | AWS Bedrock Runtime (`aws-sdk-bedrockruntime`, retries disabled) | `ConverseStream` (generate/decide), `InvokeModel` for Titan Text Embeddings V2 (embed) | **AWS SigV4** via AWS SDK default credential chain (EC2 instance role / host-vended `credential_process`; see `docs/BEDROCK-CREDENTIALS.md`). | `ConverseStream` event stream; emits `cachePoint` only for model IDs containing `anthropic.`. Embed invokes one input per call (`normalize: true`). Failure after first embed input is ambiguous. | `crates/resources/src/model/bedrock.rs:1-220`, `crates/resources/src/model/bedrock.rs:345-380` |
| `http_fixture` (dev only) | inline `provider = "http_fixture"` | Internal test fixture (`fixtures model`) | `POST {endpoint}/v1/generate`, `POST {endpoint}/v1/embed` | None (sends `x-request-hash` header); gated by `dev_fixture_providers` and local-only origins | NDJSON events (`delta`, `usage`, `done`, `error`). Embed is JSON. | `crates/resources/src/model/http_fixture.rs:1-60` |

**Note on embedder kind**: Kurokeep does not have a separate `embedder` resource kind in `resources.kind`; embeddings are served by `kind = model` resources with the `model.embed` capability (`crates/kernel/src/authz.rs:64`).

---

## Vector Connectors (`kind = vector`, `vector.search` / `search.query`)

| Protocol / Engine | API Version | Endpoint / Wire Protocol | Auth Method | Streaming | Source |
| --- | --- | --- | --- | --- | --- |
| `pgvector` (inline SQL pool) | PostgreSQL + pgvector | SQL query over resource's own PostgreSQL schema (`WHERE` visibility pre-filter) | Resource `database_url` `SecretRef` (`env:KUROKEEP_*`/`env:MW_*` or `/run/secrets` / `connection_secrets_dir`) | No | `crates/resources/src/search/pgvector.rs:1-45` |
| `qdrant` | Qdrant REST | `POST {base}/collections/{collection}/points/query` | `none`, `api_key_header` (default `api-key`), or `bearer` | No | `crates/resources/src/search/qdrant.rs:1-45`, `crates/resources/src/connection/settings/presets.rs:97-102` |
| `opensearch` | OpenSearch k-NN REST | `POST {base}/{index}/_search` (pre-filter inside k-NN clause; `faiss`/`lucene`) | `none`, `basic`, or `bearer` | No | `crates/resources/src/search/elastic.rs:1-40`, `crates/resources/src/connection/settings/presets.rs:104-108` |
| `elasticsearch` | Elasticsearch kNN REST | `POST {base}/{index}/_search` (top-level `knn.filter` pre-filter) | `none`, `api_key` (`Authorization: ApiKey`), `basic`, or `bearer` | No | `crates/resources/src/search/elastic.rs:1-40`, `crates/resources/src/connection/settings/presets.rs:110-114` |
| `chroma` | Chroma HTTP API v2 | `POST {base}/api/v2/tenants/{tenant}/databases/{database}/collections/{id}/query` | `none`, `api_key_header` (default `x-chroma-token`), or `bearer` | No | `crates/resources/src/search/chroma.rs:1-45`, `crates/resources/src/connection/settings/presets.rs:116-121` |
| `weaviate` | Weaviate REST search (preview >= 1.39; no GraphQL) | `POST {base}/v1/search/{collection}/near-vector` | `none` or `bearer` | No | `crates/resources/src/search/weaviate.rs:1-40`, `crates/resources/src/connection/settings/presets.rs:123-127` |
| `milvus` | Milvus REST API v2 | `POST {base}/v2/vectordb/entities/search` (parameterized `exprParams`) | `none` or `bearer` (`user:password` or API key) | No | `crates/resources/src/search/milvus.rs:1-45`, `crates/resources/src/connection/settings/presets.rs:129-133` |
| `pinecone` | Pinecone Data Plane (`X-Pinecone-Api-Version: 2026-07`) | `POST {index_host}/query` | `api_key_header` (default `api-key`, required) | No | `crates/resources/src/search/pinecone.rs:1-45`, `crates/resources/src/connection/settings/presets.rs:135-140` |
| `redis` | Redis query engine (RESP over TCP, `DIALECT 2`) | `FT.SEARCH {index} "(filter)=>[KNN k @{vector_field} $vec AS __mw_distance]" ... PARAMS ...` | `none` or `basic` (`AUTH user password`) | No | `crates/resources/src/search/redis.rs:1-45`, `crates/resources/src/connection/settings/presets.rs:142-146` |

---

## Managed Search Connectors (`kind = vector`, `search.query` only, paid)

Managed search sends query text instead of embeddings and is billed as a paid operation in `paid_operations` with a flat per-query price (`migrations/2007_search_managed.sql:1-16`).

| Protocol | API Version | Endpoint | Auth Method | Streaming | Source |
| --- | --- | --- | --- | --- | --- |
| `azure_ai_search` | Dated `api-version` (default `2026-04-01`; `YYYY-MM-DD` or `-preview`) | `POST {endpoint}/indexes('{index}')/docs/search.post.search?api-version=...` | `api_key_header` (default `api-key`) or `bearer` (Entra token) | No | `crates/resources/src/search/managed/azure.rs:1-45`, `crates/resources/src/connection/settings/presets.rs:149-154` |
| `bedrock_kb` | Bedrock Agent Runtime (`Retrieve`) | `POST {endpoint}/knowledgebases/{id}/retrieve` (endpoint restricted to regional AWS host, `-fips`, VPC endpoint, or loopback when `dev_fixture_providers=true`) | **AWS SigV4** (`service = "bedrock"`, `aws-sigv4`, cached until 5 min before expiry; `authorization`, `x-amz-date`, `x-amz-security-token`) | No | `crates/resources/src/search/managed/bedrock.rs:1-90`, `crates/resources/src/search/managed/sigv4.rs:1-99` |
| `vertex_ai_search` | Discovery Engine `v1` | `POST {engine}/servingConfigs/{id}:search` (`searchResultMode: CHUNKS`) | `bearer` (OAuth access token) | No | `crates/resources/src/search/managed/vertex.rs:1-50`, `crates/resources/src/connection/settings/presets.rs:161-165` |

---

## SQL Connectors (`kind = sql`, `sql.query`)

All SQL connectors bind typed parameters out of band, enforce row/byte/timeout limits, and roll back every transaction.

| Engine | Protocol / Driver | Read-Only & Cancellation Behavior | Auth Method | Streaming | Source |
| --- | --- | --- | --- | --- | --- |
| `postgres` | PostgreSQL wire (`sqlx`) | `READ ONLY` transaction, local `statement_timeout`, search path, rollback + session reset. On cancel/timeout, closes conn and sends `pg_cancel_backend(pid)` on a short-lived conn (5s timeout). | `database_url` `SecretRef` (`env:KUROKEEP_*`/`env:MW_*` or `/run/secrets` / `connection_secrets_dir`) | Row stream capped by `sql_max_rows` / `sql_max_bytes` (JSON response) | `crates/resources/src/sql/postgres.rs:1-60` |
| `mysql` (and MariaDB) | MySQL wire (`sqlx`) | Session `MAX_EXECUTION_TIME` (MySQL) or `max_statement_time` (MariaDB), `START TRANSACTION READ ONLY`, rollback. On cancel/timeout, closes conn and sends `KILL QUERY <id>` (5s timeout). DDL rejected at save. | `database_url` `SecretRef` | Row stream capped by `sql_max_rows` / `sql_max_bytes` (JSON response) | `crates/resources/src/sql/mysql.rs:1-60` |
| `sqlserver` (experimental, gated by `experimental_sqlserver`) | TDS (`tiberius`) | `SET LOCK_TIMEOUT`, `SET XACT_ABORT ON`, `BEGIN TRANSACTION`, rollback (`IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION`). No server read-only transaction or statement timeout; relies on SELECT-only login and save-time read check. Drops conn on timeout/cancel. | `database_url` `SecretRef` | Row stream capped by `sql_max_rows` / `sql_max_bytes` (JSON response) | `crates/resources/src/sql/mssql.rs:1-60` |

---

## Tool / MCP Upstream Connector (`mcp_upstreams`, `mcp.call`)

| Kind | Protocol Versions | Endpoint & Transport | Auth Method | Streaming | Source |
| --- | --- | --- | --- | --- | --- |
| `mcp_upstream` | Probes modern `2026-07-28` (`server/discover`), falls back to legacy `2025-11-25`, `2025-06-18`, or `2025-03-26` (`initialize` + `notifications/initialized`) | `POST {endpoint_url}` (Streamable HTTP only; no `GET` SSE stream, no resumption, no HTTP+SSE fallback, no redirects/retries/proxy; pinned DNS egress) | `none` or `bearer` (`env:KUROKEEP_CONN_*` / `env:MW_CONN_*` or file inside `connection_secrets_dir`). Caller key/session is never forwarded. | Reads bounded JSON or event-stream answers (up to `MAX_BYTES = 1 MiB` for discovery, `MAX_TOOLS = 200`, `MAX_PAGES = 20`). | `crates/resources/src/mcp_discovery/client.rs:1-99`, `docs/MCP-UPSTREAMS.md:15-76` |

---

## Not Implemented in Kurokeep

- **Blob storage connector (`kind = blob`)**: Listed in `kurokeep-rattle/docs/GLOSSARY.md`, but Kurokeep `bc347fc9` has no `blob` resource kind or connector (`resources.kind` CHECK allows only `sql`, `vector`, `model`).
- **External guard/moderation connector (`kind = guard`)**: Listed in `kurokeep-rattle/docs/GLOSSARY.md`, but Kurokeep `bc347fc9` only implements built-in linear-time regex/Luhn guardrails (`crates/resources/src/guardrails/`).
- **Generic HTTP function tool connector**: Tool calling only exposes governed internal tools (`sql__*`, `search__*`, `model__*`) and approved MCP upstream tools (`upstream__*`).
