//! A database with a few conveniences, for scenarios that follow single requests.

use crate::base::{Place, ask, ask_one, expect, request, show_answer};
use crate::relay::{Harm, Relay};
use ledger::{AppLimit, Event, MAX_AMOUNT, Request, Window};
use ledgerstore::{Answer, Job, Store};
use pgclient::Connection;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::thread;
use std::time::Duration;

/// In March 1970.
pub const NOW: u64 = 6_000_000;
pub const WINDOW: Window = Window { past: 86400, future: 60 };
pub const AMPLE: AppLimit = AppLimit { tokens: MAX_AMOUNT, cost: Some(MAX_AMOUNT), calls: 1_000_000 };

pub struct Room {
    pub place: Place,
    pub database: String,
    pub session: Connection,
    pub store: Store,
    last: u128,
}

impl Room {
    pub fn make(place: &Place, database: &str) -> Result<Room, String> {
        let mut room = Room::bare(place, database)?;
        room.run(Job::Announce(WINDOW.past), "Windows")?;
        Ok(room)
    }

    /// Without a window. The first one that is announced counts at once.
    pub fn bare(place: &Place, database: &str) -> Result<Room, String> {
        let session = place.fresh(database, true)?;
        let store = place.store(database);
        let mut room =
            Room { place: place.clone(), database: database.to_string(), session, store, last: 1000 };
        room.set_clock(NOW)?;
        Ok(room)
    }

    /// A store with a connection of its own.
    pub fn another(&self) -> Store {
        self.place.store(&self.database)
    }

    pub fn set_clock(&mut self, at: u64) -> Result<(), String> {
        ask(&mut self.session, &format!("UPDATE ledger.test_clock SET at = {at}")).map(|_| ())
    }

    /// A number that was not used yet, for a request, an app, a key or an instance.
    pub fn new_id(&mut self) -> u128 {
        self.last += 1;
        self.last
    }

    /// Runs a job, whose answer has to begin like this.
    pub fn run(&mut self, job: Job, begins: &str) -> Result<Answer, String> {
        let answer = self.store.run(job);
        expect("a plain job", &answer, begins)?;
        Ok(answer)
    }

    /// A new instance that is alive.
    pub fn gateway(&mut self) -> Result<u128, String> {
        let id = self.new_id();
        self.run(Job::Register(id), "Started(true)")?;
        Ok(id)
    }

    /// A new app with limits that nothing reaches.
    pub fn app(&mut self) -> Result<u128, String> {
        let id = self.new_id();
        self.run(Job::LimitApp(id, Some(AMPLE)), "LimitSet")?;
        Ok(id)
    }

    /// A request with an id and a key of its own.
    pub fn request(&mut self, app: u128, instance: u128) -> Request {
        let id = self.new_id();
        request(id, app, 10 * id, NOW, instance)
    }

    /// A new hold. Gives the request id.
    pub fn held(&mut self, app: u128, instance: u128) -> Result<u128, String> {
        let request = self.request(app, instance);
        self.run(Job::Hold(request, WINDOW), "Fresh")?;
        Ok(request.request)
    }

    /// A new hold that is dispatched.
    pub fn sent(&mut self, app: u128, instance: u128) -> Result<u128, String> {
        let id = self.held(app, instance)?;
        self.run(Job::Apply(id, Event::Dispatch), "Now")?;
        Ok(id)
    }

    /// The state of a row, and what it holds.
    pub fn row(&mut self, id: u128) -> Result<String, String> {
        ask_one(
            &mut self.session,
            &format!(
                "SELECT concat_ws(' ', state, held_tokens, dispatched) FROM ledger.entries \
                 WHERE request_id = '{id:032x}'::uuid"
            ),
        )
    }

    pub fn expect_row(&mut self, id: u128, wanted: &str) -> Result<(), String> {
        let row = self.row(id)?;
        if row == wanted { Ok(()) } else { Err(format!("the row is '{row}', and not '{wanted}'")) }
    }

    /// Runs `first` up to a step, begins `second`, looks whether it waits, and lets `first` go on.
    pub fn overlap(&mut self, first: Job, step: usize, second: Job) -> Result<Overlap, String> {
        self.overlap_for(first, step, second, 40)
    }

    /// The same, if `second` should not wait. A slow machine gets more time to show it.
    pub fn overlap_freely(&mut self, first: Job, step: usize, second: Job) -> Result<Overlap, String> {
        self.overlap_for(first, step, second, 300)
    }

    fn overlap_for(&mut self, first: Job, step: usize, second: Job, most: u32) -> Result<Overlap, String> {
        let relay = Relay::start(&self.place, Harm::Pause, step)?;
        let mut early = Store::new(self.place.settings(&relay.address, &self.database));
        let early = thread::spawn(move || early.run(first));
        relay.await_step()?;
        let is_done = Arc::new(AtomicBool::new(false));
        let flag = is_done.clone();
        let mut late = self.another();
        let late = thread::spawn(move || {
            let answer = late.run(second);
            flag.store(true, Ordering::SeqCst);
            answer
        });
        // A job takes a few milliseconds. One that waits for a lock doesn't end before the other one goes on.
        let mut waited = 0;
        while waited < most &&!is_done.load(Ordering::SeqCst) {
            thread::sleep(Duration::from_millis(10));
            waited += 1;
        }
        let has_waited = !is_done.load(Ordering::SeqCst);
        relay.go_on();
        let first = early.join().map_err(|_| "the first job panicked".to_string())?;
        let second = late.join().map_err(|_| "the second job panicked".to_string())?;
        Ok(Overlap { first, second, has_waited })
    }
}

/// What came of two jobs at the same time.
pub struct Overlap {
    pub first: Answer,
    pub second: Answer,
    /// Whether the second one ended only after the first one went on.
    pub has_waited: bool,
}

impl Overlap {
    pub fn expect(&self, what: &str, first: &str, second: &str, waits: bool) -> Result<(), String> {
        expect(&format!("{what}, first job"), &self.first, first)?;
        expect(&format!("{what}, second job"), &self.second, second)?;
        if self.has_waited == waits {
            return Ok(());
        }
        let said = show_answer(&self.second);
        Err(format!("{what}: the second job {} for the first one, and said {said}", if waits { "did not wait" } else { "waited" }))
    }
}
