//! How a scenario reaches the server, and how it says what it expects.

use crate::lab::{Lab, Seal};
use crate::show;
use pgclient::{Answer, Connection, End, OpenFault};
use std::time::Duration;

/// Nothing, or why the scenario failed.
pub type Verdict = Result<(), String>;

pub const TIMEOUT: Duration = Duration::from_secs(20);
/// For a query over TLS, once the session is open.
const LONG: Duration = Duration::from_secs(90);
/// How long nothing may come before a session counts as quiet.
pub const QUIET: Duration = Duration::from_millis(400);

#[derive(Clone)]
pub struct Server {
    pub address: String,
    pub user: String,
    pub database: String,
    pub password: Vec<u8>,
    /// TLS for `login` and `open`, or none.
    pub seal: Option<Seal>,
    pub lab: Lab,
}

impl Server {
    pub fn login(&self, user: &str, database: &str, password: &[u8]) -> (Option<Connection>, Answer) {
        let (mut connection, answer) = match &self.seal {
            Some(seal) => self.login_sealed(seal, user, database, password),
            None => pgclient::login(&self.address, user.as_bytes(), database.as_bytes(), b"pglive", password, TIMEOUT),
        };
        if let Some(it) = &mut connection {
            it.keep_trace();
        }
        (connection, answer)
    }

    /// The same as `pgclient::login`, over TLS.
    fn login_sealed(&self, seal: &Seal, user: &str, database: &str, password: &[u8]) -> (Option<Connection>, Answer) {
        let (events, opened) = self.open_with(&crate::lab::security(seal), user, database, password, TIMEOUT);
        match opened {
            Ok(mut connection) => {
                // The largest messages take their time over TLS.
                let _ = connection.set_timeout(LONG);
                return (Some(connection), Answer { events, end: End::ReadyAgain });
            }
            Err(OpenFault::Plain(failure)) => return (None, Answer { events, end: End::Broke(failure) }),
            Err(fault) => {
                // Without TLS there is no such reason, so no scenario that comes here expects this end.
                println!("NOTE {}", show::fault(fault));
                return (None, Answer { events, end: End::Over });
            }
        }
    }

    pub fn open(&self) -> Result<Connection, String> {
        let (connection, answer) = self.login(&self.user, &self.database, &self.password);
        connection.ok_or_else(|| {
            format!("no session: {} after {}", show::end(answer.end), show::events(&answer.events))
        })
    }
}

/// The answer is these messages in this order, and ends this way.
pub fn expect_end(connection: &Connection, answer: &Answer, events: &str, end: &str) -> Verdict {
    let (came, ended) = (show::events(&answer.events), show::end(answer.end));
    if came == events && ended == end {
        return Ok(());
    }
    Err(format!(
        "expected [{events}] and {end}, got [{came}] and {ended}. Trace:{}",
        show::trace(connection)
    ))
}

pub fn expect(connection: &Connection, answer: &Answer, events: &str) -> Verdict {
    expect_end(connection, answer, events, "finished")
}

/// Runs a simple query, and expects these messages.
pub fn query(connection: &mut Connection, text: &str, events: &str) -> Verdict {
    let answer = connection.query(text.as_bytes());
    expect(connection, &answer, events).map_err(|why| format!("{text}: {why}"))
}

/// Runs what a scenario needs first, whatever notices it gives.
pub fn prepare(connection: &mut Connection, text: &str) -> Verdict {
    let answer = connection.query(text.as_bytes());
    let came = show::events(&answer.events);
    if answer.end == End::ReadyAgain && !came.contains("error ") {
        return Ok(());
    }
    Err(format!("{text}: got [{came}] and {}", show::end(answer.end)))
}

/// The session still works.
pub fn still_works(connection: &mut Connection) -> Verdict {
    query(connection, "select 7 as seven", "columns seven:23 / row 7 / done SELECT 1 / ready I")
}

pub fn ensure(is_so: bool, why: &str) -> Verdict {
    if is_so { Ok(()) } else { Err(String::from(why)) }
}
