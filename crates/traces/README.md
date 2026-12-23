# traces

The names that a request goes by: its own id, and the trace that it belongs to.

## What it promises

Every function is `#[total]`. These are equal to their definitions in [specs/Lib.antt](specs/Lib.antt):

- `read_parent(value)`: the trace and the sampled flag of a `traceparent` field, version 00 of W3C Trace Context, section
  3.2. Upper case, zeros only, another version or another length give `None`, and then the gateway starts a trace.
- `traceparent(trace, span, is_sampled)` writes such a field.

`request_id(millis, random)` makes a UUID of version 7 (RFC 9562, section 5.7) from a time and random bytes. It has no
contract.

## Checked

`bazel build //crates/traces:all` with no axioms. `bazel test //crates/traces:traces_test` has the examples of RFC 9562,
appendix A.6, and of W3C Trace Context, section 3.2, and handwritten fields that are refused.

## Not proved

- `request_id`, but for the RFC's example.
- That ids are different. The caller gives the random bytes.
