# origins

Which origin a request is for, and which paths that origin serves. The rules are the Rust gateway's:
`crates/kernel/src/context.rs` for hosts and `crates/server/src/origin_paths.rs` for paths.

## What it promises

Every function is `#[total]` and equal to its definition in `specs/`.

- `host_of(values)` ([Hosts](specs/Hosts.antt)): the name in the `Host` field, in lower case. There has to be exactly one
  field, without a user, a path or an odd byte, and a port has to be a number from 1 to 65535.
- `find(places, host)` ([Lookup](specs/Lookup.antt)): the origin with exactly this name, or else the preview origin of
  which it is a label below (`pv-` and 32 hexadecimal digits).
- `path_of`, `surface_of`, `admits(kind, path)` ([Paths](specs/Paths.antt)): a management origin has no paths below
  `/_mw`, an app origin none below `/api/` and `/auth/`, and a preview origin has none of them and no gateway path. A
  refusal says which gateway surface the path belongs to, since each one has its own words.

[lemmas/Theorems.antt](lemmas/Theorems.antt) says what that means together:

- `preview_has_no_gateway`: a preview origin refuses every gateway path.
- `management_has_no_app_paths`: the management origin refuses every path of an app's own API.
- `two_hosts_are_none`: two `Host` fields name no host.

## Checked

`bazel build //crates/origins:all` with no axioms. `bazel test //crates/origins:origins_test` runs handwritten cases.
The conformance suite asks every kind of origin for paths of the others.

## Not proved

- That the definitions are the Rust gateway's rules. They were written from its source.
- Host names in brackets, such as `[::1]`, are refused as in the Rust gateway.
