# vecrun

A test tool that lets [tools/vectors](../../tools/vectors) run published vectors against the
compiled crates. It is not part of the gateway.

## Protocol

One request per line on standard input, one answer line on standard output. Fields are separated
by single spaces. A byte string is lowercase hex, or `-` when empty, in requests and answers. A
number is decimal and fits in 32 bits. A `<text>` is the text's bytes as hex.

An answer is one of three things:

| Answer | Meaning |
| --- | --- |
| a value | the function's result, or `ok` or `true` for a yes |
| `refused <reason>` | the request was understood, and the input is refused. The reasons are below |
| `protocol-error <reason>` | the line is not a request: `unknown request`, `wrong number of fields`, `bad hex`, `empty field`, `bad number`, `number too large`, `unknown hash`, `unknown server kind`, `unknown purpose`, `unknown rule for wildcards` or `line too long` |

The runner expects some refusals, each with its exact reason. It never expects a `protocol-error`.

`list-ops` answers every request name, each followed by `:r` if a function behind it can refuse an
input and `:-` if not, with spaces between. It comes from the same table that dispatches
([src/requests.rs](src/requests.rs)).

| Request | Value | `refused` |
| --- | --- | --- |
| `sha256 <msg>`, `sha384 <msg>`, `sha512 <msg>` | digest | |
| `hmac-sha256 <key> <msg>`, `hmac-sha384 ...`, `hmac-sha512 ...` | tag | |
| `hmac-verify <key> <msg> <tag>`, `hmac-sha384-verify ...`, `hmac-sha512-verify ...` | `ok`, only for a whole tag | `tag-mismatch` |
| `hkdf-extract <salt> <ikm>`, `hkdf-extract384 ...` | pseudorandom key | |
| `hkdf-expand <prk> <info> <length>`, `hkdf-expand384 ...` | output | `size`: over 255 digests |
| `hkdf-expand-label <secret> <label> <context> <length>`, `hkdf-expand-label384 ...` | output | `label-context-or-size`: the label is not 1 to 249 bytes, the context over 255 or the length over 255 digests. `size-over-16-bits` |
| `pbkdf2 <password> <salt> <iterations> <length>` | key | `iterations-or-size` |
| `ct-equal <a> <b>` | `true` | `unequal` |
| `ct-is-zero <a>` | `true` | `nonzero` |
| `chacha20 <key> <counter> <nonce> <data>` | data xored with the key stream | `data-too-long` |
| `poly1305 <key> <msg>` | tag | |
| `aead-seal <key> <nonce> <aad> <plaintext>` | ciphertext, then tag | `plaintext-too-long` |
| `aead-open <key> <nonce> <aad> <sealed>` | plaintext | `not-authentic` |
| `x25519 <scalar> <u>` | shared secret, which may be all zeros | |
| `aes128-block <key> <block>`, `aes256-block ...` | ciphertext block | |
| `aes-gcm-seal <key> <nonce> <aad> <plaintext>` | ciphertext, then tag. A key of 16 bytes is AES-128, of 32 AES-256 | `input-too-long` |
| `aes-gcm-open <key> <nonce> <aad> <sealed>` | plaintext | `not-authentic` |
| `ed25519-verify <key> <msg> <signature>`, `ed25519-verify-strict ...` | `ok` | `signature` |
| `p256-verify-message <point> <msg> <rs>` | `ok` for r and s, 32 bytes each in a row | `signature` |
| `p256-verify-digest <point> <digest> <rs>` | `ok`, from 32 bytes of digest | `signature` |
| `p256-verify-der <point> <msg> <signature>` | `ok` for a DER ECDSA-Sig-Value, read by `der::two_integers` | `der`, `integer-too-long` (over 32 bytes), `signature` |
| `p256-ecdh <private> <point>` | x of the product | `point` |
| `p256-decode-point <bytes>` | x, then y | `point` |
| `p384-verify-message <point> <msg> <rs>` | `ok` for r and s, 48 bytes each in a row. SHA-384 | `signature` |
| `p384-verify-digest <point> <digest> <rs>` | `ok`. The digest has any length and is passed whole | `signature` |
| `p384-verify-der <point> <msg> <signature>` | as `p256-verify-der`, with SHA-384 | `der`, `integer-too-long` (over 48 bytes), `signature` |
| `p384-ecdh <private> <point>` | x of the product | `point` |
| `p384-decode-point <bytes>` | x, then y | `point` |
| `rsa-pkcs1v15-verify <hash> <n> <e> <msg> <signature>`, `rsa-pss-verify ...` | `ok`. `<hash>` is the word `sha256`, `sha384` or `sha512` | `signature` |
| `der-two-integers <bytes>` | the two numbers, with a space between | `der` |
| `x509-parse <der>` | the fields of the certificate, as one line of `name=value` | `certificate:<Error>` |
| `x509-anchor <der>` | the name, the key and the limits that `parse_anchor` reads, as one line of `name=value` | `anchor:<Error>` |
| `x509-verify <child> <issuer>` | `ok` if the issuer's key signed the child | `child:<Error>`, `issuer:<Error>`, `signature` |
| `x509-host-name <name>` | `true` | `not-a-host-name` |
| `x509-match-dns <der> <name>`, `x509-match-ip <der> <address>` | `true` | `certificate:<Error>`, `no-match` |
| `x509-suffix-rules <suffixes>` | `ok` if they are rules of a public suffix list, or the index of the first that is none, from 0 | |
| `x509-chain <now> <most> <purpose> <wildcards> <suffixes> <lifetime> <work> <signatures> <kind> <name> <count> <leaf> <intermediates> <anchors>` | `ok`. `<purpose>` is `required` or `if-present`, `<wildcards>` is `wildcards` or `no-wildcards`, `<kind>` is `dns` or `ip`. `<suffixes>` are rules of a public suffix list as hex with commas between, or `-` for none. `<lifetime>` is a number of seconds, or `-` for no limit, `<work>` is the limit for name constraints, and `<signatures>` the one for the checks of signatures. `<count>` is the number of intermediates. The rest are certificates | a `ChainError`, `BadSuffixRules`, `leaf:<Error>`, `intermediate:<Error>`, `anchor:<Error>` |
| `base64-encode <bytes>`, `base64url-encode <bytes>` | the text, as hex. The URL-safe one has no padding | |
| `base64-decode <text>`, `base64url-decode <text>` | bytes | `not-base64`, `not-base64url` |
| `hex-encode <bytes>` | the text, as hex | |
| `hex-decode <text>` | bytes | `not-hex` |
| `utf8-validate <bytes>` | `ok` | `not-utf8` |
| `json-parse-print <text>` | the canonical print as hex | `invalid-syntax`, `depth-limit` (over 128), `size-limit` (over 1 MiB) |

`<Error>` is the name of the crate's `Error` variant and a `ChainError` the name of that variant.
The anchors of `x509-chain` are read with `parse_anchor`. One that cannot be read is left out; the `anchor:` answer is given only if
then no anchor signed the chain.

Where a function takes a fixed number of bytes, a field of another length never reaches it.
`vecrun` itself answers `refused` with `key-length`, `nonce-length`, `signature-length`,
`point-length` (`x25519`), `block-length` or `digest-length`. So do `size-over-16-bits` and an AES
key that is not 16 or 32 bytes. These say nothing about the crate.

Lines over 4 MiB are refused after they are read, so this does not bound memory. `pbkdf2` sets no
limit of its own on `iterations` or `length`, so a large one takes long or uses much memory.

## What is checked

This crate has no contracts of its own. The `.rs` files are unconfined code in the Rust dialect, so
a bad index or an overflow there would stop the process. [src/guard.rt](src/guard.rt) checks at run
time the bounds that `chacha20_xor`, the `seal` and `open` of both AEADs, `hkdf_expand`,
`hkdf_expand_label` (both hashes) and `pbkdf2` require, and the build proves those calls meet them.
It uses the `_fits` functions of `kdf` and `within_limits` and `within_open_limits` of `aes_gcm`.
The results come from the proved crates' code.

The time it takes is not constant: it reads and writes secrets as hex text. Use it only with test
data.
