# p256

ECDSA signatures (made and checked) and key agreement on P-256 (secp256r1), for TLS 1.3 and signed tokens.

## What it promises

- `decode_point(bytes)` returns exactly `specs.decode_point bytes`: the two coordinates of a point in
  SEC 1's uncompressed form (0x04, X, Y; 65 bytes), each as four words, the lowest first (`specs.decoded` reads
  them as numbers). It refuses another
  length or first byte, a coordinate that is not below p, and a point that is not on the curve.
- `ecdh(private, peer)` returns exactly `specs.ecdh private peer` (SP 800-56A, section 5.7.1.2): the X of
  private * peer as 32 bytes, the highest first, or `None` if the peer's point is refused or the product is the
  point at infinity. Any 32 bytes are taken as the private number. A caller that makes keys has to pick one from
  1 to n - 1.
- `verify(public, digest, r, s)` returns exactly `specs.verify public digest r s` (FIPS 186-5, section 6.4.2):
  r and s have to be from 1 to n - 1, and the X of u1 * G + u2 * Q modulo n has to be r.
- `verify_message(public, message, r, s)` is the same for the SHA-256 hash of a message.
- `sign(private, digest)` returns exactly `specs.sign private digest`: r and s, 32 bytes each, the highest first, by
  the signing equation of FIPS 186-5 (section 6.4.1) with the nonce of RFC 6979 (section 3.2, HMAC-SHA-256). The same
  key and digest always give the same signature. It returns `None` if the private key is 0 or is not below n, and if
  16 candidates for the nonce in a row do not serve (see "Choices").
- `sign_message(private, message)` is the same for the SHA-256 hash of a message.
- `public_key(private)` returns exactly `specs.public_key private`: the point private * G in SEC 1's uncompressed form
  (0x04, X, Y; 65 bytes), or `None` if the private key is 0 or is not below n, and only then.

**What is signed is accepted.** `signed_verifies` in [lemmas/Signing.antt](lemmas/Signing.antt) says: for every private
key and every digest, if `sign` gives a signature, then `public_key` gives a public key, and `verify` with that key and
that digest accepts the signature's two halves. It has no other hypothesis. `signed_message_verifies` is the same for
messages. With them are `key_exists` (each private key from 1 to n - 1 has a public key, and `decode_point` takes it) and
`more_tries` (a higher limit on the candidates never changes a signature).

All are total: they cannot panic and they terminate, for every input. A message has to be below 2^61 bytes for
its hash to be SHA-256 (see the `sha256` crate). Reading r and s out of a DER signature is left to the caller.

## The definitions

- [specs/Field.antt](specs/Field.antt): the prime p, the order n, and arithmetic on natural numbers modulo each.
- [specs/Curve.antt](specs/Curve.antt): the curve, its points with the one at infinity, the affine law of
  addition, a multiple as repeated addition, and the base point.
- [specs/Schemes.antt](specs/Schemes.antt): decoding, key agreement and verification.
- [specs/Signing.antt](specs/Signing.antt): the signing equation, the generator of nonces over the `kdf` crate's
  `hmac`, signatures and public keys as bytes.
- [specs/Held.antt](specs/Held.antt): what the code's words stand for. Contracts of private
  functions use it, and `decode_point` uses `value` and `decoded`, which read four words as a number.

## The layers

| Layer | Code | Contract | State |
| --- | --- | --- | --- |
| Field modulo p | `montgomery.rt`, `field.rt` | each operation is that of the specification | proved |
| Numbers modulo n | `montgomery.rt`, `scalar.rt` | the same | proved |
| Point formulas | `point.rt`: `add` | the complete formula, which is the affine law for all pairs of points | proved |
| Multiple of a point | `point.rt`: `multiply` | repeated addition | proved |
| Decoding | `schemes.rt`: `decode_point` | equal to the specification | proved |
| Key agreement | `schemes.rt`: `ecdh` | equal to the specification | proved |
| Verification | `schemes.rt`: `verify`, `verify_message` | equal to the specification | proved |
| Nonces | `nonce.rt` | the steps of RFC 6979, section 3.2 | proved |
| Signing and public keys | `signing.rt`: `sign`, `sign_message`, `public_key` | equal to the specification | proved |

## How the proof goes

An element is four 64-bit words in Montgomery's form. Any four words are an element, so there is no bound on a
limb beside that of its type.

- **p is prime.** `lemmas/PrimeP.antt` checks a certificate with Pocklington's test. So Fermat's theorem gives
  the inverse, and a product is 0 only if a factor is.
- **n is prime,** by the same test in `lemmas/PrimeN.antt`. The specification writes the inverse of s, which FIPS
  186-5 asks for, as s^(n - 2) modulo n. The same file proves that s times this is 1 for every s from 1 to n - 1.
- **The complete formula is the affine law.** The code adds points by algorithm 4 of IACR ePrint 2015/1060.
  Equal points, opposite points and the point at infinity are cases of the proof, and are no branches
  in the code. The formula is complete because no point has y = 0, which `lemmas/NoRoot.antt` proves.
- **Identities are computed.** `lemmas/Tower.antt` has polynomials in the coordinates of up to three points, and
  a proof that computing with them is sound. The identities between points then hold by evaluation.
- **Doubling and adding is repeated addition.** This needs (P + Q) - Q = P and (U - Q) + (V + Q) = U + V, which
  are proved for all points. The rest of associativity is not needed, and not stated.
- **n is the order of G.** `lemmas/Order.antt` evaluates the complete formula along the bits of n and finds the point at
  infinity. As n is prime, no multiple of G by 1 to n - 1 is that point.
- **A signature is accepted** because, with s = k^-1 * (e + r * d) and w = s^-1, the two numbers u1 = e * w and
  u2 = r * w have u1 + u2 * d = k modulo n. So u1 * G + u2 * (d * G) = k * G, whose X gave r (`lemmas/Equation.antt`).

## Choices

- **At most 16 candidates.** RFC 6979 goes on until a nonce serves, and gives no bound. `sign` stops after 16 and
  returns `None`. A candidate is n or more with a chance of about 2^-32, if HMAC's output looks random, so
  16 in a row have a chance of about 2^-512. This number is an estimate, and not a theorem.
- **r = 0 or s = 0.** FIPS 186-5 (step 11) fails for a deterministic nonce. RFC 6979 (section 3.2, step h.3) takes the
  next candidate when r is 0. `sign` takes the next candidate for both.
- **No low s.** Neither standard asks for s to be at most n / 2, and `verify` takes both s and n - s. RFC 6979's own
  signature of "sample" has a high s, so a signer that changed it would not match the RFC. A caller whose peer asks for
  low s has to replace a high s by n - s.

## Checked

- `bazel build //crates/p256:all` passes and lists no axiom, so each contract above is proved.
- `bazel test //crates/p256:p256_test` passes 174 tests. Those from published vectors name theirs:
  - NIST's vectors for key agreement (5) and signatures with SHA-256 (8).
  - Wycheproof's `ecdh_secp256r1_ecpoint_test`, for shared secrets at the edges and refused points, and
    `ecdsa_secp256r1_sha256_test` and `ecdsa_secp256r1_sha256_p1363_test`, for r and s that are 0, out of range or
    at the edges, and changed hashes. In the first of the two for signatures, r and s are DER, and were taken out
    by hand.
  - RFC 6979's appendix A.2.5 (P-256 with SHA-256, both messages): the public key, the nonces and the signatures. They
    were taken from the RFC's text, and each signature is given to `verify` too.
  - Signing with keys that are plain patterns: 1, 2, 32 bytes of 1, and n - 1, with a digest of zeros and one above n.
    The expected bytes come from integer arithmetic in Python, by a program that gives the RFC's values too. The same
    program gives the state after a candidate that does not serve, which no published case reaches.
  - Refused: the private keys 0, n, n + 1 and 2^256 - 1, nonces out of range, and an s of 0. When one bit of the digest
    changes, the signature is another, and neither digest takes the signature of the other.
  - Also for signing: the equation gives nothing for a nonce of 0 or n. A digest of n signs as a digest of 0 does, and
    n - 1 does not. A first candidate that gives s = 0 is passed over and the second one signs. That case is built
    with the crate's own generator, as `sign` does not reach it.
  - Our own: the multiples of G by 0 and by n are refused, and so is a signature when one bit of the digest changes.
  - Built by hand: a coordinate that only the range check refuses (p for x = 0, and y + p for a small y),
    `decode_point` on other forms and lengths, `verify` with refused keys, a hash above n, r = n, and a private
    number of n + 1.
- Broken bodies are refused by the build. Each of these leaves a goal open:

| Function | Change | Open goal |
| --- | --- | --- |
| `decode_point` | first byte 5, not 4 | `schemes-is_point-returns` |
| `decode_point` | X and Y swapped in the result | `schemes-decode_point-returns` |
| `ecdh` | y read from the place of x | `schemes-ecdh-multiply-product-requires`, `schemes-ecdh-returns` |
| `ecdh`, `verify` | the scalar's bits in the wrong order in a byte | `point-scalar_bit-returns` |
| `ecdh`, `verify` | b of the curve off by one | `schemes-on_curve-returns`, `point-add-returns` |
| `verify` | y read from the place of x | `schemes-verify-accepts-requires` |
| `verify` | n off by two in the range of r and s | `schemes-in_range-returns` |
| `verify` | infinity tested on u1 * G, not on the sum | `schemes-accepts-returns` |
| `verify_message` | r and s swapped | `schemes-verify_message-returns` |
| `sign` | the private key's range check looks at another number | `signing-sign-returns-then-not-is_scalar`, `signing-sign-returns` |
| `sign` | the private key, not the digest, reduced for the nonce | `signing-sign-returns` |
| `sign` | s before r in the result | `signing-signature_bytes-returns` |
| `sign_message` | the private key hashed, not the message | `signing-sign_message-returns` |
| `sign`, `public_key` | the range check asks for one of its two conditions | `signing-is_scalar-returns` |
| `sign_with` (private) | the nonce's range check looks at another number | `signing-sign_with-returns-then-not-is_scalar`, `signing-sign_with-returns` |
| `equation` (private) | k^-1 * (r + e * d), with r and the hash swapped | `signing-equation-returns`, `signing-equation-returns-then-none-no_s` |
| `equation` (private) | the inverse of another number than k | the same two |
| `first_signed` (private) | the next state made from the state before the candidate | `signing-first_signed-loop-i-preserved` |
| `mix` (private) | the hash before the private key in the message | `nonce-mix-returns` |
| `mix` (private) | HMAC with V as its key | `nonce-mix-returns` |
| `seed` (private) | step f with the byte 0, not 1 | `nonce-seed-returns` |
| `draw` (private) | HMAC with V as its key | `nonce-draw-returns` |
| `retry` (private) | the byte 1, not 0 | `nonce-retry-returns` |
| `public_key` | the point of 32 bytes of 2, not of the private key | `signing-public_key-returns`, `signing-public_key-returns-then-is_infinity` |
| `public_key` | X and Y swapped before Y is made affine | `signing-public_key-returns` |
| `public_key` | first byte 5, not 4 | `signing-point_bytes-returns` |
| `affine_y` (private) | X / Z, not Y / Z | `point-affine_y-returns` |
| `scalar::add` (private) | a carry taken from the wrong word | `scalar-add-returns` |
| `fold` (private to the crate) | the mask's complement | `montgomery-fold-returns` |
| `unfold` (private) | the mask's complement | `field-unfold-returns` |

With r and the hash swapped in the specification of the equation, and in the lemmas that only unfold it, the build
refuses the theorem that signatures verify: `accepted` in `lemmas/Signing.antt` needs s = k^-1 * (e + r * d).

## Not proved

- **Timing.** In `ecdh`, the scalar multiplication does 256 times a doubling, an addition and a choice by a mask,
  whatever the private number is. No branch and no index in the source depends on it. `ecdh` does branch on the
  public point of the peer, and on whether the product is the point at infinity, which its result tells anyway.
  Every mask made from a secret bit (in `select`, and from the carry or borrow in `fold` and `unfold`) passes
  through `std::hint::black_box`, which asks the compiler not to make a branch of it. This is not proved, and the
  code is not claimed to run in constant time.
  - **Inspected**, once, by `objdump` on x86-64: the functions of this crate in the test executable (default
    optimizer level), and in a small program that calls `ecdh`, built with `o3`. In both, no conditional jump
    depends on a mask, and there is no conditional move. The conditional jumps on the path of `ecdh` are stack
    overflow checks, loop counters, checks of the peer's public bytes, the test for the point at infinity and, in the
    default build, the check in `load64` that a slice has eight bytes, which looks at its length only.
  - **Not inspected:** other build settings (such as `whole_program`), later compilers, how long each instruction
    takes, and what the processor does beside the instructions.
- **Timing of signing.** `sign` and `public_key` use the same multiplication for k * G and private * G. The inverse of
  k is k^(n - 2), whose steps are the bits of the public number n - 2. In the source, a secret decides a branch in
  three places only: whether the private key is from 1 to n - 1, whether a candidate for the nonce serves, and in
  `public_key` whether the point is the one at infinity, which it never is for a key in range. So the time can show
  the number of candidates that were passed over. This too is not proved, and the code is not claimed to run in
  constant time.
  - **Inspected**, once, by `objdump` on x86-64, in a small program that calls both, with the default optimizer level
    and with `o3`: every conditional jump, conditional move, set and division, and every load and store with an index
    register, in the functions of `p256`, `kdf`, `sha256` and `ct`. The conditional jumps that a secret decides are the
    range check of the private key, the range check of a candidate, and the test for r, s or the point being 0. In
    `public_key` the result tells the outcome of that test. In `sign` a candidate that fails it is passed over, so the
    result does not tell it. Only the time does. This happens for r or s with a chance of about 2^-255, and it shows
    nothing about the candidate that is used. With `o3` that last test has two conditional moves before its one jump.
    All other jumps are on stack limits, loop counters, lengths, the allocator's state, and whether a result is `None`.
    Each index is a loop counter, a length, how full a buffer of SHA-256 is, or the allocator's. There is no division.
  - **Not inspected:** the same as above.
- **What branches on data.** `decode_point`, `verify` and `verify_message` return early, so their time depends on
  their inputs. All of these are public in TLS.
- **Wiping.** The private number and intermediate values are not cleared from memory. FIPS 186-5 (section 6.4.1, step
  10) asks a signer to destroy k and its inverse. `sign` does not do this.
- **Security.** The theorem says that the code computes the standards' functions, and that what it signs it accepts.
  It says nothing about forging, nor that a nonce is hard to guess.
- **Speed.** There is one general multiplication for squares too, and no table of multiples.
