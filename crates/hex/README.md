# hex

Lowercase hexadecimal text, as bytes.

## What it promises

- `digit(value)` returns the ASCII digit for a value below 16.
- `encode(bytes)` returns exactly `specs.encode bytes`: two lowercase digits per byte, high half first.

Both are total: they cannot panic and they terminate. The definitions are in
[specs/Lib.antt](specs/Lib.antt). The loop invariant is in
[proofs/Invariants.antt](proofs/Invariants.antt).

## Checked

- `bazel build //crates/hex:all` exits 0 with no axioms.
- Swapping the two `push` calls in `encode` makes the build fail on the goal `loop-byte-preserved`.
- `bazel test //crates/hex:hex_test` runs the RFC 4648 section 10 cases.

This crate is the template for the others: copy its layout.
