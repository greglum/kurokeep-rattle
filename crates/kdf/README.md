# kdf

Keys from keys, and keys from passwords: HMAC-SHA-256 (RFC 2104), HKDF-SHA-256 (RFC 5869), the
HKDF-Expand-Label of TLS 1.3 (RFC 8446, section 7.1) and PBKDF2 with HMAC-SHA-256 (RFC 8018).

## What it promises

Each function returns exactly what its definition in [specs/Lib.antt](specs/Lib.antt) says. The
definitions are written from the RFCs, with their section numbers. SHA-256 in them is the
specification of the `sha256` crate, which is written from FIPS 180-4.

- `hmac(key, message)` returns `specs.hmac`: 32 bytes. A key of more than 64 bytes is hashed first.
- `Hmac` takes a message in pieces. `specs.keyed k m` stands for a computation with the key `k` that has
  been fed `m`, whatever the pieces were.
  - `Hmac::new(key)` returns `specs.keyed key []`.
  - `update(bytes)` takes `specs.keyed k m` to `specs.keyed k (m ++ bytes)`, for every `k` and `m`.
  - `finish()` on `specs.keyed k m` returns `specs.hmac k m`, for every `k` and `m`.
- `verify(key, message, tag)` returns `true` exactly when `tag` equals the HMAC, all 32 bytes of it. A
  truncated tag is refused.
- `hkdf_extract(salt, ikm)` returns `specs.hkdf_extract`: 32 bytes.
- `hkdf_expand(prk, info, size)` returns `specs.hkdf_expand`: `size` bytes. The caller has to show that
  `size` is at most 255 * 32, the RFC's limit. `hkdf_expand_fits(size)` is `true` exactly then.
- `hkdf_expand_label(secret, label, context, size)` returns `specs.hkdf_expand_label`: `size` bytes. The
  label is given without its "tls13 " prefix. The caller has to show that the label has 1 to 249 bytes, the
  context at most 255, and that `size` is at most 255 * 32. `hkdf_expand_label_fits` is `true` exactly then.
- `pbkdf2(password, salt, iterations, size)` returns `specs.pbkdf2`: `size` bytes. The caller has to show
  that `iterations` is at least 1. `pbkdf2_fits(iterations, size)` is `true` exactly when that holds and
  `size` is at most (2^32 - 1) * 32, the RFC's limit.

All are total: they cannot panic and they terminate.

## Limits

- **PBKDF2 past (2^32 - 1) * 32 bytes.** The number of a block has 4 bytes, and wraps there, in the
  definition and in the code. The contract still holds, but the result is not the PBKDF2 of RFC 8018.
  `pbkdf2` does not refuse it: use `pbkdf2_fits`.
- **Messages of 2^61 bytes or more.** SHA-256 is not defined for them. See the `sha256` crate.

## Theorems for other crates

[lemmas/Outputs.antt](lemmas/Outputs.antt) can be imported as `Rattle.kdf.specs.Lemmas.Outputs`:

- `length-sha256`, `length-hmac`, `length-hkdf_extract`: each output has 32 bytes.
- `length-hkdf_expand`: the output has `size` bytes, for every `size`.
- `hkdf_extract-no-salt`: an empty salt gives what a salt of 32 zeros gives, which is what RFC 5869 asks
  for when no salt is provided.

## Checked

- `bazel build //crates/kdf:all` exits 0 with no axioms. No goal is open.
- `bazel test //crates/kdf:kdf_test` passes 57 tests, in about 8 seconds:
  - RFC 4231: all seven cases of `vectors/hmac/hmac-sha256.json`, each through `hmac`, `Hmac` in two
    pieces and `verify`. Test case 5 gives only the first 16 bytes of its tag: `hmac` is compared on those,
    and `verify` refuses the short tag.
  - RFC 5869: the three SHA-256 cases of `vectors/kdf/hkdf.json`. The other four there use SHA-1.
  - RFC 7914: both cases of `vectors/kdf/pbkdf2-hmac-sha256.json`, with 1 and 80,000 iterations. None is skipped.
  - RFC 8448, section 3: 22 secrets, keys and IVs of the first trace in `vectors/tls13/rfc8448.json`. The
    transcript hashes in the tests are computed from the messages in that file.
  - Project Wycheproof: 4 valid and 5 changed tags for HMAC, 4 HKDF cases, the largest HKDF size and
    one more, and 3 PBKDF2 cases. The largest output is compared by its SHA-256 digest.
  - 5 handwritten tests of the size limits, the empty salt and an empty tag.
- The build refuses each of these broken bodies:
  - `hmac` that feeds the key in place of the message; `Hmac::new` with 0x5d for 0x5c; `update` that feeds
    the outer hash; `finish` with the two hashes swapped; `verify` with the key and the message swapped;
  - `hkdf_extract` with the salt and the input swapped; `hkdf_expand` that counts blocks from 0;
    `hkdf_expand_label` with a wrong last byte in "tls13 ";
  - `pbkdf2` that numbers blocks from 0, or does one iteration too few;
  - `hkdf_expand_fits` and `pbkdf2_fits` with `<` for `<=`, and `hkdf_expand_label_fits` that allows a
    label of 255 bytes without counting the prefix.

## Not proved

- **Security.** Nothing here says that a tag is hard to forge, or that a derived key is hard to guess.
- **Timing.** The source has no branch and no index that depends on a byte of a key, a password, a message or
  a tag. It branches on their lengths, on the counts and on whether a key is longer than 64 bytes. That is
  checked by reading the source, not by proof. `verify` compares with `ct::equal`: see the `ct` crate.
- **Wiping.** Keys, passwords and intermediate values are not cleared from memory.
- **Strength of the inputs.** `pbkdf2` accepts any count of at least 1, and any salt. The caller has to
  choose a high count and a fresh salt.
- **Speed.** `pbkdf2` hashes the two key blocks again in each iteration, which takes about twice the time needed.
