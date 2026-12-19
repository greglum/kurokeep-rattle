# utf8

RFC 3629 UTF-8 validation, decoding, and encoding over raw `&[u8]` byte slices.

## What it promises

- `encode_scalar(c, out)` requires `specs.is_scalar c ≡ true` (0 to 0x10FFFF excluding surrogates
  0xD800 to 0xDFFF) and appends `specs.encode_scalar c`, the shortest RFC 3629 byte sequence, to
  `out`.
- `decode_one(bytes, start)` takes any slice and offset with no precondition. When it returns
  `Some((c, n))`, `c` is a Unicode scalar value, `1 ≤ n ≤ 4`, `start + n ≤ length bytes.now`, and
  the `n` bytes at `start` equal `specs.encode_scalar c`. When it returns `None`, no scalar's
  encoding is a prefix of the bytes starting at `start` (rejecting overlong forms, surrogates,
  values above 0x10FFFF, invalid lead bytes, truncated sequences, stray continuation bytes, and
  out-of-range offsets).
- `validate(bytes)` returns `true` iff `specs.decode_all bytes.now` is `Some cs` for some list `cs`
  of scalars, and `false` iff `specs.decode_all bytes.now ≡ None`.

All three functions are total: they cannot panic and they terminate.

## Specs and lemmas

- [specs/Rfc3629.antt](specs/Rfc3629.antt) (re-exported by [specs/Lib.antt](specs/Lib.antt)):
  `is_scalar`, `encode_scalar`, `encode_all`, `are_scalars`, `decode_prefix`, and `decode_all`.
- [lemmas/Roundtrip.antt](lemmas/Roundtrip.antt) (exposed as `Rattle.utf8.specs.Lemmas.Roundtrip`):
  - `decode_prefix_sound` and `decode_prefix_complete`
  - `decode_all_encode_all`: `decode_all (encode_all cs) ≡ Some cs` for every list of scalars `cs`
  - `decode_all_some_encodes`: if `decode_all bs ≡ Some cs`, then `are_scalars cs ≡ true` and
    `bs ≡ encode_all cs`
- Loop invariant: [proofs/Invariants.antt](proofs/Invariants.antt).
- Manual proofs for `validate`: [proofs/Lib.antt](proofs/Lib.antt).

## Checked

- `bazel build //crates/utf8:all` exits 0 with no axioms.
- `bazel test //crates/utf8:utf8_test` passes (ASCII, 2-, 3-, and 4-byte boundaries 0x00, 0x7F,
  0x80, 0x7FF, 0x800, 0xD7FF, 0xE000, 0xFFFF, 0x10000, 0x10FFFF; mixed roundtrip; overlong
  `C0 80`, `C1 BF`, `E0 80 80`, `F0 80 80 80`; surrogates `ED A0 80`, `ED BF BF`; above max
  `F4 90 80 80`; invalid lead bytes `F8...` and `FF`; truncated sequences; stray `80`).
- Break checks (each restored afterward):
  - `encode_scalar`: swapping the two 2-byte `push` calls fails on `encode_scalar-returns`.
  - `decode_one`: removing the `0xED` surrogate upper bound fails on
    `decode_one-returns-then-b0-le239-clause-valid`.
  - `validate`: returning `true` on `None` fails in `validate-returns-in-None`
    (`proofs/Lib.antt`).

## Not proved

Nothing is left unproved in the crate contracts or `lemmas/Roundtrip.antt`. As noted in
`docs/DECISIONS.md`, proofs do not cover stack/heap exhaustion or timing side channels.
