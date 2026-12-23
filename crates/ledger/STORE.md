# ledger: rules for the store

**This file is a specification for the store and for the code that makes the calls. Nothing in it is proved.** The
theorems in the [README](README.md) are about one operation after another, in the model. They carry over to a database
if its transactions, run at the same time, have the same effect as in some order one by one, and if a commit is not
lost. These rules are there for that. That the SQL does what the model says has to be checked for each store.

`Ledger` is a model of three tables:

- `entries`: the rows, with a sequence number for their order. The bound of a row and `expires_at` are stored in it when
  the hold is made, and never change. `expires_at` is `numeric(20, 0)`: it can be over 2^63 - 1.
- `totals`: one row for each app and month.
- `instances(id, alive)`: one row for each start of a gateway. `Ledger::registered` is all ids that were ever inserted
  as alive, and `Ledger::retired` those with `alive = false`.

A store calls `admit`, `step` and `add_settled`. Each operation is one transaction.

## Instances

Each start of a gateway draws a new random id. An id is never used again, and `alive` never goes back to true. An
instance without a row is not alive: it gets no hold (`unregistered_gets_nothing`, in `Instances`).

The rule is the direct image of the model:

| Operation | In its transaction, before anything else |
| --- | --- |
| `hold` | Lock the instance's row `FOR SHARE`, and give `admit` its `alive`, or false if there is no row |
| `apply` with `Dispatch` | Read `instance` in the call's row without a lock, lock the row of that instance `FOR SHARE`, and give `step` its `alive` |
| `register` | Take the start-up lock, then insert `(id, true)`. If the id has a row, roll back and draw another id |
| `reconcile` | Lock the instance's row `FOR UPDATE`, set `alive = false`, and then update the open rows of the instance. An id without a row gets one, with `alive = false` |
| `reconcile_all` | Take the start-up lock, then do all of **One gateway** below |

A hold or a `Dispatch` that is on its way when `reconcile` starts has the shared lock, or it doesn't. If it does,
`reconcile` waits for its commit and then sees its row. If it doesn't, it waits for `reconcile`, and then reads `alive
= false` and is refused. In the model these are the two orders, and `retired_never_opens` covers both: after
`reconcile`, no later operation leaves a row of that instance open. No session has to be known to have ended, and it
doesn't matter whether the instance is gone or only cut off.

**One gateway.** It starts with `reconcile_all(id, reason)`, and never calls `register`. That is one transaction, under
the start-up lock from its first statement to its commit:

1. Take the start-up lock. If `id` has a row in `instances`, roll back, draw another id and begin again.
2. Lock every row of `instances` that is alive, `FOR UPDATE`, by id from low to high, and set `alive = false`.
3. Lock every open row of `entries`, by request id from low to high. Make it `Unresolved` and raise its hold to its
   bound.
4. Insert `(id, true)`. Commit, and only then take requests.

After it, exactly the instance that started is alive (`only_starter_alive`), and no hold is open (`none_open`, in
`Recovery`). Two gateways that start at the same moment do this one after the other, and only the later one is alive
(`two_starts`, `later_start_alone`). The other gets `InstanceRetired`. With two transactions instead of one, both could
retire what they see, then both insert, and both would be alive. If the result of the commit is unknown, draw another id
and begin again: the start-up lock makes the second try wait for the first.

**Many gateways.** Each one commits `register(id)` before its first hold (`register_adds_one`), and nobody ever calls
`reconcile_all`, because it cuts off all the others. An instance can `reconcile` its own id at the end of its shutdown.
Another one may do it as soon as it takes the first for gone. If it was wrong, the first gets `InstanceRetired` from
then on, and has to stop. Calls that it already sent go on, and their usage may still be settled.

**Not proved:** that the SQL locks the row in the same transaction, in the right mode and before it reads; that an id
is new; and that a gateway which gets `InstanceRetired` stops.

## Isolation and locks

`READ COMMITTED`, on purpose: there each statement sees all that was committed before it began. So a statement that
runs after a lock was granted sees what the last holder of the lock wrote. Under `REPEATABLE READ` or `SERIALIZABLE`
the snapshot can be older than the wait for the lock.

Every transaction takes the locks that it needs in this order, and holds them until it ends. No two can then wait for
each other.

0. The start-up lock, an advisory lock, for `register` and `reconcile_all`.
1. The row of the instance, `FOR SHARE` or `FOR UPDATE` as above. `reconcile_all` locks several, by id from low to high.
2. The app's row in the table of limits, `FOR UPDATE`.
3. The principal's row in the table of limits, if there is one, `FOR UPDATE`.
4. One advisory lock for the whole keep.
5. One advisory lock for the API key.
6. Rows of `entries`, `FOR UPDATE`, by request id from low to high.
7. The row of `totals` for the app and month, `FOR UPDATE`.

**Advisory locks** use the form with two arguments, `pg_advisory_xact_lock(kind, id)`. The first is a fixed number for
each kind of lock: one for start-up, one for the keep, another for API keys, and others for whatever else the gateway
locks. The `id` of the start-up lock and of the keep's is 0, and an API key's is a 32-bit hash of its id. Two API keys
with one hash only wait for each other. With the form that has one argument, all kinds share the same numbers, and a
hash of one kind can be the lock of another. The two forms never share a lock.

| Operation | Locks | Then |
| --- | --- | --- |
| `hold` | 1, 2, 3, 4, and 5 if the request has an API key | Read all limits. Read the newest row under (app, principal, key), whether the request id exists, and all sums of `Used`, in one statement. Call `admit`. Insert the row if the answer is `Fresh`, and otherwise write nothing |
| `apply` | For `Dispatch`, read `instance` without a lock, then 1. 6 for its row, and 7 if the event settles it | Read the row again under lock 6. Call `step`, and `add_settled` for a settlement. Write both rows. If anything refuses, roll back |
| `reconcile` | 1, and 6 for the open rows of the instance | Update them: `Unresolved`, and what they hold raised to `cover(held, bound)` |
| `register` | 0 | Insert the instance |
| `reconcile_all` | 0, 1 for all that are alive, and 6 for all open rows | The same, and insert the instance |
| `release_stale` | 6 for the `Reserved` rows with `held_at + age < now` | Update them |
| Changing a limit | 2 for an app, 2 and 3 for a principal, 4 for the keep, 5 for an API key | Write it. Refuse a limit over 2^63 - 1, and 0 calls |
| `entry`, `report` | none | One statement |

- **Every lock has a statement of its own**, before the statement that reads. A lock in the same statement as the sums
  is granted after the snapshot was taken.
- **Limits are read after the locks are held**, those of the app, the principal, the API key and the keep. If the
  keep's limit can change while the gateway runs, lock 4 is always taken, because only then is it known whether there
  is one. Holds then run one at a time in the whole keep. If the limit is fixed at the start, and is the same for
  every instance, a store may leave lock 4 out when there is none.
- **An app without a limits row** can't spend, and there is no row to lock. The store still reads the newest row under
  the key, and gives it to `admit` with `limits.app = None`. There is no shortcut: whether the key is too old depends on
  that row, and `admit` answers for the age before `NoAppLimit`. If the statement for lock 2 found no row, `limits.app`
  is `None` for the whole transaction, even if a row is there a moment later: without the lock there may be no hold, and
  `admit` gives none.
- **`Dispatch` and the instance.** Lock 1 comes before lock 6, but the id of the instance is in the row of the call. So
  read it first, in a statement of its own that locks nothing. That is safe because the instance of a row never changes
  (`there_after`, in `History`). Everything else in the row is read again under lock 6. A `Dispatch` that locks its row
  first and then waits for lock 1 can deadlock with `reconcile`, which has lock 1 and waits for the row. If the first
  statement finds no row, the answer is `UnknownRequest`.
- **Sums stay `numeric`.** In PostgreSQL the `SUM` of a `bigint` column is `numeric`. Add the total to it as `numeric`,
  and read the result into a `u128`, the type of every field of `Used`. Never cast it to `bigint`. One row may hold up
  to 2^63 - 1, so two rows can be over it. With the cast, the database then refuses the statement, and the app gets an
  error where `admit` would say that its limit is spent. The Rust gateway casts (`accounting/mod.rs:267-268`).
- **One statement for one decision.** A settlement moves an amount from `entries` to `totals`. Two statements could
  miss it, or see it twice. A settlement at the same moment is seen in full or not at all, and either is an order.
- **The first settlement of a month** has no total to lock. Insert a total of 0 with `ON CONFLICT DO NOTHING`, then
  read it `FOR UPDATE`, then add.
- **The request id is the primary key** of `entries`. Without lock 4, two apps can send one id at the same moment and
  share no lock. If the insert of a hold breaks this key, roll back and answer `RequestIdTaken`.
- **A second index** is `one_hold_per_key`, checked by the database once more: unique on (app, principal, key) for
  rows whose status is not `Released`. A row that an operator released counts. With the locks above nothing breaks it.
  If something does, roll back and report a fault.
- **A row that waited for its lock** is checked again. `release_stale` and both forms of reconciling must not touch a
  row that got another status in the meantime.
- **One clock.** `now` comes from the database clock, for `hold` and for `release_stale`, so that `held_at` and `now`
  can be compared. Read it once for each operation, after its locks 1 to 5, and not as the start of the transaction.
  Do the sum `held_at + age` in a type that cannot overflow.
- **A report takes no lock.** It can show a settlement of one call before a hold that began earlier and commits a
  moment later. So a report is for people to read, and no decision may be made from it.

## Sending a call

1. Commit the hold. Only `Fresh` goes on.
2. **Commit `Dispatch` before any byte can reach the vendor.** Sockets are pooled, so that means before the request is
   handed to the connection, and before a new connection is opened for it.
3. Send the request.
4. `Settle` with the final usage, or `Release`, or `MarkUnresolved`.

- **Commits are durable.** `synchronous_commit = on` for every transaction here. Where a standby can take over, the
  commit also waits for that standby (synchronous replication). Otherwise a `Dispatch` that was committed can be lost
  after the call was sent, and the row says that nothing was.
- **A `Dispatch` commit whose result is unknown**, such as after a lost database connection: send nothing. Then try
  `Release`. It is allowed from `Reserved` and from `Dispatched`, so it doesn't matter whether the commit arrived, and
  the row does not stay open. The same goes for a `Dispatch` that is refused, except with `InstanceRetired`. If the
  result of the `Release` is unknown too, send it again. The next table says what to do with each answer.
- **`Release` only when the send provably did not happen**: the request could not be built, or no connection could be
  made. It gives the key to a failover, which sends the request again.
- **`MarkUnresolved` in every other case.** That includes a write error on a pooled socket, because some bytes may
  have arrived, and every answer of the vendor with an error status, 429 and 503 too. Such a call has no failover.
- **No TLS early data.** A vendor can get it twice, and may work on it before the handshake is complete.
- **A failover names the row that it saw released.** The gateway sets `failover_from` itself, to the attempt that it
  has just released, and never takes it from a client.
- **The fingerprint covers the route, not the target.** All targets of one client request must have the same one, or
  the second is refused with `IdempotencyReused`.
- **The bound** is worked out before the hold: one token for each byte of input, the greatest output, and their cost
  at the highest rates. The Rust gateway works it out from the request after the intent is committed
  (`generate_owner.rs:132`, `decide/mod.rs:271`, `accounting/pricing.rs:251`), and stores it only when a call becomes
  unresolved (`ledger.rs:55-70`). It depends on nothing that happens in between, so here the request names it from the
  start. A bound that is too low is seen as an overrun.

**After a `Dispatch` that is unknown or refused**, nothing was sent, and nothing may be sent for this row any more. The
answer is that of the `Release`, or `InstanceRetired` from the `Dispatch`:

| Answer | What the broker does | Covered by |
| --- | --- | --- |
| The row, `Released` | Ends the attempt. Its loop may go on to the next target, with this row in `failover_from` | `released_call_fails_over` (`Handovers`) |
| `IsReleased` | The same. An earlier `Release` or `release_stale` has ended the row | `final_stays` (`History`), `failover_gets_hold` (`Handovers`) |
| `IsUnresolved` | Stops, with no failover. The row holds its bound and waits for an operator | `unresolved_holds_bound` (`Rooms`), `retry_names_newest` (`Retries`), `can_end` (`History`) |
| `IsSettled` | Stops, with no failover and no settlement of its own. An operator has charged the call | `final_stays`, `final_refuses` (`History`), `charged_once`, `key_is_kept` (`Charges`) |
| `IsOperatorReleased` | Stops, with no failover. The key stays with this row for ever | `operator_release_keeps_key` (`Handovers`) |
| `InstanceRetired` | Sends no `Release`. Stops the whole instance: it takes no new request and dispatches nothing. The row is not open any more, because what retired the instance made it `Unresolved` | `row_fenced_by_retirement`, `started_never_opens` (`Instances`), `retired_never_opens`, `retired_sends_nothing` (`Fences`). That the instance stops: not covered |
| `UnknownRequest` | Stops and reports a fault. The hold was committed, and an open row is never deleted | `there_after` (`History`), without deletion. That nobody deletes it: not covered |

That nothing was sent in all these cases is the broker's own rule, and not covered. The client gets the status of the
row where there is one.

This is the order of the Rust gateway (paths in `crates/resources/src/`): the loop over targets
(`gateway_dispatch.rs:224`) starts a task (`generate.rs:112`), which commits the intent (`generate_owner.rs:93`,
`paid.rs:245`, `ledger.rs:98-99`) and calls the vendor after that (`generate_owner.rs:142` and `320`). If the commit
fails or its result is unknown, it sends nothing and tries to release (`paid.rs:251-255`, `paid.rs:291`). Connecting
is part of the send, so it comes after the commit. A request that could not be built and a connection that was not
made count as not sent (`model/http.rs:49-57`), and only that releases (`ledger.rs:450`). Nothing in its repository
sets `synchronous_commit`, so there the server's setting decides.

### If it crashes

`reconcile` of the instance runs later, by another instance or at the next start.

| Crash | The row | What recovery does | Covered by |
| --- | --- | --- | --- |
| Before the hold is committed | None | Nothing. If the commit is still on its way, it is refused, or `reconcile` sees its row | `retired_gets_nothing`, `none_of_its_own_open`. That a commit is seen or refused: the locks, not proved |
| After the hold, before `Dispatch` is sent | `Reserved` | `reconcile` makes it `Unresolved` at its bound, although nothing was sent. If `release_stale` comes first, it is `Released` | `own_suspended`, `unresolved_holds_bound`, `stale_ends` |
| While `Dispatch` commits | `Reserved` or `Dispatched` | `Unresolved` at its bound, from either | `own_suspended`, `retired_sends_nothing` |
| After `Dispatch`, before the first byte | `Dispatched` | `Unresolved` at its bound. Nothing was sent, but no row says so. An operator can release it | `own_suspended`, `can_end`. That nothing was sent: no theorem, the ledger can't know it |
| After the first byte, before the end of the answer | `Dispatched` | `Unresolved` at its bound. Nothing sends it again | `own_suspended`, `operator_release_keeps_key`, `dispatches_bounded`. That the vendor bills no more than the bound: no theorem |
| After the usage arrived, before `Settle` is committed | `Dispatched` | `Unresolved` at its bound. The usage is lost, and an operator settles it from the vendor's bill | `own_suspended`, `operator_states_cost`. That the operator is right: no theorem |
| It was provably not sent, before `Release` is committed | `Dispatched` | `Unresolved` at its bound. The key does not move, and there is no failover | `own_suspended`, `key_is_kept` |
| After `Release`, before the failover has its hold | `Released` | Nothing. A retry of the client names no row, and is answered with `Released` | `final_stays`, `retry_names_newest` |
| After `Settle` or `MarkUnresolved` is committed, before anyone hears of it | `Settled` or `Unresolved` | Nothing. The event, sent again, is refused and changes nothing | `final_refuses` for `Settled`, `refused_keeps` for both |
| The database loses a commit | An older status | Nothing can be done | Not covered. The rule about durable commits is there for this |

## Deleting

Never delete a row that is held. A final row (`Settled`, `Released`, `OperatorReleased`) may be deleted when both of
these are over, each by more than the grace period:

- the UTC month of its hold, because until then the sums of principals and API keys need the row;
- its `expires_at`, because until then a request can come under its idempotency key.

`expires_at` is the key's own time plus `window.past`, as the window was when the key was first used
(`first_use_sets_expiry`, in `Expiry`). All rows under one key have the same (`one_expiry_per_key`), a failover too
(`failover_inherits_expiry`), and it never changes (`expiry_never_changes`). While the row is there, the window of today
does not count for its key (`known_key_ignores_window`). The Rust gateway stores the same time
(`migrations/2000_resources.sql:68`, `accounting/mod.rs:181-193`) and its cleanup goes by it (`retention.rs:52-55`).

Do not work the time out from `held_at`. Take `now` = 1000, `window.past` = 86400 and `window.future` = 3600. A key from
4600 gets its hold at 1000. Then `window.future` is lowered to 60. By `held_at + future + past` with a grace of 600 the
row could go at 88061, and a replay at 88100 would be `Fresh` once more, because 4600 + 86400 = 91000. `expires_at` is
91000 from the start, so the row stays until 91600.

**The grace period** is longer than the sum of these three:

- the most that two clocks can differ;
- the longest time that a transaction of `hold` can take. A timeout in the database server enforces it
  (`transaction_timeout`, or `statement_timeout` with `idle_in_transaction_session_timeout` for each of a fixed number
  of statements);
- the longest time that a whole client request with all its failovers can take, because the theorem below leaves out a
  failover that comes later under the same key.

The Rust gateway adds the skew, the request timeout and 5 seconds for the same reason (`retention.rs:31-43`).

The reason for the grace: a principal may spend 100 a month, and has settled 100 in January.

1. In the last second of January a hold of 50 reads `now`. Its month is January. Then it is slow.
2. February begins. The January row of 100 is deleted.
3. The hold reads the sums for January. They are 0, and it gets its 50.

The principal spent 150 of 100. With the grace, the deletion waits until no such hold can still run.

**A longer `window.past` later does not protect rows that are already deleted.** Once the row is gone, only the window
of today can say that its key is old, and a longer one can take the key as new. So before `window.past` grows by `d`:
from now on delete a row only when `expires_at + d` and the grace are over, wait `d`, and only then pass the longer
window to `hold`. Keep the extra `d` for all rows that were made before that. A shorter `window.past`, and any other
`window.future`, need no such step.

A deleted id must never come back, so ids are random or only go up. The digest `key` has to cover the time `issued`,
or an old key could come back with a new time. Totals are kept. A row of `instances` may go when it is not alive and
none of its rows is open: without a row it is still not alive, and its id is never drawn again.

What is proved is the condition behind this, in `Forgets`. `forgotten_goes_on` and `forgotten_is_not_missed` say:
delete a final row from the model at any time. If every later hold has another request id and another month, and every
later request under the same key names no row in `failover_from`, comes after the row's `expires_at`, and is too old for
the window of that moment, then every later hold gets the answer that it would have got, and the rest of the ledger is
the same. The last condition follows from the one before it if `window.past` is not longer than at the first use. The
other operations have no condition. So this also covers one gateway that runs over the end of a month, and its next
start. That the rule above gives these conditions (clocks, transaction times, and the time in the key) is not proved.

## Migration from the Rust gateway

**This is a plan. It was not tested, and nothing in it is proved.** Paths without a folder are in
`crates/resources/src/` of the Rust gateway.

**Only cold.** Stop every old gateway, migrate in one transaction, then start the new one. An old and a new gateway must
never run on one database. The old one takes its locks for the keep and for an API key in the form with one argument
(`accounting/mod.rs:339`, `445`), so it would not wait for the new one. It also knows no instances, so nothing cuts it
off. Hold the lock that it needs to serve (`crates/server/src/instance_lock.rs:29`) during the migration, and rename its
tables, so that it can't start by mistake. After the new gateway has taken its first hold, the only way back is a
backup.

**Each row** of `paid_operations` becomes a row of `entries`:

| Old state | New status |
| --- | --- |
| `reserved`, `dispatched` | `Unresolved(ProcessRestart)`, as the old gateway does at its start (`lib.rs:120`, `ledger.rs:336-346`) |
| `unresolved` | `Unresolved`, with the reason from `unresolved_reason` |
| `settled` | `Settled`, with `input_tokens`, `output_tokens` and `cost_micros` |
| `released_no_charge`, `reconciled_at` is null | `Released` |
| `released_no_charge`, `reconciled_at` is set | `OperatorReleased`. Only an operator sets it, and only on an unresolved row (`ledger.rs:311-319`) |

- **Amounts.** `held` is `est_tokens` and `est_cost_micros`. `bound` is the same: the old table has no bound. So a row
  without a cost has none in both. An old call that is still unresolved may cost more than that, and then it is an
  overrun.
- **Time.** `month` comes from `period`, `held_at` from `reserved_at`. `dispatched` says whether `dispatched_at` is set.
- **Key.** Join `idempotency_keys` by `request_id`. It gives `key`, `fingerprint` and `expires_at`. The key's hash is
  over the whole key, with its time (`accounting/mod.rs:190`), as it has to be here. A row without a match is an attempt
  that gave its key to a failover (`accounting/mod.rs:219-222`), or its key was deleted when it was over
  (`retention.rs:50-56`). It gets a made-up digest that no client's key can have, one for each row, and an `expires_at`
  that is over. The first `window.past` must not be longer than the old window, as with a longer window above.
- **API key.** `api_key_id` is in `resource_requests` (`migrations/2013_request_api_key.sql:3`), so join that too.
- **Instance.** All old rows get one made-up instance, with `alive = false`. The new gateway then starts with
  `reconcile_all`, or with `register` if there are many.
- **Totals** come from `paid_app_period_totals`, and not from the rows, because settled rows of earlier months may be
  deleted already (`retention.rs:94-101`). Check for this month that both give the same.
- **Text ids**, such as `app_id`, need a fixed mapping to the 128-bit ids here. Columns that the ledger does not know,
  such as the resource and who reconciled and why, stay beside the row.

**What clients must still see.** The new statuses are not for the wire.

- `OperatorReleased` is shown as `released_no_charge`, like `Released`: in the answer to a duplicate (`billing_state`,
  `paid.rs:130`), in the list of requests (`admin_ledger.rs:70`), in the list of operations (`admin_ledger.rs:212`) and
  in the answer to a reconciliation (`admin_ledger.rs:339`). The filter `state=released_no_charge`
  (`admin_ledger.rs:210-213`) finds both. The list of operations also shows `reconciled_at`, so keep that column.
  A repeated upload of a document reads the same word (`ingest/store.rs:465`), and answers that the first one failed
  without charge. That has to hold for both statuses too. Search for other readers before the change: this list may miss
  some.
- `IdempotencyTooOld` and `IdempotencyFromFuture` are one error there, `KeyExpired` (`accounting/mod.rs:79-81`).
- **Duplicates before `NoAppLimit`.** The Rust gateway looks for a duplicate first (`gateway_dispatch.rs:453-459`,
  `generate.rs:273-277`, `embed.rs:252`, `decide/mod.rs:123`), and only `reserve` finds that the app has no allowance
  (`accounting/mod.rs:173-179`). So a retry in an app that has lost its allowance still gets its duplicate, and a key
  that was used for another request gets the conflict. `admit` says `NoAppLimit` before both. To keep the order, the
  broker reads the newest row under the key before it calls `hold`, and answers from it: `IdempotencyTooOld` if
  `expires_at` is before now, `IdempotencyReused` if the fingerprint is another one, and otherwise the duplicate. Like
  the Rust gateway it first checks that the caller may still use the resource (`guardrails/prepared.rs:117`). This read
  takes no lock. It never allows a dispatch, and without a row the request goes on to `hold`, which decides again. The
  loop's own failovers skip it.

**What operators will notice.** After a crash an open call holds its bound, and not its estimate. So `unresolved_tokens`
and the held cost are higher than before, and an app reaches its limit sooner until the calls are settled or released.
