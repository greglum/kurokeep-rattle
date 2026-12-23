# ledger

What the gateway spends: a hold before each call, the actual cost after it, and limits that no order of events can
break. This is layer L6 without its database. There is no input or output, no clock and no float. The state is a
value, each operation is a function from a state to a new state and an answer, and the time is an argument. The rules
for a database are in [STORE.md](STORE.md).

Costs are whole microdollars. Months are UTC calendar months, counted from January 1970.

An **account** is what spend is counted for: an app, a principal in an app, an API key, or the whole keep. Each can
have a monthly limit. Errors that start with `Idempotency` are about the idempotency key, and errors that start with
`Key` are about the API key.

## Life of a hold

| Status | Events it takes |
| --- | --- |
| `Reserved` | `Dispatch` to `Dispatched`, `Release` to `Released`, `MarkUnresolved` to `Unresolved` |
| `Dispatched` | `Settle` to `Settled`, `Release` to `Released`, `MarkUnresolved` to `Unresolved` |
| `Unresolved` | `Settle` and `OperatorSettle` to `Settled`, `OperatorRelease` to `OperatorReleased` |
| `Settled`, `Released`, `OperatorReleased` | none |

The last three are final. `Released` means that nothing was sent. `OperatorReleased` means that a person decided to
charge nothing, although the vendor may have done the work. `Unresolved` means that the call may have cost something
and nobody knows yet how much: it holds the most that the call can cost until a late usage or the operator ends it.

A row has two amounts. `held` is what counts against the limits. `bound` is the most that the call can use and cost.
The request names both, and `bound` never changes. A row that becomes `Unresolved` holds its bound from then on.

Either both amounts have a cost, or neither has one.

A row also remembers in `dispatched` whether it ever took `Dispatch`, in `instance` which running gateway made it, and
in `expires_at` until when its idempotency key is good. That time is fixed when the key is first used.

An instance has to be **registered** before it can hold, and it can be **retired**. It is **alive** in between. An
instance that is not alive gets no hold and dispatches nothing, and no id can be registered twice.

## Use

```rust
let mut ledger = Ledger::new();
// The start of a single gateway. With many, each calls register(instance).
if !ledger.reconcile_all(instance, Reason::ProcessRestart) {
    return Err(IdWasUsed); // nothing changed. Draw another id and start again
}
match ledger.hold(request, limits, window, now) {
    Ok(Admitted::Fresh(_)) => {}              // the only answer that allows a dispatch
    Ok(Admitted::Duplicate(id, status)) => {} // answer with that request, send nothing
    Err(error) => {}                          // refused, nothing changed
}
ledger.apply(id, Event::Dispatch);            // before the request goes to a connection. Only if this is Ok, send it
ledger.apply(id, Event::Settle(spent));       // or Release if nothing was sent, or MarkUnresolved
```

Only the caller whose `hold` was answered with `Fresh` may send `Dispatch` and `Release` for the row, and it never sends
`Release` after its `Dispatch` was refused. The ledger can't check that. [STORE.md](STORE.md) has the whole rule.

| Function | What it does |
| --- | --- |
| `Ledger::hold` | Holds an amount for a request, or says why not |
| `Ledger::apply` | Applies one event to one row |
| `Ledger::register` | Registers a new instance, if there are many gateways. False if the id was used before |
| `Ledger::reconcile` | Retires one instance and marks its open holds unresolved, at their bound: at the end of its shutdown, or once it seems to be gone |
| `Ledger::reconcile_all` | The start of a single gateway: retires every other instance, marks all open holds unresolved, at their bound, and registers the one that starts. False, and nothing changes, if its id was used before |
| `Ledger::release_stale` | Releases holds that are older than an age and were never dispatched |
| `Ledger::entry`, `Ledger::report` | Reads one row, or an app's settled totals of one month with all that it holds now |
| `admit`, `step`, `add_settled`, `month` | The same decisions for one row, for a store that keeps the rows itself |
| `hold_cost`, `settled_cost` | Prices of a hold and of a finished call |

**Prices** have three answers. `Ok(Some(cost))` is a cost. `Ok(None)` means that the model has no price: its input
rate is 0, or its output rate is 0 and it gives output. `Rates::gives_output` says whether a model gives output, which
is whether it generates or decides. A model for embeddings does neither, so it has a price with an output rate of 0.
`Err(PriceTooLarge)` means that the input, the output or the cost is over 2^63 - 1. `hold_cost(..)?` fits straight
into `Amount::cost`, and a price that is too large does not.

**A report** of an app and a month has two parts. The settled tokens and cost are those of that month. The open and
unresolved amounts and the held cost are all that the app holds now, in whatever month it was held. So two reports of
different months have the same holds, and must not be added up.

## What is proved

Every function is `#[total]`: it ends, and it cannot panic or overflow. Every contract says that the result equals a
definition in `specs/`, with nothing left open. The theorems below are about these definitions. They are in `lemmas/`,
and "always" means after any sequence of `hold`, `apply`, `register`, `reconcile`, `reconcile_all` and `release_stale`
on an empty ledger, with any arguments (`run empty ops`).

**No overspend** (`Limits`, `Overruns`, `Margins`, `OpenCalls`, `Granted`)

- `no_overspend`: for the limits of an app, of a principal in an app, of an API key and of the keep, in tokens and in
  cost, for every month: what is settled in that month, plus what is still held from it, is always at most the limit
  plus the overruns. An overrun is the amount by which an operation raises what the rows count for, read off the
  ledger before and after it. That takes a call that cost more than its hold, or a hold that was raised to its bound.
  `refused_raises_nothing`: an event that is refused is no overrun.
- `raised_at_most`: one event overruns by at most 2^63 - 1.
- `unresolved_holds_bound`: an unresolved row always holds at least its bound, however it became unresolved. So it has
  no margin (`unresolved_has_no_margin`). The **margin** of an open row is how far its bound is above its hold.
  `bound_fits`: no bound is over 2^63 - 1.
- `overrun_bounded`: what is settled and held in a month, plus the margins of that month, is always at most the limit,
  plus the highest sum of margins that there was after any operation (`peak`), plus what was reported above the
  bounds. A hold that is raised to its bound is no overrun here: it only turns margin into hold.
- `peak_bounded`, `overrun_fixed`: for an app, and for a principal in it, that sum of margins is at most the app's
  limit of open calls times the greatest margin of one hold. So a crash can't add margins up: a call stops being open
  in the same step in which it starts to hold its bound. The one assumption left is that no call costs more than its
  bound. If one does, the excess is in the formula as an overrun.
- `never_over`: if every hold is as large as its bound, and no call costs more, the limit itself is never passed.
- `settles_within` (`Prices`): a call that uses no more input and output than its hold was priced for has a cost at
  the same rates, and it is no more than the hold, whatever part was cached or was reasoning. `within_the_hold` says
  the same about a cost that is known.
- `calls_never_over`: an app never has more open calls than its limit. Here there are no overruns.
- `granted_fits`: at the moment a hold is given, everything settled this month, everything held from any month, and
  the new amount are within each limit together. A call without a price counts 0. So it is refused if the keep is over
  its cost limit already.
- `granted_limits`: every limit that a hold was given under is at most 2^63 - 1.

The limit in these theorems is the highest one that a hold in the account was given under, because an operator may
change it. If a hold was given without that limit, the theorems say nothing about the account. Requests that were
refused do not matter. For an API key and for the keep, only the form with `peak` holds: no limit is on the number of
their open calls, so nothing bounds the sum of their margins except the limits of the apps together. If each API key
belongs to one app, as in the Rust gateway (`migrations/0004_api_keys.sql:10-11`), that app's limit of open calls bounds
the key's too. That is not proved here.

**Prices** (`Prices`): `unpriced_hold_is` and `unpriced_settlement_is` say that a call without a price has an input
rate of 0, or an output rate of 0 and a model that gives output. `priced_is` is the other way: an input rate above 0,
with an output rate above 0 or a model that gives no output, is a price. `large_hold_is` and `large_settlement_is` say
that a price that is too large has too much input, too much output or too high a cost.

**No price stays no price** (`Unpriced`)

- `hold_prices_agree`: a hold is given only if its amount and its bound both have a cost, or both have none.
- `priced_as_bound`: so the same is always true of what a row holds and its bound.
- `unpriced_stays`: a row that holds no cost never holds one later, whatever happens to it. A cost in `MarkUnresolved`
  is left out. `unpriced_settles_free`: an operator may settle such a row without a cost, and that charges none.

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

- `one_hold_per_key`: at any time, at most one row under a key is not `Released`.
- `charged_once`: of all the events that are ever applied to the rows of a key, at most one settles a row.
  `settled_is_one`: two rows under a key that are settled, at any two times, are the same row.
- `one_row_bears`: at any time, at most one row under a key is settled or unresolved. `one_ever_bears`: at any two
  times it is the same row, whatever happens in between, an operator's release too. `key_is_kept`: a row that is
  settled, unresolved or released by an operator keeps its key for ever.
- `dispatches_bounded`: the number of dispatches under one key is at most one, plus the number of times that a
  dispatched call under it was released because nothing was sent. An operator's release does not add to it.
- `later_dispatch_failed_over`: every dispatch under a key after the first is of a row whose request named, in
  `failover_from`, a row of the same key that was `Released` when the hold was given.
- `one_dispatch_without_failover`: if no request under a key names a released row of the key, at most one `Dispatch`
  is ever applied under it, whatever anyone does, including the operator. `unnamed_changes_nothing`: once a key has a
  row, each request that names no released row of it gets no hold, and changes nothing.
- `failover_gets_hold`: if the newest row under the key is `Released`, the request names it and has its fingerprint,
  and the instance is alive, then only an app without limits and the checks from `RequestIdTaken` on can refuse
  the hold. Neither the window nor `expires_at` can. `released_call_fails_over`: every open row, dispatched or not, can
  be released, and then its key goes on in this way.
- `operator_release_keeps_key`: under the key of a row that an operator released, no request ever gets a hold.
- `first_use_in_window`: a hold that takes over no row is given only within the window. So the first use of a key is,
  and only a failover may come later. Nothing in the ledger bounds how old such a chain can get: only the time that
  the caller gives to a client request does.
- `first_use_sets_expiry` (`Expiry`, like the next four): the first hold under a key fixes its `expires_at`: the key's
  time plus the `window.past` of that moment. `failover_inherits_expiry`: a failover gets the one of the row that it
  takes over.
- `one_expiry_per_key`, `expiry_never_changes`: so all rows under a key always have the same, and it never changes.
- `known_key_ignores_window`: once a key has a row, every window gives the same answer to a request under it.
- `expired_key_is_refused`: after `expires_at`, a request that takes over no row gets `IdempotencyTooOld`.
- `held_once`: after a request got its hold, the same request changes nothing, whatever happened in between and
  whatever the limits and the time are.
- `same_again`: a request that was refused or was a duplicate, asked again at once, gets the same answer, and the
  ledger is the same.
- `retry_answers`: until that hold is released, every request with its idempotency key and its fingerprint is answered
  with `Duplicate`, the first request's id and its status, and changes nothing, whatever it names in `failover_from`.
  The retry may have a request id of its own. Its instance has to be alive, the row's `expires_at` may not have passed,
  and the app has to have limits: those checks come first, and refuse otherwise. The window does not matter.
  `replay_answers` is the same for the identical request.
- `retry_names_newest`: after the release too, the answer is `Duplicate` with the id and the status of the newest row
  under the key, and nothing changes, unless that row is released and the request names it.
- `answers_reused`: under the same three conditions, a key that was used for something else is refused with
  `IdempotencyReused`, and nothing changes.

So a retry stops getting the first request's id at exactly one moment: when a failover that names the released row
gets its hold. From then on it gets the id and the status of the new row. A release alone changes only the status in
the answer, to `Released`. A settled row never gives its key away, so its answer stays for as long as the row does.

- `there_after`: a row is never lost. Its id, owner, key, month, times and instance never change, and once it was
  dispatched it says so for ever.
- `final_stays`, `final_refuses`: a final row stays exactly as it is, and every event on it is refused.

**One owner for each row** (`Callers`, `Senders`). The ledger does not see who calls it. `specs/Callers.antt` has a
history of moves, each by a numbered caller: an operation whose answer it heard or lost, or a request that it gave to a
connection. `Obeys` is the rule for callers in [STORE.md](STORE.md). If a history keeps to it:

- `only_dispatcher_releases`: if one caller's `Dispatch` of a row was accepted, no other caller sends `Release` for it.
  `refused_never_releases`: nobody sends `Release` after hearing that its own `Dispatch` was refused.
- `sent_takes_no_release`, `sent_is_never_released`: once a request was sent, nobody sends `Release` for its row. The
  row is dispatched and never `Released`. `released_was_not_sent`: a `Released` row was never sent, and never will be.
- `one_send_per_key`: at most one request is sent under a key, and only once.
- `two_rows_one_unsent`: of any two rows under one key, one is `Released` and was never sent, and never will be.
- `one_owner`: a row has one owner. This needs no rule. `a_call_obeys`: an ordinary call keeps to the rule.

`dispatch_answers`, `release_answers` and `settle_answers` (`Answers`) list every error that these events can get.
`can_mark_unresolved`: a dispatched call can always be marked unresolved, also if its usage is too large to settle.

**Every hold can end** (`History`)

- `can_end`: a row that is not final has an event that ends it at once, and that event always succeeds.
- `closer`: each event brings a row closer to its end. No row takes more than three.
- `holds_on`: no event lowers the amount in a row, so an unresolved call holds at least what it held before.

**Instances** (`Instances`, `Fences`)

- `unregistered_gets_nothing`: an instance that was never registered gets no hold, and nothing changes.
  `register_adds_one`: to register a new id makes that instance alive, and changes no other one.
  `used_id_changes_nothing`: with an id that was used before, `register` and `reconcile_all` change nothing.
- `only_starter_alive`: after `reconcile_all`, the instance that started is alive, and no other one is.
- `two_starts`, `later_start_alone`: after two starts, in either order and whatever happened in between, exactly the
  later one is alive.
- `retired_gets_nothing`, `retired_sends_nothing`: a retired instance gets `InstanceRetired` for a hold and for a
  `Dispatch`, and nothing changes. `dead_gets_nothing`, `dead_sends_nothing`: the same for every instance that is not
  alive. `rows_are_registered`, `row_fenced_by_retirement`: the instance of a row was always registered, so if it is not
  alive it was retired.
- `now_retired`, `stays_out`: `reconcile` retires its instance, and that stays so. `all_now_retired`: `reconcile_all`
  retires every instance that was registered.

**After a crash** (`Recovery`, `Fences`, `Instances`)

- `none_of_its_own_open`, `own_suspended`: after `reconcile`, no hold of that instance is open, of any age. Those that
  were open are unresolved. `others_unchanged`: the row of any other instance is exactly what it was.
- `none_open`, `all_suspended`: after `reconcile_all`, no hold is open, whoever made it.
- `retired_never_opens`: after `reconcile` of an instance, whatever comes later, no row of that instance is open. So a
  hold or a `Dispatch` that comes late can't be missed. `started_never_opens`: after `reconcile_all`, the same is true
  of every instance that was registered before.
- `reconcile_secures`, `reconcile_all_secures`: what is settled stays the same. What is held grows by exactly what the
  open rows lacked to their bounds. That can pass a limit, and then it counts against the next hold.
- `none_stale`, `stale_ends`, `others_stay`: after `release_stale`, no reserved hold is older than the age, the ones
  that were are released, and every other row is untouched. `stale_is`: only a reserved row can be stale.
- `release_keeps`: what is settled stays the same, and no more is held than before.

**Deleting rows** (`Forgets`, `Prunes`, `Clocks`, `Without`)

- `forgotten_goes_on`, `forgotten_is_not_missed`: if one final row is deleted, then every later `hold` gets the same
  answer as if the row was still there. The conditions: no later hold has its id or its month, and every later request
  under its key is no failover, comes after the row's `expires_at`, and is too old for the window of that moment. The
  last one follows from the one before it unless `window.past` has become longer.
- `deleted_row_is_unknown`: `apply` on a deleted row changes nothing, as before, but it answers `UnknownRequest`. With
  the row it was the status, or `InstanceRetired`. `other_rows_answer`: for every other row, `apply` answers as before.
- `specs/Pruning.antt` has the rule of [STORE.md](STORE.md), `Follows`: for any number of deletions, any number of
  windows, and a clock that goes back by no more than a grace period. `deleted_is_past`: under it, at every later
  hold, the month and the expiry of every deleted row are over, and each request under its key is too old.
- `no_deleted_key_is_new`: so a request under the key of a deleted row gets a hold only if it takes over a `Released`
  row of the key that is still there. `deleted_key_gets_nothing`: without a name in `failover_from` it gets none.
- `pruning_loses_nothing_else`, `pruned_store_answers`: if also no later hold has the id of a deleted row, or is a
  failover under its key, then every hold is answered as if nothing was ever deleted.
- `older_is_not_missed`: if any other row than the newest under a key is deleted, the newest is still the same.

**The operator** (`History`): `operator_states_cost`: if a cost is held for a call, an operator who settles it has
named a cost, and exactly that is charged.

**Errors** (`Causes`, `Refusals`)

`hold_refused` and `apply_refused` give the cause of every error, in terms of the rows and the request. The contract
of `hold` also fixes the order: the first of these that applies is the answer.

| Order | Error | Cause |
| --- | --- | --- |
| 1 | `InstanceRetired` | The instance of the request is not alive: it was retired, or never registered |
| 2 | `IdempotencyTooOld` | The key has a row, the `expires_at` of its newest one is before now, and the request does not take it over. Or it has no row, and its time plus `window.past` is before now |
| 3 | `IdempotencyFromFuture` | The key has no row, and its time is after now plus `window.future` |
| 4 | `NoAppLimit` | The app has no limits |
| 5 | `IdempotencyReused` | The newest row under the key has another fingerprint |
| 6 | (`Duplicate`) | The newest row under the key answers, unless it is `Released` and `failover_from` names it |
| 7 | `RequestIdTaken` | The request id has a row |
| 8 | `HoldTooLarge` | The tokens or the cost of the amount or of the bound are over `MAX_AMOUNT` |
| 9 | `PriceMismatch` | The amount has a cost and the bound has none, or the other way round |
| 10 | `LimitTooLarge` | One of the limits for tokens or for cost is over `MAX_AMOUNT`. The API key's counts if there is a key |
| 11 | `CallsLimitZero` | The app may have no open call at all |
| 12 | `AppUnpriced` | The app has a cost limit, and the call has no price |
| 13 | `AppCallsFull` | The app has at least as many open calls as it may have |
| 14 | `AppTokensSpent`, `AppCostSpent` | What counts against the limit and the new amount are over it |
| 15 | `PrincipalUnpriced`, `PrincipalTokensSpent`, `PrincipalCostSpent` | The same for the principal in the app |
| 16 | `KeepCostSpent` | The same for the cost of the whole keep. A call without a price counts 0 |
| 17 | `KeyUnpriced`, `KeyCostSpent` | The same for the API key, if there is one |

| Error of `apply` | Cause |
| --- | --- |
| `UnknownRequest` | No row has the id |
| `InstanceRetired` | The event is `Dispatch`, and the instance that made the row is retired |
| `IsReserved`, `IsDispatched`, `IsUnresolved`, `IsSettled`, `IsReleased`, `IsOperatorReleased` | The row has this status, and does not take the event in it |
| `CostMissing` | The operator settles a call that has a held cost, and names no cost |
| `AmountTooLarge` | The row takes the event, but its tokens or cost are over `MAX_AMOUNT` |
| `TotalTooLarge` | The app's settled tokens or cost of the month would be over `MAX_AMOUNT` |

**Widths.** One row and one total have at most 2^63 - 1 tokens and microdollars, the greatest PostgreSQL `bigint`. A
larger amount is refused. Sums over rows are `u128`, and it is proved that they fit for every ledger that fits in
memory.

## Storing it

[STORE.md](STORE.md) says what a store and its caller have to do: the tables, the locks, the fence for instances, the
order of commit and send, what happens after a crash, and when a row may be deleted. It names the theorem behind each
rule, if there is one. That a store or a caller keeps to the rules is not proved. [MIGRATION.md](MIGRATION.md) is the
plan for the data of the Rust gateway.

## Decisions

- **More than was held.** The actual cost is charged in full, also above the hold, and even if that passes the limit:
  the money is spent. The next hold is then refused. This is why `no_overspend` has overruns.
- **An overrun can block a later settlement.** Take an app with a limit of 2^63 - 1 tokens and two open calls. Hold 62
  tokens for call 1 and for call 2, and dispatch both. Settle call 1 with 2^63 - 1 tokens: that is taken. Settle call
  2 with 5 tokens: `TotalTooLarge`, because the month's total has no room, and call 2 stays as it was. The operator
  can mark it unresolved and release it, or settle it with 0 tokens and its real cost, or with 0 cost if the cost is
  what has no room. What was left out has to be noted somewhere else.
- **A hold counts in any month.** Against this month's limit count what this month settled and all that is still held,
  also from earlier months. A settlement goes to the month in which the hold was made.
- **No cost, no gift.** A `Settle` without a cost charges the held cost. The held cost was made for the most that the
  call was expected to use, and the vendor's report did not say less. So a report without a price is never charged
  under the hold.
- **A stated cost is charged.** `Settle` and `OperatorSettle` charge the cost that they name, also on a row that holds
  none. The money is spent, and an operator may have a bill. Only `MarkUnresolved` leaves such a cost out, because it
  makes a hold. The Rust gateway also stores what `finish` is given (`ledger.rs:189-206`), and its callers name no cost
  for a model without a price (`embed.rs:143`, `ledger.rs:445-449`, `ingest/settle.rs:85`). So a caller here whose
  `settled_cost` is `Ok(None)` settles without a cost.
- **An operator names the cost.** `OperatorSettle` without a cost is refused if a cost is held. A person who settles a
  call by hand knows its tokens, and the caller has the rates: it prices them with `settled_cost` first.
- **No price is not free.** A model that bills tokens at a plain rate of 0 has no price. No cost limit of an app, a
  principal or an API key lets its calls through. The output rate counts only if the model gives output. A wrong
  `gives_output: false` makes output look free, so say `true` if in doubt.
- **Unresolved holds the bound.** Whoever marks a row unresolved, it holds its bound, or the hold or the amount of
  `MarkUnresolved` if one of these is more. That may pass a limit. The money may be spent, so it counts.
- **Refused, not cut.** A price, an amount, a limit or a total over 2^63 - 1 is an error. It is never cut to the
  greatest value.
- **One charge for each key.** An attempt that was `Released` gives its key to a request that names it in
  `failover_from`, also if it was dispatched before. So a key can have several dispatches, one after another, and at
  most one settlement. Any request that does not name the released row gets `Duplicate` with `Released`.
- **An operator's release never allows a second send.** The vendor may have completed the call, so the key stays with
  the row, and a request that names it gets `Duplicate` with `OperatorReleased`. A client that wants the work done
  again needs a new key.
- **The window counts once.** It says whether a new key is taken, and until when the key is good. Both are fixed then.
  So as long as the row is there, another window makes no old key new, and ends no key that is still good. A failover
  belongs to a request that was let in already, so it is not refused because its key ended in the meantime.
- **One price list, or none.** The amount and the bound of a request come from the same rates, so only one of them with
  a cost is a mistake of the caller: `PriceMismatch`. If the bound alone had one, an unpriced call would hold a cost
  after a crash that no limit was asked for. If the amount alone had one, an unresolved call would hold less than it can
  cost, and nobody would know.
- **An instance has to be registered.** Otherwise the start of a single gateway could not retire an instance that has no
  row yet, and two gateways that start together could both spend.
- **A retired instance stays retired.** An instance that only seems to be gone is cut off, instead of trusted. So
  nobody has to know that it is really gone. Only `release_stale` has an age, and it leaves dispatched holds alone,
  because they may have cost something. A hold that was made at the greatest time a `u64` can have is never older than
  any age, so `release_stale` never takes it. It can still be released or reconciled.
- **`Duplicate` is not `Fresh`.** A replay gives the same ledger but another answer, because only one of the two may
  dispatch.
- **Private fields.** Every `Ledger` comes from `new` and the operations, so what is always true is true of every one.

## What differs from the Rust gateway

| Subject | Here | In the Rust gateway |
| --- | --- | --- |
| `Settle` without a cost | Charges the held cost | Stores no cost, which counts as 0 |
| `OperatorSettle` without a cost | Refused if a cost is held | Prices the tokens itself. It asks for a cost if the model has cache or reasoning rates, takes the price of one query for a search, and the held cost for the rest |
| `MarkUnresolved` with less than the hold | The hold stays | The new amount replaces the hold (`ledger.rs:211-217`) |
| An open row at a restart | Holds its bound from then on | Keeps its estimate (`ledger.rs:336-346`), so it can still cost more than it holds |
| An operator's release | A status of its own, which never gives the key away. This is stricter than the ledger there, and the same as what its HTTP paths can do: see below | One released state (`ledger.rs:311`), and the check for a failover does not tell them apart (`accounting/mod.rs:218`) |
| A model with a rate of 0 and no price, on a private connection without a login | It has no cost, so a cost limit of the app, the principal or the API key refuses it | Such a connection may serve it (`connection/mod.rs:142-147`), and its rates are used as they are, zeros too (`accounting/mod.rs:246`). So a cost limit takes it as a call that costs 0, or that costs its input only |
| A cost over 2^63 - 1 | An error of its own | Cut to 2^63 - 1 (`accounting/pricing.rs:281-286`) |
| Order of the checks | Request id and size of the amount come before all limits | The request id is only checked by the insert, after the limits |
| Limits over 2^63 - 1, or 0 calls | Refused with each hold, by name | 0 calls are refused when a limit is written. Sums stop at 2^63 - 1, so a limit of just that is never passed |
| When a key that has a row is too old | By the time that its row stores, whatever the window is now | By the window of now (`accounting/mod.rs:76-81`). It stores a time too (`accounting/mod.rs:181-193`), but only its cleanup reads it (`retention.rs:52-55`) |
| When a key that has a row is from the future | Never: `window.future` counts only for a new key | By the skew of now, for each request (`accounting/mod.rs:76-81`). So it refuses a retry if the skew was made shorter, or the clock went back. Here the retry gets its answer: a refusal would lead the client to a new key, and to a second charge |
| `NoAppLimit` and duplicates | `NoAppLimit` comes first | Its HTTP paths look for a duplicate first (`gateway_dispatch.rs:453-459`), and find a missing allowance later (`accounting/mod.rs:173-179`). [MIGRATION.md](MIGRATION.md) says how to keep that |
| A call without a price that becomes unresolved | Holds no cost, whatever `MarkUnresolved` names | The statement takes the cost that it is given (`ledger.rs:216`). Its caller works out both costs from the same prices (`accounting/mod.rs:254-259`, `ledger.rs:67`) |
| Recovery | For one instance, or for all, and one that is not alive is refused | For all. One process serves a database at a time (`crates/server/src/instance_lock.rs:29`) |

Paths are in `crates/resources/src/` of the Rust gateway, unless they begin with `crates/`.

[MIGRATION.md](MIGRATION.md) also lists what is the same in both.

**Left to another layer.** The Rust gateway refuses a rate of 0 for writing to the cache when a model is saved
(`connection/mod.rs:101-103`, `109-111`, `127-132`), unless the connection may be used without a price. Here such a
rate is taken as it is, and tokens written to the cache then cost nothing. The admin API (L8) must refuse it before it
stores the rates.

## What is not proved

- Nothing here is about SQL, locks, isolation or crashes in the middle of a transaction. [STORE.md](STORE.md) says
  what a store has to do, and nobody has checked a store against it.
- That an instance id is new for each start, and that a gateway stops when it is told that its instance is not alive.
- That the time in a key is the same in each request that has the key. The digest has to cover it.
- That a bound covers its call. It is worked out elsewhere. If it is too low, there is an overrun, and it is counted
  as one.
- That a hold does end. `can_end` says that it can: somebody has to send the event. An unresolved call waits for the
  operator.
- That a `Release` is true. If the vendor was reached after all, a failover sends the request a second time.
- That callers keep to `Obeys`, and that a store keeps to `Follows`. If a second caller releases a row that the first
  has dispatched, the model lets a failover send again (the test `a_release_by_a_second_caller_lets_a_call_be_sent_twice`).
- That a grace period is long enough for the clock of the database and for every failover.
- That the limits and the time that are passed in are the right ones, and that `gives_output` is.
- Rate limits for each minute and idempotency keys as text are not in this crate. Deleting a row is only in the model:
  `Ledger` has no function for it.

## Tests

`bazel test //crates/ledger:ledger_test` runs 86 tests. The names of the replays start with the id of the conformance
case. Their expected numbers were worked out from the case texts, apart from this code.

| Area | Replayed here | Needs the server |
| --- | --- | --- |
| LEDGER | 001 to 006, 008 to 018, 020 to 028 | 007 (text of a key), 019 (rules for a request body) |
| SPEND | 001 to 008 | 009 and 010 (reading and checking a budget) |

Three of these are replayed only in part. 002 is about a streamed call: here it is the settlement with the tokens that
the stream reported, and not the stream. 016 names tokens and no cost: here that is refused, and then settled with the
cost that a caller gets from the plain rates. 020 is a list of unresolved calls: here it is the number and the amount
of them in a report, and not the list.

A replay checks the decision and the numbers of its case. HTTP status codes, error bodies and the count of calls that
reach the vendor are left to the suite. Cases 008 and 021 are about simultaneous calls: here the calls come one after
another, which is what the locks make of them.
