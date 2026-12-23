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

- **passed:** every check of the case held. One case can need two requests (seal and open, or
  encode and decode), and it still counts once.
- **failed:** a check did not hold. The request, the expected answer and the actual answer are
  printed. An `error` answer is a failure. A request that stops the binary is also listed as a
  `CRASH`, and the run goes on with the next request.
- **skipped:** the case does not apply to the API. The reason is printed.
- **informational:** `i_` cases of the JSON test suite, where a parser may accept or refuse. The
  answer is printed and never fails the run.

The exit status is 1 if anything failed or crashed. The last line, `total failures`, adds failed
cases and crashes, so one crashing request can count twice there.

## What is covered

| File | Requests |
| --- | --- |
| `hash/sha256.json`, `hash/sha256-extra.json` | `sha256`, with `repeat` expanded |
| `aead/chacha20.json` | `chacha20` |
| `aead/poly1305.json` | `poly1305` |
| `aead/poly1305-keygen.json` | `chacha20` of 32 zero bytes at counter 0 |
| `aead/chacha20-poly1305.json` | `aead-seal` and `aead-open` |
| `wycheproof/chacha20_poly1305_test.json` | valid: seal and open; invalid: `aead-open` answers `none`. Nonces that are not 12 bytes are skipped |
| `wycheproof/x25519_test.json` | `x25519`, comparing the shared secret, for `valid` and `acceptable` cases |
| `encoding/base64.json` | `base64-encode` and `base64-decode` |
| `encoding/base16.json` | `hex-encode` and `hex-decode`. The RFC's text is uppercase and the crate is lowercase, so the text is lowercased first |
| `json/rfc8259.json`, `json/jsontestsuite.json` | `json-parse-print`: accepted texts must give some print, refused texts `none` |

Two limits on what a pass says:

- 31 X25519 cases expect an all-zero shared secret. They are the ones flagged `LowOrderPublic`
  and `ZeroSharedSecret`. The function is right to return it. A protocol must refuse it, which
  this tool does not test.
- For JSON, only acceptance is checked, not the printed text: the files publish no expected
  print. The parser runs with a depth limit of 128 and a size limit of 1 MiB, so a refused text
  may have been refused by a limit rather than by the grammar. Two cases nest 100,000 deep
  (`n_structure_100000_opening_arrays` and `n_structure_open_array_object`), so the depth limit
  is what refuses them.

No published file here covers `utf8-validate` or the URL-safe base64 functions.

## Add an algorithm

1. In [crates/vecrun](../../crates/vecrun), add a request handler and its line in `dispatch`, and
   the crate to `BUILD.bazel`.
2. In [cases.py](cases.py), add one mapping function and list its files in `FILES`.
