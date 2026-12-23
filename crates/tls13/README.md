# tls13

The parts of a TLS 1.3 client (RFC 8446) that do no input or output: the key schedule, the transcript hash, the
protection of records, and the handshake messages.

It is not a TLS client yet. There is no state machine: nothing here decides which message may come next, or which
keys are in use. It also doesn't look inside certificates or verify signatures.

It offers the suites TLS_AES_128_GCM_SHA256, TLS_AES_256_GCM_SHA384 and TLS_CHACHA20_POLY1305_SHA256, the group
x25519, and the protocol "http/1.1".

## What it promises

Each function returns exactly what its definition in `specs/` says, for every input. The definitions are written
from the RFC, with its section numbers. All functions are total: they cannot panic and they terminate. No public
function has a `requires`. There are no axioms and nothing is left open.

### Key schedule (section 7)

- `early_secret(suite)`, `handshake_secret(early, shared)` and `master_secret(handshake)` are the three steps of
  section 7.1, with a pre-shared key of zeros.
- `client_handshake_traffic_secret`, `server_handshake_traffic_secret`, `client_application_traffic_secret`,
  `server_application_traffic_secret`, `exporter_master_secret` and `resumption_master_secret` take a secret and a
  transcript hash.
- `next_traffic_secret(traffic)` is the step of a key update (section 7.2).
- `traffic_keys(traffic)` gives the key and the IV of one direction (section 7.3).
- `verify_data(traffic, transcript)` is what a Finished message holds (section 4.4.4), and `verify_finished` compares
  it with what came, without a branch on the bytes.
- `suite_of(secret)` is the suite of a secret. A secret knows its suite, so the hash function can't be mixed up. The
  one thing that can be mixed up is a digest of another hash function: it is used as the bytes that it is.

### Transcript hash (section 4.4.1)

`Transcript::new(suite)`, `add(message)` and `current()`. `current` leaves the transcript as it is, so more messages
can be added. `Transcript::after_retry(suite, client_hello)` starts with the `message_hash` that stands for the first
ClientHello after a HelloRetryRequest.

### Records (section 5)

- `protect(keys, sequence, type, content)` makes one record, with its header and without padding. It refuses content of
  more than 2^14 bytes, an empty alert or handshake message, and the sequence number 2^64 - 1.
- `unprotect(keys, sequence, received)` gives the type and the content of one record, or the alert to send:

  | Alert | When |
  | --- | --- |
  | `internal_error` | the sequence number is 2^64 - 1 |
  | `unexpected_message` | the outer type isn't 23; the inner plaintext is all zeros; its type isn't 21, 22 or 23; or it is an empty alert or handshake message |
  | `decode_error` | the version in the header isn't 0x0303, or the length isn't that of the input |
  | `record_overflow` | the length is over 2^14 + 256, or the inner plaintext has more than 2^14 + 1 bytes |
  | `bad_record_mac` | the AEAD refuses |

  An error is only the alert. It comes with nothing of the plaintext.
- `parse_header(header)` reads the 5 bytes of any header, so that a reader knows how much to read next.
  `plaintext_record(type, version, fragment)` makes a record without protection.
- `next_sequence(sequence)` never wraps: it is `None` at the end.
- `usage_limit(keys)` is the number of records that one key should protect at most (section 5.5): 23,726,566 for
  AES-GCM, which is 2^24.5 rounded down, and all sequence numbers for ChaCha20-Poly1305. Nothing here counts the
  records. The caller has to compare.

### Handshake messages (section 4)

- `client_hello(random, session_id, name, key)` is the whole ClientHello. It is `None` if `session_id` has more than
  32 bytes, or if `name` has none or more than 255. `client_offers()` has the numbers of its extensions.
- `finished(verify_data)` and `key_update_message(requested)` are the other messages that a client sends.
- `next_message(input)` takes the first message from the input: `Ok(None)` if some of it is missing, and an error if
  its length is over 2^17. That limit is not in the RFC. It bounds what a caller has to keep.
- `server_hello(offered, session_id, body)` is `Chosen` with the suite and the server's public key, or `Retry` for a
  HelloRetryRequest.
- `encrypted_extensions(offered, body)`, `certificate(offered, body)`, `certificate_verify(body)` and
  `key_update(body)` read the messages of these names. `finished_problem(traffic, transcript, body)` says what is wrong
  with the server's Finished, if anything. `is_ticket(body)` says whether a NewSessionTicket is well formed. Tickets are
  not used.
- `signed_content(transcript)` has the bytes that the signature in CertificateVerify has to be of.
- `found(list, number)` finds an extension, and `extensions_problem` checks a list of them.
- `alert(description)`, `read_alert(content)` and `is_fatal(description)` are for alerts (section 6). Only `close_notify`
  and `user_canceled` are not fatal, whatever level was sent, and an unknown alert is fatal.

## What is refused

Every decoder takes one whole body. If it ends too early, or something follows it, the alert is `decode_error`.

| What | Alert |
| --- | --- |
| A ServerHello for an older version: `legacy_version` isn't 0x0303, or `supported_versions` is missing | `protocol_version` |
| The same with one of the two downgrade sentinels at the end of the random value (section 4.1.3) | `illegal_parameter` |
| `supported_versions` with another version than 0x0304 | `illegal_parameter` |
| Another `legacy_session_id_echo` than the one sent, a compression method, a suite that wasn't offered | `illegal_parameter` |
| No key share in a ServerHello | `missing_extension` |
| A key share for another group than x25519, or a key that hasn't 32 bytes | `illegal_parameter` |
| An extension that the client didn't send (but a cookie may come in a HelloRetryRequest) | `unsupported_extension` |
| An extension that may not be in this message, by the table of section 4.2 | `illegal_parameter` |
| The same extension twice in one list | `illegal_parameter` |
| Another protocol than "http/1.1" in EncryptedExtensions | `illegal_parameter` |
| A Certificate with a request context | `illegal_parameter` |
| A Certificate with no certificate in it | `decode_error` |
| A CertificateVerify with a scheme that wasn't offered for handshakes, such as `rsa_pkcs1_sha256` | `illegal_parameter` |
| A Finished with the wrong length | `decode_error` |
| A Finished with the wrong bytes | `decrypt_error` |
| A KeyUpdate with another value than 0 or 1 | `illegal_parameter` |

Some of these are choices, because the RFC names no alert or leaves it open:

- An extension that comes twice is `illegal_parameter`. The RFC forbids it but names no alert.
- The table of section 4.2 is taken with one more entry, `record_size_limit` (RFC 8449), in EncryptedExtensions. A
  published trace has it there. `client_hello` doesn't send it, so for this client it is refused anyway.
- The sentinels are looked at only if the server chose an older version, as section 4.1.3 says. An older version is
  always refused, so they only change the alert.
- `unprotect` refuses a protected record whose header doesn't have the version 0x0303.

## Theorems for other crates

They can be imported as `Rattle.tls13.specs.Lemmas.NAME`. `-written` says that what was encoded is read back, for any
value whose fields fit. `-sound` says the converse: whatever is accepted is exactly the encoding of the result. So no
other bytes give the same result. The `-sound` theorems ask that the input is a list of numbers below 256, which is
what every `&[u8]` is.

| What | Theorems |
| --- | --- |
| A protected record, for all three suites and any padding | `unprotect-protect`, `unprotect-protected`, `unprotect-sound` in [Records](lemmas/Records.antt) and [Refusals](lemmas/Refusals.antt) |
| If the header is accepted and the sequence number isn't the last: `bad_record_mac` exactly if the AEAD refuses | `unprotect-mac` in [Refusals](lemmas/Refusals.antt) |
| The padding scan: what it finds, and that it finds nothing exactly in a text of zeros | [Padding](lemmas/Padding.antt) |
| The frame of a message | `message-written`, `message-sound` in [Frames](lemmas/Frames.antt) |
| Lists of extensions and of certificate entries | [Exact](lemmas/Exact.antt) |
| The fields of ServerHello, Certificate and CertificateVerify, before they are judged | [Messages](lemmas/Messages.antt) |
| What an accepted ServerHello or HelloRetryRequest must be | `hello-accepted` in [Answers](lemmas/Answers.antt) |
| No list with a repeated extension passes | `duplicate-refused` in [Frames](lemmas/Frames.antt) |
| A downgrade is refused | `downgrade-refused` in [Answers](lemmas/Answers.antt) |
| EncryptedExtensions, NewSessionTicket, KeyUpdate, Finished | [Whole](lemmas/Whole.antt) |
| The contents of `supported_versions`, `key_share` and the protocol name (`-sound` only) | [Contents](lemmas/Contents.antt) |

ClientHello is only encoded here. Its definition is proved to be what the code writes, and there is no decoder to
compare it with. For `parse_header` and `read_alert` there is no theorem like these: that they are strict rests on the
definition and the tests alone. The first hands on the version and the size, whatever the version is. The second
ignores the level.

## Checked

- `bazel build //crates/tls13:all` exits 0 with no axioms.
- `bazel test //crates/tls13:tls13_test` runs 129 tests. Each file in `src/tests/` says where its values come from.
  - RFC 8448, section 3, byte for byte: every secret, key, IV and `verify_data`, every record opened and made again,
    and every message of the server. `vectors/tls13/rfc8448.json` has them.
  - RFC 8448, section 5: the transcript hash and the secrets after a HelloRetryRequest. The messages of the server in
    sections 5 and 7 are read too.
  - Computed values, not published ones: everything for TLS_AES_256_GCM_SHA384 and TLS_CHACHA20_POLY1305_SHA256, since
    RFC 8448 has no trace with them. An independent Python program made them. It gives the values of RFC 8448, section 3,
    and its AEADs agree with 449 published test cases.
  - The ClientHello as a whole is compared with computed bytes too. Those of RFC 8448 offer more groups and other
    extensions, so only single fields can be compared with them.
  - Refusals: every flipped bit of a record, a wrong sequence number, an inner plaintext of zeros, records over the
    limit, an older version with and without the sentinels, wrong suites and groups, extensions that come twice or
    weren't asked for, messages cut off at every length, and bytes that follow. These are handwritten or computed.
- The build refuses broken bodies of every public function. Each changes a value, and each makes a goal of that function
  fail. Among them: another label in a key derivation, a nonce without the sequence number, an inner plaintext that is
  handed on without the scan for the padding, a record one byte over the limit, no look at the downgrade sentinels, and
  an extension that comes twice.

## Not here

- Pre-shared keys, session resumption and 0-RTT. Tickets are read and ignored.
- Client certificates. A CertificateRequest has no decoder.
- What to do after a HelloRetryRequest. It is recognized, and its extensions are handed on as they are. A second
  ClientHello can't be made here, neither for another group nor with a cookie, so a caller has to end the handshake.
- The state machine: the order of messages, a change of keys only between messages, when `change_cipher_spec` may be
  ignored, and one key update for each request.
- Certificates: whether they are valid, for which name, and whether the signature is good.
- Putting together a handshake message from several records, and sending one that is too long for a record.

## Not proved

- **Security.** The theorems say that the code follows the RFC, not that TLS 1.3 or its ciphers are secure.
- **Fresh numbers.** The caller must never use a sequence number twice with the same keys, and has to give a random
  value and a key that are fresh and secret.
- **The shared secret.** `handshake_secret` takes any bytes. Section 7.4.2 asks that a result of x25519 that is all zeros
  ends the handshake, and the caller has to check that.
- **The name.** `client_hello` doesn't check that it is a DNS name.
- **Timing.** This is a property of how the source is written, and no contract covers it. The key schedule has no branch
  on a secret, and Finished is compared with `ct::equal`. These things do depend on what is received:
  - `unprotect` returns early if the header is wrong or the AEAD refuses. The scan for the padding then reads every byte
    and takes the same steps for each, with masks that pass through `std::hint::black_box`. After it, the code branches
    on the content type and on whether there is content. The caller sees both, and the length of the content.
  - The decoders of messages return at the first thing that is wrong.

  No machine code was read and no timing was measured.
- **Wiping.** Secrets, keys and plaintexts are not erased from memory after use.
