//! How TLS begins: the answers to an SSLRequest, certificates that aren't wanted, and servers that want TLS or don't.

use crate::Scenario;
use crate::lab::{Seal, Trust, configure, pinned, refused, session, show_certificate, with_certificate};
use crate::server::{Server, TIMEOUT, Verdict, ensure, prepare, query, still_works};
use crate::show;
use pgclient::{ChannelBinding, TlsStart};
use std::time::{Duration, Instant};

pub const SCENARIOS: &[Scenario] = &[
    ("tls_session", "the server says that the session has TLS 1.3, and it is bound", sealed_session),
    ("tls_at_once", "TLS without an SSLRequest: PostgreSQL 17 and later take it, and 16 closes", at_once),
    ("tls_at_once_needs_the_protocol", "a server that doesn't choose `postgresql` is refused", at_once_without_protocol),
    ("tls_without_a_protocol", "after an SSLRequest it may say nothing about it, as 16 does", without_protocol),
    ("tls_through_a_relay", "a relay that changes nothing, as a baseline for the next ones", |it| {
        let mut connection = session(it.through("passes")?.open_as(&pinned(it, "rsa_sha256")?, &it.user, TIMEOUT))?;
        still_works(&mut connection)
    }),
    ("answer_no", "`N`: no session", |it| answered(it, "says_no", "the server has no TLS")),
    ("answer_no_with_more", "`N` and a message", |it| answered(it, "says_no_with_more", "the server has no TLS")),
    ("answer_error", "an ErrorResponse in place of the letter. What it says isn't given on", |it| {
        answered(it, "says_error", "answered with E")
    }),
    ("answer_garbage", "another protocol", |it| answered(it, "says_garbage", "answered with H")),
    ("answer_nothing", "the server closes", |it| answered(it, "says_nothing", "connection closed")),
    ("answer_with_more", "`S` and a message in the clear with it (CVE-2021-23222): no session", |it| {
        answered(it, "with_more", "talks in the clear")
    }),
    ("answer_and_more_later", "`S`, and a message in the clear when TLS has begun: TLS refuses it", |it| {
        answered(it, "more_later", "TLS: this side, alert 10")
    }),
    ("answer_never_comes", "the deadline is for the answer too", |it| late(it, "is_silent")),
    ("handshake_never_comes", "and for the handshake", |it| late(it, "is_silent_after_s")),
    ("handshake_drips", "a byte now and then doesn't keep the handshake going", |it| late(it, "drips")),
    ("pin_is_wrong", "another certificate than the pinned one: no login begins", wrong_pin),
    ("certificate_changes", "the old pin is refused after the change, and the new one works", changes),
    ("certificate_cannot_be_read", "accepted by the judge, but of version 1, which x509 refuses", |it| {
        with_certificate(it, "version1", || {
            refused(it.open_as(&anybody(), &it.user, TIMEOUT), "", "the certificate can't be read")
        })
    }),
    ("server_wants_tls", "`hostssl` only: 28000 in the clear, and a session with TLS", wants_tls),
    ("server_wants_no_tls", "`hostnossl` only: 28000 with TLS, and a session in the clear", wants_no_tls),
    ("tls_and_a_password_in_clear", "the server asks for the password in clear, and doesn't get it over TLS either", |it| {
        other_method(it, "pglive_clear", "login: refused AuthenticationCleartextPassword")
    }),
    ("tls_and_md5", "the server asks for an MD5 password: no session", |it| {
        other_method(it, "pglive_md5", "login: refused AuthenticationMD5Password")
    }),
    ("tls_and_trust", "the server asks for nothing: no session", |it| {
        other_method(it, "pglive_trust", "login: refused AuthenticationOk")
    }),
    ("client_certificate_is_not_needed", "with `ssl_ca_file` the server asks for one. It gets an empty answer, and goes on", |it| {
        asked_for_one(it, |seal| still_works(&mut session(it.open_as(seal, &it.user, TIMEOUT))?))
    }),
    ("client_certificate_is_demanded", "`clientcert=verify-ca` for this role: 28000, and no password is asked for", |it| {
        role(it, "pglive_certificate", "scram-sha-256")?;
        asked_for_one(it, |seal| {
            refused(it.open_as(seal, "pglive_certificate", TIMEOUT), "error FATAL 28000", "login: turned away")
        })
    }),
];

/// For a server that has no TLS.
pub const WITHOUT: &[Scenario] = &[
    ("tls_wanted_and_not_there", "PostgreSQL itself answers `N`: no session, and nothing more is said", |it| {
        refused(it.open_as(&anybody(), &it.user, TIMEOUT), "", "the server has no TLS")
    }),
];

/// Accepts every certificate, and isn't bound.
fn anybody() -> Seal {
    Seal { trust: Trust::Anybody, binding: ChannelBinding::NeverBound, start: TlsStart::AskFirst }
}

fn sealed_session(server: &Server) -> Verdict {
    let mut connection = session(server.open_as(&pinned(server, "rsa_sha256")?, &server.user, TIMEOUT))?;
    ensure(connection.is_bound(), "the session isn't bound")?;
    query(
        &mut connection,
        "select ssl, version, bits >= 128 as strong from pg_stat_ssl where pid = pg_backend_pid()",
        "columns ssl:16 version:25 strong:16 / row t|TLSv1.3|t / done SELECT 1 / ready I",
    )
}

/// 16 takes the ClientHello for a StartupMessage of a wrong length, and closes.
fn at_once(server: &Server) -> Verdict {
    let mut seal = pinned(server, "rsa_sha256")?;
    seal.start = TlsStart::AtOnce;
    let opened = server.open_as(&seal, &server.user, TIMEOUT);
    if is_before_17(server)? {
        return refused(opened, "", "TLS: the stream was cut");
    }
    let mut connection = session(opened)?;
    ensure(connection.is_bound(), "the session isn't bound")?;
    still_works(&mut connection)
}

fn is_before_17(server: &Server) -> Result<bool, String> {
    let answer = server.in_the_clear()?.query(b"select current_setting('server_version_num')::int < 170000 as old");
    Ok(show::events(&answer.events).contains("row t"))
}

fn at_once_without_protocol(server: &Server) -> Verdict {
    let mut seal = anybody();
    seal.start = TlsStart::AtOnce;
    let man = server.through("man_without_a_protocol")?;
    refused(man.open_as(&seal, &server.user, TIMEOUT), "", "another protocol")
}

fn without_protocol(server: &Server) -> Verdict {
    let man = server.through("man_without_a_protocol")?;
    still_works(&mut session(man.open_as(&anybody(), &server.user, TIMEOUT))?)
}

/// Nothing came that the client believed.
fn answered(server: &Server, middle: &str, fault: &str) -> Verdict {
    refused(server.through(middle)?.open_as(&pinned(server, "rsa_sha256")?, &server.user, TIMEOUT), "", fault)
}

fn late(server: &Server, middle: &str) -> Verdict {
    let start = Instant::now();
    let opened = server.through(middle)?.open_as(&pinned(server, "rsa_sha256")?, &server.user, Duration::from_millis(700));
    let took = start.elapsed();
    refused(opened, "", "timed out")?;
    let is_near = took >= Duration::from_millis(600) && took < Duration::from_secs(2);
    ensure(is_near, &format!("the timeout is 700 ms, and it took {took:?}"))
}

fn wrong_pin(server: &Server) -> Verdict {
    refused(server.open_as(&pinned(server, "p256_sha256")?, &server.user, TIMEOUT), "", "certificate refused")
}

fn changes(server: &Server) -> Verdict {
    let (old, new) = (pinned(server, "rsa_sha256")?, pinned(server, "p256_sha256")?);
    let mut before = session(server.open_as(&old, &server.user, TIMEOUT))?;
    with_certificate(server, "p256_sha256", || {
        // The session from before goes on.
        still_works(&mut before)?;
        refused(server.open_as(&old, &server.user, TIMEOUT), "", "certificate refused")?;
        still_works(&mut session(server.open_as(&new, &server.user, TIMEOUT))?)
    })?;
    refused(server.open_as(&new, &server.user, TIMEOUT), "", "certificate refused")?;
    still_works(&mut session(server.open_as(&old, &server.user, TIMEOUT))?)
}

/// A role that `run.sh` has a line for in pg_hba.conf. The password is that of the run.
fn role(server: &Server, name: &str, encryption: &str) -> Verdict {
    let mut admin = server.in_the_clear()?;
    prepare(&mut admin, &format!("drop role if exists {name}"))?;
    prepare(&mut admin, &format!("set password_encryption = '{encryption}'"))?;
    let password = String::from_utf8(server.password.clone()).map_err(|_| String::from("no text"))?;
    // It is made of hexadecimal digits.
    prepare(&mut admin, &format!("create role {name} login password '{password}'"))
}

fn wants_tls(server: &Server) -> Verdict {
    role(server, "pglive_only_tls", "scram-sha-256")?;
    let (none, answer) =
        pgclient::login(&server.address, b"pglive_only_tls", server.database.as_bytes(), b"", &server.password, TIMEOUT);
    let came = show::events(&answer.events);
    ensure(none.is_none() && came == "error FATAL 28000", &format!("in the clear: [{came}]"))?;
    still_works(&mut session(server.open_as(&pinned(server, "rsa_sha256")?, "pglive_only_tls", TIMEOUT))?)
}

fn wants_no_tls(server: &Server) -> Verdict {
    role(server, "pglive_only_clear", "scram-sha-256")?;
    let seal = pinned(server, "rsa_sha256")?;
    refused(server.open_as(&seal, "pglive_only_clear", TIMEOUT), "error FATAL 28000", "login: turned away")?;
    let (connection, _) =
        pgclient::login(&server.address, b"pglive_only_clear", server.database.as_bytes(), b"", &server.password, TIMEOUT);
    still_works(&mut connection.ok_or(String::from("no session in the clear"))?)
}

/// Whatever binding is asked for, the client doesn't get so far.
fn other_method(server: &Server, name: &str, fault: &str) -> Verdict {
    role(server, name, if name == "pglive_md5" { "md5" } else { "scram-sha-256" })?;
    let mut seal = pinned(server, "rsa_sha256")?;
    for binding in [ChannelBinding::RequireBound, ChannelBinding::PreferBound, ChannelBinding::NeverBound] {
        seal.binding = binding;
        refused(server.open_as(&seal, name, TIMEOUT), "auth", fault)?;
    }
    Ok(())
}

/// The server has authorities for clients. It asks every client for a certificate then.
fn asked_for_one(server: &Server, run: impl FnOnce(&Seal) -> Verdict) -> Verdict {
    configure(server, &[("ssl_ca_file", "/certificates/authority.crt")])?;
    let came = match pinned(server, "rsa_sha256") {
        Ok(seal) => run(&seal),
        Err(why) => Err(why),
    };
    configure(server, &[("ssl_ca_file", "")])?;
    show_certificate(server, crate::lab::USUAL)?;
    came
}
