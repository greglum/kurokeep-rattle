# handshake

The client side of the TLS 1.3 handshake (RFC 8446) as a state machine, on top of [tls13](../tls13). It takes the bytes that
came from the server and says what to do next. It does no input or output, has no clock, and makes no random bytes.

Each function is proved equal to a table of transitions in `specs/`. Theorems about every sequence of calls are in `lemmas/`.

## Functions

| Function | What it does |
| --- | --- |
| `start(opening, limits)` | the state, and the records with the first ClientHello. Refuses a name that isn't a host name, protocols that can't be sent, a session id over 32 bytes, and a secp256r1 key that is zero or too large, and limits that no connection can live with: see below |
| `receive(state, bytes)` | takes bytes from the server, in pieces of any size, and returns one step and how many of the bytes it took |
| `judge(state, verdict)` | the caller's answer about the server's certificates, and the step after it |
| `send(state, content)` | application data in records |
| `update_keys(state, ask)` | new keys for sending, and with `ask` a request that the server changes its own |
| `close(state)` | close_notify. After it nothing is sent, and the server's data is still read. During the handshake it ends the connection |
| `end_of_stream(state)` | the caller says that the stream from the server ended |
| `records_left(&state)` | how many more records each direction allows. It changes nothing |
| `is_host_name(name)` | whether a name may go into `server_name` |
| `standard_limits()` | the limits below |

`Opening` has the server, `Server::Name(host_name)` or `Server::Address` for an IP address, the names of the application
protocols to offer, which may be none, the random bytes, the session id and the two private keys.

Each call takes the state and gives back the next one. A `Step` is one of these:

| Step | What the caller does |
| --- | --- |
| `NeedMore` | read more from the server and call `receive` |
| `Send(bytes)` | send them |
| `Judge(chain)` | judge the certificates and call `judge`. The entries are ranges of `chain.body` |
| `NeedVerdict` | call `judge` first. None of the bytes were taken |
| `Complete(bytes, protocol)` | send the bytes, which end with the client's Finished. If the server asked for a certificate, an empty Certificate is before it. The handshake is complete. The name is that of the protocol that the server chose, one of those that were offered, or `None` if it said nothing about it |
| `Content(bytes)` | application data, at least one byte |
| `Closed` | the server sent close_notify, and nothing more will come |
| `Misplaced` | the call doesn't fit the state, and changed nothing |
| `Fatal(ending, bytes)` | the connection is over. Send the bytes, if there are any: they are the alert |

**One call of `receive` returns one step, and the number of bytes that it took** from the front of its input. What it took and
didn't use yet is kept. So call `receive` again, with the bytes that were not taken, until it returns `NeedMore` and all are taken.
Read from the server only then. After `NeedMore` a call takes all of up to 65536 bytes. So a caller that reads no more than that at
a time, and only then, never has bytes left over. The same is so after `start`, and when `judge` returned `NeedMore`. While a verdict is due, and after `Closed` or `Fatal`, it takes none.

**After any other step than `NeedMore`, call `receive(state, &[])` before reading.** What the server sent may be here already. This
matters most after `judge`: it returns `Complete` as soon as the server's Finished is good, and application data that came with it still
waits in the state. A caller that reads from the server first can wait forever for an answer that it has. This loop ends: each
`Send`, `Judge`, `Complete` and `Content` uses up something of what waits.

The traffic keys stay inside the state. Nothing hands them out.

### Limits

What brings the connection no further is counted. One more than the limit is `unexpected_message`.

| Field of `Limits` | Default |
| --- | --- |
| change_cipher_spec records that are ignored during the handshake | 4 |
| NewSessionTicket messages in the whole connection | 32 |
| KeyUpdate messages since the last application data | 8 |
| empty records of application data and `user_canceled` alerts since the last application data | 32 |
| records that carry one handshake message, or a part of it | 256 |

The KeyUpdates that are counted are all those of the server, also its answers to requests of this client: to `update_keys(state, true)`,
and to the one that `receive` sends by itself. So with the default a caller may ask eight times without any application data from the server
in between. If it asks a ninth time, the server's answer ends the connection. Nothing tells an answer from a KeyUpdate that the server sends
unasked, and the limit is what bounds the work that a server can cause: for each KeyUpdate new keys are derived.

`start` refuses two limits of 0 with `StartFault::BadLimits`. With `key_updates` 0 the first KeyUpdate of the server would end
the connection, also if it is the answer to the request that `receive` sends by itself. With `fragments` 0 every handshake
message would be refused. The other three may be 0: a server can do without what they count.

A handshake message may have 2^17 bytes (a limit of `tls13`). A longer one is `internal_error` as soon as its header is there.
A record that ends one message and begins another counts for both. A key protects as many records as `tls13::usage_limit` says, in
both directions.

### Memory

What `tls13` reads out of one message is there while that message is handled, and is gone with it, but for the certificates in
`Judge`. A Certificate has at most 21,844 entries, and a CertificateRequest at most 21,840 names of authorities and 16,383
extensions. That follows from the 2^17 bytes that a message may have, and from the two bytes of a length: it was worked out and
not proved.

After `Complete` a connection holds the keys and traffic secrets of both directions, the counts and limits, the numbers of the
extensions, the names of the protocols that were offered, and two buffers. It has no transcript, no private key and no master
secret any more. At any time at most 82181 bytes of records wait in the first buffer, and fewer than 147721 bytes of messages in the
second one. These are bytes that wait. A buffer can hold as many again that are used and not dropped yet, and a vector may have
reserved more than it holds.

While the step that returns `Complete` is made, the transcript is there twice for a moment: once in the old state, and once with the
client's Finished added, which is what the theorems about the transcript speak of. Both are gone when the step is returned.

A buffer costs a constant number of steps for each byte, over its whole life. This is an argument and not a theorem. A `put` with no
bytes moves nothing. Used bytes are dropped only when they are at least as many as those that wait, so each byte that is moved is
paid for by one that was used, and that one is gone then. The rest of a `put` adds the new bytes at the end, and a vector that doubles does
that in constant time for each byte on average. Reading the front of a buffer is a different matter: each step looks at the message
that waits, but only at its header until it is whole.

## What the caller must do

- **Judge the certificates.** Say `Accepted` only for a chain that leads to a trusted certificate, for this server name and
  this time, and whose first certificate may be used for signatures. Section 4.4.2.4 forbids MD5 in
  the signatures of a chain, and advises against SHA-1. The key in the verdict must be the key of the first certificate. Nothing here reads a certificate.
- **Compare the address** if the server is `Server::Address`. Nothing here knows which address that is. The certificate must have it as an
  iPAddress in its subjectAltName, and a dNSName or a common name that looks like it doesn't count.
- **Look at the protocol** in `Complete` if the connection needs one. A server may leave the offer without an answer, and then it is `None`
  and the handshake is complete all the same. A caller that can't go on without a protocol calls `close`.
- **Give fresh random bytes** for each connection: `random`, both private keys, and the session id if there is one. Nothing here
  can see that they are fresh.
- **Keep the bytes that were not taken,** and give them again. `receive` says how many it took.
- **Send what a step says, in order,** before the bytes of a later step. The proofs are about the bytes that the calls return.
- **Call `end_of_stream`** when the stream ends. That tells a good ending (`Closed`) from a cut one (`Truncated`).
- **Call `close`** before it closes its side of the stream.
- **Watch a server that doesn't change its keys,** if a connection reads very much. `send` changes the client's own keys before they
  are worn. When half of the records that the server's keys allow were read, `receive` returns a `Send` with one KeyUpdate that
  asks the server for new ones, once the messages that are here already are done. If it doesn't change them, it is refused with `internal_error` at the limit. `records_left` says how
  far that is.
- **Wipe memory** if it needs that. Nothing here erases secrets, keys or plaintexts after use. When a connection ends, its
  secrets are dropped and not overwritten.

## What is accepted

One table, `on_message` in [Look.antt](specs/Look.antt), says which handshake message may come at which stage:

| Stage | Message | Next stage |
| --- | --- | --- |
| `FirstHello` | ServerHello, at the end of its record | `Settings`, with the keys of the handshake |
| `FirstHello` | HelloRetryRequest, at the end of its record | `SecondHello`, and the second ClientHello is sent |
| `SecondHello` | ServerHello, at the end of its record | `Settings`, with the keys of the handshake |
| `Settings` | EncryptedExtensions | `Certificates` |
| `Certificates` | CertificateRequest, if none came before | `Certificates`. That there was one is noted, and nothing is sent yet |
| `Certificates` | Certificate | `Judging`, until the caller's verdict |
| `Signature` | CertificateVerify | `Finish` |
| `Finish` | Finished, at the end of its record | `Open`, with the keys for application data, and the client's flight is sent |
| `Open` | NewSessionTicket | `Open`. The ticket is read and dropped |
| `Open` | KeyUpdate, at the end of its record | `Open`, with new keys |

Every other message is `unexpected_message`. Messages may be split over records and may share one. Between the parts of a
message no other record may come, not even an alert.

**The client has no certificate, and says so.** A server may ask for one between its EncryptedExtensions and its Certificate
(RFC 8446, section 4.3.2). The client's flight is then an empty Certificate and a Finished, in one record, and otherwise the
Finished alone. There is no CertificateVerify, since there is nothing to prove (section 4.4.3). Both the request and the empty
Certificate are in the transcript of the client's Finished. A server that only asks goes on. One that demands a certificate
answers with an alert, most likely `certificate_required` (116). That alert comes **after `Complete`**, since in TLS 1.3 the
client is done first: a `receive` after it gives `Fatal(Theirs(116))`.

The request itself is checked, and it is refused if it is wrong: see the README of [tls13](../tls13). What it asks for, such as
the names of authorities, is not handed on.

CertificateVerify is checked here, over `tls13::signed_content`. The scheme must fit the key: `rsa_pss_rsae_*` with an RSA key and
a salt as long as the hash, `ecdsa_secp256r1_sha256` with a P-256 key, `ecdsa_secp384r1_sha384` with a P-384 key, and `ed25519`
with an Ed25519 key. An RSA key has 2048 to 4096 bits: [rsa](../rsa) refuses others.

## Refusals

Those of the messages themselves are in the README of [tls13](../tls13). These are added here:

| What is wrong | Alert |
| --- | --- |
| A message out of order, a second HelloRetryRequest | `unexpected_message` |
| A CertificateRequest at another place than the one above, a second one, or one after the handshake: this client doesn't offer `post_handshake_auth` | `unexpected_message` |
| Bytes after a ServerHello, HelloRetryRequest, Finished or KeyUpdate in the same record | `unexpected_message` |
| Another record between the parts of a handshake message | `unexpected_message` |
| Application data before the server's Finished | `unexpected_message` |
| A record without protection once there are keys, other than change_cipher_spec | `unexpected_message` |
| A change_cipher_spec that isn't the one byte 1, that is protected, or that comes after the server's Finished | `unexpected_message` |
| More than a limit in `Limits` | `unexpected_message` |
| A protocol that wasn't offered | `illegal_parameter` |
| close_notify or user_canceled with a level that is neither 1 nor 2 | `illegal_parameter` |
| A HelloRetryRequest with a cookie that is too long for a second ClientHello | `internal_error` |
| A handshake message or an alert in a record with no content, with or without protection. `tls13` refuses it | `unexpected_message` |
| An x25519 result of zeros, or a point that isn't on P-256 | `illegal_parameter` |
| A signature that is wrong, or whose scheme doesn't fit the key | `decrypt_error` |
| A chain that the caller refuses | the alert that the verdict names |
| A record from the server at or over the usage limit of its key | `internal_error` |

## Choices

The RFC leaves these open, or they are stricter than it asks:

- A scheme that doesn't fit the key is `decrypt_error`, like a wrong signature.
- After user_canceled a close_notify should follow. Until then the connection goes on, and the alert is counted as idle.
- A close_notify during the handshake ends the connection as `Theirs(0)`, because the handshake can't be completed.
- An alert that says it is only a warning ends the connection like any other error: section 6 says that the level "can safely be
  ignored". close_notify and user_canceled with the level "fatal" mean the same as with the level "warning".
- One record too many for a message is `unexpected_message`, like the other limits. The RFC names no alert. `internal_error` is for
  what is "unrelated to the peer", and this isn't.
- An alert between the parts of a message is refused with `unexpected_message`, and not read.
- A KeyUpdate that asks for one is answered at once, and with one KeyUpdate for each request. If `close` was called, there is no
  answer.
- `send` puts a KeyUpdate before the record that would leave less than two numbers of a key. Those two are for a KeyUpdate and
  an alert.
- The server's close_notify doesn't stop this client from sending. It stays open until `close` (section 6.1).
- The session id is an input, so the caller decides about the compatibility mode of appendix D.4. If it isn't empty, one
  change_cipher_spec goes immediately before the second flight: before the second ClientHello if there is one, and otherwise
  before the client's Finished. If the handshake ends with an alert before that, none is sent.
- The server is asked for new keys once for each of its keys, when half of the records were read. A request that the caller made with
  `update_keys(state, true)` isn't counted, so there can be one of each.
- Messages of the server that are here already come before that request. If one of them is refused, the connection ends without it. If one
  is the server's own KeyUpdate, the new keys are fresh and nothing is asked. Only a message that is here whole counts: if a part of
  it is missing, the request goes first.
- A server that doesn't answer the offer of protocols is accepted, and `Complete` says so.
- A name has at most 253 bytes and labels of 1 to 63 letters, digits and hyphens. There is no hyphen at either end of a label and
  no dot at the end. The last label isn't a number, so an IPv4 address is refused. For an address use `Server::Address`: then there
  is no server_name.
- The two numbers of an ECDSA signature must be in strict DER. A signature that isn't is `decrypt_error`.
- The secp256r1 private key is checked at `start`, though it is used only after a HelloRetryRequest.

## Theorems

They can be imported as `Rattle.handshake.specs.Lemmas.NAME`. Unless the table says otherwise, they are about a connection
`first` from `start`, and `events`, any list of calls with any arguments: `Received`, `Judged`, `Sending`, `Updating`, `Closing` and
`StreamEnded` ([History](lemmas/History.antt)). So they hold for whatever the server sends, in pieces of any size.

| What | Theorem |
| --- | --- |
| **The server has proved who it is.** If a call returns `Content`, then: an earlier call returned `Judge` with the certificates that were the last message of the transcript at that time; the caller accepted them with a key; the CertificateVerify was good under that key, over that transcript; and the server's Finished was right for the transcript that followed. That transcript is the one of this connection. The keys of the handshake come from the part of it that ends with a ServerHello, and from the shared secret of the client's own private key and the key share in that ServerHello | `content-proved` in [Evidence](lemmas/Evidence.antt) |
| The same if a call returns `Complete`. The keys that it sets are the application keys for the transcript up to the server's Finished | `complete-proved` in [Evidence](lemmas/Evidence.antt) |
| The same whenever `may_send` holds. Without it, `send` and `update_keys` do nothing | `sending-proved` in [Evidence](lemmas/Evidence.antt) |
| The certificates in `Judge` are the last message of the transcript | `judge-shows` in [Evidence](lemmas/Evidence.antt) |
| **That ServerHello answers this client.** It has the session id that was given to `start`, and no extension that the ClientHello before it didn't offer. If there was no HelloRetryRequest, its key share is for x25519, the only group that a share was sent for. If there was one, that request is right as an answer to the first ClientHello, the suite is the one that it names, and the group is the one that it asked for, or x25519 if it asked for none | `chosen-bound`, `keys-bound` in [Binding](lemmas/Binding.antt) |
| **The protocol** in `Complete` is one of those that the caller gave to `start` | `chosen-offered` in [Named](lemmas/Named.antt) |
| **For an address** there is no server_name in the first ClientHello, nor in the second one, whatever the server asks for | `address-first`, `address-second` in [Named](lemmas/Named.antt) |
| **What is sent.** All bytes that the calls ask to send are, in order: a ClientHello, perhaps a second one, one Finished(20) under the keys of the handshake, in a record with nothing before it or with an empty Certificate(11) before it, and after it only records with application data and KeyUpdates. If there is a session id, one change_cipher_spec comes immediately before the second ClientHello, or before the Finished if there is no second ClientHello, and nowhere else. An alert can come at any point, there is at most one, and nothing follows it. Once there are keys, nothing goes out without them, but for that change_cipher_spec | `all-sent` in [Sent](lemmas/Sent.antt) |
| **No number is used twice for sending.** Every number is below the usage limit of its key, and no two records with the same key have the same number | `all-sent` in [Sent](lemmas/Sent.antt) |
| The number of change_cipher_spec records in such a list is 1 if there is a session id and none is due any more, and otherwise 0 | `changes-are` in [Changes](lemmas/Changes.antt) |
| No number is used twice for reading, and each is below the limit. This is for any connection that has no keys for reading yet | `all-read` in [Reads](lemmas/Reads.antt) |
| **The server is asked for new keys** at the next step if half of what its keys allow was read, no whole message waits, this client may send, and it didn't ask yet. This is for any state that is open | `asks-in-time` in [Asking](lemmas/Asking.antt) |
| No other record is opened before that. This is for any state that is open | `due-opens-nothing` in [Buffered](lemmas/Buffered.antt) |
| In a connection from `start` there is always a number left for this KeyUpdate, so asking never ends the connection | `request-made` in [Renewing](lemmas/Renewing.antt) |
| **Messages that are here come first.** If the record that makes the request for new keys due carries a message out of order or a CertificateRequest that may not come there, the same call refuses it, and all that is sent is one alert under the keys that this client had before | `arriving-refused`, `arriving_request-refused` in [Buffered](lemmas/Buffered.antt) |
| If the message that waits is the server's KeyUpdate, it is handled first. If it asks for nothing, nothing is sent for it, and if it asks, the answer is what is sent. No request is due after it. If the record that makes the request due carries a KeyUpdate that asks for nothing, and no whole record follows, the call sends nothing | `key_update-first`, `asking_key_update-first`, `key_update-quiet`, `arriving_key_update-quiet` in [Buffered](lemmas/Buffered.antt) |
| It is asked automatically at most once between two changes of its keys. This is for any connection | `asked-once` in [Asking](lemmas/Asking.antt) |
| **After a fatal step** every later call, whatever it is, returns a fatal step with the same ending and no bytes, and leaves the state as it is | `poisoned` in [Poisoned](lemmas/Poisoned.antt) |
| **Exactly `unexpected_message`** for a message out of order, a CertificateRequest at a wrong place, a second one or one after the handshake, a second HelloRetryRequest, application data before the server's Finished, with and without protection, and one record too many for a message. This is for every state that reads, also those that can't be reached | `out_of_order-refused`, `certificate_request-refused`, `second_retry-refused`, `early_data-refused`, `plain_data-refused`, `fragments-refused` in [Table](lemmas/Table.antt) |
| The same for a KeyUpdate when as many as the limit came since the last application data | `key_updates-refused` in [Table](lemmas/Table.antt) |
| **The count of the records of one message** is what its name says, and never more than the limit | `fragments-counted` in [Counting](lemmas/Counting.antt) |
| **The transcript** is the first ClientHello and then the handshake messages of the server up to its Finished, whole and in the order in which they came, and then the client's flight. The types of the server's messages are 2, 8, 11, 15 and 20, and the flight is a Finished. If the server asked for a certificate, they are 2, 8, 13, 11, 15 and 20, and the flight is an empty Certificate and a Finished whose hash is over all that is before it, with the request and that Certificate. After a HelloRetryRequest it begins with `message_hash` of the first ClientHello, the request, and the second ClientHello. The contents of all handshake records that came are the request, these messages, those after the handshake, and what still waits | `transcript-is` in [Transcript](lemmas/Transcript.antt) |
| The connection has that transcript until the handshake is complete. Once it is open or over, it has none | `transcript-kept` in [Transcript](lemmas/Transcript.antt) |
| **What waits is bounded.** After any calls, at every stage: at most 82181 bytes of records and fewer than 147721 bytes of messages | `always-bounded` in [Bounded](lemmas/Bounded.antt) |
| While a verdict is due, `receive` takes nothing and changes nothing. This is for any state | `judging-takes-nothing` in [Bounded](lemmas/Bounded.antt) |
| When `receive` returns `NeedMore`, fewer than 16,645 bytes of records and fewer than 131,076 bytes of messages wait, and the next call takes all of up to 65536 bytes. This is for any state | `receive-small`, `receive-takes-all` in [Waiting](lemmas/Waiting.antt) |
| The next call also takes all of up to 65536 bytes when `judge` returned `NeedMore`, and all of up to 82181 bytes after `start` | `judge-takes-all`, `start-takes-all` in [Waiting](lemmas/Waiting.antt) |
| **A caller doesn't loop forever.** `budget` is three times `2 * records + messages`, in bytes that wait, and one more each for a request for new keys and for a verdict that may still come. Every `receive(state, &[])` that returns `Send`, `Judge`, `Complete` or `Content` makes it smaller, and so does every `judge` where a verdict is due. Each byte that is taken adds 6 | `drain-less`, `judge-less`, `receive-less` in [Progress](lemmas/Progress.antt) |
| So `receive(state, &[])` again and again gives at most `budget` of these four steps, and the call after them gives one of the others. This is for any state | `drain-ends` in [Progress](lemmas/Progress.antt) |

### What the theorems don't say

- The transcript of the evidence theorems, `transcript first events`, is told from the calls: it is what the steps of the machine
  made of the messages. The connection doesn't keep it after the handshake. `transcript-is` says what it is in terms of the bytes that
  came and that were sent.
- That the shared secret is known to nobody else isn't said: it rests on the key exchange.
- "The same key" means that the keys were not changed in between. That two changes give different key bytes isn't proved. It rests
  on the key derivation.
- The refusals in [Table](lemmas/Table.antt) are about a message or a record that is the next thing to be looked at. While a
  verdict is due, nothing is looked at, so the refusal comes after it. If the connection is open and a request for new keys is due,
  the messages that wait whole are still looked at first. But that request goes out before the next record is opened, so what is in
  that record is refused with the call after it: `fragments-refused` asks for no request to be due. Application data under protection has to be opened first: a
  record that can't be opened is `bad_record_mac`.
- When the connection is over, `transcript-is` tells what the transcript was at the end, and that more may have come.
- `message_hash` is made with the suite of the HelloRetryRequest. `keys-bound` says that the later ServerHello has the same one.
- That an alert is sent is not a theorem of its own. The definition of `fail` says when there is one: always, unless the direction
  is shut or its key has no number left.

## Checked

- `bazel build //crates/handshake:all` exits 0 with no axioms.
- `bazel test //crates/handshake:handshake_test` runs 101 tests. Each file in `src/tests/` says where its values come from.
  - RFC 8448, section 3 and section 5: the server's records go in as they are printed. The client's Finished, the records with
    application data and the close_notify come out byte for byte, and the keys are those of the RFC.
  - Six whole handshakes with a server written in Python, which shares nothing with this crate. They have each suite, each kind
    of key, both groups, a HelloRetryRequest with and without a new group, tickets, KeyUpdate in both directions, messages cut
    into pieces, and bytes that come one at a time.
  - Handshakes with an address, with a protocol that is the second one offered, and with none.
  - The ClientHello, read field by field after the structures in RFC 8446, with code that shares nothing with what writes it.
  - Three more in which that server asks for a certificate, one with each suite. Among them they have a HelloRetryRequest, names
    of authorities, extensions that aren't known, and a request in pieces. The server's program says which bytes have to come
    back.
  - Messages in many records and records with several messages, a cookie of 20000 bytes, KeyUpdates that come together, a server that
    closes first, and keys that are half worn, with and without messages of the server that wait at that moment.
  - Refusals: each test asks for the exact alert and its exact record.
- The build refuses broken bodies. For the rules about the buffer, the verdict, new keys, the records of one message, the
  change_cipher_spec, addresses, the transcript and the private keys, 8 values were changed in the code alone, and each time the
  proof of that function failed. 11 changes were made in a definition and in the code together, and each made a proof in `lemmas/`
  fail. An earlier version of this crate was checked like this in 36 functions, and with 10 changes in a definition and the code.
- When the request for new keys is put before the waiting messages again in the code alone, the proofs of `look` and `on_input` fail. With
  the definitions changed as well, `reads-looks` in [Table](lemmas/Table.antt) fails. A session id that is lost after a HelloRetryRequest
  makes a proof in [Proving](lemmas/Proving.antt) fail, and one kept number instead of two makes proofs in
  [Renewing](lemmas/Renewing.antt) fail, also with the definitions changed.
- If the empty Certificate is left out of the hash in the client's Finished, or a CertificateVerify is put after it, the proofs of
  `own_flight` and `certificate_if` fail. With the definitions changed as well, `own-flight` in [Sending](lemmas/Sending.antt)
  fails. With the statements of the theorems changed too, the crate builds, and then neither OpenSSL nor GnuTLS completes a
  handshake in which it asked for a certificate.
- The bytes of the change_cipher_spec record are given by a definition. No theorem says that they are the right ones: that rests on
  the definition and the tests.

What the tests with RFC 8448 leave out:

- **The ClientHellos.** Those of the RFC have other extensions than the ones that this crate makes. So the state after the first
  one is built in the test. The second one is replaced in the transcript by the RFC's.
- **CertificateVerify.** The RFC's certificate has an RSA key with 1024 bits, and the crate [rsa](../rsa) refuses keys below 2048
  bits. So the test steps over this message, and another test shows that this crate refuses it with `decrypt_error`. Signatures of
  each kind are checked in the six other handshakes.

## Not here

- **A server.** This is the client side only.
- **Sockets.** Nothing here reads, writes or waits, and there are no time limits.
- **Certificates.** Whether a chain is good is the caller's verdict.
- Pre-shared keys, resumption and 0-RTT. Tickets are dropped.
- Client certificates: a server that asks for one is told that there is none. And authentication after the handshake.

## Not proved

- **Security.** The theorems say what this client does, not that TLS 1.3 or its ciphers are secure. That a signature or a Finished
  can't be forged is an assumption about them.
- **Fresh and secret inputs.** See "What the caller must do".
- **Timing.** This is a property of how the source is written, and no contract covers it. Finished is compared with `ct::equal`.
  The decoders return at the first thing that is wrong. No machine code was read and no timing was measured.
- **Wiping.** Nothing is erased from memory.
