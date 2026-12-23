# Vector runner

Each proved crate's unit tests copy a few published vectors into Rattle source. This tool runs
every applicable case of the files below against the compiled code instead. It is a test, not a
proof.

## Run it

From the repository root, with the toolchain container running:

```sh
python3 tools/vectors/run.py                          # build //crates/vecrun, then run every file
python3 tools/vectors/run.py --no-build               # use the binary already built
python3 tools/vectors/run.py wycheproof/x25519_test.json
```

It needs Python 3 (standard library only) and Docker. It runs the binary with
`docker exec -i rattle-dev`; `--container` names another container, and `DOCKER_CONTEXT`, if set,
chooses the Docker context (otherwise the current context is used). The repository must be mounted in
the container at `/work/<name of the repository folder>`.

## What the numbers mean

One line per file: `N cases, passed, failed, skipped`, and `informational` when the file has such
cases and `known disagreements` when it has those. They add up to `N`, or the run stops. A last
block adds up all files.

- **passed:** every check of the case held. One case can need several requests (seal and open, or a
  whole SCRAM exchange), and it still counts once.
- **failed:** a check did not hold. The request, the expected answer and the actual answer are
  printed, and the later steps of that case are not run. A request that stops the binary is also
  listed as a `CRASH`, and the run goes on with the next request.
- **skipped:** the case does not apply to the API. The reason is printed.
- **expected refusal:** how many passed cases expected a `refused` answer, by exact reason. A case
  can expect more than one. A reason in brackets says why the case expects it, where that is this
  crate's policy or a limit of `vecrun` rather than the vector's own verdict.
- **informational:** `i_` cases of the JSON test suite, where a parser may accept or refuse. The
  answer is printed. Only a `protocol-error` or a missing answer fails them. The file under
  `vectors/` has none today.

A `protocol-error` answer (an unknown request, a wrong field count, bad hex) fails every check,
also one that expects a refusal. A refusal passes only where the case names that exact reason.

- **known disagreements:** x509 cases that get an answer the suite does not accept, listed in
  [x509_known.py](x509_known.py).

The exit status is 1 if anything failed, crashed or is uncovered. The last line, `total failures`,
adds failed cases, crashes and uncovered requests, so one crashing request can count twice there.

## What is covered

| File | Requests and checks |
| --- | --- |
| `hash/sha256.json`, `hash/sha256-extra.json`, `hash/sha384.json`, `hash/sha512.json` | `sha256`, `sha384`, `sha512`, with `repeat` expanded |
| `hmac/hmac-sha256.json`, `-sha384`, `-sha512`, and the three `wycheproof/hmac_*_test.json` | the HMAC and its verify request: a valid tag must match and verify, an invalid one must not. For truncated tags, see below |
| `kdf/hkdf.json`, `wycheproof/hkdf_sha256_test.json`, `-sha384` | HKDF-Extract and Expand. Sizes over 255 digests must be refused. `-sha512` is all skipped: `kdf` has no HKDF over SHA-512 |
| `tls13/rfc8448.json` | every value of each trace's `expect`, one case per value: key shares and shared secrets (`x25519`, `p256-ecdh`), the key schedule (`hkdf-extract`, `hkdf-expand-label`), binder and Finished values (`hmac-sha256`). Transcript hashes are computed by this tool |
| `kdf/pbkdf2-hmac-sha256.json`, `wycheproof/pbkdf2_hmacsha256_test.json` | `pbkdf2` |
| `pgwire/scram-sha256.json` | the whole exchange of RFC 7677. This tool joins the messages and xors the client key with the client signature, and compares the published proof and messages itself as well as with `ct-equal` |
| `aead/*.json`, `wycheproof/chacha20_poly1305_test.json` | `chacha20`, `poly1305`, `aead-seal`, `aead-open` |
| `aes/aes128-block.json`, `aes/aes256-block.json` | `aes128-block`, `aes256-block` |
| `aes/aes-gcm.json`, `wycheproof/aes_gcm_test.json` | `aes-gcm-seal` and `aes-gcm-open`, both key sizes |
| `dh/x25519.json`, `wycheproof/x25519_test.json` | `x25519`, comparing the shared secret |
| `sig/ed25519.json`, `wycheproof/ed25519_test.json` | `ed25519-verify` and `ed25519-verify-strict` |
| `ec/p256-ecdsa-verify.json` | `p256-verify-message` for SHA-256; for SHA-384 and SHA-512, the first 32 bytes of the hash to `p256-verify-digest` |
| `wycheproof/ecdsa_secp256r1_sha256_test.json` | `p256-verify-der` |
| `wycheproof/ecdsa_secp256r1_sha256_p1363_test.json` | `p256-verify-message` |
| `ec/p256-ecdh.json` | `p256-ecdh` for the shared secret and for x of the own public key (d times G), `p256-decode-point` for both points |
| `wycheproof/ecdh_secp256r1_ecpoint_test.json`, `wycheproof/ecdh_secp256r1_test.json` | `p256-ecdh` and `p256-decode-point` |
| `ec/p384-ecdsa-verify.json`, `ec/p384-ecdsa-rfc6979.json` | `p384-verify-message` for SHA-384; for SHA-256 and SHA-512 the whole hash to `p384-verify-digest`, and for SHA-1 and SHA-224 too, hashed by this tool |
| `wycheproof/ecdsa_secp384r1_sha384_test.json` | `p384-verify-der` |
| `wycheproof/ecdsa_secp384r1_sha384_p1363_test.json` | `p384-verify-message` |
| `ec/p384-ecdh.json`, `wycheproof/ecdh_secp384r1_ecpoint_test.json`, `wycheproof/ecdh_secp384r1_test.json` | `p384-ecdh` and `p384-decode-point`, as for P-256 |
| `rsa/*.json`, `wycheproof/rsa_*_test.json` | `rsa-pkcs1v15-verify`, `rsa-pss-verify` |
| `wycheproof/rsa_signature_*_test.json#key` | `der-two-integers` on each group's DER public key |
| `encoding/base64.json`, `encoding/base16.json` | encode and decode. The RFC's hex is uppercase and the crate is lowercase, so the text is lowercased first |
| `json/rfc8259.json`, `json/jsontestsuite.json` | `json-parse-print`: an accepted text must give the canonical print that [json_canon.py](json_canon.py) works out, and that print must give itself; a refused one `invalid-syntax`, and the two that nest 100,000 deep `depth-limit` |
| `json/rfc8259.json#utf8`, `json/jsontestsuite.json#utf8` | `utf8-validate`: `ok` for every accepted text, `not-utf8` for the 12 cases listed in [cases_text.py](cases_text.py) |
| `x509/certificates.json` | `x509-chain` with the policy of the case, `x509-parse` or `x509-anchor`, with the exact error name; for an accepted chain also `x509-verify` for each signature and `x509-match-*` for the leaf |
| `x509/fields.json` | `x509-parse` and `x509-anchor`, compared with the fields that `cryptography` reads |
| `x509/limbo-*.json`, and the download of `--limbo` | `x509-chain` for the cases of x509-limbo: see below |
| `handwritten self-check` | not a file: see below |

Files under `vectors/` that are not named above are not run: those under `http1/`.

## x509-limbo

[cases_x509.py](cases_x509.py) sorts each case before it is run, from the case and its
certificates, into run or one of these skips: client authentication, no server name, CRL,
unsupported key or signature algorithm, or path building (the given order is not a chain by names and
another order is). Name constraints do not skip a case. The crate checks the dates, the purposes, the
path length and the name constraints of an anchor too.

9,390 cases of the `bettertls` part are not under `vectors/`: their certificates are 16 MB. The stored
file has their number, and the normal run counts them as skipped. To run them too, download
`limbo.json` at the pinned commit and name it. Its SHA-256 is checked before it is read:

```sh
python3 tools/vectors/run.py --limbo /path/to/limbo.json
```

[limbo_suite.py](limbo_suite.py) holds the commit and the hash.

The cases run as a client of the public web would ask: the leaf needs an extKeyUsage with serverAuth,
and wildcards count. The suite names no public suffixes, so the list is empty, which
`public_policy` itself would refuse. Many of its leaves are valid for years, so there is no limit for
the lifetime either. Two of its cases say
the opposite about a leaf without extKeyUsage (`rfc5280::eku::ee-without-eku` and
`webpki::eku::ee-without-eku`), so one of them is always a disagreement.

The suite says only accept or refuse, so any refusal agrees with a refusal, and the run counts the
crate's reasons. A case on which the crate and the suite differ is listed in
[x509_known.py](x509_known.py) with the crate's answer and the number of a finding, which says why.
It is run, must get that answer, and is counted as a known disagreement, not as passed. A
disagreement that is not listed fails the run. The run exits 0 with listed cases, so read that
count.

The suite's `extended_key_usage`, `key_usage` and `signature_algorithms` options are not carried.
Six cases that run set one of the first two, to `serverAuth` or `digitalSignature`, which the crate
always requires when the extension is there. None sets the third.

To move to another commit of the suite, change the constants of [limbo_suite.py](limbo_suite.py) and
run [limbo_convert.py](limbo_convert.py).

## Self-check

The `probes*.py` files hold handwritten requests with exact answers. None is a published vector,
and a pass says less than the files above. They reach what no file does: refusals, limits,
base64url, HKDF-Expand-Label over SHA-384, and the canonical print of JSON written out by hand.
Expected values come from `hashlib`, from OpenSSL (see [probes_data.py](probes_data.py)) or are
written by hand. They always run.

Before anything else, [coverage.py](coverage.py) asks the binary for `list-ops` and fails the run if
a request has no probe that expects a value, or can refuse and has no probe that expects a refusal.

## Limits on what a pass says

- **Truncated tags.** The verify requests take only whole tags. For a shorter tag this tool compares
  the start of the HMAC itself, and requires the verify request to refuse it, also for a valid tag.
- **Skips that hide a case the file has an opinion on.** AES-192, nonces that are not 96 bits and
  GCM tags that are not 128 bits are not offered by the crates. In the ECDH file with
  SubjectPublicKeyInfo keys, only the plain named-curve P-256 or P-384 form is read, by its fixed
  start; the rest, mostly unusual DER encodings, is skipped.
- **`acceptable` key agreement cases.** The runner asks for one outcome: the published secret, or a
  refusal. It does not leave the choice free.
- **X25519.** 31 Wycheproof cases expect an all-zero shared secret. The function is right to return
  it. A protocol must refuse it, which this tool does not test.
- **JSON.** The files publish no expected print; this tool's own printing rule stands in. The parser
  runs with a depth limit of 128 and a size limit of 1 MiB.
- **P-256 and P-384 public keys** are not made by any request, so a public key that a file
  publishes is checked by its x coordinate only.
- **Streaming.** The `Hmac`, `Sha256`, `Sha512` and `Sha384` types that take a message in pieces are
  not run here. Every request is one call on the whole input.

## Add an algorithm

1. In [crates/vecrun](../../crates/vecrun), add a handler, its line in `OPS` of `requests.rs`, and
   the crate to `BUILD.bazel`.
2. Add one mapping function to a `cases_*.py` file and list its files in `FILES` in
   [cases.py](cases.py). [core.py](core.py) says what a case can check.
3. Add the probes. The run fails until the new request has them.
