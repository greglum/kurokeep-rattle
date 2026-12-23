//! Extended queries: parameters, values, descriptions, portals.

use crate::Scenario;
use crate::batch::{Draft, whole};
use crate::server::{Server, Verdict, ensure, expect, still_works};
use crate::show;
use pgclient::{Answer, Batch, Connection, Event};
use pgwire::{Format, Target};

pub const SCENARIOS: &[Scenario] = &[
    (
        "extended_values",
        "int8, int4, bool, bytea and text go there and back, with extreme values and all 256 bytes",
        values,
    ),
    ("extended_nulls", "NULL as a parameter and as a value, for each of these types", nulls),
    ("extended_binary_format", "the binary format, for some parameters and all results", binary_format),
    ("extended_no_parameters", "a Bind with no values", no_parameters),
    ("extended_1000_parameters", "the server counts them and adds them up", |server| many(server, 1000)),
    ("extended_40000_parameters", "a count that is negative in a signed 16-bit number", |server| many(server, 40000)),
    ("extended_65535_parameters", "the most that the protocol can count", |server| many(server, 65535)),
    ("extended_65536_parameters_not_sent", "`pgwire` refuses to write one more. No server is involved", too_many),
    ("extended_describe_statement", "the parameter types that the server found, and NoData", describe_statement),
    ("extended_describe_portal", "the columns of a portal, and NoData", describe_portal),
    ("extended_empty_text", "EmptyQueryResponse in a batch", empty_text),
    (
        "extended_error_skips_to_sync",
        "errors at Bind and at Execute: nothing more until the Sync's ReadyForQuery",
        error_skips,
    ),
    ("extended_two_commands_refused", "an error at Parse", two_commands),
    (
        "extended_named_statement_reused",
        "a statement outlives its Sync until it is closed. To close what isn't there is no error",
        reused,
    ),
    ("extended_flush", "Flush has no answer of its own", flush),
    ("portal_limit_in_one_batch", "PortalSuspended, and the same portal goes on", limit_in_one_batch),
    (
        "describe_a_statement_and_run_another",
        "what a server says about a statement is about no row that follows",
        describe_one_run_another,
    ),
    (
        "describe_a_portal_and_run_two",
        "the first stops at its limit, and the second has other columns",
        describe_one_run_two,
    ),
    ("portal_limit_met_exactly", "a limit that is just the number of rows suspends too", limit_met_exactly),
];

const TYPED: &str = "select $1 as i8, $2 as i4, $3 as b, $4 as raw, $5 as t";
/// bigint, integer, boolean, bytea and text.
const TYPES: [u32; 5] = [20, 23, 16, 17, 25];

pub fn run(connection: &mut Connection, batch: &Batch) -> Answer {
    connection.extended(batch)
}

fn only_row(answer: &Answer) -> Result<&Vec<Option<Vec<u8>>>, String> {
    for event in &answer.events {
        if let Event::Row(values) = event {
            return Ok(values);
        }
    }
    Err(String::from("no row"))
}

/// The `\x` format, which the server also reads.
fn hex(bytes: &[u8]) -> Vec<u8> {
    let mut out = b"\\x".to_vec();
    for byte in bytes {
        out.extend_from_slice(format!("{byte:02x}").as_bytes());
    }
    out
}

/// Sends the values, and reads them back with the functions of `pgwire`.
fn there_and_back(server: &Server, i8: i64, i4: i32, b: bool, raw: &[u8], t: &str) -> Verdict {
    let mut connection = server.open()?;
    let (first, second) = (i8.to_string(), i4.to_string());
    let third: &[u8] = if b { b"t" } else { b"f" };
    let fourth = hex(raw);
    let params =
        [Some(first.as_bytes()), Some(second.as_bytes()), Some(third), Some(&fourth[..]), Some(t.as_bytes())];
    let answer = run(&mut connection, &whole(TYPED, &TYPES, &params)?);
    let row = only_row(&answer)?;
    let [Some(one), Some(two), Some(three), Some(four), Some(five)] = &row[..] else {
        return Err(format!("not five values: {}", show::row(row)));
    };
    ensure(pgwire::int8(one) == Some(i8), "int8 differs")?;
    ensure(pgwire::int4(two) == Some(i4), "int4 differs")?;
    ensure(pgwire::boolean(three) == Some(b), "boolean differs")?;
    ensure(pgwire::bytea(four) == Some(raw.to_vec()), "bytea differs")?;
    ensure(five == t.as_bytes(), "text differs")?;
    // The row was just looked at. The rest is as for every query.
    let events = format!(
        "parsed / bound / columns i8:20 i4:23 b:16 raw:17 t:25 / {} / done SELECT 1 / ready I",
        show::row(row)
    );
    expect(&connection, &answer, &events)?;
    still_works(&mut connection)
}

fn values(server: &Server) -> Verdict {
    let every_byte: Vec<u8> = (0..=255).collect();
    let text = "it's \"q\" \\ $1 é 猫\n; drop table x; --";
    there_and_back(server, i64::MIN, i32::MIN, true, &every_byte, text)?;
    there_and_back(server, i64::MAX, i32::MAX, false, b"", "")?;
    there_and_back(server, 0, -1, true, &[0x80, 0xff, 0x7f], "\\x41")
}

fn nulls(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let answer = run(&mut connection, &whole(TYPED, &TYPES, &[None; 5])?);
    expect(
        &connection,
        &answer,
        "parsed / bound / columns i8:20 i4:23 b:16 raw:17 t:25 / row NULL|NULL|NULL|NULL|NULL / done SELECT 1 \
         / ready I",
    )
}

/// One format for each parameter, and one for all results. Raw bytes go both ways.
fn binary_format(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let raw: Vec<u8> = (0..=255).rev().collect();
    let number = (-2i64).to_be_bytes();
    let mut batch = Draft::new();
    batch.parse("", "select $1 as raw, $2 as n, $3 as t", &[17, 20, 25])?;
    let formats = [Format::Binary, Format::Binary, Format::Text];
    batch.bind_as("", "", &formats, &[Some(&raw), Some(&number), Some(b"x")], &[Format::Binary])?;
    batch.describe_portal("")?;
    batch.execute("", 0)?;
    let batch = batch.sync();
    let answer = run(&mut connection, &batch);
    let row = only_row(&answer)?;
    ensure(row[0].as_deref() == Some(&raw[..]), "bytea differs")?;
    ensure(row[1].as_deref() == Some(&number[..]), "int8 differs")?;
    expect(
        &connection,
        &answer,
        "parsed / bound / columns raw:17:binary n:20:binary t:25:binary / row <256 bytes>\
         |<ff><ff><ff><ff><ff><ff><ff><fe>|x / done SELECT 1 / ready I",
    )
}

fn no_parameters(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let answer = run(&mut connection, &whole("select 5 as five", &[], &[])?);
    expect(&connection, &answer, "parsed / bound / columns five:23 / row 5 / done SELECT 1 / ready I")
}

/// The server counts the parameters and adds them up: 1, 2, 3 and so on.
fn many(server: &Server, count: usize) -> Verdict {
    let mut text = String::from("select count(v) as n, sum(v) as total from unnest(array[$1");
    for i in 2..=count {
        text.push_str(&format!(",${i}"));
    }
    text.push_str("]) as v");
    let numbers: Vec<String> = (1..=count).map(|i| i.to_string()).collect();
    let params: Vec<Option<&[u8]>> = numbers.iter().map(|it| Some(it.as_bytes())).collect();

    let mut batch = Draft::new();
    batch.parse("", &text, &vec![23; count])?;
    batch.describe_statement("")?;
    batch.bind("", "", &params)?;
    batch.execute("", 0)?;
    let batch = batch.sync();
    let mut connection = server.open()?;
    let answer = run(&mut connection, &batch);
    let total = count * (count + 1) / 2;
    expect(
        &connection,
        &answer,
        &format!(
            "parsed / takes {count} of 23 same true / columns n:20 total:20 / bound / row {count}|{total} \
             / done SELECT 1 / ready I"
        ),
    )?;
    still_works(&mut connection)
}

/// One more can't be counted in 16 bits, so `bind` refuses it before anything is sent.
fn too_many(_server: &Server) -> Verdict {
    let mut batch = Draft::new();
    let refused = batch.bind("", "", &vec![None; 65536]);
    ensure(refused == Err(String::from("not written: too many")), "it was written")
}

fn describe_statement(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let mut batch = Draft::new();
    // The server finds the types itself.
    batch.parse("q", "select $1::int8 + 1 as a, $2::bytea as b", &[])?;
    batch.describe_statement("q")?;
    batch.parse("i", "create temp table described (x int)", &[])?;
    batch.describe_statement("i")?;
    let batch = batch.sync();
    let answer = run(&mut connection, &batch);
    expect(
        &connection,
        &answer,
        "parsed / takes 20 17 / columns a:20 b:17 / parsed / takes / no columns / ready I",
    )
}

fn describe_portal(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let mut batch = Draft::new();
    batch.parse("", "select $1::text as a", &[])?;
    batch.bind("p", "", &[Some(b"x")])?;
    batch.describe_portal("p")?;
    batch.execute("p", 0)?;
    batch.parse("", "create temp table described (x int)", &[])?;
    batch.bind("", "", &[])?;
    batch.describe_portal("")?;
    batch.execute("", 0)?;
    let batch = batch.sync();
    let answer = run(&mut connection, &batch);
    expect(
        &connection,
        &answer,
        "parsed / bound / columns a:25 / row x / done SELECT 1 / parsed / bound / no columns / done CREATE TABLE \
         / ready I",
    )
}

fn empty_text(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let mut batch = Draft::new();
    batch.parse("", "", &[])?;
    batch.describe_statement("")?;
    batch.bind("", "", &[])?;
    batch.describe_portal("")?;
    batch.execute("", 0)?;
    let batch = batch.sync();
    let answer = run(&mut connection, &batch);
    expect(&connection, &answer, "parsed / takes / no columns / bound / no columns / empty / ready I")?;
    still_works(&mut connection)
}

/// The server answers nothing between the error and the Sync.
fn error_skips(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let answer = run(&mut connection, &whole("select $1 as n", &[23], &[Some(b"abc")])?);
    expect(&connection, &answer, "parsed / error ERROR 22P02 / ready I")?;
    // The server plans with the value, so it divides while it answers the Bind.
    let answer = run(&mut connection, &whole("select 1 / $1 as n", &[23], &[Some(b"0")])?);
    expect(&connection, &answer, "parsed / error ERROR 22012 / ready I")?;
    // Here it divides in the middle of the rows, while it answers the Execute.
    let text = "select 6 / ($1 - n) as q from generate_series(1, 5) as n";
    let answer = run(&mut connection, &whole(text, &[23], &[Some(b"3")])?);
    expect(&connection, &answer, "parsed / bound / columns q:23 / row 3 / row 6 / error ERROR 22012 / ready I")?;
    still_works(&mut connection)
}

fn two_commands(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let answer = run(&mut connection, &whole("select 1; select 2", &[], &[])?);
    expect(&connection, &answer, "error ERROR 42601 / ready I")
}

/// A named statement outlives its Sync, until it is closed.
fn reused(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let mut batch = Draft::new();
    batch.parse("twice", "select 2 * $1 as n", &[23])?;
    let batch = batch.sync();
    let answer = run(&mut connection, &batch);
    expect(&connection, &answer, "parsed / ready I")?;
    for (given, doubled) in [("4", "8"), ("5", "10")] {
        let mut batch = Draft::new();
        batch.bind("", "twice", &[Some(given.as_bytes())])?;
        batch.execute("", 0)?;
        let batch = batch.sync();
        let answer = run(&mut connection, &batch);
        expect(&connection, &answer, &format!("bound / row {doubled} / done SELECT 1 / ready I"))?;
    }
    let mut batch = Draft::new();
    batch.close(Target::Statement, "twice")?;
    batch.close(Target::Portal, "never_there")?;
    batch.bind("", "twice", &[Some(b"6")])?;
    let batch = batch.sync();
    let answer = run(&mut connection, &batch);
    expect(&connection, &answer, "closed / closed / error ERROR 26000 / ready I")
}

fn flush(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let mut batch = Draft::new();
    batch.parse("", "select 3 as n", &[])?;
    batch.flush();
    batch.bind("", "", &[])?;
    batch.flush();
    batch.execute("", 0)?;
    let batch = batch.sync();
    let answer = run(&mut connection, &batch);
    expect(&connection, &answer, "parsed / bound / row 3 / done SELECT 1 / ready I")
}

/// The same portal is executed again and again, before one Sync.
fn portions(server: &Server, rows: u32, executes: usize) -> Result<(Connection, Answer), String> {
    let mut connection = server.open()?;
    let mut batch = Draft::new();
    batch.parse("", &format!("select n from generate_series(1, {rows}) as n"), &[])?;
    batch.bind("", "", &[])?;
    for _ in 0..executes {
        batch.execute("", 2)?;
    }
    let batch = batch.sync();
    let answer = run(&mut connection, &batch);
    Ok((connection, answer))
}

fn limit_in_one_batch(server: &Server) -> Verdict {
    let (connection, answer) = portions(server, 5, 3)?;
    expect(
        &connection,
        &answer,
        "parsed / bound / row 1 / row 2 / suspended / row 3 / row 4 / suspended / row 5 / done SELECT 1 / ready I",
    )
}

/// The server can't tell that there are no more rows, so a last Execute finds none.
fn limit_met_exactly(server: &Server) -> Verdict {
    let (connection, answer) = portions(server, 2, 2)?;
    expect(&connection, &answer, "parsed / bound / row 1 / row 2 / suspended / done SELECT 0 / ready I")
}

/// Two columns are described, and then a query with one column runs in the same batch.
fn describe_one_run_another(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    let mut batch = Draft::new();
    batch.parse("s", "select 1 as a, 2 as b", &[])?;
    batch.describe_statement("s")?;
    batch.parse("", "select 3 as c", &[])?;
    batch.bind("", "", &[])?;
    batch.execute("", 0)?;
    let answer = run(&mut connection, &batch.sync());
    expect(
        &connection,
        &answer,
        "parsed / takes / columns a:23 b:23 / parsed / bound / row 3 / done SELECT 1 / ready I",
    )?;
    still_works(&mut connection)
}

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
