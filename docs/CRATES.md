# Crates

The committed crates on 2026-12-22. Layers are those of [ARCHITECTURE.md](ARCHITECTURE.md). Each
crate's README has the full statement of what it promises; a proof shows that the code meets that
statement, not that the statement is the right one.

"Unit tests" is the number of tests that the crate's README states; they were not rerun for this
page. "Vector cases" is the number of cases that [the vector runner](../tools/vectors/README.md)
takes from files under `vectors/`, skipped ones included, as its run reported (see
[Vector results](#vector-results)).

| Crate | Layer | What is proved | Standard | Depends on | Unit tests | Vector cases | Explicitly not proved |
| --- | --- | --- | --- | --- | --- | --- | --- |
| [`hex`](../crates/hex/README.md) | L0 | Lowercase encoder and strict decoder equal the definitions and are exact inverses | RFC 4648, section 8, in lowercase | none | count not stated | 7 | Timing |
| [`utf8`](../crates/utf8/README.md) | L0 | Validation, decoding and encoding match the definitions; only well-formed, shortest forms pass | RFC 3629 | none | count not stated | 115 | Timing, resource exhaustion |
| [`base64`](../crates/base64/README.md) | L0 | Encoders and decoders equal the definitions; a text decodes only if it is what the encoder writes; `encode_branchless` returns the same text as `encode` without a branch or table lookup on the data | RFC 4648, sections 4 and 5 | none | 7 | 7 | Timing of anything but the shape of `encode_branchless` (the compiler's output is not checked), resource exhaustion |
| [`json`](../crates/json/README.md) | L0 | The parser accepts only what the specification accepts, within depth and size limits; parsing a canonical print gives the value back; `parse_strict` also refuses duplicate keys (round trip proved for the specification without the limits) | RFC 8259 | `utf8` | 13 | 311 | Timing, resource exhaustion |
| [`ct`](../crates/ct/README.md) | L1 | `equal` is true exactly for equal byte strings, `is_zero` exactly for all zeros | none | none | 5, handwritten | none | Timing, although avoiding early exit is the purpose |
| [`sha256`](../crates/sha256/README.md) | L1 | One-shot and streaming digests equal the specification, for messages below 2^61 bytes | FIPS 180-4 | none | 17 | 78 | Timing, memory wiping |
| [`sha512`](../crates/sha512/README.md) | L1 | SHA-512 and SHA-384, one-shot and streaming, equal the specification, for messages below 2^125 bytes | FIPS 180-4 | none | 28 | 278 | Timing, memory wiping |
| [`kdf`](../crates/kdf/README.md) | L1 | HMAC over SHA-256, SHA-384 and SHA-512, HKDF and HKDF-Expand-Label over SHA-256 and SHA-384, and PBKDF2 over SHA-256 equal the definitions; one generic proof serves all three hashes | RFC 2104, 5869, 8018 and 8446 section 7.1 | `ct`, `hex`, `sha256`, `sha512` | 115 | 1004 (87 skipped) | Security, timing, memory wiping, strength of passwords and salts |
| [`chacha20poly1305`](../crates/chacha20poly1305/README.md) | L1 | Cipher, authenticator and AEAD equal the specification; what opens is exactly what sealing makes | RFC 8439 | `ct`, `hex` | 52 | 345 (9 skipped) | Security, fresh nonces, timing, memory wiping |
| [`aes_gcm`](../crates/aes_gcm/README.md) | L1 | AES-128 and AES-256 block encryption, key schedules, GHASH and the AEAD equal the specification; what opens is exactly what sealing makes; the tag is checked before decrypting | FIPS 197, SP 800-38D | `ct` | 61 | 486 (185 skipped) | Security, fresh nonces, timing, memory wiping |
| [`x25519`](../crates/x25519/README.md) | L1 | The code computes the function of the standard. `shared_secret` refuses an all-zero result; plain `x25519` leaves that to the caller. Nothing about the group law | RFC 7748 | `ct`, `hex` | 28 | 526 (1 skipped) | Security, timing, memory wiping |
| [`ed25519`](../crates/ed25519/README.md) | L1 | Signature verification equals the specification (cofactorless equation); `verify_strict` also refuses small-order keys and R, and `is_small_order` is proved to mean [8]A is the identity; the lemmas prove that p is prime and that the curve points form a group | RFC 8032, section 5.1.7 | `hex`, `sha512` | 81 | 215 | Security, timing (variable time, public inputs only), that the equation implies the cofactored one of the RFC, that only eight small-order points exist |
| [`p256`](../crates/p256/README.md) | L1 | Point decoding, ECDH, ECDSA verification and ECDSA signing (FIPS 186-5 equation with the RFC 6979 nonce) equal the specification; every signature that `sign` returns is accepted by `verify` under the matching public key; n times G is the point at infinity; the complete addition formula is proved equal to the affine group law | FIPS 186-5 sections 6.4.1 and 6.4.2, RFC 6979, SP 800-56A section 5.7.1.2, SEC 1 | `ct`, `hex`, `kdf`, `sha256` | 171 | 1783 (255 skipped) | Security (unforgeability), timing (signing has secret-dependent jumps in its range and zero checks; see the README), memory wiping (the nonce is not destroyed), reading DER signatures |
| [`p384`](../crates/p384/README.md) | L1 | Point decoding, ECDH and ECDSA verification (digest of any length, cut to 48 bytes) equal the specification; the complete addition formula is proved equal to the affine group law; p and n are proved prime | FIPS 186-5 section 6.4.2, SP 800-56A section 5.7.1.2, SEC 1 | `hex`, `sha512` | 131 | 2701 (255 skipped) | Security, timing, memory wiping, that n is the order of G (tested), signing (there is none), reading DER signatures |
| [`rsa`](../crates/rsa/README.md) | L1 | Signature verification, PKCS#1 v1.5 and PSS with SHA-256, SHA-384 and SHA-512, equals the specification for every input; the expected PKCS#1 block is built and compared, never parsed; modular exponentiation is proved equal to s^e mod n | RFC 8017, sections 5.2.2, 8.1.2, 8.2.2 and 9.1.2 | `ct`, `sha256`, `sha512` | 101 | 1713 | Security, timing (public inputs only), key quality; there is no signing or decryption |
| [`random`](../crates/random/README.md) | L1 | The fill loop around the kernel call: `Ok` means every byte came from the replies in order; each error matches its cause; at most 128 stalled reads | `getrandom(2)`, flags 0 | none | 10 | none | That the kernel's bytes are random; the one-line system call itself; `fill` and `array` have no contracts |
| [`der`](../crates/der/README.md) | L2 | A strict DER reader: a reading is right exactly when the input is the canonical encoding followed by the rest, so an input has at most one reading and what was read writes back to the same bytes; typed readers for INTEGER, BOOLEAN, NULL, BIT STRING, OBJECT IDENTIFIER, strings, times, SEQUENCE, SET OF order and context tags | X.690 (DER), RFC 5280 section 4.1.2.5 for times | `utf8` | 105 | 7 | Timing, that the written rules match X.690 (compared by hand and by tests), contents of constructed values, DEFAULT omission |
| [`x509`](../crates/x509/README.md) | L2 | `parse_certificate` returns a certificate exactly when the input is its DER encoding; `validate_chain` accepts exactly when the written trust definition holds (dates, cA, path length, key usage, server purpose, signatures, a trusted anchor); host-name, wildcard and IP matching are true exactly when the written name rules hold; unknown critical extensions are refused | RFC 5280, RFC 6125 name rules | `hex`, `ct`, `der`, `ed25519`, `p256`, `rsa` | 115 | 9,939 (9,537 skipped, 56 known disagreements): the 98 certificate cases and 31 field cases made here, and the x509-limbo suite | That the definitions match the RFC prose; revocation; name constraints (such certificates are refused); policy constraints; path building (the chain must arrive in order); P-384 and ECDSA with SHA-384 are not offered yet |
| [`tls13`](../crates/tls13/README.md) | L3 | The parts below the handshake state machine. Key schedule for the three suites equals the specification written over `kdf`; record protection round-trips for any padding, an accepted record is exactly the encoding of its content, and `bad_record_mac` is returned exactly when the AEAD refuses; handshake messages read and written in both directions; duplicate extensions and downgrade sentinels refused; transcript hash with the `message_hash` form | RFC 8446 | `hex`, `aes_gcm`, `chacha20poly1305`, `ct`, `kdf`, `sha256`, `sha512` | 129 | counted under `kdf` (the RFC 8448 traces) | There is no handshake state machine yet, no answer to HelloRetryRequest, and no certificate or signature checking, so this crate alone authenticates no one; timing; the caller must refuse an all-zero X25519 result, count records and never reuse a sequence number |
| [`http1`](../crates/http1/README.md) | L4 | Head, chunk-line and trailer parsers and one chunked-body step against a written grammar; request target form, Host rules and agreement of Host with the target; response framing by request kind; size and count errors pinned to their causes; no input has two accepted readings; no accepted head mixes `Content-Length` and `Transfer-Encoding` | RFC 9110 and 9112 | none | 34 | not in the runner | Timing, allocation failure, agreement of the grammar with the text of the RFCs |
| [`pgwire`](../crates/pgwire/README.md) | L4 | PostgreSQL protocol 3.0, client side: a decoded message means the bytes are exactly its encoding, with every range inside them; round trip and single reading; client messages equal the written encoding; start-up, simple-query, extended-query and between-queries state machines equal their tables and report ready only on ReadyForQuery; text values for `int8`, `int4`, `boolean`, `bytea`; a frame length above 2^31-1, or a wrong length for a fixed-length message, is refused at the header | PostgreSQL documentation, "Frontend/Backend Protocol" | `hex`, `json` | 57 | none | That the written encoding matches a real server beyond the 69 scenarios `pgclient` runs; SCRAM message contents; a fault inside a body is reported only once the body has arrived |
| [`scram`](../crates/scram/README.md) | L4 | SCRAM-SHA-256 and SCRAM-SHA-256-PLUS client: `choose_binding` equals its table, and never returns an unbound exchange when the transport has a certificate hash and the server offers the bound mechanism (no downgrade); each message written and each refusal equals the specification; after `respond` and `finish` succeed, the server's last message carried the ServerSignature of this exchange; a server nonce that does not extend the client's is refused; the iteration count is held within stated limits; a user name cannot add an attribute | RFC 5802, RFC 7677 | `hex`, `base64`, `ct`, `kdf`, `sha256`, `utf8` | 49 | counted under `kdf` (the RFC 7677 exchange) | That the specification matches the RFCs; SASLprep (the password is used as given); that the certificate hash given by the caller is the one of the connection (`tls-server-end-point` needs TLS, which is not built yet); timing; memory wiping |
| [`pgclient`](../crates/pgclient/README.md) | L4 | A blocking PostgreSQL client used as a test tool. Every decision is a total function equal to its definition; `login_step` says the session is open only after `scram::finish` accepted the server's signature | PostgreSQL documentation, RFC 5802 | `hex`, `pgwire`, `random`, `scram` | 2, and 69 live scenarios on PostgreSQL 16, 17 and 18 | none | The shell in `connection.rt` (sockets, loops): shown free of panics only. No TLS, so no channel binding yet. The `pglive` scenario program is plain Rust and unproved |
| [`jwt`](../crates/jwt/README.md) | L4 | Compact JWS tokens: HS, RS, PS 256/384/512, ES256, EdDSA; a token is accepted only when the key's kind matches the header algorithm (no algorithm confusion); the header and claims are read with the strict JSON parser; issuer, audience, expiry, not-before and lifetime checks equal a stated first-failure function; JWK and key-set reading; each key kind allows only its own algorithm family and a parsed public key never allows HMAC; a key set with any private or symmetric member is refused; `alg: none` is refused by `verify` | RFC 7515, 7517, 7518, 7519, 8037 | `base64`, `ct`, `ed25519`, `json`, `kdf`, `p256`, `rsa` | 318 | none | Encrypted tokens (JWE) are not offered; `none` is refused; key policy of `rsa` and `ed25519` is checked only as far as those crates check it |
| [`vecrun`](../crates/vecrun/README.md) | test tool | Nothing of its own: it has no contracts beyond the bounds that its calls need | none | the crates above except `http1` | none | runs them | Everything about its own input handling |
| `m0_echo` | toolchain check | Nothing beyond memory safety: a TCP echo server that shows the toolchain works | none | none | none | none | What the server does; it has no contracts and no README |

No crate has a proof about stack or heap exhaustion at run time.

## Vector results

The run of 2026-12-22 used a `vecrun` built from the working tree after commit `28665fa`. It ran
19,711 cases: 9,326 passed, none failed, 10,329 were skipped and 56 are known disagreements.

- The known disagreements are all in the x509-limbo certificate suite: of its 273 cases that ran,
  217 agree with `x509` and 56 do not. In 53 the crate accepts a chain the suite refuses, and in 3
  it refuses one the suite accepts. The runner lists each by name
  (`tools/vectors/x509_known.py`); fixes for the ones where the crate is wrong are in progress.
- 9,537 suite cases are skipped: 9,418 need name constraints, which `x509` refuses outright, 57
  need path building, 29 an algorithm that is not offered, 22 a revocation list, 10 the client
  purpose and 1 has no server name.
- The other skipped cases are: 255 ECDH cases each for P-256 and P-384 whose public key is not in
  the plain named-curve form, 103 AES-192 cases, 83 HKDF cases over SHA-512, 80 AES-GCM nonces that
  are not 96 bits, 9 ChaCha20-Poly1305 nonces that are not 96 bits, 4 HKDF cases with SHA-1, 2 GCM
  tags of 96 bits, and the 1,000-round X25519 case.

`http1`, `pgwire`, `scram`, `jwt` and `tls13` (beyond its RFC 8448 values) are not in the runner.

A case is what the runner counts, not always one entry of a file. Counts are by file: `kdf` includes
all of `tls13/rfc8448.json` (one case per derived value) and the SCRAM file, and the DER ECDSA cases
counted under `p256` also exercise `der`. A refusal passes only when its reason matches.

## Independent review

| State | Crates |
| --- | --- |
| Reviewed, fixes applied | `hex`, `utf8`, `base64`, `sha256`, `chacha20poly1305`, `ct`, `kdf` (SHA-384/512 change reviewed, clean), `x25519`, `sha512`, `json` (second review clean), `p256` (signing reviewed: no defect found, every test value recomputed by the reviewer; still to do: mark the internal signing helpers `pub(crate)`, add three tests, correct one README sentence on timing), `ed25519`, `random` (clean), `rsa`, `aes_gcm`, `der`, `http1` (two reviews; policy in DECISIONS D8), `vecrun` (test tool; fixes not yet re-read), `pgwire` (decisions in its README; the fixes were re-read and found clean), `p384` (no defect found; every constant, both primality certificates and all tests recomputed by the reviewer; a few refusing tests and one README sentence on the cofactor are still to add), `jwt` (the fixes were re-read; the one item found, on `key_ops`, is fixed), `base64` again for `encode_branchless` (equality with `encode` is proved; no data-dependent branch or index in the source; the compiled code was not inspected) |
| Reviewed, fixes open | `scram` channel binding: no defect found that accepts a wrong server, runs an unbound exchange where a bound one was possible, or leaks a secret; every test value was recomputed by the reviewer. Open: the theorem `Faults.refused_is` allows a comma in the error name, so it is weaker than the README says (run-time behavior is right); an empty certificate hash falls back to an unbound exchange under `AllowUnbound`; a hash of any non-empty length is accepted |
| Reviewed, fixes open | `pgclient`: a test tool, not yet fit to build on. No message sequence was found that opens a session without the server's signature being accepted, and the password does not leave the process. Open: a connection can still be used after a timeout or a refused message, when the stream position is unknown; timeouts can be disabled silently and bound one read, not a whole call; a server can make `login` or a query use unbounded memory; the row width check gives wrong answers for some valid extended batches; the two login theorems are about one step, not a whole login from the start; the trace keeps the cancel key; five scenarios would pass with a broken client; `run.sh` uses floating image tags |
| Reviewed, fixes open | `x509`: do not rely on it yet. A critical key-identifier extension is accepted without being processed; the leaf's own public key is not checked for size or validity; issuer and subject names are not parsed, so empty names are accepted and can dodge path-length counting; a leaf that is itself marked as an authority is accepted; a trust anchor sent by the server is checked as if it were an intermediate |
| Reviewed, fixes open | `tls13`: no defect found in the key schedule, transcript hash, record protection or padding scan (all RFC 8448 values and the computed values for the other two suites were recomputed by the reviewer). Open: a ServerHello without an extensions block gets the wrong alert and is outside the downgrade theorem; the bodies of some EncryptedExtensions, NewSessionTicket and HelloRetryRequest extensions are not validated; only X25519 is offered |

No review is recorded for `m0_echo`. A review is a second reading of the contracts and code. It is
not a security audit, and Rattle itself is a research preview that is not security audited.

## Check it yourself

Rattle builds only on x86-64 Linux with AVX2. On other hosts, run the `bazel` commands inside the
toolchain container that `tools/bootstrap-toolchain.sh` creates.

```sh
bazel build //crates/kdf:all      # compiles one crate and checks its proofs
bazel test //crates/kdf:all       # its unit tests
bazel build //crates/...          # every crate
bazel test //crates/...
python3 tools/vectors/run.py      # the vector cases, from the repository root on the host
```

A build that exits 0 and prints no line about an axiom is the verdict. Unit tests and vector cases
are tests of particular inputs, not proofs.
