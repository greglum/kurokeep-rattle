# base64

RFC 4648 base64 encoding and strict decoding over bytes, in standard (section 4) and URL-safe (section 5 alphabet, padding omitted as section 3.2 permits; padded input is refused) variants.

## What it promises

- `encode(bytes)` returns `specs.encode bytes.now`: standard alphabet (`A-Z`, `a-z`, `0-9`, `+`, `/`), three bytes per four characters, with `=` padding for one- or two-byte remainders.
- `encode_branchless(bytes)` returns the same `specs.encode bytes.now`, for bytes that are secret. No branch and no index depends on what the bytes are, only on how many there are.
- `encode_url_nopad(bytes)` returns `specs.encode_url_nopad bytes.now`: section 5 alphabet (`A-Z`, `a-z`, `0-9`, `-`, `_`), padding omitted as section 3.2 permits.
- `decode(text)` returns `specs.decode text.now`: strict standard decoder. Returns `None` on non-alphabet bytes, lengths not divisible by 4, missing or misplaced `=` padding, line breaks or other whitespace, or non-zero unused trailing bits. Because `decode` refuses line breaks, PEM text must be stripped first.
- `decode_url_nopad(text)` returns `specs.decode_url_nopad text.now`: strict URL-safe decoder (section 5 alphabet, padding omitted as section 3.2 permits; padded input is refused). Returns `None` on non-alphabet bytes, any `=` padding, lengths congruent to 1 mod 4, line breaks or other whitespace, or non-zero unused trailing bits.

All five functions are `#[total]`: they cannot panic and they terminate. Specifications live in [specs/Base64.antt](specs/Base64.antt) (re-exported from [specs/Lib.antt](specs/Lib.antt)). Loop invariants live in [proofs/Invariants.antt](proofs/Invariants.antt), and helper lemmas in [proofs/Lib.antt](proofs/Lib.antt).

Exported spec-level theorems in [lemmas/RoundTrip.antt](lemmas/RoundTrip.antt) (`Rattle.base64.specs.Lemmas.RoundTrip`):

- `decode-encode`: for every byte list `xs` (`AllBytes xs`), `decode (encode xs) ≡ Some xs`.
- `decode_url_nopad-encode_url_nopad`: for every byte list `xs` (`AllBytes xs`), `decode_url_nopad (encode_url_nopad xs) ≡ Some xs`.
- `decode-some-encode`: for every `t` and `xs`, `decode t ≡ Some xs → encode xs ≡ t` (proves canonical strict decoding, including trailing-bit checks).
- `decode_url_nopad-some-encode_url_nopad`: for every `t` and `xs`, `decode_url_nopad t ≡ Some xs → encode_url_nopad xs ≡ t`.
- `all_bytes_of_get_elem?`: converts indexed `< 256` bounds (as on Rattle slices) into `AllBytes`.

## Checked

- `bazel build //crates/base64:all` exits 0 with no axioms and no `proved`, `unproved`, or `axioms` attributes in [BUILD.bazel](BUILD.bazel).
- `bazel test //crates/base64:base64_test` runs the seven RFC 4648 section 10 vectors (`vectors/encoding/base64.json`), for `encode_branchless` too, plus handwritten URL-safe no-pad cases, handwritten strict refusal cases (characters outside the alphabet, wrong length, missing/misplaced/URL padding, non-zero trailing bits, whitespace, and LF/CRLF line breaks), and a handwritten full 64-character alphabet and all-256-byte round-trip.
- Break checks confirmed the build rejects a wrong body in every public function (restored afterward).

## Not proved

- Timing. All functions but `encode_branchless` branch on input data, and the decoders return early. `encode_branchless` is written without such branches, with masks that pass through `std::hint::black_box`. The machine code of one build with `o3` was read: its conditional jumps and moves depend on lengths, capacities and the stack limit only, and there is no table. The contract does not cover this, and another compiler could do otherwise.
- Heap or stack exhaustion on huge inputs.
