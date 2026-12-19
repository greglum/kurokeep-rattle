# Conformance suite

A black-box HTTP suite that any Kurokeep build must pass, and the vendor doubles it runs against.
It knows nothing about the target's language. It checks status, headers, body shape, and state
that later API calls show.

Everything here is Python 3 standard library. There is nothing to install.

The existing Kurokeep is the reference: every case passes against it. [BASELINE.md](BASELINE.md)
has the commit, the settings, the results and what the first live run corrected.

## Run it

```sh
KEEP_URL=http://127.0.0.1:8080 conformance/run.sh
```

`run.sh` starts the doubles, runs the suite, prints a scorecard per area and writes
`conformance/out/scorecard.json`. Arguments pass through to the suite:

```sh
conformance/run.sh --area LEDGER --area SPEND   # some areas
conformance/run.sh --case GW-CHAT-001 -v        # one case
cd conformance && python3 -m suite --list       # every id
```

| Exit status | Meaning |
| --- | --- |
| 0 | Every selected case passed |
| 1 | At least one case failed or errored |
| 2 | The doubles did not start (a port is in use, for example) |

`failed` means the target answered with the wrong thing. `errored` means the case got no usable
answer, or could not create what it needs. A skipped case counts as errored.

Test the doubles and the runner without a target:

```sh
cd conformance && python3 -m unittest
```

## What the target needs

Start `python3 -m doubles` (or the issuer the target already uses) before the target, because a
target may read the issuer's metadata at startup. Then set on the target:

| Setting | Value |
| --- | --- |
| OIDC issuer | `http://127.0.0.1:19090`, client `middleware-local`, client secret `local-fixture-secret` (a public test value) |
| Bootstrap operator | subject `operator-1` at that issuer |
| Management origin | `http://console.localhost:8080` |
| App origin | `http://fixture.localhost:8080`, bound to app `fixture`, with login |
| Preview origin | `http://preview.localhost:8080` |
| Cookies | allowed over plain HTTP (`dev_insecure_cookies` in Kurokeep) |
| `limits.login_starts_burst` | 50 or more. The default of 5 is too low: the suite signs in about five times, and the sign-in cases add more |
| Sign-in routes | At least 10 calls at once from one client, then one a second. Kurokeep fixes this and has no setting for it. The suite paces itself to stay inside, so sign-ins add waits of about a second |
| `limits.request_body_bytes` | 1 MiB, or set `KEEP_BODY_LIMIT` to match |
| `limits.model_max_input_chars` | 32,000, or set `KEEP_INPUT_CHARS` to match. At least 20,000, which GUARD-022 sends |

Use a target made for testing. The suite creates apps, keys, connections, resources, policies and
releases, and does not remove them. Their ids start with `cf-` and end with the run id, so runs
do not collide. It also sets the policy, budget and active release of app `fixture`.

**One run at a time.** Run ids keep most cases apart, but these change state that every run on the
same target shares. Two runs at once, or a parallel runner, would make them fail each other:

| Cases | Shared state they change |
| --- | --- |
| THREAD-010, THREAD-015, THREAD-016 | Switch conversation storage of app `fixture` off and on |
| THREAD-012, THREAD-016 | Delete every thread of `KEEP_OTHER_USER_SUBJECT` in app `fixture` |
| REL-013 to REL-020 | Change the active release of app `fixture`. REL-013 to REL-018 also make it public for a while |
| AUTH-032 | Disables `KEEP_OTHER_USER_SUBJECT`, which ends all of that person's sessions, then enables it |

Each of them puts the setting back when it ends. A run that is killed may not: the next run sets
the policy of `fixture` again, but a person left disabled must be enabled by an operator.
Thread cases delete the threads they make, because a person can keep only 100 in one app.

**Operator credential.** The suite signs in as an OIDC subject (`KEEP_OPERATOR_SUBJECT`) and uses
the session. An operator token is not enough: Kurokeep does not let one create keys or grants.

### Settings

| Variable | Default | Meaning |
| --- | --- | --- |
| `KEEP_URL` | `http://127.0.0.1:8080` | Address every socket connects to. The `Host` header picks the origin |
| `KEEP_MGMT_URL`, `KEEP_APP_URL`, `KEEP_PREVIEW_URL` | `console`, `fixture`, `preview` under `.localhost`, on the port of `KEEP_URL` | Public URL of each origin |
| `KEEP_APP_ID` | `fixture` | App bound to the app origin |
| `KEEP_OPERATOR_SUBJECT`, `KEEP_USER_SUBJECT`, `KEEP_OTHER_USER_SUBJECT` | `operator-1`, `user-1`, `user-2` | OIDC subjects |
| `KEEP_BODY_LIMIT` | `1048576` | The target's request body limit in bytes |
| `KEEP_INPUT_CHARS` | `32000` | The target's limit on model input characters |
| `KEEP_DEAD_URL` | `http://127.0.0.1:9` | An address the target may dial where nothing listens |
| `KEEP_RUN_ID` | random | Suffix of every id the run creates |
| `KEEP_TIMEOUT` | `30` | Seconds to wait for one response |
| `DOUBLE_OPENAI_PORT`, `DOUBLE_ANTHROPIC_PORT`, `DOUBLE_OIDC_PORT` | `19201`, `19202`, `19090` | Ports `run.sh` starts the doubles on |
| `DOUBLE_BIND` | `127.0.0.1` | Address the doubles bind |
| `DOUBLE_OPENAI_URL`, `DOUBLE_ANTHROPIC_URL` | the ports above | Where the suite reaches the doubles |
| `DOUBLE_OPENAI_TARGET_URL`, `DOUBLE_ANTHROPIC_TARGET_URL` | same as the line above | Where the target reaches them |
| `DOUBLE_OIDC` | `start` | `external` uses an issuer that already runs. It must allow the two redirect URIs and the three subjects, and take the subject from `login_hint` |
| `DOUBLE_OIDC_ISSUER` | the issuer's own URL | Issuer URL in discovery and tokens |
| `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | `middleware-local`, `local-fixture-secret` | Client the issuer accepts |
| `CONFORMANCE_OUT` | `conformance/out/scorecard.json` | Scorecard path |

### A target in a container

The target must reach the doubles on the host, and an issuer URL must mean the same thing to the
target and to the suite. With Kurokeep's local compose stack, its own issuer already does that:

```sh
DOUBLE_OIDC=external \
DOUBLE_BIND=0.0.0.0 \
DOUBLE_OPENAI_TARGET_URL=http://host.docker.internal:19201 \
DOUBLE_ANTHROPIC_TARGET_URL=http://host.docker.internal:19202 \
conformance/run.sh
```

`DOUBLE_BIND=0.0.0.0` opens the doubles to your network for the length of the run. They hold no
secrets, but do not use it on a network you do not trust.

## Case ids

`<AREA>-<number>`, for example `GW-CHAT-001`. An id is stable: never reuse or renumber one.
A removed case leaves a gap. The test method carries the same number (`test_001_...`).
[CASES.md](CASES.md) has one line per case with the source file its expectation came from.

A **provisional** case has an expectation the source did not settle. CASES.md says why. The suite
runs and counts it like any other, and the scorecard marks it.

<!-- areas: written by python3 -m suite.catalog -->
| Area | Covers | Cases | Provisional |
| --- | --- | ---: | ---: |
| `GW-CHAT` | OpenAI chat completions | 30 | 0 |
| `GW-RESP` | OpenAI responses | 25 | 0 |
| `GW-EMB` | Embeddings | 12 | 0 |
| `GW-MODELS` | Models list | 7 | 0 |
| `GW-ANTH` | Anthropic messages | 22 | 0 |
| `AUTH` | Key auth, scopes and sign-in | 31 | 0 |
| `GRANT` | Grants | 12 | 0 |
| `LIMIT` | Rate limits | 9 | 0 |
| `SPEND` | Monthly spend ceilings | 10 | 0 |
| `LEDGER` | Ledger holds and settlement | 28 | 0 |
| `ROUTE` | Routing and failover | 23 | 0 |
| `GUARD` | Guardrails | 23 | 0 |
| `PROMPT` | Prompts | 14 | 0 |
| `THREAD` | Threads | 16 | 0 |
| `MCP` | MCP | 20 | 0 |
| `ADMIN` | Admin API | 22 | 0 |
| `REL` | Release hosting | 25 | 0 |
| `HTTP` | HTTP hygiene | 22 | 0 |
| **All** | | **351** | **0** |
<!-- /areas -->

To add a case, write a method with `@case(id, asserts, source)` in `suite/areas/`, then run
`python3 -m suite.catalog` to update CASES.md and the table. The self-test fails when they differ.

## The doubles

| Double | Port | Serves |
| --- | --- | --- |
| OpenAI-compatible | 19201 | `GET /v1/models`, `POST /v1/chat/completions` (JSON, SSE, tools, structured output, usage), `POST /v1/embeddings` |
| Anthropic | 19202 | `POST /v1/messages` (JSON, SSE, tools, usage), `POST /v1/messages/count_tokens` |
| OIDC issuer | 19090 | Discovery, JWKS, authorization code with S256 PKCE, RS256 ID tokens |

A vendor response is a pure function of the request: the same request gives the same bytes. The
reply to a chat is `Echo: <last user text>`, and a token is a word. So "hello there" always costs
2 prompt tokens and 3 completion tokens, and a case can state the exact price. The issuer cannot
be a pure function, because codes work once and tokens carry the time.

Pick a fault with the model name (`fault-500` anywhere in it) or the header `x-double-fault: 500`:

| Fault | Effect |
| --- | --- |
| any status, such as `429` or `500` | That status with a vendor-shaped error. 429 adds `retry-after` |
| `slow` | Waits before the first byte (`--slow-seconds`, 3 by default) |
| `disconnect` | Sends half of the JSON, or two SSE pieces, then hangs up |
| `malformed` | Answers 200 with broken JSON |
| `nousage` | Leaves the usage out |

The model name can also ask for token details in the usage. Case code uses them to check prices:

| In the model name | OpenAI-compatible double | Anthropic double |
| --- | --- | --- |
| `usage-read-3` | `prompt_tokens_details.cached_tokens` is 3 | Adds `cache_read_input_tokens: 3` |
| `usage-write-2` | No such field in this protocol | Adds `cache_creation_input_tokens: 2` |
| `usage-reason-2` | `completion_tokens_details.reasoning_tokens` is 2 | No such field in this protocol |

The totals do not change, so a number above the total is a vendor report that makes no sense.

Every double answers `HEAD` like `GET` without the body, because Kurokeep's connection test sends
`HEAD` to the base URL.

Each vendor double records what reached it at `GET /_double/requests?model=<name>`. Cases use
this to show that a refused call never left the gateway and that a retry was not sent twice.

## Not covered

- Key, session and preview link expiry: the API gives no way to move the clock.
- A session of one app used on another app's origin: the suite needs only one app origin.
- Which of cache reads and cache writes is cut first when both exceed the input. Neither vendor
  protocol here can report that: one has no cache writes, the other adds both to the total.
- The half-open state of the circuit breaker, which needs a 30 second wait.
- The fixed limit on sign-in calls itself: reaching it would refuse the sign-ins of later cases.
- The body of the 400 for a malformed chunk. Kurokeep sends plain text there, not its error
  envelope (see BASELINE.md).
- SQL, vector and search resources, which need databases. Images, rerank and MCP upstreams.
- Crash recovery and behavior across a restart: the suite only speaks HTTP.
- TLS, and the console's pages.
