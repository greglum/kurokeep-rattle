# http1

Pure, proved HTTP/1.1 message head and chunked framing parser (RFC 9110 and RFC 9112).

## What it promises

Every public function is total: it terminates on all inputs and cannot panic. The grammar and
framing definitions live in [specs/Rfc9112.antt](specs/Rfc9112.antt) (re-exported by
[specs/Lib.antt](specs/Lib.antt)).

- `range_in_bounds(bytes, range)` returns `true` if and only if
  `range.start <= range.end && range.end <= bytes.len()`. Callers can use it to discharge
  `slice_range`'s precondition.
- `slice_range(bytes, range)` requires `range.start <= range.end && range.end <= bytes.len()` and
  returns the exact byte subslice `[range.start, range.end)`.
- `header_name_eq_ignore_ascii_case(a, b)` returns `true` if and only if `a` and `b` have equal
  length and match byte-for-byte after ASCII lowercase folding (`A`..`Z` -> `a`..`z`).
- `parse_request_head(bytes, limits)` returns:
  - `HeadResult::Complete { method, target, version, headers, head_length, framing }`:
    `head_length <= bytes.len()`, every returned `ByteRange` lies within `[0, head_length)`, and
    `ValidRequestHead` accepts `bytes[..head_length]` under `limits` with those exact slices,
    `version` (`Http10` or `Http11`), OWS-trimmed header values, and unambiguous `framing`
    (`NoBody`, `Length(n)`, or `Chunked`).
  - `HeadResult::Invalid(reason)`: no extension `bytes ++ ext` has any prefix `take n (bytes ++ ext)`
    accepted by `ValidRequestHead` under `limits`.
  - `HeadResult::Incomplete`: `bytes.len() <= limits.head_bytes` and `bytes` contains no
    `CRLF CRLF`.
- `parse_response_head(bytes, limits)` returns `ResponseHeadResult::Complete`, `Invalid(reason)`,
  or `Incomplete` with the symmetric contracts against `ValidResponseHead` (including bodiless
  status codes `1xx`, `204`, and `304` resolving to `Framing::NoBody` after validating headers).
- `parse_chunk_header(bytes)` parses one `chunk-size [chunk-ext] CRLF` line (RFC 9112 Section 7.1):
  - `ChunkResult::Chunk { size, header_length }`: `header_length <= bytes.len()` and
    `ValidChunkHeader` accepts `bytes[..header_length]` with `size` (`u64`, overflow refused).
  - `ChunkResult::Invalid(reason)`: no extension `bytes ++ ext` has a prefix accepted by
    `ValidChunkHeader`.
  - `ChunkResult::Incomplete`: `bytes` contains no `CRLF`.
- `parse_chunk_crlf(bytes)` parses the mandatory `CRLF` after chunk data:
  - `ChunkCrlfResult::Complete`: `bytes.len() >= 2` and `bytes[..2] == b"\r\n"`.
  - `ChunkCrlfResult::Invalid(reason)`: no extension `bytes ++ ext` starts with `CRLF`.
  - `ChunkCrlfResult::Incomplete`: `bytes.len() < 2` and `bytes` contains no `CRLF`.
- `parse_trailer_section(bytes, limits)` parses the trailer field section and final `CRLF` after a
  zero-length last-chunk (RFC 9112 Section 7.1.2):
  - `TrailerResult::Complete { headers, trailer_length }`: `trailer_length <= bytes.len()`, all
    header ranges lie in `[0, trailer_length)`, and `ValidTrailerSection` accepts
    `bytes[..trailer_length]` under `limits`.
  - `TrailerResult::Invalid(reason)`: no extension `bytes ++ ext` has a prefix accepted by
    `ValidTrailerSection` under `limits`.
  - `TrailerResult::Incomplete`: `bytes.len() < limits.head_bytes` and `bytes` contains no
    `CRLF CRLF`.

### Strict framing policy

Per RFC 9112 Section 6.3 item 5 and the smuggling vectors in `vectors/http1/smuggling.json`,
this parser strictly refuses all multiple `Content-Length` headers (even with identical values,
returning `HeadError::DuplicateContentLength`) and comma-separated `Content-Length` lists
(`HeadError::InvalidContentLength`). It also refuses bare `LF`, bare `CR`, `obs-fold`,
whitespace before `:`, non-token or empty header names, control characters in header values or
request-targets, `Content-Length` combined with `Transfer-Encoding`, `Transfer-Encoding` on
HTTP/1.0, any `Transfer-Encoding` value other than a single `chunked` token, missing or duplicate
`Host` on HTTP/1.1, and heads exceeding `limits.head_bytes` or `limits.headers`.

## Theorems for other crates

`lemmas/` is exported under `Rattle.http1.specs.Lemmas`:

- [lemmas/Determinism.antt](lemmas/Determinism.antt):
  - `request_head_deterministic`: if two prefixes of the same byte stream both satisfy
    `ValidRequestHead`, their lengths, methods, targets, versions, header lists, and framings
    are all identical. No input has two accepted readings.
  - `request_head_no_mixed_framing`: an accepted request head never contains both
    `Transfer-Encoding` and `Content-Length`.
  - `response_head_deterministic`: unique length, version, status, reason, headers, and framing
    for any accepted response head.
  - `response_head_no_mixed_framing`: an accepted response head never contains both
    `Transfer-Encoding` and `Content-Length`.
- [lemmas/ChunkDet.antt](lemmas/ChunkDet.antt):
  - `chunk_header_deterministic`: unique header length and chunk size for any accepted chunk line.
  - `trailer_section_deterministic`: unique trailer length and header list for any accepted
    trailer section.

## Checked

- `bazel build //crates/http1:all` exits 0 with no axioms.
- `bazel test //crates/http1:http1_test` passes all 21 cases from `vectors/http1/smuggling.json`,
  all 16 cases from `vectors/http1/chunked.json`, plus additional RFC 9110/9112 request, response,
  limit, incomplete, and bounds-check cases.
- Break checks confirmed `bazel build //crates/http1:http1` fails (exit 1) and opens a contract
  goal for each of the 8 public functions:
  - `range_in_bounds`: `<` instead of `<=` opens `range_in_bounds-returns-goal`.
  - `slice_range`: empty slice `&bytes[range.start..range.start]` opens `slice_range-returns-goal`.
  - `header_name_eq_ignore_ascii_case`: negated comparison opens
    `header_name_eq_ignore_ascii_case-returns-goal`.
  - `parse_request_head`: forcing `Framing::NoBody` breaks
    `parse_request_head-returns-clause-complete` (`TopReq.antt`).
  - `parse_response_head`: forcing `Framing::NoBody` breaks
    `parse_response_head-returns-clause-complete` (`TopResp.antt`).
  - `parse_chunk_header`: forcing `size: 0` opens `parse_chunk_header-returns-clause-chunk-goal`.
  - `parse_chunk_crlf`: returning `Complete` on `Incomplete` opens
    `parse_chunk_crlf-returns-clause-complete-goal`.
  - `parse_trailer_section`: forcing `trailer_length: 0` opens
    `parse_trailer_section-returns-clause-complete-goal`.

## Not proved

- **Timing and early returns.** All parsing and comparison functions branch on input bytes and
  return early at the first invalid byte or incomplete boundary. Do not use
  `header_name_eq_ignore_ascii_case` or any parser here to compare secrets.
- **Canonical round-trip / RFC prose equivalence.** Determinism (every accepted prefix yields a
  unique parse and framing) and extension-refusal (`Invalid` implies no valid extension exists) are
  proved against [specs/Rfc9112.antt](specs/Rfc9112.antt). Strictness with respect to the English
  RFC 9110/9112 prose (and that `specs/Rfc9112.antt` matches every desired wire restriction, such
  as rejecting non-canonical encodings) rests on reading the spec and running the vector test suite.
- **Chunk extension internal syntax.** Chunk extensions after `;` are validated as printable
  field-content bytes (`is_field_byte`: `HTAB`, `SP`, `0x21..=0x7E`, `obs-text`) with no bare CR or
  LF, rather than full RFC 9112 `chunk-ext-name = chunk-ext-val` quoted-string tokenization.
- **IO, sockets, and OOM.** This crate is pure byte parsing with caller-supplied `Limits`; socket
  reads, timeouts, and allocator failure are outside its scope.
