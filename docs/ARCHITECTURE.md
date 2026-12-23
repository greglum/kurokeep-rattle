# Architecture

One process, one PostgreSQL database, no foreign code.

## Shape of every crate

Rattle separates code that touches the outside world (*unconfined*: sockets, files,
clocks) from code that can be proved to return (*total*). Each crate is split the same way:

- **Core**: total, pure functions over bytes and values. All decisions live here, with
  contracts in `specs/` and proofs in `proofs/`.
- **Shell**: a thin unconfined layer that reads bytes, calls the core, and writes bytes.
  It contains no decisions.

A parser is a function from bytes to a value or an error. A state machine is a function
from a state and an event to a state and outputs. The shell only moves bytes.

## Crate graph

Lower layers never depend on higher ones.

```
L0 text      bytes, ascii, utf8, hex, base64, decimal, json
L1 crypto    ct, sha2, kdf (hmac, hkdf, pbkdf2), chacha20poly1305, aesgcm,
             x25519, p256, rsa-verify, ed25519, random (getrandom)
L2 pki       der, x509, chain validation, trust store
L3 tls       tls13 record layer, handshake (client, server), alerts
L4 wire      http1 (server, client, chunked, sse), url, mcp framing,
             pgwire (protocol v3, scram-sha-256), oidc/jwt
L5 kernel    config, errors, audit, authorize, origins, sessions, csrf
L6 keep      access (keys, grants, groups), ledger (holds, limits),
             routing, guardrails, prompts, threads, usage, metrics
L7 broker    connectors per kind: model, embedder, vector, search, sql, blob, tool, guard
L8 surface   openai, anthropic and mcp surfaces, admin api, release hosting, console assets
L9 bin       `kurokeep` binary: serve, migrate, check-config, pack, backup, ...
```

## What the contracts say

This table states what each crate's contracts are meant to say, planned crates included.
[CRATES.md](CRATES.md) says what is proved today.

| Crate | Contract in plain words |
| --- | --- |
| `json` | Parsing then printing gives an equal value. Printing then parsing gives the same value. Depth and size are bounded |
| `sha2`, `hmac`, `hkdf` | Output equals the specification function written from the standard |
| `x25519`, `p256` | Field and group operations equal the mathematical definition |
| `aesgcm`, `chacha20poly1305` | Open after seal returns the plaintext. A changed byte makes open fail |
| `x509` | A chain is accepted only if every signature verifies, every certificate and limited anchor is in date, the leaf is for servers under the policy, and the leaf matches the host name |
| `tls13` | The handshake state machine accepts only transcripts allowed by RFC 8446. Keys are derived exactly as the key schedule says. No application data is sent before the peer is authenticated |
| `http1` | A request that parses has one meaning. Smuggling shapes (duplicate lengths, mixed length and chunked) are rejected |
| `pgwire` | Message framing round-trips. Parameters are sent out of band, never spliced into SQL text |
| `authorize` | Access is granted only if the app, a grant and the key scope all allow it. Any missing fact denies |
| `ledger` | A hold for a request id is applied once. Spend never exceeds a limit. Every hold ends settled or released. Totals are conserved |
| `routing` | The chosen target is a member of the route, is not tripped, and follows the declared order or weights |
| `guardrails` | Every match of a configured pattern in the input is absent from the output. Scanning is linear in input length |
| `releases` | Activation changes the live release only if the expected one was live. An activated release's bytes match its digest |

## Concurrency

Thread per connection with a bounded pool and blocking sockets. No async runtime in the
first release.

Shared state sits behind leveled mutexes, and the functions that take them are total: they
prove lock order, release every guard and do no IO while holding one. Rattle proves a whole
program free of deadlock only when its `main` is total, which a server that reads sockets
cannot be. So the claim here is narrower: no deadlock can arise inside the locked sections.

## What is trusted

- The Rattle front end, AnTT, the processor and Linux models, as listed in Rattle's threat model.
- PostgreSQL and the vendors on the other end of each connection.
- The statement of each contract. A proof shows the code meets its contract, not that the contract is the right one. Contracts are kept short so they can be read.
