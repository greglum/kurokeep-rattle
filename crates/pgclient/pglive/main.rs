//! The live check: a fixed list of scenarios against a real server, and one line for each, with PASS or FAIL.
//!
//! `pglive HOST PORT USER DATABASE`, with the password in PGLIVE_PASSWORD. A fifth argument, `trust`, `md5` or
//! `password`, says that the server is set to that method, and then the one scenario is that it is refused.

#![targets("x86_64-linux")]

mod batch;
mod extended;
mod faults;
mod flood;
mod limits;
mod logins;
mod portals;
mod raw;
mod relay;
mod server;
mod sessions;
mod show;
mod simple;
mod strangers;
mod transactions;

use server::{Server, Verdict};
use std::io::Write;

/// The name, what it shows, and how.
type Scenario = (&'static str, &'static str, fn(&Server) -> Verdict);

fn report(server: &Server, scenarios: &[Scenario]) -> usize {
    let mut failed = 0;
    for (name, shows, run) in scenarios {
        match run(server) {
            Ok(()) => println!("PASS {name}: {shows}"),
            Err(why) => {
                failed += 1;
                println!("FAIL {name}: {why}");
            }
        }
        // At once, so that after a crash one can see where it happened.
        let _ = std::io::stdout().flush();
    }
    failed
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let password = std::env::var("PGLIVE_PASSWORD").unwrap_or_default();
    if args.len() < 5 || password.is_empty() {
        eprintln!("usage: PGLIVE_PASSWORD=... pglive HOST PORT USER DATABASE [trust|md5|password]");
        std::process::exit(2);
    }
    let server = Server {
        address: format!("{}:{}", args[1], args[2]),
        user: args[3].clone(),
        database: args[4].clone(),
        password: password.into_bytes(),
    };
    let mut failed = 0;
    let mut count = 0;
    let groups: Vec<&[Scenario]> = match args.get(5).map(|it| it.as_str()) {
        None => vec![
            logins::SCENARIOS,
            strangers::SCENARIOS,
            raw::SCENARIOS,
            simple::SCENARIOS,
            extended::SCENARIOS,
            portals::SCENARIOS,
            transactions::SCENARIOS,
            sessions::SCENARIOS,
            limits::SCENARIOS,
            faults::SCENARIOS,
            flood::SCENARIOS,
        ],
        Some("trust") => vec![logins::TRUST],
        Some("md5") => vec![logins::MD5],
        Some("password") => vec![logins::PASSWORD],
        Some(_) => {
            eprintln!("the method is trust, md5 or password");
            std::process::exit(2);
        }
    };
    for group in groups {
        count += group.len();
        failed += report(&server, group);
    }
    println!("DONE {count} scenarios, {failed} failed");
    std::process::exit(if failed == 0 { 0 } else { 1 });
}
