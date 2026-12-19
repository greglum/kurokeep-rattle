# Roadmap

A milestone is done when its gate passes on a verified build (`bazel build`, no unproved modules).

| # | Milestone | Gate |
| --- | --- | --- |
| M0 | Toolchain | Pinned Rattle compiler bootstraps in the container. A verified TCP echo server runs. **Done 2026-12-19** |
| M1 | Text (L0) | `json`, `base64`, `hex`, `utf8` proved. JSON passes the JSONTestSuite cases |
| M2 | Crypto (L1) | Every primitive passes its published vectors and Wycheproof cases |
| M3 | PKI (L2) | Chain validation passes a public path-validation suite |
| M4 | TLS 1.3 (L3) | RFC 8448 traces reproduced. Interop with OpenSSL and rustls, both directions |
| M5 | HTTP (L4) | Request-smuggling corpus rejected. Chunked and SSE round-trip |
| M6 | PostgreSQL (L4) | SCRAM login, extended query, transactions against PostgreSQL 16 to 18 |
| M7 | Kernel and keep (L5, L6) | Authorize, ledger, routing and guardrail contracts proved. Crash tests leave no open hold |
| M8 | Connectors (L7) | Each connector passes the conformance suite against its vendor double |
| M9 | Surfaces (L8) | OpenAI, Anthropic and MCP client libraries work unmodified against the binary |
| M10 | Parity | The full conformance suite passes. Console, OIDC and release hosting work end to end |

M1 and the conformance suite do not depend on each other and proceed in parallel. M2 to M6
are ordered. Work on L5 and L6 cores can start after M1 because they are pure.
