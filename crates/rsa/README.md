# rsa

Verification of RSA signatures (RFC 8017), for TLS 1.3 certificate chains and handshakes and for tokens
signed with RS256, RS384, RS512, PS256, PS384 or PS512. It cannot sign or decrypt, it makes no keys, and no
private key goes in anywhere.

## Functions

| Function | Answer |
| --- | --- |
| `verify_pkcs1_v15(n, e, hash, message, signature)` | RSASSA-PKCS1-v1_5, section 8.2.2 |
| `verify_pss(n, e, hash, message, signature)` | RSASSA-PSS, section 8.1.2, with MGF1 over the same hash and a salt as long as the hash |
| `verify_pkcs1_v15_prehashed(n, e, hash, digest, signature)` | the first, from the digest of the message |
| `verify_pss_prehashed(n, e, hash, digest, signature)` | the second, from the digest of the message |

`hash` is `Sha256`, `Sha384` or `Sha512`. `n` and `e` are the modulus and the exponent as big-endian bytes
with no leading zero. A DER integer may start with a zero byte for its sign: take it off before the call.
RFC 7518 gives the numbers of a JSON Web Key in the form that is needed here.

The caller picks the hash function and the scheme from the key and the protocol, and not from the signature.

## What it promises

Each function returns exactly the definition of the same name in [specs/Rfc8017.antt](specs/Rfc8017.antt), for
every input of every length. Each is total: it cannot panic and it terminates. There is no precondition. A
key that is refused, a digest of a wrong length and a signature of a wrong length give `false`.

- **PKCS #1 v1.5**: the expected block, `00 01 FF .. FF 00 DigestInfo digest`, is built and compared whole
  with what the signature gives. No code reads the padding or the ASN.1 in the signature's block, so bytes
  after the digest, a short padding or a DigestInfo without its NULL cannot get through.
- **PSS**: every check of section 9.1.2 is made: the trailer byte, the unused top bit, the zero bytes, the byte
  01, and the hash. The salt has to be as long as the hash. The specification also asks that the encoded
  message has emLen bytes, and `pss_verify_length` in [lemmas/Cases.antt](lemmas/Cases.antt) says that a
  consistent one has.
- **The signature** has exactly as many bytes as the modulus, and its number is below the modulus.

## Keys that are accepted

The RFC sets no such limits. They are this crate's policy, and are part of the specification as
`specs.key_accepted`:

| | Rule |
| --- | --- |
| Modulus size | 256 to 512 bytes with the top bit set: 2048 to 4096 bits, in steps of 8 |
| Modulus | odd |
| Exponent | odd, from 3 to 2^32 + 1, in 1 to 5 bytes |
| Both | no leading zero byte |

So 2048, 3072 and 4096 bits, and the exponents 3 and 65537, are accepted. The limits also bound the work that a
key from outside can cause. That the modulus is a product of two primes is not checked, and cannot be.

- A key whose size in bits is not a multiple of 8 is refused: the top bit of the first byte has to be set. A key
  of 2047 or 3071 bits verifies nothing.
- A caller that reads n and e from a DER `INTEGER` has to take off the one `00` byte that DER puts before a
  number whose top bit is set, before the call. With that byte still on, the key is refused.
- A PSS key or certificate that states other parameters than a salt as long as the hash and MGF1 with the same
  hash is not served: its signatures are refused. Those two are what TLS 1.3 and the JSON Web Signature names
  PS256, PS384 and PS512 use. The defaults of RFC 4055 (SHA-1, MGF1 with SHA-1, a salt of 20 bytes) are refused.

## Strictness

- RFC 8017 lets a verifier take a DigestInfo without the NULL parameter. This one refuses it. The four
  Wycheproof cases of this kind are marked "acceptable".
- A salt of another length than the hash is refused, as TLS 1.3 (RFC 8446, section 4.2.3) and RFC 7518 (section
  3.5) require. Nine of the NIST PSS vectors are valid signatures with another salt length, and are refused.
- SHA-1, SHA-224 and SHA-512/256 are not offered, nor is MGF1 with another hash than the message's.

## Limits

RFC 8017 answers "message too long" for a message above the limit of its hash function. This crate has no such
answer. For SHA-256 the limit is 2^61 bytes: from there on the length that the padding holds wraps, in the
specification of `crates/sha256` and in its code, and what `verify_pkcs1_v15` and `verify_pss` compute is no
longer the RFC's function. For SHA-384 and SHA-512 the limit is 2^125 bytes. No x86-64 Linux process can hold
a message of either size. The `_prehashed` functions take a digest and have no such limit.

## Layers

Each layer is proved, for every input, equal to the definition beside it. No goal is open, and there are no
axioms.

| Layer | Code | Contract | State |
| --- | --- | --- | --- |
| Words and bytes | `src/limbs.rt` | sums, differences and conversions, as numbers | proved |
| Multiplication modulo n | `src/montgomery.rt`: `pass`, `multiply` | the product divided by a power of 2^64, modulo n | proved |
| Powers modulo n | `src/montgomery.rt`: `power` | s ^ e modulo n | proved |
| Key policy, RSAVP1, I2OSP | `src/key.rt` | `specs.opened`: `specs.encoded_message` for an accepted key | proved |
| EMSA-PKCS1-v1_5 and its verification | `src/pkcs1.rt` | `specs.emsa_pkcs1_v15_encode`, `specs.verify_pkcs1_v15` | proved |
| MGF1 | `src/pss.rt`: `mgf1` | `specs.mgf1` | proved |
| EMSA-PSS and its verification | `src/pss.rt` | `specs.emsa_pss_verify`, `specs.verify_pss` | proved |

Multiplication is Montgomery's, on 64-bit words with one word to spare, so that no carry is ever lost. A
power goes from the exponent's highest bit down: 16 squarings and one product for 65537. The way into
Montgomery's form is one doubling for each bit, which needs no division and no second algorithm to prove.

`lemmas/` has the arithmetic: Newton's iteration for the inverse of an odd word, that a power of 2 can be
cancelled modulo an odd number, and one turn of each loop.

## The definitions

- [specs/Rfc8017.antt](specs/Rfc8017.antt): written from the RFC, with its section and step numbers, on lists of
  bytes and natural numbers. This is the file to read.
- [specs/Opened.antt](specs/Opened.antt), [specs/Held.antt](specs/Held.antt): only contracts of private
  functions use these.

## Checked

- `bazel build //crates/rsa:all` exits 0 with no axioms.
- `bazel test //crates/rsa:rsa_test` passes 101 tests.
- `bazel build //crates/rsa:rsa` refuses each of the changes under "Changes that the build refuses".

The tests are single cases, each with the name of its vector:

- valid signatures from NIST and Wycheproof for 2048, 3072 and 4096 bits, all three hash functions, and the
  exponents 3 and 65537;
- Wycheproof forgeries: wrong padding bytes, short padding, bytes after the digest, a wrong or changed
  DigestInfo, a missing NULL, signatures of n or more, zeros put before or after a signature, wrong salt
  lengths and wrong trailers;
- computed cases, which say so: the cube root forgery for the exponent 3; a valid signature with its leading
  zeros taken off, with one more, or with two more on either side; a signature with n added that still has the
  size of n; a SHA-384 signature under the other hash functions; and the edges of the key policy;
- computed cases under throwaway keys, whose private halves were not kept. Two are accepted: the exponent
  2^32 + 1, and the PSS block that the one with the top bit set differs from. Of the refused ones, each is made
  so that one rule alone refuses it: a PSS block with the unused top bit set, a signature over a digest of 33, 49 or 65 bytes, the
  exponent 2^32 + 3, a modulus of 4104 bits and one of 2047 bits. An exponent of 6 bytes is refused by two
  rules, its size and its value.

n and e are the DER integers of the vector files with the sign byte taken off by hand, since reading ASN.1
belongs to another crate. `crates/hex` is a dependency for the tests alone.

A Python model of this code ran every RSA case of the files in `vectors/`. It gives the published answers,
but for the refusals under "Strictness".

### Changes that the build refuses

Each was made alone, and taken back. Where a proof stops, the proof that is written for the goal no longer fits
it; where a goal opens, no proof is there for it.

| Change | Where the build stops |
| --- | --- |
| the signature and n change places in the range check | the proof of `key-open-returns-then-not-below` |
| the exponent 1 is accepted | `key-numbers_accepted`: the goal `returns` opens |
| a digest that is too long is accepted, PKCS #1 v1.5 | `pkcs1-verify_pkcs1_v15_prehashed`: the goals `encode-expected-requires-clause-sized` and `-room` open |
| the message is always hashed with SHA-256, PKCS #1 v1.5 | the proof of `pkcs1-verify_pkcs1_v15-returns` |
| the padding is the byte 254 | the proof of `pkcs1-encode-loop-i-preserved` |
| the DigestInfo of SHA-256 says 48 bytes | `pkcs1-digest_info`: the goal `returns` opens |
| a digest that is too long is accepted, PSS | `pss-verify_pss_prehashed`: the goal `consistent-requires-clause-sized` opens |
| the message is always hashed with SHA-256, PSS | the proof of `pss-verify_pss-returns` |
| the zero bytes end one byte early, as for a salt that is one byte longer | the proof of `pss-consistent-returns` |
| the trailer is the byte cc | the proof of `pss-consistent-returns` |
| the unused top bit may be 1 | the proof of `pss-consistent-returns` |
| no last subtraction of n in a product | `montgomery-multiply`: the goal `returns-clause-small` opens |
| in the specification, EM has to have one byte more than emLen | the proofs of `verify_is_steps` and `pss_verify_length` |
| in the specification, EM of any size is taken | the proofs of `verify_is_steps` and `pss_verify_length` |

## Time

One verification with the exponent 65537 and an empty or short message, in the debug test binary:

| Modulus | PKCS #1 v1.5 | PSS |
| --- | --- | --- |
| 2048 bits | 0.5 ms | 0.5 ms |
| 4096 bits | 1.7 ms | 1.6 ms |

This is processor time: the time of a test with 201 verifications less that of a test with one, divided by 200,
at the lowest of 9 runs each. The x86-64 program ran in a virtual machine that translates it for an Arm
processor, so a real x86-64 machine will differ.

## Not proved

- **Timing.** The time depends on the key, the message and the signature. All three are public when a
  signature is checked. Nothing here may be used with a secret.
- **Security.** The theorem says that the code computes the RFC's function with this policy. It says nothing of
  how hard it is to forge a signature, or of whether a key was made well.
- **The specification itself.** That `specs/Rfc8017.antt` says what the RFC says is for a reader to judge. The
  vectors test it through the code.
- **The hash functions** are those of `crates/sha256` and `crates/sha512`, with the proofs there.
- **Speed.** The time above is not bounded by a theorem.
