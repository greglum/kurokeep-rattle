# Glossary

Use these words in code, docs, API paths and commit messages. Do not invent synonyms.

## Who

| Term | Meaning |
| --- | --- |
| Operator | A person who administers the keep through the console or admin API |
| Principal | Whoever a request is charged to: a signed-in user, or the owner of a key |
| Group | A set of principals, optionally synced from the identity provider |
| App | An internal application registered with the keep. It has its own origin, grants and releases |
| Key | A virtual API key (`kkp_...`) bound to a principal and an app, with scopes and limits |

## What is governed

| Term | Meaning |
| --- | --- |
| Resource | Anything the keep brokers access to. Every resource has a kind, a name and a connection |
| Kind | The category of a resource. See the table below |
| Connector | The code that speaks one vendor's protocol for one kind (for example the Anthropic model connector) |
| Connection | One configured endpoint plus its sealed credential, used by a connector |
| Route | A named alias that resolves to one or more model resources by failover order or weight |
| Upstream | An external MCP server whose tools the keep re-exposes under its own policy |

### Kinds

| Kind | Brokers | Example connectors |
| --- | --- | --- |
| `model` | Text and multimodal generation | OpenAI, Anthropic, Gemini, Bedrock, Azure OpenAI, Mistral, Cohere, any OpenAI-compatible endpoint |
| `embedder` | Embedding vectors | OpenAI, Cohere, Gemini, Bedrock, local OpenAI-compatible |
| `vector` | Similarity search over stored vectors | pgvector, Qdrant, Chroma, Milvus, Pinecone, Weaviate, Elasticsearch, Redis |
| `search` | Managed keyword or hybrid search | Managed search services |
| `sql` | Read-only SQL | PostgreSQL, MySQL, SQL Server |
| `blob` | Object storage | S3-compatible, Azure Blob, Google Cloud Storage, local disk |
| `tool` | Callable functions | MCP upstreams, HTTP functions |
| `guard` | Content checks | Built-in scanners, external moderation services |

`blob` and `guard` are new in this rebuild. Kurokeep `v0.5` has no such kinds; its guardrails are built in.

## How access is decided

| Term | Meaning |
| --- | --- |
| Grant | A rule that lets a principal or group use a resource through an app |
| Scope | An operation a key may perform (for example `model.generate`, `sql.query`) |
| Authorize | The single decision that checks app access, the grant and the key scope. It fails closed |
| Limit | A ceiling on requests per minute, tokens per minute or spend per month |

## Money

| Term | Meaning |
| --- | --- |
| Microdollar | One millionth of a US dollar. All money is an integer count of these |
| Ledger | The durable record of holds and settlements |
| Hold | An amount reserved before a request is dispatched. Idempotent by request id |
| Settle | Replacing a hold with the actual cost after the vendor responds |
| Release | Returning an unused hold. (Also the name of a frontend build; context decides) |
| Reconcile | Repairing holds left open by a crash, at startup and shutdown |

## Content

| Term | Meaning |
| --- | --- |
| Guardrail | A check on input or output: redaction, card numbers, injection patterns, custom patterns |
| Prompt | A stored, versioned template with `{{var}}` slots |
| Thread | An opt-in stored conversation |
| Corpus | Documents loaded into a vector resource |
| Ingest | Splitting, embedding and storing documents into a corpus |

## Hosting

| Term | Meaning |
| --- | --- |
| Release | An immutable, content-addressed build of an app's frontend |
| Activate | Making one release live by compare-and-set |
| Rollback | Activating an earlier release |
| Console | The operator's web UI |
| Workbench | The built-in app for trying resources |

## Records

| Term | Meaning |
| --- | --- |
| Audit | The append-only log of who did what |
| Usage | Per-request token, cost and latency records |
