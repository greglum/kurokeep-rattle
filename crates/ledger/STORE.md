# ledger: rules for the store

**This file is a specification for the store and for the code that makes the calls. Nothing in it is proved.** The
theorems in the [README](README.md) are about one operation after another, in the model. They carry over to a database
if its transactions, run at the same time, have the same effect as in some order one by one, and if a commit is not
lost. These rules are there for that. That the SQL does what the model says has to be checked for each store.

`Ledger` is a model of three tables:

- `entries`: the rows, with a sequence number for their order. The bound of a row is stored in it when the hold is
  made, and never changes.
- `totals`: one row for each app and month.
- `instances(id, alive)`: one row for each start of a gateway. `Ledger::retired` is the ids with `alive = false`.

A store calls `admit`, `step` and `add_settled`. Each operation is one transaction.

## Instances

Each start of a gateway draws a new random id and commits `(id, true)` before its first hold. An id is never used
again, and `alive` never goes back to true. An id without a row counts as retired.

The rule is the direct image of the model:

| Operation | In its transaction, before anything else |
| --- | --- |
| `hold` | Lock the instance's row `FOR SHARE`, and give `admit` its `alive` |
| `apply` with `Dispatch` | Lock the row of the instance that made the hold `FOR SHARE`, and give `step` its `alive` |
| `reconcile` | Lock the instance's row `FOR UPDATE`, set `alive = false`, and then update the open rows of the instance |
| `reconcile_all` | The same for all instances that are alive, by id from low to high |

A hold or a `Dispatch` that is on its way when `reconcile` starts has the shared lock, or it doesn't. If it does,
`reconcile` waits for its commit and then sees its row. If it doesn't, it waits for `reconcile`, and then reads `alive
= false` and is refused. In the model these are the two orders, and `retired_never_opens` covers both: after
`reconcile`, no later operation leaves a row of that instance open. No session has to be known to have ended, and it
doesn't matter whether the instance is gone or only cut off.

An instance can reconcile its own id at the end of its shutdown. Another one may do it as soon as it takes the first
for gone. If it was wrong, the first gets `InstanceRetired` from then on, and has to stop. Calls that it already sent
go on, and their usage may still be settled. `reconcile_all` is for a keep with one gateway, which runs it before it
adds its own id. The model retires only the instances that made a row, because it knows no other. The store knows them
all.

**Not proved:** that the SQL locks the row in the same transaction, in the right mode and before it reads; that an id
is new; and that a gateway which gets `InstanceRetired` stops.

## Isolation and locks

`READ COMMITTED`, on purpose: there each statement sees all that was committed before it began. So a statement that
runs after a lock was granted sees what the last holder of the lock wrote. Under `REPEATABLE READ` or `SERIALIZABLE`
the snapshot can be older than the wait for the lock.

Every transaction takes the locks that it needs in this order, and holds them until it ends. No two can then wait for
each other.

1. The row of the instance, `FOR SHARE` or `FOR UPDATE` as above.
2. The app's row in the table of limits, `FOR UPDATE`.
3. The principal's row in the table of limits, if there is one, `FOR UPDATE`.
4. One advisory lock for the whole keep.
5. One advisory lock for the API key.
6. Rows of `entries`, `FOR UPDATE`, by request id from low to high.
7. The row of `totals` for the app and month, `FOR UPDATE`.

**Advisory locks** use the form with two arguments, `pg_advisory_xact_lock(kind, id)`. The first is a fixed number for
each kind of lock: one for the keep, another for API keys, and others for whatever else the gateway locks. The keep's
`id` is 0, and an API key's is a 32-bit hash of its id. Two API keys with one hash only wait for each other. With the
form that has one argument, all kinds share the same numbers, and a hash of one kind can be the lock of another. The
two forms never share a lock.

| Operation | Locks | Then |
| --- | --- | --- |
| `hold` | 1, 2, 3, 4, and 5 if the request has an API key | Read all limits. Read the newest row under (app, principal, key), whether the request id exists, and all sums of `Used`, in one statement. Call `admit`. Insert the row if the answer is `Fresh`, and otherwise write nothing |
| `apply` | 1 for `Dispatch`, 6 for its row, and 7 if the event settles it | Call `step`, and `add_settled` for a settlement. Write both rows. If anything refuses, roll back |
| `reconcile` | 1, and 6 for the open rows of the instance | Update them: `Unresolved`, and what they hold raised to `cover(held, bound)` |
| `reconcile_all` | 1 for all, and 6 for all open rows | The same |
| `release_stale` | 6 for the `Reserved` rows with `held_at + age < now` | Update them |
| Changing a limit | 2 for an app, 2 and 3 for a principal, 4 for the keep, 5 for an API key | Write it. Refuse a limit over 2^63 - 1, and 0 calls |
| `entry`, `report` | none | One statement |

- **Every lock has a statement of its own**, before the statement that reads. A lock in the same statement as the sums
  is granted after the snapshot was taken.
- **Limits are read after the locks are held**, those of the app, the principal, the API key and the keep. If the
  keep's limit can change while the gateway runs, lock 4 is always taken, because only then is it known whether there
  is one. Holds then run one at a time in the whole keep. If the limit is fixed at the start, and is the same for
  every instance, a store may leave lock 4 out when there is none.
- **An app without a limits row** can't spend, so there is nothing to lock: answer `NoAppLimit`, after the checks of
  the instance and of the window.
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
  the row does not stay open. Stop on `IsReleased` or `IsUnresolved`: somebody else has ended the row. The same goes
  for a `Dispatch` that is refused.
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
| It was provably not sent, before `Release` is committed | `Dispatched` | `Unresolved` at its bound. The key does not move, and there is no failover | `own_suspended`, `retry_answers` |
| After `Release`, before the failover has its hold | `Released` | Nothing. A retry of the client names no row, and is answered with `Released` | `final_stays`, `retry_names_newest` |
| After `Settle` or `MarkUnresolved` is committed, before anyone hears of it | `Settled` or `Unresolved` | Nothing. The event, sent again, is refused and changes nothing | `final_refuses` for `Settled`, `refused_raises_nothing` |
| The database loses a commit | An older status | Nothing can be done | Not covered. The rule about durable commits is there for this |

## Deleting

Never delete a row that is held. A final row (`Settled`, `Released`, `OperatorReleased`) may be deleted when both of
these are over, each by more than the grace period:

- the UTC month of its hold, because until then the sums of principals and API keys need the row;
- `held_at + window.future + window.past`, because until then a request can come under its idempotency key.

**The grace period** is longer than the most that two clocks can differ plus the longest time that a transaction of
`hold` can take. A timeout in the database server enforces that length (`transaction_timeout`, or `statement_timeout`
with `idle_in_transaction_session_timeout` for each of a fixed number of statements). It must also be longer than a
whole client request with all its failovers can take, because the theorem below leaves out a failover that comes later
under the same key. The Rust gateway adds the request timeout for the same reason (`retention.rs:31-43`).

The reason for the grace: a principal may spend 100 a month, and has settled 100 in January.

1. In the last second of January a hold of 50 reads `now`. Its month is January. Then it is slow.
2. February begins. The January row of 100 is deleted.
3. The hold reads the sums for January. They are 0, and it gets its 50.

The principal spent 150 of 100. With the grace, the deletion waits until no such hold can still run.

**A longer window later does not protect rows that are already deleted.** Their keys were too old under the old
window, and under the new one they are taken as new. First delete by the longer window, wait for the difference
between the two, and only then accept keys by it.

A deleted id must never come back, so ids are random or only go up. The digest `key` has to cover the time `issued`,
or an old key could come back with a new time. Totals are kept. A row of `instances` may go when it is not alive and
none of its rows is open.

What is proved is the condition behind this, in `Forgets`. `forgotten_goes_on` and `forgotten_is_not_missed` say:
delete a final row from the model at any time. If every later hold has another request id and another month, and every
later request under the same key names no row in `failover_from` and is too old for the window, then every later hold
gets the answer that it would have got, and the rest of the ledger is the same. `reconcile_all` needs that the row's
instance is retired already. That the rule above gives this condition (clocks, transaction times, and the time in the
key) is not proved.
