# sessions

Who may use a session, and which callback ends a sign-in. The rules are those of the Rust gateway's
`crates/access/src/session.rs` and `crates/access/src/login.rs`.

A browser holds a random token in a cookie, and the database has its hash. This crate decides what a stored row is worth
to a request. It reads no clock and no database: the row comes with the time that is left.

## What it promises

Every function is `#[total]` and equal to its definition in `specs/`.

- `is_live(session, visit)` ([Rows](specs/Rows.antt)): the session wasn't revoked, has time left, its person isn't
  disabled, and it belongs to this host and this kind of origin, and on an app's origin to this app.
- `judge(flow, binding_hash, visit)`: what a callback does to a sign-in that began. `Leave`: it isn't the browser or the
  host that began it, or time is up, and the sign-in stays as it is. `Spend`: it is, but the origin means something else
  by now, so the sign-in is used up for nothing. `Accept`: it is used up and goes on.
- `is_change(method)`, `is_verified(token, tokens, origins, public_url)` ([Changes](specs/Changes.antt)): whether a change
  comes from the origin's own pages. It needs the session's token and the origin's address.
- `cookie_value`, `set_cookie` ([Cookies](specs/Cookies.antt)), `is_return_path` ([Returning](specs/Returning.antt)): a
  path on this origin, and no way to another site.

Tokens and hashes are compared in the same time for every content, through [ct](../ct).

[lemmas/Theorems.antt](lemmas/Theorems.antt) says what that means together:

- `accepted_is_bound`: an accepted callback has the hash of the browser's cookie and the host of the sign-in.
- `stranger_changes_nothing`: without that cookie a callback leaves the sign-in as it is.
- `live_is_bound`: a live session has the host of the request, wasn't revoked and has time left.
- `no_token_no_change`: without a token in the request nothing is changed.

## Checked

`bazel build //crates/sessions:all` with no axioms. `bazel test //crates/sessions:sessions_test` runs handwritten cases.

## Not proved

- That the row is the right one, and that a sign-in is used once. That is up to the statements in
  [kurokeep](../kurokeep): the row is locked, judged and deleted in one transaction.
- That tokens can't be guessed. They are 32 bytes from [random](../random).
