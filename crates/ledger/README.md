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

A row also remembers in `dispatched` whether it ever took `Dispatch`, and in `instance` which running gateway made it.
Neither changes back.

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
| `Ledger::reconcile` | Marks the open holds of one instance unresolved: at the end of its shutdown, or once it is known to be gone |
| `Ledger::reconcile_all` | Marks every open hold unresolved: only at the start of a single gateway |
| `Ledger::release_stale` | Releases holds that are older than an age and were never dispatched |
| `Ledger::entry`, `Ledger::report` | Reads one row, or an app's settled totals of one month with all that it holds now |
| `admit`, `step`, `add_settled`, `month` | The same decisions for one row, for a store that keeps the rows itself |
| `hold_cost`, `settled_cost` | Prices of a hold and of a finished call |

**Prices** have three answers. `Ok(Some(cost))` is a cost. `Ok(None)` means that the model has no price: its
input rate is 0, or its output rate is 0 and it gives output. `Rates::gives_output` says whether a model gives output,
which is whether it generates or decides. A model for embeddings does neither, so it has a price with an output rate of
0. `Err(PriceTooLarge)` means that the input and output tokens together, or the cost, are
over 2^63 - 1. `hold_cost(..)?` fits straight into `Amount::cost`, and a price that is too large does not.

**A report** of an app and a month has two parts. The settled tokens and cost are those of that month. The open and
unresolved amounts and the held cost are all that the app holds now, in whatever month it was held. So two reports of
different months have the same holds, and must not be added up.

## What is proved

Every function is `#[total]`: it ends, and it cannot panic or overflow. Every contract says that the result equals a
definition in `specs/`, with nothing left open. The theorems below are about these definitions. They are in `lemmas/`,
and "always" means after any sequence of `hold`, `apply`, `reconcile`, `reconcile_all` and `release_stale` on an empty
ledger, with any arguments (`run empty ops`).

**No overspend** (`Limits`, `Overruns`, `Margins`, `OpenCalls`, `Granted`)

- `no_overspend`: for the limits of an app, of a principal in an app, of an API key and of the keep, in tokens and in
  cost, for every month: what is settled in that month, plus what is still held from it, is always at most the limit
  plus the overruns. An overrun is the amount by which an event raises what a row counts for, read off the ledger
  before and after it. That takes a call that cost more than its hold, or that was marked unresolved with more than
  its hold. `refused_raises_nothing`: an event that is refused is no overrun.
- `raised_at_most`: one event overruns by at most 2^63 - 1. Without an assumption about the caller there is no other
  bound: not on the sum, and not on how many events do it.
- `overrun_bounded`: a bound for a caller that knows the most that each call can cost, such as a byte bound that is
  fixed at dispatch. The margin of a held row is how far that bound is above its hold. If no settlement and no
  unresolved amount goes over the bound (or over the hold, if that is more), and the margins of all rows that are held
  in the account and month add up to at most `room` each time a hold is given, then the spend is at most the limit plus
  `room`. The margins of unresolved rows count too, and no limit is on their number: the caller has to keep the sum
  small.
- `never_over`: if no call costs more than was held for it, the limit itself is never passed.
- `settles_within` (`Prices`): a call that uses no more input and output than its hold was priced for has a cost at the
  same rates, and it is no more than the hold, whatever part was cached or was reasoning. `within_the_hold` says the
  same about a cost that is known.
- `calls_never_over`: an app never has more open calls than its limit. Here there are no overruns.
- `granted_fits`: at the moment a hold is given, everything settled this month, everything held from any month, and
  the new amount are within each limit together. A call without a price counts 0. So it is refused if the keep is over
  its cost limit already.
- `granted_limits`: every limit that a hold was given under is at most 2^63 - 1.

The limit in these theorems is the highest one that a hold in the account was given under, because an operator may
change it. If a hold was given without that limit, the theorems say nothing about the account. Requests that were
refused do not matter.

**Prices** (`Prices`): `unpriced_hold_is` and `unpriced_settlement_is` say that a call without a price has an input rate
of 0, or an output rate of 0 and a model that gives output. `priced_is` is the other way: an input rate above 0, with an
output rate above 0 or a model that gives no output, is a price. `large_hold_is` and `large_settlement_is` say that a
price that is too large has too many tokens or too high a cost.

**Months** (`Months`): the month of a time takes a fixed number of steps. The contract of `month` says that it is the
same as in the simple definition, which counts months off one by one. `month_is`: it is the only month that started by
then and has not ended.

**Conservation** (`Sound`, `Balance`)

- `always_sound`: every request id has one row, and the running totals are always the sums of the settled rows.
- `conserved`: in a report, the settled, open and unresolved tokens are together what the app's rows count for, and
  the same holds for cost.
- `settle_moves`: a settlement takes the whole held amount away and charges the actual cost, to the month of the hold.
  `release_moves`: a release gives the whole amount back and charges nothing. `moves` says it for every event. No
  other row changes a sum.

**Once** (`Once`, `Charges`, `Attempts`, `Failovers`, `Handovers`, `Retries`, `History`)

One client request may be tried on several targets under one idempotency key. Each try is a row of its own.

- `one_hold_per_key`: at any time, at most one row under a key is not released.
- `charged_once`: of all the events that are ever applied to the rows of a key, at most one settles a row.
  `settled_is_one`: two rows under a key that are settled, at any two times, are the same row.
- `one_row_bears`: at any time, at most one row under a key is settled or unresolved. `one_ever_bears`: if no operator
  releases a call between two times, the row that is settled or unresolved is the same at both. With such a release it
  can be another one, and no theorem can say more: see "One charge for each key" below.
- `later_dispatch_failed_over`: every dispatch under a key after the first is of a row whose request named, in
  `failover_from`, a row of the same key that was released when the hold was given.
- `one_dispatch_without_failover`: if no request under a key names a released row of the key, at most one `Dispatch` is
  ever applied under it, whatever anyone does, including the operator. `unnamed_changes_nothing`: once a key has a row,
  each request that names no released row of it gets no hold, and changes nothing.
- `failover_gets_hold`: if the newest row under the key is released, the request names it and has its fingerprint, then
  only the window, an app without limits and the checks from `RequestIdTaken` on can refuse the hold. `released_call_fails_over`: every row
  that is not final, dispatched or not, can be released, and then its key goes on in this way.
- `held_once`: after a request got its hold, the same request changes nothing, whatever happened in between and
  whatever the limits and the time are.
- `same_again`: a request that was refused or was a duplicate, asked again at once, gets the same answer, and the
  ledger is the same.
- `retry_answers`: until that hold is released, every request with its idempotency key and its fingerprint is answered
  with `Duplicate`, the first request's id and its status, and changes nothing, whatever it names in `failover_from`.
  The retry may have a request id of its own. Its idempotency key has to be within the window still, and the app has to
  have limits: those two checks come first, and refuse otherwise. `replay_answers` is the same for the identical request.
- `retry_names_newest`: after the release too, the answer is `Duplicate` with the id and the status of the newest row
  under the key, and nothing changes, unless that row is released and the request names it.
- `answers_reused`: under the same two conditions, a key that was used for something else is refused with
  `IdempotencyReused`, and nothing changes.

So a retry stops getting the first request's id at exactly one moment: when a failover that names the released row gets
its hold. From then on it gets the id and the status of the new row. A release alone changes only the status in the
answer, to `Released`. A settled row never gives its key away, so its answer stays for as long as the row does.

- `there_after`: a row is never lost. Its id, owner, key, month, time and instance never change, and once it was
  dispatched it says so for ever.
- `final_stays`, `final_refuses`: a settled or released row stays exactly as it is, and every event on it is refused.

**Every hold can end** (`History`)

- `can_end`: a row that is not final has an event that ends it at once, and that event always succeeds.
- `closer`: each event brings a row closer to its end. No row takes more than three.
- `holds_on`: no event lowers the amount in a row, so an unresolved call holds at least what it held before.

**After a crash** (`Recovery`)

- `none_of_its_own_open`, `own_suspended`: after `reconcile`, no hold of that instance is open, of any age. Those that
  were open are unresolved. `others_unchanged`: the row of any other instance is exactly what it was.
- `none_open`, `all_suspended`: after `reconcile_all`, no hold is open, whoever made it.
- `reconcile_keeps`, `reconcile_all_keeps`: what is held and what is settled stay the same, in every account and month.
- `none_stale`, `stale_ends`, `others_stay`: after `release_stale`, no reserved hold is older than the age, the ones
  that were are released, and every other row is untouched. `stale_is`: only a reserved row can be stale.
- `release_keeps`: what is settled stays the same, and no more is held than before.

**The operator** (`History`): `operator_states_cost`: if a cost is held for a call, an operator who settles it has named
a cost, and exactly that is charged.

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
| 8 | `LimitTooLarge` | One of the limits for tokens or for cost is over `MAX_AMOUNT` |
| 9 | `CallsLimitZero` | The app may have no open call at all |
| 10 | `AppUnpriced` | The app has a cost limit, and the call has no price |
| 11 | `AppCallsFull` | The app has at least as many open calls as it may have |
| 12 | `AppTokensSpent`, `AppCostSpent` | What counts against the limit and the new amount are over it |
| 13 | `PrincipalUnpriced`, `PrincipalTokensSpent`, `PrincipalCostSpent` | The same for the principal in the app |
| 14 | `KeepCostSpent` | The same for the cost of the whole keep. A call without a price counts 0 |
| 15 | `KeyUnpriced`, `KeyCostSpent` | The same for the API key, if there is one |

| Error of `apply` | Cause |
| --- | --- |
| `UnknownRequest` | No row has the id |
| `IsReserved`, `IsDispatched`, `IsUnresolved`, `IsSettled`, `IsReleased` | The row has this status, and does not take the event in it |
| `CostMissing` | The operator settles a call that has a held cost, and names no cost |
| `AmountTooLarge` | The row takes the event, but its tokens or cost are over `MAX_AMOUNT` |
| `TotalTooLarge` | The app's settled tokens or cost of the month would be over `MAX_AMOUNT` |

**Widths.** One row and one total have at most 2^63 - 1 tokens and microdollars, the greatest PostgreSQL `bigint`. A
larger amount is refused. Sums over rows are `u128`, and it is proved that they fit for every ledger that fits in
memory.

## Storing it

**This section is a specification for the store, and nothing in it is proved here.** The theorems are about one
operation after another. They carry over to a database if its transactions, run at the same time, have the same effect
as in some order one by one. These rules are there for that.

`Ledger` is a model of two tables: `entries`, with a sequence number for its order, and `totals`, with one row for each
app and month. A store calls `admit`, `step` and `add_settled`. Each operation is one transaction.

**Isolation.** `READ COMMITTED`, on purpose: there each statement sees all that was committed before it began. So a
statement that runs after a lock was granted sees what the last holder of the lock wrote. Under `REPEATABLE READ` or
`SERIALIZABLE` the snapshot can be older than the wait for the lock.

**Locks.** Every transaction takes the locks that it needs in this order, and holds them until it ends. No two can then
wait for each other.

1. The app's row in the table of limits, `FOR UPDATE`.
2. The principal's row in the table of limits, if there is one, `FOR UPDATE`.
3. One advisory lock for the whole keep.
4. One advisory lock for the API key.
5. Rows of `entries`, `FOR UPDATE`, by request id from low to high.
6. The row of `totals` for the app and month, `FOR UPDATE`.

| Operation | Locks | Then |
| --- | --- | --- |
| `hold` | 1, 2, 3, and 4 if the request has an API key | Read all limits. Read the newest row under (app, principal, key), whether the request id exists, and all sums of `Used`, in one statement. Call `admit`. Insert the row if the answer is `Fresh`, and otherwise write nothing |
| `apply` | 5 for its row, and 6 if the event settles it | Call `step`, and `add_settled` for a settlement. Write both rows. If anything refuses, roll back |
| `reconcile` | 5 for the open rows of the instance | Update them |
| `reconcile_all` | 5 for all open rows | Update them |
| `release_stale` | 5 for the `Reserved` rows with `held_at + age < now` | Update them |
| Changing a limit | 1 for an app, 1 and 2 for a principal, 3 for the keep, 4 for an API key | Write it. Refuse a limit over 2^63 - 1, and 0 calls |
| `entry`, `report` | none | One statement |

- **Every lock has a statement of its own**, before the statement that reads. A lock in the same statement as the sums
  is granted after the snapshot was taken.
- **Limits are read after the locks are held**, those of the app, the principal, the API key and the keep. If the keep's
  limit can change while the gateway runs, lock 3 is always taken, because only then is it known whether there is one.
  Holds then run one at a time in the whole keep. If the limit is fixed at the start, and is the same for every instance,
  a store may leave lock 3 out when there is none.
- **An app without a limits row** can't spend, so there is nothing to lock: answer `NoAppLimit`, after the two checks
  of the window.
- **One statement for one decision.** A settlement moves an amount from `entries` to `totals`. Two statements could miss
  it, or see it twice. A settlement at the same moment is seen in full or not at all, and either is an order.
- **The first settlement of a month** has no total to lock. Insert a total of 0 with `ON CONFLICT DO NOTHING`, then
  read it `FOR UPDATE`, then add.
- **The request id is the primary key** of `entries`. Without lock 3, two apps can send one id at the same moment and
  share no lock. If the insert of a hold breaks this key, roll back and answer `RequestIdTaken`.
- **A second index** is `one_hold_per_key`, checked by the database once more: unique on (app, principal, key) for rows
  that are not released. With the locks above nothing breaks it. If something does, roll back and
  report a fault.
- **A row that waited for its lock** is checked again. `release_stale` and both forms of reconciling must not touch a row
  that got another status in the meantime.
- **One clock.** `now` comes from the database clock, for `hold` and for `release_stale`, so that `held_at` and `now` can
  be compared. Read it once for each operation, after its locks 1 to 4, and not as the start of the transaction. Do the sum `held_at + age` in a type that cannot overflow.
- **`Dispatch` is committed before the first byte goes to the vendor.** If the commit fails or its result is unknown,
  send nothing. The order is: open the connection, commit `Dispatch` durably, then write the first request byte.
- **`Release` needs proof that nothing was sent**, such as a connection that was never made. It gives the key to a
  failover, which sends the request again. A vendor that answered, with whatever error, was reached: that is
  `MarkUnresolved`, and such a call has no failover. The same goes for a connection that broke after the first byte.
- **A failover names the row that it saw released.** The gateway sets `failover_from` itself, to the attempt that it
  has just released, and never takes it from a client.
- **The fingerprint covers the route, not the target.** All targets of one client request must have the same one, or the
  second is refused with `IdempotencyReused`.
- **Instances.** Each start of a gateway draws a new random id. An instance reconciles its own id at the end of its
  shutdown, when none of its calls is running. Another one may do it only after it knows that the first is gone, for
  example because it got an advisory lock that every instance holds while it lives. All database sessions of the first
  must have ended too, or a hold that it was still committing is missed. `reconcile_all` is for a keep with one gateway,
  before it takes its first request.
- **A report takes no lock.** It can show a settlement of one call before a hold that began earlier and commits a moment
  later. So a report is for people to read, and no decision may be made from it.

**Deleting.** Never delete a row that is held. A settled or a released row may go when both are true: the UTC month of
its hold is over, and `held_at + window.future + window.past` is before now, each by more than the clocks can differ.
Until then the sums of principals and API keys need it, or its idempotency key does. A deleted id must never come back,
so ids are random or only go up. The digest `key` has to cover the time `issued`, or an old key could come back with a new
time. Totals are kept.

## Decisions

- **More than was held.** The actual cost is charged in full, also above the hold, and even if that passes the limit:
  the money is spent. The next hold is then refused. This is why `no_overspend` has overruns.
- **An overrun can block a later settlement.** Take an app with a limit of 2^63 - 1 tokens and two open calls. Hold 62
  tokens for call 1 and for call 2, and dispatch both. Settle call 1 with 2^63 - 1 tokens: that is taken. Settle call 2
  with 5 tokens: `TotalTooLarge`, because the month's total has no room, and call 2 stays as it was. The operator can
  mark it unresolved and release it, or settle it with 0 tokens and its real cost, or with 0 cost if the cost is what
  has no room. What was left out has to be noted somewhere else.
- **A hold counts in any month.** Against this month's limit count what this month settled and all that is still held,
  also from earlier months. A settlement goes to the month in which the hold was made.
- **No cost, no gift.** A `Settle` without a cost charges the held cost. The held cost was made for the most that the
  call was expected to use, and the vendor's report did not say less. So a report without a price is never charged under
  the hold.
- **An operator names the cost.** `OperatorSettle` without a cost is refused if a cost is held. A person who settles a
  call by hand knows its tokens, and the caller has the rates: it prices them with `settled_cost` first.
- **No price is not free.** A model that bills tokens at a plain rate of 0 has no price. No cost limit of an app, a
  principal or an API key lets its calls through. The output rate counts only if the model gives output. A wrong
  `gives_output: false` makes output look free, so say `true` if in doubt.
- **Unresolved never means less.** `MarkUnresolved` names the most that the call can still cost. If that is less than
  the hold, the hold stays.
- **Refused, not cut.** A price, an amount, a limit or a total over 2^63 - 1 is an error. It is never cut to the greatest
  value.
- **One charge for each key.** An attempt that was released gives its key to a request that names it in
  `failover_from`, also if it was dispatched before. So a key can have several dispatches, one after another, and at most
  one settlement. There is one kind of release, and it always means that nothing was charged. Any request that does not
  name the released row gets `Duplicate` with `Released`.
- **An operator can allow a second send.** An operator's release counts like any other. If the vendor did complete the
  unresolved call, and a request then names it in `failover_from`, the vendor gets the same request twice and may bill
  both, while the ledger charges at most one. The second call can become unresolved too. This is a known property of the
  Rust gateway that is kept here. The gateway's own loop names only a row that it has just released itself, so this
  takes a caller that names an older one.
- **Reconciling has no age.** An instance that is gone runs nothing, so all its open holds become unresolved. Only
  `release_stale` has an age, and it leaves dispatched holds alone, because they may have cost something. A hold that was
  made at the greatest time a `u64` can have is never older than any age, so `release_stale` never takes it. It can
  still be released or reconciled.
- **`Duplicate` is not `Fresh`.** A replay gives the same ledger but another answer, because only one of the two may
  dispatch.
- **Private fields.** Every `Ledger` comes from `new` and the operations, so what is always true is true of every one.

## What differs from the Rust gateway

| Subject | Here | In the Rust gateway |
| --- | --- | --- |
| `Settle` without a cost | Charges the held cost | Stores no cost, which counts as 0 |
| `OperatorSettle` without a cost | Refused if a cost is held | Prices the tokens itself. It asks for a cost if the model has cache or reasoning rates, takes the price of one query for a search, and the held cost for the rest |
| `MarkUnresolved` with less than the hold | The hold stays | The new amount replaces the hold |
| A model with a rate of 0 and no price, on a private connection without a login | It has no cost, so a cost limit of the app, the principal or the API key refuses it | Such a connection may serve it (`connection/mod.rs:142-147`), and its rates are used as they are, zeros too (`accounting/mod.rs:246`). So a cost limit takes it as a call that costs 0, or that costs its input only |
| A price that is too large | An error of its own | Cut to 2^63 - 1 |
| Order of the checks | Request id and size of the amount come before all limits | The request id is only checked by the insert, after the limits |
| Limits over 2^63 - 1, or 0 calls | Refused with each hold, by name | 0 calls are refused when a limit is written. Sums stop at 2^63 - 1, so a limit of just that is never passed |
| Recovery | For one instance, or for all | For all |

Paths are in `crates/resources/src/` of the Rust gateway.

The same in both:

- An exhausted keep refuses a call without a price.
- **Which models have a price** (`config/model.rs:89-93`): the input rate is above 0, and the output rate is above 0 or
  the model neither generates nor decides.
- **When a key moves** (`accounting/mod.rs:218`): `failover_from` names the row that has the key, and the status of that
  row is `released_no_charge`. That is its only released status, and the same as `Released` here. The gateway sets it
  when nothing was sent (`ledger.rs:206-210`), when an operator says so (`ledger.rs:311`), and for a stale hold
  (`ledger.rs:360`). The check does not ask which of the three it was, or whether the row was dispatched.
- **What counts as not sent** (`model/http.rs:49-69`): a request that could not be built, or a connection that was not
  made. Every HTTP status, also 429 and 503, leaves the call unresolved. So a vendor that refuses a call with an answer
  causes no failover in either.
- **Who asks for a failover** (`gateway_dispatch.rs:274-283`): the gateway's loop over the targets of a route, after it
  released the last attempt.

## What is not proved

- Nothing here is about SQL, locks, isolation or crashes in the middle of a transaction. "Storing it" says what a store
  has to do, and nobody has checked a store against it.
- That an instance id is new for each start, and that an instance is gone when another one reconciles it.
- That a hold covers its call. The estimate of input tokens is made elsewhere. If it is too low, there is an overrun,
  and it is counted as one. That a bound for `overrun_bounded` is true is up to the caller too.
- That a hold does end. `can_end` says that it can: somebody has to send the event. An unresolved call waits for the
  operator.
- That a `Release` is true. If the vendor was reached after all, a failover sends the request a second time.
- That the limits and the time that are passed in are the right ones, and that `gives_output` is.
- Rate limits for each minute, idempotency keys as text, and deleting old rows are not in this crate.

## Tests

`bazel test //crates/ledger:ledger_test` runs 66 tests. The names of the replays start with the id of the conformance
case. Their expected numbers were worked out from the case texts, apart from this code.

| Area | Replayed here | Needs the server |
| --- | --- | --- |
| LEDGER | 001 to 006, 008 to 018, 020 to 028 | 007 (text of a key), 019 (rules for a request body) |
| SPEND | 001 to 008 | 009 and 010 (reading and checking a budget) |

Three of these are replayed only in part. 002 is about a streamed call: here it is the settlement with the tokens that
the stream reported, and not the stream. 016 names tokens and no cost: here that is refused, and then settled with the
cost that a caller gets from the plain rates. 020 is a list of unresolved calls: here it is the number and the amount of
them in a report, and not the list.

A replay checks the decision and the numbers of its case. HTTP status codes, error bodies and the count of calls that
reach the vendor are left to the suite. Cases 008 and 021 are about simultaneous calls: here the calls come one after
another, which is what the locks make of them.
