# pgclient

A small blocking client for PostgreSQL, on top of [pgwire](../pgwire), [scram](../scram) and [tlslink](../tlslink). It logs
in with SCRAM-SHA-256, runs simple and extended queries, takes what a server sends while no query is running, and cancels a
query. With TLS 1.3 it can bind the login to the server's certificate (SCRAM-SHA-256-PLUS).

**`login` has no TLS**, so queries and answers cross the network in the clear. `open` has it. Neither ever sends the password.

**There is no judge here yet that checks a chain of certificates.** The caller pins the server's certificate, or brings a
judge along: see "Who judges the certificate".

The program `pglive` in this package runs a fixed list of scenarios against a server. `tools/pglive/run.sh` runs it on
PostgreSQL 16, 17 and 18. What they are and what they found is in [SCENARIOS.md](SCENARIOS.md).

## Functions

| Function | What it does |
| --- | --- |
| `login(address, user, database, application, password, timeout)` | opens a session, with a server that proved that it knows the password's keys. Anything less is refused |
| `open(address, user, database, application, password, security, timeout)` | the same with TLS, or without. The answer has what came, and the session or an `OpenFault` |
| `cancel(key, security, timeout)` | asks the server to end what a session is doing, over a connection of its own |
| `Connection::cancel_key()` | what `cancel` needs. Another thread can use it while this one waits |
| `Connection::is_bound()` | whether the login was bound to the server's certificate |
| `Connection::query(text)` | a simple query, up to its ReadyForQuery |
| `Connection::extended(batch)` | a batch of the extended protocol, up to the ReadyForQuery that answers its Sync |
| `Connection::idle(quiet)` | takes notifications, notices, settings and a final error, until nothing came for `quiet`, or the time for a call is over |
| `Connection::terminate()` | ends the session. The good ending is `Failure::Ended` |
| `Connection::is_closed()` | whether an earlier call closed the connection |
| `Connection::set_timeout(timeout)`, `set_budget(budget)` | how long each later call may take, and how much it may bring |
| `Connection::keep_trace()`, `trace()` | the last 16 messages: the direction, the type byte and the size, and nothing else. Off unless asked for |
| `BatchBuilder` | writes a batch: `parse`, `bind`, `describe_statement`, `describe_portal`, `execute`, `close` and `flush`, and `sync` to end it |

Each call gives an `Answer`: the messages that came, as `Event`s with their own bytes, and how it ended (`End`). A
failed query is an `Event::Failed` in an answer that ends with `ReadyAgain`.

### TLS

`Security` says whether there is TLS. **There is no setting that tries it and goes on without.** `Tls` has the server's name
for the ClientHello, the judge, `ChannelBinding` and `TlsStart`:

- `AskFirst` sends an SSLRequest in the clear. Only an `S`, alone, goes on. `N` is `NoTls`, another byte is `NotAnAnswer`, and
  its text is not read, since nobody is verified yet. If a second byte came in the same read, that is `TalksInTheClear`
  (CVE-2021-23222). Nothing that came in the clear is kept, and what comes later in the clear is for TLS to refuse.
- `AtOnce` begins with TLS (`sslnegotiation=direct`). PostgreSQL 17 and later take it, and 16 closes the connection.

The client offers the application protocol `postgresql`. With `AtOnce` the server has to choose it. After an SSLRequest it may
stay silent about it, as PostgreSQL 16 does. Any other protocol is refused, always.

### Who judges the certificate

A `Judge` gets the certificates as the server sent them, the address that the connection was made to, and the time. It
says yes, or gives a `handshake::ChainFault`. **It names no key.** `ruled` in `leaf.rt` reads the key for the handshake and
the hash for the login from the first of the same certificates, after the yes, so the two can't belong to different ones.

| Judge | Accepts |
| --- | --- |
| `PinnedLeaf { sha256 }` | only a first certificate with this SHA-256. Its dates and names don't matter |
| `AcceptAnyCertificateForTests` | everything. **For tests only**: anybody can be the server |

To check a chain with [x509](../x509), write a type with the trust anchors and the wanted name, and in its `judge` pass on
`shown.certificates` and `shown.now`. What comes back has to become a `ChainFault`. Nothing here changes for that. The name in
`Tls::server` is only what the server is told. The judge has to have it too, and nothing compares the two.

### Binding the login to the certificate

| `ChannelBinding` | The server offers `SCRAM-SHA-256-PLUS` | It doesn't |
| --- | --- | --- |
| `RequireBound` | bound (`p=tls-server-end-point`) | refused |
| `PreferBound` | bound | plain, and the client says `y`: it could have. A server that did offer it refuses then |
| `NeverBound` | plain, and the client says `n` | the same |

If the server offers it and the certificate has no hash, `RequireBound` and `PreferBound` are both refused. **`PreferBound`
never falls back to a plain login that the server didn't ask for.** RFC 5802, section 6, has no honest flag for that case: `y`
would be a lie, and `n` would hide that somebody may have changed the certificate.

The hash is the one of the certificate's signature (RFC 5929, section 4.1), over all of its DER:

| Signature | Hash |
| --- | --- |
| RSA or ECDSA with MD5 or SHA-1 | SHA-256 |
| RSA or ECDSA with SHA-256, SHA-384 or SHA-512 | the same one |
| RSASSA-PSS, with the parameters that `x509` knows (the salt is as long as the hash) | the one in the parameters |
| Ed25519, RSASSA-PSS with other parameters, SHA-224 and the rest | none, so the login can't be bound |

What PostgreSQL does for each is in [SCENARIOS.md](SCENARIOS.md).

### Canceling

`cancel` opens a second connection, over TLS too if `security` says so, sends the request, and waits for the server to close.
`Ok` says that the server took it, and never whether anything was canceled. A query that is canceled ends with an
`Event::Failed` with the code 57014, and the session goes on. **A key from a session over TLS is never sent in the clear.** The
timeout is for all of it. The request goes to the address that the session is connected to, without looking up the name
again.

### When a connection is closed

It stays open after `ReadyAgain`, `Quiet` and `TimeUp`, and after the two failures that send nothing: `Unwritable` and
`ZeroTimeout`. Any other ending closes it. The socket and the unread bytes are dropped, and each later call gives
`AlreadyClosed` at once, whatever else is wrong with it. Without that, a late answer to one query could be taken for
the answer to the next.

### How long a call may take

`timeout` is one deadline for a whole call, on a clock that never goes back. It covers connecting, each read and each
write, and it is looked at between messages too, also when the next one is here already. A timeout of nothing is
refused, since the system would take it to mean no timeout.

If a name stands for several addresses, `login` tries them in the order of the system. **Each gets an equal share of
the time that is left when its turn comes**: with two addresses the first gets a half, and with three a third. What an
attempt doesn't use goes to the ones after it, and the last one gets all that is left. So an address that doesn't
answer leaves time for the next one.

`idle` is over after `timeout` too. How it ends depends on what it was doing at that time:

- **After a message** it ends with `TimeUp`, and the connection stays open. What waits already, whole or in part, is for
  the next call. The ending doesn't look at what waits, so it is the same however TCP grouped the bytes.
- **While it waits for the rest of a message** it ends with `TimedOut`, and the connection is closed.
- While it waits and no message has begun, it ends with `Quiet`.

In a query the time is never up without harm, since the answer isn't all there. It ends with `TimedOut`.

Over TLS, a record that is only partly here counts as nothing. So `idle` ends with `Quiet` and the connection stays open, and
the next call reads the rest. A write that isn't finished in time closes the connection, since the server has a part of a
record then. The end of the stream is `Ended`, with a close_notify or without. Only a ReadyForQuery finishes an answer, so an
answer that was cut off never looks whole.

The timeout of `open` is one deadline for connecting, the SSLRequest, the handshake and the login.

One thing still depends on the network. When the time is over, `refill` doesn't read any more. So if a message has begun
and its rest is in the system's buffer but was not read, the connection is closed all the same. Give `idle` a timeout
that leaves time for the longest message.

### How much a server can send

| | A login | A query, unless `set_budget` says otherwise |
| --- | --- | --- |
| a DataRow | refused on its header | 64 MiB. In `idle` it is refused on its header |
| another message | 64 KiB | 1 MiB |
| messages in one call | 256 | 1,000,000 |
| bytes in one call | 1 MiB | 128 MiB |

More than that ends the call with `OverBudget`, and closes the connection. The bytes are those on the wire, with the
type byte and the length of each message.

**A message that is over the budget is refused on its header.** The limit for the next message is the smaller of the
one in the table and what the budget has left. So with 4096 bytes left, a row of 64 MiB is refused after 5 bytes, and
the rest of it is not read. If the limit in the table refuses a message too, the failure is `Undecodable(TooLarge)`.

**With no message left, nothing more is decoded.** A query never needs one more, since it ends with its last message, so
it ends with `OverBudget` at once. `idle` ends with a silence, and a silence costs no message. With a budget of 5, it
takes five and goes on waiting. If one more byte comes, it ends with `OverBudget`, without a look at what it is.

How many bytes wait at a time, for a budget of `B` bytes:

- **Proved, in each round of a query:** no more than `max(4, min(64 MiB, B - 1)) + 65,536`. The first part is a message
  without its last byte, and the second is one read. With the default budget that is 64 MiB and 64 KiB, and with 4096
  bytes it is 69,631. The proof takes for granted that no more waited when the call began. That is so because what an
  earlier call leaves, also one that ended with `TimeUp`, came with its last read, and so is less than 65,536 bytes. A
  login asks for more only while at most 65,536 bytes wait, so it has at most 131,072.
- **Worked out, and not proved:** the list of these bytes doubles when it is full. So it can take twice as much memory,
  and three times while it moves. The buffer for a read has 65,536 bytes more. By that count the most is about 192 MiB
  with the default budget, and about 270 KiB with 4096 bytes. Of the bytes that were used already, 65,536 or more are
  kept only while more than 65,536 wait. That is part of the proved type `Inbox`.

That is for the bytes that wait, and not for the answer. **An answer can take many times as much memory as it has bytes
on the wire.** A NULL has 4 bytes on the wire and takes 24 here, and a list that grows may hold twice what it
needs. By that count the worst rows take about 25 times their size on the wire, and the 128 MiB can become more than
1.5 GB. That was worked out and not measured. Set a smaller budget for a server that you don't trust with your memory.

### How many values a row has

A caller can read a row by its columns. A RowDescription about a portal fixes the number of values for **every** later
Execute of that portal in the batch, also after a PortalSuspended, and whatever other portals do in between. After a
NoData about the portal, no row fits. Only a Bind of the same name ends that, since it makes a new portal, or another
Describe. A Close doesn't, but there is nothing to execute after it.

What a server says about a statement fixes nothing. If a portal was not described, the first row of each Execute fixes
the number for the others of that Execute, and not for the next one. A description counts for one batch: to fetch the
rest of a portal in a later batch, describe it again.

A row that doesn't fit closes the connection, and is not among the events.

## What is proved

Every decision is in a total function, which ends on every input and cannot panic. Each has a contract, and most return
exactly the definition with their name in `specs/`:

| Source | Decides |
| --- | --- |
| [login.rt](src/login.rt) | what to answer to each message of the start-up, whether the server is verified, and when the session is open: verified, and with no transaction open. `pgwire::startup_step` with `Policy::RequireSasl`, joined to the three steps of `scram` |
| [admission.rt](src/admission.rt) | one message of a login, from the bytes that wait to those to send, with its limits and its budget |
| [exchange.rt](src/exchange.rt) | the same for a query and for the time between queries. How long the next message may be, what a message costs, whether to go on, and whether a caller gets to see it. The verdict is made from the message's kind and its number of values. Only `keep` copies what a message says, and it can be called only with a proof that the message wasn't refused. With no message left, `with_none_left` says whether that is the end |
| [turns.rt](src/turns.rt) | what a message means for the query: `pgwire::decode_backend`, and then `simple_step`, `extended_step` or `idle_step` |
| [widths.rt](src/widths.rt) | how many values a row has to have |
| [batch.rt](src/batch.rt) | the bytes and the requests of a batch, and for each Execute the Describe that it goes with. Its type holds two proofs. The bytes are the messages that `pgwire` writes for the requests, in the same order, with nothing but Flushes in between, and the Describe is the last one of the same portal, with no Bind of that name after it. And there is one Sync, at the end. **After an error, a builder is as it was**: each function that can fail has that in its contract |
| [portals.rt](src/portals.rt) | which portals are described while a batch is written |
| [endings.rt](src/endings.rt) | whether an ending closes the connection, whether silence was all there was, what it means that the time is over after a message, and what an error of a read or a write means. An interrupted one is done again |
| [clock.rt](src/clock.rt) | whether a timeout can be used, how much time is left, how long the next read may take, and the share of each address |
| [inbox.rt](src/inbox.rt) | the bytes that wait. While none wait it holds none, so a large message is not kept. If much was used and little waits, the used bytes are given back, and what waits stays the same |
| [views.rt](src/views.rt) | the copies of names, values and error fields that a caller gets |
| [channel.rt](src/channel.rt) | whether the login is bound, plain or refused, from the caller's wish, the connection and the server's offer |
| [leaf.rt](src/leaf.rt) | the key and the hash of the server's certificate, which hash that is, and whether a pin fits |
| [stage.rt](src/stage.rt), [passage.rt](src/passage.rt) | what `login.rt` and `admission.rt` do, for a login that may be bound. From the client's proof on, they are the same steps |
| [sealing.rt](src/sealing.rt) | the answer to an SSLRequest, the application protocol, what each failure of `tlslink` means, the key for `cancel`, and that it doesn't leave TLS |
| [trace.rt](src/trace.rt) | what a trace keeps: at most 16 lines |
| [nonce.rt](src/nonce.rt) | random bytes as hex digits, checked with `scram::is_nonce` |

These theorems are about the definitions:

| Theorem | It says |
| --- | --- |
| [`Sessions.opens_only_for_the_server`](lemmas/Sessions.antt) | take any messages of a server, and feed them to `login_step` from its first state. If the session opens, then they begin with the offer of SCRAM-SHA-256, the server's challenge, and its last message, with only notices in between. The client's answer to that challenge, made from its own nonce and password, came with a signature, and `scram::finish` accepted the last message for that signature |
| `Sessions.never_not_verified` | from the first state, no messages lead to `NotVerified` |
| [`Promises.never_unverified`](lemmas/Promises.antt) | from any state, a step opens the session only if the server is verified |
| `Promises.verified_by_signature` | from any state, a server gets verified only by a message that `finish` accepts |
| `Promises.open_is_idle` | a step opens the session only on a ReadyForQuery with the status idle |
| [`Endings.stays_open`](lemmas/Endings.antt) | `is_fatal` spares five endings, the ones named above |
| `Endings.quiet_at_rest` | a timeout counts as silence only between queries, and only if no message has begun |
| `Endings.time_up_stays_open`, `time_up_between_queries` | if the time is over after a message, `idle` ends with `TimeUp`, and that isn't fatal, whether or not a byte waits. After a message, nothing else ends with `TimeUp` |
| `Endings.no_time_for_an_answer`, `no_time_for_a_message` | after a message of an answer, and while more is awaited for a message that has begun, the end of the time is fatal |
| [`Answers.one_look_has_one_result`](lemmas/Answers.antt) | what the contract of `pursue` says of a look at the bytes that wait leaves only one result: the verdict, the machine, the budget, the bytes that are left, the events and the trace |
| [`Answers.bytes_behind_change_nothing`](lemmas/Answers.antt), [`Groupings.grouping_makes_no_difference`](lemmas/Groupings.antt) | if a look takes a message, refuses one or ends the exchange, then with any other bytes behind the first ones it gives the same, and the other bytes are left. This is about one look. That the loop in `exchange` looks again and again at what is left is not proved |
| [`Silences.silence_costs_no_message`](lemmas/Silences.antt), `a_byte_is_over_the_budget` | with no message left and no byte there, `idle` asks for more and nothing changes. With a byte there, it ends with `OverBudget`, and nothing was decoded |
| `Silences.no_rows_while_idle` | while idle, the header of a DataRow is enough to refuse it, as too large |
| [`Bounds.spent_all`](lemmas/Bounds.antt) | the messages that were taken and what is left make up the budget, in number and in bytes |
| `Bounds.no_rows_at_login` | in a login, the header of a DataRow is enough to refuse it |
| `Bounds.wait_is_bounded` | a wait is longer than nothing, and no longer than what is left |
| `Bounds.share_is_bounded`, `last_gets_all`, `share_never_shrinks` | the share of an address is longer than nothing and no longer than what is left. The last one gets everything. If an attempt keeps to its share, the next address gets no shorter one, for up to 2^32 - 1 addresses |
| [`Budgets.taken_within`](lemmas/Budgets.antt) | a message is taken only if its size is at most what the budget has left, and only if all of it is there. `complete_within` says the same for a login |
| `Budgets.header_is_enough` | if the header gives a known type and more bytes than are left, it is refused, whatever comes after it, even nothing |
| `Budgets.asks_for_little`, `login_asks_for_little` | more is read only while no more bytes wait than the budget allows for one message |
| `Budgets.every_round_is_bounded` | the bound for the bytes that wait, from one round to the next |
| `Budgets.refused_is_no_event` | when a query or `idle` breaks, the bytes that wait and the events are as they were. A login is different: the message that ends it is its last event, since it says why |
| [`Portals.goes_with`](lemmas/Portals.antt), `last_is` | an Execute goes with a Describe exactly if that is the last one of its portal, with no Bind of the same name in between |
| [`Exchanges.rows_fit_the_description`](lemmas/Exchanges.antt) | take any messages from the start of a batch on. If the Describe of a portal was answered with a RowDescription, then each row that is accepted in any Execute that goes with it has as many values as that has columns |
| `Exchanges.no_row_after_no_data` | and if it was answered with a NoData, no row is accepted in any of them |
| [`Steps.goes_on_by_one`](lemmas/Steps.antt), `a_row_is_of_an_execute` | each time that `pursue` goes on, it made one step of such a run. And a row is accepted only while the machine waits for the rows of an Execute |
| [`Rows.any_first_row`](lemmas/Rows.antt), `same_width` | if the portal was not described, the first row of an Execute can have any number of values, and a later one has to have as many |
| `Rows.statement_says_nothing` | what is said about a statement has no effect |
| [`Channels.no_silent_fallback`](lemmas/Channels.antt) | with `RequireBound` or `PreferBound`, over TLS, if the server offers binding: the login is bound to the hash of the certificate, or there is none |
| `Channels.required_or_nothing` | with `RequireBound` a login is bound, whatever is offered, with TLS or without |
| `Channels.supported_never_n`, `y_is_true`, `never_is_n` | RFC 5802, section 6: over TLS a client that supports binding never says `n`, `y` is said only if the server didn't offer it, and a client with binding turned off says `n` |
| `Channels.plus_needs_tls` | an offer of binding without TLS is refused by a client that supports it. `login` doesn't have this, and takes the plain exchange as before |
| [`Certificates.one_certificate`](lemmas/Certificates.antt), `hash_needs_a_key` | if `handshake` is told to accept a key, the judge had said yes, and the key and the hash are both of the first certificate that the judge was shown. There is no hash without such a key |
| `Certificates.pinned_only` | a pin accepts only a first certificate with that SHA-256 |
| [`Seals.only_the_letter`](lemmas/Seals.antt) | TLS begins only after exactly the one byte `S` |
| `Seals.over_after_reading`, `over_after_writing`, `silence_is_silence` | what ends the connection for `tlslink` ends the session. Only a timeout of `tlslink` that loses nothing counts as silence |
| `Seals.secret_stays_sealed` | the key of a session over TLS goes only over TLS |
| [`BoundSessions.opens_only_as_chosen`](lemmas/BoundSessions.antt) | `Sessions.opens_only_for_the_server`, for a login that may be bound: any messages that open the session begin with an offer, the exchange that `choose` takes from it, and a last message that `scram::finish` accepts. `is_bound` says which exchange it was |
| `BoundSessions.required_signs_the_hash` | with `RequireBound`, a session is open only if the server's last message is the signature of an AuthMessage with exactly the hash of the certificate that this client saw. It rests on `Bound.authenticated_end_point` of `scram` |

The proofs use no axioms and take nothing as given but what the crates below this one promise.

## What is not proved

**These four files are unproved shell: [wire.rt](src/wire.rt), [connection.rt](src/connection.rt),
[opening.rt](src/opening.rt) and [cancel.rt](src/cancel.rt).** The checker shows only that they have no undefined behavior and
don't panic. It does not show that they end, or that they use the proved functions well. The theorems are about the
definitions, so that `login` and `open` obey them is something to read, not something proved.

| Lines | Function | What to check by reading |
| --- | --- | --- |
| `wire.rt` 19 to 43 | `Stream`, `Link`, `Deadline` | a `Link` is dropped as a whole, which closes the socket. Nothing gives it away. Over TLS, only `tlslink` has the socket |
| `wire.rt` 45 to 69 | `Deadline::new`, `left` | the clock is read once at the start, and then for each wait. `time_left` gets the time since the start |
| `wire.rt` 71 to 108 | `connect`, `connect_to` | all addresses are counted first. Each attempt gets `share` of the time that is left and of the number of addresses that were not tried yet, itself included. The address in the answer is the one of the socket |
| `wire.rt` 110 to 136 | `read_clear` | it waits as long as `wait_for` says, and checks that the system took the timeout. No bytes mean the end. It reads again only if `read_failure` gives `None` |
| `wire.rt` 138 to 159 | `send_clear` | it writes all the bytes in order, and no others. It checks each timeout, and goes on only if `write_failure` gives `None` |
| `wire.rt` 161 to 183 | `refill` | it puts exactly the bytes that were read into the inbox, at most 65,536 without TLS, and over TLS what one call of `tlslink` gives. A close_notify is `Ended` |
| `wire.rt` 185 to 200 | `send` | all the bytes, or a failure. Without bytes it does nothing |
| `wire.rt` 202 to 212 | `part_with` | the link is gone afterwards, whatever `close` said |
| `connection.rt` 34 to 83 | `log_in` | the nonce is fresh and used once. It begins with `Login::new()` and `LOGIN_BUDGET`. The next state and budget are the ones that `admit` gave. Only its bytes are sent. It reads only for `Await`, and looks at the deadline after each message. It gives a link only for `Admitted` |
| `connection.rt` 85 to 108 | `login` | there is a `Connection` only with that link, and it isn't called bound |
| `connection.rt` 110 to 141 | `converse` | one deadline for the sending and all reads. The same `Track` goes through all rounds. It reads only for `ReadMore`, and looks at the deadline for each `KeepOn`. If that fails, it ends with what `after_message` says |
| `connection.rt` 150 to 163 | `Connection::opened` | the key is the one of the login, with the address of this socket, and `was_sealed` is true exactly over TLS |
| `connection.rt` 165 to 203 | `Connection::exchange` | no other function touches the stream of an open session. The link is taken out first, and put back only if `is_fatal` says no. Without a link nothing is sent |
| `connection.rt` 205 to 217 | `Connection::query` | a closed connection comes first. It starts in `SimpleState::Sent` |
| `connection.rt` 219 to 226 | `Connection::extended` | it starts in `ExtendedState::Awaiting(0)`, with the bytes, the requests and the sources of the same batch |
| `connection.rt` 228 to 246 | `Connection::idle` | a closed connection comes first. It starts in `IdleState::IdleReady`, and sends nothing |
| `connection.rt` 248 to 257 | `Connection::terminate` | the same, with a Terminate. The link is gone afterwards |
| `opening.rt` 48 to 65 | `ask` | **after `Ok` exactly one byte was read.** The buffer has room for two, so that a second one is seen, and `ssl_answer` gets as many as came |
| `opening.rt` 67 to 116 | `seal` | **the judge and `ruled` get the same list, which has all the certificates in order.** `handshake` gets the verdict of `ruled`, and the caller the hash of the same call. The socket goes to `tlslink` right after `ask`. The protocol is looked at before anything is sent |
| `opening.rt` 118 to 158 | `enter` | as `log_in`, with `pass`, and it begins with `Stage::Unmet(Asked)`. The wish, the transport and the nonce are the same in each round |
| `opening.rt` 160 to 216 | `open_with` | the nonce is fresh and used once. Without TLS the transport is `Plaintext`, and with it the one that `tls_with` makes of the hash that `seal` gave. There is a `Connection` only if `enter` says so |
| `opening.rt` 218 to 240 | `open` | the events are given also if it failed |
| `cancel.rt` 31 to 77 | `cancel` | `cancel_fault` comes before the connection. The address is the one in the key. One deadline is for everything. Only the end of the stream is `Ok` |

The other functions in these files are total and set or read one field, or give the answer of a call that did nothing. So are
`CancelKey::new`, which nobody else can call, and the two judges in [judge.rt](src/judge.rt). `set_timeout` refuses a closed
connection, and then what `is_usable` refuses. A judge of the caller's own is the caller's to check. It can't panic.

Two more things are not in any theorem. That a refused message is not copied is a matter of the types: `keep` asks for a
proof, and `judge` gives back nothing but a verdict. The model of the language doesn't know allocations, so no theorem
speaks of them. And the bound for the bytes that wait goes from round to round. That `converse` makes only such rounds
is something to read.

**That a man in the middle fails is not a theorem.** What is proved is what the server has to have signed. That nobody can sign it
without the password's keys, and that two certificates don't have one hash, are assumptions about HMAC and SHA-2, and the
theorems leave them to the reader.

How bytes are grouped is left to the shell in three places. `refill` has to put the bytes into the inbox as they came,
and no others. `converse` must not look at what waits when the time is over after a message. And when the time is over
decides between `TimeUp`, `Quiet` and `TimedOut`: the model has no clock, so no theorem says which one comes.

The program `pglive` is unproved too: all of `pglive/`, and `run.sh` and `driver/` in `tools/pglive`. So is everything below: `std`, the
operating system's clock, random bytes and sockets.

## Limits

- TLS 1.3 only, no Unix sockets, and no method but SCRAM-SHA-256.
- **No chain of certificates is checked**, unless the caller's judge does it.
- **There are no client certificates.** A server that asks for one, as PostgreSQL does as soon as `ssl_ca_file` is set, is told
  that there is none. If it needs one, it refuses the login.
- `login` offers no way to see an offer of `SCRAM-SHA-256-PLUS` without TLS. `open` with `Security::InTheClear` refuses it.
- A server that asks for no password, a password in clear or MD5 is refused. There is no setting for that.
- **To look up a name takes its own time.** `timeout` doesn't cut it short. Give an IP address to avoid that.
- **To write out a message takes its own time too.** The deadline of a call begins after it: 32 MiB of a query took about
  85 ms here, and some seconds when the machine was very busy.
- The key of a login is computed in one go, up to 600,000 iterations if the server asks for them. The deadline is
  looked at only before and after.
- A batch is written to its end before anything is read. If the batch and its answers are both larger than the buffers
  of the connection, both sides wait for each other, until the timeout closes the connection.
- An answer is kept in memory as a whole.
- `idle` ends after `timeout` even if messages keep coming. The connection stays open, and the next call goes on.
- It is not made to be fast.

What the crates below do, and what a user of them will notice with a real server. Each was seen in a scenario:

| What happens | Why |
| --- | --- |
| COPY closes the connection | `pgwire` doesn't know CopyOutResponse |
| a message over 1 MiB that is not a DataRow closes the connection, also a long notice | `other` in `pgwire::DEFAULT_LIMITS` |
| a row over 64 MiB closes the connection | `data_row`, in the same place |
| a role with fewer than 4096 iterations can't log in, although PostgreSQL allows it | `min_iterations` in `scram::DEFAULT_LIMITS` |
| a password that SASLprep would change is refused by the server, and its normalized form works | see "No SASLprep" in the README of `scram` |
| the error of a deferred constraint comes after the CommandComplete | the Sync commits, so **don't count a statement as done before the ReadyForQuery** |
| a session that was ended while idle gives its error as the answer to the next query | nobody looked before. Call `idle` first |

### Not here

- Client certificates, TLS 1.2, resumed sessions and early data.
- Canceling by itself. After a timeout the connection is closed, and the server may still finish the query. Whoever wants it
  canceled takes the `cancel_key` before.
- COPY in either direction.
- GSSAPI, SSPI, replication and function calls.

## How to run it

```
bazel build //crates/pgclient:all
bazel test //crates/pgclient:pgclient_test
tools/pglive/run.sh
```

See [the README of the script](../../tools/pglive/README.md) for what it needs. For a server of your own:

```
PGLIVE_PASSWORD=... bazel-bin/crates/pgclient/pglive HOST PORT USER DATABASE
```

**Use a server that you can throw away.** The scenarios make roles, tables and a database, change server settings of
their own sessions and end sessions, so the user has to be a superuser. Some put the password on the network in the
clear: they set it for other roles, and one sends a PasswordMessage.

With `tls` as one more argument it runs the scenarios over TLS. They need the certificates and the relays that `run.sh` makes.

To check the proofs, 40 copies of this crate were made, each with one decision changed, and in some the
specification too. The build refused every one. It refused two more, in which a theorem said something false.
