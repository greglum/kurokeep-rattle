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
| `Connection::idle(quiet)` | takes notifications, notices, settings and a final error, until nothing came for `quiet` |
| `Connection::terminate()` | ends the session. The good ending is `Failure::Ended` |
| `Connection::is_closed()` | whether an earlier call closed the connection |
| `Connection::set_timeout(timeout)`, `set_budget(budget)` | how long each later call may take, and how much it may bring |
| `Connection::keep_trace()`, `trace()` | the last 16 messages: the direction, the type byte and the size, and nothing else. Off unless asked for |
| `BatchBuilder` | writes a batch: `parse`, `bind`, `describe_statement`, `describe_portal`, `execute`, `close` and `flush`, and `sync` to end it |

Each call gives an `Answer`: the messages that came, as `Event`s with their own bytes, and how it ended (`End`). A
failed query is an `Event::Failed` in an answer that ends with `ReadyAgain`.

### When a connection is closed

It stays open after `ReadyAgain` and `Quiet`, and after the two failures that send nothing: `Unwritable` and
`ZeroTimeout`. Any other ending closes it. The socket and the unread bytes are dropped, and each later call gives
`AlreadyClosed` at once. Without that, a late answer to one query could be taken for the answer to the next.

### How long a call may take

`timeout` is one deadline for a whole call, on a clock that never goes back. It covers connecting, each read and each
write. A timeout of nothing is refused, since the system would take it to mean no timeout.

### How much a server can send

| | A login | A query, unless `set_budget` says otherwise |
| --- | --- | --- |
| a DataRow | refused on its header | 64 MiB |
| another message | 64 KiB | 1 MiB |
| messages in one call | 256 | 1,000,000 |
| bytes in one call | 1 MiB | 128 MiB |

More than that ends the call, and closes the connection. The bytes are those on the wire. **An answer can take many
times as much memory.** A NULL has 4 bytes on the wire and takes 24 here, and a list that grows may hold twice what it
needs. By that count the worst rows take about 25 times their size on the wire, and the 128 MiB can become more than
1.5 GB. That was worked out and not measured. Set a smaller budget for a server that you don't trust with your memory.

### How many values a row has

A caller can read a row by its columns. A RowDescription about a portal fixes the number of values for the next Execute
of that portal. What a server says about a statement fixes nothing. If nothing is known, the first row of an execution
fixes the number for the others. After a NoData about the portal, no row fits. A row that doesn't fit closes the
connection, and is not among the events.

## What is proved

Every decision is in a total function, which ends on every input and cannot panic. Each has a contract, and most return
exactly the definition with their name in `specs/`:

| Source | Decides |
| --- | --- |
| [login.rt](src/login.rt) | what to answer to each message of the start-up, whether the server is verified, and when the session is open: verified, and with no transaction open. `pgwire::startup_step` with `Policy::RequireSasl`, joined to the three steps of `scram` |
| [admission.rt](src/admission.rt) | one message of a login, from the bytes that wait to those to send, with its limits and its budget |
| [exchange.rt](src/exchange.rt) | the same for a query and for the time between queries. What a message costs, whether to go on, and whether a caller gets to see it |
| [turns.rt](src/turns.rt) | what a message means for the query: `pgwire::decode_backend`, and then `simple_step`, `extended_step` or `idle_step` |
| [widths.rt](src/widths.rt) | how many values a row has to have |
| [batch.rt](src/batch.rt) | the bytes and the requests of a batch. Its type holds two proofs: the bytes are the messages that `pgwire` writes for the requests, in the same order, with nothing but Flushes in between. And there is one Sync, at the end |
| [endings.rt](src/endings.rt) | whether an ending closes the connection, whether silence was all there was, and what an error of a read or a write means. An interrupted one is done again |
| [clock.rt](src/clock.rt) | whether a timeout can be used, how much time is left, and how long the next read may take |
| [inbox.rt](src/inbox.rt) | the bytes that wait. While none wait it holds none, so a large message is not kept |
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
| [`Endings.stays_open`](lemmas/Endings.antt) | `is_fatal` spares four endings, the ones named above |
| `Endings.quiet_at_rest` | a timeout counts as silence only between queries, and only if no message has begun |
| [`Bounds.spent_all`](lemmas/Bounds.antt) | the messages that were taken and what is left make up the budget, in number and in bytes |
| `Bounds.no_rows_at_login` | in a login, the header of a DataRow is enough to refuse it |
| `Bounds.wait_is_bounded` | a wait is longer than nothing, and no longer than what is left |
| [`Rows.same_width`](lemmas/Rows.antt) | two rows of one execution that are both accepted have as many values |
| `Rows.no_first_row`, `no_later_row` | after a NoData about the portal, no row is accepted |
| `Rows.statement_no_columns`, `other_portal` | what is said about a statement or another portal has no effect |

The proofs use no axioms and take nothing as given but what the crates below this one promise.

## What is not proved

**[connection.rt](src/connection.rt) is unproved shell, in lines 21 to 324.** The checker shows only that it has no
undefined behavior and doesn't panic. It does not show that it ends, or that it uses the proved functions well. The
theorems are about the definitions, so that `login` obeys them is something to read, not something proved.

| Lines | Function | What to check by reading |
| --- | --- | --- |
| 21 to 41 | `Link`, `Connection` | a `Link` is dropped as a whole, which closes the socket. Nothing gives it away |
| 51 to 73 | `Deadline::new`, `left` | the clock is read once at the start, and then for each wait. `time_left` gets the time since the start |
| 78 to 95 | `connect` | each attempt gets the time that is left |
| 98 to 121 | `refill` | it waits as long as `wait_for` says, and checks that the system took the timeout. It puts exactly the bytes that were read into the inbox. No bytes mean the end. It reads again only if `read_failure` gives `None` |
| 124 to 144 | `send` | it writes all the bytes in order, and no others. It checks each timeout, and goes on only if `write_failure` gives `None` |
| 147 to 192 | `log_in` | the nonce is fresh and used once. It begins with `Login::new()` and `LOGIN_BUDGET`. The next state and budget are the ones that `admit` gave. Only its bytes are sent. It gives a link only for `Admitted` |
| 198 to 217 | `login` | there is a `Connection` only with that link |
| 220 to 246 | `converse` | one deadline for the sending and all reads. The next state is the one that `pursue` gave |
| 250 to 281 | `Connection::exchange` | no other function touches the socket of an open session. The link is taken out first, and put back only if `is_fatal` says no. Without a link nothing is sent |
| 284 to 292 | `Connection::query` | it starts in `SimpleState::Sent` |
| 295 to 301 | `Connection::extended` | it starts in `ExtendedState::Awaiting(0)`, with the bytes and the requests of the same batch |
| 305 to 313 | `Connection::idle` | it starts in `IdleState::IdleReady`, and sends nothing |
| 317 to 324 | `Connection::terminate` | the same, with a Terminate. The link is gone afterwards |

Lines 327 to 357 are total functions without a contract. They read or set one field. `set_timeout` refuses what
`is_usable` refuses.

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
- `idle` ends after `timeout` even if messages keep coming.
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

To check the proofs, 22 copies of this crate were made, each with one decision changed, and in some the
specification too. The build refused every one.
