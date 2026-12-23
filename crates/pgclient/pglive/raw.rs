//! Parts of `pgwire` that the client doesn't use, on a bare socket: SSLRequest, PasswordMessage under
//! `Policy::AllowAny`, and NegotiateProtocolVersion.

use crate::Scenario;
use crate::server::{Server, TIMEOUT, Verdict, ensure};
use crate::show;
use pgwire::{
    DEFAULT_LIMITS, Decoded, Message, Policy, StartupAction, StartupState, decode_backend, kind_of, startup_step,
};
use std::io::{Read, Write};
use std::net::TcpStream;

pub const SCENARIOS: &[Scenario] = &[
    ("ssl_request_without_tls", "the server answers SSLRequest with `N`, and then takes a StartupMessage", ssl_request),
    ("negotiate_protocol_version", "the answer to version 3.9000 with an unknown option", negotiate),
];

fn connect(server: &Server) -> Result<TcpStream, String> {
    let stream = TcpStream::connect(&server.address).map_err(|_| String::from("not connected"))?;
    let _ = stream.set_read_timeout(Some(TIMEOUT));
    Ok(stream)
}

fn write(stream: &mut TcpStream, bytes: &[u8]) -> Verdict {
    stream.write_all(bytes).map_err(|_| String::from("write failed"))
}

/// The next message, with the bytes that its ranges are in.
fn read(stream: &mut TcpStream, input: &mut Vec<u8>) -> Result<(Vec<u8>, Message), String> {
    loop {
        match decode_backend(input, DEFAULT_LIMITS) {
            Decoded::Complete(message, size) => {
                let rest = input.split_off(size);
                let bytes = std::mem::replace(input, rest);
                return Ok((bytes, message));
            }
            Decoded::Invalid(_) => return Err(format!("undecodable: {}", show::text(input))),
            Decoded::Incomplete => {
                let mut chunk = [0u8; 4096];
                let count = stream.read(&mut chunk).map_err(|_| String::from("read failed"))?;
                ensure(count > 0, "connection closed")?;
                input.extend_from_slice(&chunk[..count]);
            }
        }
    }
}

/// The answer is one byte, which is no message. Then a StartupMessage may follow on the same connection.
fn ssl_request(server: &Server) -> Verdict {
    let mut stream = connect(server)?;
    write(&mut stream, &pgwire::SSL_REQUEST)?;
    let mut answer = [0u8; 16];
    let count = stream.read(&mut answer).map_err(|_| String::from("read failed"))?;
    ensure(answer[..count] == *b"N", &format!("expected N, got {}", show::text(&answer[..count])))?;
    let hello = pgwire::startup(server.user.as_bytes(), server.database.as_bytes(), b"pglive");
    write(&mut stream, &hello.map_err(|_| String::from("not written"))?)?;
    let (_, message) = read(&mut stream, &mut Vec::new())?;
    ensure(matches!(message, Message::AuthenticationSasl(_)), "no AuthenticationSASL after the StartupMessage")
}

/// `startup` never asks for a newer version, so this StartupMessage is `startup`'s with another number and one more
/// option. The server answers with the newest version that it has, as the full number, and the name of the option.
fn negotiate(server: &Server) -> Verdict {
    let hello = pgwire::startup(server.user.as_bytes(), server.database.as_bytes(), b"pglive");
    let mut bytes = hello.map_err(|_| String::from("not written"))?;
    // Without the zero byte in the end.
    bytes.pop();
    bytes.extend_from_slice(b"_pq_.pglive\0on\0\0");
    let size = (bytes.len() as u32).to_be_bytes();
    bytes[..4].copy_from_slice(&size);
    // 3.9000
    bytes[4..8].copy_from_slice(&(196608u32 + 9000).to_be_bytes());
    let mut stream = connect(server)?;
    write(&mut stream, &bytes)?;
    let (input, message) = read(&mut stream, &mut Vec::new())?;
    let Message::NegotiateProtocolVersion(version, options) = message else {
        return Err(format!("another message: {}", show::text(&input)));
    };
    let names: Vec<String> = options.iter().map(|it| show::text(&input[it.start..it.end])).collect();
    ensure(names == ["_pq_.pglive"], &format!("the options are {names:?}"))?;
    // 3.0 or 3.2: there is no 3.1
    ensure(version == 196608 || version == 196610, &format!("the version is {version}"))
}

/// A login with a password in clear, up to the ReadyForQuery. `pgclient` never does this.
fn in_clear(server: &Server, password: &[u8]) -> Result<Vec<u8>, String> {
    let mut stream = connect(server)?;
    let hello = pgwire::startup(server.user.as_bytes(), server.database.as_bytes(), b"pglive");
    write(&mut stream, &hello.map_err(|_| String::from("not written"))?)?;
    let mut input = Vec::new();
    let mut now = StartupState::Asked;
    loop {
        let (bytes, message) = read(&mut stream, &mut input)?;
        let (after, action) = startup_step(Policy::AllowAny, now, kind_of(&message));
        now = after;
        match action {
            StartupAction::ReadOn => {}
            StartupAction::SendPassword => {
                let message = pgwire::password(password).map_err(|_| String::from("not written"))?;
                write(&mut stream, &message)?;
            }
            StartupAction::StartupDone => return Ok(b"ready".to_vec()),
            StartupAction::ServerRefused => {
                let Message::ErrorResponse(fields) = message else { return Err(String::from("no error")) };
                let code = pgwire::field(&fields, b'C').ok_or(String::from("an error without a code"))?;
                return Ok(bytes[code.start..code.end].to_vec());
            }
            _ => return Err(format!("out of place: {}", show::text(&bytes))),
        }
    }
}

pub fn password_message(server: &Server) -> Verdict {
    ensure(in_clear(server, &server.password)? == b"ready", "the good password is refused")?;
    ensure(in_clear(server, b"wrong")? == b"28P01", "the wrong password isn't refused")
}
