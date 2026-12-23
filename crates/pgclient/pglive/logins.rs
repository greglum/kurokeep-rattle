//! Logging in, and being refused.

use crate::Scenario;
use crate::batch::whole;
use crate::server::{Server, Verdict, ensure, expect, prepare, query, still_works};
use crate::{raw, show};
use pgclient::{Connection, Event};
use pgwire::Status;

pub const SCENARIOS: &[Scenario] = &[
    (
        "login_good_password",
        "a session opens, and the server itself says that the method was `scram-sha-256`",
        good_password,
    ),
    ("login_wrong_password", "refused with 28P01, after the client's proof", wrong_password),
    ("login_unknown_user", "the same messages as for a wrong password", unknown_user),
    ("login_unknown_database", "the exchange succeeds, and then the server refuses", unknown_database),
    ("login_password_not_ascii", "a password with `é`", password_not_ascii),
    (
        "login_password_that_saslprep_changes",
        "refused as given, and accepted in its normalized form",
        password_that_saslprep_changes,
    ),
    ("login_iterations_within_limits", "a role with 20,000 iterations", iterations_within_limits),
    (
        "login_too_few_iterations",
        "a role with 4095 is refused by `scram`, before any proof is sent",
        too_few_iterations,
    ),
    ("login_no_user", "an empty name is refused before the exchange", no_user),
    ("login_with_a_warning", "a NoticeResponse during the start-up", with_a_warning),
];

pub const TRUST: &[Scenario] = &[
    ("refuses_trust", "a server that asks for nothing: no session", refuses_trust),
];
pub const MD5: &[Scenario] = &[
    ("refuses_md5", "a server that asks for an MD5 password: no session", refuses_md5),
];
pub const PASSWORD: &[Scenario] = &[
    ("refuses_password", "a server that asks for the password in clear: no session", refuses_password),
    (
        "password_message_is_understood",
        "the server accepts `pgwire`'s PasswordMessage, on a bare socket",
        raw::password_message,
    ),
];

fn good_password(server: &Server) -> Verdict {
    let (connection, answer) = server.login(&server.user, &server.database, &server.password);
    let came = show::events(&answer.events);
    let Some(mut connection) = connection else {
        return Err(format!("{} after [{came}]", show::end(answer.end)));
    };
    ensure(came.starts_with("auth / auth / auth / auth / set "), &format!("unexpected start: {came}"))?;
    let keys = answer.events.iter().filter(|it| matches!(it, Event::Key(_, _))).count();
    ensure(keys == 1, "not one BackendKeyData")?;
    ensure(matches!(answer.events.last(), Some(Event::Ready(Status::Idle))), "not ready in the end")?;
    ensure(came.contains("set client_encoding=UTF8"), "client_encoding isn't UTF8")?;
    // The server says itself which method it took.
    let expected = format!("columns system_user:25 / row scram-sha-256:{} / done SELECT 1 / ready I", server.user);
    query(&mut connection, "select system_user", &expected)
}

/// A login that fails after these messages, and in this way.
fn fails(server: &Server, user: &str, database: &str, password: &[u8], events: &str, end: &str) -> Verdict {
    let (connection, answer) = server.login(user, database, password);
    ensure(connection.is_none(), "there is a session")?;
    let (came, ended) = (show::events(&answer.events), show::end(answer.end));
    ensure(
        came == events && ended == end,
        &format!("expected [{events}] and {end}, got [{came}] and {ended}"),
    )
}

/// The server sends an ErrorResponse, and no AuthenticationSASLFinal with an `e=`.
const REFUSED: &str = "auth / auth / error FATAL 28P01";

fn wrong_password(server: &Server) -> Verdict {
    let mut wrong = server.password.clone();
    wrong.push(b'x');
    fails(server, &server.user, &server.database, &wrong, REFUSED, "login: turned away")
}

/// The server plays the exchange to its end, so that nobody learns which names there are.
fn unknown_user(server: &Server) -> Verdict {
    fails(server, "nobody_here", &server.database, &server.password, REFUSED, "login: turned away")
}

/// The login itself is good, and the error comes after the AuthenticationOk.
fn unknown_database(server: &Server) -> Verdict {
    let events = "auth / auth / auth / auth / error FATAL 3D000";
    fails(server, &server.user, "nothing_here", &server.password, events, "login: turned away")
}

/// A role with this password. The password goes in a parameter, and never in the text of a query.
fn make_role(connection: &mut Connection, name: &str, password: &[u8]) -> Verdict {
    let batch = whole("select set_config('pglive.password', $1, false) is null as x", &[25], &[Some(password)])?;
    let answer = connection.extended(&batch.bytes, &batch.requests);
    expect(connection, &answer, "parsed / bound / columns x:16 / row f / done SELECT 1 / ready I")?;
    prepare(connection, &format!("drop role if exists {name}"))?;
    prepare(
        connection,
        &format!(
            "do $$ begin execute format('create role {name} login password %L', \
             current_setting('pglive.password')); end $$"
        ),
    )
}

fn works(server: &Server, user: &str, password: &[u8]) -> Verdict {
    let (connection, answer) = server.login(user, &server.database, password);
    match connection {
        Some(mut connection) => still_works(&mut connection),
        None => Err(format!("{user}: {} after [{}]", show::end(answer.end), show::events(&answer.events))),
    }
}

/// `é` is one character, which SASLprep leaves alone.
fn password_not_ascii(server: &Server) -> Verdict {
    let mut password = server.password.clone();
    password.extend_from_slice("é".as_bytes());
    let mut connection = server.open()?;
    make_role(&mut connection, "pglive_accent", &password)?;
    works(server, "pglive_accent", &password)
}

/// SASLprep drops a soft hyphen, and `scram` doesn't apply SASLprep. So the password as it was given is refused, and
/// the normalized one works. The README of `scram` says so.
fn password_that_saslprep_changes(server: &Server) -> Verdict {
    let mut password = server.password.clone();
    password.extend_from_slice("\u{ad}z".as_bytes());
    let mut connection = server.open()?;
    make_role(&mut connection, "pglive_hyphen", &password)?;
    fails(server, "pglive_hyphen", &server.database, &password, REFUSED, "login: turned away")?;
    let mut normalized = server.password.clone();
    normalized.push(b'z');
    works(server, "pglive_hyphen", &normalized)
}

fn iterations_within_limits(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    prepare(&mut connection, "set scram_iterations = 20000")?;
    make_role(&mut connection, "pglive_slow", &server.password)?;
    works(server, "pglive_slow", &server.password)
}

/// A server may be set to fewer iterations than RFC 7677 asks for. `scram` refuses that.
fn too_few_iterations(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    prepare(&mut connection, "set scram_iterations = 4095")?;
    make_role(&mut connection, "pglive_fast", &server.password)?;
    let end = "login: scram, too few iterations";
    fails(server, "pglive_fast", &server.database, &server.password, "auth / auth", end)
}

/// Refused before the server asks for a password.
fn no_user(server: &Server) -> Verdict {
    fails(server, "", &server.database, &server.password, "error FATAL 28000", "login: turned away")
}

/// A NoticeResponse during the start-up: the server warns that a database was made with another collation version.
fn with_a_warning(server: &Server) -> Verdict {
    let mut connection = server.open()?;
    prepare(&mut connection, "drop database if exists pglive_old")?;
    prepare(&mut connection, "create database pglive_old")?;
    prepare(&mut connection, "update pg_database set datcollversion = '0' where datname = 'pglive_old'")?;
    let (opened, answer) = server.login(&server.user, "pglive_old", &server.password);
    let came = show::events(&answer.events);
    ensure(came.contains("notice WARNING 01000 "), &format!("no warning: {came}"))?;
    match opened {
        Some(mut opened) => still_works(&mut opened),
        None => Err(format!("{} after [{came}]", show::end(answer.end))),
    }
}

fn refuses_trust(server: &Server) -> Verdict {
    let end = "login: refused AuthenticationOk";
    fails(server, &server.user, &server.database, &server.password, "auth", end)
}

fn refuses_md5(server: &Server) -> Verdict {
    let end = "login: refused AuthenticationMD5Password";
    fails(server, &server.user, &server.database, &server.password, "auth", end)
}

fn refuses_password(server: &Server) -> Verdict {
    let end = "login: refused AuthenticationCleartextPassword";
    fails(server, &server.user, &server.database, &server.password, "auth", end)
}
