//! How a scenario reaches the server, its random numbers, and how it shows what the store and the model say.

use ledger::{Admitted, Amount, Digest, Entry, HoldError, Reason, Report, Request, Spent, Status, StepError};
use ledgerstore::{Answer, Outcome, Settings, Store, Why};
use pgclient::{Connection, End, Event};
use std::time::{Duration, Instant};

/// What to say after a pass, or why the scenario failed.
pub type Verdict = Result<String, String>;

pub const PATIENCE: Duration = Duration::from_secs(20);
/// For making the databases, which is not what is tried here.
const SETUP_PATIENCE: Duration = Duration::from_secs(120);

#[derive(Clone)]
pub struct Place {
    pub address: String,
    pub user: String,
    pub password: Vec<u8>,
}

impl Place {
    pub fn settings(&self, address: &str, database: &str) -> Settings {
        Settings {
            address: address.to_string(),
            user: self.user.clone().into_bytes(),
            database: database.to_string().into_bytes(),
            password: self.password.clone(),
            patience: PATIENCE,
            attempts: 40,
            server_wait: 4000,
        }
    }

    pub fn store(&self, database: &str) -> Store {
        Store::new(self.settings(&self.address, database))
    }

    /// A session of the test itself, beside the store.
    pub fn open(&self, database: &str) -> Result<Connection, String> {
        self.open_for(database, PATIENCE)
    }

    fn open_for(&self, database: &str, patience: Duration) -> Result<Connection, String> {
        let (connection, _) = pgclient::login(
            &self.address,
            self.user.as_bytes(),
            database.as_bytes(),
            b"storelive",
            &self.password,
            patience,
        );
        connection.ok_or_else(|| format!("no session in {database}"))
    }

    /// Drops or makes a database. The server writes all its dirty pages to the disk for that, and on a busy machine it
    /// can take long. If it fails, this says what the server was waiting for.
    fn prepare(&self, session: &mut Connection, text: &str) -> Result<(), String> {
        let begun = Instant::now();
        let Err(why) = ask(session, text) else { return Ok(()) };
        let took = begun.elapsed().as_secs();
        let waits = self.open("postgres").and_then(|mut other| {
            ask(
                &mut other,
                "SELECT datname, backend_type, state, wait_event_type, wait_event, left(query, 80) \
                 FROM pg_stat_activity WHERE state <> 'idle' OR backend_type = 'checkpointer'",
            )
        });
        Err(format!("{why}, after {took} s. In the server: {waits:?}"))
    }

    /// Makes an empty ledger in a database of its own. Its clock says what `ledger.test_clock` says, if `is_set`.
    pub fn fresh(&self, name: &str, is_set: bool) -> Result<Connection, String> {
        let mut first = self.open_for("postgres", SETUP_PATIENCE)?;
        self.prepare(&mut first, &format!("DROP DATABASE IF EXISTS {name} WITH (FORCE)"))?;
        self.prepare(&mut first, &format!("CREATE DATABASE {name} TEMPLATE ledger_empty"))?;
        let mut session = self.open(name)?;
        if is_set {
            ask(&mut session, "CREATE TABLE ledger.test_clock (at bigint NOT NULL)")?;
            ask(&mut session, "INSERT INTO ledger.test_clock VALUES (0)")?;
            ask(
                &mut session,
                "CREATE OR REPLACE FUNCTION ledger.clock() RETURNS bigint LANGUAGE sql VOLATILE \
                 AS $$ SELECT at FROM ledger.test_clock $$",
            )?;
        }
        Ok(session)
    }
}

/// The rows of a simple query as text, or the error of the server.
pub fn ask(session: &mut Connection, text: &str) -> Result<Vec<Vec<String>>, String> {
    let answer = session.query(text.as_bytes());
    let mut rows = Vec::new();
    for event in &answer.events {
        match event {
            Event::Row(values) => {
                let mut row = Vec::new();
                for value in values {
                    row.push(match value {
                        Some(bytes) => String::from_utf8_lossy(bytes).into_owned(),
                        None => "NULL".to_string(),
                    });
                }
                rows.push(row);
            }
            Event::Failed(report) => {
                let why = report.text.clone().unwrap_or_default();
                return Err(format!("{text}: {}", String::from_utf8_lossy(&why)));
            }
            _ => {}
        }
    }
    if answer.end != End::ReadyAgain {
        return Err(format!("{text}: the session ended"));
    }
    Ok(rows)
}

pub fn ask_one(session: &mut Connection, text: &str) -> Result<String, String> {
    let rows = ask(session, text)?;
    match rows.first().and_then(|row| row.first()) {
        Some(value) => Ok(value.clone()),
        None => Err(format!("{text}: no row")),
    }
}

// ---- Random numbers that come again with the same seed

#[derive(Clone)]
pub struct Dice {
    state: u64,
}

impl Dice {
    pub fn new(seed: u64) -> Dice {
        Dice { state: seed.wrapping_mul(0x9E37_79B9_7F4A_7C15).wrapping_add(0x1234_5678_9ABC_DEF1) }
    }

    pub fn next(&mut self) -> u64 {
        self.state = self.state.wrapping_add(0x9E37_79B9_7F4A_7C15);
        let mut z = self.state;
        z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
        z ^ (z >> 31)
    }

    /// A number below `limit`.
    pub fn below(&mut self, limit: u64) -> u64 {
        self.next() % limit
    }

    /// True once in `times`.
    pub fn once_in(&mut self, times: u64) -> bool {
        self.below(times) == 0
    }
}

// ---- Values

pub fn digest(number: u128) -> Digest {
    Digest { high: number, low: number + 1 }
}

pub fn amount(tokens: u64, cost: Option<u64>) -> Amount {
    Amount { tokens, cost }
}

/// A plain request: 10 tokens and 10 microdollars, with a bound of twice that.
pub fn request(id: u128, app: u128, key: u128, issued: u64, instance: u128) -> Request {
    Request {
        request: id,
        app,
        principal: 1,
        api_key: None,
        key: digest(key),
        fingerprint: digest(7),
        issued,
        amount: amount(10, Some(10)),
        bound: amount(20, Some(20)),
        failover_from: None,
        instance,
    }
}

// ---- Showing. Two answers are the same if their texts are.

fn cost(cost: Option<u64>) -> String {
    match cost {
        Some(cost) => format!("{cost}"),
        None => "none".to_string(),
    }
}

pub fn show_reason(reason: Reason) -> String {
    String::from_utf8_lossy(ledgerstore::reason_text(reason)).into_owned()
}

pub fn show_spent(spent: Spent) -> String {
    format!("{}+{}/{}", spent.input, spent.output, cost(spent.cost))
}

pub fn show_status(status: Status) -> String {
    match status {
        Status::Reserved => "Reserved".to_string(),
        Status::Dispatched => "Dispatched".to_string(),
        Status::Unresolved(reason) => format!("Unresolved({})", show_reason(reason)),
        Status::Settled(spent) => format!("Settled({})", show_spent(spent)),
        Status::Released => "Released".to_string(),
        Status::OperatorReleased => "OperatorReleased".to_string(),
    }
}

pub fn show_entry(entry: &Entry) -> String {
    format!(
        "[{} app {} principal {} api {:?} key {}:{} print {}:{} month {} at {} until {} held {}/{} bound {}/{} {} sent {} by {}]",
        entry.request,
        entry.app,
        entry.principal,
        entry.api_key,
        entry.key.high,
        entry.key.low,
        entry.fingerprint.high,
        entry.fingerprint.low,
        entry.month,
        entry.held_at,
        entry.expires_at,
        entry.held.tokens,
        cost(entry.held.cost),
        entry.bound.tokens,
        cost(entry.bound.cost),
        show_status(entry.status),
        entry.dispatched,
        entry.instance,
    )
}

fn hold_error(error: HoldError) -> &'static str {
    match error {
        HoldError::InstanceRetired => "InstanceRetired",
        HoldError::IdempotencyTooOld => "IdempotencyTooOld",
        HoldError::IdempotencyFromFuture => "IdempotencyFromFuture",
        HoldError::NoAppLimit => "NoAppLimit",
        HoldError::IdempotencyReused => "IdempotencyReused",
        HoldError::RequestIdTaken => "RequestIdTaken",
        HoldError::HoldTooLarge => "HoldTooLarge",
        HoldError::PriceMismatch => "PriceMismatch",
        HoldError::LimitTooLarge => "LimitTooLarge",
        HoldError::CallsLimitZero => "CallsLimitZero",
        HoldError::AppUnpriced => "AppUnpriced",
        HoldError::AppCallsFull => "AppCallsFull",
        HoldError::AppTokensSpent => "AppTokensSpent",
        HoldError::AppCostSpent => "AppCostSpent",
        HoldError::PrincipalUnpriced => "PrincipalUnpriced",
        HoldError::PrincipalTokensSpent => "PrincipalTokensSpent",
        HoldError::PrincipalCostSpent => "PrincipalCostSpent",
        HoldError::KeepCostSpent => "KeepCostSpent",
        HoldError::KeyUnpriced => "KeyUnpriced",
        HoldError::KeyCostSpent => "KeyCostSpent",
    }
}

fn step_error(error: StepError) -> &'static str {
    match error {
        StepError::UnknownRequest => "UnknownRequest",
        StepError::InstanceRetired => "InstanceRetired",
        StepError::IsReserved => "IsReserved",
        StepError::IsDispatched => "IsDispatched",
        StepError::IsUnresolved => "IsUnresolved",
        StepError::IsSettled => "IsSettled",
        StepError::IsReleased => "IsReleased",
        StepError::IsOperatorReleased => "IsOperatorReleased",
        StepError::CostMissing => "CostMissing",
        StepError::AmountTooLarge => "AmountTooLarge",
        StepError::TotalTooLarge => "TotalTooLarge",
    }
}

pub fn show_held(held: &Result<Admitted, HoldError>) -> String {
    match held {
        Ok(Admitted::Fresh(entry)) => format!("Fresh{}", show_entry(entry)),
        Ok(Admitted::Duplicate(first, status)) => format!("Duplicate({first}, {})", show_status(*status)),
        Err(error) => hold_error(*error).to_string(),
    }
}

pub fn show_applied(applied: &Result<Entry, StepError>) -> String {
    match applied {
        Ok(entry) => format!("Now{}", show_entry(entry)),
        Err(error) => step_error(*error).to_string(),
    }
}

pub fn show_report(report: &Report) -> String {
    format!(
        "settled {}/{} open {} unresolved {} in {} calls, held cost {}",
        report.settled_tokens,
        report.settled_cost,
        report.open_tokens,
        report.unresolved_tokens,
        report.unresolved_calls,
        report.held_cost,
    )
}

pub fn show_outcome(outcome: &Outcome) -> String {
    match outcome {
        Outcome::Held(held) => show_held(held),
        Outcome::Applied(applied) => show_applied(applied),
        Outcome::Started(is_new) => format!("Started({is_new})"),
        Outcome::Reconciled(count) => format!("Reconciled({count})"),
        Outcome::Released(count) => format!("ReleasedStale({count})"),
        Outcome::Forgotten(count) => format!("Forgotten({count})"),
        Outcome::Alive(alive) => format!("Alive({alive:?})"),
        Outcome::Windows(keeps) => {
            format!("Windows(uses {}, keeps {} since {}, at {})", keeps.current, keeps.longest, keeps.announced, keeps.now)
        }
        Outcome::Found(Some(stored)) => format!("Found{}", show_entry(&stored.entry)),
        Outcome::Found(None) => "FoundNothing".to_string(),
        Outcome::Reported(report) => show_report(report),
        Outcome::LimitSet => "LimitSet".to_string(),
        Outcome::LimitRefused => "LimitRefused".to_string(),
    }
}

pub fn show_answer(answer: &Answer) -> String {
    match answer {
        Answer::Done(outcome) => show_outcome(outcome),
        Answer::Withdrawn(applied) => format!("Withdrawn({})", show_applied(applied)),
        Answer::TakeNewId => "TakeNewId".to_string(),
        Answer::NotDone(Why::NotReached) => "NotDone(NotReached)".to_string(),
        Answer::NotDone(Why::TooSlow) => "NotDone(TooSlow)".to_string(),
        Answer::NotDone(Why::ServerRefused) => "NotDone(ServerRefused)".to_string(),
        Answer::NotDone(Why::NeedsOwner) => "NotDone(NeedsOwner)".to_string(),
        Answer::InDoubt(_) => "InDoubt".to_string(),
    }
}

/// Fails unless the answer begins like this.
pub fn expect(what: &str, answer: &Answer, begins: &str) -> Result<(), String> {
    let shown = show_answer(answer);
    if shown.starts_with(begins) {
        return Ok(());
    }
    Err(format!("{what}: expected {begins}, got {shown}"))
}
