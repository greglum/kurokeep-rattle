# ledger

What the gateway spends: a hold before each call, the actual cost after it, and limits that no order of events can
break. This is layer L6 without its database. There is no input or output, no clock and no float. The state is a
value, each operation is a function from a state to a new state and an answer, and the time is an argument.

Costs are whole microdollars. Months are UTC calendar months, counted from January 1970.

An **account** is what spend is counted for: an app, a principal in an app, an API key, or the whole keep. Each can have
a monthly limit. Errors that start with `Idempotency` are about the idempotency key, and errors that start with `Key` are
about the API key.

## Life of a hold

| Status | Events it takes |
| --- | --- |
| `Reserved` | `Dispatch` to `Dispatched`, `Release` to `Released`, `MarkUnresolved` to `Unresolved` |
| `Dispatched` | `Settle` to `Settled`, `Release` to `Released`, `MarkUnresolved` to `Unresolved` |
| `Unresolved` | `Settle` and `OperatorSettle` to `Settled`, `OperatorRelease` to `Released` |
| `Settled`, `Released` | none |

`Settled` and `Released` are final. `Unresolved` means that the call may have cost something and nobody knows yet how
much: it goes on holding its amount until a late usage or the operator ends it.

## Use

```rust
let mut ledger = Ledger::new();
match ledger.hold(request, limits, window, now) {
    Ok(Admitted::Fresh(_)) => {}             // the only answer that allows a dispatch
    Ok(Admitted::Duplicate(id, status)) => {} // answer with that request, send nothing
    Err(error) => {}                          // refused, nothing changed
}
ledger.apply(id, Event::Dispatch);            // before the bytes go out
ledger.apply(id, Event::Settle(spent));       // or Release, or MarkUnresolved
```

| Function | What it does |
| --- | --- |
| `Ledger::hold` | Holds an amount for a request, or says why not |
| `Ledger::apply` | Applies one event to one row |
| `Ledger::reconcile` | At startup and at the end of shutdown: marks every open hold unresolved |
| `Ledger::release_stale` | Releases holds that are older than an age and were never dispatched |
| `Ledger::entry`, `Ledger::report` | Reads one row, or an app's month |
| `admit`, `step`, `add_settled`, `month` | The same decisions for one row, for a store that keeps the rows itself |
| `hold_cost`, `settled_cost` | Prices of a hold and of a finished call |

## What is proved

Every function is `#[total]`: it ends, and it cannot panic or overflow. Every contract says that the result equals a
definition in `specs/`, with nothing left open. The theorems below are about these definitions. They are in `lemmas/`,
and "always" means after any sequence of `hold`, `apply`, `reconcile` and `release_stale` on an empty ledger, with any
arguments (`run empty ops`).

**No overspend** (`Limits`, `OpenCalls`, `Granted`)

- `no_overspend`: for the limits of an app, of a principal in an app, of an API key and of the keep, in tokens and in
  cost, for every month: what is settled in that month, plus what is still held from it, is always at most the limit
  plus the overruns. An overrun is the amount by which an event raises what a row counts for. That takes a call that
  cost more than its hold, or that was marked unresolved with more than its hold.
- `never_over`: if no call costs more than was held for it, the limit itself is never passed.
- `within_the_hold` (`Prices`): a call that uses no more input and output than its hold was priced for costs no more
  than the hold, whatever part was cached or was reasoning.
- `calls_never_over`: an app never has more open calls than its limit. Here there are no overruns.
- `granted_fits`: at the moment a hold is given, everything settled this month, everything held from any month, and
  the new amount are within the limit together. The one exception is a call without a price against the cost limit of
  the keep: it counts 0.

The limit in these theorems is the highest one that was in force during the run, because an operator may change it. If
a request under a limit came without that limit, the theorems say nothing about it.

**Conservation** (`Sound`, `Balance`)

- `always_sound`: every request id has one row, and the running totals are always the sums of the settled rows.
- `conserved`: in a report, the settled, open and unresolved tokens are together what the app's rows count for, and
  the same holds for cost.
- `settle_moves`: a settlement takes the whole held amount away and charges the actual cost, to the month of the hold.
  `release_moves`: a release gives the whole amount back and charges nothing. `moves` says it for every event. No
  other row changes a sum.

**Once** (`Once`, `History`)

- `held_once`: after a request got its hold, the same request changes nothing, whatever happened in between and
  whatever the limits and the time are.
- `same_again`: a request that was refused or was a duplicate, asked again at once, gets the same answer, and the
  ledger is the same.
- `retry_answers`: until that hold is released, every request with its idempotency key and its fingerprint is answered
  with `Duplicate`, the first request's id and its status, and changes nothing. The retry may have a request id of its
  own. Its idempotency key has to be within the window still, and the app has to have limits: those two checks come
  first, and refuse otherwise. `replay_answers` is the same for the identical request.
- `one_hold_per_key`: two rows under one idempotency key that are both not released are the same row.
- `answers_reused`: under the same two conditions, a key that was used for something else is refused with
  `IdempotencyReused`, and nothing changes.
- `there_after`: a row is never lost, and its id, owner, key, month and time never change.
- `final_stays`, `final_refuses`: a settled or released row stays exactly as it is, and every event on it is refused.

**Every hold can end** (`History`)

- `can_end`: a row that is not final has an event that ends it at once, and that event always succeeds.
- `closer`: each event brings a row closer to its end. No row takes more than three.
- `holds_on`: no event lowers the amount in a row, so an unresolved call holds at least what it held before.

**After a crash** (`Recovery`)

- `none_open`: after `reconcile`, no hold is open, of any age. `reconcile_keeps`: what is held and what is settled
  stay the same, in every account and month.
- `none_stale`, `stale_ends`, `others_stay`: after `release_stale`, no reserved hold is older than the age, the ones
  that were are released, and every other row is untouched. `stale_is`: only a reserved row can be stale.
- `release_keeps`: what is settled stays the same, and no more is held than before.

**Errors** (`Causes`, `Refusals`)

`hold_refused` and `apply_refused` give the cause of every error, in terms of the rows and the request. The contract
of `hold` also fixes the order: the first of these that applies is the answer.

| Order | Error | Cause |
| --- | --- | --- |
| 1 | `IdempotencyTooOld` | The key's time plus `window.past` is before now |
| 2 | `IdempotencyFromFuture` | The key's time is after now plus `window.future` |
| 3 | `NoAppLimit` | The app has no limits |
| 4 | `IdempotencyReused` | The newest row under the key has another fingerprint |
| 5 | (`Duplicate`) | The newest row under the key answers, unless it is released and `failover_from` names it |
| 6 | `RequestIdTaken` | The request id has a row |
| 7 | `HoldTooLarge` | The tokens or the cost are over `MAX_AMOUNT` |
| 8 | `AppUnpriced` | The app has a cost limit, and the call has no price |
| 9 | `AppCallsFull` | The app has at least as many open calls as it may have |
| 10 | `AppTokensSpent`, `AppCostSpent` | What counts against the limit and the new amount are over it |
| 11 | `PrincipalUnpriced`, `PrincipalTokensSpent`, `PrincipalCostSpent` | The same for the principal in the app |
| 12 | `KeepCostSpent` | The same for the cost of the whole keep |
| 13 | `KeyUnpriced`, `KeyCostSpent` | The same for the API key, if there is one |

| Error of `apply` | Cause |
| --- | --- |
| `UnknownRequest` | No row has the id |
| `IsReserved`, `IsDispatched`, `IsUnresolved`, `IsSettled`, `IsReleased` | The row has this status, and does not take the event in it |
| `AmountTooLarge` | The row takes the event, but its tokens or cost are over `MAX_AMOUNT` |
| `TotalTooLarge` | The app's settled tokens or cost of the month would be over `MAX_AMOUNT` |

**Widths.** One row and one total have at most 2^63 - 1 tokens and microdollars, the greatest PostgreSQL `bigint`. A
larger amount is refused. Sums over rows are `u128`, and it is proved that they fit for every ledger that fits in
memory.

## Storing it

`Ledger` is a model of two tables: `entries`, with a sequence number for its order, and `totals`, with one row for
each app and month. A store keeps the tables and calls `admit`, `step` and `add_settled`. Each operation is one
transaction.

| Operation | Transaction |
| --- | --- |
| `hold` | Lock the app's limit row (`FOR UPDATE`), then the keep's lock if the keep has a limit, then the API key's row if it has one. Read the newest row under (app, principal, key), whether the request id exists, and all sums of `Used` in one statement. Call `admit`. Insert the row if the answer is `Fresh`, and otherwise write nothing |
| `apply` | Read the row `FOR UPDATE` and call `step`. If the new status is `Settled`, lock the total of its app and month, call `add_settled`, and write it. Update the row. If anything refuses, write nothing |
| `reconcile` | One `UPDATE` of all `Reserved` and `Dispatched` rows |
| `release_stale` | One `UPDATE` of the `Reserved` rows with `held_at + age < now` |
| `entry`, `report` | One read. The sums of a report come from one statement |

What the store has to get right, because the theorems are about one operation after another:

- Two holds under the same limit must not overlap. The locks above do that. They are always taken in this order.
- All sums of one decision come from one statement, so that they see one snapshot. A settlement moves an amount from
  `entries` to `totals`, and two statements could miss it or see it twice.
- `Dispatch` is committed before the first byte goes to the vendor.
- The request id is the primary key. A unique index on (app, principal, key) for rows that are not released is
  `one_hold_per_key`, checked by the database once more.
- `reconcile` runs only while no request is in flight.
- Rows must not be deleted while they count or while their idempotency key is within the window. A deleted settled row
  leaves its total in place, but the sums of principals and API keys come from the rows.

## Decisions

- **More than was held.** The actual cost is charged in full, also above the hold, and even if that passes the limit:
  the money is spent. The next hold is then refused. This is why `no_overspend` has overruns.
- **A hold counts in any month.** Against this month's limit count what this month settled and all that is still held,
  also from earlier months. A settlement goes to the month in which the hold was made.
- **No cost, no gift.** A settlement without a cost charges the held cost.
- **Unresolved never means less.** `MarkUnresolved` names the most that the call can still cost. If that is less than
  the hold, the hold stays.
- **Refused, not cut.** A price, an amount or a total over 2^63 - 1 is an error. It is never cut to the greatest
  value.
- **A released attempt gives its key away** only to a request that names it in `failover_from`. Any other retry gets
  `Duplicate` with `Released`.
- **`reconcile` has no age.** At startup no hold of the last process can be running, so all of them become unresolved.
  Only `release_stale` has an age, and it leaves dispatched holds alone, because they may have cost something.
- **`Duplicate` is not `Fresh`.** A replay gives the same ledger but another answer, because only one of the two may
  dispatch.
- **Private fields.** Every `Ledger` comes from `new` and the operations, so what is always true is true of every one.

## What is not proved

- Nothing here is about SQL, locks, isolation or crashes in the middle of a transaction. The section above says what a
  store has to do.
- That a hold covers its call. The estimate of input tokens is made elsewhere. If it is too low, there is an overrun,
  and it is counted as one.
- That a hold does end. `can_end` says that it can: somebody has to send the event. An unresolved call waits for the
  operator.
- That the limits and the time that are passed in are the right ones.
- Rate limits for each minute, idempotency keys as text, and deleting old rows are not in this crate.

## Tests

`bazel test //crates/ledger:ledger_test` runs 46 tests. The names of the replays start with the id of the conformance
case. Their expected numbers were worked out from the case texts, apart from this code.

| Area | Replayed here | Needs the server |
| --- | --- | --- |
| LEDGER | 001 to 006, 008 to 018, 020 to 028 | 007 (text of a key), 019 (rules for a request body), 020 (the list itself) |
| SPEND | 001 to 008 | 009 and 010 (reading and checking a budget) |

A replay checks the decision and the numbers of its case. HTTP status codes, error bodies and the count of calls that
reach the vendor are left to the suite. Cases 008 and 021 are about simultaneous calls: here the calls come one after
another, which is what the locks make of them.
