# tlslink

A blocking TLS 1.3 client connection over a TCP stream. [handshake](../handshake) decides everything about TLS. This crate
moves its bytes, looks at the clock, and gets the random bytes from [random](../random).

**It does not judge certificates.** The caller gets them and answers. See "What a join with x509 must do".

`tools/tlslive/run.sh` runs it against the TLS servers of OpenSSL and GnuTLS. What that found is in
[the README there](../../tools/tlslive/README.md).

## Functions

| Function | What it does |
| --- | --- |
| `connect(address, hello, timeout)` | connects to a `SocketAddr`, and goes on until the server's certificates are there. Gives a `Pending` |
| `begin(stream, hello, timeout)` | the same on a `TcpStream` that is connected already, for protocols that say something in the clear first |
| `Pending::certificate(number)` | the DER of one certificate, as the server sent it. Its own has the number 0 |
| `Pending::answer(said, timeout)` | the caller says whether the chain is good, and then comes the rest of the handshake. Gives a `Link`. **This is the one to use** |
| `Pending::judge(verdict, timeout)` | the same for a caller that gives the server's public key itself. See "Two ways to answer" |
| `Link::read(timeout)` | waits for `Received::Content(bytes)`, at least one byte, or `Received::Closed` |
| `Link::write(content, timeout)` | sends application data |
| `Link::update_keys(ask, timeout)` | new keys for sending, and with `ask` a request that the server changes its own |
| `Link::close(timeout)` | close_notify. After it nothing is sent, and `read` goes on |
| `Link::protocol()` | the application protocol that the server chose, if any |
| `Link::leaf()` | the DER of the server's own certificate, kept for as long as the link |
| `Link::is_over()` | whether an earlier call ended the connection |
| `is_fatal(failure)` | whether a failure ends the connection |

`Hello` has the server (`handshake::Server::Name` or `Address`), the protocols to offer, the session id, and the limits of
`handshake`. `Session::Fresh` makes a session id of 32 random bytes, so that a change_cipher_spec is sent for old network
devices. It is the normal choice. `Session::None` sends none.

The stream for `begin` has to be a blocking one. With one that isn't, every wait ends at once as if its time were over.

Nothing is read while a verdict is due: a `Pending` has no function that reads.

### Two ways to answer

`handshake` checks the server's signature with the public key that the verdict has. That proves something only if this key is
the one in the certificate that the caller judged.

- **`answer(Ok(()), timeout)`** takes no key. The shell reads it out of `certificate(0)` with `x509::parse_certificate`, the
  parser that `x509::validate_chain` needs as well. So no caller can pass the key of another certificate. If the certificate
  can't be read, or has a key of a kind that TLS isn't offered here, the server gets the alert `unsupported_certificate`, and
  the call ends with `LeafUnread`. That parser refuses certificates of more than 65,536 bytes. `answer(Err(fault), timeout)`
  refuses the chain with the alert of that `ChainFault`.
- **`judge(verdict, timeout)`** takes a `handshake::Verdict` with a key. It is for a caller whose key comes from somewhere else,
  such as a parser of its own. **Nothing compares that key with the certificate.** If a server signs with the key of another
  certificate than it shows, and the caller passes that key, the handshake succeeds, and `leaf()` has the certificate that was
  shown.

Neither validates a chain. `answer` reads the first certificate for its key alone, and looks at no name, date or signature.

### How a connection ends

| What `read` gives | What happened |
| --- | --- |
| `Received::Closed` | the server sent close_notify. This is the only clean end, and each later `read` says it again |
| `Failure::Ended(Truncated)` | the stream ended or was reset without one, so something may be missing |
| `Failure::Ended(Ours(alert))` | this client found something wrong, and tried to send this alert |
| `Failure::Ended(Theirs(number))` | the server sent this alert |

The same failures come from `connect`, `begin` and `judge`. After them there is no connection.

A failure for which `is_fatal` holds closes the link for good: the socket and the keys are dropped, and each later call gives
`AlreadyOver`, whatever its timeout is. That is so for each fatal failure, wherever in a call it comes from: also `NoClock`
before anything was sent. The other three leave the link as it was:

- `ZeroTimeout`: a timeout of nothing is refused, since the system would take it for no timeout.
- `Shut`: something was to be sent after `close`.
- `TimedOut`: nothing came in time. What came in part is kept, so the next `read` goes on where this one stopped.

When the system itself gives a connection up, because nothing was acknowledged for long (`ETIMEDOUT`, which `std` calls
`ErrorKind::TimedOut`), that isn't `TimedOut` but `ReadFailed` or `WriteFailed`, and fatal. The end of the time that was set for
a read or a write is another error, `EAGAIN` or `ErrorKind::WouldBlock`.

A write that isn't done in time is `Stalled`, and that is fatal, because a part of a record may have been sent.

A write can fail with `WriteFailed` because the server sent an alert and closed. The alert isn't looked for then.

### How long a call takes

`timeout` is one deadline for a whole call, on the system's monotonic clock. It is looked at before each read and each write,
and between steps. If that clock goes back all the same, the call ends with `NoClock`, which is fatal: no time is given back.
Two things can take longer: the arithmetic of one step, and `getrandom` early in boot.

`write` reads nothing. If the server doesn't read before its own data is read, both wait, and the call ends with
`Stalled`. A KeyUpdate that the server asks for is sent by the next `read`.

### Random bytes

The client random, both private keys and the session id come from `random::array` for each connection, before the socket
is opened. If the system gives none, the call ends with `NoRandomness` and nothing was sent. There is no other source. A key for
secp256r1 that is zero or too large, about one in 2^32, is drawn again, up to 3 times. After that it is `NoRandomness` too.

### Memory

What the shell holds besides the state of `handshake`, whose README has its own bounds:

| What | At most |
| --- | --- |
| one read, on the stack | 65,536 bytes |
| bytes that came and that `handshake` didn't take | 65,536 bytes. They are proved to be none after each `NeedMore` |
| one piece of a `write`, as 4 records | 65,624 bytes, and a KeyUpdate of 27 bytes if the keys are worn |
| the server's certificates while they are judged | the body of one Certificate message, 131,072 bytes, and 32 bytes for each entry. An entry takes at least 6 bytes of the message, so there are at most 21,844 of them, and that is another 699,008 bytes |
| the server's own certificate, for as long as the link | less than 131,072 bytes |

A vector may have reserved twice what it holds, and while it grows, the old one is there too. So the table of the entries can
take 1 MiB, and 1.5 MiB for a moment. No limit on the number of entries was added: the size of the message is the limit. Content
that `read` gives has at most 16,384 bytes at a time, and belongs to the caller. These numbers were worked out and not proved.

## What is proved

Each decision is in a total function, whose contract says that it returns the definition with its name in `specs/`:

| Source | Decides |
| --- | --- |
| [turns.rt](src/turns.rt) | `next`: what to do after each step. `heard`: `handshake::receive` gets the bytes that wait, those that it didn't take go on waiting, and `next` says what follows. `judged` and `cut`: the same for a verdict and for the end of the stream. `outgoing`: what a call that sends comes to. `received`: what a `read` comes to |
| [slot.rt](src/slot.rt) | `entered`: how each call of a link begins. `settled`: how it ends. The link loses its socket and its keys there and nowhere else |
| [leaf.rt](src/leaf.rt) | `ruled`: what `Pending::answer` tells `handshake`, with the key out of the first certificate |
| [endings.rt](src/endings.rt) | whether a failure is fatal, what an error of a read, a write or a connect means, and when random bytes are drawn again |
| [clock.rt](src/clock.rt) | whether a timeout can be used, how much time went by, and how much is left |
| [bytes.rt](src/bytes.rt) | how much is read and sent at a time, and where a certificate is in the chain |

These theorems are about the definitions:

| Theorem | It says |
| --- | --- |
| [`Turning.reads_when_asked`](lemmas/Turning.antt) | the socket is read only if `handshake` asked for more, and only if no byte waits |
| `Turning.no_read_for_a_verdict` | it isn't read after `Judge` or `NeedVerdict` |
| `Turning.sends_what_it_says` | after a `Send`, in each phase, the shell is told to send exactly those bytes |
| `Turning.again_is_shorter` | when the bytes that wait are given again, there are fewer than before |
| `Turning.nothing_waits` | after `NeedMore`, up to 65,536 bytes are taken as a whole |
| [`Lasting.fatal_ends`](lemmas/Lasting.antt) | after a call that gave a failure for which `is_fatal` holds, the link is over |
| `Lasting.over_stays_over` | a link that is over gives `AlreadyOver` to each call, with any timeout, and stays over |
| `Lasting.fatal_is_for_good` | both together: after a fatal failure the next call, whatever it is, gives `AlreadyOver` |
| `Lasting.refused_and_kept` | a call that is refused before it began, for a reason that isn't fatal, leaves the socket and the keys as they were |
| [`Keyed.accepts_the_key_of_the_leaf`](lemmas/Keyed.antt) | if `answer` tells `handshake` to accept a key, the caller said that the chain is good, and the key is the one that `x509` reads in the certificate that `Link::leaf` gives |
| `Keyed.refusal_stands` | a chain that the caller refuses is refused, with the caller's reason |
| [`Passing.budget_never_grows`](lemmas/Passing.antt) | at a later look at the clock there is never more time left than at an earlier one |
| [`Keeping.kept_after`](lemmas/Keeping.antt) | only the three failures above keep a connection |
| `Keeping.endings_are_final`, `failed_write_is_final`, `late_write_is_final` | the end of TLS, a failed write and a write that is late are fatal |
| `Keeping.only_a_timeout_is_silence` | a failed read leaves the connection only if the error was `WouldBlock`, which is the end of the time that was set |

**What the theorems in [Lasting](lemmas/Lasting.antt) are about.** They speak of `call`: `entered`, then anything at all, then
`settled`. That `Link::read`, `write`, `update_keys` and `close` have this form is read off the source and not proved: each
begins with `self.enter(timeout)?` and ends with `self.leave(wire, ..)`, with no `return` and no `?` between them, and only
`enter` and `leave` set the field `wire`.

The proofs use no axioms.

## What is not proved

**[link.rt](src/link.rt) is unproved shell, in lines 62-419.** The checker shows only that it has no undefined behavior and
doesn't panic. It doesn't show that it ends, or that it uses the proved functions well.

| Lines | Function | What to check by reading |
| --- | --- | --- |
| 62-87 | `Deadline` | `new` refuses a timeout of nothing. `left` keeps what `spent` says about the time since `start`, and gives what `time_left` says about that. There is one for each call, and it is never copied |
| 90-114 | `transmit` | all the bytes go out, in their order, and `rest` moves on by what `write` took and no more. The timeout of the socket is set anew before each write |
| 117-136 | `refill` | it gives exactly the bytes of one read. The end of the stream is `None`, and never an empty answer |
| 140-183 | `pump` | `heard` gets all that waits, and its rest is kept. The bytes of each `Send` and of `Stop` go out before anything else is done. Nothing is dropped if the time is over between a read and `heard` |
| 186-218 | `prepare` | each of the four random values is drawn for itself, and goes into its own field |
| 221-233 | `greet` | the first ClientHello goes out before anything is read |
| 237-247 | `connect` | one deadline for all of it, and no socket before the random bytes |
| 253-260 | `begin` | the stream is taken as it is, and nothing is read before the ClientHello |
| 278-289 | `Pending::answer` | `ruled` gets the chain of this connection, its verdict goes to `conclude`, and its failure, if there is one, is the answer |
| 295-301 | `Pending::judge` | the caller's verdict goes to `conclude` as it is |
| 303-320 | `Pending::conclude` | the verdict goes to the same connection whose chain was shown, the bytes of `Complete` go out, and what still waits is kept |
| 324-334 | `say` | the bytes go out even if the connection is over, and then that is the answer |
| 338-350 | `Link::enter` | the wire is taken out of the link before the clock is looked at, and what `entered` says is what the link has then |
| 353-360 | `Link::leave` | what `settled` says is what the link has then |
| 366-374 | `Link::read` | it begins with `Again`: `handshake` is asked before the socket is, because data or a ticket may have come together with the server's Finished |
| 378-394 | `Link::write` | all of `content` goes to `handshake::send`, in its order, and nothing after a failure. `send` is called once even if there is no content |
| 397-406 | `Link::update_keys` | the bytes of the KeyUpdate go out, and the link has the new state |
| 410-419 | `Link::close` | the same for close_notify |

The four short functions there that are not in the table, `Pending::certificate`, `Link::protocol`, `Link::leaf` and
`Link::is_over`, are total but have no contract. Each gives a field.

`tools/tlslive` is not proved either, and neither is anything below: `std`, the system's clock, random bytes and sockets.

### Why each loop ends

- `transmit`: each round sends at least one byte, or was interrupted by a signal, or ends. It looks at the clock in each.
- `refill`: a round that doesn't end was interrupted by a signal. It looks at the clock in each.
- `pump`: each round reads at least one byte, or sends what a step said, or gives `handshake` bytes of which it took at least one
  the last time, and otherwise ends. A server that keeps sending could keep it going, so it looks at the clock in each round.
- `prepare`: at most 4 rounds, since `spare` goes from 3 to 0 and `start_failure` ends it there.
- `Link::write`: `rest` gets shorter in each round.

## What a join with x509 must do

For each connection, between `connect` and `Pending::answer`:

1. Parse `certificate(0)`, `certificate(1)` and so on, until there is none, with `x509::parse_certificate`. The first one is
   the leaf, and the others are the intermediates, in this order. If the leaf can't be parsed, refuse. If another one can't,
   refuse too, or leave out that one and all after it, as the README of x509 says.
2. Call `x509::validate_chain(leaf, intermediates, anchors, now, server, policy)`. `now` is in seconds since 1970, from a clock that
   can be trusted. The anchors and the policy are the caller's. The policy has the list of public suffixes, and with an empty
   one a wildcard such as `*.co.uk` counts.
3. `server` must be the same one that was in `Hello`. For `Server::Name(name)` that is `ServerName::Host { name }`. For
   **`Server::Address` nothing in TLS knows the address,** so the caller has to give the address that it connected to,
   `ServerName::Address { bytes }` with 4 or 16 bytes. Without that, a certificate for any server would do.
4. Only if that is `Ok`, call `answer(Ok(()), timeout)`. The key is taken from `certificate(0)` there, so there is none to pass
   on. **Don't use `judge` for this:** then the caller has to see to it that the key is the one of the leaf that it validated.
5. Otherwise call `answer(Err(fault), timeout)`: `Expired` for a certificate or an anchor out of its time, `UnknownCa` for
   `UntrustedRoot`, `Unsupported` for an algorithm that isn't known, and `Bad` for the rest. This is a proposal: RFC 8446
   leaves the choice open.

What is left to the join is that the certificate it validated is `certificate(0)` of this same `Pending`, and not a copy of
another one.

`validate_chain` doesn't ask whether a certificate was revoked. An RSA key has to have 2048 to 4096 bits there and in `handshake`.

## What a join with pgclient must do

1. Send SSLRequest on a plain `TcpStream`, and read **exactly one byte**. Go on only if it is `S`. Anything that came after it in the
   clear must end the connection, and must not be kept, or somebody in the middle could put words in front of the session.
2. Call `begin` with that stream, and answer as above. To offer the protocol `postgresql` is needed only for a server that
   starts with TLS at once.
3. Read and write with `Link` instead of the socket. `Failure::TimedOut` is the silence that `idle` waits for, and leaves the link
   usable.
4. For `SCRAM-SHA-256-PLUS` hash `Link::leaf()` as [scram](../scram) says under "Channel binding". The hash function is that of the
   certificate's signature, which `x509::signature_algorithm` gives.
5. A PostgreSQL server that has `ssl_ca_file` set asks for a client certificate, and goes on without one unless `pg_hba.conf`
   demands it. See "Client certificates" below for what happens then.

## Limits

- **Client certificates.** There are none. A server that asks for one is told so, and the handshake goes on (RFC 8446, section
  4.4.2). One that demands a certificate refuses the client only after `answer` or `judge` gave a `Link`, since a TLS 1.3 client
  is done first. The next `read` then gives `Ended(Theirs(116))`, or another alert if the server prefers that.
  If the first call is a `write`, it may go through all the same: it did in each of 24 tries with OpenSSL and GnuTLS, and the
  `read` after it gave the alert. But it can also fail with `WriteFailed`, once the server closed. So a caller that wants to
  know the reason reads.
- To look up a name is up to the caller. `connect` takes one address, and tries nothing else.
- When this client gives up while bytes of the server were not read, the system resets the connection after the alert. Some
  systems then drop the alert before the server reads it.
- After `close`, read until `Closed` before the link is dropped, for the same reason.
- `handshake::records_left` isn't passed on. `handshake` asks for new keys in time by itself.
- TLS 1.3 alone, no resumption, no early data, and nothing is wiped from memory.

## Tests

`bazel test //crates/tlslink:tlslink_test` has 18 tests of the total functions, with cases that were written for this crate. The
shell is tested by `tools/tlslive/run.sh` alone.

The build refuses broken bodies of the rules about the end of a link: with a fatal failure that keeps the link, or a link that is
over and says something else, the proofs of `entered` and `settled` fail. With the definitions changed as well, `fatal_ends` fails.
