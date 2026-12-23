//! Commits that wait for a synchronous standby which isn't there.

use crate::base::{Place, Verdict, ask, expect, show_answer};
use crate::room::{Room, WINDOW};
use ledger::Event;
use ledgerstore::{Answer, Job, Store};
use pgclient::Connection;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::thread;
use std::time::Duration;

/// Sets which standby every commit waits for. The session itself doesn't wait.
fn set_standby(session: &mut Connection, name: &str) -> Result<(), String> {
    ask(session, "SET synchronous_commit = local")?;
    ask(session, &format!("ALTER SYSTEM SET synchronous_standby_names = '{name}'"))?;
    ask(session, "SELECT pg_reload_conf()")?;
    // The checkpointer tells the others whether to wait.
    thread::sleep(Duration::from_millis(400));
    Ok(())
}

/// Runs a scenario while no standby answers, and puts the setting back whatever happens.
fn alone(place: &Place, name: &str, scenario: fn(&mut Room, u128, u128, u128) -> Verdict) -> Verdict {
    let mut room = Room::make(place, name)?;
    let (app, instance) = (room.app()?, room.gateway()?);
    let id = room.held(app, instance)?;
    // A store sets this for itself, or its commits would not wait.
    ask(&mut room.session, &format!("ALTER DATABASE {name} SET synchronous_commit = off"))?;
    let mut admin = place.open("postgres")?;
    set_standby(&mut admin, "nobody")?;
    let verdict = scenario(&mut room, app, instance, id);
    set_standby(&mut admin, "")?;
    verdict
}

/// An operator cancels each wait. Then the server commits, but it warns that the standby may not have the commit.
pub fn canceled(place: &Place) -> Verdict {
    alone(place, "standby_canceled", |room, app, instance, id| {
        let stop = Arc::new(AtomicBool::new(false));
        let count = Arc::new(AtomicU64::new(0));
        let (inner_stop, inner_count) = (stop.clone(), count.clone());
        let mut admin = room.place.open("postgres")?;
        let canceler = thread::spawn(move || {
            while !inner_stop.load(Ordering::SeqCst) {
                let text = "SELECT pg_cancel_backend(pid) FROM pg_stat_activity WHERE wait_event = 'SyncRep'";
                if let Ok(rows) = ask(&mut admin, text) {
                    inner_count.fetch_add(rows.len() as u64, Ordering::SeqCst);
                }
                thread::sleep(Duration::from_millis(20));
            }
        });
        let mut store = room.another();
        let request = room.request(app, instance);
        let held = store.run(Job::Hold(request, WINDOW));
        let after_hold = store.counts().doubts;
        let sent = store.run(Job::Apply(id, Event::Dispatch));
        stop.store(true, Ordering::SeqCst);
        canceler.join().map_err(|_| "the canceler panicked".to_string())?;
        // The hold is there, and it is this one. A lost hold does no harm.
        expect("the hold", &held, "Fresh")?;
        if count.load(Ordering::SeqCst) == 0 {
            return Err("no commit waited for the standby".to_string());
        }
        if after_hold == 0 {
            return Err("a commit whose wait was canceled was taken for a commit".to_string());
        }
        // A lost Dispatch would do harm, so nothing is sent.
        expect("the dispatch", &sent, "Withdrawn(")?;
        room.expect_row(id, "released_no_charge 10 t")?;
        Ok(format!("a hold is found again, and a dispatch is taken back: {}", show_answer(&sent)))
    })
}

/// Nobody cancels the wait, and the store runs out of time.
pub fn never(place: &Place) -> Verdict {
    alone(place, "standby_never", |room, app, instance, id| {
        let mut tokens = Vec::new();
        let request = room.request(app, instance);
        for job in [Job::Hold(request, WINDOW), Job::Apply(id, Event::Dispatch)] {
            let mut settings = room.place.settings(&room.place.address, &room.database);
            settings.patience = Duration::from_millis(1500);
            settings.server_wait = 400;
            let answer = Store::new(settings).run(job);
            let Answer::InDoubt(token) = answer else {
                return Err(format!("without a standby: {}", show_answer(&answer)));
            };
            tokens.push(token);
        }
        // The standby is not needed any more. Now both can be cleaned up.
        let mut admin = room.place.open("postgres")?;
        set_standby(&mut admin, "")?;
        for (app, id, token) in [(Some(app), request.request, tokens[0]), (None, id, tokens[1])] {
            room.run(Job::Undo(app, id, token), "Now")?;
        }
        for id in [request.request, id] {
            let row = room.row(id)?;
            if !row.starts_with("released_no_charge") {
                return Err(format!("the row is '{row}'"));
            }
        }
        Ok("both are in doubt, and Undo releases them later".to_string())
    })
}
