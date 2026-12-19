# Working in this repository

This project is written in Rattle, with contracts and proofs in AnTT. Neither is Rust,
Lean or Agda. Before writing any, read the two skills in the pinned Rattle checkout:
`skills/rattle/SKILL.md` and `skills/antt/SKILL.md`, then `rattle/docs/GUIDE.md`.

## Rules

1. **Do not claim code builds unless you built it.** Paste the command and its exit status.
2. **Never get a pass by weakening a contract**, strengthening a `requires`, or adding
   `proved = False`, `unproved` or `axioms`. Report the open goal instead.
3. **Core and shell.** Decisions go in total, pure functions with contracts. Unconfined
   code only moves bytes. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
4. **No foreign code** and no new language. See [docs/DECISIONS.md](docs/DECISIONS.md).
5. **Use the glossary.** [docs/GLOSSARY.md](docs/GLOSSARY.md) fixes the vocabulary.
6. **Break it on purpose.** After a contract proves, change the body so it is wrong and
   confirm the build refuses it. A contract that still passes is too weak.
7. **Tests use published vectors** from `vectors/`, with their source recorded.
8. **This repository is public.** Do not name or compare against other products in code,
   docs, commits or pull requests. Do not commit secrets or private data.

## Layout of a crate

```
crates/<name>/
  BUILD.bazel     rattle_library or rattle_binary
  src/            code and contracts (.rt)
  specs/          definitions the contracts use (.antt)
  proofs/         proofs (.antt)
  README.md       what the crate promises, in plain words
```

## Commands

```sh
tools/bootstrap-toolchain.sh                 # once
bazel run //crates/<name>:<name>.dev         # fast incremental check while working
bazel build //crates/<name>                  # the verdict
bazel test //crates/<name>:all               # #[test] functions
```

Rattle builds only on x86-64 Linux. On other hosts, run these inside the toolchain
container that the bootstrap script creates.
