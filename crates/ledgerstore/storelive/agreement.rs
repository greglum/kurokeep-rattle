//! Random sequences of operations, run by the model in memory and by the store, one answer after the other.

use crate::base::{Place, Verdict, ask, show_answer, show_entry, show_report};
use crate::sequences::{Op, REQUESTS, Set, by_model, sequence, show_job};
use ledger::Ledger;
use ledgerstore::{Answer, Job, Outcome, Store};
use pgclient::Connection;
use std::thread;

/// How many databases are used side by side.
const LANES: u64 = 6;

/// The model knows no `retention`. So the row allows every window, and says nothing about the time.
const EMPTY: &str = "TRUNCATE ledger.retention, ledger.instances, ledger.app_limits, ledger.principal_limits, \
     ledger.api_key_limits, ledger.keep_limit, ledger.entries, ledger.totals RESTART IDENTITY; \
     INSERT INTO ledger.retention (current_past, longest_past, announced_at, clock_high) \
     VALUES (1000000000, 1000000000, 0, 0)";

/// The answers that have to come up: `ANSWER` or `JOB:ANSWER`. A test that never sees an answer says nothing about it.
/// Not here are the two about limits that the store refuses to write.
const WANTED: [&str; 47] = [
    "Fresh",
    "Duplicate",
    "InstanceRetired",
    "IdempotencyTooOld",
    "IdempotencyFromFuture",
    "NoAppLimit",
    "IdempotencyReused",
    "RequestIdTaken",
    "HoldTooLarge",
    "PriceMismatch",
    "AppUnpriced",
    "AppCallsFull",
    "AppTokensSpent",
    "AppCostSpent",
    "PrincipalUnpriced",
    "PrincipalTokensSpent",
    "PrincipalCostSpent",
    "KeepCostSpent",
    "KeyUnpriced",
    "KeyCostSpent",
    "Dispatch:Now",
    "Settle:Now",
    "Release:Now",
    "MarkUnresolved:Now",
    "OperatorSettle:Now",
    "OperatorRelease:Now",
    "Dispatch:InstanceRetired",
    "UnknownRequest",
    "IsReserved",
    "IsDispatched",
    "IsUnresolved",
    "IsSettled",
    "IsReleased",
    "IsOperatorReleased",
    "CostMissing",
    "AmountTooLarge",
    "TotalTooLarge",
    "Register:Started(true)",
    "Register:Started(false)",
    "ReconcileAll:Started(true)",
    "ReconcileAll:Started(false)",
    "Reconciled(0)",
    "Reconciled(1)",
    "ReleasedStale(0)",
    "ReleasedStale(1)",
    "LimitSet",
    "settled",
];

struct Lane {
    session: Connection,
    store: Store,
    /// How often each of `WANTED` came.
    seen: Vec<u64>,
    answers: u64,
}

fn is_wanted(wanted: &str, job: &str, answer: &str) -> bool {
    match wanted.split_once(':') {
        Some((what, begins)) => job.split(' ').any(|word| word == what) && answer.starts_with(begins),
        None => answer.starts_with(wanted),
    }
}

impl Lane {
    fn note(&mut self, job: &Job, answer: &str) {
        self.answers += 1;
        let job = show_job(job);
        for (at, wanted) in WANTED.iter().enumerate() {
            if is_wanted(wanted, &job, answer) {
                self.seen[at] += 1;
            }
        }
    }

    /// Runs a sequence from an empty ledger. An inner `Some` is a difference.
    fn run(&mut self, ops: &[Op]) -> Result<Option<String>, String> {
        ask(&mut self.session, EMPTY)?;
        let mut model = Ledger::new();
        let mut set = Set::default();
        for (at, op) in ops.iter().enumerate() {
            ask(&mut self.session, &format!("UPDATE ledger.test_clock SET at = {}", op.now))?;
            let wanted = by_model(&mut model, &mut set, op);
            let got = show_answer(&self.store.run(op.job));
            if wanted != got {
                return Ok(Some(format!("step {at}: the model says {wanted}, and the store {got}")));
            }
            self.note(&op.job, &got);
        }
        for id in 1..=REQUESTS {
            let wanted = model.entry(id).map(|entry| show_entry(&entry));
            let got = match self.store.run(Job::Find(id)) {
                Answer::Done(Outcome::Found(found)) => found.map(|stored| show_entry(&stored.entry)),
                other => return Err(show_answer(&other)),
            };
            if wanted != got {
                return Ok(Some(format!("at the end, row {id}: the model has {wanted:?}, and the store {got:?}")));
            }
        }
        for app in 1..=2u128 {
            for month in 1..8 {
                let wanted = show_report(&model.report(app, month));
                let got = show_answer(&self.store.run(Job::Report(app, month)));
                if wanted != got {
                    return Ok(Some(format!("report of app {app} for {month}: {wanted}, and the store {got}")));
                }
            }
        }
        Ok(None)
    }

    /// Leaves out one operation after the other, as long as there still is a difference.
    fn shortest(&mut self, ops: Vec<Op>) -> Result<(Vec<Op>, String), String> {
        let mut ops = ops;
        let mut why = self.run(&ops)?.unwrap_or("it did not come again".to_string());
        let mut at = ops.len();
        while at > 0 {
            at -= 1;
            let mut fewer = ops.clone();
            fewer.remove(at);
            if let Some(still) = self.run(&fewer)? {
                ops = fewer;
                why = still;
            }
        }
        Ok((ops, why))
    }
}

fn lane(place: &Place, number: u64, sequences: u64) -> Result<(Vec<u64>, u64), String> {
    let name = format!("agree_{number}");
    let session = place.fresh(&name, true)?;
    let mut lane = Lane { session, store: place.store(&name), seen: vec![0; WANTED.len()], answers: 0 };
    let mut seed = number;
    while seed < sequences {
        let ops = sequence(seed);
        if lane.run(&ops)?.is_some() {
            let (ops, why) = lane.shortest(ops)?;
            let mut text = format!("seed {seed}: {why}. The shortest sequence:");
            for (at, op) in ops.iter().enumerate() {
                text.push_str(&format!("\n    {at}. at {}: {}", op.now, show_job(&op.job)));
            }
            return Err(text);
        }
        seed += LANES;
    }
    Ok((lane.seen, lane.answers))
}

/// The seeds 0 to `sequences` - 1, on several databases side by side. `all` asks that every wanted answer came.
pub fn agree(place: &Place, sequences: u64, all: bool) -> Verdict {
    let mut lanes = Vec::new();
    for number in 0..LANES {
        let place = place.clone();
        lanes.push(thread::spawn(move || lane(&place, number, sequences)));
    }
    let mut seen = vec![0u64; WANTED.len()];
    let mut total = 0;
    let mut bad = Vec::new();
    for lane in lanes {
        match lane.join() {
            Ok(Ok((counts, answers))) => {
                total += answers;
                for (at, number) in counts.iter().enumerate() {
                    seen[at] += number;
                }
            }
            Ok(Err(why)) => bad.push(why),
            Err(_) => bad.push("a thread panicked".to_string()),
        }
    }
    if !bad.is_empty() {
        return Err(bad.join("\n"));
    }
    let mut text = format!("{sequences} sequences, {total} answers alike:");
    let mut never = Vec::new();
    for (at, wanted) in WANTED.iter().enumerate() {
        text.push_str(&format!(" {wanted} {}", seen[at]));
        if seen[at] == 0 {
            never.push(*wanted);
        }
    }
    if all && !never.is_empty() {
        return Err(format!("no sequence had the answers {}. {text}", never.join(", ")));
    }
    Ok(text)
}
