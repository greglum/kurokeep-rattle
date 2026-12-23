//! Random sequences of operations, and what the model in memory answers to them.
//!
//! A sequence is made with the model at hand, so that most operations are about rows that exist. Then it is a fixed list:
//! the store gets the same operations whatever it answers.

use crate::base::{Dice, amount, digest, show_applied, show_held, show_report, show_spent};
use ledger::{
    AppLimit, Event, Ledger, Limits, MAX_AMOUNT, PrincipalLimit, Reason, Request, Spent, Status, Window,
};
use ledgerstore::Job;

/// The first second of March 1970. The times of a sequence are around it.
const BOUNDARY: u64 = 59 * 86400;
/// The request ids are 1 to this.
pub const REQUESTS: u128 = 14;
const LENGTH: usize = 36;

#[derive(Clone)]
pub struct Op {
    /// What the database clock says.
    pub now: u64,
    pub job: Job,
}

/// The limits as the sequence has set them.
#[derive(Clone, Default)]
pub struct Set {
    apps: Vec<(u128, AppLimit)>,
    principals: Vec<((u128, u128), PrincipalLimit)>,
    keys: Vec<(u128, u64)>,
    keep: Option<u64>,
}

fn put<K: PartialEq, V>(list: &mut Vec<(K, V)>, key: K, value: Option<V>) {
    list.retain(|(known, _)| *known != key);
    if let Some(value) = value {
        list.push((key, value));
    }
}

fn get<K: PartialEq, V: Copy>(list: &[(K, V)], key: K) -> Option<V> {
    list.iter().find(|(known, _)| *known == key).map(|(_, value)| *value)
}

impl Set {
    fn limits(&self, request: &Request) -> Limits {
        Limits {
            app: get(&self.apps, request.app),
            principal: get(&self.principals, (request.app, request.principal)),
            key_cost: request.api_key.and_then(|key| get(&self.keys, key)),
            keep_cost: self.keep,
        }
    }
}

// ---- The model

fn is_open(status: Status) -> bool {
    matches!(status, Status::Reserved | Status::Dispatched)
}

/// How many rows are as `test` says.
fn count(model: &Ledger, test: impl Fn(&ledger::Entry) -> bool) -> u64 {
    (1..=REQUESTS).filter_map(|id| model.entry(id)).filter(|entry| test(entry)).count() as u64
}

/// What the model answers, in the words of the store.
pub fn by_model(model: &mut Ledger, set: &mut Set, op: &Op) -> String {
    match op.job {
        Job::Hold(request, window) => {
            let limits = set.limits(&request);
            show_held(&model.hold(request, limits, window, op.now))
        }
        Job::Apply(request, event) => show_applied(&model.apply(request, event)),
        Job::Register(instance) => format!("Started({})", model.register(instance)),
        Job::Reconcile(instance, reason) => {
            let open = count(model, |entry| entry.instance == instance && is_open(entry.status));
            model.reconcile(instance, reason);
            format!("Reconciled({open})")
        }
        Job::ReconcileAll(instance, reason) => format!("Started({})", model.reconcile_all(instance, reason)),
        Job::ReleaseStale(age) => {
            let before = count(model, |entry| matches!(entry.status, Status::Released));
            model.release_stale(op.now, age);
            let after = count(model, |entry| matches!(entry.status, Status::Released));
            format!("ReleasedStale({})", after - before)
        }
        Job::Report(app, month) => show_report(&model.report(app, month)),
        Job::LimitApp(app, limit) => {
            put(&mut set.apps, app, limit);
            "LimitSet".to_string()
        }
        Job::LimitPrincipal(app, principal, limit) => {
            put(&mut set.principals, (app, principal), limit);
            "LimitSet".to_string()
        }
        Job::LimitKey(key, limit) => {
            put(&mut set.keys, key, limit);
            "LimitSet".to_string()
        }
        Job::LimitKeep(limit) => {
            set.keep = limit;
            "LimitSet".to_string()
        }
        _ => "not used here".to_string(),
    }
}

// ---- Making a sequence

fn some_cost(dice: &mut Dice, most: u64) -> Option<u64> {
    if dice.once_in(8) { None } else { Some(dice.below(most)) }
}

/// Mostly small, and now and then at an edge.
fn some_tokens(dice: &mut Dice, most: u64) -> u64 {
    match dice.below(40) {
        0 => MAX_AMOUNT,
        1 => MAX_AMOUNT - 5,
        2 => MAX_AMOUNT + 1,
        _ => dice.below(most),
    }
}

/// Now and then so much that a total has room for it only once.
fn some_spent(dice: &mut Dice) -> Spent {
    let input = if dice.once_in(10) { MAX_AMOUNT - 100 } else { some_tokens(dice, 40) };
    let cost = if dice.once_in(20) { Some(MAX_AMOUNT) } else { some_cost(dice, 60) };
    Spent { input, output: dice.below(40), cost }
}

/// Without a limit on the cost, calls without a price are allowed.
fn some_app_cost(dice: &mut Dice, most: u64) -> Option<u64> {
    if dice.once_in(3) { None } else { Some(dice.below(most)) }
}

fn some_reason(dice: &mut Dice) -> Reason {
    match dice.below(4) {
        0 => Reason::NoUsage,
        1 => Reason::ProviderError,
        2 => Reason::StreamEnded,
        _ => Reason::ClientDisconnect,
    }
}

fn some_mark(dice: &mut Dice) -> Event {
    Event::MarkUnresolved(some_reason(dice), amount(some_tokens(dice, 60), some_cost(dice, 60)))
}

fn any_event(dice: &mut Dice) -> Event {
    match dice.below(6) {
        0 => Event::Dispatch,
        1 => Event::Settle(some_spent(dice)),
        2 => Event::Release,
        3 => some_mark(dice),
        4 => Event::OperatorSettle(some_spent(dice)),
        _ => Event::OperatorRelease,
    }
}

/// Mostly one that the row takes.
fn some_event(dice: &mut Dice, status: Option<Status>) -> Event {
    if dice.once_in(5) {
        return any_event(dice);
    }
    match status {
        Some(Status::Reserved) => if dice.once_in(4) { Event::Release } else { Event::Dispatch },
        Some(Status::Dispatched) => match dice.below(6) {
            0 => some_mark(dice),
            1 => Event::Release,
            _ => Event::Settle(some_spent(dice)),
        },
        Some(Status::Unresolved(_)) => {
            if dice.once_in(2) { Event::OperatorSettle(some_spent(dice)) } else { Event::OperatorRelease }
        }
        _ => any_event(dice),
    }
}

/// Mostly a row that holds something, or else one that exists, or any request id.
fn some_row(dice: &mut Dice, model: &Ledger) -> u128 {
    let known: Vec<ledger::Entry> = (1..=REQUESTS).filter_map(|id| model.entry(id)).collect();
    let holds: Vec<ledger::Entry> = known
        .iter()
        .filter(|row| matches!(row.status, Status::Reserved | Status::Dispatched | Status::Unresolved(_)))
        .copied()
        .collect();
    let rows = if holds.is_empty() || dice.once_in(8) { &known } else { &holds };
    if rows.is_empty() || dice.once_in(30) {
        return 1 + dice.below(REQUESTS as u64) as u128;
    }
    rows[dice.below(rows.len() as u64) as usize].request
}

/// Mostly an instance that is new, and now and then any.
fn some_instance(dice: &mut Dice, used: &mut Vec<u128>) -> u128 {
    let new = 1 + used.len() as u128;
    let instance = if dice.once_in(4) { 1 + dice.below(5) as u128 } else { new };
    if !used.contains(&instance) {
        used.push(instance);
    }
    instance
}

fn some_hold(dice: &mut Dice, model: &Ledger, now: u64, instance: u128) -> Job {
    let tokens = some_tokens(dice, 50);
    let cost = some_cost(dice, 50);
    let bound_cost = if dice.once_in(30) { some_cost(dice, 90) } else { cost.map(|cost| cost + dice.below(30)) };
    let known: Vec<ledger::Entry> = (1..=REQUESTS).filter_map(|id| model.entry(id)).collect();
    let unused = (1..=REQUESTS).find(|id| model.entry(*id).is_none());
    let mut request = Request {
        request: match unused {
            Some(id) if !dice.once_in(10) => id,
            _ => 1 + dice.below(REQUESTS as u64) as u128,
        },
        app: 1 + dice.below(2) as u128,
        principal: 1 + dice.below(2) as u128,
        api_key: if dice.once_in(2) { Some(1 + dice.below(2) as u128) } else { None },
        key: digest(10 * (1 + dice.below(5)) as u128),
        fingerprint: digest(if dice.once_in(12) { 8 } else { 7 }),
        issued: if dice.once_in(4) { (now + dice.below(120)).saturating_sub(dice.below(300)) } else { now - dice.below(50) },
        amount: amount(tokens, cost),
        bound: amount(tokens.saturating_add(dice.below(30)), bound_cost),
        failover_from: None,
        instance,
    };
    // Now and then the key of a row that exists: a replay, or a failover from that row.
    if !known.is_empty() && dice.once_in(3) {
        let first = known[dice.below(known.len() as u64) as usize];
        request.app = first.app;
        request.principal = first.principal;
        request.key = first.key;
        if !dice.once_in(4) {
            request.failover_from = Some(first.request);
        }
    }
    let past = [60, 200, 200, 100000][dice.below(4) as usize];
    let future = [0, 60, 60, 500][dice.below(4) as usize];
    Job::Hold(request, Window { past, future })
}

fn some_limit(dice: &mut Dice) -> Job {
    let tokens = if dice.once_in(4) { MAX_AMOUNT } else { 60 + dice.below(200) };
    match dice.below(8) {
        0 | 1 => {
            let limit = AppLimit { tokens, cost: some_app_cost(dice, 250), calls: 1 + dice.below(4) as u32 };
            Job::LimitApp(1 + dice.below(2) as u128, if dice.once_in(6) { None } else { Some(limit) })
        }
        2..=4 => {
            let limit = PrincipalLimit { tokens, cost: some_cost(dice, 200) };
            let limit = if dice.once_in(3) { None } else { Some(limit) };
            Job::LimitPrincipal(1 + dice.below(2) as u128, 1 + dice.below(2) as u128, limit)
        }
        5 | 6 => Job::LimitKey(1 + dice.below(2) as u128, some_cost(dice, 200)),
        _ => Job::LimitKeep(some_cost(dice, 400)),
    }
}

pub fn sequence(seed: u64) -> Vec<Op> {
    let mut dice = Dice::new(seed);
    let mut model = Ledger::new();
    let mut set = Set::default();
    let mut ops: Vec<Op> = Vec::new();
    let mut now = BOUNDARY - 400 + dice.below(500);
    // The instance that most holds come from.
    let mut instance = 1u128;
    let mut used = Vec::new();
    while ops.len() < LENGTH {
        // Mostly forward, sometimes far, and now and then back.
        now = match dice.below(30) {
            0 => now + 40 * 86400,
            1 => now - dice.below(200),
            2..=6 => now + dice.below(150),
            _ => now + dice.below(10),
        };
        let asker = if dice.once_in(12) { 1 + dice.below(4) as u128 } else { instance };
        let kind = match ops.len() {
            0 | 1 => 100,
            2 => 34,
            _ => dice.below(40),
        };
        let job = match kind {
            100 => {
                let tokens = if dice.once_in(3) { MAX_AMOUNT } else { 100 + dice.below(300) };
                let limit = AppLimit { tokens, cost: some_app_cost(&mut dice, 400), calls: 1 + dice.below(6) as u32 };
                Job::LimitApp(1 + ops.len() as u128, Some(limit))
            }
            0..=15 => some_hold(&mut dice, &model, now, asker),
            16..=30 => {
                let row = some_row(&mut dice, &model);
                Job::Apply(row, some_event(&mut dice, model.entry(row).map(|entry| entry.status)))
            }
            31..=33 => some_limit(&mut dice),
            34 => {
                instance = some_instance(&mut dice, &mut used);
                Job::Register(instance)
            }
            35 => Job::Reconcile(1 + dice.below(5) as u128, some_reason(&mut dice)),
            36 => {
                instance = some_instance(&mut dice, &mut used);
                Job::ReconcileAll(instance, Reason::ProcessRestart)
            }
            37 => Job::ReleaseStale(dice.below(40)),
            _ => Job::Report(1 + dice.below(2) as u128, ledger::month(now)),
        };
        let op = Op { now, job };
        by_model(&mut model, &mut set, &op);
        ops.push(op);
    }
    ops
}

// ---- Showing

pub fn show_job(job: &Job) -> String {
    match job {
        Job::Hold(request, window) => format!(
            "Hold {} app {} principal {} api {:?} key {} print {} issued {} amount {}/{:?} bound {}/{:?} from {:?} by {} window {}/{}",
            request.request,
            request.app,
            request.principal,
            request.api_key,
            request.key.high,
            request.fingerprint.high,
            request.issued,
            request.amount.tokens,
            request.amount.cost,
            request.bound.tokens,
            request.bound.cost,
            request.failover_from,
            request.instance,
            window.past,
            window.future,
        ),
        Job::Apply(request, event) => {
            let event = match event {
                Event::Dispatch => "Dispatch".to_string(),
                Event::Settle(spent) => format!("Settle {}", show_spent(*spent)),
                Event::Release => "Release".to_string(),
                Event::MarkUnresolved(_, held) => format!("MarkUnresolved {}/{:?}", held.tokens, held.cost),
                Event::OperatorSettle(spent) => format!("OperatorSettle {}", show_spent(*spent)),
                Event::OperatorRelease => "OperatorRelease".to_string(),
            };
            format!("Apply {request} {event}")
        }
        Job::Register(id) => format!("Register {id}"),
        Job::Reconcile(id, _) => format!("Reconcile {id}"),
        Job::ReconcileAll(id, _) => format!("ReconcileAll {id}"),
        Job::ReleaseStale(age) => format!("ReleaseStale {age}"),
        Job::Report(app, month) => format!("Report {app} {month}"),
        Job::LimitApp(app, limit) => {
            format!("LimitApp {app} {:?}", limit.map(|limit| (limit.tokens, limit.cost, limit.calls)))
        }
        Job::LimitPrincipal(app, principal, limit) => {
            format!("LimitPrincipal {app} {principal} {:?}", limit.map(|limit| (limit.tokens, limit.cost)))
        }
        Job::LimitKey(key, limit) => format!("LimitKey {key} {limit:?}"),
        Job::LimitKeep(limit) => format!("LimitKeep {limit:?}"),
        _ => "another job".to_string(),
    }
}
