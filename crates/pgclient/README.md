# pgclient

A small blocking client for PostgreSQL, on top of [pgwire](../pgwire) and [scram](../scram). It logs in with
SCRAM-SHA-256, runs simple and extended queries, and takes what a server sends while no query is running.

**There is no TLS**, so queries and answers cross the network in the clear. `login` never sends the password.

The program `pglive` in this package runs a fixed list of scenarios against a server. `tools/pglive/run.sh` runs it on
PostgreSQL 16, 17 and 18. What they are and what they found is in [SCENARIOS.md](SCENARIOS.md).

## Functions

| Function | What it does |
| --- | --- |
| `login(address, user, database, application, password, timeout)` | opens a session, with a server that proved that it knows the password's keys. Anything less is refused |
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

The proofs use no axioms and take nothing as given but what the crates below this one promise.

## What is not proved

**[connection.rt](src/connection.rt) is unproved shell, in lines 23 to 359.** The checker shows only that it has no
undefined behavior and doesn't panic. It does not show that it ends, or that it uses the proved functions well. The
theorems are about the definitions, so that `login` obeys them is something to read, not something proved.

| Lines | Function | What to check by reading |
| --- | --- | --- |
| 23 to 48 | `Link`, `Connection`, `Deadline` | a `Link` is dropped as a whole, which closes the socket. Nothing gives it away |
| 50 to 74 | `Deadline::new`, `left` | the clock is read once at the start, and then for each wait. `time_left` gets the time since the start |
| 76 to 103 | `connect` | all addresses are counted first. Each attempt gets `share` of the time that is left and of the number of addresses that were not tried yet, itself included |
| 105 to 129 | `refill` | it waits as long as `wait_for` says, and checks that the system took the timeout. It puts exactly the bytes that were read into the inbox, at most 65,536. No bytes mean the end. It reads again only if `read_failure` gives `None` |
| 131 to 152 | `send` | it writes all the bytes in order, and no others. It checks each timeout, and goes on only if `write_failure` gives `None` |
| 154 to 202 | `log_in` | the nonce is fresh and used once. It begins with `Login::new()` and `LOGIN_BUDGET`. The next state and budget are the ones that `admit` gave. Only its bytes are sent. It reads only for `Await`, and looks at the deadline after each message. It gives a link only for `Admitted` |
| 204 to 227 | `login` | there is a `Connection` only with that link |
| 229 to 260 | `converse` | one deadline for the sending and all reads. The same `Track` goes through all rounds. It reads only for `ReadMore`, and looks at the deadline for each `KeepOn`. If that fails, it ends with what `after_message` says |
| 268 to 305 | `Connection::exchange` | no other function touches the socket of an open session. The link is taken out first, and put back only if `is_fatal` says no. Without a link nothing is sent |
| 307 to 319 | `Connection::query` | a closed connection comes first. It starts in `SimpleState::Sent` |
| 321 to 328 | `Connection::extended` | it starts in `ExtendedState::Awaiting(0)`, with the bytes, the requests and the sources of the same batch |
| 330 to 348 | `Connection::idle` | a closed connection comes first. It starts in `IdleState::IdleReady`, and sends nothing |
| 350 to 359 | `Connection::terminate` | the same, with a Terminate. The link is gone afterwards |

Lines 262 to 266 and 361 to 397 are total functions without a contract. The first gives the answer of a call that did
nothing, and the others read or set one field. `set_timeout` refuses a closed connection, and then what `is_usable`
refuses.

Two more things are not in any theorem. That a refused message is not copied is a matter of the types: `keep` asks for a
proof, and `judge` gives back nothing but a verdict. The model of the language doesn't know allocations, so no theorem
speaks of them. And the bound for the bytes that wait goes from round to round. That `converse` makes only such rounds
is something to read.

How bytes are grouped is left to the shell in three places. `refill` has to put the bytes into the inbox as they came,
and no others. `converse` must not look at what waits when the time is over after a message. And when the time is over
decides between `TimeUp`, `Quiet` and `TimedOut`: the model has no clock, so no theorem says which one comes.

The program `pglive` is unproved too: all of `pglive/`, and `tools/pglive/run.sh`. So is everything below: `std`, the
operating system's clock, random bytes and sockets.

## Limits

- No TLS, no channel binding, no Unix sockets, and no method but SCRAM-SHA-256.
- A server that asks for no password, a password in clear or MD5 is refused. There is no setting for that.
- **To look up a name takes its own time.** `timeout` doesn't cut it short. Give an IP address to avoid that.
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

- TLS, and with it channel binding.
- COPY in either direction.
- CancelRequest. After a timeout the connection is closed, and the server may still finish the query.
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

To check the proofs, 40 copies of this crate were made, each with one decision changed, and in some the
specification too. The build refused every one. It refused two more, in which a theorem said something false.
