//! How long the operations take, and how many round trips and statements each one has.

use crate::base::{Place, Verdict, ask, request, show_answer};
use crate::room::{NOW, Room, WINDOW};
use ledger::{Event, Reason, Spent};
use ledgerstore::{Answer, Job, Store};
use std::thread;
use std::time::Instant;

const SPENT: Spent = Spent { input: 3, output: 4, cost: Some(5) };

/// The time of each run in microseconds.
#[derive(Default)]
struct Times {
    hold: Vec<u64>,
    dispatch: Vec<u64>,
    settle: Vec<u64>,
}

/// The value that this part of the values does not go over, in thousandths.
fn part(values: &mut Vec<u64>, thousandths: usize) -> u64 {
    values.sort();
    values.get((values.len() * thousandths / 1000).min(values.len().saturating_sub(1))).copied().unwrap_or(0)
}

fn show(name: &str, values: &mut Vec<u64>) -> String {
    let (median, high) = (part(values, 500), part(values, 990));
    format!("{name} {}.{:02}/{}.{:02}", median / 1000, median % 1000 / 10, high / 1000, high % 1000 / 10)
}

fn timed(store: &mut Store, job: Job, begins: &str) -> Result<u64, String> {
    let start = Instant::now();
    let answer = store.run(job);
    let time = start.elapsed().as_micros() as u64;
    let said = show_answer(&answer);
    if said.starts_with(begins) { Ok(time) } else { Err(format!("said {said}, and not {begins}")) }
}

/// Holds, dispatches and settles this many calls, one after the other.
fn calls(mut store: Store, app: u128, instance: u128, base: u128, count: u128) -> Result<Times, String> {
    let mut times = Times::default();
    // The login is not counted.
    store.run(Job::Find(1));
    for number in 1..=count {
        let id = base + number;
        let hold = Job::Hold(request(id, app, 2 * id, NOW, instance), WINDOW);
        times.hold.push(timed(&mut store, hold, "Fresh")?);
        times.dispatch.push(timed(&mut store, Job::Apply(id, Event::Dispatch), "Now")?);
        times.settle.push(timed(&mut store, Job::Apply(id, Event::Settle(SPENT)), "Now")?);
    }
    Ok(times)
}

/// This many connections at once, each with its own app or all with one.
fn crowd(room: &mut Room, connections: u128, count: u128, one_app: bool, base: u128) -> Result<Times, String> {
    let instance = room.gateway()?;
    let mut app = room.app()?;
    let mut threads = Vec::new();
    for number in 1..=connections {
        if !one_app {
            app = room.app()?;
        }
        let store = room.another();
        let base = base + number * 1_000_000;
        threads.push(thread::spawn(move || calls(store, app, instance, base, count)));
    }
    let mut all = Times::default();
    for thread in threads {
        let mut times = thread.join().map_err(|_| "a thread panicked".to_string())??;
        all.hold.append(&mut times.hold);
        all.dispatch.append(&mut times.dispatch);
        all.settle.append(&mut times.settle);
    }
    Ok(all)
}

fn show_times(name: &str, mut times: Times) -> String {
    format!(
        "\n    {name}: {}, {}, {}",
        show("hold", &mut times.hold),
        show("dispatch", &mut times.dispatch),
        show("settle", &mut times.settle)
    )
}

/// The round trips and the statements of one run of each operation.
fn trips(room: &mut Room) -> Result<String, String> {
    let (app, instance) = (room.app()?, room.gateway()?);
    let request = room.request(app, instance);
    let id = request.request;
    let (stale, doubted, next) = (room.held(app, instance)?, room.held(app, instance)?, room.new_id());
    let mark = Event::MarkUnresolved(Reason::NoUsage, request.amount);
    let jobs = [
        ("hold", Job::Hold(request, WINDOW)),
        ("dispatch", Job::Apply(id, Event::Dispatch)),
        ("mark", Job::Apply(id, mark)),
        ("settle", Job::Apply(id, Event::Settle(SPENT))),
        ("release", Job::Apply(stale, Event::Release)),
        ("undo", Job::Undo(Some(app), doubted, 1)),
        ("look", Job::Look(Some(app), id)),
        ("alive", Job::AskAlive(instance)),
        ("register", Job::Register(next)),
        ("reconcile", Job::Reconcile(next, Reason::Shutdown)),
        ("start", Job::ReconcileAll(next + 1, Reason::ProcessRestart)),
        ("stale", Job::ReleaseStale(5)),
        ("forget", Job::Forget(10, 10)),
        ("announce", Job::Announce(WINDOW.past)),
        ("adopt", Job::Adopt(10)),
        ("limit", Job::LimitKeep(None)),
        ("principal", Job::LimitPrincipal(app, 1, None)),
        ("find", Job::Find(id)),
        ("newest", Job::Newest(app, 1, request.key)),
        ("report", Job::Report(app, 2)),
    ];
    let mut out = String::from("\n    round trips/statements:");
    for (name, job) in jobs {
        let before = room.store.counts();
        let answer = room.store.run(job);
        let after = room.store.counts();
        if !matches!(answer, Answer::Done(_)) {
            return Err(format!("{name}: {}", show_answer(&answer)));
        }
        out.push_str(&format!(
            " {name} {}/{}",
            after.round_trips - before.round_trips,
            after.statements - before.statements
        ));
    }
    Ok(out)
}

pub fn timing(place: &Place) -> Verdict {
    let mut room = Room::make(place, "timing")?;
    let load = std::fs::read_to_string("/proc/loadavg").unwrap_or_default();
    let mut plain = Vec::new();
    let mut commit = Vec::new();
    for _ in 0..200 {
        let start = Instant::now();
        ask(&mut room.session, "SELECT 1")?;
        plain.push(start.elapsed().as_micros() as u64);
        let start = Instant::now();
        room.set_clock(NOW)?;
        commit.push(start.elapsed().as_micros() as u64);
    }
    let mut text = format!(
        "median/p99 in ms, load {}\n    one round trip: {}, {}",
        load.trim(),
        show("read", &mut plain),
        show("write and commit", &mut commit)
    );
    let one = crowd(&mut room, 1, 400, true, 1 << 60)?;
    text.push_str(&show_times("1 connection", one));
    let many = crowd(&mut room, 16, 50, false, 1 << 70)?;
    text.push_str(&show_times("16 connections, 16 apps", many));
    let shared = crowd(&mut room, 16, 50, true, 1 << 80)?;
    text.push_str(&show_times("16 connections, 1 app", shared));
    text.push_str(&trips(&mut room)?);
    Ok(text)
}
