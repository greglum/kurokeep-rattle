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

**M1, text.**

- Done: `hex`, `utf8`, `base64` and `json` are proved and committed. The vector runner passes every
  `y_` and `n_` case of JSONTestSuite.
- Remaining: fixes from the independent review of `json`.

**M2, cryptography.**

- Done and committed: `ct`, `sha256`, `sha512` (SHA-512 and SHA-384), `kdf` (HMAC, HKDF and PBKDF2
  over SHA-256), `chacha20poly1305` and `x25519`.
- Done since: `ed25519`. In progress: `aes_gcm`, `p256` and `rsa`.
- No committed crate yet: RSA signature verification, random bytes, and HMAC or HKDF over SHA-384
  or SHA-512.
- Remaining: fixes from the independent review of `ct`, `kdf` and `x25519`, and a first review of
  `sha512`.

**Later milestones.**

- M5: the `http1` parsers are proved and committed. Fixes from the independent review are in
  progress, and server, client and SSE are not there yet.
- Not started: DER and X.509 (M3), TLS 1.3 (M4), the PostgreSQL wire protocol (M6), OIDC with JWT,
  and MCP framing.
