# pgwire

A proved codec for the messages of the PostgreSQL frontend/backend protocol 3.0, on the client's side
(PostgreSQL documentation, "Frontend/Backend Protocol", sections "Message Flow" and "Message Formats"). It
decodes what the server sends, writes what the client sends, and says which message may come next. It opens no
socket: every function takes bytes or states and returns values.

The specification is in `specs/`, and it is the part to read and trust:

| File | What it defines |
| --- | --- |
| [Wire.antt](specs/Wire.antt) | how numbers, strings, values and whole messages are written |
| [Messages.antt](specs/Messages.antt) | the server's messages, how each is written, and which can be written |
| [Framing.antt](specs/Framing.antt) | where a message ends, from its type byte and its length |
| [Decoding.antt](specs/Decoding.antt) | `Decodes`, the contract of the decoder |
| [Frontend.antt](specs/Frontend.antt) | the client's messages, and when one is refused |
| [Startup.antt](specs/Startup.antt), [Queries.antt](specs/Queries.antt) | what may come when, as tables |
| [Values.antt](specs/Values.antt) | values in the text format |

`specs/Reading.antt` is not a promise. It says how the decoder works, and the proof connects it to the others.

## What it promises

Every function is total: it ends on every input and cannot panic.

### Decoding

`decode_backend(input, limits)` looks at the message that `input` starts with. The specification says only how
messages are written, and the contract is stated with that:

| Result | What it means |
| --- | --- |
| `Complete(message, consumed)` | the first `consumed` bytes are the encoding of the message, and every range in it lies in them |
| `Incomplete` | the type is known, the length is at least 4 and within the limit as far as they are there, the message isn't all there, and no valid message stands at the start of the input |
| `Invalid(error)` | the type or the length is refused, or the message is all there and no valid message stands at the start |

Strings, values and SASL data are ranges (`Span { start, end }`) of the input. Nothing is copied.

**`Incomplete` says less than one might expect.** It does not say that the bytes so far can still become a
valid message. A fault inside a body is reported when the whole body is there, not at the faulty byte. So a
ReadyForQuery whose length is 100 is waited for, and then refused. The wait is bounded: while the decoder asks for
more, the input is shorter than five bytes or within the limit for its type (`waits_for_little`).

`read_frame(input, limits)` is the first step alone: it finds the end of the message and never looks at the body.
`field(fields, code)` finds a field of an ErrorResponse, such as `C` for the SQLSTATE code. `kind_of(message)`
gives the tag that the state machines take.

### Encoding

An encoder returns exactly the bytes that the specification says, or an error. It never cuts anything off.

| Function | Message |
| --- | --- |
| `startup(user, database, application)` | StartupMessage with version 196608 and `client_encoding` UTF8 |
| `SSL_REQUEST` | SSLRequest. The server's answer is one byte, `S` or `N`, and not a message |
| `password`, `sasl_initial_response`, `sasl_response` | the three messages with the type `p` |
| `query` | Query |
| `parse`, `bind`, `describe`, `close`, `execute` | the extended query. `None` among the values of `bind` is NULL |
| `SYNC`, `FLUSH`, `TERMINATE` | the messages without a body |

| Error | Cause |
| --- | --- |
| `NulInString` | a zero byte in a string, which would end it early |
| `TooMany` | more than 65535 parameters, types or result formats, or more than 2147483647 rows |
| `FormatCount` | the number of parameter formats is neither 0, nor 1, nor the number of parameters |
| `TooLong` | the length field would be above 2147483647 |

The count of parameters is an Int16, which the documentation calls signed. The server reads it as unsigned, so the
real limit is 65535, and this crate uses that one.

### What comes next

| Function | What it follows |
| --- | --- |
| `startup_step(policy, state, kind)` | from the StartupMessage to the first ReadyForQuery. Start with `Asked` |
| `simple_step(state, kind)` | the answers to a Query. Start with `Sent` |
| `extended_step(requests, state, kind)` | the answers to the listed requests, up to one Sync. Start with `Awaiting(0)` |

Each returns the next state and what to do. A message that doesn't belong leads to a failed state for good.

Under `Policy::RequireSasl`, which is the one to use, a cleartext password, MD5 and no password at all are
refused with `MethodRefused`. `Policy::AllowAny` allows them.

### Values

`int8` and `int4` read decimal numbers and refuse one that doesn't fit. `boolean` reads `t` and `f`. `bytea` reads
the hex format, with lowercase digits as the server writes them.

## Why there is no function to escape a string

Putting a value into the text of a query is how SQL injection happens, and whether an escaped string is safe
depends on settings of the server. So this crate has no such function. Write `$1` in the text, and give the value to
`bind`, which sends it apart from the text.

## How to use it

1. Send `startup`, and set the state to `Asked`.
2. Read until there are at least five bytes, and call `decode_backend` on all bytes that you have.
3. On `Incomplete`, read more, and call it again on the same bytes and the new ones. On `Invalid`, close the
   connection.
4. On `Complete(message, consumed)`, call the step function with `kind_of(&message)` and do what the action says.
   Take what you need out of the ranges, and only then drop the first `consumed` bytes.
5. Go on until the action is `StartupDone` or `Done`. After `QueryFailed` go on reading as well.

On `CheckServer` the caller must check the server's signature, and close the connection if it is wrong. This crate
hands over the SCRAM messages as bytes and checks nothing in them.

`Incomplete` is decided from the header alone, so calling again on a longer input costs little.

If SSL was requested, drop every byte that came before the TLS handshake was done.

## What is refused

| Part | Refused |
| --- | --- |
| Type byte | CopyInResponse, CopyOutResponse, CopyBothResponse, CopyData, CopyDone and FunctionCallResponse, with `Unsupported`, at the first byte. This client never asks for them. Every other byte that no message has, with `UnknownType` |
| Length | below 4. Above `limits`, as soon as the five bytes of the header are there. `DEFAULT_LIMITS` allows 64 MiB for a DataRow and 1 MiB for others |
| Body | bytes that are left over, a string without its zero byte, a negative count, a negative length other than -1, a status other than `I`, `T` and `E` |
| Authentication | Kerberos, GSSAPI, SSPI and unknown methods are decoded as `UnsupportedAuthentication(code, rest)`, and then refused by `startup_step` |
| Start-up | NegotiateProtocolVersion, which a server sends only for a newer version than 3.0 or for unknown options. This crate asks for neither |

A ParameterDescription counts in an Int16 too, and here more than 32767 is read as negative. So a statement with
more parameters can be sent, but not described.

## What was checked

Every goal of every function is proved, without axioms. For each family of functions, wrong versions were built, and
the proof refused them.

That the decoder accepts nothing lax is in its contract: what it accepts is written back as the same bytes.

These theorems follow from the contracts, and are in `lemmas/` for other crates to use:

- `round_trip`: a valid message within the limit is decoded as itself, whatever follows it.
- `encode_injective`: two messages with the same encoding are the same.
- `decodes_same`: the contract leaves one answer for each input.
- `prefix_waits`: any part of a valid message within the limit gives `Incomplete`.
- `waits_for_little`: how much input `Incomplete` can ask for.
- `view_cut`: a range means the same in the first `consumed` bytes and in the whole input.
- `query_same`, `password_same`, `sasl_initial_same`, `sasl_response_same`, `startup_same`, `parse_same`,
  `bind_same`, `about_same` and `execute_same`: two accepted messages of one kind with the same bytes say the same.
- `startup_done_on_ready`, `simple_done_on_ready` and `extended_done_on_ready`: a session or a query is over only on
  a ReadyForQuery.
- `ready_needs_final`: under `RequireSasl`, no session gets ready unless an AuthenticationSASLFinal came.
- `startup_unexpected`, `simple_unexpected` and `extended_unexpected`: a message that the tables don't allow gives the
  failed state. This is so by definition: what counts are the tables.
- `error_waits_for_ready`: after an ErrorResponse in an extended query, only a ReadyForQuery ends it.

The tests are handwritten from the tables of the documentation. The SCRAM messages in them are the example of
RFC 7677 Section 3. No recorded session was at hand, so none was tested.

## What was not checked

- That `specs/` says what a PostgreSQL server does. It was compared with the documentation by hand and by the
  tests. A test against a live server is still to come.
- Anything inside the SCRAM messages, and that the server's signature is right.
- That strings are valid UTF-8. They are bytes.
- The format code of a column, which can be any Int16, and whether a DataRow has as many values as the
  RowDescription has columns. The caller has to compare them.
- That a value fits the type of its column.
- The numbers in RowDescription are the bits as sent. A size of -1 is 65535, and a modifier of -1 is 4294967295.
- `int8` accepts `-0` as 0, which the server never writes.

## Limits on use

- **Memory**: a decoded message keeps a list of its ranges. An ErrorResponse of 1 MiB can have half a million empty
  fields, which take 12 MiB or more. `bind` builds the whole message before it can say `TooLong`.
- **Timing**: the code branches on the bytes and returns at the first fault. The length of a password can be seen
  by someone who measures the time.
- **Target**: x86-64 Linux only, like the rest of the repository.
