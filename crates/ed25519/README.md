# ed25519

Verification of Ed25519 signatures (RFC 8032), for TLS 1.3 certificates and handshakes and for
EdDSA tokens. Pure Ed25519: no context and no prehash. It cannot sign, and it makes no keys.

## Which function to call

| Function | Answer |
| --- | --- |
| `verify_strict(public, message, signature)` | `verify` holds, and neither the key nor R has a small order |
| `verify(public, message, signature)` | the signature fits by RFC 8032 |
| `is_small_order(public)` | the 32 bytes decode to a point A with [8]A = 0, the neutral element |
| `is_point(bytes)` | the 32 bytes decode to a point, of any order |

**Protocol code calls `verify_strict`**: certificates, handshakes, tokens. RFC 8032 allows keys of small
order, and with such a key one signature can fit many messages. The key `0100..00` with R = `0100..00` and
S = 0 fits every message. A token verifier whose key set holds a key that an attacker chose would take
forged tokens.

Plain `verify` is for code that needs the function of the RFC itself: to run published vectors, to agree
with another verifier that has this equation, or where the keys were made by a party that you trust, or were
checked with `is_small_order` when they were stored.

Code that stores a public key asks `is_point` as well: if it is false, no signature will ever fit the key. It does not
replace `is_small_order`, which is false for bytes that are no point.

## What it promises

Each function returns exactly the definition of the same name in `specs/`, for every 32-byte key, every
message and every 64-byte signature. Each is total: it cannot panic and it terminates. A key or signature
of another length is for the caller to refuse, as the types leave no room for it. The definitions, which
take lists, are false for other lengths.

`specs.verify` is true if all of these hold, and false otherwise:

- the key has 32 bytes and the signature 64;
- the key decodes to a point A, and the first half of the signature to a point R;
- the second half, S, is below L, the order of the base point;
- **[S]B = R + [k]A**, where k is SHA-512(R ++ key ++ message) modulo L.

`specs.is_small_order` is true if the bytes decode to a point A and [8]A is the neutral element.
`specs.is_point` is true exactly if there is a point that the bytes decode to (`IsPoint.antt`).
`specs.verify_strict` is true if `specs.verify` is, and `specs.is_small_order` is false for the key and for R.

## Compatibility

The equation is **[S]B = R + [k mod L]A**: without the cofactor, and with k reduced first.

- **The RFC's equation with the cofactor**, [8][S]B = [8]R + [8][k]A, follows from it. What `verify` accepts,
  a verifier with that equation accepts too. The reverse fails for signatures whose maker put a part of
  small order into R or the key on purpose. The test `equation_without_the_cofactor` is such a case.
- **The Wycheproof file** does not tell the two apart: a Python model of each gives the published answer on
  all 210 cases ("acceptable" read as accepted).
- **The equation without the cofactor and with k not reduced**, a literal reading of the RFC, gives the same
  answers for keys of order L. It differs in both directions if the key has a part of small order. Both
  examples are computed, and are tests with a key of mixed order:
  - `only_the_reduced_challenge_fits`: accepted here, refused with k not reduced;
  - `only_the_unreduced_challenge_fits`: refused here, accepted with k not reduced.

  There are two more with a key of order 8, `torsion_only_the_...`. In the model, the equation with k not
  reduced refuses 21 of the 29 Wycheproof cases 152 to 180.
- **Lenient decoding** (ZIP 215 style) takes encodings that this crate refuses: y of p or more, and x = 0 with the
  sign bit set. Such a verifier accepts signatures and keys that this crate does not.
- **It is no batch check.** A batch verifier has to use the cofactor. All parties to a protocol that has to
  agree on every signature, such as a ledger, need the same equation and the same decoding.
- A signature made by section 5.1.6 with an honest key fits all of these equations, and `verify_strict`.

## Encodings and points at the edge

| Input | `verify` | `verify_strict` | Cases |
| --- | --- | --- | --- |
| y is p or more, in R | refused | refused | Wycheproof 25 to 29, 61 |
| y is p or more, in the key | refused | refused | computed: y = p and y = p + 1 |
| x is 0 and the sign bit is set | refused | refused | Wycheproof 151 for R; computed for keys with y = 1 and y = p - 1 |
| no point has that y | refused | refused | Wycheproof 20 to 24 for R; computed for the key |
| S is L or more | refused | refused | Wycheproof 13, 14, 18, 19, 63 to 70, 85; computed: S = L where the equation holds |
| S is L - 1 | decided by the equation | the same, and by the orders | Wycheproof 12, 17; computed: accepted by `verify` |
| R of small order | decided by the equation | refused | Wycheproof 10 to 12, 15 to 17, 60: all refused; computed: one that `verify` accepts |
| key of small order | decided by the equation | refused | Wycheproof 152 to 159, "acceptable": `verify` accepts all |
| key with a small-order part | decided by the equation | the same | Wycheproof 160 to 180 accepted, 210 refused; computed: one of each |

The tests run some of these cases, and each test names its own. The Python model ran the whole file.

**A key of mixed order** is a point of order L plus one of small order. [8]A is not the neutral element, so
`verify_strict` does not refuse the key itself, and its answer is that of `verify` as long as R has no
small order. The part of small order goes away if k mod L is a multiple of its order, and then an
otherwise honest signature fits. Otherwise it does not fit.

## Layers

Each layer is proved, for every input, equal to the definition beside it. No goal is open, and there
are no axioms.

| Layer | Code | Contract | State |
| --- | --- | --- | --- |
| Field | `src/field.rt`, `src/powers.rt` | the operations of `specs/Field.antt`, modulo p | proved |
| Square root and decoding | `src/decode.rt` | `specs.square_root`, `specs.decode_point` | proved |
| Group law | `src/point.rt`: `add`, `double` | the affine `specs.add` of section 5.1.4 | proved |
| Numbers modulo L | `src/scalar.rt` | remainder by L, and "below L" | proved |
| Multiples | `src/point.rt`: `multiply` | `specs.multiply`: P added n times | proved |
| Verification | `src/verify.rt` | `specs.verify` | proved |
| Is it a point | `src/encoding.rt` | `specs.is_point` | proved |
| Small orders, strict verification | `src/strict.rt` | `specs.is_small_order`, `specs.verify_strict` | proved |

What makes this possible is in `lemmas/`, and holds for the specification alone:

- p is prime, by a certificate that is checked by computing; so what is not 0 has an inverse;
- d is not a square modulo p, so no denominator of the addition law is 0 (`Complete.antt`);
- the points of the curve are a commutative group under `specs.add`: closed, associative and with a neutral
  element (`Group.antt`), and every point has an inverse (`Negated.antt`). So doubling and adding gives
  the same as adding n times (`Multiples.antt`);
- a point that decodes is on the curve (`Roots.antt`);
- **a point has one encoding** (`Encoding.antt`): if 32 bytes decode to P, they are `specs.encode P`, the
  encoding of section 5.1.2. The theorem asks that each item of the list is below 256, which the type of
  the code ensures: `[256, 0, ..]` and `[0, 1, ..]` make the same number. So two different keys or halves R never stand for the same point;
- `specs.is_small_order` is true exactly if there is a point A that the bytes decode to, with [8]A the neutral
  element (`SmallOrder.antt`).

`Ring.antt` proves identities between polynomials modulo p by computing. The long ones, for closure and
associativity, are in `Identities.antt`; their factors were found by a program and are checked here.

## The definitions

- [specs/Field.antt](specs/Field.antt): the prime and its field.
- [specs/Curve.antt](specs/Curve.antt): the curve, addition, multiples, the base point and L.
- [specs/Rfc8032.antt](specs/Rfc8032.antt): encoding (5.1.2), decoding (5.1.3) and verification (5.1.7).
- [specs/Encoding.antt](specs/Encoding.antt): whether bytes are a point.
- [specs/Strict.antt](specs/Strict.antt): small orders and strict verification.
- [specs/Held.antt](specs/Held.antt): what the code's words stand for. Only contracts of private
  functions use it.

## Checked

- `bazel build //crates/ed25519:all` exits 0 with no axioms.
- `bazel test //crates/ed25519:ed25519_test` passes 81 tests:
  - RFC 8032, section 7.1: all five cases, one of them with another message and with another key, and
    that two of the keys are not of small order.
  - 44 tests on Wycheproof cases: valid signatures, S of L or more, R of small order, R that does not decode, R that
    was changed, and keys of small and mixed order. All 8 keys of small order (152 to 159) are of small
    order by `is_small_order`, accepted by `verify` and refused by `verify_strict`.
  - 17 tests on computed cases, for what no published vector covers.
  - 12 tests on `is_point`: the key of RFC 8032, section 7.1, the base point, and computed encodings at the edge.
- Not tested: Wycheproof cases 30 to 41, whose signatures have a wrong length. The type of `verify`
  leaves them out.
- `bazel build` refuses each of these changes, one at a time:
  - `is_small_order` computes [4]A for [8]A, or is true for bytes that do not decode;
  - `is_point` is true for bytes that do not decode;
  - `verify_strict` checks the key twice and never R, or ignores what the check on R says, or checks R twice
    and never the key;
  - `verify` adds the key where it should add R;
  - `specs.verify` wants a signature of 63 bytes;
  - `SmallOrder.antt` claims [4]A for [8]A, `Negated.antt` claims P + P = 0, and `Encoding.antt` allows an item of
    256.
- Before `specs.verify` had its check of the lengths, copies of the crate with each of these changes were
  refused too. They went through the trial check of proofs
  (`rattle theorem --trial`), except the first, which went through `bazel build`:
  - a base point whose x is wrong in its lowest word;
  - a wrong lowest word in d, or in L;
  - no check that S is below L, or that y is below p;
  - a wrong rule for x = 0 with the sign bit set;
  - the equation with the cofactor;
  - the key hashed before R;
  - a remainder by L that reads its bits in a wrong order.

## Not proved

- **Timing.** The time depends on the key, the message and the signature, by branches on their bits. All
  three are public when a signature is checked. Nothing here may be used with a secret: not to sign, and
  not to multiply a point by a secret number.
- **Security.** The theorem says that the code computes the RFC's function. It says nothing of how hard it is
  to forge a signature.
- **The order of B.** That [L]B is the neutral element, or that L is prime, is not proved and not needed.
- **The equation with the cofactor.** That this equation implies it is argued above, not proved. The step
  from k modulo L to k needs that 8 * L times any point is the neutral element, which is not proved.
- **That there are only 8 points of small order.** That the 8 encodings of Wycheproof 152 to 159 are of small
  order is tested. That no others are follows from the order of the group, and is not proved.
- **The other direction of the encoding.** That `specs.decode_point` takes `specs.encode P` for every point P
  of the curve, and gives P, is not proved. The code refuses no more than the definition does.
- **Speed.** Squaring is multiplication by itself, and the two multiples are computed one after the other.
  `verify_strict` decodes the key and R twice.

## Shared code

- The field is a copy of the one in `crates/x25519`. The two should share a field crate.
- `lemmas/Fermat.antt` and `lemmas/Pocklington.antt` are general number theory. `crates/p256` has them
  too. They should have one home.
