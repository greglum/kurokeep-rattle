# mcp

Frames JSON-RPC 2.0 messages the way the Model Context Protocol (MCP) uses them: it reads and writes
messages, keeps their ids apart, gives error codes, names methods, runs the lifecycle of both sides,
judges requests that come without a handshake, and tracks the requests that are outstanding. The keep serves
MCP to clients, and calls MCP servers upstream.

It follows the JSON-RPC 2.0 specification and MCP revisions 2025-03-26, 2025-06-18, 2025-11-25 and
2026-07-28, as far as the keep uses them. It does no IO. It depends on `json`, and on `utf8` to check the ids that
a client sends and for the lemmas about the byte ranges.

A client or an upstream that works with the reference gateway, the Rust one that this replaces, works here.
"The reference" below is that gateway, and the files named are in its `crates/resources/src`, unless another crate is
named. [What differs](#what-differs-from-the-reference) is one short table.

**A gateway uses `receive`.** It takes the body of one `POST` and says what to do with it. It has no sessions.

## Functions

| Function | Answer |
| --- | --- |
| `receive(text, per_request, limits)` | for a gateway: what to do with the body of one `POST`, in every version |
| `read(text, limits)` | for a server with sessions: the `Message`, or a `Refusal` that says whether an answer is due |
| `read_upstream(text, limits)` | for a client: the `Message`, or a `Broken` that says which request fails |
| `classify(value, limits)` | the `Kind` of one decoded JSON value, or a `Reason` |
| `encode_request`, `encode_notification`, `encode_response`, `encode_failure` | the bytes of a message, or a `Reason` |
| `code(version, reason)`, `fault_code(fault)` | the error code |
| `route(name)` | the `Method`, or `Unknown` |
| `serve(state, message)` | for a server with sessions: its next state and what to do. Stricter than `receive` |
| `serve_alone(message)` | what to do when the transport says the message is of revision 2026-07-28 |
| `client_start`, `client_send`, `client_answer`, `client_failed`, `client_receive` | the client's side of the lifecycle |
| `server_version`, `client_version`, `version_text` | version negotiation |
| `has_handshake`, `offers`, `is_whole` | what depends on the version |
| `probed`, `called` | what an upstream's answer to `server/discover` and to `tools/call` says |
| `SentIds::new`, `register`, `complete`, `cancel`, `may_send_id` | the outstanding requests |

Only `read` and `read_upstream` make a `Message`: its fields are private. `kind()` says whether it is a
request, a notification, a response or an error response. `params()` has the typed params of a request.
`meta()` says what "_meta" of a request says about the version. `body()` is the byte range of "params",
"result" or the error's "data" in the text. `initialize_result()`, `outcome()` and `offer()` say what a
response says. The arguments of a tool or a prompt and all results stay in the text: take the range and
hand it on.

The text is parsed once and searched for repeated names once. `receive`, `read` and `read_upstream` are the only
functions here that parse.

## Limits

The caller passes `Limits`. These are the `DEFAULT_LIMITS`:

| Field | Bound | Default | Longest in the reference |
| --- | --- | --- | --- |
| `max_message` | bytes of a message | 1 MiB | the same (`kernel/src/config/limits.rs:11,72`) |
| `max_depth` | arrays and objects open at once | 64 | the same (`model/tools.rs:251`) |
| `max_name` | bytes of the name of a tool or a prompt | 1,024 | 180 for a tool, 40 for a prompt |
| `max_uri` | bytes of the "uri" of a resource | 2,048 | 123 |
| `max_cursor` | bytes of a "cursor" | 1,024 | the same (`mcp/upstream_tools.rs:29,130-132`) |
| `max_id` | bytes of an id | 1,024 | no limit |
| `max_method` | bytes of a method name, for `read` and `read_upstream` only | 256 | no limit |
| `max_info` | bytes of a protocol version, and of each "name" and "version" of a client or a server | 256 | no limit |

The reference has no limit of its own on names, uris and ids that clients send. The limits here are for safety, and
are above everything that it can serve:

- A tool of an upstream is named `upstream__`, the id of the upstream, `__` and its own name
  (`mcp/upstream_tools.rs:44-46`). The id has up to 40 bytes (`admin_mcp_upstreams.rs:79`, `kernel/src/id.rs:11-17`)
  and the name up to 128 (`mcp_discovery/answer.rs:12,35`), so the longest has 180. `upstream_names_fit` proves that
  the default limits let every such name pass.
- A prompt is found by its id, of up to 40 bytes (`prompts/runtime.rs:99`).
- The longest uri is `kurokeep://corpus/`, a resource id of up to 40 bytes, `/` and a corpus id of up to 64
  (`mcp/mod.rs:343`, `search/config.rs:143-147`).

`receive` answers a name, uri or cursor over its limit with -32602 and an id with -32600. For the other functions,
the reasons are `TooLarge`, `TooDeep`, `IdTooLong` and `MethodTooLong`, and the params are `Invalid`.
`DEFAULT_MAX_OUTSTANDING` is 64. See the `json` crate before raising the depth.

## The gateway

`receive(text, per_request, limits)` judges each body alone. Any method is served on the first request, and
`initialize` may come again and again: there is no state (`mcp/mod.rs:110-186`).

`per_request` says that the headers are those of 2026-07-28: there is "Mcp-Method" or "Mcp-Name", or an
"MCP-Protocol-Version" that names none of 2024-11-05, 2025-03-26, 2025-06-18 and 2025-11-25
(`kernel/src/api_key.rs:49-61`). A body whose "_meta" has a name that starts with `io.modelcontextprotocol/` is of
that revision too (`mcp/wire.rs:84-94`). Every other body is answered in 2025-03-26.

`Received` has the version to answer in, the id to answer with, the method, the params, "_meta" and a verdict. The
first check that applies decides:

| Check | 2025-03-26 | 2026-07-28 | Reference |
| --- | --- | --- | --- |
| no JSON, too deep | -32700, no id | -32700, no id | `mcp/mod.rs:47-78` |
| a repeated name | -32700, no id | -32600, no id | `mcp/mod.rs:61-78` |
| "jsonrpc" is not "2.0", or "method" is no string or is empty | -32600 | -32600 | `mcp/mod.rs:130-134` |
| no "id" | not answered | not answered | `mcp/mod.rs:143-154` |
| "id" is null | not answered | -32600, no id | `mcp/mod.rs:123-134,143-154` |
| the method starts with `notifications/` | not answered, whatever the id is | goes on | `mcp/mod.rs:144-147` |
| "id" is no string and no integer | -32600, no id | -32600, no id | `mcp/mod.rs:81-83,126-134` |
| "_meta" lacks the version or the capabilities | | -32602 | `mcp/wire.rs:171-183` |
| "_meta" names another version | | -32022 | `mcp/wire.rs:207-210` |
| `initialize`, `ping` | served, params are not looked at | -32601 | `mcp/mod.rs:162-184` |
| `server/discover` | -32601 | served, params are not looked at | `mcp/mod.rs:162-184` |
| a method of tools, prompts or resources | served, or -32602 if its params do not read | the same | `mcp/mod.rs:189-248` |
| any other method | -32601 | -32601 | `mcp/mod.rs:171-184` |

`initialize` always answers 2025-03-26, whichever version was asked for (`mcp/wire.rs:234-244`): that is
`server_version()`.

A prompt name that is nothing but white space is refused (`mcp/mod.rs:284-288`). White space is what Unicode's
White_Space says, as for `trim`.

### What the caller checks

A body over the limit of the server does not reach the reference's handler: its HTTP layer refuses it
(`server/src/main.rs:112`). Do the same. `receive` gives `TooLarge` (-32600) if it gets one.

This crate sees no headers. Their checks fall between those above, in this order (-32020 is a header mismatch):

- **2025-03-26**: when the envelope is good, and before the body is taken for a notification, "MCP-Protocol-Version" may
  only be left out or be 2025-03-26, except with `initialize`. Else answer 400 and -32022 (`mcp/mod.rs:135-142`,
  `mcp/wire.rs:218-227`).
- **2026-07-28**, for a request:
  1. "MCP-Protocol-Version" and "Mcp-Method" are there once, and "Mcp-Name" exactly if the method has a name or a uri.
     Else -32020, even if the verdict is `InvalidMeta` (`mcp/wire.rs:154-169`).
  2. The verdict `InvalidMeta`.
  3. The headers say what the body says. Else -32020, even if the verdict is `UnsupportedVersion`
     (`mcp/wire.rs:185-205`).
  4. Every other verdict.

The statuses are 202 without a body for a notification, and else 200, but in 2026-07-28 they are 404 for -32601 and
400 for -32600, -32700, -32020, -32022 and `InvalidMeta` (`mcp/wire.rs:73-79,304-313`). `InvalidParams` has 200.

## A message that is not accepted

A server that uses `read` matches on the `Refusal`:

- `Answer(reason, id)`: answer with `encode_failure(version, id, code(version, reason), ...)`. The id is `None` when
  it could not be read, or when there are two. Then it is unknown.
- `Silence(reason)`: do not answer. The text parses, and it is a response, or a notification with bad params, a long
  or empty method name, or a repeated name. A text that does not parse always gives `Answer`.

The rule: a message with "method" is a notification if it has no "id", and is not answered for a fault that a
notification can have. Every other message with "method" is answered. A message without "method" but with
"result" or "error" is a response, and is never answered. Anything else is answered.

A client never answers a `Broken`. If `failed` has an id, that request fails: hand the id to `complete`, and
to `client_failed` while the client waits. Only a frame with "result" or "error" can name one
(`failed_is_answer`). `{"id":1}`, or a request of the upstream that does not read, names none: its id is the
upstream's own.

| Reason | Code |
| --- | --- |
| `NotJson`, `TooDeep` | -32700 |
| `DuplicateMember` | -32700 in a version with a handshake, -32600 in 2026-07-28 |
| `MethodTooLong` | -32601 |
| `BadParams` ("params" is an array) | -32602 |
| `Unwritable` (writers only) | -32603 |
| every other reason, `ScalarParams` and `EmptyMethod` too | -32600 |

| Fault | Code |
| --- | --- |
| `UnknownMethod` | -32601 |
| `InvalidParams`, `InvalidMeta` | -32602 |
| `UnsupportedVersion` | -32022 |
| `NotInitialized`, `Reinitialized` | -32600 |

## A server with sessions

The reference has none, and `serve` is not for a gateway: **it is stricter than `receive`** and refuses clients that
the reference serves. It is for a transport that keeps one state for each session.

With a handshake (`serve`):

- `ping` is served in every state.
- `initialize` is served once. With params that do not read it is refused, and the state does not move.
- `tools/list`, `tools/call`, `prompts/list`, `prompts/get`, `resources/list` and `resources/read` are served
  only after `notifications/initialized` came, and only with params that read.
- `notifications/initialized` has a verdict of its own, `Opened`. It comes once.
- `notifications/cancelled` and `notifications/progress` give `Heed`: act on it and do not answer. `Serve` is given
  for requests only (`serves_requests`).
- A notification is never answered. Before the server is ready none is acted on.
- A response changes no state. Match its id with `complete`.

Without a handshake (revision 2026-07-28) each request is judged alone and no state changes. `serve` does this
for a request whose "_meta" has a name that starts with `io.modelcontextprotocol/`. A caller whose transport
headers name that revision uses `serve_alone`, which refuses a request without such "_meta". The order is:

1. "_meta" has a string `io.modelcontextprotocol/protocolVersion` and an object
   `io.modelcontextprotocol/clientCapabilities`. Else `InvalidMeta`.
2. The version is 2026-07-28. Else `UnsupportedVersion`: give "requested" and "supported" in the "data".
3. The method is `server/discover`, or one of tools, prompts and resources. Else `UnknownMethod`.
4. The params read. Else `InvalidParams`.

## The client side

1. `client_start(Idle, id, limits)` gives `Waiting(sent)`: the state keeps the id of the initialize request, and
   `sent.id()` shows it. Before this nothing may be sent, not even a ping. The reference sends nothing either
   (`mcp_discovery/client.rs:201-219`).
2. `client_answer(Waiting, message)` looks at that id. The answer to another request, such as a ping, changes
   nothing. The answer to this one gives `Accepted` if it reads, has a version that this build has and offers
   tools, and else `Closed`. Then disconnect. "serverInfo" may be left out (`mcp_discovery/client.rs:208-215`).
3. `client_send(Accepted, Initialized)` gives `Open`.
4. In `Open` the client may send `ping`, `tools/list`, `tools/call`, cancellations and progress.

A client may send `ping` while it waits: the lifecycle text of MCP says that a client should send no request
*other than pings* before the server has answered `initialize`. When the answer is broken or does not come in
time, `client_failed` closes the client if it was the initialize request that failed.

`client_receive(state, message)` says what to do with what the upstream sends. Of requests the client serves only
`ping`, and it offers no client features. `Heed` stands for a notification.

An upstream may have no handshake. The client asks `server/discover` first, and `probed` says how to go on: at
2026-07-28 (`Current`), with `initialize` (`Handshake`), or not at all (`Stop`). `called` says of a `tools/call`
whether it is done, may be sent once more with a handshake (`Again`), or must never be sent again (`Lost`).

`Again` needs proof that the tool did not run (`no_double_run`): the status 400, one plain JSON body that repeats no name
and has no "result", and in it the error -32022 with this call's id, which says that 2026-07-28 was asked for and
lists only strings, a version with a handshake among them. The rules are the reference's
(`mcp_discovery/negotiate.rs:117-172,200-214`). It looks at the first 32 versions of an error and at all those of a
result (`mcp_discovery/negotiate.rs:177-180,203-204`), and so do these.

## Outstanding requests

- `SentIds` holds them. Its content is private: only `register` puts an id in.
- `register` takes an id that can be written and that `read` would accept, once, while fewer than `max` are
  outstanding. An `Id::Text` that is no UTF-8 is not taken, and neither is `-0`.
- `complete` is true once for a registered id, and removes it. Every id that is outstanding can be removed by
  its answer (`always_removable`), so no place is lost.
- `cancel` gives a request up. A late answer to it matches nothing. MCP does not let a client cancel
  `initialize`.
- **Never use an id twice in a session**, not even after its answer or its cancellation. The list knows only
  the outstanding ids, so a late answer to an old request would match a new one. A counter does this.
- Ids are compared by kind and bytes. An integer has one text, but for zero: `-0` is never registered, and in
  an answer it stands for `0`.
- `Id` is `Clone`: register one and send the other.

## What depends on the version

| Rule | 2025-03-26, 2025-06-18, 2025-11-25 | 2026-07-28 |
| --- | --- | --- |
| opening | `initialize`, then `notifications/initialized` | none: "_meta" in each request |
| methods next to tools, prompts and resources | `initialize`, `ping` | `server/discover` |
| a result without "resultType" | is whole | is not |
| the id of an error, if it is unknown | null | left out |
| a batch | refused | refused |

A server answers 2025-03-26 to `initialize`, as the reference does. A client
goes on with 2025-11-25, 2025-06-18 and 2025-03-26.

Revision 2025-03-26 allowed batches and later revisions do not. The keep has never served them, so an array is
refused in every version, with the reason `Batch` and -32600.

## Choices where the specifications leave room

- An id is a string, or a number written without fraction and exponent. `1.0` and `1e3` are refused.
  A number is kept as its text, so `-0` and very large integers are accepted and go back as they came.
- The number `1` and the string `"1"` are different ids.
- A request id is never null. The id of an error response may be null or left out.
- "params" is an object. `"params": null` counts as left out, and `"arguments": null` as no arguments. A
  "cursor" that is null counts as left out. `read` refuses an array with -32602, since JSON-RPC allows it and MCP
  does not, and a string, a number or a boolean with -32600, since JSON-RPC does not allow it either. `receive` reads
  such "params" as if they had no members, as the reference does.
- An empty method name, protocol version or tool name is refused (the reference knows no such tool, with the same
  -32602: `mcp/tools.rs:268-270`), and so is a prompt name that is empty or blank.
- "result" is an object. "error" has an integer "code" that fits in 64 bits, and a string "message".
- "method" together with "result" or "error" is refused, even if that member is null. But `receive` looks at
  "method" alone.
- A repeated name is refused in any object, at any depth. In a batch it is the batch that is refused.
- A member that is not named here is ignored.
- A writer writes a message only if `read` accepts the bytes under the same limits. It judges the depth, the
  size and then the texts before it prints, and leaves out "params" that is null.

## What differs from the reference

Every row is a choice for safety, or a place where the reference's JSON reader has limits that this one has not.

| What | Here | Reference | Can a peer that works with the reference notice? |
| --- | --- | --- | --- |
| A name repeated deeper than `params._meta`, such as in the arguments of a tool | refused, with the code of a repeated name | only the envelope, "params" and "_meta" are checked (`mcp/repeated_keys.rs:14-34`), and the last one counts | Yes, if it repeats names there. Which value it means is not clear, so the refusal stays |
| The same in the answer of an upstream | refused | the last one counts (`mcp_discovery/answer.rs:180-183`), but for a refusal that would send a call again (`mcp_discovery/negotiate.rs:165-172`) | Yes, if it repeats names |
| An answer of an upstream that has "method" next to "result" | refused | "method" is not looked at in a plain JSON body (`mcp_discovery/answer.rs:114-141`) | Yes, if it sends such an answer. JSON-RPC has none |
| An id such as `1.5`, `true` or `{}` in 2025-03-26 | -32600 without an id | served, and echoed (`mcp/mod.rs:123-129`) | Yes, if it uses such ids. MCP allows strings and integers only |
| An id of more than 1,024 bytes | -32600 without an id | no limit | Yes, if its ids are that long. The caller may raise `max_id` |
| A tool or prompt name of more than 1,024 bytes, or a uri of more than 2,048 | -32602 | an error too: nothing has such a name. -32602 (`mcp/tools.rs:236-270`, `mcp/upstream_call.rs:65-67,87-91`), or in 2025-03-26 -32002 for some uris (`mcp/mod.rs:399-411`) | No: it gets an error either way. The code may differ |
| An id `-0`, or an integer of more than 64 bits | taken, and echoed as it came | refused in 2026-07-28 (`mcp/mod.rs:81-83`), and may be echoed as another number in 2025-03-26 | No: more is accepted |
| A name that starts with `$serde_json::`, or a number that is too large for a 64-bit float | taken | no JSON (`model/tools.rs:256-296`) | No: more is accepted |
| `ping` of an upstream | the verdict `Serve`: the caller may answer | never answered (`mcp_discovery/client.rs:10-12`) | No, or only that it gets an answer |

## What it promises

Every function is total: it cannot panic and it ends, for every input. Each returns what its definition
in `specs/` says. Three notes:

- "Nested too deeply" and "not JSON" are not separate functions of the text. `read` equals its definition
  with `TooDeep` read as `NotJson`, and two more clauses say when it is which. `receive` says `NotJson` for both, since
  they have one code.
- The byte ranges are proved equal to the value skipper in `specs/Walk.antt`, which is proved to agree with
  the JSON parser.
- A writer's promise is stated on the value that it builds, in `specs/Write.antt`.

The gateway, in `lemmas/Gateway.antt`:

- `request_judged`: a request with an id is judged by its method and its params alone. `initialize_always`,
  `ping_always` and `work_at_once`: every method is served on the first request, and `initialize` again and again.
- `notifications_unanswered`, `null_id_unanswered`, `null_id_refused`, `no_id_unanswered`: what is not answered.
- `repeated_name_unread`, `unread_codes`: a repeated name, and its two codes.
- `modern_serves_marked`: what is served in 2026-07-28 names that version in "_meta".
- `received_arguments_read`: the range of the arguments holds the value that the parser read for them.

What an upstream's answer leads to, in `lemmas/Probes.antt`: `no_double_run`, `ok_never_again` (after the status 200
no call is sent again), `current_needs`, `handshake_needs` and `other_status_stops` (what `probed` needs to say
`Current` or `Handshake`).

Ids that are sent, in `lemmas/Sent.antt`: `sent_is_read` and `sent_is_answered` (every id that may be sent is
written, and it and its answer are read back with the same id, within the size and depth limits), `always_plain`, `minus_zero_never_held`,
`always_removable`, `registered_is_removed` and `no_utf8_not_registered`.

White space, in `lemmas/Blank.antt`: `white_space_is_blank` and `letter_is_not_blank`. The default limits, in
`proofs/Defaults.antt`: `upstream_names_fit`.

Other theorems about the definitions, in `lemmas/`:

- `same_members`, `extra_member`: only the six members decide what a message is.
- `written_is_read`: bytes that a writer gives are read, under the same limits, as what the value is.
- `request_written`, `notification_written`, `response_written`, `failure_written`, `unknown_id_null`, `unknown_id_left_out`: that is the
  message that was asked for, with the same id of the same type, in each version.
- `response_silent`: a text that parses and is refused is not answered if it has "result" or "error" and no
  "method". `notice_silent`, `request_answered`, `two_ids_no_echo`: when else an answer is due, and with which id.
- `response_names_request`, `failed_is_answer`: which outstanding request fails, and that only an answer fails one.
- `body_read`, `upstream_body_read`: the `body` of a message lies in the text and holds exactly the value that
  the parser read for the member it stands for. If the parser found no such member there is no body.
  `tool_arguments_read`, `prompt_arguments_read` and `capabilities_read` say the same of the ranges in the
  typed params. `member_missing` is the statement that a name the parser did not find gets no range.
- `new_serves`, `answered_serves`, `served_fits`, `serves_requests`: with sessions, before the server is ready only `initialize` and `ping` are
  served, nothing is served with params that do not read, and only requests are served.
- `request_keeps_unready`, `ready_by_initialized`, `opened_by_initialized`: only `notifications/initialized`
  makes a server ready.
- `handshake_serves`, `alone_serves`, `meta_first`, `version_second`, `method_third`, `marked_keeps_state`: each
  side of the table above serves only what its versions have, in the order given.
- `serves_own_methods`: the gateway serves only methods that the version it answers in has. `unstated_is_whole`: a
  result without "resultType" is whole from the versions with a handshake, and from no other.
- `idle_sends_nothing`, `waiting_sends`, `accepted_sends`: what a client may send before it is open.
- `other_response_waits`, `other_failure_waits`, `other_loss_waits`, `sending_waits`, `ended_by_its_answer`: only
  the answer to the initialize request, or its loss, ends the wait.
- `open_by_sending`, `answer_never_opens`, `accepted_by_answer`: how a client gets to be open.
- `client_serves_requests`: of what an upstream sends, only a request is served.
- `accept_only_supported`, `client_has_served`: version negotiation.
- `always_differ`: after any sequence of `register`, `complete` and `cancel` from an empty list, no two ids are
  equal.
- `same_id_equal`, `not_again`, `completed_is_gone`, `others_stay`, `registered_bounded`, `minus_zero_answers_zero`:
  an id matches only itself, is recorded once, is completed once, leaves the others, and no
  more than `max` are outstanding.

The bytes a writer gives are the printed text of the `json` crate. What else is true of them is in that crate.

## Not here

- HTTP and SSE: the headers of a request and whether they agree with its body (see
  [What the caller checks](#what-the-caller-checks)), session ids, authorization.
- What a server adds to a result at 2026-07-28: "resultType", how long it may be cached, and "_meta" with its
  name and version.
- Sampling, elicitation, tool schemas, and the content of any result. A caller that needs one reads it from
  the byte range.
- Timeouts, and sending a cancellation. `register` and `cancel` only keep the list.
