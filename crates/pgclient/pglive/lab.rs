//! What `tools/pglive/run.sh` prepared for the server with TLS: certificates, and somebody in the middle for each way to be
//! there.

use crate::server::{Server, Verdict, ensure, prepare};
use crate::show;
use handshake::ChainFault;
use pgclient::{
    AcceptAnyCertificateForTests, CancelKey, ChannelBinding, Connection, Event, Judge, OpenFault, PinnedLeaf, Security,
    Shown, Tls, TlsStart,
};
use std::time::{Duration, Instant};

/// Read once, when the program starts.
#[derive(Clone, Default)]
pub struct Lab {
    /// The SHA-256 of each certificate.
    pins: Vec<(String, [u8; 32])>,
    /// The address of each middle.
    places: Vec<(String, String)>,
}

/// Whom a scenario trusts.
#[derive(Clone, Copy)]
pub enum Trust {
    Pinned(PinnedLeaf),
    Anybody,
}

/// A judge that isn't one of `pgclient`'s own, as a caller would write it.
impl Judge for Trust {
    fn judge(&self, shown: &Shown<'_>) -> Result<(), ChainFault> {
        match self {
            Trust::Pinned(it) => return it.judge(shown),
            Trust::Anybody => return AcceptAnyCertificateForTests.judge(shown),
        }
    }
}

/// How a scenario uses TLS.
#[derive(Clone, Copy)]
pub struct Seal {
    pub trust: Trust,
    pub binding: ChannelBinding,
    pub start: TlsStart,
}

fn unhex(text: &str) -> Option<[u8; 32]> {
    let mut out = [0u8; 32];
    if text.len() != 64 {
        return None;
    }
    for (i, byte) in out.iter_mut().enumerate() {
        *byte = u8::from_str_radix(&text[2 * i..2 * i + 2], 16).ok()?;
    }
    Some(out)
}

impl Lab {
    /// From the files `pins` and `ports`, which have a name and a value in each line.
    pub fn read(folder: &str) -> Option<Lab> {
        let mut lab = Lab::default();
        for line in std::fs::read_to_string(format!("{folder}/pins")).ok()?.lines() {
            let (name, digest) = line.split_once(' ')?;
            lab.pins.push((String::from(name), unhex(digest)?));
        }
        for line in std::fs::read_to_string(format!("{folder}/ports")).ok()?.lines() {
            let (name, port) = line.split_once(' ')?;
            lab.places.push((String::from(name), format!("127.0.0.1:{port}")));
        }
        Some(lab)
    }

    pub fn pin(&self, certificate: &str) -> Result<Trust, String> {
        for (name, digest) in &self.pins {
            if name == certificate {
                return Ok(Trust::Pinned(PinnedLeaf { sha256: *digest }));
            }
        }
        Err(format!("no certificate {certificate}"))
    }
}

/// With this certificate alone, and bound to it.
pub fn pinned(server: &Server, certificate: &str) -> Result<Seal, String> {
    let trust = server.lab.pin(certificate)?;
    Ok(Seal { trust, binding: ChannelBinding::RequireBound, start: TlsStart::AskFirst })
}

/// What came of `pgclient::open`.
pub type Opened = (Vec<Event>, Result<Connection, OpenFault>);

impl Server {
    /// The same server through somebody in the middle.
    pub fn through(&self, middle: &str) -> Result<Server, String> {
        for (name, address) in &self.lab.places {
            if name == middle {
                let mut server = self.clone();
                server.address = address.clone();
                return Ok(server);
            }
        }
        Err(format!("nobody is called {middle}"))
    }

    pub fn open_as(&self, seal: &Seal, user: &str, timeout: Duration) -> Opened {
        self.open_with(&security(seal), user, &self.database, &self.password, timeout)
    }

    pub fn open_with(
        &self,
        security: &Security<'_, Trust>,
        user: &str,
        database: &str,
        password: &[u8],
        timeout: Duration,
    ) -> Opened {
        pgclient::open(
            &self.address,
            user.as_bytes(),
            database.as_bytes(),
            b"pglive",
            password,
            security,
            timeout,
        )
    }

    pub fn cancel(&self, key: &CancelKey, timeout: Duration) -> Result<(), OpenFault> {
        match &self.seal {
            Some(seal) => return pgclient::cancel(key, &security(seal), timeout),
            None => return pgclient::cancel(key, &Security::<Trust>::InTheClear, timeout),
        }
    }

    /// A session without TLS, to change the server's settings.
    pub fn in_the_clear(&self) -> Result<Connection, String> {
        let mut server = self.clone();
        server.seal = None;
        server.open()
    }
}

pub fn security(seal: &Seal) -> Security<'_, Trust> {
    let name = handshake::Server::Name(b"pglive");
    Security::WithTls(Tls { server: name, judge: &seal.trust, binding: seal.binding, start: seal.start })
}

/// The session, or why there is none.
pub fn session(opened: Opened) -> Result<Connection, String> {
    let (events, came) = opened;
    match came {
        Ok(connection) => return Ok(connection),
        Err(fault) => return Err(format!("no session: {} after [{}]", show::fault(fault), show::events(&events))),
    }
}

/// There is no session, and the reason is this one, after these messages.
pub fn refused(opened: Opened, events: &str, fault: &str) -> Verdict {
    let (came, why) = opened;
    let ended = match why {
        Ok(_) => String::from("a session"),
        Err(why) => show::fault(why),
    };
    let came = show::events(&came);
    ensure(came == events && ended == fault, &format!("expected [{events}] and {fault}, got [{came}] and {ended}"))
}

/// Sets these settings of the server, and waits until new sessions have them. A new session has what the postmaster has.
pub fn configure(server: &Server, settings: &[(&str, &str)]) -> Verdict {
    let mut admin = server.in_the_clear()?;
    for (name, value) in settings {
        prepare(&mut admin, &format!("alter system set {name} = '{value}'"))?;
    }
    prepare(&mut admin, "select pg_reload_conf()")?;
    let start = Instant::now();
    loop {
        let mut other = server.in_the_clear()?;
        let mut is_there = true;
        for (name, value) in settings {
            let answer = other.query(format!("show {name}").as_bytes());
            let shown = show::events(&answer.events);
            is_there = is_there && shown.contains(&format!("/ row {value} /"));
        }
        if is_there {
            return Ok(());
        }
        ensure(start.elapsed() < Duration::from_secs(10), "the settings don't change")?;
        std::thread::sleep(Duration::from_millis(20));
    }
}

/// The certificate that every scenario begins with, and leaves.
pub const USUAL: &str = "rsa_sha256";

pub fn show_certificate(server: &Server, name: &str) -> Verdict {
    let certificate = format!("/certificates/{name}.crt");
    configure(server, &[("ssl_cert_file", &certificate), ("ssl_key_file", &format!("/certificates/{name}.key"))])
}

/// Runs a scenario while the server shows this certificate, and then sets the usual one again.
pub fn with_certificate(server: &Server, name: &str, run: impl FnOnce() -> Verdict) -> Verdict {
    show_certificate(server, name)?;
    let came = run();
    show_certificate(server, USUAL)?;
    came
}
