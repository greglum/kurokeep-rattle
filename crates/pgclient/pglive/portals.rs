//! Portals that are described, and the rows that go with them.

use crate::Scenario;
use crate::batch::Draft;
use crate::extended::run;
use crate::faults::is_poisoned;
use crate::relay::{Plan, open_through};
use crate::server::{Server, Verdict, expect, expect_end, still_works};

pub const SCENARIOS: &[Scenario] = &[
    (
        "describe_a_portal_and_run_two",
        "the first stops at its limit, and the second has other columns",
        describe_one_run_two,
    ),
    ("describe_a_portal_and_fetch_in_portions", "one description, and three Executes of the portal", in_portions),
    (
        "describe_two_portals_and_run_both",
        "both descriptions come first, and then the rows of each, in turns",
        describe_two,
    ),
    ("describe_a_portal_and_bind_another", "the second Bind takes nothing from the first portal", bind_another),
    (
        "relay_narrows_a_later_portion",
        "after a PortalSuspended, a row with one value too few closes the connection",
        narrowed,
    ),
];

/// The portal `p1` has two columns and stops after one row. Then `p2` runs, and has one.
fn describe_one_run_two(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let mut batch = Draft::new();
    batch.parse("one", "select n as a, -n as b from generate_series(1, 3) as n", &[])?;
    batch.parse("two", "select 3 as c", &[])?;
    batch.bind("p1", "one", &[])?;
    batch.bind("p2", "two", &[])?;
    batch.describe_portal("p1")?;
    batch.execute("p1", 1)?;
    batch.execute("p2", 0)?;
    let answer = run(&mut connection, &batch.sync());
    expect(
        &connection,
        &answer,
        "parsed / parsed / bound / bound / columns a:23 b:23 / row 1|-1 / suspended / row 3 / done SELECT 1 / ready I",
    )?;
    still_works(&mut connection)
}

const THREE_ROWS: &str = "select n as a, -n as b from generate_series(1, 3) as n";

/// Described once, and then fetched one row at a time.
fn portions() -> Result<pgclient::Batch, String> {
    let mut batch = Draft::new();
    batch.parse("", THREE_ROWS, &[])?;
    batch.bind("p", "", &[])?;
    batch.describe_portal("p")?;
    batch.execute("p", 1)?;
    batch.execute("p", 1)?;
    batch.execute("p", 0)?;
    Ok(batch.sync())
}

fn in_portions(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let answer = run(&mut connection, &portions()?);
    expect(
        &connection,
        &answer,
        "parsed / bound / columns a:23 b:23 / row 1|-1 / suspended / row 2|-2 / suspended / row 3|-3 / done SELECT 1 \
         / ready I",
    )?;
    still_works(&mut connection)
}

fn describe_two(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let mut batch = Draft::new();
    batch.parse("one", THREE_ROWS, &[])?;
    batch.parse("two", "select 10 * n as c from generate_series(1, 2) as n", &[])?;
    batch.bind("p1", "one", &[])?;
    batch.bind("p2", "two", &[])?;
    batch.describe_portal("p1")?;
    batch.describe_portal("p2")?;
    batch.execute("p1", 1)?;
    batch.execute("p2", 1)?;
    batch.execute("p1", 0)?;
    batch.execute("p2", 0)?;
    let answer = run(&mut connection, &batch.sync());
    expect(
        &connection,
        &answer,
        "parsed / parsed / bound / bound / columns a:23 b:23 / columns c:23 / row 1|-1 / suspended / row 10 \
         / suspended / row 2|-2 / row 3|-3 / done SELECT 2 / row 20 / done SELECT 1 / ready I",
    )?;
    still_works(&mut connection)
}

fn bind_another(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let mut batch = Draft::new();
    batch.parse("one", "select 1 as a, 2 as b", &[])?;
    batch.parse("two", "select 3 as c", &[])?;
    batch.bind("p1", "one", &[])?;
    batch.describe_portal("p1")?;
    batch.bind("p2", "two", &[])?;
    batch.execute("p1", 0)?;
    batch.execute("p2", 0)?;
    let answer = run(&mut connection, &batch.sync());
    expect(
        &connection,
        &answer,
        "parsed / parsed / bound / columns a:23 b:23 / bound / row 1|2 / done SELECT 1 / row 3 / done SELECT 1 \
         / ready I",
    )?;
    still_works(&mut connection)
}

fn narrowed(server: &Server) -> Verdict {
    let (relay, mut connection) = open_through(server, Plan::NarrowAfterSuspended)?;
    let answer = run(&mut connection, &portions()?);
    let events = "parsed / bound / columns a:23 b:23 / row 1|-1 / suspended";
    expect_end(&connection, &answer, events, "a row of the wrong width")?;
    is_poisoned(&mut connection)?;
    drop(connection);
    relay.finish();
    Ok(())
}
