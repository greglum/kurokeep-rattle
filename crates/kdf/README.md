# kdf

Keys from keys, and keys from passwords:

| | SHA-256 | SHA-384 | SHA-512 |
| --- | --- | --- | --- |
| HMAC (RFC 2104) | `hmac`, `Hmac`, `verify` | `hmac384`, `Hmac384`, `verify384` | `hmac512`, `verify512` |
| HKDF (RFC 5869) | `hkdf_extract`, `hkdf_expand` | `hkdf_extract384`, `hkdf_expand384` | |
| HKDF-Expand-Label (RFC 8446, section 7.1) | `hkdf_expand_label` | `hkdf_expand_label384` | |
| PBKDF2 (RFC 8018) | `pbkdf2` | | |

The TLS 1.3 suite TLS_AES_256_GCM_SHA384 needs the SHA-384 column.

## What it promises

Each function returns exactly what its definition in [specs/Lib.antt](specs/Lib.antt) says. The
definitions are written from the RFCs, with their section numbers. As in the RFCs, HMAC and HKDF are defined
once, over any hash function, with its block size and its output size. The names below are those definitions
at 64 and 32 bytes for SHA-256, 128 and 48 for SHA-384, and 128 and 64 for SHA-512. The hash functions are the
specifications of the `sha256` and `sha512` crates, which are written from FIPS 180-4.

- `hmac(key, message)` returns `specs.hmac`: 32 bytes. A key of more than 64 bytes is hashed first.
  The key may have any length, also 0.
- `Hmac` takes a message in pieces. `specs.keyed k m` stands for a computation with the key `k` that has
  been fed `m`, whatever the pieces were.
  - `Hmac::new(key)` returns `specs.keyed key []`.
  - `update(bytes)` takes `specs.keyed k m` to `specs.keyed k (m ++ bytes)`, for every `k` and `m`.
  - `finish()` on `specs.keyed k m` returns `specs.hmac k m`, for every `k` and `m`.
  - `fork(&self)` returns a second computation in the same state. One `Hmac` that has only its key can serve
    many messages, a fork for each, and the key is hashed once.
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

- `hmac384`, `Hmac384`, `verify384`, `hkdf_extract384`, `hkdf_expand384` and `hkdf_expand_label384` say the
  same with `specs.hmac384`, `specs.keyed384` and so on. What differs: a key is hashed first if it has more than
  128 bytes, a tag and a PRK have 48 bytes, and a size is at most 255 * 48. `hkdf_expand384_fits` and
  `hkdf_expand_label384_fits` are `true` exactly when the caller may call the function.
- `hmac512(key, message)` returns `specs.hmac512`, 64 bytes, and `verify512` accepts exactly that tag.

All are total: they cannot panic and they terminate.

## How it is proved

[src/digest.rt](src/digest.rt) has a trait for a hash function with blocks of `B` bytes and digests of `L`. Its
ghost members are the function that it computes and the state after each message, and its methods' contracts
are in terms of those. `Sha256`, `Sha384` and `Sha512` implement it with their own contracts.
[src/keyed.rt](src/keyed.rt) has the key block, the two hashes of HMAC and the blocks of HKDF-Expand over that
trait. Each has one body, and one proof in [proofs/Keyed.antt](proofs/Keyed.antt) that holds for every hash
function. The public functions only pick a hash function, so their proofs are a few lines each. PBKDF2 is written
for SHA-256 alone.

## Limits

- **HMAC messages of 2^61 - 64 bytes or more.** SHA-256 is defined below 2^61 bytes, and the inner hash takes a
  key block of 64 bytes before the message. Nothing reports a longer message. See the `sha256` crate. For SHA-384
  and SHA-512 the limit is 2^125 - 128 bytes, which only a stream could reach.
- **Short pseudorandom keys.** RFC 5869 asks for a PRK of at least the digest's size, 32 bytes or 48. The four
  expand functions do not check that, and accept a shorter one.
- **The definitions go further than the RFCs.** `specs.hkdf_expand_with`, `specs.hkdf_label` and `specs.pbkdf2` give
  some list for every size and every count, but outside the limits above that list is not what the RFC
  defines. No caller can reach it through the code, because of the `requires`.

## Theorems for other crates

[lemmas/Outputs.antt](lemmas/Outputs.antt) can be imported as `Rattle.kdf.specs.Lemmas.Outputs`:

- `length-sha256`, `length-hmac`, `length-hkdf_extract`: each output has 32 bytes. `length-sha384`,
  `length-hmac384` and `length-hkdf_extract384`: 48 bytes. `length-sha512` and `length-hmac512`: 64 bytes.
- `length-hkdf_expand` and `length-hkdf_expand384`: the output has `size` bytes, for every `size`, also past the
  RFC's limit.
- `length-hmac_with` and `length-hkdf_blocks_with`: the same for any hash function whose digests have one size.
- `hkdf_extract-no-salt` and `hkdf_extract384-no-salt`: an empty salt gives what a salt of 32 or 48 zeros gives,
  which is what RFC 5869 asks for when no salt is provided.

## Checked

- `bazel build //crates/kdf:all` exits 0 with no axioms. No goal is open.
- `bazel test //crates/kdf:kdf_test` passes 115 tests. For SHA-256:
  - RFC 4231: all seven cases of `vectors/hmac/hmac-sha256.json`, each through `hmac`, `Hmac` in two
    pieces and `verify`. Cases 6 and 7 have the same key, and one more test makes both tags from forks of one
    `Hmac`. Test case 5 gives only the first 16 bytes of its tag: `hmac` is compared on those,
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
- For SHA-384 and SHA-512:
  - RFC 4231: all seven cases of `vectors/hmac/hmac-sha384.json` and of `vectors/hmac/hmac-sha512.json`, and
    cases 6 and 7 from forks of one `Hmac384`.
  - Project Wycheproof: 3 valid and 2 changed tags for HMAC-SHA-384, 2 valid and 2 changed ones for HMAC-SHA-512,
    4 HKDF-SHA-384 cases, the largest size and one more.
  - **Computed, not published:** a TLS 1.3 key schedule over SHA-384, from the early secret to the client's
    `verify_data`. All five traces of RFC 8448 use TLS_AES_128_GCM_SHA256, so no vector file here has such values.
    Also the size limits, keys of 128 and 129 bytes, tags of other lengths, the empty salt and a size of 0. The
    expected bytes come from Python's `hmac` module.
- The build refused each of these broken bodies. This list was run before the code was shared between hash
  functions and PBKDF2 kept its states, and has not been run again since:
  - `hmac` that feeds the key in place of the message; `Hmac::new` with 0x5d for 0x5c; `update` that feeds
    the outer hash; `finish` with the two hashes swapped; `verify` with the key and the message swapped;
  - `hkdf_extract` with the salt and the input swapped; `hkdf_expand` that counts blocks from 0;
    `hkdf_expand_label` with a wrong last byte in "tls13 ";
  - `pbkdf2` that numbers blocks from 0, does one iteration too few, or swaps the two key blocks;
  - a key block that is padded with a byte other than 0;
  - `pbkdf2_fits` that allows one byte too many;
  - `hkdf_expand_fits` and `pbkdf2_fits` with `<` for `<=`, and `hkdf_expand_label_fits` that allows a
    label of 255 bytes without counting the prefix.
- The build of the present code refuses each of these. There is one or more for each function that is new with
  SHA-384, SHA-512 and `fork`:
  - `Hmac::fork` and `Hmac384::fork` that copy the inner hash twice; `Hmac384::new` and `Hmac384::finish` with the
    two hashes swapped; `Hmac384::update` that feeds the outer hash;
  - `hmac384` and `hmac512` with the key and the message swapped, and `verify384` and `verify512` likewise;
  - `hkdf_extract384` with the salt and the input swapped; `hkdf_expand384` that makes one block too few for some
    sizes; `hkdf_expand384_fits` with `<` for `<=`; `hkdf_expand_label384_fits` with the limit of SHA-256;
    `hkdf_expand_label384` that puts the label in place of the context;
  - in the shared code: 0x5d for 0x5c, a key of exactly one block hashed, blocks counted from 0,
    `|` for `^`; the SHA-384 digest of nothing for that of the key;
  - `pbkdf2` that feeds the xor so far in place of the last U.
- The build also refused `pbkdf2`, in that earlier version, if its `requires` allows 2^32 * 32 bytes: the block count no longer fits in
  its 4 bytes.

## Not proved

- **Security.** Nothing here says that a tag is hard to forge, or that a derived key is hard to guess.
- **Timing.** The source has no branch and no index that depends on a byte of a key, a password, a message or
  a tag. That is checked by reading the source, not by proof. `verify` compares with `ct::equal`: see the
  `ct` crate. These do show in the time:
  - Of a key or a password: whether it has more than one block (64 bytes for SHA-256, 128 for the
    others), and its length, since the code copies or hashes as many bytes as there are. **The length of a
    password is often a secret**, for example in SCRAM. `pbkdf2` reads the password once per call, to make the two hash states, and all blocks and
    iterations work on forks of those. A caller that has to hide the length has to do so before it calls.
  - The lengths of messages, salts, labels, contexts and infos, the sizes and the iteration count.
- **Wiping.** Keys, passwords and intermediate values are not cleared from memory. `Hmac` and `Hmac384` are kept
  and forked, so what they hold matters. Each holds two hash states, and each state has two parts:
  - The hash value after the key block. Whoever reads the two hash values can compute the HMAC of any message
    under that key, without the key. For PBKDF2 they are enough to test guesses, or to derive any key from that
    password.
  - The buffer of the hash function. After a full block it still has the bytes of that block, here K xor ipad or
    K xor opad. **The key itself, or the digest of a long one, follows from those by one xor.** Feeding and
    finishing a fork overwrites its own buffers, but not those of the original.

  Each fork is one more copy of both. Treat an `Hmac` as the key. They are on the stack unless the caller puts
  them elsewhere, and nothing wipes them when they are dropped.
- **Strength of the inputs.** `pbkdf2` accepts any count of at least 1, and any salt. The caller has to
  choose a high count and a fresh salt.
- **Speed.** `pbkdf2`, `hkdf_expand` and `hkdf_expand384` hash the key once, and fork the two states for each
  message. So an iteration of `pbkdf2` hashes two SHA-256 blocks, where it hashed four before. The case of
  RFC 7914 with 80,000 iterations and 64 bytes went from 0.328 to 0.193 seconds of processor time (medians of
  seven alternating runs of the test program on a busy machine; ranges 0.319 to 0.334 and 0.185 to 0.203).
  Why it is not half was not measured. Each iteration now also copies the states, and ends in generic code.
