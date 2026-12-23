//! Somebody between the client and the server who changes one message of the login. A real server always sends the
//! right signature, so this is what shows that the client looks at it.

use crate::Scenario;
use crate::server::{Server, TIMEOUT, Verdict, ensure};
use crate::show;
use std::io::{Read, Write};
use std::net::{TcpListener, TcpStream};
use std::thread;

pub const SCENARIOS: &[Scenario] = &[
    ("relay_changes_nothing", "a login through a relay, as a baseline for the next two", unchanged),
    ("relay_changes_the_signature", "one changed character in the server's signature: no session", changed_signature),
    ("relay_drops_the_signature", "AuthenticationOk without the signature: no session", dropped_signature),
];

type Edit = fn(Vec<u8>) -> Vec<u8>;

/// AuthenticationSASLFinal has the method 12, and then `v=` and 44 characters.
fn find_final(bytes: &[u8]) -> Option<usize> {
    let start = b"R\0\0\0\x36\0\0\0\x0cv=";
    (0..bytes.len().saturating_sub(54)).find(|&i| bytes[i..].starts_with(start))
}

fn keep(bytes: Vec<u8>) -> Vec<u8> {
    bytes
}

fn change(mut bytes: Vec<u8>) -> Vec<u8> {
    if let Some(at) = find_final(&bytes) {
        bytes[at + 11] = if bytes[at + 11] == b'A' { b'B' } else { b'A' };
    }
    bytes
}

fn drop_final(mut bytes: Vec<u8>) -> Vec<u8> {
    if let Some(at) = find_final(&bytes) {
        bytes.drain(at..at + 55);
    }
    bytes
}

fn pass(mut from: TcpStream, mut to: TcpStream, edit: Edit) {
    let mut chunk = [0u8; 16384];
    while let Ok(count) = from.read(&mut chunk) {
        if count == 0 || to.write_all(&edit(chunk[..count].to_vec())).is_err() {
            break;
        }
    }
    let _ = to.shutdown(std::net::Shutdown::Both);
}

/// Logs in through a relay that edits what the server sends. The events, and how it ended.
fn through(server: &Server, edit: Edit) -> Result<(String, String), String> {
    let failed = |_| String::from("no relay");
    let listener = TcpListener::bind("127.0.0.1:0").map_err(failed)?;
    let address = listener.local_addr().map_err(failed)?;
    let upstream = TcpStream::connect(&server.address).map_err(failed)?;
    let back = upstream.try_clone().map_err(failed)?;
    let relay = thread::spawn(move || {
        if let Ok((client, _)) = listener.accept() {
            if let Ok(client_back) = client.try_clone() {
                let other = thread::spawn(move || pass(client, upstream, keep));
                pass(back, client_back, edit);
                let _ = other.join();
            }
        }
    });
    let (connection, answer) = pgclient::login(
        &address.to_string(),
        server.user.as_bytes(),
        server.database.as_bytes(),
        b"pglive",
        &server.password,
        TIMEOUT,
    );
    drop(connection);
    let _ = relay.join();
    Ok((show::events(&answer.events), show::end(answer.end)))
}

fn unchanged(server: &Server) -> Verdict {
    let (came, ended) = through(server, keep)?;
    ensure(ended == "finished", &format!("got [{came}] and {ended}"))
}

fn changed_signature(server: &Server) -> Verdict {
    let (came, ended) = through(server, change)?;
    let is_right = came == "auth / auth / auth" && ended == "login: scram, wrong signature";
    ensure(is_right, &format!("got [{came}] and {ended}"))
}

/// The AuthenticationOk alone is no reason to believe the server.
fn dropped_signature(server: &Server) -> Verdict {
    let (came, ended) = through(server, drop_final)?;
    let is_right = came == "auth / auth / auth" && ended == "login: out of place, AuthenticationOk";
    ensure(is_right, &format!("got [{came}] and {ended}"))
}
