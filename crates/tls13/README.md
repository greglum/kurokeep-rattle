# tls13

The parts of a TLS 1.3 client (RFC 8446) that do no input or output: the key schedule, the transcript hash, the
protection of records, and the handshake messages.

It is not a TLS client yet. There is no state machine: nothing here decides which message may come next, or which
keys are in use. It also doesn't look inside certificates or verify signatures.

It offers the suites TLS_AES_128_GCM_SHA256, TLS_AES_256_GCM_SHA384 and TLS_CHACHA20_POLY1305_SHA256, the groups
x25519 and secp256r1, and the application protocols that the caller names (ALPN). The arithmetic of the two groups is not here: the caller gives public
keys and the shared secret as bytes.

## What it promises

Each function returns exactly what its definition in `specs/` says, for every input. The definitions are written
from the RFC, with its section numbers. All functions are total: they cannot panic and they terminate. No public
function has a `requires`. There are no axioms and nothing is left open.

### Key schedule (section 7)

- `early_secret(suite)`, `handshake_secret(early, shared)` and `master_secret(handshake)` are the three steps of
  section 7.1, with a pre-shared key of zeros.
- `client_handshake_traffic_secret`, `server_handshake_traffic_secret`, `client_application_traffic_secret`,
  `server_application_traffic_secret`, `exporter_master_secret` and `resumption_master_secret` take a secret and a
  transcript hash. They are `None` if the hash is of another hash function than the secret's.
- `next_traffic_secret(traffic)` is the step of a key update (section 7.2).
- `traffic_keys(traffic)` gives the key and the IV of one direction (section 7.3).
- `verify_data(traffic, transcript)` is what a Finished message holds (section 4.4.4), and `verify_finished` compares
  it with what came, without a branch on the bytes. For a digest of another hash function they are `None` and `false`.
- `suite_of(secret)` is the suite of a secret. A secret knows its suite, so the hash function can't be mixed up.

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
  | `decode_error` | the length in the header isn't that of the input |
  | `record_overflow` | the length is over 2^14 + 256, or the inner plaintext has more than 2^14 + 1 bytes |
  | `bad_record_mac` | the AEAD refuses |

  An error is only the alert. It comes with nothing of the plaintext. The version in the header is ignored. All 5 bytes of
  the header are the additional data, so a record whose version was changed on its way is `bad_record_mac`.
- `parse_header(header)` reads the 5 bytes of any header, so that a reader knows how much to read next.
- `plaintext_record(type, version, fragment)` makes a record without protection. Its type is a `PlainType`, which has no
  application data: that is never sent without protection (section 5.1). It is `None` if the version is neither 0x0301
  (for the first ClientHello) nor 0x0303, or if the fragment is empty or has more than 2^14 bytes.
- `next_sequence(sequence)` never wraps: it is `None` at the end.
- `usage_limit(keys)` is the number of records that one key should protect at most (section 5.5): 23,726,566 for
  AES-GCM, which is 2^24.5 rounded down, and all sequence numbers for ChaCha20-Poly1305. Nothing here counts the
  records. The caller has to compare.

### Handshake messages (section 4)

- `client_hello(fields)` is the whole ClientHello. `ClientFields` has the random value, the `session_id`, the `name` of the
  server, the `protocols` to offer, the best one first, and one public key, a `KeyShare`: 32 bytes for x25519, or the 65 bytes of
  an uncompressed point for secp256r1. The message offers both groups, with a key only for the one of `fields.share`. Use x25519
  there unless there is a reason not to. Without a `name`, for a server that is known by an IP address, there is no server_name
  (RFC 6066, section 3). Without `protocols` there is no application_layer_protocol_negotiation. It is `None` if `session_id` has
  more than 32 bytes, if `name` or one of the protocols has none or more than 255, or if the extensions would have more than
  2^16 - 1 bytes. `client_offers(fields)` has the numbers of its extensions and `client_groups()` its groups.
- `server_hello(offered, body)` is `Chosen` with the suite and the server's public key, or `Retry` with a `RetryRequest`:
  the suite, the group if one was asked for, and the cookie if one was sent. `Offered` says what the ClientHello had: the
  numbers of its extensions, its `session_id`, its groups, and the groups that it had a key for.
- `second_client_hello(first, retry, share)` is the ClientHello that answers a HelloRetryRequest (section 4.1.2). It is made
  from the same fields as the first one. If a group was asked for, `share` has to be a key for it, and replaces the first
  one. If none was, `share` has to be `None`. A cookie is added at the end. Nothing else changes. It is `None` if the
  request asks for neither a group nor a cookie, which `server_hello` never returns, if `share` doesn't fit, or if the cookie is so long that the extensions have more than 2^16 - 1 bytes. `offers_after_retry(fields, retry)`
  has the numbers of its extensions.
- `server_hello_after_retry(offered, retry, body)` reads the ServerHello after that. Its suite and its group have to be
  those of the HelloRetryRequest.
- `finished(verify_data)` and `key_update_message(requested)` are the other messages that a client sends.
- `next_message(input)` takes the first message from the input: `Ok(None)` if some of it is missing, and an error if
  its length is over 2^17. That limit is not in the RFC. It bounds what a caller has to keep.
- `encrypted_extensions(offered, protocols, body)`, `certificate(offered, body)`, `certificate_verify(body)` and
  `key_update(body)` read the messages of these names. `ServerSettings::protocol` is the protocol that the server chose, one of
  `protocols`, or `None` if it said nothing. `finished_problem(traffic, transcript, body)` says what is wrong
  with the server's Finished, if anything, and `ticket_problem(body)` the same for a NewSessionTicket. Tickets are not
  used.
- `certificate_request_problem(body)` says what is wrong with a CertificateRequest that comes in the handshake (section 4.3.2),
  if anything. `empty_certificate()` is the answer of a client that has no certificate (section 4.4.2): 8 bytes.
- `signed_content(transcript)` has the bytes that the signature in CertificateVerify has to be of.
- `found(list, number)` finds an extension, and `extensions_problem` checks a list of them.
- `alert(description)`, `read_alert(content)` and `is_fatal(description)` are for alerts (section 6). `AlertDescription` has
  every alert that a client can send, also those that the caller decides on, such as `unknown_ca` and
  `certificate_expired`. `alert` gives the level 1 to `close_notify` and `user_canceled`, and 2 to all others. When reading,
  only these two are not fatal, and an unknown alert is fatal. The level decides nothing about an error: section 6 says that "the
  "level" field can safely be ignored". The two closing alerts mean the same with the levels 1 and 2. With any other level they
  are refused with `illegal_parameter`, because that isn't an `AlertLevel`.

## What the caller must do

- **Check the shared secret of x25519.** If it is all zeros, end the handshake (section 7.4.2). `x25519::shared_secret`
  checks that and is `None` then. `handshake_secret` takes any bytes and doesn't look.
- **Check the server's point for secp256r1.** `KeyShare::Secp256r1` from `server_hello` is 65 bytes, and the first one is 4.
  Nobody has looked at the others. Section 4.2.8.2 asks that the point is on the curve and not at infinity. `p256::ecdh` does
  that and is `None` if it isn't so. Its result is the shared secret for `handshake_secret`: the x coordinate, 32 bytes
  (section 7.4.2). This crate depends on neither of the two.
- **In both cases** `illegal_parameter` is a fitting alert. The RFC names none there.
- **Make fresh keys.** Each public key needs its own private key (section 4.2.8), used for one connection only.
- **Follow a HelloRetryRequest.** Start the transcript again with `Transcript::after_retry`, using the suite of the request,
  and add the request itself and the second ClientHello. Give `second_client_hello` the same fields as the first time.
  Section 5.1 and appendix D.4 say which records go before the second ClientHello.
- **Verify the certificates and the signature**, and choose the alert if that fails.
- **Keep the order of the messages.** The functions read one message each and don't know what came before.

## What is refused

Every decoder takes one whole body. If it ends too early, or something follows it, the alert is `decode_error`.

| What | Alert |
| --- | --- |
| A ServerHello without `supported_versions`, which is one for TLS 1.2 or less. It may end after the compression method | `protocol_version` |
| The same with one of the two downgrade sentinels at the end of the random value (section 4.1.3) | `illegal_parameter` |
| `supported_versions` is there and `legacy_version` is 0x0300 (appendix D.5) | `protocol_version` |
| `supported_versions` with another version than 0x0304 | `illegal_parameter` |
| `supported_versions` that isn't 2 bytes | `decode_error` |
| Another `legacy_session_id_echo` than the one sent, a compression method, a suite that wasn't offered | `illegal_parameter` |
| No key share in a ServerHello | `missing_extension` |
| A key share for a group that no key was sent for, a key of the wrong length for its group, or one for secp256r1 that doesn't start with the byte 4 | `illegal_parameter` |
| A HelloRetryRequest that has neither a cookie nor a key share | `illegal_parameter` |
| A HelloRetryRequest for a group that wasn't offered, or that a key was sent for already | `illegal_parameter` |
| A HelloRetryRequest whose cookie is empty or has something after it, or whose key share isn't 2 bytes | `decode_error` |
| A second HelloRetryRequest | `unexpected_message` |
| After a HelloRetryRequest: another suite, or a key for another group than the one asked for | `illegal_parameter` |
| An extension that the client didn't send (but a cookie may come in a HelloRetryRequest) | `unsupported_extension` |
| An extension that may not be in this message, by the table of section 4.2 | `illegal_parameter` |
| The same extension twice in one list | `illegal_parameter` |
| A protocol in EncryptedExtensions that wasn't offered | `illegal_parameter` |
| An answer about the protocol that doesn't have exactly one name of 1 to 255 bytes | `decode_error` |
| An alert that isn't 2 bytes | `decode_error` |
| close_notify or user_canceled with a level that is neither 1 nor 2 | `illegal_parameter` |
| In EncryptedExtensions: `server_name` or `early_data` that isn't empty, or `supported_groups` that isn't a list of at least one group | `decode_error` |
| A Certificate or a CertificateRequest with a request context | `illegal_parameter` |
| A CertificateRequest without `signature_algorithms` | `missing_extension` |
| A CertificateRequest whose `signature_algorithms` or `signature_algorithms_cert` isn't a list of at least one scheme, or whose `certificate_authorities` isn't a list of at least one name, each with at least one byte | `decode_error` |
| A Certificate with no certificate in it | `decode_error` |
| A CertificateVerify with a scheme that wasn't offered for handshakes, such as `rsa_pkcs1_sha256` | `illegal_parameter` |
| A Finished with the wrong length | `decode_error` |
| A Finished with the wrong bytes | `decrypt_error` |
| `finished_problem` with a digest of another hash function than the secret's, which is a mistake of the caller | `internal_error` |
| A NewSessionTicket with an extension of RFC 8446 other than `early_data` | `illegal_parameter` |
| A NewSessionTicket with `early_data` that isn't 4 bytes, or with more than 2^16 - 2 bytes of extensions | `decode_error` |
| A message of more than 2^17 bytes | `internal_error` |
| A KeyUpdate with another value than 0 or 1 | `illegal_parameter` |

Some of these are choices, because the RFC names no alert or leaves it open:

- An extension that comes twice is `illegal_parameter`. The RFC forbids it but names no alert.
- A protocol that wasn't offered is `illegal_parameter`. RFC 7301 names no alert for a client.
- An error alert with a level that isn't in the enum is still that error, and ends the connection.
- The table of section 4.2 is taken with one more entry, `record_size_limit` (RFC 8449). It is recognized in
  EncryptedExtensions only, because a published trace has it there. `client_hello` doesn't send it, so for this client it is
  refused anyway. If a caller says that it was offered, its data is handed on and not checked. In a NewSessionTicket it counts
  as unknown and is ignored.
- In EncryptedExtensions the data of four extensions is checked: `server_name` and `early_data` are empty, `supported_groups`
  is a list, and `application_layer_protocol_negotiation` has one of the protocols that were offered. The data of any other extension that a caller
  says was offered is handed on in `ServerSettings` and not checked. `client_hello` offers no other one that may be there.
- A ServerHello with the version 0x0300, a downgrade sentinel and no `supported_versions` is `illegal_parameter`. Section 4.1.3
  asks for that alert, and appendix D.5 for `protocol_version`. The sentinel is looked at first.
- The context of a CertificateRequest "SHALL be zero length" in the handshake, and no alert is named for another one. So it is
  refused, and not repeated in the answer.
- In a CertificateRequest the data of `status_request`, `signed_certificate_timestamp` and `oid_filters` is not checked, and the
  names in `certificate_authorities` are only counted out and not read: they would help to choose a certificate, and there is
  none to choose. The numbers of the schemes aren't looked at either. Extensions that aren't in the table of section 4.2 are
  ignored, as section 4.3.2 asks.
- A NewSessionTicket with a lifetime over 604800 seconds is not refused, though section 4.6.1 says that a server must not send
  one. Tickets are never stored here, so the lifetime is never used.
- `supported_versions` is looked at before anything else in a ServerHello (section 4.2.1). Without it, only the random value
  decides between the two alerts, whatever else is wrong with the fields. With it, the sentinels are not looked at: a
  ServerHello for TLS 1.3 whose random value happens to end like that is accepted.
- With `supported_versions`, `legacy_version` is ignored, as section 4.2.1 says, but for 0x0300. So 0x0301, 0x0302 or any
  other value is accepted, though section 4.1.3 says that a server must send 0x0303.
- An extension that comes twice is found before the selected version is looked at.
- What can't be read is `decode_error` (section 6.2), so a version or a group that isn't 2 bytes is that. A version or a
  group of 2 bytes that isn't right is `illegal_parameter`.
- The limit of 2^17 bytes for a message is one of this client. The RFC allows longer ones, so the server did nothing wrong
  and an alert that blames it, like `decode_error` or `illegal_parameter`, would mislead. Section 6.2 has `internal_error`
  for what is "unrelated to the peer or the correctness of the protocol".
- `unprotect` ignores the version in the header of a protected record. Section 5.1 says that of the field, for records without
  protection. Section 5.2 says that it is always 0x0303 and redundant, and names no alert for another value.

## Theorems for other crates

They can be imported as `Rattle.tls13.specs.Lemmas.NAME`. `-written` says that what was encoded is read back, for any
value whose fields fit. `-sound` says the converse: whatever is accepted is exactly the encoding of the result. So no
other bytes give the same result. The `-sound` theorems ask that the input is a list of numbers below 256, which is
what every `&[u8]` is.

| What | Theorems |
| --- | --- |
| A protected record, for all three suites, any padding and any version in the header | `unprotect-protect`, `unprotect-protected`, `unprotect-any_version`, `unprotect-sound` in [Records](lemmas/Records.antt) and [Refusals](lemmas/Refusals.antt) |
| If the header is accepted and the sequence number isn't the last: `bad_record_mac` exactly if the AEAD refuses | `unprotect-mac` in [Refusals](lemmas/Refusals.antt) |
| The padding scan: what it finds, and that it finds nothing exactly in a text of zeros | [Padding](lemmas/Padding.antt) |
| The frame of a message | `message-written`, `message-sound` in [Frames](lemmas/Frames.antt) |
| Lists of extensions and of certificate entries | [Exact](lemmas/Exact.antt) |
| The fields of ServerHello and HelloRetryRequest, before they are judged, with a list of extensions or without one | `hello-written`, `hello-sound` in [Hello](lemmas/Hello.antt) |
| What an accepted ServerHello or HelloRetryRequest must be: its bytes, the version 0x0304, its extensions and suite, and the key share, group and cookie | `hello-accepted` in [Answers](lemmas/Answers.antt) |
| The same for the ServerHello after a HelloRetryRequest, with the same suite and group | `hello-accepted-after_retry`, `group-kept` in [Answers](lemmas/Answers.antt) |
| What an accepted ServerHello repeats, also for a body that isn't known to consist of bytes: the session id, only extensions that were offered, a group that a key share was sent for, and after a HelloRetryRequest its suite and group | `hello-echoes`, `hello-echoes-after_retry`, `group-sent`, `group-asked` in [Answers](lemmas/Answers.antt) |
| A ServerHello without `supported_versions` is refused, also one that has no extensions at all, and which alert it is | `older-refused`, `older-refused-after_retry`, `downgrade-refused`, `downgrade-refused-after_retry`, `extensionless-refused` in [Downgrade](lemmas/Downgrade.antt) |
| The version 0x0300 is refused, also after a HelloRetryRequest | `ssl3-refused`, `ssl3-refused-after_retry` in [Downgrade](lemmas/Downgrade.antt) |
| `supported_versions` with 2 bytes that aren't 0x0304 is `illegal_parameter`, and with another length `decode_error`. This is for a `legacy_version` that isn't 0x0300 and a list without a repeated extension, and holds after a HelloRetryRequest too | `version-refused`, `version-unreadable`, and both with `-after_retry`, in [Downgrade](lemmas/Downgrade.antt) |
| If `supported_versions` is there, `hello_problem` finds the same thing wrong for every `legacy_version` but 0x0300 and for every random value. This is about that one step. The random value still decides whether the message is a HelloRetryRequest | `legacy-ignored` in [Downgrade](lemmas/Downgrade.antt) |
| No list with a repeated extension passes | `duplicate-refused` in [Frames](lemmas/Frames.antt) |
| The contents of single extensions (`-sound` only) | [Contents](lemmas/Contents.antt) |
| What an accepted EncryptedExtensions must be, with the protocol. And KeyUpdate | `encrypted-accepted`, `key_update-written`, `key_update-sound` in [Whole](lemmas/Whole.antt) |
| The protocol that `encrypted_extensions` returns is one of those that were offered, and that means that it is in the list | `protocol-offered`, `offered-listed` in [Whole](lemmas/Whole.antt) |
| What an accepted Certificate must be: no context, at least one entry, and only extensions that may be there. And CertificateVerify, with its scheme | `certificate-accepted`, `certificate_verify-accepted` in [Certificates](lemmas/Certificates.antt) |
| The fields of Certificate and CertificateVerify, before they are judged | [Messages](lemmas/Messages.antt) |
| What an accepted CertificateRequest must be: no context, no extension twice, `signature_algorithms`, and only extensions that may be there. One without `signature_algorithms` is never accepted | `request-accepted`, `request-needs_schemes` in [Requests](lemmas/Requests.antt) |
| The fields of a CertificateRequest, before they are judged, and the bytes of the empty Certificate | `request-written`, `request-sound`, `empty_certificate-is` in [Requests](lemmas/Requests.antt) |
| When a Finished is accepted, and exactly when it is `decode_error` or `decrypt_error` | `finished-accepted`, `finished-decode_error`, `finished-decrypt_error` in [Finished](lemmas/Finished.antt) |
| NewSessionTicket | `ticket-written`, `ticket-sound`, `ticket-accepted` in [Tickets](lemmas/Tickets.antt) |
| What `client_hello` writes, if the fields fit and the names of the protocols have at most 65149 bytes. And whatever it returns is that | `client_hello-written`, `first-client_hello` in [ClientHello](lemmas/ClientHello.antt) |
| The numbers of the extensions are `client_offers` | `numbers-first` in [ClientHello](lemmas/ClientHello.antt) |
| The second ClientHello is the first one but for `key_share` and `cookie` | `second-client_hello` in [ClientHello](lemmas/ClientHello.antt) |
| Without a name neither ClientHello has a server_name, and without protocols the first has no list of them | `address-nameless`, `address-nameless-after_retry`, `protocols-absent` in [ClientHello](lemmas/ClientHello.antt) |
| An alert that is written is read back, and its level | `alert-read`, `alert-level`, `closing-level` in [Alerts](lemmas/Alerts.antt) |
| What the level of an alert does: nothing for an error, nothing between 1 and 2 for the closing alerts, and with another level these two are refused | `error-any_level`, `closing-both_levels`, `closing-bad_level`, `bad_level-ends` in [Alerts](lemmas/Alerts.antt) |

ClientHello is only encoded here. Its definition is proved to be what the code writes, and there is no decoder to
compare it with. For `parse_header` there is no theorem like these: that it is strict rests on the definition and the tests
alone. It hands on the version and the size, whatever the version is.

## Checked

- `bazel build //crates/tls13:all` exits 0 with no axioms.
- `bazel test //crates/tls13:tls13_test` runs 195 tests. Each file in `src/tests/` says where its values come from.
  - RFC 8448, section 3, byte for byte: every secret, key, IV and `verify_data`, every record opened and made again,
    and every message of the server. `vectors/tls13/rfc8448.json` has them.
  - RFC 8448, section 5: the transcript hash and the secrets after a HelloRetryRequest. The request is
    read, the ServerHello after it is accepted with its secp256r1 key, and the key and the cookie of the second ClientHello
    are written as in the trace. The messages of the server in section 7 are read too.
  - Computed values, not published ones: everything for TLS_AES_256_GCM_SHA384 and TLS_CHACHA20_POLY1305_SHA256, since
    RFC 8448 has no trace with them. An independent Python program made them. It gives the values of RFC 8448, section 3,
    and its AEADs agree with 449 published test cases.
  - Both ClientHellos as a whole are compared with computed bytes too. Those of RFC 8448 offer more groups and other
    extensions, so only single fields can be compared with them.
  - Refusals: every flipped bit of a record, a wrong sequence number, an inner plaintext of zeros, records over the
    limit, an older version with and without the sentinels and extensions, wrong suites, groups and keys, wrong
    HelloRetryRequests, extensions that come twice or weren't asked for, digests of another hash function, messages cut off
    at every length, and bytes that follow. Each test asks for the exact alert. These are handwritten or computed.
    An independent Python program that was written from the RFCs gives the same alert for each message that is written out in
    `refused_hello.rt`, `shares.rt`, `retries.rt` and `refused_messages.rt`. The other files were not compared with it.
- The build refuses broken bodies of every public function. Each changes a value, and each makes a goal of that function
  fail. Among them: another label in a key derivation, a nonce without the sequence number, an inner plaintext that is
  handed on without the scan for the padding, a record one byte over the limit, no look at the downgrade sentinels, an
  extension that comes twice, and another alert than the right one. If a definition is changed together with the code, the
  theorems fail. This was tried again for the level of an alert and for a protocol that wasn't offered.

## Not here

- Pre-shared keys, session resumption and 0-RTT. Tickets are read and ignored.
- Client certificates. A CertificateRequest is checked and answered with an empty Certificate, and what it asks for is not
  handed on.
- The state machine: the order of messages, a change of keys only between messages, when `change_cipher_spec` may be
  ignored, and one key update for each request. The client's is in [handshake](../handshake).
- Certificates: whether they are valid, for which name, and whether the signature is good.
- Curve arithmetic: x25519 and P-256 are in other crates.
- Putting together a handshake message from several records, and sending one that is too long for a record. A second
  ClientHello with a long cookie can be: `plaintext_record` takes at most 2^14 bytes.

## Not proved

- **Security.** The theorems say that the code follows the RFC, not that TLS 1.3 or its ciphers are secure.
- **Fresh numbers.** The caller must never use a sequence number twice with the same keys, and has to give a random
  value and a key that are fresh and secret.
- **The key exchange.** What section 4.2.8.2 and section 7.4.2 ask of the server's public key and of the shared secret is
  for the caller to check. See "What the caller must do".
- **The name.** `client_hello` doesn't check that it is a DNS name.
- **Memory.** A search for an extension that comes twice goes over the list 64 times, with a table of 1024 bytes on the stack each
  time. That it is small is a property of the source.
- **Timing.** This is a property of how the source is written, and no contract covers it. The key schedule has no branch
  on a secret, and Finished is compared with `ct::equal`. These things do depend on what is received:
  - `unprotect` returns early if the header is wrong or the AEAD refuses. The scan for the padding then reads every byte
    and takes the same steps for each, with masks that pass through `std::hint::black_box`. After it, the code branches
    on the content type and on whether there is content. The caller sees both, and the length of the content.
  - The decoders of messages return at the first thing that is wrong.

  No machine code was read and no timing was measured.
- **Wiping.** Secrets, keys and plaintexts are not erased from memory after use.
