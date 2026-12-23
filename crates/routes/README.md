# routes

Which entry of a table of routes answers a method and a path.

A route is written `GET,POST /api/v1/admin/apps/*`. A piece between slashes fits only itself, and `*` fits any piece that
isn't empty. The first route that fits the path wins, so the order of the table matters where a `*` and a word could
both fit.

## What it promises

Every function is `#[total]` and equal to its definition in [specs/Lib.antt](specs/Lib.antt).

- `find(table, method, path)` says `Here(place)`, `OtherMethods(place)` if the path fits but not the method, or `Nothing`.
  `HEAD` is answered wherever `GET` is.
- `route(text)` reads a route.

The path is compared as it was sent. Nothing is decoded, and `/a/` isn't `/a`.

## Checked

`bazel build //crates/routes:all` with no axioms. `bazel test //crates/routes:routes_test` runs handwritten cases.

## Not proved

- That a table has no route that another one hides. That is up to whoever writes the table.
- How long a search takes: it looks at each route in turn.
