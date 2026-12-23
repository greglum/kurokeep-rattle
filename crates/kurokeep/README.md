# kurokeep

The gateway's binary.

```
kurokeep serve --config FILE          # migrates the database, then listens
kurokeep migrate --config FILE
kurokeep check-config --config FILE
```

The settings are those of the Rust gateway, in the same file format. [settings](../settings) says what it reads. Without
`--config` the path comes from `KUROKEEP_CONFIG`, `MW_CONFIG` or `MIDDLEWARE_CONFIG`. A usage error exits with 2, and
everything else that goes wrong at the start with 1 and a line in the log.

## What it serves

- Every origin: `/healthz`, `/readyz`.
- Sign-in, the callback and sign-out, below `/auth/` on the management origin and below `/_mw/auth/` on an app's origin.
- `GET /api/v1/me`.
- For operators, below `/api/v1/admin/`: `GET` and `POST apps`, `PATCH apps/{app}`, `GET` and `PUT budgets/{app}`,
  `POST` and `DELETE grants`. They keep rows and write the audit log. Nothing here decides yet what a grant allows, or counts
  against a budget.
- Every other route of the Rust gateway is known by its path and methods. A route for operators refuses everybody else as
  there, and the others refuse whoever isn't signed in. Then comes 501, which the Rust gateway never sends, so that a
  route that is missing can't be taken for a thing that wasn't found.
- API keys and operator tokens can't be made with this build, so it refuses every one.
- Paths that nobody has are answered as by the Rust gateway without a console or a release.

## A request on its way

`server` reads the head and `router` answers it, in the order of the Rust gateway's layers: the origin, the count of
running requests, the session and the CSRF token, the paths of the origin, the API key, the size of the body, the route.
Then every answer gets the security fields of its origin, its request id and its `traceparent`.

The body stays on the connection until a handler asks for it (`source`), so nothing of it is kept for a client that may
not send one. It has 30 seconds to arrive.

The decisions are in crates with contracts: [origins](../origins), [routes](../routes), [sessions](../sessions),
[pacing](../pacing), [replies](../replies), [oidc](../oidc), [names](../names), [traces](../traces). What is here moves
bytes and rows, but for the checks of the admin API's bodies, which have tests only.

## Threads and limits

Each connection has a thread with a stack of 1 MiB, and blocks on its socket. There is no async runtime.

| | |
| --- | --- |
| Connections at once | 1024. One more is closed without an answer |
| Requests at once | 256, as in the Rust gateway, and one more place for a health check. Then 503 |
| Connections to the database | 16. A request waits up to 5 seconds for one, then 503 |
| Head of a request | 417,792 bytes and 100 fields, then 431 |
| Time | 900 s idle, 60 s for a head, 60 s for each write |

## Checked

- `bazel build //crates/kurokeep:all` with no axioms: no function panics, overflows or reads outside its bounds.
- `bazel test //crates/kurokeep:kurokeep_test` runs cases for dates, the database's address, display names, the forms of
  a UUID and the table of routes.
- [tools/conform](../../tools/conform) runs the conformance suite against it.

## Not proved

What it does. It has no contracts: the order of the steps above, each SQL statement, and that every connection to the
database is given back are for tests and readers.

## Differences from the Rust gateway

- A connection that waits is closed after 900 s, and a head has to be complete after 60 s.
- HTTP/1.0 gets one answer for each connection. There is no HTTP/2 without TLS.
- Only the body has a limit of 30 seconds. The Rust gateway gives the whole request that time.
- The body of an admin call has to be a JSON object. The Rust gateway also takes the members as an array, in order.
- A body that no route reads is dropped up to 64 KiB. After a longer one the connection ends.
- No console, releases or previews. The settings `console_dir` and `staging_dir` are read and not used.
- The issuer has to be at an `http` address, and the database's address can't have parameters. TLS comes later.
- Migrations take a lock of their own, so don't start both gateways at once on a new database. There is no lock that
  keeps a second process from starting.
- Expired sessions and sign-ins stay in the database.
- SIGTERM ends the process at once, without waiting for running requests.
