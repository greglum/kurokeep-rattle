//! Messages at the limits of `pgwire::DEFAULT_LIMITS`, and just over them.

use crate::Scenario;
use crate::server::{Server, Verdict, expect_end, query, still_works};

pub const SCENARIOS: &[Scenario] = &[
    ("limit_largest_row", "a DataRow of exactly the largest length, 64 MiB", largest_row),
    ("limit_row_one_byte_over", "refused on its header", row_over),
    ("limit_long_notice", "a notice of 1,000,000 characters", long_notice),
    ("limit_notice_over", "one of 1,048,576 characters ends the connection", notice_over),
];

/// The length of a DataRow with one value counts itself (4), the count of values (2) and the value's length (4).
const LARGEST: usize = 67108864 - 10;

fn largest_row(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    query(
        &mut connection,
        &format!("select repeat('x', {LARGEST}) as big"),
        &format!("columns big:25 / row <{LARGEST} bytes> / done SELECT 1 / ready I"),
    )?;
    still_works(&mut connection)
}

/// Refused on the header, before the row is there.
fn row_over(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let answer = connection.query(format!("select repeat('x', {}) as big", LARGEST + 1).as_bytes());
    expect_end(&connection, &answer, "columns big:25", "undecodable: too large")
}

fn notice_of(size: usize) -> String {
    format!("do $$ begin raise notice '%', repeat('x', {size}); end $$")
}

fn long_notice(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let events = "notice NOTICE 00000 <1000000 bytes> / done DO / ready I";
    query(&mut connection, &notice_of(1000000), events)?;
    still_works(&mut connection)
}

/// The limit for everything but a DataRow is 1 MiB, so a server that says more loses the connection.
fn notice_over(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let answer = connection.query(notice_of(1048576).as_bytes());
    expect_end(&connection, &answer, "", "undecodable: too large")
}
