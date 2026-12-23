# pacing

The arithmetic of a limit on how often one client may do something: a bucket that fills over time, and that each use
takes from. Credit counts in milliseconds. A use costs the time that it takes to earn one.

## What it promises

Both functions are `#[total]` and equal to their definitions in [specs/Lib.antt](specs/Lib.antt).

- `refilled(credit, elapsed, most)` is the smaller of `most` and `credit + elapsed`. It can't overflow.
- `spend(credit, price)` is what is left, or `None` if there isn't enough for one use.

It reads no clock and keeps nothing. [kurokeep](../kurokeep) has the buckets, one for each client.

## Checked

`bazel build //crates/pacing:all` with no axioms. `bazel test //crates/pacing:pacing_test` runs handwritten cases with the
numbers of the Rust gateway's `crates/access/src/ratelimit.rs`.

## Not proved

- Anything about a sequence of uses, such as how many fit into a minute.
