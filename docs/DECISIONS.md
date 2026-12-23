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

## D8. HTTP/1.1 parsing policy (2026-12-22)

If two programs read one message differently, a request can be smuggled past the first of them. So
`crates/http1` refuses what the RFCs let a recipient repair or ignore. Each line names the section
that would allow the lenient reading.

- Repeated Content-Length fields are refused even if the values are equal (RFC 9110 Section 8.6).
- Whitespace before a colon is refused in responses as well as requests (RFC 9112 Section 5.1).
- An empty port, as in `a:`, is refused (RFC 3986 Section 3.2.3).
- IPv6 zone identifiers are refused (RFC 6874 Section 2).
- Percent-encoded host names are refused (RFC 3986 Section 3.2.2).
- An empty line before the request line is refused (RFC 9112 Section 2.2).
- HTTP/1.x versions other than 1.0 and 1.1 are refused (RFC 9110 Section 2.5).
- A Transfer-Encoding other than exactly `chunked` is refused (RFC 9112 Section 6.1).
- Trailer fields on the forbidden list are refused, not dropped (RFC 9110 Section 6.5.1). For an
  upstream's response, a caller may take `ForbiddenTrailer` to mean that the body is complete. It then
  discards the trailers and does not reuse the connection. That is safe only because the error is
  proved to have no other cause.
- If the target names an authority, the Host field must be equal to it, apart from the case of ASCII
  letters. RFC 9112 Section 3.2.2 would ignore Host. `Host: a` with `http://a:80/` is refused.
- CONNECT with Content-Length or Transfer-Encoding is refused (RFC 9110 Section 9.3.6).

The gateway never forwards the bytes of a chunk extension, or a trailer.

One leniency is kept: a status line may end right after the status code. RFC 9112 Section 4 requires a
space there, and some servers leave it out.
