# Decisions

Each entry records what was chosen, when, and what it costs.

## D1. Native TLS 1.3 (2026-12-18)

TLS 1.3 client and server are written in Rattle. No TLS sidecar and no foreign library.

- Why: one binary, and foreign calls are taken as axioms that no theorem covers.
- Cost: X25519, P-256, AES-GCM, ChaCha20-Poly1305, SHA-2, HKDF, X.509 and signature
  verification must all exist before the first vendor call works. This code is unaudited.
- Scope: TLS 1.3 only (RFC 8446). No TLS 1.2, no renegotiation, no 0-RTT in the first release.
- Gate: every primitive passes its published vectors and Wycheproof cases. The handshake
  reproduces the RFC 8448 traces and interoperates with OpenSSL and rustls test servers.

## D2. PostgreSQL from day one (2026-12-18)

PostgreSQL is the system of record. The wire protocol (v3) and SCRAM-SHA-256 are written in Rattle.

- Why: parity with Kurokeep's storage, backups and recovery, and the SQL broker needs the client anyway.
- Cost: nothing stateful ships until the client works.

## D3. Full parity scope (2026-12-18)

The first release covers everything Kurokeep `v0.5` does, including OIDC sign-in, the
operator console and frontend release hosting.

## D4. Full functional correctness (2026-12-18)

Every module carries contracts that say what it computes, and every crate builds with
`bazel build` with no `proved = False`, no `unproved` modules and no added axioms.

- Unconfined code (sockets, files, clocks) is kept to thin shells. Decisions live in
  total, pure functions that the shells call.
- A contract is never weakened to make a build pass. An unprovable claim is reported as an
  open goal.

## D5. No custom language (2026-12-18)

Clients use the OpenAI, Anthropic and MCP protocols and a JSON admin API. The project does
not define its own query or scripting language.

## D6. Vocabulary (2026-12-18)

The project uses Kurokeep's vocabulary. See [GLOSSARY.md](GLOSSARY.md).

## D7. What the proofs do not cover (2026-12-19)

- **Timing.** Rattle cannot prove that code runs in constant time. Cryptographic code is
  written without secret-dependent branches or table lookups, and that property is checked
  by review and tests, not by proof.
- **Resource exhaustion.** A verified program can still abort when it runs out of stack or heap.
- **Whole-program deadlock.** See the concurrency section of [ARCHITECTURE.md](ARCHITECTURE.md).
- **Floats.** JSON numbers are kept as their decimal text and converted to integers on
  demand. No `f64` appears in contracts.
