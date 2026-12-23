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
cases. The four add up to `N`, or the run stops.

- **passed:** every check of the case held. One case can need several requests (seal and open, or a
  whole SCRAM exchange), and it still counts once.
- **failed:** a check did not hold. The request, the expected answer and the actual answer are
  printed, and the later steps of that case are not run. An `error` answer is a failure, except
  where the case expects one. A request that stops the binary is also listed as a `CRASH`, and the
  run goes on with the next request.
- **skipped:** the case does not apply to the API. The reason is printed.
- **informational:** `i_` cases of the JSON test suite, where a parser may accept or refuse. The
  answer is printed and never fails the run. The file under `vectors/` has none today.

The exit status is 1 if anything failed or crashed. The last line, `total failures`, adds failed
cases and crashes, so one crashing request can count twice there.

## What is covered

| File | Requests |
| --- | --- |
| `hash/sha256.json`, `hash/sha256-extra.json` | `sha256`, with `repeat` expanded |
| `hash/sha384.json`, `hash/sha512.json` | `sha384`, `sha512` |
| `hmac/hmac-sha256.json`, `wycheproof/hmac_sha256_test.json` | `hmac-sha256` and `hmac-verify`: a valid tag must match and verify, an invalid one must not. For truncated tags, see below |
| `kdf/hkdf.json` | `hkdf-extract` and `hkdf-expand`, for the SHA-256 cases |
| `wycheproof/hkdf_sha256_test.json` | `hkdf-extract`, then `hkdf-expand` of its answer. Sizes over 255 * 32 must answer `error` |
| `tls13/rfc8448.json` | `hkdf-extract` and `hkdf-expand-label`: the values of the key schedule that follow from other published values. One case per value |
| `kdf/pbkdf2-hmac-sha256.json`, `wycheproof/pbkdf2_hmacsha256_test.json` | `pbkdf2` |
| `pgwire/scram-sha256.json` | the whole exchange of RFC 7677: `pbkdf2`, `hmac-sha256`, `hmac-verify`, `sha256`, `base64-encode` and `ct-equal`. This tool joins the messages and xors the client key with the client signature |
| `aead/chacha20.json` | `chacha20` |
| `aead/poly1305.json` | `poly1305` |
| `aead/poly1305-keygen.json` | `chacha20` of 32 zero bytes at counter 0 |
| `aead/chacha20-poly1305.json` | `aead-seal` and `aead-open` |
| `wycheproof/chacha20_poly1305_test.json` | valid: seal and open; invalid: `aead-open` answers `none`. Nonces that are not 12 bytes are skipped |
| `dh/x25519.json` | `x25519`. The 1,000-round iterated case is skipped |
| `wycheproof/x25519_test.json` | `x25519`, comparing the shared secret, for `valid` and `acceptable` cases |
| `encoding/base64.json` | `base64-encode` and `base64-decode` |
| `encoding/base16.json` | `hex-encode` and `hex-decode`. The RFC's text is uppercase and the crate is lowercase, so the text is lowercased first |
| `json/rfc8259.json`, `json/jsontestsuite.json` | `json-parse-print`: accepted texts must give a print that parses and prints to itself, refused texts `none` |
| `json/jsontestsuite.json#utf8` | `utf8-validate` answers `bad` for the cases listed below |
| `handwritten self-check` | not a file: see below |

`json/jsontestsuite.json#utf8` is these 12 cases, the ones of the suite whose input is not
well-formed UTF-8. All are `n_`:

`array_a_invalid_utf8`, `array_invalid_utf8`, `number_invalid-utf-8-in-bigger-int`,
`number_invalid-utf-8-in-exponent`, `number_invalid-utf-8-in-int`,
`number_real_with_invalid_utf8_after_e`, `object_lone_continuation_byte_in_key_and_trailing_comma`,
`string_invalid-utf-8-in-escape`, `string_invalid_utf8_after_escape`,
`structure_incomplete_UTF8_BOM`, `structure_lone-invalid-utf-8`, `structure_single_eacute`.

Vector files that are not named above are not run: there is no request for HMAC or HKDF over
SHA-384 or SHA-512, AES, P-256, Ed25519, RSA or HTTP/1.1.

## Self-check

[probes.py](probes.py) holds handwritten requests. None is a published vector, and a pass says less
than the files above. It covers:

- `ct-equal` and `ct-is-zero`: equal and unequal strings, unequal lengths, empty strings.
- `base64url-encode` and `base64url-decode`: a few texts, and refusals of padding, of the standard
  alphabet, of one leftover letter and of nonzero unused bits. No file under `vectors/` is for the
  URL-safe alphabet.
- The `error` answers of `pbkdf2` and `hkdf-expand-label` for input out of range.

## Limits on what a pass says

- **Truncated tags.** `hmac-verify` takes only whole 32-byte tags. For a tag of 16 bytes this tool
  compares the start of the `hmac-sha256` answer itself, and requires `hmac-verify` to answer `bad`,
  also for a valid tag.
- **RFC 8448.** Traffic secrets, exporter and resumption secrets, binders and Finished values need
  the hash of a transcript, and are left out. The hash of the empty transcript, which some labels
  take, comes from Python's `hashlib`.
- **Errors.** A case that expects an `error` answer accepts any reason.
- **X25519.** 31 Wycheproof cases expect an all-zero shared secret. They are the ones flagged
  `LowOrderPublic` and `ZeroSharedSecret`. The function is right to return it. A protocol must refuse
  it, which this tool does not test.
- **JSON.** The files publish no expected print, so the print is checked only to be a fixed point.
  The parser runs with a depth limit of 128 and a size limit of 1 MiB, so a refused text may have
  been refused by a limit rather than by the grammar. Two cases nest 100,000 deep
  (`n_structure_100000_opening_arrays` and `n_structure_open_array_object`), so the depth limit is
  what refuses them.
- **Streaming.** The `Hmac`, `Sha256`, `Sha512` and `Sha384` types that take a message in pieces are
  not run here. Every request is one call on the whole input.

## Add an algorithm

1. In [crates/vecrun](../../crates/vecrun), add a request handler and its line in `dispatch`, and
   the crate to `BUILD.bazel`.
2. Add one mapping function to a `cases_*.py` file and list its files in `FILES` in
   [cases.py](cases.py). [core.py](core.py) says what a case can check.
