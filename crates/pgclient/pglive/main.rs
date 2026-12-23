//! The live check: a fixed list of scenarios against a real server, and one line for each, with PASS or FAIL.
//!
//! `pglive HOST PORT USER DATABASE`, with the password in PGLIVE_PASSWORD. A fifth argument, `trust`, `md5` or
//! `password`, says that the server is set to that method, and then the one scenario is that it is refused. With `tls`
//! the server has TLS, and the folder PGLIVE_LAB has what `lab` reads.

#![targets("x86_64-linux")]

mod batch;
mod bindings;
mod cancels;
mod endings;
mod extended;
mod faults;
mod flood;
mod lab;
mod limits;
mod logins;
mod portals;
mod raw;
mod relay;
mod seals;
mod server;
mod sessions;
mod show;
mod simple;
mod strangers;
mod transactions;

use lab::{Lab, pinned};
use server::{Server, Verdict};
use std::io::Write;

/// The name, what it shows, and how.
type Scenario = (&'static str, &'static str, fn(&Server) -> Verdict);

/// These run in the clear, and again over TLS, where their names begin with `tls/`.
const BOTH: &[&[Scenario]] = &[
    logins::SCENARIOS,
    simple::SCENARIOS,
    extended::SCENARIOS,
    portals::SCENARIOS,
    transactions::SCENARIOS,
    sessions::SCENARIOS,
    limits::SCENARIOS,
    faults::SCENARIOS,
    cancels::SCENARIOS,
];

/// But not these: they go through `relay`, which has no TLS, or call `pgclient::login` themselves.
const ONLY_CLEAR: &[&str] = &[
    "relay_narrows_a_later_portion",
    "budget_refuses_a_row_on_its_header",
    "timeout_of_nothing_is_refused",
    "timeout_while_connecting",
    "next_address_gets_its_time",
    "nobody_listens",
    "deadline_is_for_the_whole_answer",
    "write_times_out",
    "closed_within_a_header",
    "closed_within_a_body",
    "one_byte_at_a_time",
    "setting_while_idle",
    "setting_before_idle",
    "silence_within_a_message",
    "answer_before_the_sync",
];

#[derive(Default)]
struct Tally {
    count: usize,
    failed: usize,
}

impl Tally {
    fn line(&mut self, is_good: bool, line: String) {
        self.count += 1;
        self.failed += usize::from(!is_good);
        println!("{line}");
        // At once, so that after a crash one can see where it happened.
        let _ = std::io::stdout().flush();
    }

    fn run(&mut self, server: &Server, prefix: &str, scenarios: &[Scenario]) {
        for (name, shows, run) in scenarios {
            if !prefix.is_empty() && ONLY_CLEAR.contains(name) {
                continue;
            }
            match run(server) {
                Ok(()) => self.line(true, format!("PASS {prefix}{name}: {shows}")),
                Err(why) => self.line(false, format!("FAIL {prefix}{name}: {why}")),
            }
        }
    }
}

/// Everything over TLS, or that there is no session with what `run.sh` made.
fn run_sealed(server: &mut Server, tally: &mut Tally) -> Verdict {
    server.seal = Some(pinned(server, lab::USUAL)?);
    for group in BOTH {
        tally.run(server, "tls/", group);
    }
    for group in [cancels::SEALED, seals::SCENARIOS, bindings::SCENARIOS, endings::SCENARIOS] {
        tally.run(server, "", group);
    }
    Ok(())
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    let password = std::env::var("PGLIVE_PASSWORD").unwrap_or_default();
    if args.len() < 5 || password.is_empty() {
        eprintln!("usage: PGLIVE_PASSWORD=... pglive HOST PORT USER DATABASE [trust|md5|password|tls]");
        std::process::exit(2);
    }
    let mut server = Server {
        address: format!("{}:{}", args[1], args[2]),
        user: args[3].clone(),
        database: args[4].clone(),
        password: password.into_bytes(),
        seal: None,
        lab: Lab::default(),
    };
    let mut tally = Tally::default();
    match args.get(5).map(|it| it.as_str()) {
        None => {
            for group in BOTH {
                tally.run(&server, "", group);
            }
            for group in [strangers::SCENARIOS, raw::SCENARIOS, flood::SCENARIOS, seals::WITHOUT] {
                tally.run(&server, "", group);
            }
        }
        Some("trust") => tally.run(&server, "", logins::TRUST),
        Some("md5") => tally.run(&server, "", logins::MD5),
        Some("password") => tally.run(&server, "", logins::PASSWORD),
        Some("tls") => {
            let Some(lab) = Lab::read(&std::env::var("PGLIVE_LAB").unwrap_or_default()) else {
                eprintln!("PGLIVE_LAB has no folder with the files `pins` and `ports`");
                std::process::exit(2);
            };
            server.lab = lab;
            if let Err(why) = run_sealed(&mut server, &mut tally) {
                tally.line(false, format!("FAIL lab: {why}"));
            }
        }
        Some(_) => {
            eprintln!("the method is trust, md5, password or tls");
            std::process::exit(2);
        }
    }
    println!("DONE {} scenarios, {} failed", tally.count, tally.failed);
    std::process::exit(if tally.failed == 0 { 0 } else { 1 });
}
