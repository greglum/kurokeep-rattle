# settings

The gateway's settings file, with the names and the TOML format of the Rust gateway (`crates/kernel/src/config.rs`), so
that one file works for both. A name that neither knows is refused, and so is a setting of a part that isn't built yet:
a setting without an effect would be worse.

- `load(content)` reads and checks a whole file. An error names the setting and never the value.
- `resolve(secret)` reads what a secret stands for: `env:NAME` or `file:PATH`. Nothing resolves one before it is needed.

## The part of TOML that it reads

Comments, `key = value`, `[table]` and `[[array of tables]]`, basic and literal strings on one line, whole numbers that
aren't negative, `true` and `false`, arrays, and inline tables. Everything else is an error with its line: dotted and
quoted keys, strings over several lines, dates, and numbers with a sign, a point or an underscore.

## What it promises

These are `#[total]` and equal to their definitions in [specs/Lib.antt](specs/Lib.antt):

- `is_local_host`: `localhost`, a name below it, or `127.0.0.1`. Only there may cookies go over plain HTTP.
- `is_bare_origin`: `http://` or `https://`, exactly the origin's host, and a port only if it isn't the usual one. The
  browser's `Origin` field is compared with it, so another form would refuse every change.

## Checked

`bazel build //crates/settings:all` with no axioms. `bazel test //crates/settings:settings_test` reads a whole file, and
handwritten ones with one mistake each.

## Not proved

- Reading the file. It can't panic, and no contract says what it does. It runs once, before anything listens, on a file
  that the operator wrote.

## Differences from the Rust gateway

- `trusted_proxies` has to be empty, and `oidc.groups_claim`, telemetry and the settings of parts to come are refused.
- The rest of TOML, as listed above.
