# Baseline: the suite against the existing Kurokeep

**351 of 351 cases pass, three runs in a row, with the same verdict for every case.** No case is
provisional. One probable Kurokeep defect was found, KD-1 below. No case asserts it, so it does not
show in the totals.

| | |
| --- | --- |
| Date | 2026-12-19 |
| Kurokeep commit | `bc347fc99895fa6383f613ebb22f6578591220cd`, version 0.5.0, built from a clean export |
| HTTP library | the version in `Cargo.lock:1256` (1.12.0). HTTP-001 to HTTP-007 and HTTP-009 depend on it |
| Platform | Linux arm64 containers, 12 CPUs, shared with other work |

## Stack and settings

`deploy/compose.local.yaml` with its own config, `deploy/compose.local.toml`, unchanged: the
gateway, the database, the fixture issuer, the fixture model and the seed jobs. Only the image
build was overridden, in two ways: at most 6 compile jobs at once, and a clean export of the commit
as the build context. The export was needed because `.dockerignore:10` lets in all of `console/`:
the build stopped at `COPY console/ ./` when the checkout held locally installed modules.

- `login_starts_burst` is 1000 in that config. The body limit (1 MiB) and the model input limit
  (32,000 characters) are Kurokeep's defaults, so `KEEP_BODY_LIMIT` and `KEEP_INPUT_CHARS` were
  not set.
- The suite ran on the host with the four `DOUBLE_*` settings in README.md, "A target in a
  container". Every other setting had its default.

## Results

Cells under the first two headings are passed / failed / errored. The last three columns were the
same in all three final runs.

| Area | First run, suite unchanged | After the issuer fix | Passed | Failed | Errored |
| --- | ---: | ---: | ---: | ---: | ---: |
| `GW-CHAT` | 0 / 0 / 30 | 30 / 0 / 0 | 30 | 0 | 0 |
| `GW-RESP` | 0 / 0 / 25 | 25 / 0 / 0 | 25 | 0 | 0 |
| `GW-EMB` | 0 / 0 / 12 | 12 / 0 / 0 | 12 | 0 | 0 |
| `GW-MODELS` | 1 / 0 / 6 | 7 / 0 / 0 | 7 | 0 | 0 |
| `GW-ANTH` | 0 / 0 / 22 | 22 / 0 / 0 | 22 | 0 | 0 |
| `AUTH` | 4 / 1 / 26 | 27 / 2 / 2 | 31 | 0 | 0 |
| `GRANT` | 0 / 0 / 12 | 12 / 0 / 0 | 12 | 0 | 0 |
| `LIMIT` | 0 / 0 / 9 | 9 / 0 / 0 | 9 | 0 | 0 |
| `SPEND` | 0 / 0 / 10 | 10 / 0 / 0 | 10 | 0 | 0 |
| `LEDGER` | 0 / 0 / 28 | 28 / 0 / 0 | 28 | 0 | 0 |
| `ROUTE` | 0 / 0 / 23 | 23 / 0 / 0 | 23 | 0 | 0 |
| `GUARD` | 0 / 0 / 23 | 23 / 0 / 0 | 23 | 0 | 0 |
| `PROMPT` | 0 / 0 / 14 | 14 / 0 / 0 | 14 | 0 | 0 |
| `THREAD` | 0 / 0 / 16 | 13 / 0 / 3 | 16 | 0 | 0 |
| `MCP` | 1 / 0 / 19 | 20 / 0 / 0 | 20 | 0 | 0 |
| `ADMIN` | 0 / 0 / 22 | 22 / 0 / 0 | 22 | 0 | 0 |
| `REL` | 0 / 0 / 25 | 25 / 0 / 0 | 25 | 0 | 0 |
| `HTTP` | 13 / 0 / 9 | 22 / 0 / 0 | 22 | 0 | 0 |
| **All** | 19 / 1 / 331 | 344 / 2 / 5 | 351 | 0 | 0 |

| Final run | Passed | Failed | Errored | Time |
| --- | ---: | ---: | ---: | ---: |
| 1 | 351 | 0 | 0 | 65 s |
| 2 | 351 | 0 | 0 | 66 s |
| 3 | 351 | 0 | 0 | 66 s |

## What the first live run corrected

The first result says little about Kurokeep: the suite could not sign in, so 331 cases had nothing
to run with. No case's statement about Kurokeep turned out to be false.

**Two faults in the suite's sign-in helper** (`suite/session.py`):

| Cases | What was wrong | Source |
| --- | --- | --- |
| 328 cases in the first run, in every area | The helper took only a 302 from the issuer. The fixture issuer sends 303, which is as valid. The issuer is not the target, so both are accepted | `crates/fixtures/src/oidc.rs:263` |
| AUTH-023, AUTH-029, AUTH-030, AUTH-032, THREAD-005, THREAD-012, THREAD-016 | The suite went over a second sign-in limit it did not know: all sign-in routes share 10 calls per client, then one a second. No setting changes it. The suite now waits before a call that would go over. It does not retry a refusal | `crates/access/src/ratelimit.rs:20`, used at `crates/access/src/login.rs:103`, `:202` and `:395` |

**Nine provisional cases made exact.** They passed, but they accepted more than one status, and
most also accepted a close without an answer. Each input below was sent 25 times, with one result.

| Case | Accepted before | Asserts now | Source |
| --- | --- | --- | --- |
| HTTP-001 | 400 or a silent close | 400 and close, with the two lengths in either order | `crates/server/src/main.rs:165`, `Cargo.lock:1256` |
| HTTP-002 | 400 | 400 `validation_failed` and close: the body was read as chunked | same |
| HTTP-003 | 400, 501 or a silent close | 400 and close | same |
| HTTP-004 | 400 or a silent close | 400 and close | same |
| HTTP-005 | 400 or a silent close | 400 and close | same |
| HTTP-006 | 400 or a silent close | 400 and close, for each of the four values | same |
| HTTP-007 | 400, 422 or a silent close | 400 and close, and no vendor call | same |
| HTTP-008 | 400 or 421 | 421 `unknown_origin` for no Host, for two that differ in either order, and for the same one twice | `crates/kernel/src/context.rs:232` |
| HTTP-009 | 400, 431 or a silent close | 431 and close | `crates/server/src/main.rs:165`, `Cargo.lock:1256` |

## Kurokeep defects

| Id | Expected | Observed |
| --- | --- | --- |
| KD-1, next to HTTP-007 | A malformed chunk size on `/v1/chat/completions`, `/v1/responses`, `/v1/embeddings` or `/v1/messages` is a 400 in the error envelope of that surface, as 413 and 408 are (`crates/server/src/origin_paths.rs:47`) | A 400 with a plain text body from the web framework: `Failed to buffer the request body: error reading a body from connection` |

KD-1 is probable, not certain: no Kurokeep source, test or document says what this body should be.
HTTP-007 therefore asserts the status, the close and that no vendor is called, but not the body.

## What this does not show

- A pass means a case agrees with this Kurokeep. It does not show that the case would catch every
  way another build could differ. README.md lists what is not covered.
- Vendor behavior comes from the doubles, not from real vendors.
