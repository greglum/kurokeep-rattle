//! Messages at the limits of `pgwire::DEFAULT_LIMITS`, and just over them.

use crate::Scenario;
use crate::faults::is_poisoned;
use crate::relay::{LATER, Plan, open_through};
use crate::server::{QUIET, Server, Verdict, ensure, expect, expect_end, prepare, query, still_works};
use pgclient::{Budget, DEFAULT_BUDGET, Event};
use std::time::Instant;

pub const SCENARIOS: &[Scenario] = &[
    ("limit_largest_row", "a DataRow of exactly the largest length, 64 MiB", largest_row),
    ("limit_row_one_byte_over", "refused on its header", row_over),
    ("limit_long_notice", "a notice of 1,000,000 characters", long_notice),
    ("limit_notice_over", "one of 1,048,576 characters ends the connection", notice_over),
    (
        "budget_refuses_a_row_on_its_header",
        "of a row of 64 MiB the client reads the header, answers before more comes, and takes no more",
        header_is_enough,
    ),
    ("budget_refuses_a_large_row", "a row of 32 MiB, with 1 MiB to spend", large_row),
    ("budget_is_for_idle_too", "a notification that is longer than what is left", idle_over_budget),
    (
        "idle_uses_up_its_budget",
        "with its last message taken, `idle` waits for the silence. One more closes the connection",
        idle_uses_up,
    ),
];

/// The length of a DataRow with one value counts itself (4), the count of values (2) and the value's length (4).
const LARGEST: usize = 67108864 - 10;

/// `show` gives only the length of a long text, so the bytes are looked at here.
fn is_all_x(bytes: &[u8]) -> bool {
    bytes.iter().all(|it| *it == b'x')
}

fn largest_row(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let answer = connection.query(format!("select repeat('x', {LARGEST}) as big").as_bytes());
    let events = format!("columns big:25 / row <{LARGEST} bytes> / done SELECT 1 / ready I");
    expect(&connection, &answer, &events)?;
    let is_good = answer.events.iter().any(|it| match it {
        Event::Row(values) => matches!(&values[..], [Some(value)] if is_all_x(value)),
        _ => false,
    });
    ensure(is_good, "the value has other bytes")?;
    still_works(&mut connection)
}

/// Refused on the header, before the row is there.
fn row_over(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let answer = connection.query(format!("select repeat('x', {}) as big", LARGEST + 1).as_bytes());
    expect_end(&connection, &answer, "columns big:25", "undecodable: too large")?;
    is_poisoned(&mut connection)
}

fn notice_of(size: usize) -> String {
    format!("do $$ begin raise notice '%', repeat('x', {size}); end $$")
}

fn long_notice(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let answer = connection.query(notice_of(1000000).as_bytes());
    expect(&connection, &answer, "notice NOTICE 00000 <1000000 bytes> / done DO / ready I")?;
    let is_good = answer.events.iter().any(|it| match it {
        Event::Noticed(report) => matches!(&report.text, Some(text) if is_all_x(text)),
        _ => false,
    });
    ensure(is_good, "the text has other bytes")?;
    still_works(&mut connection)
}

/// The limit for everything but a DataRow is 1 MiB, so a server that says more loses the connection.
fn notice_over(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let answer = connection.query(notice_of(1048576).as_bytes());
    expect_end(&connection, &answer, "", "undecodable: too large")?;
    is_poisoned(&mut connection)
}

/// The relay sends the header, waits, and then sends as much of the row as the client takes.
fn header_is_enough(server: &Server) -> Verdict {
    let (relay, mut connection) = open_through(server, Plan::HugeRow)?;
    connection.set_budget(Budget { messages: 100, bytes: 4096 });
    let start = Instant::now();
    let answer = connection.query(b"select 7 as seven");
    let took = start.elapsed();
    expect_end(&connection, &answer, "", "over budget")?;
    ensure(took < LATER, &format!("it took {took:?}, so it waited for more than the header"))?;
    is_poisoned(&mut connection)?;
    drop(connection);
    let taken = relay.finish();
    // The first write can still go through, before the kernel hears that nobody is there.
    ensure(taken < 1 << 20, &format!("{taken} bytes of the row were taken"))
}

fn large_row(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    connection.set_budget(Budget { messages: 100, bytes: 1 << 20 });
    let answer = connection.query(format!("select repeat('x', {}) as big", 32 << 20).as_bytes());
    expect_end(&connection, &answer, "columns big:25", "over budget")?;
    is_poisoned(&mut connection)
}

fn idle_over_budget(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    query(&mut connection, "listen news", "done LISTEN / ready I")?;
    let mut other = server.open()?;
    query(&mut other, "notify news, 'short'", "done NOTIFY / ready I")?;
    prepare(&mut other, "select pg_notify('news', repeat('x', 5000))")?;
    connection.set_budget(Budget { messages: 100, bytes: 1000 });
    let answer = connection.idle(QUIET);
    expect_end(&connection, &answer, "notified news short", "over budget")?;
    is_poisoned(&mut connection)
}

fn idle_uses_up(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    query(&mut connection, "listen news", "done LISTEN / ready I")?;
    let mut other = server.open()?;
    for text in ["notify news, 'one'", "notify news, 'two'"] {
        query(&mut other, text, "done NOTIFY / ready I")?;
    }
    connection.set_budget(Budget { messages: 2, bytes: 1000 });
    let answer = connection.idle(QUIET);
    expect_end(&connection, &answer, "notified news one / notified news two", "quiet")?;
    connection.set_budget(DEFAULT_BUDGET);
    still_works(&mut connection)?;
    for text in ["notify news, 'three'", "notify news, 'four'"] {
        query(&mut other, text, "done NOTIFY / ready I")?;
    }
    connection.set_budget(Budget { messages: 1, bytes: 1000 });
    let answer = connection.idle(QUIET);
    expect_end(&connection, &answer, "notified news three", "over budget")?;
    is_poisoned(&mut connection)
}
