//! A server that never stops talking. The client has the next message each time that it looks, and has to stop anyway.
//!
//! Each notification has its number as the process, so a scenario can tell whether one is missing.

use crate::Scenario;
use crate::faults::is_poisoned;
use crate::relay::{Plan, open_through};
use crate::server::{QUIET, Server, TIMEOUT, Verdict, ensure, still_works};
use crate::show;
use pgclient::{Answer, Budget, DEFAULT_BUDGET, Event};
use std::io::Write;
use std::net::TcpStream;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::time::{Duration, Instant};

pub const SCENARIOS: &[Scenario] = &[
    ("flood_ends_a_query", "small messages that are here already don't keep a query going", query_stops),
    (
        "flood_ends_idle_and_nothing_is_lost",
        "nor `idle`, which leaves the connection open and the other messages for the next call",
        idle_stops,
    ),
];

/// The size of one message of the flood.
const SIZE: usize = 12;
/// How many of them one read of the client brings at most.
const ONE_READ: usize = 65536 / SIZE;
/// More than any scenario takes, so that only the time can end a call.
const ENOUGH: Budget = Budget { messages: 1000000000, bytes: 100000000000 };

/// Writes notifications from the channel `n`, with an empty payload, until `is_over`. Gives whether the client is still
/// there.
pub fn pour(to: &mut TcpStream, is_over: &AtomicBool, poured: &AtomicUsize) -> bool {
    let mut number = 0u32;
    while !is_over.swap(false, Ordering::SeqCst) {
        let mut bytes = Vec::new();
        for _ in 0..1000 {
            bytes.extend_from_slice(&[b'A', 0, 0, 0, 11]);
            bytes.extend_from_slice(&number.to_be_bytes());
            bytes.extend_from_slice(b"n\0\0");
            number += 1;
        }
        if to.write_all(&bytes).is_err() {
            return false;
        }
        poured.fetch_add(1000, Ordering::SeqCst);
    }
    true
}

/// The events are the notifications from the number `next` on, each once and in order. Gives the number after them.
fn numbered(answer: &Answer, next: usize) -> Result<usize, String> {
    for (at, event) in answer.events.iter().enumerate() {
        let is_next = matches!(event, Event::Notified(number, channel, payload)
            if *number as usize == next + at && channel[..] == *b"n" && payload.is_empty());
        ensure(is_next, &format!("event {at} is not the notification {}", next + at))?;
    }
    Ok(next + answer.events.len())
}

fn is_near(took: Duration, timeout: Duration) -> Verdict {
    let is_near = took >= timeout && took < timeout + Duration::from_millis(500);
    ensure(is_near, &format!("the timeout is {timeout:?}, and it took {took:?}"))
}

/// The clock is looked at before each read too, and one read brings no more than `ONE_READ` messages. So a client that
/// looks only then is late by no more than the time for those, about a millisecond, which is too little to judge by.
/// But it has taken all of them. With a timeout much shorter than that, one that looks after each message has taken
/// few.
fn query_stops(server: &Server) -> Verdict {
    let timeout = Duration::from_micros(100);
    for _ in 0..10 {
        let (relay, mut connection) = open_through(server, Plan::FloodLater)?;
        connection.set_budget(ENOUGH);
        ensure(connection.set_timeout(timeout).is_ok(), "the timeout is refused")?;
        relay.release();
        // So that the first read finds as many as it can take.
        std::thread::sleep(Duration::from_millis(200));
        let start = Instant::now();
        let answer = connection.query(b"select 7 as seven");
        let took = start.elapsed();
        let ended = show::end(answer.end);
        ensure(ended == "timed out", &format!("got {ended}"))?;
        is_near(took, timeout)?;
        let count = numbered(&answer, 0)?;
        is_poisoned(&mut connection)?;
        drop(connection);
        relay.finish();
        // On a busy machine the time can be over before the first read. That says nothing, so it is done again.
        if count > 0 {
            return ensure(count < ONE_READ / 2, &format!("it took {count} messages, and a read has {ONE_READ}"));
        }
    }
    Err(String::from("the time was over before the first message, ten times"))
}

/// Without a look at the clock after a message, `idle` would end only when it has none left: as quiet, or as timed out
/// within the next one.
fn idle_stops(server: &Server) -> Verdict {
    let timeout = Duration::from_millis(100);
    let (relay, mut connection) = open_through(server, Plan::FloodLater)?;
    connection.set_budget(ENOUGH);
    ensure(connection.set_timeout(timeout).is_ok(), "the timeout is refused")?;
    relay.release();
    std::thread::sleep(Duration::from_millis(50));
    let mut next = 0;
    for _ in 0..3 {
        let start = Instant::now();
        let answer = connection.idle(QUIET);
        let took = start.elapsed();
        let ended = show::end(answer.end);
        ensure(ended == "time up", &format!("got {ended} after {} messages", answer.events.len()))?;
        is_near(took, timeout)?;
        let after = numbered(&answer, next)?;
        ensure(after > next, "no message came")?;
        next = after;
        ensure(!connection.is_closed(), "the connection is closed")?;
    }
    // The flood ends, and the rest of it is still there.
    relay.release();
    ensure(connection.set_timeout(TIMEOUT).is_ok(), "the timeout is refused")?;
    let answer = connection.idle(QUIET);
    let ended = show::end(answer.end);
    ensure(ended == "quiet", &format!("got {ended} after the flood"))?;
    next = numbered(&answer, next)?;
    ensure(next == relay.poured(), &format!("{next} messages came, and {} were sent", relay.poured()))?;
    connection.set_budget(DEFAULT_BUDGET);
    still_works(&mut connection)?;
    drop(connection);
    relay.finish();
    Ok(())
}
