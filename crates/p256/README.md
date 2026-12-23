# p256

ECDSA verification and key agreement on P-256 (secp256r1), for TLS 1.3. There is no signing.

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

All are total: they cannot panic and they terminate, for every input. A message has to be below 2^61 bytes for
its hash to be SHA-256 (see the `sha256` crate). Reading r and s out of a DER signature is left to the caller.

## The definitions

- [specs/Field.antt](specs/Field.antt): the prime p, the order n, and arithmetic on natural numbers modulo each.
- [specs/Curve.antt](specs/Curve.antt): the curve, its points with the one at infinity, the affine law of
  addition, a multiple as repeated addition, and the base point.
- [specs/Schemes.antt](specs/Schemes.antt): decoding, key agreement and verification.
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

## Checked

- `bazel build //crates/p256:all` passes and lists no axiom, so each contract above is proved.
- `bazel test //crates/p256:p256_test` passes 157 tests. Those from published vectors name theirs:
  - NIST's vectors for key agreement (5) and signatures with SHA-256 (8).
  - Wycheproof's `ecdh_secp256r1_ecpoint_test`, for shared secrets at the edges and refused points, and
    `ecdsa_secp256r1_sha256_test` and `ecdsa_secp256r1_sha256_p1363_test`, for r and s that are 0, out of range or
    at the edges, and changed hashes. In the first of the two for signatures, r and s are DER, and were taken out
    by hand.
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
| `fold` (private to the crate) | the mask's complement | `montgomery-fold-returns` |
| `unfold` (private) | the mask's complement | `field-unfold-returns` |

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
- **What branches on data.** `decode_point`, `verify` and `verify_message` return early, so their time depends on
  their inputs. All of these are public in TLS.
- **Wiping.** The private number and intermediate values are not cleared from memory.
- **The order of the group.** The specification uses n as a number, and n is proved to be prime. That n * G is the
  point at infinity, so that n is the order of G, is tested and not proved. No contract depends on it.
- **Security.** The theorem says that the code computes the standards' functions, and nothing about forging.
- **Speed.** There is one general multiplication for squares too, and no table of multiples.
