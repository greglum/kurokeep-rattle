# scram

The client's side of SCRAM-SHA-256 and SCRAM-SHA-256-PLUS, as PostgreSQL uses them (RFC 5802 with the hash function of
RFC 7677). It logs in with a password without sending it, checks that the server knows the password's keys too, and can
tie the login to the server's TLS certificate.

It does no IO and makes no random numbers. Messages are byte strings: `pgwire` carries them as SASL data. The
server's side is not here.

## Functions

| Function | What it does |
| --- | --- |
| `choose_binding(offered, transport, policy)` | how to run the exchange on this connection: a `Binding`, or a `Refusal` |
| `mechanism_of(binding)` | the name of the mechanism that goes with it |
| `offers_binding(offered)` | whether `SCRAM-SHA-256-PLUS` is among these names. `choose_binding` asks this itself |
| `is_nonce(text)`, `is_user(text)` | whether `start` takes this nonce and this name |
| `is_binding(binding)` | whether `start_bound` takes this binding: a hash must have 32, 48 or 64 bytes. All that `choose_binding` returns pass |
| `start_bound(user, client_nonce, binding)` | the state `StartedBound`, and the client's first message |
| `respond_bound(state, password, server_first, limits)` | reads the server's first message: the state `Answered`, and the client's last message |
| `finish(state, server_last)` | checks the server's last message, for both kinds of exchange |
| `choose_mechanism(offered)` | without channel binding: `SCRAM-SHA-256` if the server offers it, or else `NoMechanism` |
| `start(user, client_nonce)`, `respond(...)` | the same exchange, always with the flag `n` |

**The server is not authenticated before `finish` returns `Ok`.** Send no query and believe nothing before that.
After any error, close the connection.

`respond`, `respond_bound` and `finish` take the state by value, so one nonce can't be used for two answers.

## How to use it with pgwire

1. Collect the mechanism names of AuthenticationSASL as slices of the input, and call `choose_binding`. See "Channel
   binding" for the other two arguments.
2. Make a nonce: at least 18 random bytes from the operating system, in base64. **Make a new one for each
   exchange.** With a nonce that was used before, a recorded server can be replayed. This crate can't check that.
3. Call `start_bound` with the binding. Its `requires` ask for `is_user(user)`, `is_nonce(client_nonce)` and
   `is_binding(binding)`, so call these first where the checker can't see that they hold. PostgreSQL ignores the name here and takes the one of the StartupMessage, so `b""` will do.
4. Send the bytes with `pgwire::sasl_initial_response`, under the name that `mechanism_of` returns.
5. Give the data of AuthenticationSASLContinue to `respond_bound`, and send the answer with `pgwire::sasl_response`.
6. Give the data of AuthenticationSASLFinal to `finish`.
7. Refuse AuthenticationOk without that step. `pgwire` has `Policy::RequireSasl` for it.

## Limits

| | Default | Why |
| --- | --- | --- |
| `min_iterations` | 4096 | RFC 7677, section 4, asks for at least this, and it is PostgreSQL's default |
| `max_iterations` | 600,000 | the server chooses the count, and each iteration costs the client time |

A low count helps whoever sees an exchange, or poses as the server, to test guesses of the password. A high count
lets a server keep the client busy before it proved anything. 600,000 is far above PostgreSQL's default. By the
measurement in the README of `kdf`, in its test program, it takes about 0.7 seconds of one core. That is an estimate
and was not measured here. If the server is set to a higher `scram_iterations`, give `respond` other limits.

A count of 2^32 or more is refused with any limits. The client runs PBKDF2 only after all checks of the message passed.
The length of a message is not limited here: `pgwire` limits it.

## What it promises

Every function is total: it ends on every input and cannot panic. Each returns exactly the definition with its name
in `specs/`, errors included. That is the part to read and trust:

| File | What it defines |
| --- | --- |
| [Syntax.antt](specs/Syntax.antt) | characters, numbers, escaped names, and attributes between commas |
| [Messages.antt](specs/Messages.antt) | the four messages, and what is refused |
| [Keys.antt](specs/Keys.antt) | the keys, the proof and the signature, with `hmac`, `pbkdf2` and `sha256` of the other crates |
| [Exchange.antt](specs/Exchange.antt) | the three steps, and the choice of the mechanism, without channel binding |
| [Binding.antt](specs/Binding.antt) | the same with channel binding |

These theorems are proved about the definitions, in `lemmas/`:

| Theorem | It says |
| --- | --- |
| `Theorems.finish_only`, `Theorems.finish_right` | `finish` answers `Ok` for `v=` and the base64 of the expected signature, and for nothing else |
| `Theorems.authenticated` | if `respond` answered and `finish` said `Ok`, the server's last message has the ServerSignature of the RFC for this password, name and nonce, and for the server's first message as it was received |
| `Theorems.client_final_is` | the client's last message, written out: the name, the nonce, the password and the server's first message determine it |
| `Theorems.nonce_extends` | the nonce of an accepted message is the client's with at least one more character |
| `Theorems.nonce_refused` | a message with any other well-formed nonce is refused, whatever follows it. `nonce_extends` covers every message |
| `Theorems.read_is` | an accepted message is `r=`, `s=`, `i=` in this order, and passed every check |
| `Accepts.accepts` | a message of that form, with a count within the limits, is accepted |
| `Signature.signatures_compared` | to compare the decoded signatures, as the code does, is to compare the messages |
| `Accepts.escape_no_comma` | an escaped name has no comma, so a name can't add an attribute |
| `Bound.authenticated_end_point` | `authenticated` for a bound exchange: what the server signed has a `c=` with the base64 of `p=tls-server-end-point,,` and exactly the caller's hash |
| `Bound.client_final_end_point` | the client's last message in a bound exchange, written out |
| `Bound.input_carried`, `Bound.hash_determined` | whoever decodes `c=` reads that hash, and two hashes never give the same `c=` |
| `Bound.authenticated_not_offered` | the same for the flag `y`: `c=eSws` |
| `Bound.first_unsupported`, `Bound.respond_unsupported` | with the flag `n`, `start_bound` and `respond_bound` do what `start` and `respond` do |
| `Choice.required_is_bound` | with `RequireBinding`, whatever is offered and on any connection, the answer is a refusal or the exchange that is bound to the caller's hash, which has 32, 48 or 64 bytes, under the name `SCRAM-SHA-256-PLUS` |
| `Choice.bad_hash_refused`, `Choice.bad_hash_only` | a hash of any other length is refused as `BadCertificateHash`, whatever is offered and with either policy, and nothing else gets this answer |
| `Choice.stripped_tls_refused` | without TLS, a server that offers `SCRAM-SHA-256-PLUS` is refused with either policy |
| `Choice.hash_never_n`, `Choice.y_only_if_not_offered` | in `TlsWithBinding` the client never says `n`, whatever the hash is. On any connection it says `y` only if the server did not offer binding |
| `Faults.faults_after`, `Faults.fault_decides` | in a list of extensions, the first one with a fault decides which error it is |
| `Faults.refused_is`, `Faults.refused_right`, `Faults.refused_back` | `ServerRefused` is said for a server error in the form of the RFC, and for nothing else. The reason in it is a value without a comma |

## What is refused

In the server's first message, in the order of the checks:

| Error | When |
| --- | --- |
| `MandatoryExtension` | it starts with `m=` and a value. Without a value it is `Malformed` |
| `Malformed` | it is not `r=...,s=...,i=...` in this order, the nonce is empty or has a character that is not printable ASCII, or the count is not a decimal number without leading zeros. So a count of 0 is refused here, and so is an `m=` between the three |
| `Malformed`, `MandatoryExtension` | one of the attributes after the count has a fault, as below |
| `NonceMismatch` | the nonce is not the client's with something after it |
| `BadSalt` | the salt is not strict base64 with padding, or is empty |
| `TooFewIterations`, `TooManyIterations` | the count is outside the limits |

The attributes after the count are judged one by one, in the order of the message, and the first fault counts. An
attribute is `Malformed` if it is not a letter, `=` and a value, where a value is at least one character, and UTF-8
without a zero byte. A comma always ends the attribute, so a value never has one. If it has that form, it is
a `MandatoryExtension` if its name is `m`, and `Malformed` if its name is another one that the RFC already uses. So
`m=x` before a broken attribute is a `MandatoryExtension`, and after it `Malformed`.

Other extensions after the count are allowed and ignored, as the RFC asks. They are part of what both sides sign.

In the server's last message:

| Error | When |
| --- | --- |
| `WrongSignature` | it starts with `v=` and is not the expected message. Anything after the right signature counts too |
| `ServerRefused(reason)` | it is `e=` and a value, and what follows it has no fault. A reason that the RFC doesn't name is `OtherError` |
| `Malformed`, `MandatoryExtension` | it starts with `e=`, and an attribute after the reason has one of the faults above |
| `Malformed` | anything else, also an `e=` with an empty reason or one that is not text |

The RFC would allow extensions after the signature, and an empty salt. PostgreSQL sends neither.

## Channel binding

Without channel binding, an exchange says nothing about the TLS connection that it runs in. Somebody in the middle who
gets the client to accept another certificate, or to do without TLS, can pass the messages on, and has the session after
the login. With it, both sides sign a hash of the server's certificate, and the login fails if they saw different ones.

What the caller must do:

1. **Require TLS.** Send no SASL message on a plaintext connection, and don't fall back to one if the server refuses TLS.
2. Verify the certificate's chain and the host name. Channel binding does not replace that.
3. Give the hash of the server's certificate, as RFC 5929, section 4.1, defines it, in `Transport::TlsWithBinding`. It is
   the hash of the certificate's bytes as they came in the server's Certificate message. The hash function is that of the
   certificate's own signature, with SHA-256 in the place of MD5 and SHA-1. **This crate can't check the hash.** It only
   checks the length: 32 bytes (SHA-256), 48 (SHA-384) or 64 (SHA-512). Any other length, also an empty hash, is
   `BadCertificateHash` with either policy. The client never goes on without binding because of a bad hash.
4. Use `BindingPolicy::RequireBinding` if the server is known to support it. PostgreSQL has it since version
   11, in builds with TLS.
5. If there is no such hash, say `Transport::Tls`. RFC 5929 leaves it undefined for a certificate "if the
   certificate's signatureAlgorithm uses no hash functions or uses multiple hash functions". Then `RequireBinding`
   refuses. The same goes for a certificate that is signed with SHA-224, whose hash of 28 bytes is not taken here.

What `choose_binding` answers, by what is offered:

| Connection | `-PLUS`, with or without the plain one | only `SCRAM-SHA-256`, `RequireBinding` | only `SCRAM-SHA-256`, `AllowUnbound` |
| --- | --- | --- | --- |
| `TlsWithBinding`, hash of 32, 48 or 64 bytes | bound, `p` | `BindingUnavailable` | not bound, `y` |
| `TlsWithBinding`, any other hash | `BadCertificateHash` | `BadCertificateHash` | `BadCertificateHash` |
| `Tls` | see below | `BindingUnavailable` | not bound, `y` |
| `Plaintext` | `PlusWithoutTls` | `BindingUnavailable` | not bound, `n` |

With `Tls` and both offered, it is `BindingUnavailable` or an exchange with `n`, by the policy. Where the server offers
nothing that can be used, it is `NoSharedMechanism`. With `Tls` that is also so if only `-PLUS` is offered. The
length of the hash is checked first, so `BadCertificateHash` is the answer even where the server offers nothing.

These are the rules of RFC 5802 that the table follows. Section 6:

> - If the client supports channel binding and the server does not appear to (i.e., the client did not see the -PLUS name
>   advertised by the server), then the client MUST NOT use an "n" gs2-cbind-flag.
> - Clients that support mechanism negotiation and channel binding MUST use a "p" gs2-cbind-flag when the server offers
>   the PLUS-variant of the desired GS2 mechanism.
> - If the client does not support channel binding, then it MUST use an "n" gs2-cbind-flag. Conversely, if the client
>   requires the use of channel binding then it MUST use a "p" gs2-cbind-flag. [...]
> - Upon receipt of the client-first message, the server checks the channel binding flag (gs2-cbind-flag).
>   - If the flag is set to "y" and the server supports channel binding, the server MUST fail authentication. This is
>     because if the client sets the channel binding flag to "y", then the client must have believed that the server did
>     not support channel binding -- if the server did in fact support channel binding, then this is an indication that
>     there has been a downgrade attack (e.g., an attacker changed the server's mechanism list to exclude the -PLUS
>     suffixed SCRAM mechanism name(s)).

And section 5.1, on what `c=` holds:

> - the GS2 header from the client's first message (recall that the GS2 header contains a channel binding flag and an
>   optional authzid). This header is going to include channel binding type prefix (see [RFC5056]), if and only if the
>   client is using channel binding;
> - followed by the external channel's channel binding data, if and only if the client is using channel binding.

So over TLS, if the server does not offer `-PLUS`, this client says `y`. It does so with `Tls` too, where it has no hash
to bind to. The reason is what `y` does: a server that does support binding refuses it, and so finds out that somebody
took `-PLUS` off its offer. An `n` would hide that.

The client says `n` in two cases. With `Tls`, if the server offers `-PLUS`: the client did see the offer, the
server would refuse a `y`, and there is no hash for a `p`. And without TLS, where there is nothing to bind to.

What each answer protects from, given that the attacker doesn't know the password's keys:

| Exchange | Protection |
| --- | --- |
| bound, `p` | A login that was passed on over a TLS connection with another certificate fails. This binds to the certificate, and not to the one connection: whoever has the server's private key is not kept out |
| not bound, `y` | A server that supports binding has to refuse it (RFC 5802, section 6). So it shows that somebody took `-PLUS` off the list. If the server really has no binding, there is no protection from somebody in the middle |
| not bound, `n` | None. Only the checks of the certificate protect the connection, and without TLS nothing does |

Without TLS, a server that offers `-PLUS` is refused, since servers offer it only over TLS. That is only a hint: an
attacker can take the name off the list as well. **Only the caller can insist on TLS.** `RequireBinding` does so too,
because it never allows an exchange that isn't bound.

`tls-unique` and `tls-exporter` are not supported. `start` and `respond` always say `n`, so over TLS prefer the functions
with channel binding.

## No SASLprep

RFC 5802 wants names and passwords normalized with SASLprep (RFC 4013) first. Section 2.2 says that "implementations MUST
either implement SASLprep or disallow use of non US-ASCII Unicode codepoints". **This crate does neither, so it does not
meet that requirement.** It takes the bytes as they are, to work with what PostgreSQL accepts: any password, also one
that is not UTF-8.

- For passwords of printable ASCII characters nothing changes.
- Some other passwords would be changed by SASLprep, for example ones with a no-break space, a soft hyphen or a
  compatibility character such as a ligature. For these the client computes other keys than a server that normalized
  the password, and the login fails with a wrong password. Normalize such a password before `respond`.
- An accented letter can be written in two ways that look the same. `é` is the one character U+00E9 (the bytes `c3 a9`)
  in the form NFC, and `e` with the combining accent U+0301 (`65 cc 81`) in the form NFD. SASLprep makes the first out of
  both. Here they are two different passwords. Some systems and some input methods give the second, so a password that was
  set as NFC, or by a server that normalized it, does not work if it is typed as NFD. Normalize it first.
- PostgreSQL uses the raw bytes itself when SASLprep fails, for example for bytes that are not UTF-8. These work.

No password is refused because of this, and there is no warning.

## Secrets

| Value | What it holds |
| --- | --- |
| `Started`, `StartedBound` | the name and the nonce, which are both sent in the clear, and the binding data, which are public (RFC 5929, section 4.2). Nothing secret |
| `Answered` | the signature that the server has to send. Until it is sent, whoever reads it can pose as the server in this one exchange. Neither the password nor a key made from it |

SaltedPassword, ClientKey, StoredKey and ServerKey exist while `respond` or `respond_bound` runs. **Nothing is wiped from memory**, and
the caller's password isn't either.

No branch and no index depends on a byte of the password, of a key, of the client's proof or of the expected signature.
The proof is encoded with `base64::encode_branchless`. The other functions of `base64` do branch on their input, so they
only see what goes over the wire: `finish` decodes the server's value, compares the 32 bytes with `ct::equal`, and never
encodes the expected signature. That is a property of how the source is written, and it is not proved. In the machine
code of one build with `o3`, `encode_branchless` and the place where the proof is computed were read, and have no jump
and no index that depends on the proof. The time does show the length of the password, and it grows with the iteration
count, which the server chooses within the limits.

## What is not proved

- That `specs/` says what the RFCs say. That is for the reader, and the tests check it with the example of RFC 7677.
- Anything about how strong the password is. Whoever sees an exchange can test guesses offline.
- That HMAC and SHA-256 are secure. `authenticated` is about which bytes were received, and not about who sent them.
- That the nonce is new and random.
- That the hash in the binding is that of the server's certificate, or that there is TLS where the caller says so.
- How long anything takes.

## Tests

- The example of RFC 7677, section 3, with all four messages byte for byte. It is also the one case of
  `vectors/pgwire/scram-sha256.json`. The example of RFC 5802, section 5, uses SHA-1 and does not apply.
- Refusals: each error above, and each kind of fault in a message.
- Other names, passwords, extensions and counts. A separate model in Python, with `hashlib` and `hmac`, computed these
  values first. No document publishes them.
- The RFC's last message from the server, after an exchange with another password, name, nonce or first message: refused.
- Channel binding: whole exchanges with hashes of 32, 48 and 64 bytes and with the flag `y`, a hash with one bit changed,
  each row of the table above, and hashes of eleven other lengths from 0 to 65 bytes, which are refused.
  RFC 5802, 5929, 7677 and 9266 have no example with `SCRAM-SHA-256-PLUS`, so these values come from the model too. Its server checked every one of these proofs with StoredKey alone.
