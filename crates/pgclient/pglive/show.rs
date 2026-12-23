//! What came from the server as one line of text, which a scenario compares with what it expects.

use handshake::Ending;
use pgclient::{Connection, End, Event, Failure, LoginFault, OpenFault, Report};
use pgwire::{Kind, Status};

/// Printable characters as they are, and the other bytes as `<e9>`. A long text is only its length.
pub fn text(bytes: &[u8]) -> String {
    if bytes.len() > 80 {
        return format!("<{} bytes>", bytes.len());
    }
    let mut out = String::new();
    for &byte in bytes {
        if (0x20..0x7f).contains(&byte) {
            out.push(byte as char);
        } else {
            out.push_str(&format!("<{byte:02x}>"));
        }
    }
    out
}

fn optional(value: &Option<Vec<u8>>) -> String {
    match value {
        Some(bytes) => text(bytes),
        None => String::from("NULL"),
    }
}

fn report(what: &str, it: &Report, with_text: bool) -> String {
    let start = format!("{what} {} {}", optional(&it.severity), optional(&it.code));
    if with_text { format!("{start} {}", optional(&it.text)) } else { start }
}

pub fn row(values: &[Option<Vec<u8>>]) -> String {
    let shown: Vec<String> = values.iter().map(optional).collect();
    format!("row {}", shown.join("|"))
}

fn event(event: &Event) -> String {
    match event {
        Event::Columns(columns) => {
            let mut out = String::from("columns");
            for column in columns {
                out.push_str(&format!(" {}:{}", text(&column.name), column.type_id));
                if column.format == 1 {
                    out.push_str(":binary");
                }
            }
            out
        }
        Event::Row(values) => row(values),
        Event::Completed(tag) => format!("done {}", text(tag)),
        Event::EmptyQuery => String::from("empty"),
        // The text of an error depends on the version and the language, so only the code counts.
        Event::Failed(it) => report("error", it, false),
        Event::Noticed(it) => report("notice", it, true),
        Event::Parsed => String::from("parsed"),
        Event::Bound => String::from("bound"),
        Event::Closed => String::from("closed"),
        Event::NoColumns => String::from("no columns"),
        Event::Takes(types) => {
            if types.len() > 8 {
                let is_same = types.iter().all(|it| *it == types[0]);
                return format!("takes {} of {} same {is_same}", types.len(), types[0]);
            }
            let mut out = String::from("takes");
            for one in types {
                out.push_str(&format!(" {one}"));
            }
            out
        }
        Event::Suspended => String::from("suspended"),
        Event::Notified(_, channel, payload) => format!("notified {} {}", text(channel), text(payload)),
        Event::Setting(name, value) => format!("set {}={}", text(name), text(value)),
        Event::Ready(Status::Idle) => String::from("ready I"),
        Event::Ready(Status::InTransaction) => String::from("ready T"),
        Event::Ready(Status::InFailedTransaction) => String::from("ready E"),
        Event::Key(_, _) => String::from("key"),
        Event::Authentication => String::from("auth"),
        Event::Negotiated => String::from("negotiate"),
    }
}

pub fn events(events: &[Event]) -> String {
    let shown: Vec<String> = events.iter().map(event).collect();
    if shown.len() > 40 {
        return format!("{} ... {} events", shown[..40].join(" / "), shown.len());
    }
    shown.join(" / ")
}

fn kind(kind: Kind) -> &'static str {
    match kind {
        Kind::AuthOk => "AuthenticationOk",
        Kind::AuthCleartext => "AuthenticationCleartextPassword",
        Kind::AuthMd5 => "AuthenticationMD5Password",
        Kind::AuthSasl => "AuthenticationSASL",
        Kind::AuthOther => "another method",
        Kind::Failure => "ErrorResponse",
        _ => "another message",
    }
}

fn scram(error: scram::Error) -> &'static str {
    match error {
        scram::Error::NoMechanism => "no mechanism",
        scram::Error::Malformed => "malformed",
        scram::Error::MandatoryExtension => "mandatory extension",
        scram::Error::NonceMismatch => "nonce mismatch",
        scram::Error::BadSalt => "bad salt",
        scram::Error::TooFewIterations => "too few iterations",
        scram::Error::TooManyIterations => "too many iterations",
        scram::Error::ServerRefused(_) => "refused by the server",
        scram::Error::WrongSignature => "wrong signature",
    }
}

fn decoder(error: pgwire::Error) -> String {
    match error {
        pgwire::Error::UnknownType(byte) => format!("unknown type {}", text(&[byte])),
        pgwire::Error::Unsupported(byte) => format!("unsupported type {}", text(&[byte])),
        pgwire::Error::LengthTooSmall => String::from("length too small"),
        pgwire::Error::TooLarge => String::from("too large"),
        pgwire::Error::WrongLength => String::from("wrong length"),
        pgwire::Error::Malformed => String::from("malformed"),
    }
}

fn login(fault: LoginFault) -> String {
    match fault {
        LoginFault::TurnedAway => String::from("login: turned away"),
        LoginFault::WrongMethod(it) => format!("login: refused {}", kind(it)),
        LoginFault::OutOfPlace(it) => format!("login: out of place, {}", kind(it)),
        LoginFault::ScramFailed(why) => format!("login: scram, {}", scram(why)),
        LoginFault::BadNonce => String::from("login: bad nonce"),
        LoginFault::NotWritten(_) => String::from("login: an answer can't be written"),
        LoginFault::NotVerified => String::from("login: not verified"),
        LoginFault::NotIdle(_) => String::from("login: not idle"),
    }
}

pub fn end(end: End) -> String {
    match end {
        End::ReadyAgain => String::from("finished"),
        End::Quiet => String::from("quiet"),
        End::TimeUp => String::from("time up"),
        End::Over => String::from("session over"),
        End::Broke(Failure::NotConnected) => String::from("not connected"),
        End::Broke(Failure::AlreadyClosed) => String::from("already closed"),
        End::Broke(Failure::Ended) => String::from("connection closed"),
        End::Broke(Failure::TimedOut) => String::from("timed out"),
        End::Broke(Failure::ZeroTimeout) => String::from("zero timeout"),
        End::Broke(Failure::TimeoutRefused) => String::from("timeout refused"),
        End::Broke(Failure::NoClock) => String::from("no clock"),
        End::Broke(Failure::OverBudget) => String::from("over budget"),
        End::Broke(Failure::ReadFailed) => String::from("read failed"),
        End::Broke(Failure::WriteFailed) => String::from("write failed"),
        End::Broke(Failure::NoRandomness) => String::from("no random bytes"),
        End::Broke(Failure::Unwritable(_)) => String::from("a message can't be written"),
        End::Broke(Failure::Undecodable(error)) => format!("undecodable: {}", decoder(error)),
        End::Broke(Failure::Unexpected) => String::from("a message out of place"),
        End::Broke(Failure::WrongWidth) => String::from("a row of the wrong width"),
        End::Broke(Failure::LoginFailed(fault)) => login(fault),
    }
}

fn link(failure: tlslink::Failure) -> String {
    match failure {
        tlslink::Failure::Ended(Ending::Ours(alert)) => format!("TLS: this side, alert {}", tls13::alert(alert)[1]),
        tlslink::Failure::Ended(Ending::Theirs(number)) => format!("TLS: the server, alert {number}"),
        tlslink::Failure::Ended(Ending::Truncated) => String::from("TLS: the stream was cut"),
        tlslink::Failure::Ended(Ending::Canceled) => String::from("TLS: canceled"),
        tlslink::Failure::BadHello(_) => String::from("TLS: no ClientHello"),
        tlslink::Failure::ReadFailed => String::from("TLS: read failed"),
        tlslink::Failure::WriteFailed => String::from("TLS: write failed"),
        _ => String::from("TLS: another failure"),
    }
}

/// Why `pgclient::open` or `pgclient::cancel` gave nothing.
pub fn fault(fault: OpenFault) -> String {
    match fault {
        OpenFault::Plain(failure) => end(End::Broke(failure)),
        OpenFault::NoTls => String::from("the server has no TLS"),
        OpenFault::NotAnAnswer(byte) => format!("answered with {}", text(&[byte])),
        OpenFault::TalksInTheClear => String::from("talks in the clear"),
        OpenFault::TlsFailed(failure) => link(failure),
        OpenFault::ChainRefused(_) => String::from("certificate refused"),
        OpenFault::LeafUnread => String::from("the certificate can't be read"),
        OpenFault::WrongProtocol => String::from("another protocol"),
        OpenFault::NotBindable(scram::Refusal::BindingUnavailable) => String::from("binding isn't possible"),
        OpenFault::NotBindable(scram::Refusal::NoSharedMechanism) => String::from("no mechanism"),
        OpenFault::NotBindable(scram::Refusal::PlusWithoutTls) => String::from("binding is offered without TLS"),
        OpenFault::NotBindable(scram::Refusal::BadCertificateHash) => String::from("a hash of a wrong length"),
        OpenFault::MustUseTls => String::from("needs TLS"),
    }
}

/// The last messages both ways, as the type and the size: `>` to the server and `<` from it.
pub fn trace(connection: &Connection) -> String {
    let mut out = String::new();
    for line in connection.trace() {
        out.push_str(if line.from_server { " <" } else { " >" });
        out.push_str(&format!("{}({})", text(&[line.kind]), line.size));
    }
    out
}
