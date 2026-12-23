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

## Progress on 2026-12-22

[CRATES.md](CRATES.md) has the detail for each crate.

**M1, text.** Done: `hex`, `utf8`, `base64` and `json` are proved, reviewed and committed. The
vector runner passes every `y_` and `n_` case of JSONTestSuite.

**M2, cryptography.** Done: `ct`, `sha256`, `sha512`, `kdf` (HMAC, HKDF and PBKDF2 over SHA-256,
HMAC and HKDF over SHA-384 and SHA-512), `chacha20poly1305`, `aes_gcm`, `x25519`, `ed25519`, `p256`,
`p384`, `rsa` (verification) and `random`. Each agrees with every published vector the runner takes.
Remaining: a signing primitive for the server side of TLS, and HKDF vectors over SHA-512.

**M3, PKI.** `der` and `x509` are proved and committed. P-384 certificates, a public
path-validation suite, validation policies, limited trust anchors, name constraints and public suffix rules are done. Remaining:
revocation, path building and a loader for a system trust store.

**M4, TLS 1.3.** The key schedule, record layer, handshake messages and transcript hash are proved
and committed in `tls13`, and reproduce the RFC 8448 values. The client handshake state
machine is proved and committed in `handshake`, reviewed twice. The socket shell `tlslink` is
committed and passes 128 live scenarios against OpenSSL and GnuTLS. A certificate request is answered
with an empty Certificate. Remaining: joining it to `x509` (the entry for the result of the chain check
exists) and the server side.

**M5, HTTP.** The `http1` parsers are proved, reviewed twice and committed. Remaining: server and
client shells and SSE.

**M6, PostgreSQL.** `pgwire` and `scram` are proved and committed. `pgclient` logs in, in the clear or
over TLS with channel binding, cancels queries, and runs 257 scenarios against PostgreSQL 16, 17 and 18
(`tools/pglive/run.sh`). Remaining: a real chain check from `x509`, throughput over TLS, and storage on top.

**Wire, other.** `jwt` is proved, reviewed and committed. MCP framing (`mcp`) is proved and committed; its transport is not started.

**M7.** The pure core of `ledger` is proved and committed. `authorize` is proved and committed, reviewed twice and judged fit to build the HTTP key check on, then a third time with no high item; the medium items of the third review are open. A PostgreSQL store for the ledger, `ledgerstore`, is committed and agrees with the model in live tests on PostgreSQL 16, 17 and 18; it is not yet reviewed, and its lock is wider than the Rust gateway's.

**First binary.** `crates/kurokeep` runs: it serves the origins, OIDC sign-in, sessions with CSRF, and the first admin calls (apps, budgets, grants) on PostgreSQL. `tools/conform/run.sh` runs the conformance suite against it: 34 of 351 cases pass, and every other case stops at a route that answers 501, the first being `POST /api/v1/admin/connections`. Three of the passes only show that a request with no key is refused; this build refuses every key. Not there yet: API keys, connections, resources, the gateway surfaces, the console, releases, previews, TLS to the issuer and the database, graceful shutdown.

One receipt covers the whole tree: at commit `b52c1c4` every crate builds with its proofs checked
and no axioms, every unit-test target passes, and the vector runner reports no failure.
A later receipt, at commit `ffd7b56`, was taken from a clean export of that commit: all 26 crates
build with no axioms and all 24 unit-test targets pass. The vector runner was not part of it.
