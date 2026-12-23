# vecrun

A test tool that lets [tools/vectors](../../tools/vectors) run published vectors against the
compiled crates. It is not part of the gateway.

## Protocol

One request per line on standard input, one answer line on standard output. Fields are separated
by single spaces. A byte string is lowercase hex, or `-` when empty, in requests and answers.

| Request | Answer |
| --- | --- |
| `sha256 <msg>`, `sha384 <msg>`, `sha512 <msg>` | digest |
| `hmac-sha256 <key> <msg>` | tag, 32 bytes |
| `hmac-verify <key> <msg> <tag>` | `ok` or `bad`. Only a whole tag can be `ok` |
| `hkdf-extract <salt> <ikm>` | pseudorandom key |
| `hkdf-expand <prk> <info> <length>` | output, or `error` if `length` is over 255 * 32 |
| `hkdf-expand-label <secret> <label> <context> <length>` | output, or `error` if the label is not 1 to 249 bytes, the context over 255 or `length` over 255 * 32 |
| `pbkdf2 <password> <salt> <iterations> <length>` | key, or `error` if `iterations` is 0 |
| `ct-equal <a> <b>` | `true` or `false` |
| `ct-is-zero <a>` | `true` or `false` |
| `chacha20 <key> <counter> <nonce> <data>` | data xored with the key stream |
| `poly1305 <key> <msg>` | tag |
| `aead-seal <key> <nonce> <aad> <plaintext>` | ciphertext, then tag |
| `aead-open <key> <nonce> <aad> <sealed>` | plaintext, or `none` |
| `x25519 <scalar> <u>` | shared secret, which may be all zeros |
| `base64-encode <bytes>`, `base64url-encode <bytes>` | the text, as hex. The URL-safe one has no padding |
| `base64-decode <text>`, `base64url-decode <text>` | bytes, or `none` |
| `hex-encode <bytes>` | the text, as hex |
| `hex-decode <text>` | bytes, or `none` |
| `utf8-validate <bytes>` | `ok` or `bad` |
| `json-parse-print <text>` | the canonical print as hex, or `none` |

`<counter>`, `<iterations>` and `<length>` are decimal and fit in 32 bits. A `<text>` is the text's
bytes as hex. A malformed request answers `error <reason>`. Lines over 4 MiB are refused after they
are read, so this does not bound memory. `pbkdf2` sets no limit of its own on `iterations` or
`length`, so a large one takes long or uses much memory.

## What is checked

This crate has no contracts of its own. The `.rs` files are unconfined code in the Rust dialect, so
a bad index or an overflow there would stop the process. [src/guard.rt](src/guard.rt) checks at run
time the bounds that `chacha20_xor`, `seal`, `open`, `hkdf_expand`, `hkdf_expand_label` and `pbkdf2`
require, and the build proves those calls meet them. For HKDF and PBKDF2 it uses the `_fits`
functions of `kdf`. The results come from the proved crates' code.

The time it takes is not constant: it reads and writes secrets as hex text. Use it only with test
data.
