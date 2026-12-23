//! The live check of the store: scenarios against a real server, and one line for each, with PASS or FAIL.
//!
//! `storelive HOST PORT USER GROUP`, with the password in STORELIVE_PASSWORD. The server has the empty tables of
//! `schema/ledger.sql` in the database `ledger_empty`.

#![targets("x86_64-linux")]

mod agreement;
mod base;
mod checks;
mod crashes;
mod crowd;
mod order;
mod owners;
mod relay;
mod room;
mod rules;
mod sequences;
mod standby;
mod times;
mod timing;

use base::{Place, Verdict};
use std::io::Write;
use std::time::Instant;

type Scenario = (&'static str, fn(&Place) -> Verdict);

/// The scenarios of a group.
fn group(name: &str) -> Vec<Scenario> {
    match name {
        "agreement" => vec![("model_agreement", |place| agreement::agree(place, 3000, true))],
        "smoke" => vec![("model_agreement", |place| agreement::agree(place, 60, false))],
        "crashes" => vec![("crash_of_connection", crashes::connections)],
        "servercrash" => vec![("crash_of_server", crashes::servers)],
        "order" => vec![
            ("pairs_in_order", order::pairs),
            ("two_starts", order::two_starts),
            ("start_during_work", order::start_during_work),
        ],
        "rules" => vec![
            ("owner_of_a_row", owners::owner_of_a_row),
            ("owner_in_doubt", owners::owner_in_doubt),
            ("second_dispatch", rules::second_dispatch),
            ("others_dispatch_is_kept", rules::others_dispatch_is_kept),
            ("window_grows_twice", rules::window_grows_twice),
            ("window_after_deletion", times::window_after_deletion),
            ("clock_steps_back", rules::clock_steps_back),
            ("time_after_the_locks", times::time_after_the_locks),
            ("late_limit", times::late_limit),
            ("forget_by_key", times::forget_by_key),
            ("opposite_order", rules::opposite_order),
            ("settlement_too_large", rules::settlement_too_large),
            ("lock_takes_too_long", rules::lock_takes_too_long),
            ("standby_wait_is_canceled", standby::canceled),
            ("standby_never_comes", standby::never),
        ],
        "crowd" => vec![("crowd", crowd::crowd)],
        "timing" => vec![("timing", timing::timing)],
        _ => Vec::new(),
    }
}

/// Runs one scenario and prints its line. 1 if it failed.
fn run(place: &Place, name: &str, scenario: fn(&Place) -> Verdict) -> usize {
    let start = Instant::now();
    let verdict = scenario(place);
    let seconds = start.elapsed().as_secs();
    let failed = match verdict {
        Ok(said) => {
            println!("PASS {name}: {said} ({seconds} s)");
            0
        }
        Err(why) => {
            println!("FAIL {name}: {why} ({seconds} s)");
            1
        }
    };
    // At once, so that after a crash one can see where it happened.
    let _ = std::io::stdout().flush();
    failed
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let password = std::env::var("STORELIVE_PASSWORD").unwrap_or_default();
    if args.len() != 5 || password.is_empty() || group(&args[4]).is_empty() {
        eprintln!("usage: STORELIVE_PASSWORD=... storelive HOST PORT USER GROUP");
        std::process::exit(2);
    }
    let place = Place {
        address: format!("{}:{}", args[1], args[2]),
        user: args[3].clone(),
        password: password.into_bytes(),
    };
    let mut failed = 0;
    for (name, scenario) in group(&args[4]) {
        failed += run(&place, name, scenario);
    }
    println!("DONE {}: {failed} failed", args[4]);
    if failed > 0 {
        std::process::exit(1);
    }
}
