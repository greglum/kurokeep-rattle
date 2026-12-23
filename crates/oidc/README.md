# oidc

Sign-in with OpenID Connect, code flow with PKCE: what the browser takes to the issuer, and what of the issuer's answers
is believed. It does what the Rust gateway's `crates/access/src/oidc.rs` does.

`Client` has the issuer's metadata and keys for an hour. `authorize_url` makes the address for the browser, `exchange`
turns a code into an `Identity`, and `end_session_url` is for signing out at the issuer.

## What it promises

These are `#[total]` and equal to their definitions in `specs/`:

- `is_for_us(claims, client, nonce)` ([Tokens](specs/Tokens.antt)): the token has the nonce of this sign-in, the client is
  in its audience, and `azp` names the client if it is there. With several audiences it has to be there (OpenID Connect
  Core, section 3.1.3.7).
- `challenge(verifier)`: base64url of its SHA-256 (RFC 7636, section 4.2).
- `encoded(text)` ([Forms](specs/Forms.antt)): percent encoding for addresses and forms.

[jwt](../jwt) checks the signature and the times. Only RS256 is accepted, as by the Rust gateway.

## Limits

Connecting may take 5 seconds, and a request 10. An answer may have 256 KiB. No redirect is followed. An unknown key makes
the keys be read again, at most once in 30 seconds.

## Checked

`bazel build //crates/oidc:all` with no axioms. `bazel test //crates/oidc:oidc_test` has the example of RFC 7636, appendix
B, and handwritten cases. The conformance suite signs in with it.

## Not proved

- `Client`: that it sends what it should, keeps to its times, and reads metadata as it should. It can't panic.
- `decoded`, `values` and `read_address`, which have only tests.

## Not there yet

- **An issuer over HTTPS.** A connection comes from `TcpLink`, so only `http` works, which the settings allow for a
  local issuer only. `ask` of [httplink](../httplink) takes any transport.
- Two sign-ins at once may both read the metadata or the keys.
