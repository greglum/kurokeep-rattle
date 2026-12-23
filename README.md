# Kurokeep (Rattle)

A ground-up rebuild of [Kurokeep](https://github.com/greglum/kuro-keep) in
[Rattle](https://github.com/anthropics/rattle), a Rust-like language whose programs are
proved correct down to the bytes of the executable.

Kurokeep is one binary plus PostgreSQL that governs internal AI apps: LLM routing, virtual
keys and grants, a crash-safe spend ledger, guardrails, read-only SQL, vector and search
resources, MCP, and hosting for app frontends.

> [!WARNING]
> **Status: pre-alpha. Nothing here is usable yet.**
> Rattle is a research preview. Its authors state that it is not security audited and
> should not be used for deployment. The same applies to this project. Do not put it in
> front of real credentials or real traffic.

## Status

Library crates for text, cryptography and HTTP/1.1 parsing are written and proved. There is no
gateway binary yet. [docs/CRATES.md](docs/CRATES.md) lists each committed crate: what its proofs
cover, what they do not, how it is tested and whether it has had an independent review. The
[roadmap](docs/ROADMAP.md) says what remains.

## Why rebuild it in Rattle

A gateway sits between every app and every vendor key. Its worst failures are logic
failures: a request that was authorized when it should not have been, a hold that was
charged twice, a redaction that missed. Memory safety does not catch those. Rattle lets
each of those rules be stated as a contract and checked by a proof assistant on every
build.

## Goals for the first release

Decided 2026-12-18. See [docs/DECISIONS.md](docs/DECISIONS.md).

| Area | Decision |
| --- | --- |
| Scope | Full parity with Kurokeep `v0.5` |
| State | PostgreSQL is the system of record, through a wire-protocol client written in Rattle |
| Transport security | TLS 1.3 written in Rattle, client and server. No sidecar, no foreign code |
| Proofs | Every crate passes the verified build. Every module carries functional contracts |
| Interfaces | OpenAI-compatible, Anthropic-compatible, MCP and a JSON admin API. No custom query language |

## Layout

| Path | Contents |
| --- | --- |
| `crates/` | Rattle crates. Each keeps code in `src/`, definitions in `specs/` and proofs in `proofs/` |
| `conformance/` | Black-box HTTP suite that any Kurokeep build must pass |
| `vectors/` | Published test vectors for the cryptography and protocol crates |
| `tools/` | Toolchain bootstrap, repository checks and the [vector runner](tools/vectors/README.md) |
| `docs/` | [Architecture](docs/ARCHITECTURE.md), [crates](docs/CRATES.md), [glossary](docs/GLOSSARY.md), [roadmap](docs/ROADMAP.md), [decisions](docs/DECISIONS.md) |

## Building

Rattle targets x86-64 Linux with AVX2 only and has no prebuilt releases. Bootstrapping the
compiler takes several hours. `tools/bootstrap-toolchain.sh` does it in a container and
works on Apple silicon through Rosetta.

```sh
tools/bootstrap-toolchain.sh        # once; builds the pinned Rattle compiler
bazel build //...                   # compiles and checks every proof
```

## License

MIT or Apache-2.0, at your option.
