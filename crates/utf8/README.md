# utf8

RFC 3629 UTF-8 validation, decoding, and encoding over raw `&[u8]` byte slices.

## What it promises

- `is_scalar(c)` returns `specs.is_scalar c` (`true` for `0x0000..=0xD7FF` and `0xE000..=0x10FFFF`,
  excluding surrogates `0xD800..=0xDFFF`). Callers can check `encode_scalar`'s precondition at run
  time with it.
- `encode_scalar(c, out)` requires `specs.is_scalar c ≡ true` (0 to 0x10FFFF excluding surrogates
  0xD800 to 0xDFFF) and appends `specs.encode_scalar c`, the shortest RFC 3629 byte sequence, to
  `out`.
- `decode_one(bytes, start)` takes any slice and offset with no precondition. When it returns
  `Some((c, n))`, `c` is a Unicode scalar value, `1 ≤ n ≤ 4`, `start + n ≤ length bytes.now`, and
  the `n` bytes at `start` equal `specs.encode_scalar c`. When it returns `None`, no scalar's
  encoding is a prefix of the bytes starting at `start`. `None` covers three cases: end of input
  (`start >= bytes.len()`), a truncated sequence, or an invalid byte sequence (overlong forms,
  surrogates, values above 0x10FFFF, invalid lead bytes, or stray continuation bytes). Callers must
  check `start < bytes.len()` to tell end of input from error. This crate is not a streaming
  decoder. A byte order mark (`EF BB BF`, U+FEFF) is accepted and kept.
- `validate(bytes)` returns `true` iff `specs.decode_all bytes.now` is `Some cs` for some list `cs`
  (the contract gives a list; the scalar property `are_scalars cs ≡ true` comes from the lemma
  `decode_all_some_encodes`), and `false` iff `specs.decode_all bytes.now ≡ None`.

All four functions are total: they cannot panic and they terminate.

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
- `bazel test //crates/utf8:utf8_test` passes (handwritten RFC 3629 section 3 scalar and encoding
  boundaries 0x00, 0x7F, 0x80, 0x7FF, 0x800, 0xD7FF, 0xE000, 0xFFFF, 0x10000, 0x10FFFF; all four
  RFC 3629 section 7 examples including BOM `EF BB BF`; mixed roundtrip; handwritten RFC 3629
  section 4 refusals including overlong `C0 80`, `C1 BF`, `E0 80 80`, `E0 9F BF`, `F0 80 80 80`,
  `F0 8F BF BF`, surrogates `ED A0 80`, `ED BF BF`, above max `F4 90 80 80`, `F5` lead, invalid lead
  `F8`, non-continuation `C2 41`, truncated sequences, stray `80`, and `decode_one` starting on a
  continuation byte; and `vectors/json/jsontestsuite.json` cases `n_array_invalid_utf8` and
  `n_structure_lone-invalid-utf-8`).
- Break checks (each restored afterward):
  - `is_scalar`: changing `c < 0xD800` to `c <= 0xD800` fails on `is_scalar-returns`.
  - `encode_scalar`: swapping the two 2-byte `push` calls fails on `encode_scalar-returns`.
  - `decode_one`: removing the `0xED` surrogate upper bound fails on
    `decode_one-returns-then-b0-le239-clause-valid`.
  - `validate`: returning `true` on `None` fails in `validate-returns-in-None`
    (`proofs/Lib.antt`).

## Not proved

Nothing is left unproved in the crate contracts or `lemmas/Roundtrip.antt`. As noted in
`docs/DECISIONS.md`, proofs do not cover stack/heap exhaustion or timing side channels.
