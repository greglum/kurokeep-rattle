# pgclient

A small blocking client for PostgreSQL, made to check [pgwire](../pgwire) and [scram](../scram) against real servers. It
logs in with SCRAM-SHA-256, runs simple and extended queries, and takes what a server sends while no query is running.

It is a test tool. **There is no TLS**, so queries and answers cross the network in the clear. `login` never sends the
password.

The program `pglive` in this package runs a fixed list of scenarios against a server. `tools/pglive/run.sh` runs it on
PostgreSQL 16, 17 and 18.

## Functions

| Function | What it does |
| --- | --- |
| `login(address, user, database, application, password, timeout)` | opens a session, with a server that proved that it knows the password's keys. Anything less is refused |
| `Connection::query(text)` | a simple query, up to its ReadyForQuery |
| `Connection::extended(bytes, requests)` | a batch of the extended protocol. `requests` lists its messages in order, with the Sync |
| `Connection::idle(quiet, timeout)` | takes notifications, notices, settings and a final error, until nothing came for `quiet` |
| `Connection::send(bytes)`, `Connection::follow(limits, requests, start)` | the two halves of a query, for what the others don't do |

Each gives an `Answer`: the messages that came, as `Event`s with their own bytes, and how it ended (`End`). A failed
query is an `Event::Failed` in an answer that ends with `ReadyAgain`. After `Over` and `Broke`, drop the connection.

## What is proved

Every decision is in a total function, which ends on every input and cannot panic. Each has a contract, and most return
exactly the definition with their name in `specs/`:

| Source | Decides |
| --- | --- |
| [login.rt](src/login.rt) | what to answer to each message of the start-up, whether the mechanism is offered, whether the server is verified, and when the session is open. `pgwire::startup_step` with `Policy::RequireSasl`, joined to the three steps of `scram` |
| [turns.rt](src/turns.rt) | whether to read more, refuse, or take a message, and what it means for the query. `pgwire::decode_backend`, and then `simple_step`, `extended_step` or `idle_step` |
| [views.rt](src/views.rt) | the copies of names, values and error fields that a caller gets, and whether each row has as many values as there are columns. Also what a report keeps of the bytes |
| [endings.rt](src/endings.rt) | whether a finished query counts, whether silence was all there was, and which errors of a read are a timeout or the end |
| [inbox.rt](src/inbox.rt) | the bytes that wait: `put` adds at the end, and `take` drops at the start |
| [nonce.rt](src/nonce.rt) | random bytes as hex digits, checked with `scram::is_nonce` |

Two theorems about `login_step` are in [Promises.antt](lemmas/Promises.antt):

| Theorem | It says |
| --- | --- |
| `never_unverified` | the step says `Open` only in the state `Verified` |
| `verified_by_signature` | the state becomes `Verified` only by an AuthenticationSASLFinal for which `scram::finish` said `Ok` with the signature that this client computed |

The proofs use no axioms and take nothing as given but what the crates below this one promise.

## What is not proved

**All of [connection.rt](src/connection.rt), lines 32 to 211, is unproved shell.** The checker shows only that it has no
undefined behavior and doesn't panic. It does not show that it ends, or that it uses the proved functions well. The two
theorems are about `login_step`, so that `login` obeys it is something to read, not something proved.

| Lines | Function | What to check by reading |
| --- | --- | --- |
| 32 to 42 | `refill` | it reads once, and puts exactly the bytes that were read into the inbox |
| 47 to 52 | `send` | it writes all the bytes, and no others |
| 61 to 125 | `login` | the nonce is fresh and used once. The message goes to `login_step` with the same bytes that it was decoded from, before they are taken. The next state is the one that the step gave. Only the bytes of a `Proceed` are sent. There is a `Connection` only after `Open` |
| 132 to 135 | `Connection::send` | as `send`, with a note for reports |
| 141 to 172 | `Connection::follow` | the same for `next`: the state, the size and the outcome are used as given |
| 178 to 188 | `Connection::query` | it starts in `SimpleState::Sent` |
| 194 to 199 | `Connection::extended` | it starts in `ExtendedState::Awaiting(0)`. The caller has to make `requests` fit `bytes` |
| 205 to 211 | `Connection::idle` | it starts in `IdleState::IdleReady`, and puts the timeout back |

The program `pglive` is unproved too: all of `pglive/`, and `tools/pglive/run.sh`. So is everything below: `std`, the
operating system's random bytes, and its sockets.

## Limits

- No TLS, no channel binding, no Unix sockets, no CancelRequest, no COPY, no GSSAPI, and no method but SCRAM-SHA-256.
- A server that asks for no password, a password in clear or MD5 is refused. There is no setting for that.
- Connecting and writing have no timeout. `timeout` is for each read, not for a whole query.
- A batch is written to its end before anything is read. If the batch and its answers are both larger than the buffers
  of the connection, both sides can wait for each other. The largest batch that was tried has 65,535 parameters, and
  gets a short answer.
- An answer is kept in memory as a whole.
- It is not made to be fast.

What the crates below do, and what a user of them will notice with a real server. Each was seen in a scenario:

| What happens | Why |
| --- | --- |
| COPY ends the connection | `pgwire` doesn't know CopyOutResponse |
| a message over 1 MiB that is not a DataRow ends the connection, also a long notice | `other` in `pgwire::DEFAULT_LIMITS` |
| a row over 64 MiB ends the connection | `data_row`, in the same place |
| a role with fewer than 4096 iterations can't log in, although PostgreSQL allows it | `min_iterations` in `scram::DEFAULT_LIMITS` |
| a password that SASLprep would change is refused by the server, and its normalized form works | see "No SASLprep" in the README of `scram` |
| the error of a deferred constraint comes after the CommandComplete | the Sync commits, so **don't count a statement as done before the ReadyForQuery** |
| a session that was ended while idle gives its error as the answer to the next query | nobody looked before. Call `idle` first |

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

## Results

All 69 scenarios passed on each version. Each compares the whole sequence of messages with the expected one, or says
what it looks at. The servers were the official images for arm64.

| Scenario | What it shows | 16.16 | 17.12 | 18.7 |
| --- | --- | --- | --- | --- |
| `login_good_password` | a session opens, and the server itself says that the method was `scram-sha-256` | pass | pass | pass |
| `login_wrong_password` | refused with 28P01, after the client's proof | pass | pass | pass |
| `login_unknown_user` | the same messages as for a wrong password | pass | pass | pass |
| `login_unknown_database` | the exchange succeeds, and then the server refuses | pass | pass | pass |
| `login_password_not_ascii` | a password with `é` | pass | pass | pass |
| `login_password_that_saslprep_changes` | refused as given, and accepted in its normalized form | pass | pass | pass |
| `login_iterations_within_limits` | a role with 20,000 iterations | pass | pass | pass |
| `login_too_few_iterations` | a role with 4095 is refused by `scram`, before any proof is sent | pass | pass | pass |
| `login_no_user` | an empty name is refused before the exchange | pass | pass | pass |
| `login_with_a_warning` | a NoticeResponse during the start-up | pass | pass | pass |
| `refuses_trust` | a server that asks for nothing: no session | pass | pass | pass |
| `refuses_md5` | a server that asks for an MD5 password: no session | pass | pass | pass |
| `refuses_password` | a server that asks for the password in clear: no session | pass | pass | pass |
| `password_message_is_understood` | the server accepts `pgwire`'s PasswordMessage, on a bare socket | pass | pass | pass |
| `relay_changes_nothing` | a login through a relay, as a baseline for the next two | pass | pass | pass |
| `relay_changes_the_signature` | one changed character in the server's signature: no session | pass | pass | pass |
| `relay_drops_the_signature` | AuthenticationOk without the signature: no session | pass | pass | pass |
| `ssl_request_without_tls` | the server answers SSLRequest with `N`, and then takes a StartupMessage | pass | pass | pass |
| `negotiate_protocol_version` | the answer to version 3.9000 with an unknown option | pass | pass | pass |
| `simple_rows` | names, types, values and NULL | pass | pass | pass |
| `simple_no_rows` | a RowDescription and no row | pass | pass | pass |
| `simple_no_columns` | a row with no values | pass | pass | pass |
| `simple_column_details` | table, attribute, type, size and modifier of a column | pass | pass | pass |
| `simple_empty_text` | EmptyQueryResponse | pass | pass | pass |
| `simple_several_statements` | several results before one ReadyForQuery | pass | pass | pass |
| `simple_error_then_ready` | a syntax error, and the session goes on | pass | pass | pass |
| `simple_error_after_rows` | an error in the middle of the rows | pass | pass | pass |
| `simple_error_among_statements` | the statements after the error aren't run | pass | pass | pass |
| `simple_notice` | a notice and a warning within an answer | pass | pass | pass |
| `simple_set_reports_parameter` | a ParameterStatus within an answer | pass | pass | pass |
| `simple_bytea_is_hex` | the StartupMessage's `bytea_output=hex` wins over a server that is set to `escape` | pass | pass | pass |
| `simple_copy_is_refused` | COPY ends the connection | pass | pass | pass |
| `extended_values` | int8, int4, bool, bytea and text go there and back, with extreme values and all 256 bytes | pass | pass | pass |
| `extended_nulls` | NULL as a parameter and as a value, for each of these types | pass | pass | pass |
| `extended_binary_format` | the binary format, for some parameters and all results | pass | pass | pass |
| `extended_no_parameters` | a Bind with no values | pass | pass | pass |
| `extended_1000_parameters` | the server counts them and adds them up | pass | pass | pass |
| `extended_40000_parameters` | a count that is negative in a signed 16-bit number | pass | pass | pass |
| `extended_65535_parameters` | the most that the protocol can count | pass | pass | pass |
| `extended_65536_parameters_not_sent` | `pgwire` refuses to write one more. No server is involved | pass | pass | pass |
| `extended_describe_statement` | the parameter types that the server found, and NoData | pass | pass | pass |
| `extended_describe_portal` | the columns of a portal, and NoData | pass | pass | pass |
| `extended_empty_text` | EmptyQueryResponse in a batch | pass | pass | pass |
| `extended_error_skips_to_sync` | errors at Bind and at Execute: nothing more until the Sync's ReadyForQuery | pass | pass | pass |
| `extended_two_commands_refused` | an error at Parse | pass | pass | pass |
| `extended_named_statement_reused` | a statement outlives its Sync until it is closed. To close what isn't there is no error | pass | pass | pass |
| `extended_flush` | Flush has no answer of its own | pass | pass | pass |
| `portal_limit_in_one_batch` | PortalSuspended, and the same portal goes on | pass | pass | pass |
| `portal_limit_met_exactly` | a limit that is just the number of rows suspends too | pass | pass | pass |
| `transaction_commit` | the statuses `T` and `I`, and another session sees the row only after the COMMIT | pass | pass | pass |
| `transaction_rollback` | and here the row is gone | pass | pass | pass |
| `transaction_error_gives_status_e` | the status `E`, until the transaction is ended | pass | pass | pass |
| `transaction_deferred_constraint` | the COMMIT itself fails | pass | pass | pass |
| `transaction_deferred_constraint_at_sync` | the error comes after the CommandComplete, in answer to the Sync | pass | pass | pass |
| `portal_limit_across_syncs` | in a transaction a portal outlives a Sync | pass | pass | pass |
| `portal_gone_after_sync` | outside of one it doesn't | pass | pass | pass |
| `idle_is_quiet` | nothing comes, and the session still works | pass | pass | pass |
| `notify_between_queries` | two notifications while idle | pass | pass | pass |
| `notify_before_an_answer` | a notification ahead of the answer, for both protocols | pass | pass | pass |
| `notify_oneself` | a notification within an answer, with the session's own process number | pass | pass | pass |
| `terminated_while_idle` | a FATAL error while idle ends the session | pass | pass | pass |
| `terminated_during_a_query` | a FATAL error in an answer, and then the end of the stream | pass | pass | pass |
| `terminated_then_a_query` | a query on a session that the server ended before | pass | pass | pass |
| `idle_session_timeout` | the server ends the session after a silence | pass | pass | pass |
| `terminate_closes` | Terminate has no answer but the end of the stream | pass | pass | pass |
| `limit_largest_row` | a DataRow of exactly the largest length, 64 MiB | pass | pass | pass |
| `limit_row_one_byte_over` | refused on its header | pass | pass | pass |
| `limit_long_notice` | a notice of 1,000,000 characters | pass | pass | pass |
| `limit_notice_over` | one of 1,048,576 characters ends the connection | pass | pass | pass |

`idle_step`, the start-up and both query machines followed every message of the three servers, and no disagreement with
the specifications of `pgwire` or `scram` was found. That is evidence for these exchanges and no others.

### Does the check notice a mistake?

A specification that is wrong in the same way as its code is still proved. To see whether the scenarios notice that, two
copies of `pgwire` were changed, the code and the specification together. Both copies build, with all their proofs. Each
was run on PostgreSQL 18:

| Changed | Scenarios that failed |
| --- | --- |
| `bytea_output=escape` instead of `hex`, `S` and `P` swapped in Describe and Close, and no NotificationResponse while idle | 25 of 69 |
| only the last of these | `notify_between_queries` |

To check the proofs, one line in each of 30 functions was changed, and the build refused every one. A copy in which the
code and the specification both take a wrong signature for a good one is refused by `verified_by_signature`.

### What was not checked

- TLS, and so `SCRAM-SHA-256-PLUS` and channel binding.
- CancelRequest, and whether the secret key of BackendKeyData is right.
- The answer to an MD5 request. The client refuses it, and nothing sends one.
- `e=` in the server's last message, as PostgreSQL sends an ErrorResponse instead.
- COPY, GSSAPI, SSPI, replication and function calls. `pgwire` has none of them.
- Other versions, servers built in other ways, and connection poolers.
- A slow or broken network. Messages arrive in pieces here only as the system happens to cut them.
