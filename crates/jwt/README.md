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
| `Theorems.no_confusion` | for every token and every key: if `verify` accepts, the key allows the algorithm in the header |
| `Theorems.none_is_no_algorithm` | the name `none` is no algorithm, so no key can allow it |
| `Theorems.restricted_key` | a key with `alg: Some(a)` allows `a` and nothing else |
| `Compact.compact_is`, `Compact.compact_joined` | a token is read as three segments exactly when it is these segments with a `.` between them and none in them |
| `Compact.signing_input_is_received` | the signed bytes are the first bytes of the token as it was received |
| `Accepted.claims_iff` | `validate_claims` answers `Ok(claims)` exactly when the payload is an object, each claim has its type, and every check holds |
| `Keys.key_is_valid`, `Keys.set_is_valid` | each key that is accepted passes the checks of the crate that uses it, and a private member was not there |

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
6. now < `exp` + leeway: `Expired`;
7. `nbf`, if it is there, is at most now + leeway: `NotYetValid`;
8. `iat`, if it is there, is at most now + leeway: `IssuedInFuture`;
9. with `max_lifetime_seconds`, `exp` is at most `iat` + that many seconds: `LifetimeTooLong`. Without `iat`
   it is counted from now + leeway.

`parse_jwk`: `kty`, a private member, `use`, the members of the type, `alg`.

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
- Keys: private members (`d`, `p`, `q`, `dp`, `dq`, `qi`, `oth`, `k`), `oct`, a `use` other than `sig`, an `alg` that
  the type does not allow, coordinates that don't have 32 bytes or are off the curve, Ed25519 keys of small order, and
  RSA keys outside the policy of `crates/rsa`. That policy refuses a leading zero byte in `n` or `e`. RFC 7518 asks for the
  fewest bytes, so such a key is malformed, and it isn't repaired.

In a key set, an entry that can't be used is left out: an unknown `kty` or `crv`, a key for encryption, or a malformed
one. This is what RFC 7517, section 5, recommends. A private or symmetric key **refuses the whole set**, with
`SecretKey`: someone published a secret, and nothing in that set should be trusted.

`parse_jwk` takes a JSON value. Make it with `json::parse_strict`, since `parse_jwk` looks at the first member of each
name. `parse_jwk_set` does so by itself.

## Checked

- `bazel build //crates/jwt:all` exits 0 with no axioms. `BUILD.bazel` turns no check off.
- `bazel test //crates/jwt:jwt_test` passes 201 tests. Each names its source:
  - tokens of RFC 7515 (A.1, A.2, A.3, A.5, E), RFC 8037 (A.4) and RFC 7520 (4.1, 4.2, 4.4), with the payloads that
    the RFCs give;
  - computed tokens for RS384, RS512, PS256, PS512, HS384 and HS512, for keys of the wrong type, short secrets, broken
    segments, encodings, headers and the limits;
  - payloads for each check of the claims, at the edge of each time and of the leeway;
  - keys and key sets, also with the private members that the RFCs print.
- An independent Python program computed the answers to all of these. Each expected answer was written by hand first and
  had to agree with it.
- Not tested: the vector files of Wycheproof for JWS and JWK, which `vectors/` does not have.
- The build refuses each of these changes, one at a time:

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
| `parse_jwk` | a private key is accepted | `jwk-unusable-returns-then-has_secret` |
| `parse_jwk` | `alg` is ignored | `jwk-parse_jwk-returns` |
| `parse_jwk` | the exponent 1 is accepted | `jwk-rsa_accepted-returns` |
| `parse_jwk_set` | it stops at a private key and gives the keys before it | `key_set-entries-returns-then-is_secret_key` |
| `parse_jwk_set` | it reads `key` for `keys` | `key_set-parse_jwk_set-returns-in_default` |

## Not proved

- **The definitions themselves.** That `specs/` says what the RFCs say is for a reader to judge. The tests check it
  through the code.
- **Strictness of the header and of keys.** For segments and claims there is a theorem in both directions. For
  `unverified_header`, `parse_jwk` and `parse_jwk_set` there is none that lists everything that is accepted:
  `Keys.key_is_valid` and `Keys.set_is_valid` say what holds for an accepted key, and not which texts are accepted. That
  they refuse what they should rests on the definitions in `specs/` and on the tests.
- **Keys.** Nothing is said about how a key set is fetched, how old it is, or whether a key was withdrawn.
- **The clock.** `now` comes from the caller.
- **Replay.** A token can be used again until it expires. `jti` is returned for a caller that wants to remember it.
- **Security of the algorithms.** The theorems say that the code computes the RFCs' functions.
- **An Ed25519 key that is no point** is accepted by `parse_jwk`, and then no signature fits it. `crates/ed25519`
  exports no check for this.
- **Timing.** Reading a token branches on its bytes, on the key's type, and on the error. They are public. With HMAC
  the comparison of the MAC does not stop at the first byte that differs, but the time shows the length of the secret.
  This is not proved. A secret is not wiped from memory when the key is dropped.

## The files

- [specs/Compact.antt](specs/Compact.antt), [specs/Members.antt](specs/Members.antt),
  [specs/Algorithms.antt](specs/Algorithms.antt), [specs/Verify.antt](specs/Verify.antt),
  [specs/Claims.antt](specs/Claims.antt), [specs/Jwk.antt](specs/Jwk.antt): the definitions, to be read in this order.
- [specs/Names.antt](specs/Names.antt): the names as bytes. [specs/Partial.antt](specs/Partial.antt): for the loops only.
- `lemmas/`: the theorems above, and the steps that the proofs in `proofs/` use.
