# What pglive found

All 106 scenarios passed on each version. Each compares the whole sequence of messages with the expected one, or says
what it looks at. The servers were the official images for arm64, which `tools/pglive/run.sh` pins by their digests.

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
| `relay_changes_nothing` | a login through a relay, as a baseline for the next ones | pass | pass | pass |
| `relay_changes_the_signature` | one changed character in the server's signature: no session | pass | pass | pass |
| `relay_drops_the_signature` | AuthenticationOk without the signature: no session | pass | pass | pass |
| `relay_changes_the_nonce` | a nonce that doesn't begin with the client's: no session | pass | pass | pass |
| `relay_says_the_server_refuses` | `e=` in place of the signature: no session | pass | pass | pass |
| `relay_lets_everybody_in` | AuthenticationOk right after AuthenticationSASL: no session | pass | pass | pass |
| `relay_asks_for_sasl_again` | a second round after the signature: no session | pass | pass | pass |
| `relay_sends_a_row_at_login` | a DataRow is refused on its header | pass | pass | pass |
| `relay_is_ready_in_a_transaction` | ReadyForQuery with the status `T`: no session | pass | pass | pass |
| `relay_floods_the_login` | of 300 notices, 256 are read | pass | pass | pass |
| `relay_drips_the_login` | a byte now and then doesn't keep a login going: the deadline is for all of it | pass | pass | pass |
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
| `describe_a_statement_and_run_another` | what a server says about a statement is about no row that follows | pass | pass | pass |
| `portal_limit_met_exactly` | a limit that is just the number of rows suspends too | pass | pass | pass |
| `describe_a_portal_and_run_two` | the first stops at its limit, and the second has other columns | pass | pass | pass |
| `describe_a_portal_and_fetch_in_portions` | one description, and three Executes of the portal | pass | pass | pass |
| `describe_two_portals_and_run_both` | both descriptions come first, and then the rows of each, in turns | pass | pass | pass |
| `describe_a_portal_and_bind_another` | the second Bind takes nothing from the first portal | pass | pass | pass |
| `relay_narrows_a_later_portion` | after a PortalSuspended, a row with one value too few closes the connection | pass | pass | pass |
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
| `budget_refuses_a_row_on_its_header` | of a row of 64 MiB the client reads the header, answers before more comes, and takes no more | pass | pass | pass |
| `budget_refuses_a_large_row` | a row of 32 MiB, with 1 MiB to spend | pass | pass | pass |
| `budget_is_for_idle_too` | a notification that is longer than what is left | pass | pass | pass |
| `idle_uses_up_its_budget` | with its last message taken, `idle` waits for the silence. One more closes the connection | pass | pass | pass |
| `timeout_closes_the_connection` | a query takes too long, and then the connection takes no other | pass | pass | pass |
| `timeout_of_nothing_is_refused` | for a login, for a session and for `idle` | pass | pass | pass |
| `timeout_while_connecting` | a listener that accepts nobody | pass | pass | pass |
| `next_address_gets_its_time` | a name with two addresses: nobody accepts at the first, and the second still has half of the time | pass | pass | pass |
| `nobody_listens` | the port is closed | pass | pass | pass |
| `deadline_is_for_the_whole_answer` | a byte now and then doesn't keep a query going | pass | pass | pass |
| `write_times_out` | a server that reads nothing | pass | pass | pass |
| `closed_within_a_header` | the stream ends after 3 bytes of a message | pass | pass | pass |
| `closed_within_a_body` | the stream ends one byte before the end of a message | pass | pass | pass |
| `one_byte_at_a_time` | a login, both protocols and a notice | pass | pass | pass |
| `setting_while_idle` | a ParameterStatus that comes while `idle` waits | pass | pass | pass |
| `setting_before_idle` | one that came with the ReadyForQuery. `idle` finds it among the bytes that it has | pass | pass | pass |
| `silence_within_a_message` | while idle, a message that has begun and doesn't end is no silence. It closes the connection | pass | pass | pass |
| `many_rows` | 25,000 rows in one answer, each looked at | pass | pass | pass |
| `query_over_budget` | more messages than the caller allows close the connection | pass | pass | pass |
| `query_over_budget_in_bytes` | and so do more bytes | pass | pass | pass |
| `answer_before_the_sync` | Flush alone gets the whole answer. Without it nothing comes before the Sync | pass | pass | pass |
| `flood_ends_a_query` | small messages that are here already don't keep a query going | pass | pass | pass |
| `flood_ends_idle_and_nothing_is_lost` | nor `idle`, which leaves the connection open and the other messages for the next call | pass | pass | pass |

`idle_step`, the start-up and both query machines followed every message of the three servers, and no disagreement with
the specifications of `pgwire` or `scram` was found. That is evidence for these exchanges and no others.

A real server doesn't misbehave when asked to. So a relay between the client and the server changes, delays or ends
what the server says, in the scenarios of `strangers.rs` and `flood.rs` and in some of `faults.rs`, `limits.rs` and `portals.rs`. It
cuts both directions into messages first. In `setting_while_idle` and `setting_before_idle` the message comes from the
relay too, since a server of these versions sends a ParameterStatus only just before a ReadyForQuery.

Some scenarios measure time or bytes:

- `setting_while_idle`: the message is sent 250 ms after `idle` was called, and `idle` has to take that long and the
  400 ms of silence after it.
- `budget_refuses_a_row_on_its_header`: the relay sends the header of a row of 64 MiB, waits for 250 ms, and then sends
  the row. The client has to answer before the row comes, and then to take less than 1 MiB of it. Some of it goes
  through before the kernel hears that the socket is closed.
- `write_times_out` and `silence_within_a_message`: the call may take no less than its timeout, and no more than half a
  second longer.
- `next_address_gets_its_time`: `localhost` has two addresses. The first has a listener that accepts nobody. With a
  timeout of 4 seconds, the login has to take at least 2, and succeed.
- `flood_ends_a_query`: the relay sends numbered notifications without a pause. One read brings 5,461 of them, and the
  timeout is 100 microseconds. The query has to end within half a second after that, and to have taken fewer than half
  of a read. The time alone would not show a missing look at the clock, since the client takes a whole read in about a
  millisecond, and looks at the clock before the next one.
- `flood_ends_idle_and_nothing_is_lost`: three calls of `idle` with a timeout of 100 ms end with `TimeUp`, each within
  half a second after that. Then the flood stops, and one more call takes the rest. Every number came once and in order,
  as many as the relay sent, and the session still works.

## Does the check notice a mistake?

A specification that is wrong in the same way as its code is still proved. To see whether the scenarios notice that, two
copies of `pgwire` were changed, the code and the specification together. Both copies build, with all their proofs. Each
was run on PostgreSQL 18, with the 69 scenarios that there were then. This was not done again since:

| Changed | Scenarios that failed |
| --- | --- |
| `bytea_output=escape` instead of `hex`, `S` and `P` swapped in Describe and Close, and no NotificationResponse while idle | 25 of 69 |
| only the last of these | `notify_between_queries` |

For the two scenarios with a flood, the look at the clock after each message was taken out of `converse`, and nothing
else. On PostgreSQL 18, just these two of the 106 failed. The query had taken all 5,461 messages of a read, and `idle`
ended as quiet after 595,616 messages.

## What was not checked

- TLS, and so `SCRAM-SHA-256-PLUS` and channel binding.
- CancelRequest, and whether the secret key of BackendKeyData is right.
- The answer to an MD5 request. The client refuses it, and nothing sends one.
- COPY into the server. The one out of it is refused, and there is a scenario for that.
- GSSAPI, SSPI, replication and function calls. `pgwire` has none of them.
- A slow name server, and a read that a signal interrupts. What is done after an interrupted read is proved, but no
  scenario makes one happen.
- How much memory an answer takes.
- Other versions, other processors, servers built in other ways, and connection poolers.
