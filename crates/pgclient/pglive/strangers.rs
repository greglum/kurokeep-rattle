//! Logins that a relay changes. A real server always sends the right signature, so these are what shows that the client
//! looks at it.

use crate::Scenario;
use crate::relay::{Plan, Relay};
use crate::server::{Server, TIMEOUT, Verdict, ensure, still_works};
use crate::show;
use pgclient::LOGIN_BUDGET;
use std::time::{Duration, Instant};

pub const SCENARIOS: &[Scenario] = &[
    ("relay_changes_nothing", "a login through a relay, as a baseline for the next ones", unchanged),
    ("relay_changes_the_signature", "one changed character in the server's signature: no session", |server| {
        refused(server, Plan::ChangeSignature, "auth / auth / auth", "login: scram, wrong signature")
    }),
    ("relay_drops_the_signature", "AuthenticationOk without the signature: no session", |server| {
        refused(server, Plan::DropSignature, "auth / auth / auth", "login: out of place, AuthenticationOk")
    }),
    ("relay_changes_the_nonce", "a nonce that doesn't begin with the client's: no session", |server| {
        refused(server, Plan::ChangeNonce, "auth / auth", "login: scram, nonce mismatch")
    }),
    ("relay_says_the_server_refuses", "`e=` in place of the signature: no session", |server| {
        refused(server, Plan::SignatureIsError, "auth / auth / auth", "login: scram, refused by the server")
    }),
    ("relay_lets_everybody_in", "AuthenticationOk right after AuthenticationSASL: no session", |server| {
        refused(server, Plan::OkAtOnce, "auth / auth", "login: out of place, AuthenticationOk")
    }),
    ("relay_asks_for_sasl_again", "a second round after the signature: no session", |server| {
        refused(server, Plan::AskAgain, "auth / auth / auth / auth", "login: out of place, AuthenticationSASL")
    }),
    ("relay_sends_a_row_at_login", "a DataRow is refused on its header", |server| {
        refused(server, Plan::RowFirst, "", "undecodable: too large")
    }),
    ("relay_is_ready_in_a_transaction", "ReadyForQuery with the status `T`: no session", ready_in_transaction),
    ("relay_floods_the_login", "of 300 notices, 256 are read", flood),
    ("relay_drips_the_login", "a byte now and then doesn't keep a login going: the deadline is for all of it", drips),
];

fn unchanged(server: &Server) -> Verdict {
    let relay = Relay::start(server, Plan::Keep)?;
    let (connection, answer) = relay.login(server, TIMEOUT);
    let ended = show::end(answer.end);
    let mut connection = connection.ok_or(format!("no session: {ended}"))?;
    ensure(ended == "finished", &format!("a session, and {ended}"))?;
    still_works(&mut connection)?;
    drop(connection);
    relay.finish();
    Ok(())
}

/// There is no session, and the login ends this way after these messages.
fn refused(server: &Server, plan: Plan, events: &str, end: &str) -> Verdict {
    let relay = Relay::start(server, plan)?;
    let (connection, answer) = relay.login(server, TIMEOUT);
    ensure(connection.is_none(), "there is a session")?;
    relay.finish();
    let (came, ended) = (show::events(&answer.events), show::end(answer.end));
    ensure(came == events && ended == end, &format!("expected [{events}] and {end}, got [{came}] and {ended}"))
}

fn ready_in_transaction(server: &Server) -> Verdict {
    let relay = Relay::start(server, Plan::ReadyInTransaction)?;
    let (connection, answer) = relay.login(server, TIMEOUT);
    ensure(connection.is_none(), "there is a session")?;
    relay.finish();
    let ended = show::end(answer.end);
    ensure(ended == "login: not idle", &format!("got {ended}"))?;
    ensure(show::events(&answer.events).ends_with(" / ready T"), "the last message isn't the ReadyForQuery")
}

fn flood(server: &Server) -> Verdict {
    let relay = Relay::start(server, Plan::Flood)?;
    let (connection, answer) = relay.login(server, TIMEOUT);
    ensure(connection.is_none(), "there is a session")?;
    relay.finish();
    let ended = show::end(answer.end);
    ensure(ended == "over budget", &format!("got {ended}"))?;
    let all = answer.events.iter().all(|it| matches!(it, pgclient::Event::Noticed(_)));
    ensure(all && answer.events.len() == LOGIN_BUDGET.messages, &format!("{} events", answer.events.len()))
}

/// A read never waits longer than 100 ms, but the whole login would take a minute.
fn drips(server: &Server) -> Verdict {
    let relay = Relay::start(server, Plan::SlowLogin)?;
    let start = Instant::now();
    let (connection, answer) = relay.login(server, Duration::from_millis(700));
    let took = start.elapsed();
    ensure(connection.is_none(), "there is a session")?;
    relay.finish();
    let ended = show::end(answer.end);
    ensure(ended == "timed out", &format!("got {ended}"))?;
    ensure(took < Duration::from_secs(3), &format!("it took {took:?}"))
}
