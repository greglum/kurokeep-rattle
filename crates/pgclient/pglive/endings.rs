//! Sessions over TLS that wait, that carry much, and that the server ends.

use crate::Scenario;
use crate::faults::is_poisoned;
use crate::lab::{pinned, session};
use crate::server::{QUIET, Server, TIMEOUT, Verdict, ensure, expect_end, prepare, query, still_works};
use crate::show;
use pgclient::{Connection, Event};
use std::time::{Duration, Instant};

pub const SCENARIOS: &[Scenario] = &[
    ("tls_idle", "silence isn't a failure, five times in a row, and the session still works", idle),
    ("tls_half_a_record", "half a record comes while `idle` waits: that is silence, and nothing of it is lost", half),
    ("tls_timeout", "a query takes too long, and then the connection takes no other", timeout),
    ("tls_write_times_out", "the server's side stops reading within a long query: timed out, and closed", stalls),
    ("tls_long_query", "a query of 3,000,000 characters, so many records from the client", long_query),
    ("tls_large_answer", "16,384 rows of 1,024 bytes, each looked at", large_answer),
    ("tls_terminate", "Terminate, and the stream ends", terminate),
    ("tls_backend_is_killed", "the server's process is gone within an answer: the connection is closed, and nothing looks finished", killed),
    ("tls_restart_in_a_query", "the server shuts down and starts again within a query", restart),
];

fn idle(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    for _ in 0..5 {
        let answer = connection.idle(Duration::from_millis(50));
        expect_end(&connection, &answer, "", "quiet")?;
    }
    still_works(&mut connection)
}

fn half(server: &Server) -> Verdict {
    let mut connection =
        session(server.through("cut_in_half")?.open_as(&pinned(server, "rsa_sha256")?, &server.user, TIMEOUT))?;
    query(&mut connection, "listen halves", "done LISTEN / ready I")?;
    std::thread::sleep(Duration::from_millis(700));
    prepare(&mut server.open()?, "notify halves, 'whole'")?;
    std::thread::sleep(Duration::from_millis(100));
    // The first half is here, or on its way.
    let answer = connection.idle(QUIET);
    expect_end(&connection, &answer, "", "quiet")?;
    let answer = connection.idle(Duration::from_secs(3));
    expect_end(&connection, &answer, "notified halves whole", "quiet")?;
    still_works(&mut connection)
}

fn timeout(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let set = connection.set_timeout(Duration::from_millis(500));
    ensure(set.is_ok(), "the timeout is refused")?;
    let start = Instant::now();
    let answer = connection.query(b"select pg_sleep(15) as z");
    let took = start.elapsed();
    ensure(took < Duration::from_secs(2), &format!("it took {took:?}"))?;
    // The server keeps the RowDescription until it has more to say.
    expect_end(&connection, &answer, "", "timed out")?;
    is_poisoned(&mut connection)
}

/// Much more than the buffers of the two sockets hold.
fn stalls(server: &Server) -> Verdict {
    let mut connection =
        session(server.through("stops_reading")?.open_as(&pinned(server, "rsa_sha256")?, &server.user, TIMEOUT))?;
    let set = connection.set_timeout(Duration::from_secs(3));
    ensure(set.is_ok(), "the timeout is refused")?;
    let answer = connection.query(format!("select '{}' as x", "x".repeat(48 << 20)).as_bytes());
    expect_end(&connection, &answer, "", "timed out")?;
    is_poisoned(&mut connection)
}

fn long_query(server: &Server) -> Verdict {
    let text = format!("select length('{}') as n", "x".repeat(3000000));
    let mut connection = server.open()?;
    let answer = connection.query(text.as_bytes());
    expect_end(&connection, &answer, "columns n:23 / row 3000000 / done SELECT 1 / ready I", "finished")?;
    still_works(&mut connection)
}

/// How long rows of 1,024 bytes take, each looked at.
fn rows(connection: &mut Connection, count: usize) -> Result<Duration, String> {
    let start = Instant::now();
    let text = format!("select lpad(n::text, 1024, '.') as x from generate_series(1, {count}) as n");
    let answer = connection.query(text.as_bytes());
    ensure(show::end(answer.end) == "finished", &format!("got {}", show::end(answer.end)))?;
    ensure(answer.events.len() == count + 3, &format!("{} messages came", answer.events.len()))?;
    for n in 1..=count {
        let wanted = format!("{n:.>1024}");
        let is_good = match &answer.events[n] {
            Event::Row(values) => matches!(&values[..], [Some(value)] if value[..] == *wanted.as_bytes()),
            _ => false,
        };
        ensure(is_good, &format!("row {n} differs"))?;
    }
    Ok(start.elapsed())
}

/// The times are for the reader: how much longer it takes with TLS, and whether four times as much takes four times as long.
fn large_answer(server: &Server) -> Verdict {
    let (mut connection, mut clear) = (server.open()?, server.in_the_clear()?);
    let (small, large) = (rows(&mut connection, 4096)?, rows(&mut connection, 16384)?);
    let without = rows(&mut clear, 16384)?;
    println!("NOTE 4 MiB of rows took {small:?} over TLS, 16 MiB took {large:?}, and {without:?} in the clear");
    still_works(&mut connection)
}

fn terminate(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let answer = connection.terminate();
    expect_end(&connection, &answer, "", "connection closed")?;
    is_poisoned(&mut connection)
}

/// A stream that is cut and one that ends with a close_notify are both `connection closed`. An answer that isn't whole is never
/// one that is finished.
fn killed(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let text = "copy (select 1) to program 'kill -9 $PPID'";
    let answer = connection.query(format!("select 5 as five; {text}").as_bytes());
    let ended = show::end(answer.end);
    ensure(ended == "connection closed", &format!("got [{}] and {ended}", show::events(&answer.events)))?;
    is_poisoned(&mut connection)?;
    comes_back(server)
}

/// The server is up again, so that a new session works.
fn comes_back(server: &Server) -> Verdict {
    let start = Instant::now();
    loop {
        let (connection, _) = server.login(&server.user, &server.database, &server.password);
        if let Some(mut connection) = connection {
            return still_works(&mut connection);
        }
        ensure(start.elapsed() < Duration::from_secs(20), "the server doesn't come back")?;
        std::thread::sleep(Duration::from_millis(100));
    }
}

fn shut_down(admin: &mut Connection) {
    // The session may be ended before the answer is there.
    let _ = admin.query(b"copy (select 1) to program 'kill -INT $(head -1 postmaster.pid)'");
}

/// `run.sh` starts the server again when it ended.
fn restart(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let mut admin = server.in_the_clear()?;
    let other = std::thread::spawn(move || {
        std::thread::sleep(Duration::from_millis(300));
        shut_down(&mut admin);
    });
    let answer = connection.query(b"select pg_sleep(15) as z");
    other.join().map_err(|_| String::from("the other session failed"))?;
    expect_end(&connection, &answer, "columns z:2278 / error FATAL 57P01", "connection closed")?;
    is_poisoned(&mut connection)?;
    comes_back(server)
}
