# jwt

Checks signed tokens: JSON Web Signatures in the compact form (RFC 7515), the claims of JSON Web Tokens (RFC 7519)
and public JSON Web Keys (RFC 7517, RFC 7518, section 6, and RFC 8037, section 2). It is for OpenID Connect sign-in
and for bearer tokens at the gateway.

It only verifies. It signs nothing, and it reads neither encrypted tokens (JWE) nor the JSON forms of a signature.

## Functions

| Function | Answer |
| --- | --- |
| `unverified_header(token, limits)` | `alg`, `kid` and `typ` of the header. **The signature is not looked at** |
| `verify(token, key, limits)` | the header and the payload, if the signature fits the key |
| `validate_claims(payload, expected, now, limits)` | the claims, if each check below passes |
| `parse_jwk(object)` | the public key in one JSON Web Key |
| `parse_jwk_set(text, limits)` | the public keys of a key set, each with its `kid` |

`DEFAULT_LIMITS` is 16 KiB for a token, 16 KiB for one JSON text, and 64 levels of arrays and objects. A key set
can be longer than that: give it its own `Limits`. What is over a limit is refused with `TokenTooLarge`,
`JsonTooLarge` or `JsonTooDeep`.

## How sign-in should use it

1. Get the issuer's key set from the address that the **configuration** names, over TLS. Read it with
   `parse_jwk_set`.
2. Read the token's `kid` with `unverified_header`, and look for it among those keys. Without a `kid`, try the keys
   whose type fits. `kid` only picks among keys that are already trusted. Never use `jku`, `x5u`, `jwk` or `x5c` of
   the header to find a key: whoever made the token wrote them. This crate does not return them.
3. Call `verify` with that key.
4. Call `validate_claims` on `payload` **of the result**, and on no other bytes.
5. Compare `claims.nonce` with the nonce of the sign-in, and see whether `claims.azp` is the client if it is there
   (OpenID Connect Core 1.0, section 3.1.3.7). This crate returns both and checks neither.

A key set can hold two keys with the same `kid`. This crate keeps both, in their order.

If one issuer signs several kinds of token, look at `header.typ` too (RFC 8725, section 3.11). It is returned
and not checked.

## Which key for which algorithm

The key's type decides, and never the token.

| `Material` | `alg` |
| --- | --- |
| `Rsa { n, e }` | `RS256`, `RS384`, `RS512`, `PS256`, `PS384`, `PS512` |
| `P256 { point }` | `ES256`, with R and S of 32 bytes each, and not DER |
| `Ed25519 { key }` | `EdDSA` |
| `Hmac { secret }` | `HS256`, `HS384`, `HS512`, with a secret of at least 32, 48 or 64 bytes (RFC 7518, section 3.2) |

A key with `alg: Some(a)` is for `a` alone. A secret has to be given by the caller as `Material::Hmac`. It never comes
from a key set.

## What it promises

Each function is total: it cannot panic and it terminates, for every input. Each returns exactly the definition with
its name in `specs/`, but for one difference, which is explained under "JsonTooDeep" below. The definitions use those
of the crates for base64url, JSON, RSA, ECDSA, Ed25519 and HMAC directly, so there is no second description of a
signature here.

These theorems are proved about the definitions:

| Theorem | It says |
| --- | --- |
| `Theorems.no_confusion` | for every token and every key: if `verify` accepts, then `key_allows` holds for the key and the algorithm in the header, the token has three segments, and the signature fits under that algorithm. What `key_allows` lets through is said by the next four |
| `Families.rsa_key_allows` | an algorithm that an `Rsa` key allows is one of `RS256`, `RS384`, `RS512`, `PS256`, `PS384` and `PS512` |
| `Families.p256_key_allows` | an algorithm that a `P256` key allows is `ES256` |
| `Families.ed25519_key_allows` | an algorithm that an `Ed25519` key allows is `EdDSA` |
| `Families.hmac_key_allows` | an algorithm that an `Hmac` key allows is one of `HS256`, `HS384` and `HS512` |
| `Families.parsed_key_allows_no_hmac` | a key that `parse_jwk` gives allows none of `HS256`, `HS384` and `HS512` |
| `Families.set_keys_allow_no_hmac` | nor does any key of a set that `parse_jwk_set` gives |
| `Theorems.restricted_key` | a key with `alg: Some(a)` allows nothing but `a`. It need not allow `a`: its type has to as well |
| `Theorems.none_is_no_algorithm` | the name `none`, in small letters, is no algorithm |
| `Unsigned.none_in_any_case` | nor is any name that is `none` after its capitals are made small |
| `Unsigned.unsigned_token_is_refused` | `verify` refuses every token that has three segments and a header that reads as an object (within the limits, no name twice) whose `alg` is such a string, for every key and every signature. The error is `TokenTooLarge` over the limit, else `CriticalExtension` with a `crit`, else `UnsupportedAlgorithm` |
| `Compact.compact_is`, `Compact.compact_joined` | a token is read as three segments exactly when it is these segments with a `.` between them and none in them |
| `Compact.signing_input_is_received` | the signed bytes are the first bytes of the token as it was received |
| `Accepted.claims_iff` | `validate_claims` answers `Ok(claims)` exactly when the payload is an object, each claim has its type, and every check holds |
| `Keys.key_is_valid` | if `parse_jwk` accepts an object, the key passes the checks below, `use` and `key_ops` allow signatures, the object has none of the private members, and it repeats no name |
| `Sets.set_keys_are_valid` | each key of a set that `parse_jwk_set` gives passes the checks below |
| `Sets.set_has_no_secrets` | if `parse_jwk_set` accepts a text, it is an object with an array `keys`, and no entry of this array has a private member, also among the entries that were left out. This is a clause of the function's contract too |

"The checks below" are `specs.valid_public`: an RSA key passes the policy of `crates/rsa`, a P-256 key is a point on the
curve, an Ed25519 key has 32 bytes that decode to a point, and not to one of small order, and the key is no secret.

The theorems of `Families` name the algorithms one by one and not the table in `specs/Algorithms.antt`. So they
fail if someone lets a type of key into another family, even if the code is changed in the same way.

### The order of the checks

The first check that fails names the error.

`verify`: the size of the token, two dots, the header's base64url, its JSON (size, syntax or depth, repeated names,
an object), `crit`, `alg`, `kid`, `typ`, the key, the payload's base64url, the signature's base64url, the signature.

`validate_claims`:

1. the payload is JSON within the limits, repeats no name in any object, and is an object;
2. each claim that is there has its type, in the order `iss`, `sub`, `aud`, `exp`, `nbf`, `iat`, `jti`, `nonce`,
   `azp`: otherwise `MalformedClaim` with the claim;
3. `iss` is the expected issuer, byte for byte: `WrongIssuer`;
4. `aud` is the expected audience, or an array that has it: `WrongAudience`;
5. `exp` is there: `MissingExpiry`. There is no way to turn this off;
6. `nbf`, if it is there, is before `exp`: `EmptyWindow`. No leeway is added, since both times come from the issuer's
   clock. Without leeway no time would fit such a token. RFC 7519 has no such rule;
7. now < `exp` + leeway: `Expired`;
8. `nbf`, if it is there, is at most now + leeway: `NotYetValid`;
9. `iat`, if it is there, is at most now + leeway: `IssuedInFuture`;
10. with `max_lifetime_seconds`, `exp` is at most `iat` + that many seconds: `LifetimeTooLong`. Without `iat`
    it is counted from now + leeway.

`parse_jwk`:

1. there is no private member: `SecretKey`. This comes first, so it holds whatever `kty` is, or if there is none;
2. no name is there twice, at any depth: `DuplicateMember`;
3. `kty` is a string that is known here: `UnsupportedKey`, or `SecretKey` for `oct`;
4. `use`, if it is there, is `sig`: `NotForSignatures`;
5. `key_ops`, if it is there, is an array of strings: `BadKey`. Then, none is there twice: `BadKey`. Then, `verify` is
   there, and nothing beside it but `sign`: `NotForSignatures`. This holds with and without `use`;
6. `crv` is known here: `UnsupportedKey`. The members of the type are there and make a key that is accepted: `BadKey`;
7. `alg` and `kid` are strings if they are there, and `alg` is a name that the type allows: `BadKey`.

### Times

A time is a JSON number that is written in digits only and is below 2^64. RFC 7519 also allows fractions and
exponents. They are refused here, `1300819380.0` and `1e9` too, and so are negative numbers and strings.

Sums of a time and a leeway or a lifetime are made with 128 bits, so they cannot overflow. The definitions use
natural numbers, which have no largest one, and the two are proved equal.

### JsonTooDeep

`specs.TooDeep` of the json crate says what "nested too deeply" means, but it is a statement and no function. So the
definitions here say `NotJson` for such a text, and the contract compares the answer with `JsonTooDeep` read as
`NotJson`. Two more clauses make up for this: `JsonTooDeep` is only answered for a text that is too deep, and `NotJson`
only for one that isn't.

## What is refused, and why

- `alg: none`, and every name outside the table. Names are compared with their case.
- `crit`, whatever it holds: no extension is known here (RFC 7515, section 4.1.11).
- An object with a repeated name, at any depth, in the header, in the payload and in a key set. Two readers could take
  different ones. Names are compared after unescaping.
- Padding, line breaks, and unused bits that aren't zero in base64url. So each segment has one spelling.
- More or fewer than three segments. An encrypted token has five.
- Keys: private members (`d`, `p`, `q`, `dp`, `dq`, `qi`, `oth`, `k`), `oct`, a `use` other than `sig`, `key_ops` without
  `verify` or with anything but `sign` beside it, an `alg` that the type does not allow, a `kid` that is no string,
  coordinates that don't have 32 bytes or are off the curve, Ed25519 keys that are no point or have a small order, and
  RSA keys outside the policy of `crates/rsa`. That policy refuses a leading zero byte in `n` or `e`. RFC 7518 asks for
  the fewest bytes, so such a key is malformed, and it isn't repaired.
- `key_ops` with an operation that is not `sign` or `verify`, also if it is a name that is unknown here. RFC 7517,
  section 4.3, says that unrelated operations should not be combined, and that `use` and `key_ops` must be consistent.

In a key set, an entry that can't be used is left out: an unknown `kty` or `crv`, a key for encryption, or a malformed
one, and also an entry that is no object. This is what RFC 7517, section 5, recommends. A private or symmetric key
**refuses the whole set**, with `SecretKey`: someone published a secret, and nothing in that set should be trusted. This
holds for an entry of an unknown type too, if it has one of the private members above. Private members with other names,
which a type unknown here may have, are not recognized: such an entry is left out.

`parse_jwk` takes any JSON value. It refuses a repeated name by itself, so it doesn't matter whether the value comes from
`json::parse` or `json::parse_strict`.

## Checked

- `bazel build //crates/jwt:all` exits 0 with no axioms. `BUILD.bazel` turns no check off.
- `bazel test //crates/jwt:jwt_test` passes 318 tests. Each names its source:
  - tokens of RFC 7515 (A.1, A.2, A.3, A.5, E), RFC 8037 (A.4) and RFC 7520 (4.1, 4.2, 4.4), with the payloads that
    the RFCs give;
  - computed tokens for RS384, RS512, PS256, PS512, HS384 and HS512, for keys of the wrong type, short secrets, broken
    segments, encodings, headers and the limits;
  - payloads for each check of the claims, at the edge of each time and of the leeway;
  - keys and key sets, also with the private members that the RFCs print, with private members in entries of unknown
    types, with `key_ops`, and with RSA moduli on both sides of 2048 and 4096 bits;
  - Ed25519 keys and R of small order, given to `verify` directly, that plain `ed25519::verify` accepts.
- An independent Python program computed the answers to all of these. Each expected answer was written by hand first and
  had to agree with it.
- Not tested: the vector files of Wycheproof for JWS and JWK, which `vectors/` does not have.
- The build refuses each of these changes. Some were made in one build with others, and each left its own goal open:

| Function | Change | Open goal |
| --- | --- | --- |
| `verify` | an unknown `alg`, so `none` too, is taken for RS256 | `algorithms-algorithm_of-returns` |
| `verify` | `none` is taken for HS256 | `algorithms-algorithm_of-returns-then-same-9` |
| `verify` | an RSA key allows HS256 | `algorithms-is_rsa-returns-in-Hs256` |
| `verify` | HS256 under an RSA key, with the modulus as the secret | `signatures-rsa_fits-returns-in-Hs256` |
| `verify` | a secret of 31 bytes is allowed | `algorithms-secret_size-returns-in-Hs256` |
| `verify` | a key for one algorithm is allowed for others | `algorithms-key_allows-returns-in-Some` |
| `verify` | S of ES256 is read from the first half | `signatures-es256_fits-returns` |
| `verify` | Ed25519 keys and R of small order are accepted | `signatures-eddsa_fits-returns` |
| `verify` | a wrong signature is accepted | `verify-verify_segments-returns-then-not-signature_fits` |
| `verify` | the signature is checked over the whole token | `verify-verify_segments-returns` |
| `verify` | more than three segments are accepted | `compact-compact-returns-in-Some` |
| `verify`, `unverified_header` | `crit` is overlooked | `header-header_of-returns-then-has_member` |
| `unverified_header` | it reads the payload | `header-unverified_header-returns` |
| `validate_claims` | `exp` in the past is accepted | `claims-time_failure-returns-then-now-exp` |
| `validate_claims` | another audience is accepted | `claims-first_failure-returns-then-not-contains` |
| `validate_claims` | the leeway counts twice for `nbf` and `iat` | `claims-time_failure-returns` |
| `validate_claims` | the times are checked against 0 | `claims-validate_claims-returns-in-None` |
| `validate_claims`, `parse_jwk_set` | a JSON text is held to the limit for tokens | `members-read_object-returns-in-SizeLimit` |
| `verify` | P-256 signatures are checked for HS256 and not for ES256 | `signatures-signature_fits-returns-in-P256` |
| `verify` | Ed25519 signatures are checked for ES256 and not for EdDSA | `signatures-signature_fits-returns-in-Ed25519` |
| `validate_claims` | `nbf` may be the same as `exp` | `claims-starts_before-returns-in-Some` |
| `validate_claims` | an empty window is said to be `Expired` | `claims-first_failure-returns-then-not-starts_before` |
| `parse_jwk` | a private member is said to be `UnsupportedKey`, so that a set leaves the entry out | `jwk-parse_jwk-returns-then-has_secret` |
| `parse_jwk` | repeated names are accepted | `jwk-parse_jwk-returns-then-has_duplicate_keys` |
| `parse_jwk` | `alg` is ignored | `jwk-public_key_of-returns` |
| `parse_jwk` | `kid` may be anything | `jwk-public_key_of-returns-else-text_member-2` |
| `parse_jwk` | `key_ops` is overlooked | `jwk-unusable-returns` |
| `parse_jwk` | `key_ops` has to have `sign` and not `verify` | `jwk-key_ops_refused-returns-then-not-contains` |
| `parse_jwk` | `key_ops` may have `encrypt` beside `verify` | `jwk-only_signatures-loop-i-preserved` |
| `parse_jwk` | a repeat in `key_ops` is said to be `NotForSignatures` | `jwk-key_ops_refused-returns-then-has_repeat` |
| `parse_jwk` | no repeat in `key_ops` is seen | `members-has_repeat-returns-then-contains` |
| `parse_jwk` | `key_ops` may be a string | `members-text_array-returns-in_default` |
| `parse_jwk` | an Ed25519 key that is no point is accepted | `jwk-okp_key-returns-then-not-is_point` |
| `parse_jwk` | the exponent 1 is accepted | `jwk-rsa_accepted-returns` |
| `parse_jwk_set` | it stops at a private key and gives the keys before it | `key_set-entries-returns-then-is_secret_key` |
| `parse_jwk_set` | it reads `key` for `keys` | `key_set-parse_jwk_set-returns-in_default` |

- These were made in the definitions **and** in the code, so that the two still agree. The theorems refuse them:

| Change | Where it fails |
| --- | --- |
| an RSA key allows HS256 | `rsa_row` and `public_allows_no_hmac` in `Families.antt` |
| a P-256 key allows RS256 and not ES256 | `p256_row` in `Families.antt` |
| an Ed25519 key allows HS512 and not EdDSA | `ed25519_row` in `Families.antt` |
| a secret is allowed for PS256 | `hmac_row` in `Families.antt` |
| `valid_public` is true for a secret (only in the definitions) | `public_allows_no_hmac` in `Families.antt` |
| an entry with a secret is left out of a set | `entries_have_no_secrets` in `Sets.antt` |
| the name `NONE` is EdDSA | `five_letters` in `Unsigned.antt`: each name has five letters, and `none` has four |
| `nbf` may be the same as `exp` | `starts_iff` in `Accepted.antt` |

## Not proved

- **The definitions themselves.** That `specs/` says what the RFCs say is for a reader to judge. The tests check it
  through the code.
- **Strictness of the header and of keys.** For segments and claims there is a theorem in both directions. For
  `unverified_header`, `parse_jwk` and `parse_jwk_set` there is none that lists everything that is accepted:
  `Keys.key_is_valid`, `Sets.set_has_no_secrets` and the others say what holds for an accepted key or set, and not which
  texts are accepted. What else they refuse rests on the definitions in `specs/` and on the tests.
- **Keys.** Nothing is said about how a key set is fetched, how old it is, or whether a key was withdrawn.
- **The clock.** `now` comes from the caller.
- **Replay.** A token can be used again until it expires. `jti` is returned for a caller that wants to remember it.
- **Security of the algorithms.** The theorems say that the code computes the RFCs' functions.
- **Keys that a caller puts together.** `Material` is public, so a caller can make one that `parse_jwk` would refuse. The
  theorems on `verify` hold for it as well, and `crates/ed25519` refuses keys of small order again when it checks a
  signature. Nothing else is said about such a key.
- **Timing.** Reading a token branches on its bytes, on the key's type, and on the error. They are public. With HMAC
  the comparison of the MAC does not stop at the first byte that differs, but the time shows the length of the secret.
  This is not proved. A secret is not wiped from memory when the key is dropped.

## The files

- [specs/Compact.antt](specs/Compact.antt), [specs/Members.antt](specs/Members.antt),
  [specs/Algorithms.antt](specs/Algorithms.antt), [specs/Verify.antt](specs/Verify.antt),
  [specs/Claims.antt](specs/Claims.antt), [specs/Jwk.antt](specs/Jwk.antt): the definitions, to be read in this order.
- [specs/Names.antt](specs/Names.antt): the names as bytes. [specs/Partial.antt](specs/Partial.antt): for the loops only.
- `lemmas/`: the theorems above, and the steps that the proofs in `proofs/` use.
