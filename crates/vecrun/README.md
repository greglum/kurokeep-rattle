# vecrun

A test tool that lets [tools/vectors](../../tools/vectors) run published vectors against the
compiled crates. It is not part of the gateway.

## Protocol

One request per line on standard input, one answer line on standard output. Fields are separated
by single spaces. A byte string is lowercase hex, or `-` when empty, in requests and answers.

| Request | Answer |
| --- | --- |
| `sha256 <msg>` | digest |
| `chacha20 <key> <counter> <nonce> <data>` | data xored with the key stream |
| `poly1305 <key> <msg>` | tag |
| `aead-seal <key> <nonce> <aad> <plaintext>` | ciphertext, then tag |
| `aead-open <key> <nonce> <aad> <sealed>` | plaintext, or `none` |
| `x25519 <scalar> <u>` | shared secret, which may be all zeros |
| `base64-encode <bytes>` | the text, as hex |
| `base64-decode <text>` | bytes, or `none` |
| `hex-encode <bytes>` | the text, as hex |
| `hex-decode <text>` | bytes, or `none` |
| `utf8-validate <bytes>` | `ok` or `bad` |
| `json-parse-print <text>` | the canonical print as hex, or `none` |

`<counter>` is decimal. A `<text>` is the text's bytes as hex. A malformed request answers
`error <reason>`. Lines over 4 MiB are refused after they are read, so this does not bound memory.

## What is checked

Nothing about this crate is proved beyond what the build checks on every crate. It has no
contracts: `src/main.rs` and `src/requests.rs` are unconfined code in the Rust dialect, so a bad
index or an overflow there would stop the process. `src/guard.rt` checks at run time the length
bounds that `chacha20_xor`, `seal` and `open` require, and the build proves those calls meet them.
The results come from the proved crates' code.

The time it takes is not constant: it reads and writes secrets as hex text. Use it only with test
data.
