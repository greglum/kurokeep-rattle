# chacha20poly1305

ChaCha20, Poly1305 and the AEAD made from them, as RFC 8439 defines them.

## What it promises

Each function returns exactly what its definition in `specs/` says. The definitions are written
from the RFC, with its section numbers.

- `chacha20_block(key, counter, nonce)` returns `specs.block`: the 64 bytes of one block (section 2.3).
- `chacha20_xor(key, counter, nonce, data)` replaces `data` by `specs.encrypt`: each byte xored with
  the key stream that starts at block `counter` (section 2.4). The caller has to show that the number
  of the last block fits in 32 bits.
- `poly1305(key, message)` returns `specs.poly1305`: the tag of 16 bytes (section 2.5). The definition
  is plain arithmetic on natural numbers modulo 2^130 - 5, with no limbs.
- `seal(key, nonce, aad, plaintext)` returns `specs.seal`: the ciphertext, then its tag (section 2.8).
  The caller has to show that the plaintext has at most 64 * (2^32 - 1) bytes, the RFC's limit.
- `open(key, nonce, aad, sealed)` returns `specs.unseal`: the plaintext if the last 16 bytes are the tag
  of what is before them, and `None` if not, or if there are fewer than 16 bytes. The same limit
  applies, plus 16 bytes for the tag. (`open` is a reserved word in specifications, hence the other name.)

All are total: they cannot panic and they terminate.

The definitions are RFC 8439 only where the RFC is defined: block numbers below 2^32, and associated
data below 2^64 bytes. They give a result outside of that too, which is not the RFC's. The code
cannot get there: the `requires` above bound the block numbers, and a slice is shorter than 2^64 bytes.

## Theorems for other crates

[lemmas/Opening.antt](lemmas/Opening.antt) can be imported as
`Rattle.chacha20poly1305.specs.Lemmas.Opening`. These hold for all lists, with no condition on lengths
other than those named:

- `unseal-seal`: opening what was sealed, with the same key, nonce and associated data, gives the
  plaintext back.
- `unseal-refuses`: if the 16 bytes that came are not the tag of the ciphertext, the result is `None`.
- `unseal-short`: fewer than 16 bytes give `None`.
- `unseal-sealed`: whatever opens to a plaintext is exactly what `seal` makes of that plaintext. So no
  other text opens to it.
- `length-tag`, `length-poly1305`: a tag has 16 bytes.
- `encrypt-twice`: encrypting twice gives the text back.

## How it is built

- ChaCha20 works on 16 words, with `wrapping_add`, `^` and `rotate_left`.
- Poly1305 holds its sum as two limbs of 64 bits and a small third one. A step takes six products of
  64 bits each. The clamped key's high half is a multiple of 4, so what passes 2^130 comes back
  without a long reduction. The last reduction adds 5 times a carry instead of choosing between two
  numbers, so it needs neither a branch nor a mask.
- `seal` and `open` copy the associated data and the ciphertext once, to lay out what the tag covers.
  The room for that copy is reserved once.
- `open` compares the tags with `hex::equal_fixed`, which always reads all 16 bytes.

## Checked

- `bazel build //crates/chacha20poly1305:all` exits 0 with no axioms.
- `bazel test //crates/chacha20poly1305:chacha20poly1305_test` runs 52 tests:
  - every case in `vectors/aead/` (RFC 8439 sections 2.3.2, 2.4.2, 2.5.2, 2.6.2 and 2.8.2, and
    appendices A.2, A.3 and A.5);
  - 14 valid Wycheproof cases, and 10 with a changed tag;
  - one Wycheproof text that opens, and then is refused with a changed ciphertext, associated data,
    key or nonce, and the tag kept;
  - the tag of the empty message, the block with the last number, 2^32 - 1, and inputs too short for
    a tag. These are not published cases.
- The build refuses each of these broken bodies:
  - the block function with 9 double rounds, or with a wrong rotation;
  - `chacha20_xor` whose block counter never advances, or that reads the next byte of the stream;
  - `poly1305` that drops the last short block, leaves out the byte 0x01, folds 2^130 back 4 times and
    not 5, skips the last reduction, or clamps the key wrongly;
  - `seal` that swaps the associated data and the ciphertext in the tag, or encrypts from counter 0;
  - `open` that leaves the associated data out of the tag, or answers a wrong tag with an empty text.

## Not proved

- **Security.** Nothing here says that ChaCha20 is hard to predict or that a tag is hard to forge.
- **Fresh nonces.** Sealing twice with the same key and nonce breaks the AEAD, and reusing a Poly1305
  key breaks Poly1305. `chacha20_xor` with `counter` 0 uses the block that the AEAD takes its
  Poly1305 key from. The caller has to prevent all three.
- **Timing.** The source has no branch and no index that depends on the key, the text or a tag, except
  the branch in `open` on the answer of the whole comparison, which the caller sees anyway. That is a
  property of how it is written, and the contracts don't cover it. In one build of the tests, the
  compiled functions were read too: their conditional jumps depend only on lengths, loop counters, the
  stack limit and that answer, and they have no division. Other builds may differ.
- **Wiping.** Keys, key streams and the sum are not erased from memory after use.
