# ledger: migration from the Rust gateway

**This is a plan. It was not tested, and nothing in it is covered by a theorem.** Paths without a folder are in
`crates/resources/src/` of the Rust gateway. The rules for the store itself are in [STORE.md](STORE.md).

**Only cold.** Stop every old gateway, migrate in one transaction, then start the new one. An old and a new gateway must
never run on one database. The old one takes its locks for the keep and for an API key in the form with one argument
(`accounting/mod.rs:339`, `445`), so it would not wait for the new one. It also knows no instances, so nothing cuts it
off. Hold the lock that it needs to serve (`crates/server/src/instance_lock.rs:29`) during the migration, and rename its
tables, so that it can't start by mistake. After the new gateway has taken its first hold, the only way back is a
backup.

## The rows

Each row of `paid_operations` becomes a row of `entries`:

| Old state | New status |
| --- | --- |
| `reserved`, `dispatched` | `Unresolved(ProcessRestart)`, as the old gateway does at its start (`lib.rs:120`, `ledger.rs:336-346`) |
| `unresolved` | `Unresolved`, with the reason from `unresolved_reason` |
| `settled` | `Settled`, with `input_tokens`, `output_tokens` and `cost_micros` |
| `released_no_charge`, `reconciled_at` is null | `Released` |
| `released_no_charge`, `reconciled_at` is set | `OperatorReleased`. Only an operator sets it, and only on an unresolved row (`ledger.rs:311-319`) |

- **Reason.** The text in `unresolved_reason` becomes the `Reason` with the same name in the other spelling:
  `no_usage` is `NoUsage`, `invalid_response` is `InvalidResponse`, and so on. The exception is `deadline`, which is
  `DeadlinePassed`. The migration stops at a text that it does not know, and guesses nothing.
- **Amounts.** `held` is `est_tokens` and `est_cost_micros`. `bound` is the same: the old table has no bound. So a row
  without a cost has none in both. An old call that is still unresolved may cost more than that, and then it is an
  overrun.
- **Month.** `period` is the first day of a month. `month` is `(year - 1970) * 12 + (month - 1)`: September 2026 is 680.
- **Time.** `held_at` comes from `reserved_at`. `dispatched` says whether `dispatched_at` is set.
- **Sequence.** Give out the sequence numbers in the order `reserved_at, request_id`. The newest row under a key
  answers for it, and only the last attempt of a key keeps the key here, so the order of the others decides nothing.
- **Key.** Join `idempotency_keys` by `request_id`. It gives `key`, `fingerprint` and `expires_at`. The key's hash is
  over the whole key, with its time (`accounting/mod.rs:190`), as it has to be here. A row without a match is an attempt
  that gave its key to a failover (`accounting/mod.rs:219-222`), or its key was deleted when it was over
  (`retention.rs:50-56`). It gets a made-up digest that no client's key can have, one for each row, and an `expires_at`
  that is over.
- **Issued.** The old table has no column for it. `expires_at` is the key's time plus the old window
  (`accounting/mod.rs:181-193`), so `issued` is `expires_at` minus that window, if the window was never changed while
  these keys were stored. If that is not known, take `expires_at` itself: that is later than the key's time, so the row
  is only kept for longer. For a row with a made-up digest any time will do.
- **Window.** `current_past` and `longest_past` start as the old window, and `announced_at` and `clock_high` as the time
  of the migration. The new gateway may only take a longer window with the steps in [STORE.md](STORE.md), because old
  keys were deleted by the old window.
- **API key.** `api_key_id` is in `resource_requests` (`migrations/2013_request_api_key.sql:3`), so join that too.
- **Instance.** All old rows get one made-up instance, with `alive = false`. The new gateway then starts with
  `reconcile_all`, or with `register` if there are many.
- **Totals** come from `paid_app_period_totals`, and not from the rows, because settled rows of earlier months may be
  deleted already (`retention.rs:94-101`). Check for this month that both give the same.
- **Text ids**, such as `app_id`, need a fixed mapping to the 128-bit ids here. Columns that the ledger does not know,
  such as the resource and who reconciled and why, stay beside the row.

## Everything that reads `paid_operations.state`

The new statuses are not for the wire. `OperatorReleased` is shown as `released_no_charge`, like `Released`, and a
filter `state=released_no_charge` finds both. The list was made by a search for the table and the column. Do that search
again before the change.

| Where | What it does with the state | What it needs |
| --- | --- | --- |
| `app_api.rs:154` | Shows it to an app, for one request | Both released statuses as `released_no_charge` |
| `admin_request_detail.rs:106` | Shows it in the details of a request | The same |
| `admin_export.rs:121` | Writes it to the export | The same |
| `retention.rs:98` | Deletes rows that are `settled` or `released_no_charge` | All three final statuses. With `Released` alone, no row that an operator released would ever go. The new rule for deleting replaces the rest |
| `paid.rs:130` | `billing_state` in the answer to a duplicate | Both as `released_no_charge` |
| `admin_ledger.rs:70`, `212`, `339` | The list of requests, the list of operations with its filter, and the answer to a reconciliation | The same. The list of operations also shows `reconciled_at`, so keep that column |
| `ingest/store.rs:451-465` | A repeated upload: `released_no_charge` means that the first one failed without charge | Both statuses |
| `ledger.rs:263`, `ingest/settle.rs:184-188` | Compare the state with the one that was wanted, after a commit whose result is unknown | The status that the `apply` was for. `Released` and `OperatorReleased` are different here |
| `retention.rs:86-91` | Deletes pending ingest jobs whose operation is not `reserved` or `dispatched` | Works with the new statuses |
| `accounting/mod.rs:155`, `213`, `admin_overview.rs:82-86`, `116`, `admin_principal_budgets.rs:55-67`, `metrics.rs:365-367`, `ledger.rs:396-404` | Sums and counts of settled, open and unresolved rows | The new status names. A released row of either kind counts for nothing |

`metrics.rs:203` and `metrics/breakdown.rs:45` add up the tokens and cost of all rows, and do not read the state. They
stay right only if a released row stores no actual amount.

## What clients must still see

- `IdempotencyTooOld` and `IdempotencyFromFuture` are one error there, `KeyExpired` (`accounting/mod.rs:79-81`).
- **Duplicates before `NoAppLimit`.** The Rust gateway looks for a duplicate first (`gateway_dispatch.rs:453-459`,
  `generate.rs:273-277`, `embed.rs:252`, `decide/mod.rs:123`), and only `reserve` finds that the app has no allowance
  (`accounting/mod.rs:173-179`). So a retry in an app that has lost its allowance still gets its duplicate, and a key
  that was used for another request gets the conflict. `admit` says `NoAppLimit` before both. To keep the order, the
  broker reads the newest row under the key before it calls `hold`. The read is one statement without a lock. It reads
  `clock_timestamp()`, the row, and `alive` of the gateway's own instance. Then, in this order:
  1. The instance is not alive, or has no row: this gateway answers nothing more, and stops. A gateway that was cut off
     must not tell a client that its request is a duplicate.
  2. No row under the key: go on to `hold`.
  3. `expires_at` is before the time of the statement: `IdempotencyTooOld`.
  4. The fingerprint is another one: `IdempotencyReused`. This comes before the check of the next step, as there: the
     lookup returns the conflict (`guardrails/prepared.rs:112`) before access is checked (`117`).
  5. The caller may no longer use the resource: refuse as for a new request (`guardrails/prepared.rs:117`).
  6. Otherwise the duplicate, with the id and the status of the row (`guardrails/prepared.rs:118-120`).

  The read never allows a dispatch, and `hold` decides again under its locks. The loop's own failovers skip it.

## What is the same in both

- An exhausted keep refuses a call without a price.
- **Which models have a price** (`config/model.rs:89-93`): the input rate is above 0, and the output rate is above 0
  or the model neither generates nor decides.
- **When a key moves** (`accounting/mod.rs:218`): `failover_from` names the row that has the key, and that row was
  released. Whether it was dispatched does not matter.
- **When the time in a key is checked**: for each request that comes in (`gateway_dispatch.rs:436-441`,
  `accounting/mod.rs:55-85`). The hold of a failover does not check it (`accounting/mod.rs:166-243`). For a key that
  has a row, the README says what differs.
- **What time is stored for a key**: its own time plus the window at its first use (`accounting/mod.rs:181-193`). A
  failover keeps it, because only the request id is changed (`accounting/mod.rs:219-222`).
- **The price of many tokens** (`accounting/pricing.rs:269-286`): input and output are bounded one by one. Only their
  cost has to fit, and not their sum.
- **What counts as not sent** (`model/http.rs:49-69`): a request that could not be built, or a connection that was not
  made. Every HTTP status, also 429 and 503, leaves the call unresolved. So a vendor that refuses a call with an
  answer causes no failover in either.
- **Who asks for a failover** (`gateway_dispatch.rs:274-283`, `371-375`): only the gateway's loop over the targets of
  a route, with the attempt that its own stream has just released because nothing was sent. Every other caller names
  no row. So no HTTP path there passes the id of a row that an operator released.

## What operators will notice

- **More is held after a crash.** An open call then holds its bound, and not its estimate. So `unresolved_tokens` and
  the held cost are higher than before, and an app reaches its limit sooner until the calls are settled or released.
- **A reconciliation needs a cost.** There, `cost_micros` may be left out: the gateway then takes the plain rates, or
  the price of one query, or the estimate, and asks for a cost only if the model has cache or reasoning rates
  (`admin_ledger.rs:277-319`). Here `OperatorSettle` without a cost is `CostMissing` if a cost is held. To keep the
  HTTP path as it is, its handler works out the cost by the same rules and names it. The estimate is the cost that was
  held at first. An unresolved row holds its bound by now, so store the estimate beside the row, or ask for the cost.
