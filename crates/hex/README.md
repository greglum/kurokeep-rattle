# hex

Lowercase hexadecimal text, as bytes.

This is the lowercase form of base16, RFC 4648 section 8, whose own alphabet is uppercase. `encode`
writes lowercase and `decode` refuses uppercase. That is on purpose: each byte string has exactly one
text, so the two are exact inverses.

## What it promises

- `digit(value)` returns the ASCII digit for a value below 16.
- `encode(bytes)` returns exactly `specs.encode bytes`: two lowercase digits per byte, high half first.
- `value(digit)` returns the value of one lowercase digit (`0` to `9`, `a` to `f`), and `None`
  for every other byte. Uppercase is refused.
- `decode(text)` returns exactly `specs.decode text`: the bytes, or `None` if the length is odd
  or any byte is not a lowercase digit.
- `equal_fixed(left, right)` returns `true` exactly when the two byte strings are equal.

All are total: they cannot panic and they terminate. The definitions are in
[specs/Lib.antt](specs/Lib.antt). The loop invariants are in
[proofs/Invariants.antt](proofs/Invariants.antt).

## Theorems for other crates

[lemmas/Inverse.antt](lemmas/Inverse.antt) can be imported as `Rattle.hex.specs.Lemmas.Inverse`:

- `decode-encode`: decoding what was encoded gives the same bytes, for every list of values below 256.
- `encode-decode`: if a text decodes, then encoding the result gives the same text back. So no two
  texts stand for the same bytes.
- `decoded-bytes`: whatever decodes is a list of values below 256, so `decode-encode` applies to it.
- `value-digit` and `digit-value`: the same for one digit.

## Checked

- `bazel build //crates/hex:all` exits 0 with no axioms.
- `bazel test //crates/hex:hex_test` runs the seven RFC 4648 section 10 base16 cases in lowercase,
  both ways (`vectors/encoding/base16.json`), `digit` and `value` at the ends of their ranges, and the
  refusals: odd length, uppercase, and bytes next to the digit ranges.
- The build refuses each of these broken bodies: `digit` in uppercase; `encode` or `decode` with
  the halves swapped; `value` that accepts `g`; `decode` that ignores a last odd digit;
  `equal_fixed` that keeps only the last difference, skips the first byte, or compares the
  lengths with `<=`.

## Not proved

- **Timing of `equal_fixed`.** It works on any bytes, not only hexadecimal text. Its loop runs over the whole of the shorter string, with no early
  exit and no branch on the bytes. That is a property of how it is written, checked by reading it.
  The contract covers only the answer, and the compiled code was not inspected. The lengths are
  not hidden.
- **Timing of `value`, `decode`, `digit` and `encode`.** They branch on the bytes, `value`
  returns early, and `decode` stops at the first bad digit. Do not use them where the time must not depend on a secret.

This crate is the template for the others: copy its layout.
