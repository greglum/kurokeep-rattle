//! Two operations at the same time: the second one comes while the first one stands still at a step.
//!
//! Each pair has to end as in some order one after the other, and the second one has to wait where the rules ask for a
//! lock.

use crate::base::{Place, Verdict, expect, request, show_answer};
use crate::checks::{only_alive, sound};
use crate::room::{NOW, Room, WINDOW};
use ledger::{Event, Reason, Spent};
use ledgerstore::{Answer, Job, Outcome};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Barrier};
use std::thread;
use std::time::{Duration, Instant};

const RESTART: Reason = Reason::ProcessRestart;
const SPENT: Spent = Spent { input: 3, output: 4, cost: Some(5) };

/// A hold or a `Dispatch`, and the end of its instance.
fn fences(room: &mut Room) -> Result<u32, String> {
    let app = room.app()?;
    for step in [2, 3] {
        let instance = room.gateway()?;
        let first = room.request(app, instance);
        let pair = room.overlap(Job::Hold(first, WINDOW), step, Job::Reconcile(instance, RESTART))?;
        pair.expect("a hold, and then reconcile", "Fresh", "Reconciled(1)", true)?;
        room.expect_row(first.request, "unresolved 20 f")?;

        let instance = room.gateway()?;
        let first = room.request(app, instance);
        let next = room.new_id();
        let pair = room.overlap(Job::Hold(first, WINDOW), step, Job::ReconcileAll(next, RESTART))?;
        pair.expect("a hold, and then a start", "Fresh", "Started(true)", true)?;
        room.expect_row(first.request, "unresolved 20 f")?;
        only_alive(&mut room.session, next)?;
    }
    let instance = room.gateway()?;
    let late = room.request(app, instance);
    let pair = room.overlap(Job::Reconcile(instance, RESTART), 2, Job::Hold(late, WINDOW))?;
    pair.expect("reconcile, and then a hold", "Reconciled(0)", "InstanceRetired", true)?;

    let instance = room.gateway()?;
    let id = room.held(app, instance)?;
    let pair = room.overlap(Job::Apply(id, Event::Dispatch), 3, Job::Reconcile(instance, RESTART))?;
    pair.expect("a dispatch, and then reconcile", "Now", "Reconciled(1)", true)?;
    room.expect_row(id, "unresolved 20 t")?;

    // Here the dispatch has read which instance it is, but has no lock yet.
    let instance = room.gateway()?;
    let id = room.held(app, instance)?;
    let pair = room.overlap_freely(Job::Apply(id, Event::Dispatch), 2, Job::Reconcile(instance, RESTART))?;
    pair.expect("reconcile inside a dispatch", "InstanceRetired", "Reconciled(1)", false)?;
    room.expect_row(id, "unresolved 20 f")?;

    let instance = room.gateway()?;
    let id = room.held(app, instance)?;
    let pair = room.overlap(Job::Reconcile(instance, RESTART), 2, Job::Apply(id, Event::Dispatch))?;
    pair.expect("reconcile, and then a dispatch", "Reconciled(1)", "InstanceRetired", true)?;
    Ok(8)
}

/// Two holds that share an app, a keep, a key or a request id, and a hold and a new limit.
fn holds(room: &mut Room) -> Result<u32, String> {
    let instance = room.gateway()?;
    let (app, other) = (room.app()?, room.app()?);
    for (what, second_app) in [("one app", app), ("two apps in one keep", other)] {
        let (first, second) = (room.request(app, instance), room.request(second_app, instance));
        let pair = room.overlap(Job::Hold(first, WINDOW), 3, Job::Hold(second, WINDOW))?;
        pair.expect(what, "Fresh", "Fresh", true)?;
    }
    let first = room.request(app, instance);
    let mut second = room.request(app, instance);
    second.key = first.key;
    let pair = room.overlap(Job::Hold(first, WINDOW), 3, Job::Hold(second, WINDOW))?;
    pair.expect("one key twice", "Fresh", "Duplicate", true)?;

    let first = room.request(app, instance);
    let mut second = room.request(other, instance);
    second.request = first.request;
    let pair = room.overlap(Job::Hold(first, WINDOW), 3, Job::Hold(second, WINDOW))?;
    pair.expect("one request id twice", "Fresh", "RequestIdTaken", true)?;

    let limits = [
        Job::LimitApp(app, None),
        Job::LimitPrincipal(app, 1, None),
        Job::LimitKey(1, Some(5)),
        Job::LimitKeep(Some(5)),
    ];
    for limit in limits {
        let app = if let Job::LimitApp(_, _) = limit { app } else { room.app()? };
        let limit = if let Job::LimitPrincipal(_, _, _) = limit { Job::LimitPrincipal(app, 1, None) } else { limit };
        let mut first = room.request(app, instance);
        first.api_key = Some(1);
        let pair = room.overlap(Job::Hold(first, WINDOW), 3, limit)?;
        pair.expect("a hold, and then a limit", "Fresh", "LimitSet", true)?;
        room.run(Job::LimitKeep(None), "LimitSet")?;
        room.run(Job::LimitKey(1, None), "LimitSet")?;
    }
    // The limit of an app goes away while a hold waits for it.
    let app = room.app()?;
    let second = room.request(app, instance);
    let pair = room.overlap(Job::LimitApp(app, None), 2, Job::Hold(second, WINDOW))?;
    pair.expect("a limit goes, and then a hold", "LimitSet", "NoAppLimit", true)?;
    Ok(9)
}

/// Two events for one row, and two settlements that share a total.
fn events(room: &mut Room) -> Result<u32, String> {
    let instance = room.gateway()?;
    let app = room.app()?;
    let settle = |id| Job::Apply(id, Event::Settle(SPENT));

    let id = room.sent(app, instance)?;
    let pair = room.overlap(settle(id), 2, settle(id))?;
    pair.expect("one call settled twice", "Now", "IsSettled", true)?;

    // The first settlement of an app makes its total.
    let app = room.app()?;
    let (one, two) = (room.sent(app, instance)?, room.sent(app, instance)?);
    let pair = room.overlap(settle(one), 2, settle(two))?;
    pair.expect("two calls of one app", "Now", "Now", true)?;
    room.run(Job::Report(app, ledger::month(NOW)), "settled 14/10 ")?;

    let id = room.sent(app, instance)?;
    let pair = room.overlap(settle(id), 2, Job::Reconcile(instance, RESTART))?;
    pair.expect("a settlement, and then reconcile", "Now", "Reconciled(0)", true)?;

    let instance = room.gateway()?;
    // Holds that other pairs left open are stale too. They go first.
    room.set_clock(NOW + 100)?;
    room.run(Job::ReleaseStale(50), "ReleasedStale(")?;
    room.set_clock(NOW)?;
    let id = room.held(app, instance)?;
    room.set_clock(NOW + 100)?;
    let pair = room.overlap(Job::Apply(id, Event::Dispatch), 3, Job::ReleaseStale(50))?;
    pair.expect("a dispatch, and then the stale ones", "Now", "ReleasedStale(0)", true)?;
    room.set_clock(NOW)?;
    let id = room.held(app, instance)?;
    room.set_clock(NOW + 100)?;
    let pair = room.overlap(Job::ReleaseStale(50), 3, Job::Apply(id, Event::Dispatch))?;
    pair.expect("the stale ones, and then a dispatch", "ReleasedStale(1)", "IsReleased", true)?;
    room.set_clock(NOW)?;
    Ok(5)
}

/// Starts of gateways that overlap.
fn starts(room: &mut Room) -> Result<u32, String> {
    let (one, two) = (room.new_id(), room.new_id());
    let pair = room.overlap(Job::ReconcileAll(one, RESTART), 2, Job::ReconcileAll(two, RESTART))?;
    pair.expect("two starts", "Started(true)", "Started(true)", true)?;
    only_alive(&mut room.session, two)?;

    let one = room.new_id();
    let pair = room.overlap(Job::ReconcileAll(one, RESTART), 2, Job::ReconcileAll(one, RESTART))?;
    pair.expect("two starts with one id", "Started(true)", "Started(false)", true)?;
    only_alive(&mut room.session, one)?;

    let one = room.new_id();
    let pair = room.overlap(Job::ReconcileAll(one, RESTART), 2, Job::Register(one))?;
    pair.expect("a start and a registration", "Started(true)", "Started(false)", true)?;

    // Another process gives up an id while it starts. Reconcile doesn't take the start-up lock, so the insert of the
    // start finds the id taken, and its transaction is rolled back.
    let one = room.new_id();
    let pair = room.overlap_freely(Job::ReconcileAll(one, RESTART), 2, Job::Reconcile(one, RESTART))?;
    pair.expect("reconcile inside a start", "Started(false)", "Reconciled(0)", false)?;
    Ok(4)
}

pub fn pairs(place: &Place) -> Verdict {
    let mut room = Room::make(place, "pairs")?;
    let count = fences(&mut room)? + holds(&mut room)? + events(&mut room)? + starts(&mut room)?;
    sound(&mut room.session)?;
    Ok(format!("{count} pairs"))
}

/// Two gateways begin at the same moment, many times.
pub fn two_starts(place: &Place) -> Verdict {
    const ROUNDS: u32 = 60;
    let mut room = Room::make(place, "starts")?;
    let app = room.app()?;
    let mut first_won = 0;
    for _ in 0..ROUNDS {
        let ids = [room.new_id(), room.new_id()];
        let barrier = Arc::new(Barrier::new(2));
        let mut starts = Vec::new();
        for id in ids {
            let barrier = barrier.clone();
            let mut store = room.another();
            starts.push(thread::spawn(move || {
                barrier.wait();
                store.run(Job::ReconcileAll(id, RESTART))
            }));
        }
        for start in starts {
            let answer = start.join().map_err(|_| "a start panicked".to_string())?;
            expect("one of two starts", &answer, "Started(true)")?;
        }
        let is_first = only_alive(&mut room.session, ids[0]).is_ok();
        let (alive, gone) = if is_first { (ids[0], ids[1]) } else { (ids[1], ids[0]) };
        only_alive(&mut room.session, alive)?;
        first_won += is_first as u32;
        let request = room.request(app, gone);
        room.run(Job::Hold(request, WINDOW), "InstanceRetired")?;
        room.held(app, alive)?;
    }
    sound(&mut room.session)?;
    Ok(format!("{ROUNDS} times two starts, each time exactly one is alive, {first_won} times the first of the two"))
}

/// A gateway starts while the old one works on many connections.
pub fn start_during_work(place: &Place) -> Verdict {
    const ROUNDS: u32 = 8;
    const WORKERS: u128 = 8;
    let mut room = Room::make(place, "takeover")?;
    let app = room.app()?;
    let mut old = room.gateway()?;
    let works = Arc::new(AtomicU64::new(0));
    // A start that had to wait until the old gateway has a pause would time out here.
    let mut longest = 0;
    for round in 0..ROUNDS {
        let mut workers = Vec::new();
        for number in 0..WORKERS {
            let mut store = room.another();
            let works = works.clone();
            let base = (round as u128 * WORKERS + number + 1) << 40;
            workers.push(thread::spawn(move || -> Result<(), String> {
                let start = Instant::now();
                let mut id = base;
                while start.elapsed() < Duration::from_secs(20) {
                    id += 2;
                    let hold = store.run(Job::Hold(request(id, app, id * 2, NOW, old), WINDOW));
                    if show_answer(&hold) == "InstanceRetired" {
                        return Ok(());
                    }
                    expect("a hold of the old gateway", &hold, "Fresh")?;
                    let sent = store.run(Job::Apply(id, Event::Dispatch));
                    if show_answer(&sent) == "InstanceRetired" {
                        return Ok(());
                    }
                    expect("a dispatch of the old gateway", &sent, "Now")?;
                    // The answer of a call that was sent may still be charged after the takeover.
                    let settled = store.run(Job::Apply(id, Event::Settle(SPENT)));
                    expect("a settlement of the old gateway", &settled, "Now")?;
                    works.fetch_add(1, Ordering::SeqCst);
                }
                Err("the old gateway was never cut off".to_string())
            }));
        }
        thread::sleep(Duration::from_millis(150));
        let next = room.new_id();
        let begun = Instant::now();
        room.run(Job::ReconcileAll(next, RESTART), "Started(true)")?;
        longest = longest.max(begun.elapsed().as_millis());
        // From here on, nothing of the old one is open, although its workers may still run.
        only_alive(&mut room.session, next)?;
        for worker in workers {
            worker.join().map_err(|_| "a worker panicked".to_string())??;
        }
        only_alive(&mut room.session, next)?;
        sound(&mut room.session)?;
        old = next;
    }
    let left = room.store.run(Job::Report(app, ledger::month(NOW)));
    let Answer::Done(Outcome::Reported(report)) = left else { return Err(show_answer(&left)) };
    if report.open_tokens != 0 {
        return Err(format!("{} tokens are still open", report.open_tokens));
    }
    Ok(format!(
        "{ROUNDS} takeovers in at most {longest} ms, from {WORKERS} workers that finished {} calls. {} calls were cut \
         off and hold their bound",
        works.load(Ordering::SeqCst),
        report.unresolved_calls
    ))
}
