//! What time it is, what comes too late, and what is deleted.

use crate::base::{Place, Verdict, amount, ask, ask_one, expect, request, show_answer};
use crate::checks::number;
use crate::relay::{Harm, Relay};
use crate::room::{AMPLE, Room};
use ledger::{AppLimit, Event, PrincipalLimit, Reason, Spent, Window};
use ledgerstore::{Answer, Job, Store};
use std::thread;
use std::time::Duration;

/// A hold waits two seconds for a lock. It is made at the time when it got the lock, and not when it began to wait.
/// This is the one scenario with the clock of the schema itself.
pub fn time_after_the_locks(place: &Place) -> Verdict {
    let mut session = place.fresh("late", false)?;
    let mut store = place.store("late");
    expect("a registration", &store.run(Job::Register(1)), "Started(true)")?;
    expect("a limit", &store.run(Job::LimitApp(1, Some(AMPLE))), "LimitSet")?;
    expect("a window", &store.run(Job::Announce(3600)), "Windows(uses 3600, ")?;
    // Not `ledger.clock()`, which is what is tried here.
    let clock = "SELECT floor(extract(epoch FROM clock_timestamp()))::bigint";
    let begun = number(&mut session, clock)?;
    ask(&mut session, "BEGIN")?;
    ask(&mut session, "SELECT 1 FROM ledger.app_limits FOR UPDATE")?;
    let hold = Job::Hold(request(1, 1, 10, begun, 1), Window { past: 3600, future: 60 });
    let waiting = thread::spawn(move || store.run(hold));
    thread::sleep(Duration::from_millis(2300));
    let free = number(&mut session, clock)?;
    ask(&mut session, "COMMIT")?;
    let answer = waiting.join().map_err(|_| "the hold panicked".to_string())?;
    expect("the hold", &answer, "Fresh")?;
    let held_at = number(&mut session, "SELECT held_at FROM ledger.entries")?;
    if held_at < free || free < begun + 2 {
        return Err(format!("began at {begun}, got the lock at {free}, and was held at {held_at}"));
    }
    Ok("the time of a hold is after its locks".to_string())
}

/// A new limit is on its way when its sender gives up. Then somebody sets another one. That one stays.
pub fn late_limit(place: &Place) -> Verdict {
    let mut room = Room::make(place, "limits")?;
    let mut count = 0;
    for kind in 0..4 {
        for step in [1, 2] {
            let app = room.app()?;
            let limit = |tokens: u64| match kind {
                0 => Job::LimitApp(app, Some(AppLimit { tokens, cost: Some(tokens), calls: 1 })),
                1 => Job::LimitPrincipal(app, 1, Some(PrincipalLimit { tokens, cost: Some(tokens) })),
                2 => Job::LimitKey(app, Some(tokens)),
                _ => Job::LimitKeep(Some(tokens)),
            };
            room.run(limit(100), "LimitSet")?;
            let relay = Relay::start(place, Harm::Late, step)?;
            let mut settings = place.settings(&relay.address, "limits");
            settings.attempts = 1;
            let answer = Store::new(settings).run(limit(111));
            if matches!(answer, Answer::Done(_)) {
                return Err(format!("a lost limit said {}", show_answer(&answer)));
            }
            room.run(limit(222), "LimitSet")?;
            relay.await_over()?;
            let (table, column) = [
                ("app_limits", "app_id"),
                ("principal_limits", "app_id"),
                ("api_key_limits", "api_key_id"),
                ("keep_limit", ""),
            ][kind];
            let which = if kind == 3 { String::new() } else { format!("WHERE {column} = '{app:032x}'::uuid") };
            let now = number(&mut room.session, &format!("SELECT cost_limit_micros FROM ledger.{table} {which}"))?;
            if now != 222 {
                return Err(format!("in {table}, a limit that came late at step {step} replaced the newer one: {now}"));
            }
            count += 1;
        }
    }
    Ok(format!("{count} times the newer limit stays"))
}

/// A row is deleted, and right after that a gateway comes with a longer window, under which the key of the row would be
/// good again. The database doesn't let that window count yet.
pub fn window_after_deletion(place: &Place) -> Verdict {
    let mut room = Room::bare(place, "longer")?;
    let (app, instance) = (room.app()?, room.gateway()?);
    let april = 90 * 86400;
    let long = Window { past: 10_000, future: 60 };
    room.set_clock(april - 30)?;
    // Without any window nothing is deleted, and an older key gets nothing.
    let mut early = room.request(app, instance);
    early.issued = april - 31;
    room.run(Job::Hold(early, long), "IdempotencyTooOld")?;
    room.run(Job::Forget(10, 100), "Forgotten(0)")?;
    room.run(Job::Adopt(10), "Windows(uses 0, keeps 0 ")?;

    room.run(Job::Announce(100), "Windows(uses 100, ")?;
    let mut first = room.request(app, instance);
    first.issued = april - 30;
    room.run(Job::Hold(first, long), "Fresh")?;
    room.run(Job::Apply(first.request, Event::Dispatch), "Now")?;
    room.run(Job::Apply(first.request, Event::Settle(Spent { input: 1, output: 1, cost: Some(1) })), "Now")?;
    room.set_clock(april + 81)?;
    room.run(Job::Forget(10, 100), "Forgotten(1)")?;
    let mut replay = room.request(app, instance);
    (replay.key, replay.issued) = (first.key, first.issued);
    room.run(Job::Hold(replay, long), "IdempotencyTooOld")?;
    room.run(Job::Announce(10_000), "Windows(uses 100, keeps 10000 ")?;
    room.run(Job::Hold(replay, long), "IdempotencyTooOld")?;
    room.set_clock(april + 81 + 10_010)?;
    room.run(Job::Adopt(10), "Windows(uses 10000, ")?;
    room.run(Job::Hold(replay, long), "IdempotencyTooOld")?;
    Ok("the key of a deleted row stays too old".to_string())
}

/// Rows under one key are deleted from old to new, and none while another one has to stay. What is held always stays.
pub fn forget_by_key(place: &Place) -> Verdict {
    let mut room = Room::bare(place, "forget")?;
    let (app, instance) = (room.app()?, room.gateway()?);
    let window = Window { past: 200, future: 60 };
    let (april, may) = (90 * 86400, 120 * 86400);
    room.set_clock(april - 100)?;
    room.run(Job::Announce(200), "Windows")?;
    let mut first = room.request(app, instance);
    first.issued = april - 100;
    room.run(Job::Hold(first, window), "Fresh")?;
    room.run(Job::Apply(first.request, Event::Release), "Now")?;
    let mut kept = room.request(app, instance);
    kept.issued = april - 100;
    room.run(Job::Hold(kept, window), "Fresh")?;
    room.run(Job::Apply(kept.request, Event::MarkUnresolved(Reason::NoUsage, amount(1, Some(1)))), "Now")?;

    // The failover comes in April, so its row has to stay for the sums of April.
    room.set_clock(april + 10)?;
    let mut second = room.request(app, instance);
    (second.key, second.issued, second.failover_from) = (first.key, first.issued, Some(first.request));
    room.run(Job::Hold(second, window), "Fresh")?;
    room.run(Job::Apply(second.request, Event::Dispatch), "Now")?;
    room.run(Job::Apply(second.request, Event::Settle(Spent { input: 1, output: 1, cost: Some(1) })), "Now")?;
    room.set_clock(april + 1000)?;
    room.run(Job::Forget(10, 100), "Forgotten(0)")?;

    // In May both may go, one at a time. The older one goes first, or a late failover from it would get a second hold.
    room.set_clock(may + 1000)?;
    room.run(Job::Forget(10, 1), "Forgotten(1)")?;
    let left = ask_one(
        &mut room.session,
        "SELECT encode(uuid_send(request_id), 'hex') FROM ledger.entries WHERE state = 'settled'",
    )?;
    if left != format!("{:032x}", second.request) {
        return Err(format!("the row that is left is {left}"));
    }
    room.run(Job::Forget(10, 100), "Forgotten(1)")?;
    room.set_clock(may + 90 * 86400)?;
    room.run(Job::Forget(10, 100), "Forgotten(0)")?;
    room.expect_row(kept.request, "unresolved 20 f")?;
    Ok("old to new, all under one key, and never what is held".to_string())
}
