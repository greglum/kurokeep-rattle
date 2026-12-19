# json

Strict RFC 8259 JSON parser, canonical compact printer, and exact integer helpers over raw `&[u8]`
byte slices, built on the proved `//crates/utf8` crate. No floats appear anywhere in code, types, or
contracts.

## What it promises

- `Value`: `Null | Bool(bool) | Number(Vec<u8>) | String(Vec<u8>) | Array(Vec<Value>) |
  Object(Vec<(Vec<u8>, Value)>)`. Numbers hold their validated decimal text as bytes. Strings hold
  decoded valid UTF-8 bytes. Objects preserve member order, including duplicate keys. `Value` has a
  `Model` mapping it directly to the AnTT AST `specs.JsonValue` (`JsonArray`, `JsonObject`).
- `parse(text, limits) -> Result<Value, Error>` returns `Ok(v)` only if
  `specs.parse_limited limits.max_depth limits.max_size text.now ≡ Some v`, and `Err(e)` whenever
  the spec refuses or a limit is hit. Enforces RFC 8259 whitespace (SP, HTAB, LF, CR only), exact
  number grammar (no leading zeros, no leading `+`, no bare `.`), all string escapes including
  `\uXXXX` and surrogate pairs, rejects lone surrogates, raw control bytes below `0x20`, invalid
  UTF-8, BOM, comments, trailing commas, and trailing non-whitespace bytes.
  Recursion depth is statically proved bounded by `limits.max_depth` via total termination sizes in
  `proofs/Invariants.antt` (`3 * rem_depth`, `3 * child_depth + 1`, `3 * child_depth + 2`).
- `print(value, out)` appends exactly `specs.print value.now`, the canonical compact text with no
  whitespace and minimal string escaping (`\"`, `\\`, `\b`, `\f`, `\n`, `\r`, `\t`, and `\u00XX`
  lowercase hex for other control bytes below `0x20`; all other valid UTF-8 bytes copied verbatim).
- `as_u64(number_text) -> Option<u64>` returns `Some(n)` iff `number_text` is canonical unsigned
  integer text (`0` or `[1-9][0-9]*`) in `0..=2^64-1`. Rejects signs, leading zeros, fractions, and
  exponents.
- `as_i64(number_text) -> Option<i64>` returns `Some(n)` iff `number_text` is canonical signed
  integer text in `-2^63..=2^63-1` (`-0` maps to `0`). Rejects leading `+`, leading zeros,
  fractions, and exponents.

All public functions and `Value::drop` are `#[total]`: they cannot panic and they terminate.

## Specs, proofs, and theorems

- [specs/Rfc8259.antt](specs/Rfc8259.antt) (re-exporting [specs/Lexical.antt](specs/Lexical.antt),
  [specs/Strings.antt](specs/Strings.antt), and [specs/Values.antt](specs/Values.antt); re-exported
  by [specs/Lib.antt](specs/Lib.antt)):
  `JsonValue`, `JsonArray`, `JsonObject`, whitespace, literal, number, string, array/object/value
  parser specs (`parse_value_depth`, `parse_depth`, `parse_limited`, `parse`), canonical `print`,
  integer helpers (`parse_u64`, `parse_i64`), and validity predicates.
- [lemmas/Literals.antt](lemmas/Literals.antt): literal prefix and roundtrip lemmas.
- [lemmas/Numbers.antt](lemmas/Numbers.antt): number prefix roundtrip under delimiter and
  `parse_print_num`.
- [lemmas/Strings.antt](lemmas/Strings.antt): control-byte escape roundtrip,
  `parse_string_roundtrip`, and `parse_print_str` for all valid UTF-8 byte sequences.
- [lemmas/Roundtrip.antt](lemmas/Roundtrip.antt):
  - `parse_print`: `parse (print v) ≡ Some v` for every valid `JsonValue` (including nested arrays
    and objects).
  - `parse_duplicate_keys_in_order`: duplicate keys in `jobj` are preserved in exact member order
    across `print` and `parse`.
- Termination sizes and loop invariants: [proofs/Invariants.antt](proofs/Invariants.antt).
- Supporting lemmas and manual proofs: [proofs/Helpers.antt](proofs/Helpers.antt),
  [proofs/Fuel.antt](proofs/Fuel.antt), [proofs/Lists.antt](proofs/Lists.antt),
  [proofs/PrintingDrop.antt](proofs/PrintingDrop.antt),
  [proofs/ParseStrings.antt](proofs/ParseStrings.antt),
  [proofs/ParseValues.antt](proofs/ParseValues.antt), and [proofs/Lib.antt](proofs/Lib.antt).

## Source layout

- `src/lib.rt`: module declarations and public re-exports.
- `src/lexing.rt`: whitespace skipping and literal matching.
- `src/numbers.rt`: RFC 8259 number scanning, `as_u64`, and `as_i64`.
- `src/strings.rt`: string parsing (using `utf8::decode_one` and `utf8::encode_scalar`) and minimal
  canonical escaping.
- `src/values.rt`: `Limits`, `Error`, `Value`, `Model` impl, depth-bounded parser, and `parse`.
- `src/printing.rt`: canonical compact `print`.
- `src/tests.rt`: tests from `vectors/json/rfc8259.json` and 49 representative `y_`/`n_` cases from
  `vectors/json/jsontestsuite.json`.

## Checked

- `bazel build //crates/json:all` exits 0 with no axioms.
- `bazel test //crates/json:json_test` passes (7 passed, 0 failed): all 28 cases from
  `vectors/json/rfc8259.json`, 49 cases from `vectors/json/jsontestsuite.json`, depth/size limit
  checks, lone surrogates, canonical escaping, duplicate-key order, and `as_u64`/`as_i64` boundary
  checks.
- Break checks (each failed the build and was restored afterward):
  - `parse`: weakening `end == text.len()` to `end <= text.len()` fails on `values-parse`
    (`returns-clause-ok`).
  - `print`: swapping `b"true"` and `b"false"` fails on `printing-print` (`returns`).
  - `as_u64`: lowering the upper bound by 1 (`18446744073709551614`) fails on `numbers-as_u64`
    (`returns`).
  - `as_i64`: dropping the negative sign (`Some(mag as i64)`) fails on `numbers-as_i64`
    (`returns`).

## Not proved

Nothing is left unproved in the crate contracts or `lemmas/`. As noted in `docs/DECISIONS.md`,
proofs do not cover heap/stack exhaustion at runtime or timing side channels. Note that `parse_print`
is proved at the specification level for `parse` (depth `length (print v)`), and a separate
monotonicity theorem relating `parse_limited` with arbitrary `max_depth > length bs` to `parse` is
not included.
