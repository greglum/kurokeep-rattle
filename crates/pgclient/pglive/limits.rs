//! Messages at the limits of `pgwire::DEFAULT_LIMITS`, and just over them.

use crate::Scenario;
use crate::faults::is_poisoned;
use crate::server::{Server, Verdict, ensure, expect, expect_end, still_works};
use pgclient::Event;

pub const SCENARIOS: &[Scenario] = &[
    ("limit_largest_row", "a DataRow of exactly the largest length, 64 MiB", largest_row),
    ("limit_row_one_byte_over", "refused on its header", row_over),
    ("limit_long_notice", "a notice of 1,000,000 characters", long_notice),
    ("limit_notice_over", "one of 1,048,576 characters ends the connection", notice_over),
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
