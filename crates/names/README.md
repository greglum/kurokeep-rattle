# names

The forms that names and values from an operator have to have before anything is stored under them.

## What it promises

Every function is `#[total]` and equal to its definition in [specs/Lib.antt](specs/Lib.antt).

- `is_id`: a lower case letter, and then 1 to 39 lower case letters, digits or `-`. Apps, connections and resources have
  such ids. (`crates/kernel/src/id.rs` of the Rust gateway, and the checks of its tables)
- `is_cursor`: at most 64 visible ASCII characters. (`crates/access/src/admin_apps.rs`)
- `is_field_value`: 1 to 4,096 printable ASCII characters. No such value can begin a new header field.
  (`crates/releases/src/headers.rs`)

## Checked

`bazel build //crates/names:all` with no axioms. `bazel test //crates/names:names_test` has the ids of the Rust gateway's
own tests, and handwritten cases.

## Not proved

That the definitions are the Rust gateway's rules. They were written from its source.
