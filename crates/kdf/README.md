# kdf

Keys from keys, and keys from passwords: HMAC-SHA-256 (RFC 2104), HKDF-SHA-256 (RFC 5869), the
HKDF-Expand-Label of TLS 1.3 (RFC 8446, section 7.1) and PBKDF2 with HMAC-SHA-256 (RFC 8018).

## What it promises

Each function returns exactly what its definition in [specs/Lib.antt](specs/Lib.antt) says. The
definitions are written from the RFCs, with their section numbers. SHA-256 in them is the
specification of the `sha256` crate, which is written from FIPS 180-4.

- `hmac(key, message)` returns `specs.hmac`: 32 bytes. A key of more than 64 bytes is hashed first.
  The key may have any length, also 0.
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
  A size of 0 gives the empty string.
- `hkdf_expand_label(secret, label, context, size)` returns `specs.hkdf_expand_label`: `size` bytes. The
  label is given without its "tls13 " prefix. The caller has to show that the label has 1 to 249 bytes, the
  context at most 255, and that `size` is at most 255 * 32. `hkdf_expand_label_fits` is `true` exactly then.
- `pbkdf2(password, salt, iterations, size)` returns `specs.pbkdf2`: `size` bytes. The caller has to show
  that `iterations` is at least 1 and that `size` is at most (2^32 - 1) * 32. Both are the RFC's limits.
  `pbkdf2_fits(iterations, size)` is `true` exactly when both hold. A size of 0 gives the empty string. That
  is an extension: the RFC asks for a positive size.

All are total: they cannot panic and they terminate.

## Limits

- **HMAC messages of 2^61 - 64 bytes or more.** SHA-256 is defined below 2^61 bytes, and the inner hash takes a
  key block of 64 bytes before the message. Nothing reports a longer message. See the `sha256` crate.
- **Short pseudorandom keys.** RFC 5869 asks for a PRK of at least 32 bytes. `hkdf_expand` and
  `hkdf_expand_label` do not check that, and accept a shorter one.
- **The definitions go further than the RFCs.** `specs.hkdf_expand`, `specs.hkdf_label` and `specs.pbkdf2` give
  some list for every size and every count, but outside the limits above that list is not what the RFC
  defines. No caller can reach it through the code, because of the `requires`.

## Theorems for other crates

[lemmas/Outputs.antt](lemmas/Outputs.antt) can be imported as `Rattle.kdf.specs.Lemmas.Outputs`:

- `length-sha256`, `length-hmac`, `length-hkdf_extract`: each output has 32 bytes.
- `length-hkdf_expand`: the output has `size` bytes, for every `size`, also past the RFC's limit.
- `hkdf_extract-no-salt`: an empty salt gives what a salt of 32 zeros gives, which is what RFC 5869 asks
  for when no salt is provided.

## Checked

- `bazel build //crates/kdf:all` exits 0 with no axioms. No goal is open.
- `bazel test //crates/kdf:kdf_test` passes 68 tests:
  - RFC 4231: all seven cases of `vectors/hmac/hmac-sha256.json`, each through `hmac`, `Hmac` in two
    pieces and `verify`. Test case 5 gives only the first 16 bytes of its tag: `hmac` is compared on those,
    and `verify` refuses the short tag.
  - RFC 5869: the three SHA-256 cases of `vectors/kdf/hkdf.json`. The other four there use SHA-1.
  - RFC 7914: both cases of `vectors/kdf/pbkdf2-hmac-sha256.json`, with 1 and 80,000 iterations. None is skipped.
  - RFC 8448, section 3: 22 secrets, keys and IVs of the first trace in `vectors/tls13/rfc8448.json`. The
    transcript hashes in the tests are computed from the messages in that file. Also the `verify_data` of both
    Finished messages, which is an HMAC of a transcript hash.
  - RFC 7677, section 3: the SCRAM-SHA-256 example of `vectors/pgwire/scram-sha256.json`. The file publishes
    the client proof and the server signature, and the tests compare those. The salted password and the
    client, stored and server keys are steps on the way, and are not published.
  - Project Wycheproof: 4 valid and 5 changed tags for HMAC, 4 HKDF cases, the largest HKDF size and
    one more, and 3 PBKDF2 cases. The largest output is compared by its SHA-256 digest.
  - 12 handwritten tests: the size limits, sizes of 0, the longest label and context, keys of 0, 64 and
    65 bytes, tags of 0, 31 and 33 bytes, the empty salt, and an `Hmac` that is fed nothing. Their expected
    bytes come from Python's `hmac` module.
- The build refuses each of these broken bodies:
  - `hmac` that feeds the key in place of the message; `Hmac::new` with 0x5d for 0x5c; `update` that feeds
    the outer hash; `finish` with the two hashes swapped; `verify` with the key and the message swapped;
  - `hkdf_extract` with the salt and the input swapped; `hkdf_expand` that counts blocks from 0;
    `hkdf_expand_label` with a wrong last byte in "tls13 ";
  - `pbkdf2` that numbers blocks from 0, does one iteration too few, or swaps the two key blocks;
  - a key block that is padded with a byte other than 0;
  - `pbkdf2_fits` that allows one byte too many;
  - `hkdf_expand_fits` and `pbkdf2_fits` with `<` for `<=`, and `hkdf_expand_label_fits` that allows a
    label of 255 bytes without counting the prefix.
- The build also refuses `pbkdf2` if its `requires` allows 2^32 * 32 bytes: the block count no longer fits in
  its 4 bytes.

## Not proved

- **Security.** Nothing here says that a tag is hard to forge, or that a derived key is hard to guess.
- **Timing.** The source has no branch and no index that depends on a byte of a key, a password, a message or
  a tag. That is checked by reading the source, not by proof. `verify` compares with `ct::equal`: see the
  `ct` crate. These do show in the time:
  - Of a key or a password: whether it has more than 64 bytes, and its length, since the code copies or
    hashes as many bytes as there are. **The length of a password is often a secret**, for example in
    SCRAM. `pbkdf2` reads the password once per call, to make two blocks of 64 bytes, and all blocks and
    iterations work on those. A caller that has to hide the length has to do so before it calls.
  - The lengths of messages, salts, labels, contexts and infos, the sizes and the iteration count.
- **Wiping.** Keys, passwords and intermediate values are not cleared from memory. The key blocks are arrays on
  the stack, so they are not left in freed heap memory, but they are left on the stack.
- **Strength of the inputs.** `pbkdf2` accepts any count of at least 1, and any salt. The caller has to
  choose a high count and a fresh salt.
- **Speed.** `pbkdf2` makes the two key blocks once per call, but hashes both again in each iteration. That is
  four SHA-256 blocks for each iteration, where two are enough if the hash state after a key block is kept.
  That needs either a copy of `sha256::Sha256` with a contract, or a proof here over `sha256::compress`. The case of RFC 7914 with 80,000 iterations and
  64 bytes takes about 0.23 seconds of processor time in the test program.
