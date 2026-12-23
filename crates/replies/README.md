# replies

What the gateway says when it refuses, and which header fields go with every answer of an origin.

- `problem`, `status_of`, `name_of`, `message_of`: a refusal of the admin API, with a stable code and the request's id.
  (`crates/kernel/src/error.rs` of the Rust gateway)
- `refusal`: a refusal of a gateway path, in the form that clients of OpenAI, Anthropic or MCP expect.
  (`crates/kernel/src/gateway_error.rs`)
- `secured`, `console_policy`, `frame_source`: the fields that keep a page from being framed, sniffed or sent elsewhere.
  (`crates/kernel/src/headers.rs`)
- `printed`: JSON as bytes, or `None` for a value that isn't UTF-8.

## What it promises

Every function is `#[total]`. These are equal to their definitions in `specs/`:

- `status_of` ([Codes](specs/Codes.antt)) and `problem`, with every member in its order.
- `merged` ([Merging](specs/Merging.antt)), which `secured` is made with: a field that the handler set wins over the usual
  one, whatever the case of its name.
- `printed`: what [json](../json) says.

## Checked

`bazel build //crates/replies:all` with no axioms. `bazel test //crates/replies:replies_test` compares whole answers with
what the Rust gateway's source makes, for each surface and each kind of origin. The conformance suite compares them again.

## Not proved

- The words: the names and messages of codes, the forms of `refusal`, the values of the security fields and which kind of
  origin gets which. They have no contract, since a definition would only repeat the list.
- `is_modern`, which decides the form of a refusal on `/mcp`.
