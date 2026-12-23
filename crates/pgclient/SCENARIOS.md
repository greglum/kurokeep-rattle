# What pglive found

All 257 scenarios passed on each version. 79 of the 257 are scenarios that ran without TLS, and once more over TLS.

Each compares the whole sequence of messages with the expected one, or says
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
  second longer. The first one may also take twice as long as it takes to write out the 32 MiB of its query, which is
  measured just before. The deadline doesn't cover that. Without it, the scenario failed once on a machine that was very
  busy, and each time when the client got a sixth of one core.
- `next_address_gets_its_time`: `localhost` has two addresses. The first has a listener that accepts nobody. With a
  timeout of 4 seconds, the login has to take at least 2, and succeed.
- `flood_ends_a_query`: the relay sends numbered notifications without a pause. One read brings 5,461 of them, and the
  timeout is 100 microseconds. The query has to end within half a second after that, and to have taken fewer than half
  of a read. The time alone would not show a missing look at the clock, since the client takes a whole read in about a
  millisecond, and looks at the clock before the next one.
- `flood_ends_idle_and_nothing_is_lost`: three calls of `idle` with a timeout of 100 ms end with `TimeUp`, each within
  half a second after that. Then the flood stops, and one more call takes the rest. Every number came once and in order,
  as many as the relay sent, and the session still works.

## Over TLS

The first 106 are the ones without TLS. **72 of them ran again over TLS**, bound to the server's certificate, and passed on
each version. The other 34 didn't: they talk to a server of another kind, to a relay or to nobody, and that part has no TLS.
They are `refuses_trust`, `refuses_md5`, `refuses_password`, `password_message_is_understood`, `relay_changes_nothing`,
`relay_changes_the_signature`, `relay_drops_the_signature`, `relay_changes_the_nonce`, `relay_says_the_server_refuses`,
`relay_lets_everybody_in`, `relay_asks_for_sasl_again`, `relay_sends_a_row_at_login`, `relay_is_ready_in_a_transaction`,
`relay_floods_the_login`, `relay_drips_the_login`, `ssl_request_without_tls`, `negotiate_protocol_version`,
`relay_narrows_a_later_portion`, `budget_refuses_a_row_on_its_header`, `timeout_of_nothing_is_refused`,
`timeout_while_connecting`, `next_address_gets_its_time`, `nobody_listens`, `deadline_is_for_the_whole_answer`,
`write_times_out`, `closed_within_a_header`, `closed_within_a_body`, `one_byte_at_a_time`, `setting_while_idle`,
`setting_before_idle`, `silence_within_a_message`, `answer_before_the_sync`, `flood_ends_a_query`,
`flood_ends_idle_and_nothing_is_lost`.

### Canceling

"TLS" says whether it ran over TLS too.

| Scenario | What it shows | 16.16 | 17.12 | 18.7 | TLS |
| --- | --- | --- | --- | --- | --- |
| `cancel_a_query` | `pg_sleep` ends with 57014, and the session goes on | pass | pass | pass | yes |
| `cancel_an_extended_query` | the same in the extended protocol | pass | pass | pass | yes |
| `cancel_after_rows` | rows came already: they stay, and then comes 57014 | pass | pass | pass | yes |
| `cancel_again_and_again` | one key works for the whole session | pass | pass | pass | yes |
| `cancel_nothing` | no query is running: nothing happens to the session or to its next query | pass | pass | pass | yes |
| `cancel_the_other_session` | only the session whose key it is | pass | pass | pass | yes |
| `cancel_without_time` | a timeout of nothing is refused | pass | pass | pass | yes |

Only over TLS:

| Scenario | What it shows | 16.16 | 17.12 | 18.7 |
| --- | --- | --- | --- | --- |
| `cancel_never_in_the_clear` | a key from a session over TLS isn't sent without it | pass | pass | pass |
| `cancel_checks_the_certificate` | with a wrong pin nothing is sent, and the query goes on | pass | pass | pass |
| `cancel_has_a_deadline` | a server that doesn't answer the second connection | pass | pass | pass |

### How TLS begins

| Scenario | What it shows | 16.16 | 17.12 | 18.7 |
| --- | --- | --- | --- | --- |
| `tls_wanted_and_not_there` | PostgreSQL itself answers `N`: no session, and nothing more is said | pass | pass | pass |
| `tls_session` | the server says that the session has TLS 1.3, and it is bound | pass | pass | pass |
| `tls_at_once` | TLS without an SSLRequest: PostgreSQL 17 and later take it, and 16 closes | pass | pass | pass |
| `tls_at_once_needs_the_protocol` | a server that doesn't choose `postgresql` is refused | pass | pass | pass |
| `tls_without_a_protocol` | after an SSLRequest it may say nothing about it, as 16 does | pass | pass | pass |
| `tls_through_a_relay` | a relay that changes nothing, as a baseline for the next ones | pass | pass | pass |
| `answer_no` | `N`: no session | pass | pass | pass |
| `answer_no_with_more` | `N` and a message | pass | pass | pass |
| `answer_error` | an ErrorResponse in place of the letter. What it says isn't given on | pass | pass | pass |
| `answer_garbage` | another protocol | pass | pass | pass |
| `answer_nothing` | the server closes | pass | pass | pass |
| `answer_with_more` | `S` and a message in the clear with it (CVE-2021-23222): no session | pass | pass | pass |
| `answer_and_more_later` | `S`, and a message in the clear when TLS has begun: TLS refuses it | pass | pass | pass |
| `answer_never_comes` | the deadline is for the answer too | pass | pass | pass |
| `handshake_never_comes` | and for the handshake | pass | pass | pass |
| `handshake_drips` | a byte now and then doesn't keep the handshake going | pass | pass | pass |
| `pin_is_wrong` | another certificate than the pinned one: no login begins | pass | pass | pass |
| `certificate_changes` | the old pin is refused after the change, and the new one works | pass | pass | pass |
| `certificate_cannot_be_read` | accepted by the judge, but of version 1, which x509 refuses | pass | pass | pass |
| `server_wants_tls` | `hostssl` only: 28000 in the clear, and a session with TLS | pass | pass | pass |
| `server_wants_no_tls` | `hostnossl` only: 28000 with TLS, and a session in the clear | pass | pass | pass |
| `tls_and_a_password_in_clear` | the server asks for the password in clear, and doesn't get it over TLS either | pass | pass | pass |
| `tls_and_md5` | the server asks for an MD5 password: no session | pass | pass | pass |
| `tls_and_trust` | the server asks for nothing: no session | pass | pass | pass |
| `client_certificate_is_not_needed` | with `ssl_ca_file` the server asks for one. It gets an empty answer, and goes on | pass | pass | pass |
| `client_certificate_is_demanded` | `clientcert=verify-ca` for this role: 28000, and no password is asked for | pass | pass | pass |

### Binding, and somebody in the middle

| Scenario | What it shows | 16.16 | 17.12 | 18.7 |
| --- | --- | --- | --- | --- |
| `bound_rsa_sha256` | SCRAM-SHA-256-PLUS with the hash SHA-256 of the certificate | pass | pass | pass |
| `bound_rsa_sha384` | signed with SHA-384, so that is the hash | pass | pass | pass |
| `bound_rsa_sha512` | the same with SHA-512 | pass | pass | pass |
| `bound_rsa_sha1` | signed with SHA-1, and the hash is SHA-256 | pass | pass | pass |
| `bound_rsa_md5` | signed with MD5, and the hash is SHA-256 | pass | pass | pass |
| `bound_pss_sha256` | signed with RSASSA-PSS and SHA-256 | pass | pass | pass |
| `bound_pss_sha384` | signed with RSASSA-PSS and SHA-384 | pass | pass | pass |
| `bound_p256_sha256` | an ECDSA certificate | pass | pass | pass |
| `bound_p256_sha512` | a P-256 key, and signed with SHA-512 | pass | pass | pass |
| `bound_p256_sha1` | signed with ECDSA and SHA-1, and the hash is SHA-256 | pass | pass | pass |
| `bound_p384_sha384` | a P-384 key | pass | pass | pass |
| `bound_chain` | two certificates: the hash is the one of the leaf, by the signature on the leaf | pass | pass | pass |
| `unbound_ed25519` | no hash is defined, so binding is refused, and never dropped silently | pass | pass | pass |
| `unbound_p256_sha224` | SHA-224 isn't known here: refused in the same way | pass | pass | pass |
| `unbound_pss_long_salt` | a salt that x509 doesn't take: refused in the same way | pass | pass | pass |
| `forced_ed25519` | the server itself has no hash for Ed25519 either, and gives up with XX000 | pass | pass | pass |
| `forced_pss_long_salt` | the server takes the SHA-256 here, so this client is stricter than it | pass | pass | pass |
| `forced_wrong_algorithm` | SHA-256 of a certificate that is signed with SHA-384: refused with 28000 | pass | pass | pass |
| `never_bound` | with binding turned off, a session that isn't bound | pass | pass | pass |
| `binding_is_the_default_choice` | `PreferBound` is bound if the server offers it | pass | pass | pass |
| `man_passes_a_plain_login` | a man in the middle, and nothing that would find him: he reads everything | pass | pass | pass |
| `man_found_by_binding` | the same man, and binding is required: the server refuses with 28000 | pass | pass | pass |
| `man_found_if_binding_is_preferred` | and also if it is preferred | pass | pass | pass |
| `man_takes_binding_off_the_list` | the client says that it wasn't offered, and the server refuses with 28000 before any proof | pass | pass | pass |
| `man_takes_binding_that_is_required` | no session, and no proof is sent | pass | pass | pass |
| `man_with_a_certificate_without_a_hash` | no way to make the client go on without binding | pass | pass | pass |
| `man_found_by_the_pin` | the man has another certificate, so nothing is said to him | pass | pass | pass |

The man in the middle has a certificate of his own, ends the client's TLS, and passes on all that is said over another TLS
connection with the server. `man_passes_a_plain_login` shows that he works: without a pin and without binding, the session goes
through him, and he reads everything.

### Waiting, much data, and ends

| Scenario | What it shows | 16.16 | 17.12 | 18.7 |
| --- | --- | --- | --- | --- |
| `tls_idle` | silence isn't a failure, five times in a row, and the session still works | pass | pass | pass |
| `tls_half_a_record` | half a record comes while `idle` waits: that is silence, and nothing of it is lost | pass | pass | pass |
| `tls_timeout` | a query takes too long, and then the connection takes no other | pass | pass | pass |
| `tls_write_times_out` | the server's side stops reading within a long query: timed out, and closed | pass | pass | pass |
| `tls_long_query` | a query of 3,000,000 characters, so many records from the client | pass | pass | pass |
| `tls_large_answer` | 16,384 rows of 1,024 bytes, each looked at | pass | pass | pass |
| `tls_terminate` | Terminate, and the stream ends | pass | pass | pass |
| `tls_backend_is_killed` | the server's process is gone within an answer: the connection is closed, and nothing looks finished | pass | pass | pass |
| `tls_restart_in_a_query` | the server shuts down and starts again within a query | pass | pass | pass |

### What PostgreSQL does with each certificate

| The certificate is signed with | This client | PostgreSQL 16, 17 and 18 |
| --- | --- | --- |
| RSA or ECDSA, with SHA-1 or SHA-256, or RSA with MD5 | SHA-256 | the same |
| RSA or ECDSA with SHA-384 or SHA-512 | the hash of the signature | the same |
| RSASSA-PSS with SHA-256 or SHA-384, and a salt as long as the hash | the hash in the parameters | the same |
| RSASSA-PSS with SHA-256 and the longest salt | no binding, since `x509` doesn't read the parameters | takes the SHA-256 |
| Ed25519 | no binding | **offers it all the same**, and after the client's proof fails with XX000 |
| ECDSA with SHA-224 | no binding | offers it. What it would take was not tried, since `scram` takes no hash of 28 bytes |

So with an Ed25519 certificate no login can be bound, with this client or another. PostgreSQL offers binding on every connection
with TLS, so `PreferBound` finds no way there either. Use another certificate, or `NeverBound` and a judge that you trust.

### What a server sends when it asks for a client certificate

It does as soon as `ssl_ca_file` is set, also if no rule in `pg_hba.conf` needs a certificate. `openssl s_client -trace` showed
it on the three versions, with the same content. After the EncryptedExtensions comes a CertificateRequest with an empty context
and three extensions: `signature_algorithms`, `compress_certificate`, and `certificate_authorities` with the names in that file.
Then come the Certificate, CertificateVerify and Finished as always.

The answer of a client without a certificate goes before its Finished, under the handshake keys: a Certificate message with
the same context, which is empty, and an empty list, so the bytes `0b 00 00 04 00 00 00 00`. There is no CertificateVerify after
it, and the message counts for the transcript of the client's Finished (RFC 8446, sections 4.4.2 and 4.4.4). With that answer,
from `psql` and from `handshake`, each version opened the session. If the role needs a certificate (`clientcert=verify-ca`), the
TLS handshake is completed all the same, and then the server refuses with 28000 before it asks for a password.

### How long it takes

Over TLS, 16 MiB of rows took 2.5 to 5.4 seconds on this machine, and 0.07 to 0.12 seconds in the clear.
A fourth of that took about a fourth of the time. Where the time goes was not measured. A row of 64 MiB didn't fit into 20 seconds in one run, so over TLS set a
timeout that allows for the largest answer. Here it is 90 seconds.

### What was not driven

- A server that answers the SSLRequest with an error by itself. It does that if it can't start a process, so the relay says it.
- A server that chooses another protocol than `postgresql`. Only a server that chooses none is there.
- Bytes in the clear that come within the same read as the `S`, but from a real attacker on the network. The relay sends both in
  one write, over the loopback interface.
- A clock that fails, and a write that is cut in the middle by a signal.
- The relays of `strangers.rs`, `flood.rs` and `faults.rs` over TLS. They would need the keys of the connection.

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

For TLS, copies of this crate were changed in these ways. The live ones ran on PostgreSQL 18:

| Changed | What noticed it |
| --- | --- |
| over TLS, if the certificate has no hash, `PreferBound` takes the plain exchange: the code and its specification | the build is refused at `Channels.no_silent_fallback` |
| the second byte after the `S` is not looked at: the code and its specification | the build is refused at `Seals.only_the_letter`. With that theorem taken out it builds, and `answer_with_more` fails |
| SHA-256 for a certificate that is signed with RSA and SHA-512: the code and its specification | it builds, and `bound_rsa_sha512` fails with 28000. No theorem says which hash is right, so this rests on the specification and on the servers |
| the hash of the last certificate in the place of the first, in the shell | it builds, and `bound_chain` fails with 28000. This change also lost the reason for a refusal, so the four scenarios with a wrong pin gave another fault. They still gave no session |

## What was not checked

- Certificates that a chain of authorities vouches for. There is no judge for that yet.
- A client that has a certificate. This one never has.
- A server with TLS 1.2 only. `handshake` has TLS 1.3 alone.
- The answer to an MD5 request. The client refuses it, and nothing sends one.
- COPY into the server. The one out of it is refused, and there is a scenario for that.
- GSSAPI, SSPI, replication and function calls. `pgwire` has none of them.
- A slow name server, and a read that a signal interrupts. What is done after an interrupted read is proved, but no
  scenario makes one happen.
- How much memory an answer takes.
- Other versions, other processors, servers built in other ways, and connection poolers.
