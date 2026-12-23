# httplink

HTTP/1.1 messages over a transport that is already connected, for both sides. [http1](../http1) decides everything about
the syntax. This crate moves the bytes, looks at the clock and keeps to the limits.

`Transport` is anything that reads, writes and closes with a time limit for each call. `TcpLink` is one over TCP. A TLS
connection fits behind the same trait. This crate checks no certificate and knows no names.

- A server calls `next_request`, answers with bytes from `head`, takes the body with `read_body`, and ends with `finish`.
- A client calls `ask`, which sends one request and reads one answer.

## What it promises

These functions are `#[total]` and equal to their definitions in `specs/`:

- `time_left`: with the time that went by it makes up what was allowed. If nothing is left, that is a timeout.
- `read_hitch`, `write_failure`, `connect_failure`: what an error of the system means, and which ones only ask for another
  try.
- `start_of`, `collect`: which bytes of the input are the body. For a body in chunks the contract says that the answer
  comes from one step of `http1`, and not from which.
- `keeps_open`: whether the connection stays open after this message.
- `values_of`, `only`, `owned`, `target_range`: the fields and the target of a head that was read.
- `head`: the bytes of a head that is sent, or nothing if a name or a value has a byte in it that would start a new line
  or that a field can't have.

## Limits

One time limit is for a whole call, on a clock that isn't set. `next_request` has two: one for the wait, and one for the
head once its first byte is here. The caller gives the size limits of heads, chunk lines and bodies. A length of time of
zero is refused, since for a socket it would mean to wait forever.

## Checked

`bazel build //crates/httplink:all` with no axioms. `bazel test //crates/httplink:httplink_test` runs handwritten cases of
the total functions. The conformance suite runs the rest, through [kurokeep](../kurokeep) and [oidc](../oidc).

## Not proved

- `next_request`, `read_body`, `finish`, `ask` and `TcpLink`. They can't panic, and no contract says what they do.
- Trailers of a body in chunks are read and dropped. `100 Continue` is never sent.
- Memory: a head may take as much as the caller's limit for each connection.
