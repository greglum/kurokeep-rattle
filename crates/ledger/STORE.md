# ledger: rules for the store

**This file is a specification for the store and for the code that makes the calls.** The theorems in the
[README](README.md) are about one operation after another, in the model. They carry over to a database if its
transactions, run at the same time, have the same effect as in some order one by one, and if a commit is not lost.
These rules are there for that. That the SQL does what the model says has to be checked for each store.

Each rule names the theorem behind it, with its file in `lemmas/`, or says **no theorem**. A theorem backs a rule in the
model only: that a store or a caller keeps to the rule is never proved. The plan for the data of the Rust gateway is
in [MIGRATION.md](MIGRATION.md).

`Ledger` is a model of these tables:

- `entries`: the rows, with a sequence number for their order. The bound, `issued` and `expires_at` are stored when the
  hold is made, and never change. `issued` is the time that the idempotency key names. The model has no such field: it
  is `issued_of entry.key` in `Pruning`. `expires_at` is `numeric(20, 0)`: it can be over 2^63 - 1. A check in the
  table: `CHECK ((held_cost IS NULL) = (bound_cost IS NULL))` (`priced_as_bound`, in `Unpriced`).
- `totals`: one row for each app and month.
- `instances(id, alive)`: one row for each start of a gateway. `Ledger::registered` is all ids that were ever inserted
  as alive, and `Ledger::retired` those with `alive = false`.
- `retention`: one row, for deleting only: `current_past`, `longest_past`, `announced_at` and `clock_high`. See
  **Deleting**. The model has it in `Pruning`, and not in `Ledger`.

A store calls `admit`, `step` and `add_settled`. Each operation is one transaction.

## Instances

Each start of a gateway draws a new random id. An id is never used again, and `alive` never goes back to true
(`used_id_changes_nothing`, `stays_out`). An instance without a row is not alive: it gets no hold
(`unregistered_gets_nothing`, in `Instances`).

| Operation | In its transaction, before anything else |
| --- | --- |
| `hold` | Lock the instance's row `FOR SHARE`, and give `admit` its `alive`, or false if there is no row |
| `apply` with `Dispatch` | Read `instance` in the call's row without a lock, lock the row of that instance `FOR SHARE`, and give `step` its `alive`, or false if there is no row |
| `register` | Take the start-up lock, then `INSERT (id, true) ON CONFLICT DO NOTHING`. If that inserted nothing, roll back and draw another id |
| `reconcile` | `INSERT (id, false) ON CONFLICT (id) DO UPDATE SET alive = false`, which also locks the row. Then update the open rows of the instance |
| `reconcile_all` | Take the start-up lock, then do all of **One gateway** below |

`reconcile` takes no start-up lock, so its insert can meet another insert of the same id. The upsert waits for that one
and then wins. A plain insert would fail instead, and the instance would stay alive.

A hold or a `Dispatch` that is on its way when `reconcile` starts has the shared lock, or it doesn't. If it does,
`reconcile` waits for its commit and then sees its row. If it doesn't, it waits for `reconcile`, and then reads `alive
= false` and is refused. `retired_never_opens` (`Fences`) covers both orders: after `reconcile`, no later operation
leaves a row of that instance open. It doesn't matter whether the instance is gone or only cut off.

**One gateway.** It starts with `reconcile_all(id, reason)`, and never calls `register`. That is one transaction:

1. Take the start-up lock.
2. `INSERT (id, true) ON CONFLICT DO NOTHING`. If that inserted nothing, roll back, draw another id and begin again.
3. Lock every other row of `instances` that is alive, by id from low to high, and set `alive = false`.
4. Lock every open row of `entries`, by request id from low to high. Make it `Unresolved` and raise its hold to its
   bound.
5. Commit, and only then take requests.

After it, exactly the instance that started is alive (`only_starter_alive`), and no hold is open (`none_open`, in
`Recovery`). Of two gateways that start at the same moment, only the later one is alive (`two_starts`,
`later_start_alone`). With two transactions instead of one, both could be.

**Many gateways.** Each one commits `register(id)` before its first hold (`register_adds_one`), and nobody ever calls
`reconcile_all`, because it cuts off all the others. An instance can `reconcile` its own id at the end of its shutdown.
Another one may do it as soon as it takes the first for gone. If it was wrong, the first gets `InstanceRetired` from
then on, and has to stop. Calls that it already sent go on, and their usage may still be settled.

**Never delete a row of `instances`.** It is what makes the database refuse an id that was used before. `admit` and
`step` answer `InstanceRetired` for an instance that was retired and for one that was never registered. For the store
these are two cases, and its log has to say which: a row with `alive = false`, or no row. The second is a fault of the
gateway. No theorem, but `rows_are_registered` says that a row of `entries` never has an unregistered instance.

**No theorem:** that the SQL locks the row in the same transaction, in the right mode and before it reads; that an id
is new; and that a gateway which gets `InstanceRetired` stops.

## Isolation and locks

No theorem covers this section. It is there so that one order of the operations exists.

`READ COMMITTED`, on purpose: there each statement sees all that was committed before it began. So a statement that
runs after a lock was granted sees what the last holder of the lock wrote. Under `REPEATABLE READ` or `SERIALIZABLE`
the snapshot can be older than the wait for the lock.

Every transaction takes the locks that it needs in this order, and holds them until it ends. No two can then wait for
each other.

0. The start-up lock, an advisory lock, for `register` and `reconcile_all`. The row of `retention`, `FOR UPDATE`, for
   deleting and for changing the window. No operation needs both.
1. The row of the instance, as above. `reconcile_all` locks several, by id from low to high.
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
hash of one kind can be the lock of another.

| Operation | Locks | Then |
| --- | --- | --- |
| `hold` | 1, 2, 3, 4, and 5 if the request has an API key | Read the clock and all limits. Read the newest row under (app, principal, key), whether the request id exists, all sums of `Used`, and `retention`, in one statement. Call `admit`. Insert the row if the answer is `Fresh`, and otherwise write nothing |
| `apply` | For `Dispatch`, read `instance` without a lock, then 1. 6 for its row, and 7 if the event settles it | Read the row again under lock 6. Call `step`, and `add_settled` for a settlement. Write both rows. If anything refuses, roll back |
| `reconcile` | 1, and 6 for the open rows of the instance | Update them: `Unresolved`, and what they hold raised to `cover(held, bound)` |
| `register` | 0 | Insert the instance |
| `reconcile_all` | 0, 1 for its own row and all that are alive, and 6 for all open rows | As above |
| `release_stale` | 6 for the `Reserved` rows with `held_at + age < now` | Update them |
| Deleting, changing the window | 0 (`retention`), and 6 for the rows to delete | See **Deleting** |
| Changing a limit | 2 for an app, 2 and 3 for a principal, 4 for the keep, 5 for an API key | Write it. Refuse a limit over 2^63 - 1, and 0 calls |
| `entry`, `report` | none | One statement |

- **Every lock has a statement of its own**, before the statement that reads. A lock in the same statement as the sums
  is granted after the snapshot was taken.
- **Rows are locked in order before they are updated.** An `UPDATE` of many rows locks them in the order in which it
  finds them, so two of them can wait for each other. `reconcile`, `reconcile_all`, `release_stale` and each batch of
  deletions first run `SELECT request_id FROM entries WHERE ... ORDER BY request_id FOR UPDATE`, and then change exactly
  the rows that this returned. `reconcile_all` does the same for `instances`.
- **A row that waited for its lock** is checked again. `release_stale` and both forms of reconciling must not touch a
  row that got another status in the meantime. The `SELECT` above does that: it tests its `WHERE` again.
- **One clock.** `now` is `clock_timestamp()` of the database, read once for each operation, after its locks 0 to 5.
  `now()` is wrong: in PostgreSQL that is the start of the transaction, before any wait for a lock. Do the sum
  `held_at + age` in a type that cannot overflow.
- **`Dispatch` and the instance.** Lock 1 comes before lock 6, but the id of the instance is in the row of the call. So
  read it first, in a statement of its own that locks nothing. That is safe because the instance of a row never changes
  (`there_after`, in `History`). Everything else in the row is read again under lock 6. A `Dispatch` that locks its row
  first and then waits for lock 1 can deadlock with `reconcile`.
- **No row.** If the first read of a `Dispatch` finds none, or the read under lock 6 finds none, roll back and answer
  `UnknownRequest`. The row may have been deleted between the two. The other events have only the second read.
- **Limits are read after the locks are held.** If the keep's limit can change while the gateway runs, lock 4 is always
  taken, because only then is it known whether there is one. Holds then run one at a time in the whole keep. If the
  limit is fixed at the start, and is the same for every instance, a store may leave lock 4 out when there is none.
- **An app without a limits row** can't spend, and there is no row to lock. The store still reads the newest row under
  the key, and gives it to `admit` with `limits.app = None`: `admit` answers for the age before `NoAppLimit`. If the
  statement for lock 2 found no row, `limits.app` is `None` for the whole transaction, even if a row is there a moment
  later.
- **Sums stay `numeric`.** In PostgreSQL the `SUM` of a `bigint` column is `numeric`. Add the total to it as `numeric`,
  and read the result into a `u128`, the type of every field of `Used`. Never cast it to `bigint`: two rows can be over
  it. The Rust gateway casts (`accounting/mod.rs:267-268`).
- **One statement for one decision.** A settlement moves an amount from `entries` to `totals`. Two statements could
  miss it, or see it twice.
- **The first settlement of a month** has no total to lock. Insert a total of 0 with `ON CONFLICT DO NOTHING`, then
  read it `FOR UPDATE`, then add.
- **The request id is the primary key** of `entries` (`not_taken`, in `Sound`). Without lock 4, two apps can send one id
  at the same moment. If the insert of a hold breaks this key, roll back and answer `RequestIdTaken`.
- **A second index** checks `one_hold_per_key` (`Once`) once more: unique on (app, principal, key) for rows whose status
  is not `Released`. A row that an operator released counts. If something breaks it, roll back and report a fault.
- **A report takes no lock.** So it is for people to read, and no decision may be made from it.

## Sending a call

1. Commit the hold. Only `Fresh` goes on.
2. **Commit `Dispatch` before any byte can reach the vendor.** Sockets are pooled, so that means before the request is
   handed to the connection, and before a new connection is opened for it.
3. Send the request, once.
4. `Settle` with the final usage, or `Release`, or `MarkUnresolved`.

**One caller owns a row**: the task whose own `hold` was answered with `Fresh`, and that got this answer. It may hand
the row over inside its process, but then it has given it up. Nobody else sends `Dispatch` or `Release` for the row: no
second worker, no retry of a job, and nobody who found the row in the database. This is the rule in `Callers`:

| Move | Allowed if |
| --- | --- |
| `Dispatch` | The caller owns the row |
| `Release` | The caller owns the row, did not send the request, and did not hear that its `Dispatch` was refused |
| Sending the request | The caller heard that its `Dispatch` was accepted, sent no `Release`, and did not send the request before |

If all callers keep to it (`Senders`): a row that one caller dispatched is released by no other
(`only_dispatcher_releases`), a refused `Dispatch` is never followed by a `Release` (`refused_never_releases`), a row
whose request was sent is never `Released` (`sent_is_never_released`), at most one request is ever sent under a key
(`one_send_per_key`), and of two rows under a key one is `Released` and was never sent (`two_rows_one_unsent`).

**Both parts are needed.** The ledger can't tell callers apart. If a second worker tries `Dispatch`, is refused, and
sends `Release`, then the row of the first is `Released` while its request is on its way, and a failover sends another.
To forbid the `Release` only after a refusal that was heard is not enough: the second worker may lose the answer, and
take it for an unknown commit. Only one owner closes that.

- **Commits are durable.** `synchronous_commit = on` for every transaction here. Where a standby can take over, the
  commit also waits for that standby (synchronous replication). Otherwise a `Dispatch` that was committed can be lost
  after the call was sent, and the row says that nothing was. No theorem.
- **A `Dispatch` whose result is unknown**, such as after a lost database connection: send nothing. Then send `Release`.
  It is allowed from `Reserved` and from `Dispatched`, so it doesn't matter whether the commit arrived. If the result of
  the `Release` is unknown too, send it again. The caller never sends the request after that, whatever it hears.
- **A `Dispatch` that is refused never leads to a `Release`.** The next table says what to do instead.
- **`Release` after an accepted `Dispatch` only when the send provably did not happen**: the request could not be built,
  or no connection could be made. It gives the key to a failover, which sends the request again. No theorem: the
  ledger can't know what was sent.
- **`MarkUnresolved` in every other case.** That includes a write error on a pooled socket, because some bytes may
  have arrived, and every answer of the vendor with an error status, 429 and 503 too. Such a call has no failover
  (`key_is_kept`, in `Charges`).
- **No TLS early data.** A vendor can get it twice, and may work on it before the handshake is complete. No theorem.
- **A failover names the row that it saw released.** The gateway sets `failover_from` itself, to the attempt that it
  has just released, and never takes it from a client (`unnamed_changes_nothing`, in `Handovers`).
- **The fingerprint covers the route, not the target.** All targets of one client request must have the same one, or
  the second is refused with `IdempotencyReused` (`answers_reused`, in `Retries`).
- **The bound** is worked out before the hold: one token for each byte of input, the greatest output, and their cost
  at the highest rates. The Rust gateway works it out from the request after the intent is committed
  (`generate_owner.rs:132`, `decide/mod.rs:271`, `accounting/pricing.rs:251`), and stores it only when a call becomes
  unresolved (`ledger.rs:55-70`). A bound that is too low is seen as an overrun. No theorem says that it is high enough.

**A `Dispatch` that is refused** has one of these seven answers, and no other (`dispatch_answers`, in `Answers`). In
each case the caller sends nothing, and sends no `Release`:

| Answer | What the broker does | Covered by |
| --- | --- | --- |
| `IsDispatched` | Stops, and reports a fault: somebody else has the row, or this caller sent `Dispatch` twice. The first `Dispatch` stands, and its owner ends the row | `only_dispatcher_releases`, `sent_takes_no_release` (`Senders`) |
| `IsReleased` | Ends the attempt. `release_stale` has ended the row. Its loop may go on to the next target, with this row in `failover_from` | `released_was_not_sent` (`Senders`), `failover_gets_hold` (`Handovers`) |
| `IsUnresolved` | Stops, with no failover. The row holds its bound and waits for an operator | `unresolved_holds_bound` (`Rooms`), `retry_names_newest` (`Retries`), `can_end` (`History`) |
| `IsSettled` | Stops, with no failover and no settlement of its own. An operator has charged the call | `final_refuses` (`History`), `charged_once`, `key_is_kept` (`Charges`) |
| `IsOperatorReleased` | Stops, with no failover. The key stays with this row for ever | `operator_release_keeps_key` (`Handovers`) |
| `InstanceRetired` | Stops the whole instance: it takes no new request and dispatches nothing. The row is not open any more, because what retired the instance made it `Unresolved` | `row_fenced_by_retirement`, `started_never_opens` (`Instances`), `retired_never_opens` (`Fences`). That the instance stops: no theorem |
| `UnknownRequest` | Stops and reports a fault. The hold was committed, and an open row is never deleted | `there_after` (`History`), without deletion |

**After a `Dispatch` whose result is unknown**, the `Release` has one of these answers (`release_answers`, in
`Answers`). If it is the row, now `Released`, or `IsReleased`, the attempt is over and the loop may go on to the next
target, as with `IsReleased` above (`released_call_fails_over`). `IsUnresolved`, `IsSettled`, `IsOperatorReleased` and
`UnknownRequest` mean the same as in the table above.

**A `Settle` that is refused** has one of these answers (`settle_answers`, in `Answers`):

| Answer | What the broker does | Covered by |
| --- | --- | --- |
| `AmountTooLarge`, `TotalTooLarge` | Sends `MarkUnresolved` with `InvalidUsage` and an amount of nothing, `{ tokens: 0, cost: None }`, and logs the usage. The row holds its bound, and an operator ends it. If the row was `Unresolved` already, it stays so and there is nothing to send | `can_mark_unresolved` (`Answers`), `unresolved_holds_bound` (`Rooms`) |
| `IsSettled` | Stops. The usage is counted already, if this caller sent the `Settle` before. Otherwise an operator has charged the call | `final_refuses` (`History`), `charged_once` (`Charges`) |
| `IsOperatorReleased` | Stops, and logs the usage for the operator. Nothing is charged any more | `final_stays`, `final_refuses` (`History`) |
| `IsReserved`, `IsReleased`, `UnknownRequest` | Stops, reports a fault and logs the usage. A request was sent for a row that says otherwise, so somebody broke the rule | `sent_is_never_released` (`Senders`) |

**A `hold` that is refused with `PriceMismatch`** is a mistake in the gateway: it worked out the two amounts from
different prices. Nothing changed (`hold_refused`, in `Causes`). The client gets an internal error, and no retry can
help. The other errors of `hold` are for the client or the operator, by the table in the README.

**A commit whose result is unknown:**

| Operation | What to do | Covered by |
| --- | --- | --- |
| `register` | Draw a new id and register that. `reconcile` the first id: it may be alive, and nobody runs it. Never try the first id again: `register` would refuse it, and that does not say who has it | `used_id_changes_nothing`, `register_adds_one` (`Instances`), `now_retired` (`Fences`) |
| `reconcile_all` | Draw a new id and begin again. The start-up lock makes the second try wait for the first, and it retires the first id if that was committed | `later_start_alone` (`Instances`) |
| `reconcile` | Send it again | `now_retired`, `retired_never_opens` (`Fences`) |
| `hold` | Send nothing, and stop: this is not `Fresh`. If the row is there, `release_stale` ends it | `stale_ends` (`Recovery`) |
| `Dispatch` | Send nothing, then `Release`, as above | `only_dispatcher_releases` (`Senders`) |
| `Settle`, `MarkUnresolved`, `Release` | Send it again. An answer that names the status that it wanted means that the row has it, by the first commit or by somebody else, and nothing is left to do | `final_refuses` (`History`), `charged_once` (`Charges`) |

This is the order of the Rust gateway (paths in `crates/resources/src/`): the loop over targets
(`gateway_dispatch.rs:224`) starts a task (`generate.rs:112`), which commits the intent (`generate_owner.rs:93`,
`paid.rs:245`, `ledger.rs:98-99`) and calls the vendor after that (`generate_owner.rs:142` and `320`). It releases also
after a `Dispatch` that was refused (`paid.rs:291`), and is safe because only that one task has the row. A request that
could not be built and a connection that was not made count as not sent (`model/http.rs:49-57`). Nothing in its
repository sets `synchronous_commit`, so there the server's setting decides.

### If it crashes

`reconcile` of the instance runs later, by another instance or at the next start.

| Crash | The row | What recovery does | Covered by |
| --- | --- | --- | --- |
| Before the hold is committed | None | Nothing. If the commit is still on its way, it is refused, or `reconcile` sees its row | `retired_gets_nothing`, `none_of_its_own_open` |
| After the hold, before `Dispatch` is sent | `Reserved` | `reconcile` makes it `Unresolved` at its bound, although nothing was sent. If `release_stale` comes first, it is `Released` | `own_suspended`, `unresolved_holds_bound`, `stale_ends` |
| While `Dispatch` commits | `Reserved` or `Dispatched` | `Unresolved` at its bound, from either | `own_suspended`, `retired_sends_nothing` |
| After `Dispatch`, before the first byte | `Dispatched` | `Unresolved` at its bound. Nothing was sent, but no row says so. An operator can release it | `own_suspended`, `can_end` |
| After the first byte, before the end of the answer | `Dispatched` | `Unresolved` at its bound. Nothing sends it again | `own_suspended`, `operator_release_keeps_key`, `dispatches_bounded` |
| After the usage arrived, before `Settle` is committed | `Dispatched` | `Unresolved` at its bound. The usage is lost, and an operator settles it from the vendor's bill | `own_suspended`, `operator_states_cost` |
| It was provably not sent, before `Release` is committed | `Dispatched` | `Unresolved` at its bound. The key does not move, and there is no failover | `own_suspended`, `key_is_kept` |
| After `Release`, before the failover has its hold | `Released` | Nothing. A retry of the client names no row, and is answered with `Released` | `final_stays`, `retry_names_newest` |
| After `Settle` or `MarkUnresolved` is committed, before anyone hears of it | `Settled` or `Unresolved` | Nothing. The event, sent again, is refused and changes nothing | `final_refuses`, `refused_keeps` |
| The database loses a commit | An older status | Nothing can be done | No theorem. The rule about durable commits is there for this |

## Deleting

Only final rows of `entries` are ever deleted. A row that is gone can't say any more that its key was used, or what its
principal spent. So the rule has to make sure that nobody asks again, also after `window.past` was made longer, and
also if the clock goes back. The rule is `Follows` in `Pruning`, and its theorems are in `Clocks`.

`retention` has one row. At first `current_past` and `longest_past` are the `window.past` of the start, and
`announced_at` and `clock_high` are 0. Each of the first three operations below locks it (lock 0), reads `now` after
that, and sets `clock_high = GREATEST(clock_high, now)`.

| Operation | Allowed if | What it writes |
| --- | --- | --- |
| Announce a `window.past` of `p` | `clock_high <= now + grace` | `longest_past = GREATEST(longest_past, p)`, `announced_at = now` |
| Adopt it | `announced_at + longest_past + grace <= now` | `current_past = longest_past` |
| Delete a row | It is final, its month is before the month of `now - grace`, `expires_at + grace < now`, and `issued + longest_past + grace < now` | Deletes it |
| `hold` | `clock_high <= now + grace`, and the window that it gives to `admit` has `past <= current_past` | Nothing here |

- **`hold`** reads `retention` in the same statement as the rows, and takes no lock on it. It passes
  `LEAST(configured, current_past)`. If `clock_high > now + grace`, it rolls back, reads the clock again and begins
  again. It is no answer for the client.
- **Longer windows, any number of them.** Every announcement counts from `issued`, and not from the last step, so none
  has to be added up. A row that was deleted before an announcement was too old for the window of that time, so its key
  is from before the announcement. After all of the longest window and the grace, every key from then is too old for the
  longest window as well. A new announcement before the last one is adopted starts the wait again. A shorter window can
  be configured at any time, and `window.future` too: `longest_past` never goes down.
- **What is proved.** If the turns of a store follow the table, and the digest `key` covers `issued`:
  - `deleted_is_past`: at every later `hold`, the month and the expiry of each deleted row are over, and a request
    under its key is too old for the window.
  - `no_deleted_key_is_new`: such a request gets a hold only if it takes over a row of its key that is still there and
    is `Released`. `deleted_key_gets_nothing`: if it names no row in `failover_from`, it gets none.
  - `pruning_loses_nothing_else`, `pruned_store_answers`: if also no later hold has the id of a deleted row, or is a
    failover under its key, then every hold gets the answer that it would have got without any deletion, and the
    ledger is the same, only without the deleted rows.
  - `deleted_row_is_unknown` (`Prunes`): an event for a deleted row changes nothing, as before, but it is answered with
    `UnknownRequest`, and no longer with the status or `InstanceRetired`. `other_rows_answer`: for every other row,
    `apply` answers as before.
- **The clock.** The requirement: the time that a `hold` or an announcement reads is never more than the grace before
  a time that a deletion, an announcement or an adoption read earlier. That covers a clock that is set back, a standby
  that takes over with a slower clock, and a slow `hold` that read its time before a deletion was committed.
  `clock_high` is what the store has to persist to see a larger step. With the check in `hold` such a step stops all
  holds until the clock has caught up, and nothing is spent twice. A store that leaves out the check must know that
  its clock never does that. Holds do not write `clock_high`, because then each one would wait for all others.
- **The grace period** is longer than the most that the clock can go back, and than the longest time from the hold of a
  row to the end of the last failover of that client request. The second is why no failover comes under the key of a
  deleted row. No theorem says that a grace is long enough. The Rust gateway adds the skew, the request timeout and 5
  seconds (`retention.rs:31-43`). Set a limit in the server for the time of a transaction (`transaction_timeout`), so
  that a slow `hold` is not refused by the check again and again.
- **Order.** Of the rows under one key, delete the oldest first, or all of them in one transaction
  (`older_is_not_missed`, in `Without`: the newest row stays the newest). A batch with a limit and no order breaks this.
  Take an attempt that was `Released`, and its failover, which is `Settled`. If the second row goes first, the first is
  the newest under the key again, and a late failover that names it gets a hold: its age is not checked.
- **Ids.** A deleted id must never come back, so ids are random or only go up. No theorem.
- Totals are kept, and so are rows of `instances`.

Two examples of what goes wrong without this, both with a key from 1000 (the test
`a_row_that_is_deleted_too_early_makes_its_key_new`):

- The window is 100, then 200, then 500, and the grace is 10. `expires_at` is 1100. A store that adds only the last
  step deletes at 1411, and at 1421 the key is new again, until 1500. Here the row stays until 1511 is over.
- The window is 100 and the grace 60. The row goes at 1161. The clock is set back by 70, to 1091, and the key is new
  again. Here `clock_high` is 1161, and a `hold` that reads 1091 is not answered.

`expires_at` is the key's own time plus `window.past`, as the window was when the key was first used
(`first_use_sets_expiry`, in `Expiry`). All rows under one key have the same (`one_expiry_per_key`), a failover too
(`failover_inherits_expiry`), and it never changes (`expiry_never_changes`). While the row is there, the window of today
does not count for its key (`known_key_ignores_window`). Do not work the time out from `held_at`: a key may come from
the future, and then it is good for longer than `held_at + past`.
