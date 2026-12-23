# mcp

Frames JSON-RPC 2.0 messages the way the Model Context Protocol (MCP) uses them: it reads and writes
messages, keeps their ids apart, gives error codes, names methods, runs the lifecycle of both sides,
judges requests that come without a handshake, and tracks the requests that are outstanding. The keep serves
MCP to clients, and calls MCP servers upstream.

It follows the JSON-RPC 2.0 specification and MCP revisions 2025-03-26, 2025-06-18, 2025-11-25 and
2026-07-28, as far as the keep uses them. It does no IO. It depends on `json`, and on `utf8` for the lemmas
about the byte ranges.

## Functions

| Function | Answer |
| --- | --- |
| `read(text, limits)` | for a server: the `Message`, or a `Refusal` that says whether an answer is due |
| `read_upstream(text, limits)` | for a client: the `Message`, or a `Broken` that says which request fails |
| `classify(value, limits)` | the `Kind` of one decoded JSON value, or a `Reason` |
| `encode_request`, `encode_notification`, `encode_response`, `encode_failure` | the bytes of a message, or a `Reason` |
| `code(reason)`, `fault_code(fault)` | the error code |
| `route(name)` | the `Method`, or `Unknown` |
| `serve(state, message)` | the server's next state and what to do |
| `serve_alone(message)` | what to do when the transport says the message is of revision 2026-07-28 |
| `client_start`, `client_send`, `client_answer`, `client_failed`, `client_receive` | the client's side of the lifecycle |
| `server_version`, `client_version`, `version_text` | version negotiation |
| `has_handshake`, `offers`, `is_whole` | what depends on the version |
| `probed`, `called` | what an upstream's answer to `server/discover` and to `tools/call` says |
| `register`, `complete`, `cancel` | the outstanding requests |

Only `read` and `read_upstream` make a `Message`: its fields are private. `kind()` says whether it is a
request, a notification, a response or an error response. `params()` has the typed params of a request.
`meta()` says what "_meta" of a request says about the version. `body()` is the byte range of "params",
"result" or the error's "data" in the text. `initialize_result()`, `outcome()` and `offer()` say what a
response says. The arguments of a tool or a prompt and all results stay in the text: take the range and
hand it on.

The text is parsed once and searched for repeated names once. No other function here parses.

## Limits

The caller passes `Limits`. These are the `DEFAULT_LIMITS`:

| Field | Bound | Default |
| --- | --- | --- |
| `max_message` | bytes of a message | 1 MiB |
| `max_depth` | arrays and objects open at once | 64 |
| `max_id` | bytes of an id | 128 |
| `max_method` | bytes of a method name | 128 |
| `max_name` | bytes of the name of a tool or a prompt | 128 |
| `max_info` | bytes of a protocol version, and of each "name" and "version" of a client or a server | 256 |
| `max_uri` | bytes of the "uri" of a resource | 2,048 |
| `max_cursor` | bytes of a "cursor" | 1,024 |

`DEFAULT_MAX_OUTSTANDING` is 64. The first four are refused with `TooLarge`, `TooDeep`, `IdTooLong` and
`MethodTooLong`. The others make the params `Invalid` (-32602). See the `json` crate before raising the depth.

## A message that is not accepted

A server matches on the `Refusal`:

- `Answer(reason, id)`: answer with `encode_failure(version, id, code(reason), ...)`. The id is `None` when
  it could not be read, or when there are two. Then it is unknown.
- `Silence(reason)`: do not answer. The message is a response, or a notification with bad params, a long or
  empty method name, or a repeated name.

The rule: a message with "method" is a notification if it has no "id", and is not answered for a fault that a
notification can have. Every other message with "method" is answered. A message without "method" but with
"result" or "error" is a response, and is never answered. Anything else is answered.

A client never answers a `Broken`. If `failed` has an id, that request fails: hand the id to `complete`, and
to `client_failed` while the client waits. A broken request or notification of the upstream names none, since
its id is the upstream's own.

| Reason | Code |
| --- | --- |
| `NotJson` | -32700 |
| `BadParams` ("params" is an array) | -32602 |
| `Unwritable` (writers only) | -32603 |
| every other reason, `ScalarParams` and `EmptyMethod` too | -32600 |

| Fault | Code |
| --- | --- |
| `UnknownMethod` | -32601 |
| `InvalidParams`, `InvalidMeta` | -32602 |
| `UnsupportedVersion` | -32022 |
| `NotInitialized`, `Reinitialized` | -32600 |

## The server side

With a handshake (`serve`):

- `ping` is served in every state.
- `initialize` is served once. With params that do not read it is refused, and the state does not move.
- `tools/list`, `tools/call`, `prompts/list`, `prompts/get`, `resources/list` and `resources/read` are served
  only after `notifications/initialized` came, and only with params that read.
- `notifications/initialized` has a verdict of its own, `Opened`. It comes once.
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

1. `client_start(Idle, id, limits)` gives `Waiting(id)`: the state keeps the id of the initialize request.
2. `client_answer(Waiting, message)` looks at that id. The answer to another request, such as a ping, changes
   nothing. The answer to this one gives `Accepted` if it reads, has a version that this build has and offers
   tools, and else `Closed`. Then disconnect.
3. `client_send(Accepted, Initialized)` gives `Open`.
4. In `Open` the client may send `ping`, `tools/list`, `tools/call`, cancellations and progress.

A client may send `ping` while it waits: the lifecycle text of MCP says that a client should send no request
*other than pings* before the server has answered `initialize`. When the answer is broken or does not come in
time, `client_failed` closes the client if it was the initialize request that failed.

From the upstream the client serves only `ping`. It offers no client features.

An upstream may have no handshake. The client asks `server/discover` first, and `probed` says how to go on: at
2026-07-28 (`Current`), with `initialize` (`Handshake`), or not at all (`Stop`). `called` says of a `tools/call`
whether it is done, may be sent once more with a handshake (`Again`), or must never be sent again (`Lost`). It
says `Again` only if the upstream says that it refused the version, so that no tool runs twice.

## Outstanding requests

- `register` takes an id that `read` would accept, once, while fewer than `max` are outstanding.
- `complete` is true once for a registered id, and removes it.
- `cancel` gives a request up. A late answer to it matches nothing. MCP does not let a client cancel
  `initialize`.
- **Never use an id twice in a session**, not even after its answer or its cancellation. The list knows only
  the outstanding ids, so a late answer to an old request would match a new one. A counter does this.
- Ids are compared by kind and bytes. An integer has one text, but for zero: `-0` is never registered, and in
  an answer it stands for `0`.

## What depends on the version

| Rule | 2025-03-26, 2025-06-18, 2025-11-25 | 2026-07-28 |
| --- | --- | --- |
| opening | `initialize`, then `notifications/initialized` | none: "_meta" in each request |
| methods next to tools, prompts and resources | `initialize`, `ping` | `server/discover` |
| a result without "resultType" | is whole | is not |
| the id of an error, if it is unknown | null | left out |
| a batch | refused | refused |

A server answers 2025-03-26 or 2025-06-18 to `initialize` if that was asked for, and else 2025-06-18. A client
goes on with 2025-11-25, 2025-06-18 and 2025-03-26.

Revision 2025-03-26 allowed batches and later revisions do not. The keep has never served them, so an array is
refused in every version, with the reason `Batch` and -32600.

## Choices where the specifications leave room

- An id is a string, or a number written without fraction and exponent. `1.0` and `1e3` are refused.
  A number is kept as its text, so `-0` and very large integers are accepted and go back as they came.
- The number `1` and the string `"1"` are different ids.
- A request id is never null. The id of an error response may be null or left out.
- "params" is an object. `"params": null` counts as left out, and `"arguments": null` as no arguments. A
  "cursor" that is null counts as left out. An array is refused with -32602, since JSON-RPC allows it and MCP
  does not. A string, a number or a boolean is refused with -32600, since JSON-RPC does not allow it either.
- An empty method name, protocol version, tool name or prompt name is refused.
- "result" is an object. "error" has an integer "code" that fits in 64 bits, and a string "message".
- "method" together with "result" or "error" is refused, even if that member is null.
- A repeated name is refused in any object, at any depth. In a batch it is the batch that is refused.
- A member that is not named here is ignored.
- Of the versions that an upstream lists, the first 32 are looked at.
- A writer writes a message only if `read` accepts the bytes under the same limits. It judges the depth, the
  texts and the size before it prints, and leaves out "params" that is null.

## What it promises

Every function is total: it cannot panic and it ends, for every input. Each returns what its definition
in `specs/` says. Three notes:

- "Nested too deeply" and "not JSON" are not separate functions of the text. `read` equals its definition
  with `TooDeep` read as `NotJson`, and two more clauses say when it is which.
- The byte ranges are proved equal to the value skipper in `specs/Walk.antt`, which is proved to agree with
  the JSON parser.
- A writer's promise is stated on the value that it builds, in `specs/Write.antt`.

Theorems about the definitions, in `lemmas/`:

- `same_members`, `extra_member`: only the six members decide what a message is.
- `written_is_read`: bytes that a writer gives are read, under the same limits, as what the value is.
- `request_written`, `notification_written`, `response_written`, `failure_written`, `unknown_id`: that is the
  message that was asked for, with the same id of the same type, in each version.
- `response_silent`, `notice_silent`, `request_answered`, `two_ids_no_echo`, `response_names_request`: when an
  answer is due, with which id, and which outstanding request fails.
- `body_read`, `upstream_body_read`: the `body` of a message lies in the text and holds exactly the value that
  the parser read for the member it stands for. If the parser found no such member there is no body.
  `tool_arguments_read`, `prompt_arguments_read` and `capabilities_read` say the same of the ranges in the
  typed params. `member_missing` is the statement that a name the parser did not find gets no range.
- `new_serves`, `answered_serves`, `served_fits`: before the server is ready only `initialize` and `ping` are
  served, and nothing is served with params that do not read.
- `request_keeps_unready`, `ready_by_initialized`, `opened_by_initialized`: only `notifications/initialized`
  makes a server ready.
- `handshake_serves`, `alone_serves`, `meta_first`, `version_second`, `method_third`, `marked_keeps_state`: each
  side of the table above serves only what its versions have, in the order given.
- `in-2025-03-26`, `in-2025-06-18`, `in-2025-11-25`, `in-2026-07-28`, `in_every_version`: the rules of each version.
- `idle_sends`, `waiting_sends`, `accepted_sends`: what a client may send before it is open.
- `other_response_waits`, `other_failure_waits`, `other_loss_waits`, `sending_waits`, `ended_by_its_answer`: only
  the answer to the initialize request, or its loss, ends the wait.
- `open_by_sending`, `answer_never_opens`, `accepted_by_answer`: how a client gets to be open.
- `asked_is_answered`, `answer_is_supported`, `accept_only_supported`, `client_has_served`: version negotiation.
- `always_differ`: after any sequence of `register`, `complete` and `cancel` from an empty list, no two ids are
  equal.
- `same_id_equal`, `not_again`, `completed_is_gone`, `others_stay`, `registered_bounded`, `minus_zero_answers_zero`,
  `sent_is_read`: an id matches only itself, is recorded once, is completed once, leaves the others, and no
  more than `max` are outstanding.

The bytes a writer gives are the printed text of the `json` crate. What else is true of them is in that crate.

## Not here

- HTTP and SSE: the headers of a request and whether they agree with its body, the status of an answer, session
  ids, authorization.
- What a server adds to a result at 2026-07-28: "resultType", how long it may be cached, and "_meta" with its
  name and version.
- Sampling, elicitation, tool schemas, and the content of any result. A caller that needs one reads it from
  the byte range.
- Timeouts, and sending a cancellation. `register` and `cancel` only keep the list.
