//! Transactions, and portals that live as long as one.

use crate::Scenario;
use crate::batch::{Draft, whole};
use crate::extended::run;
use crate::server::{Server, Verdict, expect, prepare, query, still_works};
use pgwire::Target;

pub const SCENARIOS: &[Scenario] = &[
    ("transaction_commit", "the statuses `T` and `I`, and another session sees the row only after the COMMIT", commit),
    ("transaction_rollback", "and here the row is gone", rollback),
    ("transaction_error_gives_status_e", "the status `E`, until the transaction is ended", failed),
    ("transaction_deferred_constraint", "the COMMIT itself fails", deferred),
    (
        "transaction_deferred_constraint_at_sync",
        "the error comes after the CommandComplete, in answer to the Sync",
        deferred_at_sync,
    ),
    ("portal_limit_across_syncs", "in a transaction a portal outlives a Sync", limit_across_syncs),
    ("portal_gone_after_sync", "outside of one it doesn't", gone_after_sync),
];

fn commit(server: &Server) -> Verdict {
    let mut one = server.open()?;
    let mut other = server.open()?;
    prepare(&mut one, "drop table if exists pglive_kept; create table pglive_kept (x int)")?;
    query(&mut one, "begin", "done BEGIN / ready T")?;
    let answer = run(&mut one, &whole("insert into pglive_kept values ($1)", &[23], &[Some(b"3")])?);
    expect(&one, &answer, "parsed / bound / no columns / done INSERT 0 1 / ready T")?;
    let count = "select count(*) as n from pglive_kept";
    query(&mut other, count, "columns n:20 / row 0 / done SELECT 1 / ready I")?;
    query(&mut one, "commit", "done COMMIT / ready I")?;
    query(&mut other, count, "columns n:20 / row 1 / done SELECT 1 / ready I")?;
    prepare(&mut one, "drop table pglive_kept")
}

fn rollback(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    prepare(&mut connection, "create temp table undone (x int)")?;
    query(&mut connection, "begin", "done BEGIN / ready T")?;
    query(&mut connection, "insert into undone values (1)", "done INSERT 0 1 / ready T")?;
    query(&mut connection, "rollback", "done ROLLBACK / ready I")?;
    let count = "select count(*) as n from undone";
    query(&mut connection, count, "columns n:20 / row 0 / done SELECT 1 / ready I")
}

/// After an error, everything but the end of the transaction is refused, and a COMMIT rolls back.
fn failed(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    query(&mut connection, "begin", "done BEGIN / ready T")?;
    query(&mut connection, "select 1/0", "error ERROR 22012 / ready E")?;
    query(&mut connection, "select 1", "error ERROR 25P02 / ready E")?;
    let answer = run(&mut connection, &whole("select 1", &[], &[])?);
    expect(&connection, &answer, "error ERROR 25P02 / ready E")?;
    query(&mut connection, "commit", "done ROLLBACK / ready I")?;
    still_works(&mut connection)
}

const FAMILY: &str = "create temp table parent (id int primary key); create temp table child \
                      (id int references parent deferrable initially deferred)";

fn deferred(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    prepare(&mut connection, FAMILY)?;
    query(&mut connection, "begin", "done BEGIN / ready T")?;
    query(&mut connection, "insert into child values (1)", "done INSERT 0 1 / ready T")?;
    query(&mut connection, "commit", "error ERROR 23503 / ready I")?;
    still_works(&mut connection)
}

/// Without a BEGIN, the Sync commits. So the error comes after the CommandComplete, in answer to the Sync.
fn deferred_at_sync(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    prepare(&mut connection, FAMILY)?;
    let answer = run(&mut connection, &whole("insert into child values ($1)", &[23], &[Some(b"1")])?);
    let events = "parsed / bound / no columns / done INSERT 0 1 / error ERROR 23503 / ready I";
    expect(&connection, &answer, events)?;
    let count = "select count(*) as n from child";
    query(&mut connection, count, "columns n:20 / row 0 / done SELECT 1 / ready I")
}

fn limit_across_syncs(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    query(&mut connection, "begin", "done BEGIN / ready T")?;
    let mut batch = Draft::new();
    batch.parse("s", "select n from generate_series(1, $1) as n", &[23])?;
    batch.bind("p", "s", &[Some(b"5")])?;
    batch.execute("p", 2)?;
    let batch = batch.sync();
    let answer = run(&mut connection, &batch);
    expect(&connection, &answer, "parsed / bound / row 1 / row 2 / suspended / ready T")?;
    // Another query in between leaves the portal alone.
    query(&mut connection, "select 0 as z", "columns z:23 / row 0 / done SELECT 1 / ready T")?;
    let mut batch = Draft::new();
    batch.describe_portal("p")?;
    batch.execute("p", 0)?;
    batch.close(Target::Portal, "p")?;
    batch.close(Target::Statement, "s")?;
    let batch = batch.sync();
    let answer = run(&mut connection, &batch);
    expect(
        &connection,
        &answer,
        "columns n:23 / row 3 / row 4 / row 5 / done SELECT 3 / closed / closed / ready T",
    )?;
    query(&mut connection, "commit", "done COMMIT / ready I")
}

/// Without a BEGIN, the transaction ends at the Sync, and its portals with it.
fn gone_after_sync(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let mut batch = Draft::new();
    batch.parse("", "select n from generate_series(1, 5) as n", &[])?;
    batch.bind("p", "", &[])?;
    batch.execute("p", 2)?;
    let batch = batch.sync();
    let answer = run(&mut connection, &batch);
    expect(&connection, &answer, "parsed / bound / row 1 / row 2 / suspended / ready I")?;
    let mut batch = Draft::new();
    batch.execute("p", 0)?;
    let batch = batch.sync();
    let answer = run(&mut connection, &batch);
    expect(&connection, &answer, "error ERROR 34000 / ready I")
}
