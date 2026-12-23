# http1

A proved HTTP/1.1 parser for message heads and chunked bodies (RFC 9110 and RFC 9112). It has no
sockets and no buffers of its own: give it the unread bytes, and it says what they start with.

The specification is in `specs/`, and it is the part to read and trust:

| File | What it defines |
| --- | --- |
| [Rfc9112.antt](specs/Rfc9112.antt) | the grammar of heads and field lines |
| [ChunkGrammar.antt](specs/ChunkGrammar.antt) | the grammar of chunk lines and their extensions |
| [BodyFraming.antt](specs/BodyFraming.antt) | where a body ends (RFC 9112 Section 6.3) |
| [Address.antt](specs/Address.antt) | IPv4 and IPv6 addresses, and ports |
| [Target.antt](specs/Target.antt) | Host values, the four forms of a target, and how the two agree (Section 3.2) |
| [Heads.antt](specs/Heads.antt) | valid heads, and what each error means |
| [Trailers.antt](specs/Trailers.antt) | trailer sections, and the fields they may not carry |
| [ChunkedBody.antt](specs/ChunkedBody.antt) | a whole chunked body, and what is left of one |

## What it promises

Every public function is total: it ends on every input and cannot panic.

The parsers have three answers in common:

- **Complete**: the first bytes of the input are a valid head (or line, or section) with exactly
  these parts, and every range is inside it.
- **Invalid**: no input that starts with these bytes can ever be valid. It is safe to close.
- **Incomplete**: the input is shorter than the limit, and nothing at its start is valid yet. So a
  buffer as large as the limit always gets one of the other two answers.

| Function | What else it promises |
| --- | --- |
| `parse_request_head(bytes, limits)` | `form` is the form of the target, and `authority` is the part of the target that names a host, which the Host field names too. `port` is the port in it, or `None` if it has none |
| `parse_response_head(bytes, kind, limits)` | `framing` is right for a response to this `kind` of request |
| `parse_chunk_header(bytes, limits)` | the size fits a `u64`, the extensions follow their grammar, and the line is at most `chunk_line_bytes` long |
| `parse_chunk_crlf(bytes)` | complete only on CRLF, and incomplete only below 2 bytes |
| `parse_trailer_section(bytes, limits)` | no field is one that a trailer may not carry |
| `decode_chunk_step(state, bytes, limits)` | see below |
| `range_in_bounds(bytes, range)` | true exactly when `slice_range` may be called |
| `slice_range(bytes, range)` | the bytes of the range. It requires `start <= end <= bytes.len()` |
| `header_name_eq_ignore_ascii_case(a, b)` | equality, with `A` to `Z` equal to `a` to `z` |

### Errors

Callers can map these errors to a status, since each is proved to be given only for its own cause:

| Error | Cause |
| --- | --- |
| `HeadTooLarge` | no end of the head in the first `head_bytes` bytes |
| `TooManyHeaders` | right after the start line come more than `headers` valid fields, all in the first `head_bytes` bytes |
| `ConflictingFraming` | Transfer-Encoding and Content-Length together |
| `DuplicateContentLength`, `InvalidContentLength` | two of them, or one that is not a `u64` |
| `InvalidTransferEncoding`, `TransferEncodingInHttp10` | not one `chunked`, or any in HTTP/1.0 |
| `ContentInConnect` | CONNECT with Content-Length or Transfer-Encoding |
| `MissingHost`, `DuplicateHost`, `InvalidHost` | the Host rules below |
| `HostMismatch` | the target names an authority, and there is no Host field or one that names another |
| `InvalidStatusCode` | a status outside 100 to 599 |
| `ForbiddenTrailer` | a trailer field that is not allowed, in a section that is otherwise valid |
| `ChunkError::LineTooLong` | no end of the chunk line in the first `chunk_line_bytes` bytes |

No trailer section fits in fewer than 2 bytes. So if `head_bytes` is 0 or 1, `HeadTooLarge` is given
for every trailer section, even before any input.

These causes are the clauses named `cause`. Two more clauses say when an error has to be given:

- `refused`: if the input starts with a whole head whose lines all follow the grammar, and the head
  has one of these faults, then its error is given. For several faults the order is the size, the
  number of fields, and what the fields mean. In a request that is the framing,
  `ContentInConnect`, the Host, the target (`InvalidTarget`), and `HostMismatch`. In a response it is
  `InvalidStatusCode`, and then the framing.
- `full`: if the input has at least `head_bytes` bytes, and the first `head_bytes` of them are the
  start of a longer head whose lines all follow the grammar, then the error is `HeadTooLarge`. The
  same holds for a trailer section, and for a chunk line with `chunk_line_bytes` and `LineTooLong`.
  A full buffer that is not the start of any such head gets either the size error or a grammar error.

`decode_chunk_step` has all three for `BadChunk(LineTooLong)`, which is only given at a chunk line,
and for each `BadTrailer`, which is only given at the trailers.

The other errors say that a line breaks the grammar. Which of them is given is tested, not
proved. `InvalidTarget` is given both for a line that breaks the grammar and for a target whose form
does not go with its method.

A field line that breaks the grammar also competes with `TooManyHeaders`. Lines are read in order, up
to the one after the last field that is allowed. If one of those breaks the grammar, the error is
never `TooManyHeaders`. That is proved, and that it is a grammar error is tested. If they are all
valid, the error is `TooManyHeaders`, and no later line is looked at. That is proved for a head whose
lines are all valid, and only tested for one with a broken line further on.

### Chunked bodies

Start in `ChunkedState::AtChunkLine` and call `decode_chunk_step` with the unread bytes. After
`Advance`, take the first `body_bytes` bytes as body, drop `consumed` bytes, and go on from `next`.
After `NeedMore`, read more and ask again. `Finished` ends the body.

Each `Advance` is proved right in both directions: what is left is a valid rest of a body exactly
when the whole was, and it decodes to the same bytes. Each one also takes at least one byte.
`BadChunk` and `BadTrailer` mean that no more input can make the body valid.

## What the caller has to do

- **Bound the overhead of a chunked body.** `chunk_line_bytes` limits one line, not all of them. A
  peer can send a line of that length for each byte of data, so count the bytes that are consumed
  but are not body, and give up at a total.
- **Set a read timeout.** Nothing is refused for its content before the blank line that ends the
  head, except a bare CR or LF. Until then a peer can keep the parser waiting.
- **Do not use the connection again** after an error, or after `UntilClose` or `Tunnel`. After
  `UntilClose` the body is every byte up to the close, and a second response in it is not a
  response. An early close cannot be told from the end of the body. After `Tunnel` the bytes are not
  HTTP.
- **Say which request a response is for.** `RequestKind` decides if it has a body. A 1xx response is
  followed by another response to the same request. The exception is 101, which hands the connection
  to another protocol, so its `framing` is `Tunnel`, whatever the request was.
- **Read the port of a Host field yourself** if the target is in origin-form. `port` is only that of
  the target's authority. `None` means that the default port of the scheme applies.
- **Decide what a forbidden trailer means.** For a request, refuse it. For a response from an
  upstream, `BadTrailer(ForbiddenTrailer)` may be treated as "the body is complete, discard the
  trailers, do not reuse the connection". That is safe only because the cause of this error is
  proved: the section is whole and well formed, and only a name in it is refused.
- **Never forward chunk extensions or trailers.** Extensions are checked and then dropped.
- **Print lengths again.** `Content-Length: 010` is accepted and is 10. Forward the number, not the
  bytes, since another parser may read them as octal.
- **Never merge trailers into the headers.** The names refused here are those that are known to
  change framing, routing, credentials or how content is handled. A name that means something to
  your own services is not on the list.

## Where it is stricter or looser than the RFCs

Refused, though the section that is named would allow a recipient to accept it:

- an empty line before the request line, and a bare LF as a line end (RFC 9112 Section 2.2)
- folded lines, even in a response (RFC 9112 Section 5.2)
- whitespace before a colon in a response, where a proxy may remove it (RFC 9112 Section 5.1)
- any HTTP/1.x version other than 1.0 and 1.1 (RFC 9110 Section 2.5)
- any Transfer-Encoding other than exactly `chunked`, so `gzip, chunked` too (RFC 9112 Section 6.1)
- a repeated Content-Length even if the values are equal, and `5, 5` too (RFC 9110 Section 8.6), also
  in responses that have no body, such as those to HEAD
- Content-Length with Transfer-Encoding (RFC 9112 Section 6.1)
- CONNECT with Content-Length, even 0, or Transfer-Encoding (RFC 9110 Section 9.3.6)
- a status outside 100 to 599, which a client may treat as a 5xx (RFC 9110 Section 15)
- trailer fields with the names in [Trailers.antt](specs/Trailers.antt), which a recipient may drop
  instead (RFC 9110 Section 6.5.1)
- absolute-form with a scheme other than `http` and `https` (RFC 9112 Section 3.2.2), or with
  userinfo (RFC 9110 Section 4.2.4)

If a target names an authority (absolute-form, or CONNECT), the Host field has to name the same one,
byte for byte except for the case of ASCII letters. RFC 9112 Section 3.2.2 says to ignore Host and
use the target instead. A request that names two hosts is refused here, so that no two readers of it
can choose differently. So these are refused too:

- `Host: a` with `http://a:80/`. The two name the same server, but default ports are not filled in.
- an HTTP/1.0 request with an absolute-form target and no Host

A Host value, and a target's authority, is a host and perhaps a port:

- A name has one or more letters, digits, `-`, `.`, `_` or `~`. Percent-escapes and the other marks
  are refused (RFC 3986 Section 3.2.2). An IPv4 address is read as a name, so `999.1` passes.
- Brackets hold an IPv6 address in one of the nine forms of RFC 3986 Section 3.2.2, and nothing else:
  eight groups of 1 to 4 hex digits with `:` between them, or at most seven groups around one `::`.
  An IPv4 address may stand for the last two groups. It has four numbers from 0 to 255 with no
  leading zeros. A zone identifier (RFC 6874 Section 2) and the `v` form (RFC 3986 Section 3.2.2)
  are refused.
- A port has 1 to 5 digits, no leading zero unless it is `0`, and is at most 65535. RFC 3986 Section
  3.2.3 allows an empty port and leading zeros.

Accepted, though a sender should not send it:

- a status line with no space after the status code (`HTTP/1.1 200` and then CRLF). RFC 9112 Section
  4 has `HTTP-version SP status-code SP [ reason-phrase ]`, so the second space is required
- spaces and tabs around the `;` and `=` of a chunk extension. RFC 9112 Section 7.1.1 has them as bad
  whitespace, which RFC 9110 Section 5.6.3 asks recipients to accept
- bytes 0x80 to 0xff in field values, reason phrases and quoted extension values. They may not be
  UTF-8

## Theorems for other crates

`lemmas/` is exported as `Rattle.http1.specs.Lemmas`.

- [HeadDet.antt](lemmas/HeadDet.antt): `request_head_deterministic` and
  `response_head_deterministic`: one input starts with at most one valid head, with one reading.
  `request_head_no_mixed_framing` and `response_head_no_mixed_framing`: no valid head has both
  Transfer-Encoding and Content-Length.
- [ChunkDet.antt](lemmas/ChunkDet.antt): `chunk_header_deterministic` and
  `trailer_section_deterministic`: the same for chunk lines and trailer sections.
- [ChunkedDet.antt](lemmas/ChunkedDet.antt): `chunked_body_deterministic`: one input starts with at
  most one chunked body, so its end, its bytes and its trailers are all decided.
- [FieldCount.antt](lemmas/FieldCount.antt): an earlier meaning of `TooManyHeaders` held of every input
  if the limit was 0. The present one never holds of a section with no fields.

## What was checked

- **Proofs.** `bazel build //crates/http1:all` proves every contract and theorem above. No goal is
  left open, and no axiom is used.
- **Break checks.** Each of these changes to the code makes the build fail: `NoBody` for a response
  with no length; ignoring HEAD or CONNECT; `Incomplete` for a chunk line over the limit; taking any
  Host value, or two Hosts in HTTP/1.0; `Incomplete` for an empty trailer section or a full buffer;
  the wrong reason for too many fields or a second Host; leaving out the CRLF after a chunk's data;
  `Authorization` in a trailer; `#`, a cut percent-escape, or `*` without OPTIONS in a target;
  `TooManyHeaders` for a line that is no field; `BareLf` where a step owes `LineTooLong` or
  `ForbiddenTrailer`, or for a full buffer; an unclosed quote in a chunk extension; a Host that differs
  from the target; `[127.0.0.1]`; port `0443`; CONNECT with a length; `NoBody` for 101.
- **Tests.** `bazel test //crates/http1:http1_test` runs every case in `vectors/http1/`, and cases
  at, just below and just above each limit. Each names its vector, an RFC section, or "handwritten".
  No case comes from another parser. The expected results are readings of the RFC text.

## Not proved

- **Timing.** Every function here branches on its input and returns at the first fault. Do not use
  `header_name_eq_ignore_ascii_case`, or anything else here, on secrets.
- **That the specification says what the RFCs say.** That rests on reading `specs/` and on the
  vectors.
- **Which grammar error is given**, as said above.
- **The loop around `decode_chunk_step`.** Each step is proved. That a caller puts the steps
  together as described is up to the caller. The tests have such a loop, and it is only tested.
- **Input, output and memory.** Reads, timeouts and a failed allocation are outside this crate.
