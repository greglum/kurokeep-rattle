//! What comes while no query is running, and how sessions end.

use crate::Scenario;
use crate::batch::whole;
use crate::extended::run;
use crate::server::{QUIET, Server, TIMEOUT, Verdict, ensure, expect, expect_end, prepare, query, still_works};
use pgclient::{Connection, Event, Machine};
use pgwire::{DEFAULT_LIMITS, SimpleState};
use std::time::Duration;

pub const SCENARIOS: &[Scenario] = &[
    ("idle_is_quiet", "nothing comes, and the session still works", quiet),
    ("notify_between_queries", "two notifications while idle", notify_between),
    ("notify_before_an_answer", "a notification ahead of the answer, for both protocols", notify_before),
    ("notify_oneself", "a notification within an answer, with the session's own process number", notify_oneself),
    ("terminated_while_idle", "a FATAL error while idle ends the session", terminated_while_idle),
    ("terminated_during_a_query", "a FATAL error in an answer, and then the end of the stream", terminated_during),
    ("terminated_then_a_query", "a query on a session that the server ended before", terminated_then_query),
    ("idle_session_timeout", "the server ends the session after a silence", idle_timeout),
    ("terminate_closes", "Terminate has no answer but the end of the stream", terminate_closes),
];

/// Long enough for another session to do something.
const SOON: Duration = Duration::from_millis(300);

fn quiet(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let answer = connection.idle(QUIET, TIMEOUT);
    expect_end(&connection, &answer, "", "quiet")?;
    still_works(&mut connection)
}

fn notify(server: &Server, payload: &str) -> Verdict {
    let mut other = server.open()?;
    let answer = run(
        &mut other,
        &whole("select pg_notify('news', $1) is null as x", &[25], &[Some(payload.as_bytes())])?,
    );
    expect(&other, &answer, "parsed / bound / columns x:16 / row f / done SELECT 1 / ready I")
}

fn notify_between(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    query(&mut connection, "listen news", "done LISTEN / ready I")?;
    notify(server, "first")?;
    notify(server, "")?;
    let answer = connection.idle(QUIET, TIMEOUT);
    expect_end(&connection, &answer, "notified news first / notified news ", "quiet")?;
    still_works(&mut connection)
}

/// The query is sent before the notification is read, so that comes first in the answer.
fn notify_before(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    query(&mut connection, "listen news", "done LISTEN / ready I")?;
    notify(server, "one")?;
    std::thread::sleep(SOON);
    let events = "notified news one / columns a:23 / row 1 / done SELECT 1 / ready I";
    query(&mut connection, "select 1 as a", events)?;
    notify(server, "two")?;
    std::thread::sleep(SOON);
    let answer = run(&mut connection, &whole("select 1 as a", &[], &[])?);
    expect(
        &connection,
        &answer,
        "notified news two / parsed / bound / columns a:23 / row 1 / done SELECT 1 / ready I",
    )
}

fn notify_oneself(server: &Server) -> Verdict {
    let (mut connection, own) = with_process(server)?;
    query(&mut connection, "listen news", "done LISTEN / ready I")?;
    let answer = connection.query(b"notify news, 'mine'");
    expect(&connection, &answer, "done NOTIFY / notified news mine / ready I")?;
    let is_own = answer.events.iter().any(|it| matches!(it, Event::Notified(process, _, _) if *process == own));
    ensure(is_own, "the notification names another process")
}

/// A session, and its process as the BackendKeyData says.
fn with_process(server: &Server) -> Result<(Connection, u32), String> {
    let (connection, answer) = server.login(&server.user, &server.database, &server.password);
    let connection = connection.ok_or(String::from("no session"))?;
    for event in &answer.events {
        if let Event::Key(process, _) = event {
            return Ok((connection, *process));
        }
    }
    Err(String::from("no BackendKeyData"))
}

fn terminate(server: &Server, process: u32) -> Verdict {
    let mut other = server.open()?;
    let process = process.to_string();
    let answer =
        run(&mut other, &whole("select pg_terminate_backend($1, 5000) as t", &[23], &[Some(process.as_bytes())])?);
    expect(&other, &answer, "parsed / bound / columns t:16 / row t / done SELECT 1 / ready I")
}

/// First the FATAL error, which ends the session, and then the end of the stream.
fn terminated_while_idle(server: &Server) -> Verdict {
    let (mut connection, process) = with_process(server)?;
    terminate(server, process)?;
    let answer = connection.idle(QUIET, TIMEOUT);
    expect_end(&connection, &answer, "error FATAL 57P01", "session over")?;
    let answer = connection.idle(QUIET, TIMEOUT);
    expect_end(&connection, &answer, "", "connection closed")
}

/// The error is taken as that of the query, and then no ReadyForQuery comes but the end of the stream.
fn terminated_during(server: &Server) -> Verdict {
    let (mut connection, process) = with_process(server)?;
    let text = pgwire::query(b"select pg_sleep(30) as z").map_err(|_| String::from("not written"))?;
    ensure(connection.send(&text).is_none(), "not sent")?;
    std::thread::sleep(SOON);
    terminate(server, process)?;
    let answer = connection.follow(DEFAULT_LIMITS, &[], Machine::Simple(SimpleState::Sent));
    expect_end(&connection, &answer, "columns z:2278 / error FATAL 57P01", "connection closed")
}

/// Who doesn't look before it sends a query gets the error as the answer.
fn terminated_then_query(server: &Server) -> Verdict {
    let (mut connection, process) = with_process(server)?;
    terminate(server, process)?;
    let answer = connection.query(b"select 1 as a");
    expect_end(&connection, &answer, "error FATAL 57P01", "connection closed")
}

fn idle_timeout(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    prepare(&mut connection, "set idle_session_timeout = '200ms'")?;
    let answer = connection.idle(Duration::from_secs(5), TIMEOUT);
    expect_end(&connection, &answer, "error FATAL 57P05", "session over")
}

fn terminate_closes(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    ensure(connection.send(&pgwire::TERMINATE).is_none(), "not sent")?;
    let answer = connection.idle(Duration::from_secs(5), TIMEOUT);
    expect_end(&connection, &answer, "", "connection closed")
}
