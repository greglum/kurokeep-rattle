# ledgerstore

The spend ledger of [ledger](../ledger) in PostgreSQL, over [pgclient](../pgclient). It follows
[STORE.md](../ledger/STORE.md), and where it does not, this file says so.

`ledger` decides: `admit`, `step`, `add_settled` and `month`. This crate brings it the rows, and writes back what it
says. It was tested on PostgreSQL 16, 17 and 18 with [tools/storelive](../../tools/storelive).

**There is no TLS**, because `pgclient` has none.

## Use

**A gateway uses `Calls`.** It has one connection, and makes it when it needs it. For more calls at a time, make more of
them. All of them together, in any number of processes, are one ledger.

```
let mut calls = Calls::new(settings);
let HoldSaid::Mine(call) = calls.hold(request, window) else { return no_call() };
let DispatchSaid::Go(permit) = calls.dispatch(call) else { return no_call() };
let id = permit.send(); // Now send the request.
calls.settle(id, spent)
```

The rights to a row can't be copied, and each function takes its right away:

| Right | Where it comes from | What it is good for |
| --- | --- | --- |
| `Owned` | a new hold: `HoldSaid::Mine`. Also `StillMine`, if a `Dispatch` wrote nothing | `dispatch`, or `give_up` and `release` |
| `Permit` | an accepted `Dispatch`: `DispatchSaid::Go` | `send`, once. Or `was_not_sent` and `release` |
| `Doubted` | a hold or a `Dispatch` whose commit is unknown | `take_back`, until it says `BackNow` |

So somebody who only knows the id of a row, or who got an earlier call as the answer, can't dispatch it or let it go. A
`Dispatch` that was refused leaves nothing to release. `Calls::run` does every other `Job`, and answers
`NotDone(NeedsOwner)` to the four that need a right.

`Store` is below it. `Store::run` does every job for everybody, for tests and tools. **With a `Store` the rules about
rights are up to you.**

| `Job` | What it does | Round trips / statements |
| --- | --- | --- |
| `Hold(request, window)` | a hold | 3 / 11 |
| `Apply(request, Dispatch)` | allows the call to be sent | 3 / 7 |
| `Apply(request, event)` | any other event | 2 / 4, and a settlement 2 / 7 |
| `Undo(app, request, tried)` | takes back a hold or a `Dispatch` that is in doubt | 2 / 5 |
| `Look(app, request)` | waits for whoever writes the row, and reads it | 1 / 4 |
| `Register(id)` | an instance beside others | 1 / 4 |
| `Reconcile(id, reason)` | ends an instance | 2 / 6 |
| `ReconcileAll(id, reason)` | the start of the only gateway. It ends all others | 2 / 10 |
| `AskAlive(id)` | whether an instance is alive, retired, or was never registered | 1 / 3 |
| `ReleaseStale(age)` | releases holds that nobody dispatched | 3 / 5 |
| `Forget(grace, most)` | deletes old rows | 2 / 5 |
| `Announce(past)`, `Adopt(grace)` | a window for idempotency keys, and a longer one | 2 / 4 and 2 / 5 |
| `Newest(app, principal, key)`, `Find(request)`, `Report(app, month)` | reads, for people and for the answer to a retry | 1 / 3 |
| `LimitApp`, `LimitPrincipal`, `LimitKey`, `LimitKeep` | writes a limit, or takes it away | 2 / 4, and 2 / 5 for a principal |

A round trip is one batch: its statements are sent together, and answered together.

| `Answer` | What it means |
| --- | --- |
| `Done(outcome)` | The transaction is committed, or it decided that there is nothing to write |
| `Withdrawn(row)` | Only for a `Dispatch`. Its commit was unknown, and it was taken back. Send nothing |
| `TakeNewId` | Only for `Register` and `ReconcileAll`. Nobody knows whether the id is registered. Never use it, draw another one, and `Reconcile` the first |
| `NotDone(why)` | Nothing was written |
| `InDoubt(number)` | The time or the attempts are over, and nobody knows whether the transaction was committed |

### What the caller has to do

- **Send a request only with a `Permit`, and call `Permit::send` at the moment when it is handed to a connection.** The
  type can't see the network. If nothing was sent for certain, call `was_not_sent`. After a write error, or any answer
  of the vendor, it is `MarkUnresolved`.
- **If `dispatch` says `Stop(IsDispatched)`**, send nothing, release nothing, and report a fault: another worker has the
  row, and its call may be on its way.
- **Run `take_back` until it says `BackNow`.** If nobody does, a hold in doubt ends with `ReleaseStale`, or when its
  instance is reconciled, and a `Dispatch` only in the second way. The same is true for an `Owned` or an `Unsent` that is
  dropped, and a `Permit` that is dropped is like a `Dispatch`.
- **The first event after the request went out** is `settle`, or `run` with `MarkUnresolved`. A crash before it is what
  `Reconcile` is for.
- `settle` with a usage that doesn't fit marks the row as `InvalidUsage` with no tokens and no cost. The row holds its
  bound until an operator ends it, so log the usage.
- After `IsOperatorReleased` stop, and log the usage. An operator has ended the row, and nothing is charged any more.
- `PriceMismatch` is a mistake of the gateway. Answer with an internal error, and don't try again.
- After `InDoubt` for any job of `run`, run it again. Each of them does no harm a second time.
- **After `TakeNewId`** draw a new id for the instance, register that, and `Reconcile` the first one.
- `Announce` the window at each start, before the first hold. Run `Adopt` and `Forget` now and then. Without a window
  every hold has one of 0 seconds, and nothing is deleted.
- After `InstanceRetired` stop the whole gateway, and log what `AskAlive` says. `Some(false)`: another gateway or an
  operator has retired it. `None`: it was never registered, or somebody deleted its row. No job deletes rows of
  `instances`, and nobody else may.
- `Settings::server_wait` is much shorter than `patience`. The server then ends a wait for a lock before the store takes
  the server for lost.
- **A synchronous standby that is gone** holds each commit until it is back, and `server_wait` doesn't end that wait.
  The store gives up after `patience`, with `InDoubt`.

## How it works

`Store::run` in `src/store.rt` is a small loop. It sends the batch that a total function gives it, reads the answer,
and asks the next total function what follows.

| File | What it decides |
| --- | --- |
| `steps.rt` | `begin` and `advance`: the first batch of a job, and what follows from the rows of each batch |
| `flights.rt`, `many.rt` | the statements of a batch and their values |
| `replies.rt` | `fate`: whether a batch went well, was undone, was lost, or nobody knows |
| `recourse.rt` | `react`: whether to stop, to run the job again, or to find out about a doubt first |
| `calls.rt` | which right follows from an answer, and which jobs need one |
| `results.rt`, `row.rt`, `labels.rt`, `text.rt` | what the values of a row say |
| `sql.rt`, `table.rt` | the texts of the statements |
| `store.rt` | the shell |

**Locks.** All transactions are `READ COMMITTED`, and take their locks in one order: the start-up lock, the gate of the
instance, its row, the limits of the app and of the principal, the lock of the keep, the lock of the API key or the row
of `retention`, rows of `entries` by request id, and the total. Each lock has a statement of its own. The time is read
after them, from `ledger.clock()`.

**The gate** is not in STORE.md. A row lock of PostgreSQL is not fair: a new `FOR SHARE` goes past a `FOR UPDATE` that
waits. So a gateway that is busy without a pause could keep `Reconcile` and `ReconcileAll` out for as long as it is
busy. Advisory locks have a queue. Holds and dispatches take one in shared mode before the row of the instance, and
whoever retires the instance takes it alone.

**Commits in doubt.** Each transaction writes a random number into the rows that it changes, in `written_by`. When a
commit is unknown, a later look at the row says whether it arrived.

- A hold is looked up, under the lock of its app. If the row has the number, the answer is `Fresh`, as it was. If not,
  the hold runs again.
- A `Dispatch` is taken back, and its answer is never `Done`. If the row was dispatched under another number, somebody
  else did that, and the row stays.
- Any other event is looked up, and runs again if it did not arrive.
- `Reconcile`, `ReleaseStale` and `Forget` run again. So the number in their answer may be only of the last run.

A COMMIT counts only if the server said `COMMIT`, sent no warning, and is outside of a transaction then. PostgreSQL
answers the COMMIT of a failed transaction with `ROLLBACK`. If a wait for a synchronous standby is canceled, it says
`COMMIT` after a warning: that commit is only on this server, so it is in doubt.

**Failures.** After a deadlock or a serialization failure, or if the connection is lost before a COMMIT was sent, the
job runs again after a short pause, at most `attempts` times and within `patience`. A lock or a statement that takes
longer than `server_wait` ends the job with `NotDone(TooSlow)`.

**The keep's lock is always taken**, so holds of the whole keep run one at a time, and wait while rows are deleted. Keep
`most` in `Forget` small.

**The clock.** `retention.clock_high` is the latest time that a deletion or a change of the window has read. Every
operation takes the later one of it and the clock. So after a step back, time stands still until the clock has caught
up, and no hold is refused for that. If the clock was far in the future while rows were deleted, holds are made at that
time until it is over. Then correct `clock_high` by hand: rows that were deleted under the wrong time may make their
keys new again, up to the window.

## The schema

`schema/ledger.sql` makes the tables, in a schema of their own. It begins with `paid_operations`, `idempotency_keys`,
`paid_app_period_totals`, `principal_budgets` and the budget tables of the Rust gateway. `state` and
`unresolved_reason` have the same words. What is different:

| Here | There | Why |
| --- | --- | --- |
| `entries` has the columns of `idempotency_keys` too | two tables | one row lock, and one row that says what became of a key |
| `one_hold_per_key`, a unique index | the primary key of `idempotency_keys` | several attempts under one key keep their rows |
| `seq` | none | the newest row under a key |
| `bound_tokens`, `bound_cost_micros` | worked out later | an unresolved row holds its bound |
| `instance_id`, and the table `instances` | none | a gateway that was cut off gets nothing |
| `issued`, and the table `retention` | none | when a row may be deleted |
| `written_by` | none | commits in doubt |
| `held_at`, `expires_at` in seconds, `month` as a number | `timestamptz`, `date` | the types of `ledger`. `expires_at` and `issued` are `numeric(20, 0)`, for all of a `u64` |
| `dispatched`, a flag | `dispatched_at` | the time is not needed for a decision |
| the state `operator_released` | `released_no_charge` with `reconciled_at` | `ledger` tells them apart |
| ids are `uuid`, `app_id` too | `app_id` is `text` | the 128-bit ids of `ledger` |
| `keep_limit`, `api_key_limits` | elsewhere | all limits are read in one statement, under their locks |

It has no `resource_id`, `operation`, `reconciled_by` and `reconcile_reason`: the ledger doesn't know them. Keep them in
a table beside it.

`ledger.clock()` is the only clock of the store. **Whoever may replace that function decides what time it is.** The user
of the store needs to read and write the tables and to run the function, and nothing more.

## What is proved

Every total function has a contract that equals its definition in `specs/`. `begin`, `advance`, `fate`, `react` and
`give_answer` are among them, so the shell decides nothing about money.

About these definitions (`lemmas/`):

| Theorem | What it says |
| --- | --- |
| `suspended_is_suspend` (`Bulk.antt:84`), `stale_is_dropped` (`Bulk.antt:126`) | what is written to many rows at once is what the model's `reconcile` and `release_stale` do to each of them |
| `went_is_committed` (`Doubts.antt:18`) | a batch with a COMMIT is said to have gone well only if the server said COMMIT, refused nothing and sent no warning |
| `only_fresh_is_mine` (`Rights.antt:12`), `only_done_may_send` (`Rights.antt:34`) | only a hold that is new and committed gives an `Owned`, and only a `Dispatch` that was accepted and committed gives a `Permit` |
| `doubt_never_sends` (`Doubts.antt:38`), `doubt_never_dispatches` (`Doubts.antt:57`) | after a `Dispatch` in doubt the answer is never `Done`, and the event does not run again |
| `doubtful_hold_is_found` (`Doubts.antt:76`) | a hold in doubt is `Fresh` only if its row has its number |
| `locks_ascend` (`Order.antt:49`) | the first batch of every job takes its locks in one order |
| `state_comes_back` (`Words.antt:11`), `reason_comes_back` (`Words.antt:19`) | a state and a reason are read as they were written |
| `capped_is_short` (`Keeping.antt:9`), `ready_is_late` (`Keeping.antt:17`) | no hold uses a longer window than the one that was adopted, and none is adopted too early |

## What is not proved

- **That the SQL does what its name says.** These are decided in SQL: the sums of `Used` and of a report, which row
  under a key is the newest, whether a request id or an instance is known, which rows are open, stale or old enough to
  delete, which locks are taken, and what `Announce` writes. `storelive` compares the first five with the model, and
  tries the rest.
- **That transactions at the same time have the effect of some order.** The locks are there for that, and `storelive`
  tries it.
- **The shell**, `src/store.rt:57-312`. To check by reading:
  1. `attempt` asks `advance` only after `Went`. After `Undone` it rolls back, and after `Lost` and `Unknown` it closes
     the connection. A `Fault` after a COMMIT is `Doubtful`.
  2. `fly` gives `Lost` only before it sends. Whatever comes after that goes through `fate`.
  3. `run` draws a new number for each attempt, and gives `react` the number, the doubt and the job of that attempt.
  4. `roll_back` keeps the connection only if the session is idle after it.
  5. All waits end by one deadline, on a clock that never goes back.
  6. `batch_of` sends Parse, Bind and Execute of a statement before those of the next one. The server takes the snapshot
     of a statement at its Bind, so a statement after a lock sees what the lock protects.
  7. `session` makes commits durable, and is run before anything else on a connection.
  8. In `src/calls.rt:239-308` each function runs the one job of the right that it takes, and nothing else.
- **That a right exists only once.** The fields of the four rights are private to `calls.rt` and they are not `Copy` or
  `Clone`, so the compiler refuses a second use. That is no theorem.
- That a function of the shell never panics, where it closes a connection or sleeps: `pgclient` and the standard library
  don't promise it.
- That the server keeps what it said it had committed, and that two random numbers of 128 bits are never the same.
- `storelive` itself.
