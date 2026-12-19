# base64

RFC 4648 base64 encoding and strict decoding over bytes, in standard (section 4) and URL-safe (section 5) variants.

## What it promises

- `encode(bytes)` returns `specs.encode bytes.now`: standard alphabet (`A-Z`, `a-z`, `0-9`, `+`, `/`), three bytes per four characters, with `=` padding for one- or two-byte remainders.
- `encode_url(bytes)` returns `specs.encode_url bytes.now`: URL-safe alphabet (`A-Z`, `a-z`, `0-9`, `-`, `_`), no padding.
- `decode(text)` returns `specs.decode text.now`: strict standard decoder. Returns `None` on non-alphabet bytes, lengths not divisible by 4, missing or misplaced `=` padding, or non-zero unused trailing bits.
- `decode_url(text)` returns `specs.decode_url text.now`: strict URL-safe decoder. Returns `None` on non-alphabet bytes, any `=` padding, lengths congruent to 1 mod 4, or non-zero unused trailing bits.

All four functions are `#[total]`: they cannot panic and they terminate. Specifications live in [specs/Base64.antt](specs/Base64.antt) (re-exported from [specs/Lib.antt](specs/Lib.antt)). Loop invariants live in [proofs/Invariants.antt](proofs/Invariants.antt), and helper lemmas in [proofs/Lib.antt](proofs/Lib.antt).

Exported spec-level theorems in [lemmas/RoundTrip.antt](lemmas/RoundTrip.antt) (`Rattle.base64.specs.Lemmas.RoundTrip`):

- `decode-encode`: for every byte list `xs` (`AllBytes xs`), `decode (encode xs) ≡ Some xs`.
- `decode_url-encode_url`: for every byte list `xs` (`AllBytes xs`), `decode_url (encode_url xs) ≡ Some xs`.
- `all_bytes_of_get_elem?`: converts indexed `< 256` bounds (as on Rattle slices) into `AllBytes`.

## Checked

- `bazel build //crates/base64:all` exits 0 with no axioms and no `proved`, `unproved`, or `axioms` attributes in [BUILD.bazel](BUILD.bazel).
- `bazel test //crates/base64:base64_test` runs all seven RFC 4648 section 10 vectors (`vectors/encoding/base64.json`), URL-safe vectors, strict refusal cases (bad characters, wrong length, missing/misplaced/URL padding, non-zero trailing bits, whitespace), and a full 64-character alphabet and all-256-byte round-trip.
- Break checks confirmed the build rejects a wrong body in every public function:
  - `encode`: dropping the second `=` byte in the 1-byte remainder opens `encode-returns`.
  - `encode_url`: pushing `=` in the 2-byte remainder opens `encode_url-returns`.
  - `decode`: changing `while text.len() - i > 4` to `>= 4` opens `decode-returns-then-not-push_quad_std`.
  - `decode_url`: dropping the `rem == 2` branch opens `decode_url-returns`.

## Not proved

- Constant-time execution (outside Rattle's proof model; see `docs/DECISIONS.md` D7).
- Heap or stack exhaustion on huge inputs.
- Injectivity of `encode` / uniqueness of canonical decoding in the reverse direction (`encode (decode text) ≡ text` when `decode text ≡ Some bytes`), which was not requested.
