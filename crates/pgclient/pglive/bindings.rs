//! Logins that are bound to the server's certificate, for each kind of certificate, and somebody in the middle.

use crate::Scenario;
use crate::lab::{Seal, Trust, pinned, refused, session, with_certificate};
use crate::server::{Server, TIMEOUT, Verdict, ensure, query, still_works};
use crate::show;
use pgclient::{ChannelBinding, Event, Inbox, LOGIN_BUDGET, Passage, Stage, TlsStart, pass};
use pgwire::StartupState;
use scram::Transport;
use std::io::{Read, Write};
use std::net::TcpStream;
use tlslink::Received;

pub const SCENARIOS: &[Scenario] = &[
    ("bound_rsa_sha256", "SCRAM-SHA-256-PLUS with the hash SHA-256 of the certificate", |it| bound(it, "rsa_sha256")),
    ("bound_rsa_sha384", "signed with SHA-384, so that is the hash", |it| bound(it, "rsa_sha384")),
    ("bound_rsa_sha512", "the same with SHA-512", |it| bound(it, "rsa_sha512")),
    ("bound_rsa_sha1", "signed with SHA-1, and the hash is SHA-256", |it| bound(it, "rsa_sha1")),
    ("bound_rsa_md5", "signed with MD5, and the hash is SHA-256", |it| bound(it, "rsa_md5")),
    ("bound_pss_sha256", "signed with RSASSA-PSS and SHA-256", |it| bound(it, "pss_sha256")),
    ("bound_pss_sha384", "signed with RSASSA-PSS and SHA-384", |it| bound(it, "pss_sha384")),
    ("bound_p256_sha256", "an ECDSA certificate", |it| bound(it, "p256_sha256")),
    ("bound_p256_sha512", "a P-256 key, and signed with SHA-512", |it| bound(it, "p256_sha512")),
    ("bound_p256_sha1", "signed with ECDSA and SHA-1, and the hash is SHA-256", |it| bound(it, "p256_sha1")),
    ("bound_p384_sha384", "a P-384 key", |it| bound(it, "p384_sha384")),
    ("bound_chain", "two certificates: the hash is the one of the leaf, by the signature on the leaf", |it| {
        bound(it, "chain_sha384")
    }),
    ("unbound_ed25519", "no hash is defined, so binding is refused, and never dropped silently", |it| {
        no_hash(it, "ed25519")
    }),
    ("unbound_p256_sha224", "SHA-224 isn't known here: refused in the same way", |it| no_hash(it, "p256_sha224")),
    ("unbound_pss_long_salt", "a salt that x509 doesn't take: refused in the same way", |it| {
        no_hash(it, "pss_long_salt")
    }),
    ("forced_ed25519", "the server itself has no hash for Ed25519 either, and gives up with XX000", |it| {
        forced(it, "ed25519", "auth / auth / error FATAL XX000")
    }),
    ("forced_pss_long_salt", "the server takes the SHA-256 here, so this client is stricter than it", |it| {
        forced(it, "pss_long_salt", "session")
    }),
    ("forced_wrong_algorithm", "SHA-256 of a certificate that is signed with SHA-384: refused with 28000", |it| {
        forced(it, "rsa_sha384", "auth / auth / error FATAL 28000")
    }),
    ("never_bound", "with binding turned off, a session that isn't bound", never_bound),
    ("binding_is_the_default_choice", "`PreferBound` is bound if the server offers it", prefer_is_bound),
    ("man_passes_a_plain_login", "a man in the middle, and nothing that would find him: he reads everything", unnoticed),
    ("man_found_by_binding", "the same man, and binding is required: the server refuses with 28000", |it| {
        found(it, "man", ChannelBinding::RequireBound, "auth / auth / error FATAL 28000", "login: turned away")
    }),
    ("man_found_if_binding_is_preferred", "and also if it is preferred", |it| {
        found(it, "man", ChannelBinding::PreferBound, "auth / auth / error FATAL 28000", "login: turned away")
    }),
    ("man_takes_binding_off_the_list", "the client says that it wasn't offered, and the server refuses with 28000 before any proof", |it| {
        let who = "man_who_takes_plus_off";
        found(it, who, ChannelBinding::PreferBound, "auth / error FATAL 28000", "login: turned away")
    }),
    ("man_takes_binding_that_is_required", "no session, and no proof is sent", |it| {
        found(it, "man_who_takes_plus_off", ChannelBinding::RequireBound, "auth", "binding isn't possible")
    }),
    ("man_with_a_certificate_without_a_hash", "no way to make the client go on without binding", |it| {
        found(it, "man_with_ed25519", ChannelBinding::PreferBound, "auth", "binding isn't possible")
    }),
    ("man_found_by_the_pin", "the man has another certificate, so nothing is said to him", |it| {
        refused(it.through("man")?.open_as(&pinned(it, "rsa_sha256")?, &it.user, TIMEOUT), "", "certificate refused")
    }),
];

/// Binding is required, and the server agrees with the hash.
fn bound(server: &Server, certificate: &str) -> Verdict {
    with_certificate(server, certificate, || {
        let mut connection = session(server.open_as(&pinned(server, certificate)?, &server.user, TIMEOUT))?;
        ensure(connection.is_bound(), "the session isn't bound")?;
        still_works(&mut connection)
    })
}

/// Neither who requires binding nor who prefers it gets a session. Who turns it off does.
fn no_hash(server: &Server, certificate: &str) -> Verdict {
    with_certificate(server, certificate, || {
        let mut seal = pinned(server, certificate)?;
        for binding in [ChannelBinding::RequireBound, ChannelBinding::PreferBound] {
            seal.binding = binding;
            refused(server.open_as(&seal, &server.user, TIMEOUT), "auth", "binding isn't possible")?;
        }
        seal.binding = ChannelBinding::NeverBound;
        let mut connection = session(server.open_as(&seal, &server.user, TIMEOUT))?;
        ensure(!connection.is_bound(), "the session is bound")?;
        still_works(&mut connection)
    })
}

/// A login that is bound to the SHA-256 of the certificate, whatever its signature says. `pgclient` doesn't do that by
/// itself, so `pass` is called here with that hash. The answer is what came, or `session`.
fn forced(server: &Server, certificate: &str, wanted: &str) -> Verdict {
    with_certificate(server, certificate, || {
        let came = login_with_sha256(server)?;
        ensure(came == wanted, &format!("expected [{wanted}], got [{came}]"))
    })
}

fn login_with_sha256(server: &Server) -> Result<String, String> {
    let failed = |what: &str| format!("{what} failed");
    let mut stream = TcpStream::connect(&server.address).map_err(|_| failed("connect"))?;
    stream.write_all(&pgwire::SSL_REQUEST).map_err(|_| failed("write"))?;
    let mut letter = [0u8; 1];
    stream.read_exact(&mut letter).map_err(|_| failed("read"))?;
    let hello = tlslink::Hello {
        server: handshake::Server::Name(b"pglive"),
        protocols: &[],
        session: tlslink::Session::Fresh,
        limits: handshake::standard_limits(),
    };
    let pending = tlslink::begin(stream, &hello, TIMEOUT).map_err(|_| failed("begin"))?;
    let der = pending.certificate(0).ok_or(failed("certificate"))?.to_vec();
    let hash = sha256::digest(&der);
    let parsed = x509::parse_certificate(&der).map_err(|_| failed("parse"))?;
    let key = match parsed.body().key() {
        x509::PublicKey::Rsa { n, e } => handshake::LeafKey::Rsa(n.to_vec(), e.to_vec()),
        x509::PublicKey::Ed25519 { key } => handshake::LeafKey::Ed25519(key.to_vec()),
        _ => return Err(failed("key")),
    };
    let mut link = pending.judge(handshake::Verdict::Accepted(key), TIMEOUT).map_err(|_| failed("judge"))?;
    let startup = pgwire::startup(server.user.as_bytes(), server.database.as_bytes(), b"pglive");
    link.write(&startup.map_err(|_| failed("startup"))?, TIMEOUT).map_err(|_| failed("write"))?;
    let (mut inbox, mut events): (Inbox, Vec<Event>) = (Inbox::new(), Vec::new());
    let (mut now, mut left) = (Stage::Unmet(StartupState::Asked), LOGIN_BUDGET);
    let transport = Transport::TlsWithBinding { certificate_hash: &hash };
    loop {
        let wish = ChannelBinding::RequireBound;
        let nonce = b"notrandombutthisisonlyatest";
        match pass(now, wish, transport, left, nonce, &server.password, &mut inbox, &mut events) {
            Passage::Linger(same) => {
                now = same;
                match link.read(TIMEOUT) {
                    Ok(Received::Content(bytes)) => inbox.put(&bytes),
                    _ => return Err(format!("the end after [{}]", show::events(&events))),
                }
            }
            Passage::Respond(after, rest, bytes) => {
                now = after;
                left = rest;
                link.write(&bytes, TIMEOUT).map_err(|_| failed("write"))?;
            }
            Passage::Through(_) => return Ok(String::from("session")),
            Passage::Barred(_) => return Ok(show::events(&events)),
        }
    }
}

fn never_bound(server: &Server) -> Verdict {
    let mut seal = pinned(server, "rsa_sha256")?;
    seal.binding = ChannelBinding::NeverBound;
    let mut connection = session(server.open_as(&seal, &server.user, TIMEOUT))?;
    ensure(!connection.is_bound(), "the session is bound")?;
    still_works(&mut connection)
}

fn prefer_is_bound(server: &Server) -> Verdict {
    let mut seal = pinned(server, "rsa_sha256")?;
    seal.binding = ChannelBinding::PreferBound;
    let mut connection = session(server.open_as(&seal, &server.user, TIMEOUT))?;
    ensure(connection.is_bound(), "the session isn't bound")?;
    still_works(&mut connection)
}

/// Every certificate is accepted, and the binding is this one.
fn careless(binding: ChannelBinding) -> Seal {
    Seal { trust: Trust::Anybody, binding, start: TlsStart::AskFirst }
}

/// The session goes through him: the server sees the connection from him, and not from this client.
fn unnoticed(server: &Server) -> Verdict {
    let man = server.through("man")?;
    let mut connection = session(man.open_as(&careless(ChannelBinding::NeverBound), &server.user, TIMEOUT))?;
    let text = "select ssl from pg_stat_ssl where pid = pg_backend_pid()";
    query(&mut connection, text, "columns ssl:16 / row t / done SELECT 1 / ready I")?;
    still_works(&mut connection)
}

fn found(server: &Server, man: &str, binding: ChannelBinding, events: &str, fault: &str) -> Verdict {
    refused(server.through(man)?.open_as(&careless(binding), &server.user, TIMEOUT), events, fault)
}
