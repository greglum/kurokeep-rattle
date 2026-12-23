# http1

A proved HTTP/1.1 parser for message heads and chunked bodies (RFC 9110 and RFC 9112). It has no
sockets and no buffers of its own: give it the unread bytes, and it says what they start with.

The specification is in `specs/`, and it is the part to read and trust:

| File | What it defines |
| --- | --- |
| [Rfc9112.antt](specs/Rfc9112.antt) | the grammar of heads, field lines and chunk lines |
| [BodyFraming.antt](specs/BodyFraming.antt) | where a body ends (RFC 9112 Section 6.3) |
| [Target.antt](specs/Target.antt) | Host values and the four forms of a target (Section 3.2) |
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
| `parse_request_head(bytes, limits)` | `form` is the form of the target, and `authority` is the part of the target that names a host |
| `parse_response_head(bytes, kind, limits)` | `framing` is right for a response to this `kind` of request |
| `parse_chunk_header(bytes, limits)` | the size fits a `u64`, and the line is at most `chunk_line_bytes` long |
| `parse_chunk_crlf(bytes)` | complete only on CRLF, and incomplete only below 2 bytes |
| `parse_trailer_section(bytes, limits)` | no field is one that a trailer may not carry |
| `decode_chunk_step(state, bytes, limits)` | see below |
| `range_in_bounds(bytes, range)` | true exactly when `slice_range` may be called |
| `slice_range(bytes, range)` | the bytes of the range. It requires `start <= end <= bytes.len()` |
| `header_name_eq_ignore_ascii_case(a, b)` | equality, with `A` to `Z` equal to `a` to `z` |

### Errors

Callers can map these errors to a status, since each is proved to be given for its own cause and no
other, and to be given whenever a head that is otherwise well formed has that cause:

**Known gaps, being fixed:** the contract for `TooManyHeaders` is weaker than this sentence (its cause
is not tied to the start of the field section), `decode_chunk_step` proves nothing about which error it
gives, and nothing proves that a full buffer with no end of head gives `HeadTooLarge`.

| Error | Cause |
| --- | --- |
| `HeadTooLarge` | no end of the head in the first `head_bytes` bytes |
| `TooManyHeaders` | more than `headers` fields |
| `ConflictingFraming` | Transfer-Encoding and Content-Length together |
| `DuplicateContentLength`, `InvalidContentLength` | two of them, or one that is not a `u64` |
| `InvalidTransferEncoding`, `TransferEncodingInHttp10` | not one `chunked`, or any in HTTP/1.0 |
| `MissingHost`, `DuplicateHost`, `InvalidHost` | the Host rules below |
| `InvalidStatusCode` | a status outside 100 to 599 |
| `ForbiddenTrailer` | a trailer field that is not allowed |
| `ChunkError::LineTooLong` | no end of the chunk line in the first `chunk_line_bytes` bytes |

If a head has several faults, the size comes first, then the number of fields, the framing, the Host
and the target. The other errors say that a line breaks the grammar. Which of them is given is
tested, not proved. `InvalidTarget` is given both for a line that breaks the grammar and for a
target whose form does not go with its method.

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
- **Do not use the connection again** after `UntilClose` or `Tunnel`. After `UntilClose` the body is
  every byte up to the close, and a second response in it is not a response. An early close cannot
  be told from the end of the body. After `Tunnel` the bytes are not HTTP.
- **Say which request a response is for.** `RequestKind` decides if it has a body. A 1xx response is
  followed by another response to the same request, and 101 hands the connection to another
  protocol. `framing` is `NoBody` for both.
- **Use the target's authority** for an absolute-form target, and ignore Host (Section 3.2.2).
- **Print lengths again.** `Content-Length: 010` is accepted and is 10. Forward the number, not the
  bytes, since another parser may read them as octal.
- **Never merge trailers into the headers.** The names refused here are those that are known to
  change framing, routing, credentials or how content is handled. A name that means something to
  your own services is not on the list.

## Where it is stricter or looser than the RFCs

Refused, though the RFCs allow a recipient to accept it:

- an empty line before the request line, a bare LF as a line end, and folded lines
- any version other than HTTP/1.0 and HTTP/1.1, so HTTP/1.2 too
- any Transfer-Encoding but one `chunked`, so `gzip, chunked` too
- Content-Length with Transfer-Encoding, and a repeated Content-Length even if equal (`5, 5` too).
  This also holds for responses that have no body, such as those to HEAD
- in a Host or a target's authority: anything in a name but letters, digits, `-`, `.`, `_` and `~`
  (so percent-escapes are refused), an empty host, an empty port, and a port above 65535
- absolute-form with a scheme other than `http` and `https`, or with userinfo

Accepted, though a sender should not send it:

- a status line with no space after the status code (`HTTP/1.1 200` and then CRLF)
- spaces and tabs between a chunk size and the `;` of its extension. RFC 9110 Section 5.6.3 asks
  recipients to skip them
- any bytes after the `;` in a chunk extension that a field value could hold (HTAB, SP, visible
  ASCII and 0x80 to 0xff). They are not read as names and values, and they are not returned
- an address in brackets made of hex digits, `:` and `.`. Its groups are not counted, so `[:]` passes
- bytes 0x80 to 0xff in field values and reason phrases. They may not be UTF-8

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

## What was checked

- **Proofs.** `bazel build //crates/http1:all` proves every contract and theorem above. No goal is
  left open, and no axiom is used.
- **Break checks.** Each of these changes to the code makes the build fail: `NoBody` for a response
  with no length; ignoring HEAD or CONNECT; `Incomplete` for a chunk line over the limit; taking any
  Host value, or two Hosts in HTTP/1.0; `Incomplete` for an empty trailer section or a full buffer;
  the wrong reason for too many fields or a second Host; leaving out the CRLF after a chunk's data;
  `Authorization` in a trailer; `#`, a cut percent-escape, or `*` without OPTIONS in a target.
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
