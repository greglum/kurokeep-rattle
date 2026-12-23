//! Canceling a query from another thread. All but the last group run in the clear and over TLS.

use crate::Scenario;
use crate::batch::whole;
use crate::extended::run;
use crate::lab::{Trust, pinned};
use crate::server::{QUIET, Server, TIMEOUT, Verdict, ensure, expect, expect_end, still_works};
use crate::show;
use pgclient::{Answer, Batch, CancelKey, Connection, Security};
use std::time::{Duration, Instant};

pub const SCENARIOS: &[Scenario] = &[
    ("cancel_a_query", "`pg_sleep` ends with 57014, and the session goes on", simple),
    ("cancel_an_extended_query", "the same in the extended protocol", extended),
    ("cancel_after_rows", "rows came already: they stay, and then comes 57014", after_rows),
    ("cancel_again_and_again", "one key works for the whole session", again),
    ("cancel_nothing", "no query is running: nothing happens to the session or to its next query", nothing),
    ("cancel_the_other_session", "only the session whose key it is", other),
    ("cancel_without_time", "a timeout of nothing is refused", without_time),
];

/// Over TLS only.
pub const SEALED: &[Scenario] = &[
    ("cancel_never_in_the_clear", "a key from a session over TLS isn't sent without it", never_clear),
    ("cancel_checks_the_certificate", "with a wrong pin nothing is sent, and the query goes on", wrong_pin),
    ("cancel_has_a_deadline", "a server that doesn't answer the second connection", silent),
];

/// Long enough for the query to be running.
const SOON: Duration = Duration::from_millis(300);

fn key_of(connection: &Connection) -> Result<CancelKey, String> {
    connection.cancel_key().ok_or(String::from("the session has no key"))
}

/// Runs this while another thread cancels it.
fn canceled(server: &Server, connection: &mut Connection, run: impl FnOnce(&mut Connection) -> Answer) -> Result<Answer, String> {
    let key = key_of(connection)?;
    let from = server.clone();
    let start = Instant::now();
    let other = std::thread::spawn(move || {
        std::thread::sleep(SOON);
        from.cancel(&key, TIMEOUT)
    });
    let answer = run(connection);
    let took = start.elapsed();
    let came = other.join().map_err(|_| String::from("the other thread failed"))?;
    ensure(came.is_ok(), &format!("the request failed: {}", came.err().map(show::fault).unwrap_or_default()))?;
    ensure(took >= SOON && took < Duration::from_secs(8), &format!("the query took {took:?}"))?;
    Ok(answer)
}

fn sleeps() -> Result<Batch, String> {
    whole("select pg_sleep(15) as z", &[], &[])
}

fn simple(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let answer = canceled(server, &mut connection, |it| it.query(b"select pg_sleep(15) as z"))?;
    expect(&connection, &answer, "columns z:2278 / error ERROR 57014 / ready I")?;
    still_works(&mut connection)
}

fn extended(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let batch = sleeps()?;
    let answer = canceled(server, &mut connection, |it| run(it, &batch))?;
    expect(&connection, &answer, "parsed / bound / columns z:2278 / error ERROR 57014 / ready I")?;
    still_works(&mut connection)
}

/// The function is evaluated for each row, and the server sends full buffers before the last one.
fn after_rows(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let text = "select repeat('x', 1000) as x, case when n > 100 then pg_sleep(15)::text end as z \
                from generate_series(1, 200) as n";
    let answer = canceled(server, &mut connection, |it| it.query(text.as_bytes()))?;
    let came = show::events(&answer.events[answer.events.len().saturating_sub(2)..]);
    ensure(came == "error ERROR 57014 / ready I", &format!("ends with [{came}]"))?;
    ensure(answer.events.len() > 50, &format!("only {} messages came", answer.events.len()))?;
    still_works(&mut connection)
}

fn again(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    for _ in 0..3 {
        let answer = canceled(server, &mut connection, |it| it.query(b"select pg_sleep(15) as z"))?;
        expect(&connection, &answer, "columns z:2278 / error ERROR 57014 / ready I")?;
    }
    still_works(&mut connection)
}

fn nothing(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let came = server.cancel(&key_of(&connection)?, TIMEOUT);
    ensure(came.is_ok(), &format!("the request failed: {}", came.err().map(show::fault).unwrap_or_default()))?;
    // The server handles the signal while it waits for a command.
    let answer = connection.idle(QUIET);
    expect_end(&connection, &answer, "", "quiet")?;
    still_works(&mut connection)
}

fn other(server: &Server) -> Verdict {
    let (mut one, mut two) = (server.open()?, server.open()?);
    let sleeper = std::thread::spawn(move || {
        let answer = two.query(b"select pg_sleep(1) as z");
        (expect(&two, &answer, "columns z:2278 / row  / done SELECT 1 / ready I"), two)
    });
    let answer = canceled(server, &mut one, |it| it.query(b"select pg_sleep(15) as z"))?;
    expect(&one, &answer, "columns z:2278 / error ERROR 57014 / ready I")?;
    let (came, mut two) = sleeper.join().map_err(|_| String::from("the other session failed"))?;
    came?;
    still_works(&mut two)
}

fn without_time(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let came = server.cancel(&key_of(&connection)?, Duration::ZERO).err().map(show::fault);
    ensure(came == Some(String::from("zero timeout")), &format!("got {came:?}"))?;
    still_works(&mut connection)
}

/// A query of a second isn't disturbed by a request that fails with this.
fn undisturbed(server: &Server, fails: impl Fn(&CancelKey) -> Option<String>, wanted: &str) -> Verdict {
    let mut connection = server.open()?;
    let key = key_of(&connection)?;
    let sleeper = std::thread::spawn(move || {
        let answer = connection.query(b"select pg_sleep(1) as z");
        expect(&connection, &answer, "columns z:2278 / row  / done SELECT 1 / ready I")
    });
    std::thread::sleep(SOON);
    let came = fails(&key);
    sleeper.join().map_err(|_| String::from("the session failed"))??;
    ensure(came.as_deref() == Some(wanted), &format!("expected {wanted}, got {came:?}"))
}

fn never_clear(server: &Server) -> Verdict {
    let clear = Security::<Trust>::InTheClear;
    undisturbed(server, |key| pgclient::cancel(key, &clear, TIMEOUT).err().map(show::fault), "needs TLS")
}

fn wrong_pin(server: &Server) -> Verdict {
    let mut wrong = server.clone();
    wrong.seal = Some(pinned(server, "p256_sha256")?);
    undisturbed(server, |key| wrong.cancel(key, TIMEOUT).err().map(show::fault), "certificate refused")
}

/// The session goes through somebody who passes the first connection, and answers no later one.
fn silent(server: &Server) -> Verdict {
    let middle = server.through("only_the_first")?;
    let mut connection = middle.open()?;
    let start = Instant::now();
    let came = middle.cancel(&key_of(&connection)?, Duration::from_millis(500)).err().map(show::fault);
    let took = start.elapsed();
    ensure(came == Some(String::from("timed out")), &format!("got {came:?}"))?;
    ensure(took < Duration::from_secs(2), &format!("the timeout is 500 ms, and it took {took:?}"))?;
    still_works(&mut connection)
}
