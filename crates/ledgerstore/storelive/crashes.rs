//! Each operation, harmed at each of its steps in each way, and then either finished by the store or left behind by a
//! gateway that is gone.
//!
//! What the tables have to hold is not worked out here. Each operation runs once without harm, and gives the state after
//! it. A harmed one must leave the state before it or the state after it, as its answer says.

use crate::base::{Place, Verdict, amount, ask, request, show_answer};
use crate::checks::{difference, dump, only_alive, sound};
use crate::relay::{Harm, Relay, await_server};
use ledger::{AppLimit, Event, PrincipalLimit, Reason, Spent, Window};
use ledgerstore::{Answer, Job, Outcome, Store};
use pgclient::Connection;
use std::thread;

/// In March 1970. All rows but one are of this month.
const NOW: u64 = 6_000_000;
/// In January 1970.
const LONG_AGO: u64 = 1_000_000;
const WINDOW: Window = Window { past: 86400, future: 60 };
const GATEWAY: u128 = 1;
/// The gateway that starts after a crash.
const NEXT: u128 = 99;
const LANES: usize = 6;

/// The rows at the beginning, by their request id.
const RESERVED: u128 = 1;
const DISPATCHED: u128 = 2;
const UNRESOLVED: u128 = 3;
const STALE: u128 = 4;
const OLD: u128 = 5;
const RELEASED: u128 = 6;
const KEY_OF_RELEASED: u128 = 160;
/// A request that has no row yet.
const NEW: u128 = 10;

const SPENT: Spent = Spent { input: 4, output: 5, cost: Some(6) };

fn ops() -> Vec<(&'static str, Job)> {
    let app = AppLimit { tokens: 5000, cost: None, calls: 7 };
    let principal = PrincipalLimit { tokens: 4000, cost: Some(3000) };
    let mut failover = request(NEW, 1, KEY_OF_RELEASED, NOW, GATEWAY);
    failover.failover_from = Some(RELEASED);
    vec![
        ("hold", Job::Hold(request(NEW, 1, 10, NOW, GATEWAY), WINDOW)),
        ("failover", Job::Hold(failover, WINDOW)),
        ("dispatch", Job::Apply(RESERVED, Event::Dispatch)),
        ("settle", Job::Apply(DISPATCHED, Event::Settle(SPENT))),
        ("release", Job::Apply(RESERVED, Event::Release)),
        ("take_back", Job::Undo(Some(1), RESERVED, 77)),
        ("mark_unresolved", Job::Apply(DISPATCHED, Event::MarkUnresolved(Reason::NoUsage, amount(12, Some(12))))),
        ("operator_settle", Job::Apply(UNRESOLVED, Event::OperatorSettle(SPENT))),
        ("operator_release", Job::Apply(UNRESOLVED, Event::OperatorRelease)),
        ("register", Job::Register(20)),
        ("reconcile", Job::Reconcile(GATEWAY, Reason::Shutdown)),
        ("reconcile_all", Job::ReconcileAll(21, Reason::ProcessRestart)),
        ("release_stale", Job::ReleaseStale(500)),
        ("forget", Job::Forget(100, 100)),
        ("announce", Job::Announce(3 * WINDOW.past)),
        ("adopt", Job::Adopt(100)),
        ("limit_app", Job::LimitApp(1, Some(app))),
        ("limit_principal", Job::LimitPrincipal(1, 1, Some(principal))),
        ("limit_key", Job::LimitKey(1, Some(77))),
        ("limit_keep", Job::LimitKeep(None)),
    ]
}

/// The operations that a crash of the whole server is tried on.
const MAIN: [&str; 7] = ["hold", "dispatch", "settle", "release", "reconcile", "reconcile_all", "release_stale"];

const TABLES: [&str; 8] =
    ["retention", "instances", "app_limits", "principal_limits", "api_key_limits", "keep_limit", "entries", "totals"];

struct Bench {
    place: Place,
    database: String,
    session: Connection,
    before: String,
}

fn done(store: &mut Store, job: Job) -> Result<(), String> {
    match store.run(job) {
        Answer::Done(
            Outcome::Held(Ok(_))
            | Outcome::Applied(Ok(_))
            | Outcome::Started(true)
            | Outcome::LimitSet
            | Outcome::Windows(_),
        ) => Ok(()),
        other => Err(format!("while the bench was set up: {}", show_answer(&other))),
    }
}

impl Bench {
    fn make(place: &Place, database: &str) -> Result<Bench, String> {
        let mut session = place.fresh(database, true)?;
        let mut store = place.store(database);
        ask(&mut session, &format!("UPDATE ledger.test_clock SET at = {LONG_AGO}"))?;
        done(&mut store, Job::Register(GATEWAY))?;
        // The second window is not in use yet, but could be since long.
        done(&mut store, Job::Announce(WINDOW.past))?;
        done(&mut store, Job::Announce(2 * WINDOW.past))?;
        done(&mut store, Job::LimitApp(1, Some(AppLimit { tokens: 1000, cost: Some(1000), calls: 9 })))?;
        done(&mut store, Job::LimitKeep(Some(900)))?;
        done(&mut store, Job::Hold(request(OLD, 1, 50, LONG_AGO, GATEWAY), WINDOW))?;
        done(&mut store, Job::Apply(OLD, Event::Release))?;
        let rows = [(STALE, NOW - 1000), (RESERVED, NOW), (DISPATCHED, NOW), (UNRESOLVED, NOW), (RELEASED, NOW)];
        for (id, at) in rows {
            ask(&mut session, &format!("UPDATE ledger.test_clock SET at = {at}"))?;
            done(&mut store, Job::Hold(request(id, 1, 100 + 10 * id, at, GATEWAY), WINDOW))?;
        }
        done(&mut store, Job::Apply(RELEASED, Event::Release))?;
        for id in [DISPATCHED, UNRESOLVED] {
            done(&mut store, Job::Apply(id, Event::Dispatch))?;
        }
        done(&mut store, Job::Apply(UNRESOLVED, Event::MarkUnresolved(Reason::StreamEnded, amount(11, Some(11)))))?;
        for table in TABLES {
            ask(&mut session, &format!("CREATE TABLE public.{table} AS TABLE ledger.{table}"))?;
        }
        let before = dump(&mut session)?;
        Ok(Bench { place: place.clone(), database: database.to_string(), session, before })
    }

    /// Puts the tables back to the beginning, in one transaction.
    fn reset(&mut self) -> Result<(), String> {
        let mut text = String::from("TRUNCATE ");
        text.push_str(&TABLES.map(|table| format!("ledger.{table}")).join(", "));
        for table in TABLES {
            let system = if table == "entries" { "OVERRIDING SYSTEM VALUE" } else { "" };
            text.push_str(&format!("; INSERT INTO ledger.{table} {system} SELECT * FROM public.{table}"));
        }
        if ask(&mut self.session, &text).is_err() {
            // A crash of the server ended this session too.
            await_server(&self.place)?;
            self.session = self.place.open(&self.database)?;
            ask(&mut self.session, &text)?;
        }
        Ok(())
    }

    fn store(&self, address: &str, attempts: u32, harm: Harm) -> Store {
        let mut settings = self.place.settings(address, &self.database);
        settings.attempts = attempts;
        if harm == Harm::Stall {
            settings.server_wait = 300;
        }
        Store::new(settings)
    }

    /// Runs jobs without harm. Gives the last answer, the state after it, and the steps that the last job took.
    fn plain(&mut self, jobs: &[Job]) -> Result<(String, String, usize), String> {
        self.reset()?;
        let mut store = self.store(&self.place.address, 1, Harm::Pause);
        let mut said = String::new();
        let mut steps = 0;
        for job in jobs {
            let earlier = store.counts().round_trips;
            said = show_answer(&store.run(*job));
            steps = (store.counts().round_trips - earlier) as usize;
        }
        Ok((said, dump(&mut self.session)?, steps))
    }
}

/// What an operation does without harm.
struct Known {
    said: String,
    after: String,
    steps: usize,
    /// The states in which a `Dispatch` was taken back: after a `Release`, with and without the `Dispatch`.
    undone: Vec<String>,
}

fn known(bench: &mut Bench, job: Job) -> Result<Known, String> {
    let (said, after, steps) = bench.plain(&[job])?;
    let mut undone = Vec::new();
    if let Job::Apply(id, Event::Dispatch) = job {
        undone.push(bench.plain(&[Job::Apply(id, Event::Release)])?.1);
        undone.push(bench.plain(&[job, Job::Apply(id, Event::Release)])?.1);
    }
    Ok(Known { said, after, steps, undone })
}

/// Whether the state is one that the answer allows. `ended` asks that the store found out what happened.
fn judge(known: &Known, before: &str, job: Job, answer: &Answer, state: &str, ended: bool) -> Result<(), String> {
    let said = show_answer(answer);
    let is_before = state == before;
    let is_after = state == known.after;
    let fits = match answer {
        // A second run of one of these counts only what the first one left, or finds its row released. All others say
        // what they did.
        Answer::Done(_) => match job {
            Job::Reconcile(_, _) | Job::ReleaseStale(_) | Job::Forget(_, _) | Job::Undo(_, _, _) => is_after,
            _ => is_after && said == known.said,
        },
        Answer::Withdrawn(_) => known.undone.iter().any(|undone| state == *undone),
        Answer::NotDone(_) => is_before && !ended,
        Answer::TakeNewId => is_before || is_after,
        Answer::InDoubt(_) => (is_before || is_after) && !ended,
    };
    if fits {
        return Ok(());
    }
    Err(format!(
        "said {said}, and the state is not one that this allows. From the state before: {}. From the state after: {}",
        difference(before, state),
        difference(&known.after, state)
    ))
}

/// The store goes on by itself until it knows the answer.
fn finished(bench: &mut Bench, known: &Known, job: Job, harm: Harm, step: usize) -> Result<Answer, String> {
    bench.reset()?;
    let relay = Relay::start(&bench.place, harm, step)?;
    let mut store = bench.store(&relay.address, 200, harm);
    let answer = store.run(job);
    relay.await_over()?;
    if is_crash(harm) {
        await_server(&bench.place)?;
        bench.session = bench.place.open(&bench.database)?;
    }
    let state = dump(&mut bench.session)?;
    // After a stall the server may have been too slow for the short wait of that store.
    judge(known, &bench.before, job, &answer, &state, harm != Harm::Stall)?;
    sound(&mut bench.session)?;
    Ok(answer)
}

/// The gateway is gone after the harm. The next one starts, maybe while the old transaction is still on its way.
fn left(bench: &mut Bench, known: &Known, job: Job, harm: Harm, step: usize) -> Result<Answer, String> {
    bench.reset()?;
    let relay = Relay::start(&bench.place, harm, step)?;
    let answer = bench.store(&relay.address, 1, harm).run(job);
    let mut next = bench.store(&bench.place.address, 200, Harm::Pause);
    if harm != Harm::Late {
        relay.await_over()?;
        if is_crash(harm) {
            await_server(&bench.place)?;
            bench.session = bench.place.open(&bench.database)?;
        }
        let state = dump(&mut bench.session)?;
        judge(known, &bench.before, job, &answer, &state, false)?;
    }
    let started = next.run(Job::ReconcileAll(NEXT, Reason::ProcessRestart));
    if show_answer(&started) != "Started(true)" {
        return Err(format!("the next gateway did not start: {}", show_answer(&started)));
    }
    if let Job::Register(id) = job {
        // An id whose start is unknown is given up. Its registration may still be on its way.
        next.run(Job::Reconcile(id, Reason::ProcessRestart));
    }
    relay.await_over()?;
    only_alive(&mut bench.session, NEXT)?;
    sound(&mut bench.session)?;
    for (what, job) in [
        ("a hold", Job::Hold(request(30, 1, 900, NOW, GATEWAY), WINDOW)),
        ("a dispatch", Job::Apply(RESERVED, Event::Dispatch)),
    ] {
        let said = show_answer(&next.run(job));
        if said != "InstanceRetired" && !(what == "a dispatch" && said.starts_with("Is")) {
            return Err(format!("the old gateway still got {what}: {said}"));
        }
    }
    let state = dump(&mut bench.session)?;
    if let Some(row) = state.lines().find(|line| line.contains(" reserved ") || line.contains(" dispatched ")) {
        return Err(format!("an open row: {row}"));
    }
    Ok(answer)
}

fn is_crash(harm: Harm) -> bool {
    matches!(harm, Harm::Crash | Harm::CrashAfter | Harm::CrashUnheard)
}

fn name_of(harm: Harm) -> &'static str {
    match harm {
        Harm::Cut => "cut",
        Harm::Unheard => "unheard",
        Harm::Late => "late",
        Harm::Terminate => "terminate",
        Harm::TerminateAfter => "terminate_after",
        Harm::Stall => "stall",
        Harm::Pause => "pause",
        Harm::Crash => "crash",
        Harm::CrashUnheard => "crash_unheard",
        Harm::CrashAfter => "crash_after",
    }
}

/// How often each kind of answer came: done, withdrawn, a new id, not done, in doubt.
type Tally = [u64; 5];

fn note(tally: &mut Tally, answer: &Answer) {
    let at = match answer {
        Answer::Done(_) => 0,
        Answer::Withdrawn(_) => 1,
        Answer::TakeNewId => 2,
        Answer::NotDone(_) => 3,
        Answer::InDoubt(_) => 4,
    };
    tally[at] += 1;
}

/// Every operation of this lane, with every harm at every step, in both ways.
fn lane(place: &Place, number: usize, lanes: usize, harms: &[Harm], main_only: bool) -> Result<Tally, String> {
    let mut bench = Bench::make(place, &format!("crash_{number}"))?;
    let mut tally = [0; 5];
    for (at, (name, job)) in ops().into_iter().enumerate() {
        if at % lanes != number || (main_only && !MAIN.contains(&name)) {
            continue;
        }
        let known = known(&mut bench, job)?;
        if known.after == bench.before {
            return Err(format!("{name} changes nothing: {}", known.said));
        }
        for harm in harms {
            for step in 1..=known.steps {
                let place = format!("{name}, {} at step {step} of {}", name_of(*harm), known.steps);
                let answer = finished(&mut bench, &known, job, *harm, step);
                note(&mut tally, &answer.map_err(|why| format!("{place}, finished: {why}"))?);
                if *harm != Harm::Stall {
                    let answer = left(&mut bench, &known, job, *harm, step);
                    note(&mut tally, &answer.map_err(|why| format!("{place}, left behind: {why}"))?);
                }
            }
        }
    }
    Ok(tally)
}

fn told(tally: Tally) -> String {
    let [done, withdrawn, new_id, not_done, in_doubt] = tally;
    format!(
        "{} cases: {done} done, {withdrawn} withdrawn, {new_id} new ids, {not_done} not done, {in_doubt} in doubt",
        tally.iter().sum::<u64>()
    )
}

/// The connection, or the server process of the session, ends at each step.
pub fn connections(place: &Place) -> Verdict {
    let harms = [Harm::Cut, Harm::Unheard, Harm::Late, Harm::Terminate, Harm::TerminateAfter, Harm::Stall];
    let mut lanes = Vec::new();
    for number in 0..LANES {
        let place = place.clone();
        lanes.push(thread::spawn(move || lane(&place, number, LANES, &harms, false)));
    }
    let mut sum = [0; 5];
    let mut bad = Vec::new();
    for lane in lanes {
        match lane.join() {
            Ok(Ok(tally)) => {
                for (at, number) in tally.iter().enumerate() {
                    sum[at] += number;
                }
            }
            Ok(Err(why)) => bad.push(why),
            Err(_) => bad.push("a thread panicked".to_string()),
        }
    }
    if bad.is_empty() { Ok(told(sum)) } else { Err(bad.join("\n")) }
}

/// The whole server is killed at each step, and comes back.
pub fn servers(place: &Place) -> Verdict {
    lane(place, 0, 1, &[Harm::Crash, Harm::CrashUnheard, Harm::CrashAfter], true).map(told)
}
