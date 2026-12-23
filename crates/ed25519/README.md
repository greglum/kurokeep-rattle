# ed25519

Verification of Ed25519 signatures (RFC 8032), for TLS 1.3 certificates and handshakes and for
EdDSA tokens. Pure Ed25519: no context and no prehash. It cannot sign, and it makes no keys.

## What it promises

`verify(public, message, signature)` returns exactly `specs.verify public message signature`, for every
32-byte key, every message and every 64-byte signature. It is total: it cannot panic and it terminates.
A signature of another length is for the caller to refuse, as the types leave no room for it.

`specs.verify` is true if all of these hold, and false otherwise:

- the key decodes to a point A, and the first half of the signature to a point R;
- the second half, S, is below L, the order of the base point;
- **[S]B = R + [k]A**, where k is SHA-512(R ++ key ++ message) modulo L.

## Which equation

RFC 8032, section 5.1.7, step 3 allows two equations. This crate has the one **without the cofactor**,
[S]B = R + [k]A, and k is reduced modulo L first.

- It is the stricter one: what it accepts, [8][S]B = [8]R + [8][k]A accepts too. A signature made by
  section 5.1.6 fits both.
- It is the shorter definition.
- **It is no batch check.** A batch verifier has to use the cofactor. The two can disagree on a signature
  whose maker put a small-order part into R or the key on purpose. All parties to a protocol that has to
  agree on every signature, such as a ledger, need the same equation.
- Whether k is reduced matters for keys with a small-order part. With k unreduced, many of the
  Wycheproof cases 152 to 180 fail. With k modulo L, all 29 hold.

No published vector here tells this equation from the one with the cofactor. The test
`equation_without_the_cofactor` does: it was computed for this crate.

## Encodings and points at the edge

| Input | Answer | Vectors |
| --- | --- | --- |
| y is p or more, in R | refused | Wycheproof 25 to 29, 61 |
| y is p or more, in the key | refused | none in `vectors/`; computed |
| x is 0 and the sign bit is set | refused | Wycheproof 151 for R; computed for the key |
| no point has that y | refused | Wycheproof 20 to 24 |
| S is L or more | refused | Wycheproof 13, 14, 18, 19, 63 to 70, 85 |
| R of small order | decided by the equation | Wycheproof 10 to 12, 15 to 17, 60: all refused |
| key of small order | decided by the equation | Wycheproof 152 to 159, "acceptable": all accepted |
| key with a small-order part | decided by the equation | Wycheproof 160 to 180 accepted, 210 refused |

**A key of small order can fit signatures for any message.** The RFC does not refuse such keys, so this
crate does not. A certificate's key is vouched for by its issuer. A protocol that takes keys from
strangers and needs a signature to bind one key and one message has to refuse those keys itself.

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

What makes this possible is in `lemmas/`, and holds for the specification alone:

- p is prime, by a certificate that is checked by computing; so what is not 0 has an inverse;
- d is not a square modulo p, so no denominator of the addition law is 0 (`Complete.antt`);
- the points of the curve are a group under `specs.add` (`Group.antt`), so doubling and adding gives the
  same as adding n times (`Multiples.antt`);
- a point that decodes is on the curve (`Roots.antt`).

`Ring.antt` proves identities between polynomials modulo p by computing. The long ones, for closure and
associativity, are in `Identities.antt`; their factors were found by a program and are checked here.

## The definitions

- [specs/Field.antt](specs/Field.antt): the prime and its field.
- [specs/Curve.antt](specs/Curve.antt): the curve, addition, multiples, the base point and L.
- [specs/Rfc8032.antt](specs/Rfc8032.antt): decoding (5.1.3) and verification (5.1.7).
- [specs/Held.antt](specs/Held.antt): what the code's words stand for. Only contracts of private
  functions use it.

## Checked

- `bazel build //crates/ed25519:all` exits 0 with no axioms.
- `bazel test //crates/ed25519:ed25519_test` passes 42 tests:
  - RFC 8032, section 7.1: all five cases, and one of them with another message and with another key.
  - 29 Wycheproof cases: valid signatures, S of L or more, R of small order, R that does not decode, R that
    was changed, and keys of small and mixed order.
  - 6 computed cases, for what no published vector covers.
- Not tested: Wycheproof cases 30 to 41, whose signatures have a wrong length. The type of `verify`
  leaves them out.
- `bazel build` refuses a base point whose x is wrong in its lowest word: the proof of
  `verify-verify-returns` fails.
- Copies of the crate with each of these changes were refused too. They went through the trial check of proofs
  (`rattle theorem --trial`), not through `bazel build`:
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
- **The equation with the cofactor.** That this equation implies it is argued above, not proved.
- **Speed.** Squaring is multiplication by itself, and the two multiples are computed one after the other.

## Shared code

- The field is a copy of the one in `crates/x25519`. The two should share a field crate.
- `lemmas/Fermat.antt` and `lemmas/Pocklington.antt` are general number theory. `crates/p256` has them
  too. They should have one home.
