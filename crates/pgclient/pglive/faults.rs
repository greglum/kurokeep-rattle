//! Timeouts, broken connections and too much of everything. After most of these the connection is closed for good.

use crate::Scenario;
use crate::batch::{Draft, whole};
use crate::extended::run;
use crate::relay::{Plan, open_through};
use crate::server::{QUIET, Server, TIMEOUT, Verdict, ensure, expect, expect_end, query, still_works};
use crate::show;
use pgclient::{Budget, Connection, Event, Failure};
use std::net::{TcpListener, TcpStream, ToSocketAddrs};
use std::time::{Duration, Instant};

pub const SCENARIOS: &[Scenario] = &[
    ("timeout_closes_the_connection", "a query takes too long, and then the connection takes no other", timeout),
    ("timeout_of_nothing_is_refused", "for a login, for a session and for `idle`", timeout_of_nothing),
    ("timeout_while_connecting", "a listener that accepts nobody", connecting),
    ("nobody_listens", "the port is closed", nobody_listens),
    ("deadline_is_for_the_whole_answer", "a byte now and then doesn't keep a query going", slow_answer),
    ("write_times_out", "a server that reads nothing", write_times_out),
    ("closed_within_a_header", "the stream ends after 3 bytes of a message", |server| {
        closed_within(server, Plan::CloseInHeader, "")
    }),
    ("closed_within_a_body", "the stream ends one byte before the end of a message", |server| {
        closed_within(server, Plan::CloseInBody, "")
    }),
    ("one_byte_at_a_time", "a login, both protocols and a notice", one_byte),
    ("setting_while_idle", "a ParameterStatus while no query is running", setting_while_idle),
    ("many_rows", "25,000 rows in one answer, each looked at", many_rows),
    ("query_over_budget", "more messages than the caller allows close the connection", over_budget),
    ("query_over_budget_in_bytes", "and so do more bytes", over_budget_in_bytes),
    ("answer_before_the_sync", "Flush alone gets the whole answer. Without it nothing comes before the Sync", early),
];

/// The connection is closed, and the next calls say so at once. Nothing is sent, so nothing comes.
pub fn is_poisoned(connection: &mut Connection) -> Verdict {
    ensure(connection.is_closed(), "the connection isn't closed")?;
    let start = Instant::now();
    let answer = connection.query(b"select 1 as a");
    expect_end(connection, &answer, "", "already closed")?;
    let answer = connection.extended(&whole("select 1 as a", &[], &[])?);
    expect_end(connection, &answer, "", "already closed")?;
    let answer = connection.idle(QUIET);
    expect_end(connection, &answer, "", "already closed")?;
    let answer = connection.terminate();
    expect_end(connection, &answer, "", "already closed")?;
    ensure(start.elapsed() < Duration::from_millis(100), "it took a while")
}

/// The answer to the first query would be the first thing to come for the second one.
fn timeout(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    ensure(connection.set_timeout(Duration::from_millis(300)).is_ok(), "the timeout is refused")?;
    let answer = connection.query(b"select 1 as late, pg_sleep(1)");
    expect_end(&connection, &answer, "", "timed out")?;
    std::thread::sleep(Duration::from_secs(1));
    is_poisoned(&mut connection)
}

fn timeout_of_nothing(server: &Server) -> Verdict {
    let (none, answer) = pgclient::login(
        &server.address,
        server.user.as_bytes(),
        server.database.as_bytes(),
        b"pglive",
        &server.password,
        Duration::ZERO,
    );
    ensure(none.is_none() && show::end(answer.end) == "zero timeout", "a login without a timeout")?;
    let mut connection = server.open()?;
    ensure(connection.set_timeout(Duration::ZERO) == Err(Failure::ZeroTimeout), "the session takes it")?;
    let answer = connection.idle(Duration::ZERO);
    expect_end(&connection, &answer, "", "zero timeout")?;
    still_works(&mut connection)
}

/// Fills the queue of a listener that never accepts, so that the kernel leaves the next one waiting.
fn connecting(server: &Server) -> Verdict {
    let failed = |_| String::from("no listener");
    let listener = TcpListener::bind("127.0.0.1:0").map_err(failed)?;
    let address = listener.local_addr().map_err(failed)?;
    let mut waiting = Vec::new();
    while let Ok(stream) = TcpStream::connect_timeout(&address, Duration::from_millis(200)) {
        waiting.push(stream);
        ensure(waiting.len() < 10000, "the queue is never full")?;
    }
    let start = Instant::now();
    let (none, answer) =
        pgclient::login(&address.to_string(), b"a", b"b", b"pglive", &server.password, Duration::from_millis(500));
    let took = start.elapsed();
    let ended = show::end(answer.end);
    ensure(none.is_none() && ended == "timed out", &format!("got {ended}"))?;
    ensure(took < Duration::from_secs(3), &format!("it took {took:?}"))
}

fn nobody_listens(server: &Server) -> Verdict {
    // The server's own host, on a port that nothing uses.
    let mut places = server.address.to_socket_addrs().map_err(|_| String::from("no address"))?;
    let host = places.next().ok_or(String::from("no address"))?.ip();
    let (none, answer) = pgclient::login(&format!("{host}:1"), b"a", b"b", b"pglive", &server.password, TIMEOUT);
    let ended = show::end(answer.end);
    ensure(none.is_none() && ended == "not connected", &format!("got {ended}"))
}

/// Every read gets a byte within 100 ms, and the whole answer has more than 60.
fn slow_answer(server: &Server) -> Verdict {
    let (relay, mut connection) = open_through(server, Plan::SlowAnswer)?;
    ensure(connection.set_timeout(Duration::from_millis(700)).is_ok(), "the timeout is refused")?;
    let start = Instant::now();
    let answer = connection.query(b"select 7 as seven");
    let took = start.elapsed();
    expect_end(&connection, &answer, "", "timed out")?;
    ensure(took < Duration::from_secs(2), &format!("it took {took:?}"))?;
    is_poisoned(&mut connection)?;
    drop(connection);
    relay.finish();
    Ok(())
}

/// 32 MiB are more than the buffers on the way hold.
fn write_times_out(server: &Server) -> Verdict {
    let (relay, mut connection) = open_through(server, Plan::StopReading)?;
    ensure(connection.set_timeout(Duration::from_millis(500)).is_ok(), "the timeout is refused")?;
    let mut text = b"select 1 -- ".to_vec();
    text.resize(32 << 20, b'x');
    let answer = connection.query(&text);
    expect_end(&connection, &answer, "", "timed out")?;
    is_poisoned(&mut connection)?;
    drop(connection);
    relay.finish();
    Ok(())
}

fn closed_within(server: &Server, plan: Plan, events: &str) -> Verdict {
    let (relay, mut connection) = open_through(server, plan)?;
    let answer = connection.query(b"select 7 as seven");
    expect_end(&connection, &answer, events, "connection closed")?;
    is_poisoned(&mut connection)?;
    drop(connection);
    relay.finish();
    Ok(())
}

fn one_byte(server: &Server) -> Verdict {
    let (relay, mut connection) = open_through(server, Plan::OneByte)?;
    still_works(&mut connection)?;
    query(
        &mut connection,
        "do $$ begin raise notice 'hello'; end $$",
        "notice NOTICE 00000 hello / done DO / ready I",
    )?;
    let answer = run(&mut connection, &whole("select $1 as a, null as b", &[25], &[Some(b"x")])?);
    expect(&connection, &answer, "parsed / bound / columns a:25 b:25 / row x|NULL / done SELECT 1 / ready I")?;
    drop(connection);
    relay.finish();
    Ok(())
}

/// Since version 14 a server sends these only just before a ReadyForQuery. So the relay adds one after it.
fn setting_while_idle(server: &Server) -> Verdict {
    let (relay, mut connection) = open_through(server, Plan::NewsAfterReady)?;
    let answer = connection.idle(QUIET);
    expect_end(&connection, &answer, "set pglive.news=yes", "quiet")?;
    query(&mut connection, "select 7 as seven", "columns seven:23 / row 7 / done SELECT 1 / ready I")?;
    let answer = connection.idle(QUIET);
    expect_end(&connection, &answer, "set pglive.news=yes", "quiet")?;
    drop(connection);
    relay.finish();
    Ok(())
}

fn many_rows(server: &Server) -> Verdict {
    const COUNT: usize = 25000;
    let mut connection = server.open()?;
    let answer = connection.query(format!("select n, n % 7 from generate_series(1, {COUNT}) as n").as_bytes());
    let (last, events) = (answer.events.len(), &answer.events);
    ensure(show::end(answer.end) == "finished" && last == COUNT + 3, &format!("{last} events"))?;
    for n in 1..=COUNT {
        let Event::Row(values) = &events[n] else {
            return Err(format!("event {n} is no row"));
        };
        let wanted = [Some(n.to_string().into_bytes()), Some((n % 7).to_string().into_bytes())];
        ensure(values[..] == wanted, &format!("row {n} differs"))?;
    }
    let tail = show::events(&events[COUNT + 1..]);
    ensure(tail == format!("done SELECT {COUNT} / ready I"), &format!("ends with {tail}"))?;
    still_works(&mut connection)
}

fn over_budget(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    connection.set_budget(Budget { messages: 5, bytes: 1000 });
    still_works(&mut connection)?;
    let answer = connection.query(b"select n from generate_series(1, 1000) as n");
    expect_end(&connection, &answer, "columns n:23 / row 1 / row 2 / row 3 / row 4", "over budget")?;
    is_poisoned(&mut connection)
}

/// The RowDescription of one column `n` has 27 bytes on the wire, and a DataRow with one digit has 12.
fn over_budget_in_bytes(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    connection.set_budget(Budget { messages: 1000, bytes: 27 + 2 * 12 });
    let answer = connection.query(b"select n from generate_series(1, 1000) as n");
    expect_end(&connection, &answer, "columns n:23 / row 1 / row 2", "over budget")?;
    is_poisoned(&mut connection)
}

/// The relay holds the Sync back, so what comes before it came because of the Flush.
fn early(server: &Server) -> Verdict {
    for with_flush in [true, false] {
        let (relay, mut connection) = open_through(server, Plan::HoldSync)?;
        let mut draft = Draft::new();
        draft.parse("", "select 3 as n", &[])?;
        draft.bind("", "", &[])?;
        draft.execute("", 0)?;
        if with_flush {
            draft.flush();
        }
        let answer = run(&mut connection, &draft.sync());
        expect(&connection, &answer, "parsed / bound / row 3 / done SELECT 1 / ready I")?;
        ensure(relay.was_early() == with_flush, &format!("with a Flush: {with_flush}, early: {}", !with_flush))?;
        drop(connection);
        relay.finish();
    }
    Ok(())
}
