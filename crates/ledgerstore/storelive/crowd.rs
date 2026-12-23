//! Many connections at once, against limits that they can't all have.

use crate::base::{Dice, Place, Verdict, amount, digest, request, show_answer};
use crate::checks::{only_alive, sound, within_limits};
use crate::room::{NOW, Room, WINDOW};
use ledger::{Admitted, AppLimit, Event, MAX_AMOUNT, PrincipalLimit, Reason, Spent, StepError};
use ledgerstore::{Answer, Counts, Job, Outcome, Store};
use std::sync::atomic::{AtomicBool, AtomicI64, AtomicU64, Ordering};
use std::sync::{Arc, Barrier, Mutex};
use std::thread;
use std::time::Duration;

const WORKERS: usize = 32;
/// How many client requests each worker has in a round. Two workers have the same ones.
const CALLS: usize = 14;
const ROUNDS: u64 = 10;
const APPS: u64 = 3;

/// What all workers of a round share.
struct Shared {
    /// The instance of each worker.
    instances: Vec<Mutex<u128>>,
    /// For each client request, how many of its calls may be with the vendor now.
    sent: Vec<AtomicI64>,
    next_id: AtomicU64,
    stop: AtomicBool,
    /// How often each refusal came.
    refusals: Mutex<Vec<(String, u64)>>,
}

impl Shared {
    fn id(&self) -> u128 {
        self.next_id.fetch_add(1, Ordering::SeqCst) as u128
    }

    fn note(&self, said: &str) {
        let Ok(mut list) = self.refusals.lock() else { return };
        match list.iter_mut().find(|(known, _)| known == said) {
            Some((_, count)) => *count += 1,
            None => list.push((said.to_string(), 1)),
        }
    }
}

/// One worker, which plays a gateway and its client.
struct Worker {
    number: usize,
    store: Store,
    dice: Dice,
    shared: Arc<Shared>,
}

impl Worker {
    /// Runs a job that has to end with an answer.
    fn run(&mut self, job: Job) -> Result<Outcome, String> {
        match self.store.run(job) {
            Answer::Done(outcome) => Ok(outcome),
            other => Err(format!("worker {}: an operation ended with {}", self.number, show_answer(&other))),
        }
    }

    fn instance(&self) -> u128 {
        self.shared.instances[self.number].lock().map(|id| *id).unwrap_or(0)
    }

    /// This gateway was cut off, so it starts again under another id.
    fn start_again(&mut self) -> Result<(), String> {
        let id = self.shared.id();
        self.run(Job::Register(id))?;
        if let Ok(mut instance) = self.shared.instances[self.number].lock() {
            *instance = id;
        }
        Ok(())
    }

    /// An event for a row, or the reason why it was refused.
    fn apply(&mut self, id: u128, event: Event) -> Result<Result<(), StepError>, String> {
        match self.run(Job::Apply(id, event))? {
            Outcome::Applied(Ok(_)) => Ok(Ok(())),
            Outcome::Applied(Err(error)) => {
                self.shared.note(&show_answer(&Answer::Done(Outcome::Applied(Err(error)))));
                Ok(Err(error))
            }
            _ => Err("an event got the answer of another job".to_string()),
        }
    }

    /// One client request, with its failovers.
    fn call(&mut self, call: usize) -> Result<(), String> {
        // Both workers of a pair have the same app, principal, key and time.
        let pair = self.number / 2;
        let slot = pair * CALLS + call;
        let app = 1 + (slot as u64 % APPS) as u128;
        let mut failover = None;
        for _ in 0..4 {
            let id = self.shared.id();
            let mut wish = request(id, app, 1, NOW, self.instance());
            wish.principal = 1 + (slot as u128 / 3) % 2;
            wish.api_key = Some(1 + (slot as u128 / 5) % 2);
            wish.key = digest(1000 + 2 * slot as u128);
            wish.failover_from = failover;
            let Outcome::Held(held) = self.run(Job::Hold(wish, WINDOW))? else {
                return Err("a hold got the answer of another job".to_string());
            };
            match held {
                Ok(Admitted::Fresh(_)) => {}
                Ok(Admitted::Duplicate(_, _)) => {
                    self.shared.note("Duplicate");
                    return Ok(());
                }
                Err(_) => {
                    let said = show_answer(&Answer::Done(Outcome::Held(held)));
                    self.shared.note(&said);
                    if said == "InstanceRetired" {
                        self.start_again()?;
                        continue;
                    }
                    return Ok(());
                }
            }
            if self.dice.once_in(12) {
                // Forgotten. Those that clean up find it.
                return Ok(());
            }
            if let Err(error) = self.apply(id, Event::Dispatch)? {
                if show_answer(&Answer::Done(Outcome::Applied(Err(error)))) == "IsReleased" {
                    failover = Some(id);
                    continue;
                }
                return if self.instance() == wish.instance { self.start_again() } else { Ok(()) };
            }
            if self.shared.sent[slot].fetch_add(1, Ordering::SeqCst) != 0 {
                return Err(format!("client request {slot} was sent twice"));
            }
            match self.dice.below(10) {
                0..=2 => {
                    // It provably was not sent. If the row was suspended in the meantime, it stays that way.
                    self.shared.sent[slot].fetch_sub(1, Ordering::SeqCst);
                    if self.apply(id, Event::Release)?.is_err() {
                        self.shared.sent[slot].fetch_add(1, Ordering::SeqCst);
                        return Ok(());
                    }
                    failover = Some(id);
                }
                3 => {
                    let mark = Event::MarkUnresolved(Reason::StreamEnded, amount(12, Some(12)));
                    if self.apply(id, mark)?.is_ok() && self.dice.once_in(2) {
                        let _ = self.apply(id, Event::OperatorRelease)?;
                    }
                    return Ok(());
                }
                _ => {
                    // Less than the hold, or more than it.
                    let spent = Spent { input: self.dice.below(10), output: self.dice.below(12), cost: Some(self.dice.below(22)) };
                    let _ = self.apply(id, Event::Settle(spent))?;
                    return Ok(());
                }
            }
        }
        Ok(())
    }
}

/// Cuts off one gateway after the other, releases stale holds, and reads reports, until the round is over.
fn disturb(mut worker: Worker) -> Result<Counts, String> {
    while !worker.shared.stop.load(Ordering::SeqCst) {
        let victim = worker.dice.below(WORKERS as u64) as usize;
        let id = worker.shared.instances[victim].lock().map(|id| *id).unwrap_or(0);
        worker.run(Job::Reconcile(id, Reason::ProcessRestart))?;
        let age = 1 + worker.dice.below(20);
        worker.run(Job::ReleaseStale(age))?;
        worker.run(Job::Report(1, ledger::month(NOW)))?;
        thread::sleep(Duration::from_millis(20));
    }
    Ok(worker.store.counts())
}

/// The limits of a round: tokens and calls of each app, and the costs of a principal, an API key and the keep.
fn limits(kind: u64) -> (u64, u32, Option<u64>, Option<u64>, Option<u64>) {
    match kind {
        0 => (300, 1000, None, None, None),
        1 => (MAX_AMOUNT, 5, None, None, None),
        2 => (MAX_AMOUNT, 1000, Some(150), None, None),
        3 => (MAX_AMOUNT, 1000, None, Some(300), None),
        _ => (MAX_AMOUNT, 1000, None, None, Some(400)),
    }
}

/// Adds the counts of one store to the sums: statements, round trips, attempts, jobs, and conflicts.
fn add(sum: &mut [u64; 5], counts: Counts) {
    for (at, more) in
        [counts.statements, counts.round_trips, counts.attempts, counts.jobs, counts.conflicts].iter().enumerate()
    {
        sum[at] += more;
    }
}

fn round(place: &Place, seed: u64, sum: &mut [u64; 5]) -> Result<Vec<(String, u64)>, String> {
    let mut room = Room::make(place, "crowd")?;
    let (tokens, calls, principal, key, keep) = limits(seed % 5);
    for app in 1..=APPS as u128 {
        let limit = AppLimit { tokens, cost: Some(MAX_AMOUNT), calls };
        room.run(Job::LimitApp(app, Some(limit)), "LimitSet")?;
        for number in 1..=2 {
            let limit = principal.map(|cost| PrincipalLimit { tokens: MAX_AMOUNT, cost: Some(cost) });
            room.run(Job::LimitPrincipal(app, number, limit), "LimitSet")?;
        }
    }
    for number in 1..=2 {
        room.run(Job::LimitKey(number, key), "LimitSet")?;
    }
    room.run(Job::LimitKeep(keep), "LimitSet")?;
    let mut instances = Vec::new();
    for number in 0..WORKERS as u128 {
        room.run(Job::Register(number + 1), "Started(true)")?;
        instances.push(Mutex::new(number + 1));
    }
    let shared = Arc::new(Shared {
        instances,
        sent: (0..WORKERS / 2 * CALLS).map(|_| AtomicI64::new(0)).collect(),
        next_id: AtomicU64::new(1000),
        stop: AtomicBool::new(false),
        refusals: Mutex::new(Vec::new()),
    });
    let worker = |number: usize| Worker {
        number,
        store: room.another(),
        dice: Dice::new(seed * 1000 + number as u64),
        shared: shared.clone(),
    };
    let disturber = worker(WORKERS);
    let disturber = thread::spawn(move || disturb(disturber));
    let barriers: Vec<Arc<Barrier>> = (0..WORKERS / 2).map(|_| Arc::new(Barrier::new(2))).collect();
    let mut threads = Vec::new();
    for number in 0..WORKERS {
        let mut worker = worker(number);
        let barrier = barriers[number / 2].clone();
        threads.push(thread::spawn(move || {
            let mut result = Ok(());
            for call in 0..CALLS {
                // Both begin with the same key at the same moment. After an error the other one still needs its partner.
                barrier.wait();
                if result.is_ok() {
                    result = worker.call(call);
                }
            }
            result.map(|_| worker.store.counts())
        }));
    }
    // The clock goes on, so that forgotten holds become stale.
    for second in 1..=30 {
        room.set_clock(NOW + second)?;
        thread::sleep(Duration::from_millis(20));
    }
    let mut bad = Vec::new();
    for thread in threads {
        match thread.join() {
            Ok(Ok(counts)) => add(sum, counts),
            Ok(Err(why)) => bad.push(why),
            Err(_) => bad.push("a worker panicked".to_string()),
        }
    }
    shared.stop.store(true, Ordering::SeqCst);
    match disturber.join() {
        Ok(Ok(counts)) => add(sum, counts),
        Ok(Err(why)) => bad.push(why),
        Err(_) => bad.push("the one who disturbs panicked".to_string()),
    }
    if !bad.is_empty() {
        return Err(bad.join("; "));
    }
    sound(&mut room.session)?;
    within_limits(&mut room.session, 10)?;
    // Whatever is still open is found by the next start.
    room.run(Job::ReconcileAll(500, Reason::ProcessRestart), "Started(true)")?;
    only_alive(&mut room.session, 500)?;
    sound(&mut room.session)?;
    within_limits(&mut room.session, 10)?;
    let list = shared.refusals.lock().map(|list| list.clone()).unwrap_or_default();
    Ok(list)
}

pub fn crowd(place: &Place) -> Verdict {
    let mut sum = [0; 5];
    let mut seen: Vec<(String, u64)> = Vec::new();
    for seed in 0..ROUNDS {
        for (said, count) in round(place, seed, &mut sum).map_err(|why| format!("seed {seed}: {why}"))? {
            match seen.iter_mut().find(|(known, _)| *known == said) {
                Some((_, all)) => *all += count,
                None => seen.push((said, count)),
            }
        }
    }
    seen.sort();
    let list: Vec<String> = seen.iter().map(|(said, count)| format!("{said} {count}")).collect();
    let [statements, trips, attempts, jobs, conflicts] = sum;
    let text = format!(
        "{ROUNDS} rounds of {} connections: {jobs} operations, {} repeated, {conflicts} conflicts, {trips} round trips, \
         {statements} statements. Refused: {}",
        WORKERS + 1,
        attempts - jobs,
        list.join(", ")
    );
    // Each limit was reached, and each kind of meeting happened.
    for wanted in [
        "AppTokensSpent", "AppCallsFull", "PrincipalCostSpent", "KeyCostSpent", "KeepCostSpent", "Duplicate",
        "InstanceRetired",
    ] {
        if !seen.iter().any(|(said, _)| said == wanted) {
            return Err(format!("nobody met {wanted}. {text}"));
        }
    }
    Ok(text)
}
