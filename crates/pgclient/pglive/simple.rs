//! Simple queries.

use crate::Scenario;
use crate::faults::is_poisoned;
use crate::server::{Server, Verdict, ensure, expect, expect_end, prepare, query, still_works};
use pgclient::Event;

pub const SCENARIOS: &[Scenario] = &[
    ("simple_rows", "names, types, values and NULL", rows),
    ("simple_no_rows", "a RowDescription and no row", no_rows),
    ("simple_no_columns", "a row with no values", no_columns),
    ("simple_column_details", "table, attribute, type, size and modifier of a column", column_details),
    ("simple_empty_text", "EmptyQueryResponse", empty_text),
    ("simple_several_statements", "several results before one ReadyForQuery", several),
    ("simple_error_then_ready", "a syntax error, and the session goes on", error_then_ready),
    ("simple_error_after_rows", "an error in the middle of the rows", error_after_rows),
    ("simple_error_among_statements", "the statements after the error aren't run", error_among),
    ("simple_notice", "a notice and a warning within an answer", notice),
    ("simple_set_reports_parameter", "a ParameterStatus within an answer", set_reports),
    (
        "simple_bytea_is_hex",
        "the StartupMessage's `bytea_output=hex` wins over a server that is set to `escape`",
        bytea_is_hex,
    ),
    ("simple_copy_is_refused", "COPY ends the connection", copy_is_refused),
];

fn rows(server: &Server) -> Verdict {
    query(
        &mut server.open()?,
        "select n, 'v' || n as v, nullif(n, 2) as z from generate_series(1, 3) as n",
        "columns n:23 v:25 z:23 / row 1|v1|1 / row 2|v2|NULL / row 3|v3|3 / done SELECT 3 / ready I",
    )
}

fn no_rows(server: &Server) -> Verdict {
    query(&mut server.open()?, "select 1 as a where false", "columns a:23 / done SELECT 0 / ready I")
}

/// A RowDescription with no columns, and a DataRow with no values.
fn no_columns(server: &Server) -> Verdict {
    query(&mut server.open()?, "select", "columns / row  / done SELECT 1 / ready I")
}

/// The table, the attribute, the type, its size and its modifier. The size -1 is 65535, and the modifier -1 is
/// 4294967295. That of varchar(10) is 14, and that of numeric(8,2) is 8 * 65536 + 2 + 4.
fn column_details(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    prepare(&mut connection, "create temp table details (i int, v varchar(10), n numeric(8, 2))")?;
    let answer = connection.query(b"select v, n, i, 1::int8 as c, 'details'::regclass::oid as t from details");
    expect(&connection, &answer, "columns v:1043 n:1700 i:23 c:20 t:26 / done SELECT 0 / ready I")?;
    let Some(Event::Columns(columns)) = answer.events.first() else { return Err(String::from("no columns")) };
    ensure(columns.len() == 5 && columns.iter().all(|it| it.format == 0), "not five columns in the text format")?;
    let of = |i: usize| (columns[i].attribute, columns[i].type_id, columns[i].type_size, columns[i].type_modifier);
    ensure(of(0) == (2, 1043, 65535, 14), "varchar(10) differs")?;
    ensure(of(1) == (3, 1700, 65535, 524294), "numeric(8, 2) differs")?;
    ensure(of(2) == (1, 23, 4, 4294967295), "integer differs")?;
    ensure(of(3) == (0, 20, 8, 4294967295) && columns[3].table == 0, "a computed column differs")?;
    let expected = columns[0].table;
    let answer = connection.query(b"select 'details'::regclass::oid as t");
    expect(&connection, &answer, &format!("columns t:26 / row {expected} / done SELECT 1 / ready I"))
}

fn empty_text(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    query(&mut connection, "", "empty / ready I")?;
    query(&mut connection, " ; -- nothing", "empty / ready I")?;
    still_works(&mut connection)
}

fn several(server: &Server) -> Verdict {
    query(
        &mut server.open()?,
        "select 1 as a; create temp table several (x int); insert into several values (1), (2);; select 2 as b",
        "columns a:23 / row 1 / done SELECT 1 / done CREATE TABLE / done INSERT 0 2 / columns b:23 / row 2 \
         / done SELECT 1 / ready I",
    )
}

fn error_then_ready(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    query(&mut connection, "select 1/0", "error ERROR 22012 / ready I")?;
    query(&mut connection, "selekt", "error ERROR 42601 / ready I")?;
    still_works(&mut connection)
}

fn error_after_rows(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    query(
        &mut connection,
        "select 6 / (3 - n) as q from generate_series(1, 5) as n",
        "columns q:23 / row 3 / row 6 / error ERROR 22012 / ready I",
    )?;
    still_works(&mut connection)
}

/// The statements after the error aren't run.
fn error_among(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    query(
        &mut connection,
        "select 1 as a; select 1/0; select 2 as b",
        "columns a:23 / row 1 / done SELECT 1 / error ERROR 22012 / ready I",
    )?;
    still_works(&mut connection)
}

fn notice(server: &Server) -> Verdict {
    query(
        &mut server.open()?,
        "do $$ begin raise notice 'hello'; raise warning 'careful'; end $$",
        "notice NOTICE 00000 hello / notice WARNING 01000 careful / done DO / ready I",
    )
}

fn set_reports(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    query(
        &mut connection,
        "set application_name = 'renamed'",
        "done SET / set application_name=renamed / ready I",
    )?;
    still_works(&mut connection)
}

/// The server's own setting is `escape`, which `run.sh` sees to. The StartupMessage asks for `hex`.
fn bytea_is_hex(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    query(
        &mut connection,
        "select setting, source from pg_settings where name = 'bytea_output'",
        "columns setting:25 source:25 / row hex|client / done SELECT 1 / ready I",
    )?;
    let answer = connection.query(b"select decode('00ff5c41', 'hex') as b, ''::bytea as e");
    expect_end(
        &connection,
        &answer,
        "columns b:17 e:17 / row \\x00ff5c41|\\x / done SELECT 1 / ready I",
        "finished",
    )?;
    let Some(Event::Row(values)) = answer.events.get(1) else { return Err(String::from("no row")) };
    let read = |i: usize| values[i].as_ref().and_then(|text| pgwire::bytea(text));
    ensure(read(0) == Some(vec![0, 255, 92, 65]) && read(1) == Some(Vec::new()), "bytea reads something else")
}

/// `pgwire` has no COPY, so the CopyOutResponse ends the connection.
fn copy_is_refused(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let answer = connection.query(b"copy (select 1) to stdout");
    expect_end(&connection, &answer, "", "undecodable: unsupported type H")?;
    is_poisoned(&mut connection)
}
