//! Single sequences that a store can get wrong while it does what each operation asks for.

use crate::base::{Place, Verdict, ask, expect, show_answer};
use crate::checks::{number, sound};
use crate::relay::{Harm, Relay};
use crate::room::{NOW, Room, WINDOW};
use ledger::{Event, MAX_AMOUNT, Reason, Spent, Window};
use ledgerstore::{Answer, Job, Outcome, Store};
use std::sync::{Arc, Barrier};
use std::thread;

/// Two workers dispatch one call. Only one of them may send it.
pub fn second_dispatch(place: &Place) -> Verdict {
    let mut room = Room::make(place, "second")?;
    let (app, instance) = (room.app()?, room.gateway()?);
    let mut only_one = 0;
    for _ in 0..40 {
        let id = room.held(app, instance)?;
        let barrier = Arc::new(Barrier::new(2));
        let mut workers = Vec::new();
        for _ in 0..2 {
            let barrier = barrier.clone();
            let mut store = room.another();
            workers.push(thread::spawn(move || {
                barrier.wait();
                show_answer(&store.run(Job::Apply(id, Event::Dispatch)))
            }));
        }
        let mut said = Vec::new();
        for worker in workers {
            said.push(worker.join().map_err(|_| "a worker panicked".to_string())?);
        }
        said.sort();
        if said[0] != "IsDispatched" || !said[1].starts_with("Now") {
            return Err(format!("the two workers got {said:?}"));
        }
        only_one += 1;
        // The one that was refused leaves the row alone, and the other one settles its call.
        room.expect_row(id, "dispatched 10 t")?;
        room.run(Job::Apply(id, Event::Settle(Spent { input: 1, output: 1, cost: Some(1) })), "Now")?;
    }
    sound(&mut room.session)?;
    Ok(format!("{only_one} times two workers, and each time only one may send"))
}

/// A worker doesn't know whether its `Dispatch` was committed. It was not, and then another worker dispatches the call.
/// To take the first one back must not release what the second one sent.
pub fn others_dispatch_is_kept(place: &Place) -> Verdict {
    let mut room = Room::make(place, "others")?;
    let (app, instance) = (room.app()?, room.gateway()?);
    let id = room.held(app, instance)?;
    let relay = Relay::start(place, Harm::Cut, 3)?;
    let mut settings = place.settings(&relay.address, "others");
    settings.attempts = 1;
    let mut first = Store::new(settings);
    let answer = first.run(Job::Apply(id, Event::Dispatch));
    let Answer::InDoubt(token) = answer else {
        return Err(format!("the cut dispatch said {}", show_answer(&answer)));
    };
    room.run(Job::Apply(id, Event::Dispatch), "Now")?;
    expect("taking the first one back", &first.run(Job::Undo(None, id, token)), "IsDispatched")?;
    room.expect_row(id, "dispatched 10 t")?;

    // Without the second worker, it is released.
    let id = room.held(app, instance)?;
    expect("taking a lost one back", &first.run(Job::Undo(None, id, token)), "Now")?;
    room.expect_row(id, "released_no_charge 10 f")?;
    Ok("the call of the other worker stays".to_string())
}

/// `Window::past` grows from 100 to 200 and to 500, and a row whose key is good under the longest of them stays.
pub fn window_grows_twice(place: &Place) -> Verdict {
    let mut room = Room::bare(place, "grows")?;
    let (app, instance) = (room.app()?, room.gateway()?);
    // One minute before April. The names of the times are those of the sequence: the hold is at 1000.
    let april = 90 * 86400;
    let at = |second: u64| april - 1060 + second;
    room.set_clock(at(1000))?;
    room.run(Job::Announce(100), "Windows(uses 100, keeps 100 ")?;
    let mut first = room.request(app, instance);
    first.issued = at(1000);
    let window = |past| Window { past, future: 60 };
    room.run(Job::Hold(first, window(100)), "Fresh")?;
    room.run(Job::Apply(first.request, Event::Dispatch), "Now")?;
    room.run(Job::Apply(first.request, Event::Settle(Spent { input: 1, output: 1, cost: Some(1) })), "Now")?;

    let mut replay = room.request(app, instance);
    replay.key = first.key;
    replay.issued = first.issued;
    // Under 500 the key is good until 1500, so its row stays until all of that and the grace of 10 are over.
    room.set_clock(at(1105))?;
    room.run(Job::Announce(200), "Windows(uses 100, keeps 200 ")?;
    room.set_clock(at(1111))?;
    room.run(Job::Forget(10, 100), "Forgotten(0)")?;
    room.set_clock(at(1205))?;
    let longest = format!("Windows(uses 100, keeps 500 since {}, ", at(1205));
    room.run(Job::Announce(500), &longest)?;
    // The same once more, or a shorter one, changes nothing. So each gateway can announce its own when it starts.
    room.set_clock(at(1300))?;
    room.run(Job::Announce(500), &longest)?;
    room.run(Job::Announce(200), &longest)?;
    for second in [1311, 1411, 1510] {
        room.set_clock(at(second))?;
        room.run(Job::Forget(10, 100), "Forgotten(0)")?;
        room.run(Job::Hold(replay, window(500)), "IdempotencyTooOld")?;
    }
    room.set_clock(at(1511))?;
    room.run(Job::Forget(10, 100), "Forgotten(1)")?;
    // Holds use 500 only when all that was deleted before the announcement is too old for it.
    room.set_clock(at(1714))?;
    room.run(Job::Adopt(10), "Windows(uses 100, ")?;
    room.run(Job::Hold(replay, window(500)), "IdempotencyTooOld")?;
    room.set_clock(at(1715))?;
    room.run(Job::Adopt(10), "Windows(uses 500, ")?;
    room.run(Job::Hold(replay, window(500)), "IdempotencyTooOld")?;
    let mut old = room.request(app, instance);
    old.issued = at(1300);
    room.run(Job::Hold(old, window(500)), "Fresh")?;
    room.run(Job::Announce(MAX_AMOUNT + 1), "LimitRefused")?;
    Ok("the row stays for the longest window, and holds use that one later".to_string())
}

/// The database clock steps back after a row was deleted. Its key and its month stay over.
pub fn clock_steps_back(place: &Place) -> Verdict {
    let mut room = Room::bare(place, "back")?;
    let (app, instance) = (room.app()?, room.gateway()?);
    let april = 90 * 86400;
    let mut first = room.request(app, instance);
    first.issued = april - 30;
    let window = Window { past: 100, future: 60 };
    room.set_clock(april - 30)?;
    room.run(Job::Announce(100), "Windows")?;
    room.run(Job::Hold(first, window), "Fresh")?;
    room.run(Job::Apply(first.request, Event::Release), "Now")?;
    room.set_clock(april + 131)?;
    room.run(Job::Forget(60, 100), "Forgotten(1)")?;
    room.set_clock(april - 20)?;
    let mut replay = room.request(app, instance);
    replay.key = first.key;
    replay.issued = first.issued;
    room.run(Job::Hold(replay, window), "IdempotencyTooOld")?;
    // A new key gets a hold, in the month and at the time that the ledger has reached.
    let mut fresh = room.request(app, instance);
    fresh.issued = april + 100;
    let answer = room.run(Job::Hold(fresh, window), "Fresh")?;
    if !show_answer(&answer).contains(&format!("month 3 at {}", april + 131)) {
        return Err(format!("the new hold is {}", show_answer(&answer)));
    }
    // The clock catches up, and `clock_high` says nothing any more.
    room.set_clock(april + 500)?;
    let mut later = room.request(app, instance);
    later.issued = april + 500;
    let answer = room.run(Job::Hold(later, window), "Fresh")?;
    if !show_answer(&answer).contains(&format!("at {}", april + 500)) {
        return Err(format!("the later hold is {}", show_answer(&answer)));
    }
    Ok("the time never goes before the last deletion".to_string())
}

/// Those that lock many rows, at the same time, over rows that lie in the opposite order. Nobody may meet a deadlock.
pub fn opposite_order(place: &Place) -> Verdict {
    const ROUNDS: u32 = 60;
    const ROWS: u32 = 300;
    let mut room = Room::make(place, "opposite")?;
    let app = room.app()?;
    let mut released = 0;
    let mut suspended = 0;
    for round in 0..ROUNDS {
        let old = room.gateway()?;
        let next = room.new_id();
        let direction = if round % 2 == 0 { "DESC" } else { "ASC" };
        ask(
            &mut room.session,
            &format!(
                "TRUNCATE ledger.entries; INSERT INTO ledger.entries (request_id, app_id, principal_id, key_hash, \
                 request_hash, month, held_at, expires_at, held_tokens, bound_tokens, state, dispatched, instance_id, \
                 issued, written_by) \
                 SELECT lpad(to_hex(n), 32, '0')::uuid, '{app:032x}'::uuid, '{app:032x}'::uuid, lpad(to_hex(n), 64, '0'), \
                 repeat('0', 64), 2, {NOW} - 100, {NOW} + 100, 1, 2, 'reserved', false, '{old:032x}'::uuid, {NOW} - 100, \
                 '{old:032x}'::uuid FROM generate_series(1, {ROWS}) n ORDER BY n {direction}"
            ),
        )?;
        let jobs = [
            Job::Reconcile(old, Reason::Shutdown),
            Job::ReconcileAll(next, Reason::ProcessRestart),
            Job::ReleaseStale(10),
            Job::ReleaseStale(20),
        ];
        let barrier = Arc::new(Barrier::new(jobs.len()));
        let mut workers = Vec::new();
        for job in jobs {
            let barrier = barrier.clone();
            let mut store = room.another();
            workers.push(thread::spawn(move || {
                // The first job of a store logs in, so do that before.
                store.run(Job::Find(1));
                barrier.wait();
                let answer = store.run(job);
                (answer, store.counts().conflicts)
            }));
        }
        for worker in workers {
            let (answer, conflicts) = worker.join().map_err(|_| "a worker panicked".to_string())?;
            if conflicts > 0 {
                return Err(format!("round {round}: a deadlock, although every job locks in one order"));
            }
            match answer {
                Answer::Done(Outcome::Released(count)) => released += count,
                Answer::Done(Outcome::Reconciled(count)) => suspended += count,
                Answer::Done(Outcome::Started(true)) => {}
                other => return Err(format!("round {round}: {}", show_answer(&other))),
            }
        }
        let open = number(&mut room.session, "SELECT COUNT(*) FROM ledger.entries WHERE state = 'reserved'")?;
        if open != 0 {
            return Err(format!("round {round}: {open} rows are still open"));
        }
    }
    Ok(format!("{ROUNDS} rounds over {ROWS} rows, no deadlock. Released {released}, reconciled {suspended} by id"))
}

/// A usage that doesn't fit is refused and writes nothing, and the call can still be marked.
pub fn settlement_too_large(place: &Place) -> Verdict {
    let mut room = Room::make(place, "large")?;
    let (app, instance) = (room.app()?, room.gateway()?);
    let (one, two) = (room.sent(app, instance)?, room.sent(app, instance)?);
    let spent = |input| Event::Settle(Spent { input, output: 0, cost: Some(1) });
    room.run(Job::Apply(one, spent(MAX_AMOUNT + 1)), "AmountTooLarge")?;
    room.expect_row(one, "dispatched 10 t")?;
    // The first settlement of the app was refused, so there is no total yet.
    if number(&mut room.session, "SELECT COUNT(*) FROM ledger.totals")? != 0 {
        return Err("a refused settlement left a total".to_string());
    }
    room.run(Job::Apply(one, spent(MAX_AMOUNT)), "Now")?;
    room.run(Job::Apply(two, spent(1)), "TotalTooLarge")?;
    room.expect_row(two, "dispatched 10 t")?;
    room.run(ledgerstore::unusable(two), "Now")?;
    room.expect_row(two, "unresolved 20 t")?;
    sound(&mut room.session)?;
    Ok("both are refused, and MarkUnresolved holds the bound".to_string())
}

/// Somebody else has a lock for longer than the store waits.
pub fn lock_takes_too_long(place: &Place) -> Verdict {
    let mut room = Room::make(place, "slow")?;
    let (app, instance) = (room.app()?, room.gateway()?);
    let sent = room.sent(app, instance)?;
    let mut settings = place.settings(&place.address, "slow");
    settings.server_wait = 300;
    let mut store = Store::new(settings);
    ask(&mut room.session, "BEGIN")?;
    ask(&mut room.session, "SELECT 1 FROM ledger.app_limits FOR UPDATE")?;
    ask(&mut room.session, "SELECT 1 FROM ledger.entries FOR UPDATE")?;
    let request = room.request(app, instance);
    let settle = Job::Apply(sent, Event::Settle(Spent { input: 1, output: 1, cost: Some(1) }));
    expect("a hold", &store.run(Job::Hold(request, WINDOW)), "NotDone(TooSlow)")?;
    expect("a settlement", &store.run(settle), "NotDone(TooSlow)")?;
    ask(&mut room.session, "ROLLBACK")?;
    if number(&mut room.session, "SELECT COUNT(*) FROM ledger.entries")? != 1 {
        return Err("a hold that was not done left a row".to_string());
    }
    room.expect_row(sent, "dispatched 10 t")?;
    // The same connection works again.
    expect("the hold after it", &store.run(Job::Hold(request, WINDOW)), "Fresh")?;
    expect("the settlement after it", &store.run(settle), "Now")?;
    if store.counts().logins != 1 {
        return Err(format!("{} logins", store.counts().logins));
    }
    Ok("nothing is written, and the connection goes on".to_string())
}
