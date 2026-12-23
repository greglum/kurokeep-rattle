# p384

ECDSA verification and key agreement on P-384 (secp384r1), for TLS 1.3 and for certificates signed with
ecdsa-with-SHA384. There is no signing. It is the sibling of [`p256`](../p256/README.md), with the same proof.

## What it promises

- `decode_point(bytes)` returns exactly `specs.decode_point bytes`: the two coordinates of a point in
  SEC 1's uncompressed form (0x04, X, Y; 97 bytes), each as six words, the lowest first (`specs.decoded` reads
  them as numbers). It refuses another
  length or first byte, a coordinate that is not below p, and a point that is not on the curve.
- `ecdh(private, peer)` returns exactly `specs.ecdh private peer` (SP 800-56A, section 5.7.1.2): the X of
  private * peer as 48 bytes, the highest first, or `None` if the peer's point is refused or the product is the
  point at infinity. Any 48 bytes are taken as the private number. A caller that makes keys has to pick one from
  1 to n - 1.
- `verify(public, digest, r, s)` returns exactly `specs.verify public digest r s` (FIPS 186-5, section 6.4.2):
  r and s have to be from 1 to n - 1, and the X of u1 * G + u2 * Q modulo n has to be r.
- `verify_message(public, message, r, s)` is the same for the SHA-384 hash of a message.

All are total: they cannot panic and they terminate, for every input. A message has to be below 2^125 bytes for
its hash to be SHA-384, which every slice is (see the `sha512` crate). Reading r and s out of a DER signature is
left to the caller.

### The length of a digest

`verify` takes a digest of any length and never refuses one for its length. The number e of the standard is made
of its leftmost min(384, 8 * length) bits:

| Digest | What counts |
| --- | --- |
| 48 bytes (SHA-384) | all of it |
| shorter, such as 32 bytes (SHA-256) | all of it, as the number that its bytes are |
| longer, such as 64 bytes (SHA-512) | the first 48 bytes; the rest is not looked at |
| no byte | the number 0 |

`specs.hash_number` says this as "the first 48 bytes, or all if there are fewer", and
[lemmas/Digest.antt](lemmas/Digest.antt) proves that it is the whole number of a digest of up to 48 bytes, and
the number divided by 2^(8 * length - 384) for a longer one. **The caller has to make sure that the bytes are the
output of the hash that the signature's algorithm names.** To `verify`, two digests of at most 48 bytes that
differ only in leading zero bytes are the same, and so are two longer ones that differ only after byte 48.

## The definitions

- [specs/Field.antt](specs/Field.antt): the prime p, the order n, and arithmetic on natural numbers modulo each.
- [specs/Curve.antt](specs/Curve.antt): the curve, its points with the one at infinity, the affine law of
  addition, a multiple as repeated addition, and the base point.
- [specs/Schemes.antt](specs/Schemes.antt): decoding, key agreement and verification.
- [specs/Held.antt](specs/Held.antt): what the code's words stand for. Contracts of private
  functions use it, and `decode_point` uses `value` and `decoded`, which read six words as a number.

## The layers

| Layer | Code | Contract | State |
| --- | --- | --- | --- |
| Field modulo p | `montgomery.rt`, `field.rt` | each operation is that of the specification | proved |
| Numbers modulo n | `montgomery.rt`, `scalar.rt` | the same | proved |
| Point formulas | `point.rt`: `add` | the complete formula, which is the affine law for all pairs of points | proved |
| Multiple of a point | `point.rt`: `multiply` | repeated addition | proved |
| Digests as numbers | `bytes.rt`: `load_most` | the leftmost 384 bits, or all | proved |
| Decoding | `schemes.rt`: `decode_point` | equal to the specification | proved |
| Key agreement | `schemes.rt`: `ecdh` | equal to the specification | proved |
| Verification | `schemes.rt`: `verify`, `verify_message` | equal to the specification | proved |

## How the proof goes

An element is six 64-bit words in Montgomery's form. Any six words are an element, so there is no bound on a
limb beside that of its type.

- **p is prime.** `lemmas/PrimeP.antt` checks a certificate with Pocklington's test: 17 primes, each proved from
  smaller ones. So Fermat's theorem gives the inverse, and a product is 0 only if a factor is.
- **n is prime,** by the same test in `lemmas/PrimeN.antt`, with 12 primes. The specification writes the inverse
  of s, which FIPS 186-5 asks for, as s^(n - 2) modulo n. The same file proves that s times this is 1 for every s
  from 1 to n - 1.
- **The complete formula is the affine law.** The code adds points by algorithm 4 of IACR ePrint 2015/1060.
  Equal points, opposite points and the point at infinity are cases of the proof, and are no branches
  in the code. The formula is complete because no point has y = 0, which `lemmas/NoRoot.antt` proves.
- **Identities are computed.** `lemmas/Tower.antt` has polynomials in the coordinates of up to three points, and
  a proof that computing with them is sound. The identities between points then hold by evaluation.
- **Doubling and adding is repeated addition.** This needs (P + Q) - Q = P and (U - Q) + (V + Q) = U + V, which
  are proved for all points. The rest of associativity is not needed, and not stated.

## Checked

- `bazel build //crates/p384:all` passes and lists no axiom, so each contract above is proved.
- `bazel test //crates/p384:p384_test` passes 141 tests. **None of them is from a published file of vectors:** this
  repository has none for P-384 yet. The cases were worked out with integer arithmetic in Python, apart from this
  crate, and the `openssl` program gives the same answer for the signatures and shared secrets that it takes.
  They include:
  - Cases that standards print: RFC 6979, section A.2.6 (P-384 with SHA-1, SHA-224, SHA-256, SHA-384 and SHA-512),
    RFC 5903, section 8.2, and the first P-384 case of NIST's CAVP file for ECC CDH. These were not compared with a
    copy of the documents.
  - Digests of 0, 1, 20, 28, 32, 47, 48, 49 and 64 bytes, and one above n.
  - r and s that are 0, 1, n - 1, n, n + 1 and p, and values that only the range check refuses (r + n and s + n).
  - A sum whose x is above n, one that is a doubling, and one that is the point at infinity.
  - Keys and peers with coordinates at the edges, coordinates that only the range check refuses (p for x = 0, x + p
    and y + p), points off the curve and on its twist, and other forms and lengths.
  - One changed bit in r, in s, in x or in the message of a good case, r or s alone at p and at 2^384 - 1, and a first
    byte of 2 or 3 before 96 bytes.
  - The multiples of G by 0 and by n are refused.
- The constants of the curve are those of SP 800-186, section 3.2.1.4. They were compared with what `openssl ecparam`
  prints. A separate calculation in Python read all constants back from the sources, worked out those of Montgomery's
  form for both moduli again, and confirmed that G is on the curve and that n * G is the point at infinity.
- Broken bodies are refused by the build. With each of these, the proof of the goal named no longer goes through:

| Function | Change | Goal whose proof fails |
| --- | --- | --- |
| `decode_point` | first byte 5, not 4 | `schemes-is_point-returns` |
| `decode_point` | the range check of y looks at x | `schemes-is_point-returns` |
| `decode_point` | X and Y swapped in the result | `schemes-decode_point-returns` |
| `ecdh` | y read from the place of x | `schemes-ecdh-multiply-product-requires`, `schemes-ecdh-returns` |
| `ecdh`, `verify` | the scalar's bits in the wrong order in a byte | `point-scalar_bit-returns` |
| `ecdh`, `verify` | one limb of the prime off by one | `field-mul-multiply-requires` and the like |
| `ecdh`, `verify` | b of the curve off by one | `schemes-on_curve-returns`, `point-add-returns` |
| `verify` | the range check of s looks at r | `schemes-verify-returns`, `schemes-verify-returns-then-not-in_range-2` |
| `verify` | the x of the sum compared with s, not r | `schemes-accepts-returns` |
| `verify` | infinity tested on u1 * G, not on the sum | `schemes-accepts-returns` |
| `verify` | the last 48 bytes of a long digest, not the first | `bytes-load_most-returns-then-len-ge48` |
| `verify_message` | r and s swapped | `schemes-verify_message-returns` |
| `fold` (private to the crate) | the mask's complement | `montgomery-fold-returns` |
| `unfold` (private) | the mask's complement | `field-unfold-returns` |
| `select` (private) | the mask's complement | `montgomery-select-returns` |

## Not proved

- **The cofactor.** That every point of the curve but the one at infinity has the order n, so that the cofactor is 1, is a fact from SP 800-186,
  section 3.2.1.4, that is not proved here. No contract needs it: `decode_point` and `verify` say only that the key is on the
  curve, and don't check n * Q.
- **Published vectors.** Wycheproof's files for `secp384r1` and NIST's CAVP files are still to be added to `vectors/`
  and run.
- **Timing.** In `ecdh`, the scalar multiplication does 384 times a doubling, an addition and a choice by a mask,
  whatever the private number is. No branch and no index in the source depends on it. `ecdh` does branch on the
  public point of the peer, and on whether the product is the point at infinity, which its result tells anyway.
  Every mask made from a secret bit (in `select`, and from the carry or borrow in `fold` and `unfold`) passes
  through `std::hint::black_box`, which asks the compiler not to make a branch of it. This is not proved, and the
  code is not claimed to run in constant time.
  - **Inspected**, once, by `objdump` on x86-64: a small program that calls `ecdh`, built with the default optimizer
    level and with `o3`. In both, no conditional jump depends on a mask, and there is no conditional move and no
    division. The conditional jumps on the path of `ecdh` are stack overflow checks, loop counters, checks of the
    peer's public bytes, the test for the point at infinity and, in the default build, the test in `load64` that the
    `as_array` before `unwrap` gave something, which looks at the address and not at the bytes.
  - **Not inspected:** other build settings (such as `whole_program`), later compilers, how long each instruction
    takes, and what the processor does beside the instructions.
- **What branches on data.** `decode_point`, `verify` and `verify_message` return early, and `verify` reads a digest
  of under 48 bytes in a loop over its length, so their time depends on their inputs. All of these are public in TLS.
- **Wiping.** The private number and intermediate values are not cleared from memory.
- **The order of the group.** The specification uses n as a number, and n is proved to be prime. That n * G is the
  point at infinity, so that n is the order of G, is tested and not proved. No contract depends on it.
- **Security.** The theorem says that the code computes the standards' functions, and nothing about forging.
- **Speed.** There is one general multiplication for squares too, and no table of multiples.
