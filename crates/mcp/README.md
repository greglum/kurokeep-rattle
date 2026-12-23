# mcp

Frames JSON-RPC 2.0 messages the way the Model Context Protocol (MCP) uses them: it reads and writes
messages, keeps their ids apart, gives error codes, names methods, runs the lifecycle of both sides and
tracks the requests that are outstanding. The keep serves MCP to clients, and calls MCP servers upstream.

It follows the JSON-RPC 2.0 specification and MCP revisions 2025-03-26 and 2025-06-18 ("Base protocol",
"Lifecycle" and the tools methods). It does no IO. It depends on `json`, and on
`utf8` for the lemmas about the byte ranges.

## Functions

| Function | Answer |
| --- | --- |
| `read(text, limits)` | the `Message`, or a `Rejection` that says why and how to answer |
| `classify(value, limits)` | the `Kind` of one decoded JSON value, or a `Reason` |
| `initialize_reply(text, limits)` | what an upstream says in its result of `initialize` |
| `encode_request`, `encode_notification`, `encode_response`, `encode_failure` | the bytes of a message, or a `Reason` |
| `code(reason)`, `echoes_id(reason)`, `fault_code(fault)` | the error code, and whether the id goes back |
| `route(name)` | the `Method`, or `Unknown` |
| `serve(state, message)` | the server's next state and what to do |
| `client_send`, `client_answer`, `client_receive` | the client's side of the lifecycle |
| `server_version`, `client_version`, `version_text` | version negotiation |
| `register(ids, id, max)`, `complete(ids, id)` | the outstanding requests |

A `Message` has its `kind` (request, notification, response, error response), the byte range of "params",
"result" or the error's "data" in the text, and the typed params of `initialize` and `tools/call`. The
arguments of a tool and its result stay in the text: take the range and hand it on.

## Limits

The caller passes `Limits`. `DEFAULT_LIMITS` is 1 MiB for a message, 64 levels of arrays and objects, and
128 bytes for an id and for a method name. `DEFAULT_MAX_OUTSTANDING` is 64. What is over a limit is refused
with `TooLarge`, `TooDeep`, `IdTooLong` or `MethodTooLong`. See the `json` crate before raising the depth.

## How to answer a refusal

`read` returns a `Rejection` with `reason`, `id` and `reply`.

- `reply` is false for a message that must not be answered: a response, or a notification with a long
  method name or bad "params". For a response, `id` says which outstanding request failed.
- Else answer with `encode_failure(id, code(reason), ...)`. `id` is `None` when it could not be read, or
  when the reason does not let it be trusted, and is then written as null.

| Reason | Code |
| --- | --- |
| `NotJson` | -32700 |
| `BadParams` | -32602 |
| `Unwritable` (writers only) | -32603 |
| every other reason | -32600 |

For the lifecycle: `UnknownMethod` is -32601, `InvalidParams` is -32602, and `NotInitialized` and
`Reinitialized` are -32600.

## The lifecycle

Server side (`serve`):

- `ping` is served in every state.
- `initialize` is served once. With params that do not read it is refused, and the state does not move.
- `tools/list` and `tools/call` are served only after `notifications/initialized` came.
- A notification is never answered. Before the server is ready none is acted on.
- A response changes no state. Match its id with `complete`.

Client side:

1. `client_send(Idle, Initialize)` gives `Waiting`.
2. `client_answer(Waiting, version)` gives `Accepted` if this build has the version, and else `Closed`.
3. `client_send(Accepted, Initialized)` gives `Open`.
4. In `Open` the client may send `ping`, `tools/list`, `tools/call`, cancellations and progress.

From the upstream the client serves only `ping`. It offers no client features.

A server answers the version that was asked for if it has it, and else 2025-06-18. A client goes on only
with a version that it has.

## Choices where the specifications leave room

- An id is a string, or a number written without fraction and exponent. `1.0` and `1e3` are refused.
  A number is kept as its text, so `-0` and very large integers are accepted and go back as they came.
- The number `1` and the string `"1"` are different ids.
- A request id is never null. An error response may have a null id.
- "params" is an object if it is there, as MCP has it. The arrays that JSON-RPC allows are refused.
- "result" is an object. "error" has an integer "code" that fits in 64 bits, and a string "message".
- "method" together with "result" or "error" is refused, even if that member is null.
- A repeated name is refused in any object, at any depth.
- A member other than "jsonrpc", "id", "method", "params", "result" and "error" is ignored.
- **A batch is refused**, with its own reason. Revision 2025-06-18 removed batches. Revision 2025-03-26
  allowed them, and this crate still accepts that version name, so a 2025-03-26 peer that sends a batch is
  answered with -32600.
- A writer writes a message only if `read` accepts the bytes under the same limits.

## What it promises

Every function is total: it cannot panic and it ends, for every input. Each returns what its definition
in `specs/` says. Three notes:

- "Nested too deeply" and "not JSON" are not separate functions of the text. `read` equals its definition
  with `TooDeep` read as `NotJson`, and two more clauses say when it is which.
- The byte ranges are proved equal to the value skipper in `specs/Walk.antt`. The skipper is proved to
  agree with the JSON parser: in a text that parses as an object, the range found for a member starts with
  no white space, and the parser reads exactly that member's value from it (`member_read`, and
  `inside_read` for a member of a member). No single theorem joins `read` to these two, and none says
  that a name the parser did not find gets no range.
- A writer's promise is stated on the value that it builds, in `specs/Write.antt`.

Theorems about the definitions, in `lemmas/`:

- `same_members`, `extra_member`: only the six members decide what a message is.
- `written_is_read`: bytes that a writer gives are read, under the same limits, as what the value is.
- `request_written`, `notification_written`, `response_written`, `failure_written`: that is the message
  that was asked for, with the same id of the same type.
- `new_serves`, `answered_serves`: before the server is ready only `initialize` and `ping` are served.
- `request_keeps_unready`, `ready_by_initialized`: only `notifications/initialized` makes a server ready.
- `idle_sends`, `waiting_sends`, `accepted_sends`: what a client may send before it is open.
- `open_by_sending`, `answer_never_opens`, `accepted_by_answer`: how a client gets to be open.
- `asked_is_answered`, `answer_is_supported`, `accept_only_supported`: version negotiation.
- `same_id_equal`, `not_again`, `completed_is_gone`, `others_stay`, `registered_bounded`: an id matches
  only itself, is recorded once, is completed once, leaves the others, and no more than `max` are
  outstanding.
- `value_ends`, `member_read`, `inside_read`: the byte ranges hold the values that the JSON parser read.

The bytes a writer gives are the printed text of the `json` crate. What else is true of them is in that crate.

## Not here

HTTP and SSE transport, session ids, authorization, resources, prompts, sampling, elicitation, tool
schemas, cursors and the content of tool results. A caller that needs one reads it from the byte range.
`register` records the ids; timeouts and sending a cancellation belong to the caller.
