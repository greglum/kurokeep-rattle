# json

Strict RFC 8259 JSON parser, canonical compact printer, and exact integer helpers over raw `&[u8]`
byte slices, built on the proved `//crates/utf8` crate. No floats appear anywhere in code, types, or
contracts.

## What it promises

- `Value`: `Null | Bool(bool) | Number(Vec<u8>) | String(Vec<u8>) | Array(Vec<Value>) |
  Object(Vec<(Vec<u8>, Value)>)`. Numbers hold their validated decimal text as bytes. Strings hold
  decoded valid UTF-8 bytes. Objects preserve member order, including duplicate keys. `Value` has a
  `Model` mapping it directly to the AnTT AST `specs.JsonValue` (`JsonArray`, `JsonObject`).
- `parse(text, limits) -> Result<Value, Error>` returns `Ok(v)` exactly if
  `specs.parse_limited limits.max_depth limits.max_size text.now ≡ Some v`. It enforces RFC 8259
  whitespace (SP, HTAB, LF, CR only), exact number grammar (no leading zeros, no leading `+`, no
  bare `.`) and all string escapes including `\uXXXX` and surrogate pairs. It rejects lone
  surrogates, raw control bytes below `0x20`, invalid UTF-8, BOM, comments, trailing commas, and
  trailing non-whitespace bytes. Its contract also promises:
  - Every returned value is valid, so it can be printed.
  - `Error::SizeLimit` exactly if the text has more than `max_size` bytes.
  - `Error::InvalidSyntax` only if the text is no JSON document under any limits.
  - `Error::DepthLimit` only if the text is refused because of a container nested deeper than
    `max_depth`: some reading of such containers would make the whole text a value
    (`specs.TooDeep`). What follows that container isn't read, so the text can still have a syntax
    error there.
- `parse_strict(text, limits)` returns `Ok(v)` exactly if `parse` does and no object in `v`, at any
  depth, repeats a key. It returns `Error::DuplicateKey` exactly if `parse` accepts the text and
  some object does. Keys are compared after unescaping, so `"a"` and `"\u0061"` are the same key.
  Use it where another program reads the same text and might pick a different member.
- `has_duplicate_keys(value)` is that check for any value.
- `get(object, key)` returns the value of the first member with the key, in document order, and
  `None` if there is none or the value isn't an object. Many other readers keep the last one. The
  two agree when no key repeats (`find_last_is_first`).
- `depth_within(value, max_depth)` is true exactly if at most `max_depth` arrays and objects are open
  at once in `value`, counted as `parse` counts them. It looks no deeper than `max_depth`.
- `prints_within(value, max_size)` is true exactly if `print` makes at most `max_size` bytes of
  `value`. It prints nothing and stops as soon as the limit is passed. A writer that checks
  `depth_within`, `is_valid` and `prints_within`, in this order, knows before it prints that the text
  reads back under the same limits (`parse_limited_print`).
- `is_valid(value)` is true exactly if every number text is an RFC 8259 number and every string and
  key is valid UTF-8, at any depth.
- `print(value, out)` requires a valid value, and appends exactly `specs.print value.now`, the
  canonical compact text with no whitespace and minimal string escaping (`\"`, `\\`, `\b`, `\f`,
  `\n`, `\r`, `\t`, and `\u00XX` lowercase hex for other control bytes below `0x20`; all other valid
  UTF-8 bytes copied verbatim). A hand-built value needs `is_valid` first: the number text
  `1,"admin":true` would otherwise print as a number and one more member.
- `from_u64(n)` and `from_i64(n)` make a number value that is valid by construction. `as_u64` and
  `as_i64` of its text give `n` back.
- `as_u64(number_text) -> Option<u64>` returns `Some(n)` iff `number_text` is canonical unsigned
  integer text (`0` or `[1-9][0-9]*`) in `0..=2^64-1`. Rejects signs, leading zeros, fractions, and
  exponents.
- `as_i64(number_text) -> Option<i64>` returns `Some(n)` iff `number_text` is canonical signed
  integer text in `-2^63..=2^63-1` (`-0` maps to `0`). Rejects leading `+`, leading zeros,
  fractions, and exponents.

All public functions and `Value::drop` are `#[total]`: they cannot panic and they terminate.

## Choosing the limits

The caller chooses both limits. `parse`, `parse_strict`, `is_valid`, `has_duplicate_keys`, `print`
and `prints_within` recur once per nesting level. The parser's recursion depth is proved to be
bounded by `max_depth`, but nothing is proved about stack space. A large `max_depth` lets a small
text of open brackets exhaust the stack and abort the process. 64 is recommended, and a test runs 64
levels through all of these functions. A hand-built value has no depth limit at all.

`depth_within` is the one function that is safe on a value of any depth, as long as `max_depth` is.
Call it before the others on a hand-built value, `prints_within` included: that one bounds the bytes, and
recurs as deep as the value goes until they are spent.

Dropping a value does not recur, so a value of any depth can be dropped (`src/dropping.rt`). The destructor moves
what is inside into a list on the heap, and drops it one by one. A test drops 1,000,000 levels, which ran out of
stack when the drop was derived. Because `Value` has a destructor, nothing can be moved out of an owned `Value` by a
pattern: match on a reference and copy, or use `mem::take`.

`has_duplicate_keys`, and so `parse_strict`, sorts the keys of each object with the standard library's
stable sort and compares neighbors. It is a hybrid: a quicksort through a buffer, which merges where
it finds long runs in order. For an object with n members that is in the order of n log n
comparisons, and each reads at most the shorter key. It keeps one reference for each key, and the sort
keeps a buffer of up to as many. A strict parse of 1 MiB with 131,000 different keys took about 12 ms where
comparing each key with every other took 10.4 s. The result is proved; the running time is measured,
not proved.

## Specs, proofs, and theorems

- [specs/Rfc8259.antt](specs/Rfc8259.antt) (re-exporting [specs/Lexical.antt](specs/Lexical.antt),
  [specs/Strings.antt](specs/Strings.antt), [specs/Values.antt](specs/Values.antt),
  [specs/Depth.antt](specs/Depth.antt), [specs/Keys.antt](specs/Keys.antt),
  [specs/Repeats.antt](specs/Repeats.antt) and [specs/Measures.antt](specs/Measures.antt); re-exported
  by [specs/Lib.antt](specs/Lib.antt)):
  `JsonValue`, `JsonArray`, `JsonObject`, whitespace, literal, number, string, array/object/value
  parser specs (`parse_value_depth`, `parse_depth`, `parse_limited`, `parse`), canonical `print`,
  integer helpers (`parse_u64`, `parse_i64`), validity predicates, `TooDeep`, and the key functions.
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
- [lemmas/Limits.antt](lemmas/Limits.antt), about the function that is shipped:
  - `parse_limited_iff`: `parse_limited d s t ≡ Some v` exactly if `parse t ≡ Some v`, `v` nests at
    most `d` deep, and `t` has at most `s` bytes. So a limited success is an unlimited success.
  - `parse_limited_agrees`: limits of at least `length t` give the same result as `parse`.
  - `parse_limited_valid` and `parse_valid`: a returned value is valid.
  - `parse_limited_print`: `parse_limited d s (print v) ≡ Some v` for a valid `v` that nests at most
    `d` deep and prints to at most `s` bytes.
  - `parse_limited_canonical`: if `parse_limited d s t ≡ Some v` and `print v` has at most `s`
    bytes, then `parse_limited d s (print v) ≡ Some v`.
  - `parse_print_parse`: if `parse t ≡ Some v`, then `parse (print v) ≡ Some v`.
  - `parse_canonical`: if `parse t ≡ Some v`, then `parse (print v) ≡ parse t`.
  - `print_injective`: different valid values print differently.
- [lemmas/OverDepth.antt](lemmas/OverDepth.antt): what `TooDeep` means. `parse_value_over_no_deep`
  and `parse_value_over_add` tie it to the parser with a lower and a higher limit, and
  `accepted_not_too_deep` says that no accepted text is too deep.
- [lemmas/Keys.antt](lemmas/Keys.antt): `same_bytes_iff` and `find_last_is_first`.
- [lemmas/Repeats.antt](lemmas/Repeats.antt): why sorting is enough. `object_has_duplicate_keys`, which
  compares each key with every later one, stays the definition.
  - `duplicates_split`: it holds exactly if a key of the object itself repeats or some value has a
    duplicate key inside.
  - `repeats_moves`: putting names in another order changes nothing.
  - `sorted_repeats`: in a sorted list, a name repeats exactly if two neighbors are the same.
  - `sorted_neighbors`: the three together, for what the code computes.
- [lemmas/Measures.antt](lemmas/Measures.antt): the measures are the depth and the printed length.
- [lemmas/Integers.antt](lemmas/Integers.antt): integer texts are valid numbers.
- The other files in `lemmas/` support these. Termination sizes and loop invariants are in
  [proofs/Invariants.antt](proofs/Invariants.antt), and the remaining proofs are in `proofs/`.

## Source layout

- `src/lib.rt`: module declarations and public re-exports.
- `src/lexing.rt`: whitespace skipping and literal matching.
- `src/numbers.rt`: RFC 8259 number scanning, `as_u64`, and `as_i64`.
- `src/strings.rt`: string parsing (using `utf8::decode_one` and `utf8::encode_scalar`) and minimal
  canonical escaping.
- `src/values.rt`: `Limits`, `Error`, `Value`, `Model` impl, depth-bounded parser, and `parse`.
- `src/dropping.rt`: the destructor of `Value`.
- `src/validity.rt`: `is_valid`.
- `src/printing.rt`: canonical compact `print`.
- `src/keys.rt`: `has_duplicate_keys`, `parse_strict`, and `get`.
- `src/repeats.rt`: whether two members of one object have the same key.
- `src/measures.rt`: `depth_within` and `prints_within`.
- `src/integers.rt`: `from_u64` and `from_i64`.
- `src/tests.rt`: tests from `vectors/json/rfc8259.json` and 49 representative `y_`/`n_` cases from
  `vectors/json/jsontestsuite.json`.
- `src/tests_values.rt`: validity, duplicate keys, lookup, error reasons, and integers.
- `src/tests_sizes.rt`: repeated keys in objects of up to 1 MiB, and the measures.

## Checked

- `bazel build //crates/json:all` exits 0 with no axioms.
- `bazel test //crates/json:json_test` passes (17 passed, 0 failed): all 28 cases from
  `vectors/json/rfc8259.json`, 49 cases from `vectors/json/jsontestsuite.json`, depth and size limit
  checks, lone surrogates, canonical escaping, duplicate-key order, `as_u64`/`as_i64` boundary
  checks, hand-built values, duplicate keys at any depth, error reasons, `get`, integers, 64
  nested levels, 131,000 keys with and without a repeat, the depth and printed length of values, and
  dropping 1,000,000 nested levels.
- Break checks (each failed the build and was restored afterward):
  - `parse`: weakening `end == text.len()` to `end <= text.len()` fails on `values-parse`
    (`returns-clause-ok`).
  - `print`: swapping `b"true"` and `b"false"` fails on `printing-print` (`returns`).
  - `as_u64`: lowering the upper bound by 1 (`18446744073709551614`) fails on `numbers-as_u64`
    (`returns`).
  - `as_i64`: dropping the negative sign (`Some(mag as i64)`) fails on `numbers-as_i64`
    (`returns`).
  - `is_number_text`: accepting a number followed by more bytes fails on `validity-is_number_text`
    (`returns`).
  - `is_valid`: accepting every array fails on `validity-is_valid` (`returns-in-Array`).
  - `print`: a new function that prints an unchecked number text fails on its call to `print`
    (`print-requires`).
  - `has_duplicate_keys`: not looking inside arrays fails on `keys-has_duplicate_keys`
    (`returns-in-Array`).
  - Duplicate check, missing a repeat: looking at neighbors from the second pair on fails on
    `repeats-neighbors_repeat` (`loop-i-init`), and passing over a repeat inside a value fails on
    `keys-members_have_duplicate_keys` (`returns-then-has_duplicate_keys`).
  - Duplicate check, a false repeat: answering true after the last neighbor fails on
    `repeats-neighbors_repeat` (`returns`), and for an object with one key on `repeats-a_key_repeats`
    (`returns-then-len-lt2`).
  - `depth_within`: not counting a level fails on `measures-depth_within` (`returns-in-Array`).
  - `prints_within`: counting `\u0001` as five bytes fails on `measures-escaped`
    (`returns-then-b-lt32`), `{}` as one byte on `measures-after_value` (`returns-then-len-eq0-2`), and
    refusing a text of exactly the limit on `measures-spend` (`returns`).
  - `parse_strict`: skipping the duplicate check fails on `keys-parse_strict` (`returns-clause-ok`,
    `returns-clause-duplicate`). Reporting a duplicate as `InvalidSyntax` fails there too
    (`clause-duplicate`, `clause-syntax`).
  - `get`: returning another member fails on `keys-find_first` (`returns-then-same_bytes`).
  - Dropping: leaving the items in an array fails on `dropping-empty_into` (`returns-clause-flat`).
  - `from_u64`: writing `n / 2` fails on `integers-from_u64` (`returns-clause-text`). A wrong digit
    fails on `integers-push_digits` (`returns-then-n-lt10`).
  - `from_i64`: an off-by-one magnitude fails on `integers-from_i64` (`returns-clause-text`).
  - `parse`, size limit: `>=` for `>` fails on `values-parse` (`clause-err`, `clause-size`), and
    returning `InvalidSyntax` for a long text fails on `clause-size` and `clause-syntax`.
  - `parse`, depth limit: returning `InvalidSyntax` at the limit fails on `values-parse_value_depth`
    (`returns-then-rem_depth-eq0-clause-err`). Returning `DepthLimit` for trailing bytes fails on
    `values-parse` (`returns-clause-depth`).

## Not proved

Every contract in `src/` and every theorem in `lemmas/` is proved. These things are not stated as
contracts or theorems:

- Stack and heap use. No contract says that a given `max_depth` is safe. 64 is tested, not proved.
- Running time and timing side channels. Every function here returns early depending on the data.
- How long `print v` is, compared with the text that `v` came from (`prints_within` finds out). So `parse_limited_canonical`
  takes the size of the printed text as a condition.
- After `Error::DepthLimit`, whether the text would be accepted with a higher limit.
- That a printed text is the shortest one, or that number texts are canonical: `1.0` and `1` are
  different values here.
