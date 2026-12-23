# scram

The client's side of SCRAM-SHA-256, as PostgreSQL uses it (RFC 5802 with the hash function of RFC 7677). It logs in
with a password without sending it, and checks that the server knows the password's keys too.

It does no IO and makes no random numbers. Messages are byte strings: `pgwire` carries them as SASL data. The
server's side is not here.

## Functions

| Function | What it does |
| --- | --- |
| `choose_mechanism(offered)` | `SCRAM-SHA-256` if the server offers it, or else `NoMechanism` |
| `is_nonce(text)`, `is_user(text)` | whether `start` takes this nonce and this name |
| `start(user, client_nonce)` | the state `Started`, and the client's first message |
| `respond(state, password, server_first, limits)` | reads the server's first message: the state `Answered`, and the client's last message |
| `finish(state, server_last)` | checks the server's last message |

**The server is not authenticated before `finish` returns `Ok`.** Send no query and believe nothing before that.
After any error, close the connection.

`respond` and `finish` take the state by value, so one nonce can't be used for two answers.

## How to use it with pgwire

1. Collect the mechanism names of AuthenticationSASL as slices of the input, and call `choose_mechanism`.
2. Make a nonce: at least 18 random bytes from the operating system, in base64. **Make a new one for each
   exchange.** With a nonce that was used before, a recorded server can be replayed. This crate can't check that.
3. Call `start`. Its two `requires` ask for `is_user(user)` and `is_nonce(client_nonce)`, so call these first where the
   checker can't see that they hold. PostgreSQL ignores the name here and takes the one of the StartupMessage, so `b""` will do.
4. Send the bytes with `pgwire::sasl_initial_response`, under the name that `choose_mechanism` returned.
5. Give the data of AuthenticationSASLContinue to `respond`, and send the answer with `pgwire::sasl_response`.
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

A count of 2^32 or more is refused with any limits. `respond` runs PBKDF2 only after all checks of the message passed.
The length of a message is not limited here: `pgwire` limits it.

## What it promises

Every function is total: it ends on every input and cannot panic. Each returns exactly the definition with its name
in `specs/`, errors included. That is the part to read and trust:

| File | What it defines |
| --- | --- |
| [Syntax.antt](specs/Syntax.antt) | characters, numbers, escaped names, and attributes between commas |
| [Messages.antt](specs/Messages.antt) | the four messages, and what is refused |
| [Keys.antt](specs/Keys.antt) | the keys, the proof and the signature, with `hmac`, `pbkdf2` and `sha256` of the other crates |
| [Exchange.antt](specs/Exchange.antt) | the three steps, and the choice of the mechanism |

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

## What is refused

In the server's first message, in the order of the checks:

| Error | When |
| --- | --- |
| `MandatoryExtension` | it starts with `m=` |
| `Malformed` | it is not `r=...,s=...,i=...` in this order, the nonce is empty or has a character that is not printable ASCII, or the count is not a decimal number without leading zeros. So a count of 0 is refused here |
| `Malformed`, `MandatoryExtension` | of what follows the count, one part is not a letter, `=` and a value, or has a name that the RFC already uses, or is `m=...`. The first fault counts. All of it has to be UTF-8 without a zero byte |
| `NonceMismatch` | the nonce is not the client's with something after it |
| `BadSalt` | the salt is not strict base64 with padding, or is empty |
| `TooFewIterations`, `TooManyIterations` | the count is outside the limits |

Other extensions after the count are allowed and ignored, as the RFC asks. They are part of what both sides sign.

In the server's last message:

| Error | When |
| --- | --- |
| `WrongSignature` | it starts with `v=` and is not the expected message. Anything after the right signature counts too |
| `ServerRefused(reason)` | it starts with `e=`. A reason that the RFC doesn't name is `OtherError` |
| `Malformed` | anything else |

The RFC would allow extensions after the signature, and an empty salt. PostgreSQL sends neither.

## No channel binding

`SCRAM-SHA-256-PLUS` and `tls-server-end-point` are not supported. The client says so with the flag `n`, also to a
server that offers both. If a server offers only `SCRAM-SHA-256-PLUS`, `choose_mechanism` refuses it.

So this exchange is not tied to the TLS connection. Somebody in the middle who gets the client to accept another
certificate can pass the messages on, and has the session after the login. Only the check of the server's certificate
prevents that: use TLS with a verified chain and host name.

## No SASLprep

RFC 5802 wants names and passwords normalized with SASLprep (RFC 4013) first. This crate takes the bytes as they are.

- For passwords of printable ASCII characters nothing changes.
- Some other passwords would be changed by SASLprep, for example ones with a no-break space, a soft hyphen or a
  compatibility character such as a ligature. For these the client computes other keys than a server that normalized
  the password, and the login fails with a wrong password. Normalize such a password before `respond`.
- PostgreSQL uses the raw bytes itself when SASLprep fails, for example for bytes that are not UTF-8. These work.

No password is refused because of this, and there is no warning.

## Secrets

| Value | What it holds |
| --- | --- |
| `Started` | the name and the nonce, which are both sent in the clear. Nothing secret |
| `Answered` | the signature that the server has to send. Until it is sent, whoever reads it can pose as the server in this one exchange. Neither the password nor a key made from it |

SaltedPassword, ClientKey, StoredKey and ServerKey exist while `respond` runs. **Nothing is wiped from memory**, and
the caller's password isn't either.

No branch and no index depends on a byte of the password, of a key or of the expected signature. The code of `base64`
does branch on its input, so it only sees what goes over the wire: `finish` decodes the server's value, compares the
32 bytes with `ct::equal`, and never encodes the expected signature. That is a property of how the source is written,
and it is not proved. The time does show the length of the password, and it grows with the iteration count, which the
server chooses within the limits.

## What is not proved

- That `specs/` says what the RFCs say. That is for the reader, and the tests check it with the example of RFC 7677.
- Anything about how strong the password is. Whoever sees an exchange can test guesses offline.
- That HMAC and SHA-256 are secure. `authenticated` is about which bytes were received, and not about who sent them.
- That the nonce is new and random.
- How long anything takes.

## Tests

- The example of RFC 7677, section 3, with all four messages byte for byte. It is also the one case of
  `vectors/pgwire/scram-sha256.json`. The example of RFC 5802, section 5, uses SHA-1 and does not apply.
- Refusals: each error above, and each kind of fault in a message.
- Other names, passwords, extensions and counts. A separate model in Python, with `hashlib` and `hmac`, computed these
  values first. No document publishes them.
