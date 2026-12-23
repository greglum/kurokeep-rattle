# tlslive

`run.sh` checks [tlslink](../../crates/tlslink), and with it [handshake](../../crates/handshake) and
[tls13](../../crates/tls13), against the TLS servers of OpenSSL and GnuTLS.

```
tools/tlslive/run.sh                    # everything
tools/tlslive/run.sh update tickets     # only scenarios with one of these words in their name
tools/tlslive/run.sh --hello name_      # and show the ClientHello as s_server decodes it
```

It exits with 0 only if every scenario passed. A run that stopped early counts as failed, and so does a run without a scenario.

**The client here doesn't validate certificates.** It accepts the server's certificate only if its DER is the same, byte for
byte, as the one that the script made (pinning), and leaves the key to `Pending::answer`. No chain, name or date is checked. A
real caller has to do that: see "What a join with x509 must do" in the README of `tlslink`.

## What it does

1. It builds the client in [client](client) in the development container, and copies it and [driver](driver) to a new folder in
   the container's `/tmp`.
2. `driver/main.py` makes new keys and certificates with `openssl req`. No key is kept in this repository.
3. Four scenarios run at a time. Each starts its own server on 127.0.0.1 and its own client. The client takes commands on its
   standard input, and answers each with one line, so that a scenario says when each call is made.
4. It looks at both ends: at what the client answered, and at what the server says that it saw. For OpenSSL that is the trace of
   `s_server`, with every record decrypted, and for GnuTLS its log. A scenario about a KeyUpdate fails if the server saw none.
5. It stops what it started, and removes its folder, also after a failure or Ctrl-C.

The servers are `openssl s_server` 3.0.13 and the system's `libgnutls.so.30` 3.8.3, which
[gnutls_server.py](driver/gnutls_server.py) calls. Python's own `ssl` isn't used, since it is OpenSSL again.

## What it needs

Docker, with the development container of `tools/dev` running. In it are `openssl`, `python3` and `libgnutls.so.30`, and nothing is
fetched.

| Variable | Default | |
| --- | --- | --- |
| `DOCKER_CONTEXT` | `colima-rattle` | the Docker context |
| `TLSLIVE_DEV_CONTAINER` | `rattle-dev` | the development container |
| `TLSLIVE_WORKSPACE` | `/work/kurokeep-rattle` | this repository, in that container |
| `TLSLIVE_QUEUE` | none | a command to run the build under, such as a queue for heavy jobs |

With the program built, a run took about a minute.

## Scenarios

There are 128, and all of them pass.

| Scenarios | What happens |
| --- | --- |
| `openssl_SUITE_GROUP_KEY`, 24 | a whole exchange: each of the 3 suites, with x25519 and secp256r1, with a key for RSA, P-256, P-384 and Ed25519. A request, a response, and a clean close both ways |
| `gnutls_SUITE_GROUP_KEY`, 24 | the same |
| `retry_with_a_cookie`, `retry_with_a_cookie_and_a_group` | HelloRetryRequest with a cookie |
| `no_group_in_common` | the server has only P-384 and sends alert 40 |
| `session_id_modes` | a session id of 32 bytes and none, with and without HelloRetryRequest |
| `protocol_*`, `no_protocol_in_common`, `gnutls_protocol_postgresql` | ALPN: `http/1.1`, `postgresql`, the second choice, none offered, none picked, and none in common, which is alert 120 |
| `name_*`, `address_without_a_name` | a name that the server doesn't know, one that picks its other certificate, one that it refuses with alert 112, and no name |
| `openssl_large*`, `gnutls_large*` | 4 MiB in each direction, in records of 512, 1000, 1500 and 16,384 bytes and with padding, and in turns. With `padded_to_the_limit` each record of the server has data and zeros up to the most that a record may hold |
| `openssl_small_writes` | 3000 writes of 7 bytes |
| `*_keys` | KeyUpdate by the server, by the client, and by both at once, with data both ways after each |
| `data_with_the_finished_of_the_server` | the server sends data right after its Finished and then nothing more, and all of it is there before the verdict |
| `tickets_*` | 0, 2 and 32 session tickets, and 33, which are too many |
| `*_has_only_tls12`, `server_hello_of_tls12`, `server_without_tls` | servers without TLS 1.3 |
| `*_not_pinned` | another certificate than the pinned one. The server gets alert 42 |
| `*_asks_for_a_certificate*` | the server asks for a client certificate, with and without names of authorities, and after a HelloRetryRequest. It gets an empty Certificate and a Finished and nothing between them, and then data goes both ways |
| `*_demands_a_certificate` | the server goes on only with a certificate. The handshake is complete for the client, and the first read gives the server's alert, 116 |
| `chain_of_four_certificates` | the client has all four, in the order in which they were sent |
| `chain_of_the_largest_size`, `chain_that_is_too_large` | a Certificate message with a body of 131,072 bytes, and one with 131,073, which is refused with alert 80 |
| `verdict_with_the_key_of_another_certificate` | `Pending::judge` with a key that isn't the server's: alert 51. `Pending::answer`, which all other scenarios use, takes no key |
| `begin_after_a_preamble_*` | the client sends PostgreSQL's SSLRequest in the clear, reads the byte `S`, and gives the socket to `tlslink::begin`. Then come TLS, data both ways, and `leaf()` |
| `fatal_alert_*`, `user_canceled_*` | an alert between two pieces of data. What came before it is read first. After a fatal one each call says that the link is over |
| `client_closes_first`, `server_closes_first` | one side closes, and the other one still sends 100,000 bytes, which arrive |
| `empty_write` | it sends nothing, and after `close` it is refused like any other write |
| `reset_during_a_large_write` | the connection is reset while the client waits to send more |
| `stalled_answer_to_a_key_update` | the server asks for new keys again and again and reads none of the answers, so in the end a `read` can't send one |
| `flood_of_empty_records`, `flood_of_key_updates` | 32 empty records and 8 KeyUpdates in a row are allowed, and one more is refused with alert 10 |
| `server_key_of_another_kind` | a server with a key for P-521 |
| `cut_*`, `server_killed`, `reset_by_the_server`, `closed_at_once` | streams that end without close_notify: after a response, and at 12 places in the handshake |
| `nothing_listens`, `bad_questions`, `zero_timeouts` | calls that fail before anything is sent |
| `connection_not_accepted`, `server_says_nothing`, `server_stops_*`, `server_sends_slowly`, `server_does_not_read` | each call ends at its deadline. How that is measured is said below |
| `one_byte_at_a_time`, `quiet_link` | a server whose bytes come one at a time, and one that is silent for a while |

### What to know about them

- The client sends a key share for x25519 alone. So **each exchange with secp256r1 is also one with HelloRetryRequest**, and there is
  none with secp256r1 without it.
- `s_server -stateless` takes no change_cipher_spec before the second ClientHello, so `s_client` can't connect to it as it is
  either. The two scenarios with a cookie use a client without a session id, which sends none. A cookie together with a session id
  is not tested.
- **How a deadline is measured.** The client measures each call itself. Seen from the driver, the first call would seem to take
  as long as the client takes to start as well, and on a busy machine that was between 0.1 and 4.9 seconds. The client also
  reads from the kernel (`/proc/thread-self/schedstat`) how much of that time it was ready to run and got no processor. A call
  has to take at least as long as was allowed, but for 10 ms, since the kernel may wake a waiting read up to one of its ticks
  early. And it may take at most 0.3 seconds more, not counting the time without a processor.
- A server that demands a certificate sends its alert after the client is done with the handshake, so the client sees it at its
  first read.
- GnuTLS that has only TLS 1.2 answers alert 40 and not 70. It doesn't look at `supported_versions` then, and finds no suite.

- In one pass over all scenarios the servers' own logs were searched for errors and for fatal alerts. There were some only in
  scenarios that are about a refusal, a cut or a deadline.

### What isn't tested

- **Other implementations** than these two, and real servers on a network. The container has no network.
- **A chain of signatures.** Each certificate is signed by its own key. The chains here are only sent and shown to the caller,
  and nobody validates them.
- **A request for a certificate after the handshake.** Neither server sends one to a client that doesn't offer to answer it. The
  refusal is tested in `handshake`.
- **P-521, Ed448 and RSA-PSS keys** as keys of the server. The client doesn't offer schemes for them.
- **A middlebox.** Only the change_cipher_spec records that are meant for one are seen.
- **Failure of the clock and of the random bytes.** They can't be brought about from outside.
- **Wrong servers.** Apart from the few cut or made-up answers here, both servers follow the rules. Wrong messages are tested in
  `handshake` itself.

This script, its driver and its client are not proved, and the two servers are used as they are.
