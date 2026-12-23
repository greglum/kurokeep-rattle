//! What the client understands. MS is a timeout in milliseconds, and `-` stands for nothing.
//!
//! | Command | Answer |
//! | --- | --- |
//! | `pin PATH` | `ok`. `judge pin` then accepts only the certificate whose DER is in this file |
//! | `connect ADDRESS NAME PROTOCOLS SESSION MS` | `judge COUNT`, with the number of certificates |
//! | `judge pin MS`, `judge refuse MS` | `open PROTOCOL` |
//! | `write HEX MS`, `pattern COUNT PIECE MS` | `ok`. The second writes COUNT bytes of `pattern`, PIECE at a time |
//! | `read MS` | `content HEX` or `closed` |
//! | `collect COUNT MS` | `collected COUNT SHA256 READS`, once so many bytes came. Each read has its own timeout |
//! | `update ask MS`, `update quiet MS`, `close MS` | `ok` |
//! | `leaf` | `leaf HEX`, the certificate that the connection keeps |
//! | `over` | `true` or `false` |
//! | `drop` | `ok`. The socket is closed, and nothing is sent before |
//!
//! PROTOCOLS has commas in between, and SESSION is `fresh`, `-` or hexadecimal digits.
//!
//! With `pattern` and `collect`, each write and each read has its own timeout.
//!
//! What fails is answered with `failed` and the reason.

use crate::show;
use handshake::{ChainFault, LeafKey, Server, Verdict};
use std::net::SocketAddr;
use std::time::Duration;
use tlslink::{Failure, Hello, Link, Pending, Received, Session};
use x509::PublicKey;

type Answer = Result<String, String>;

pub struct Client {
    pin: Vec<u8>,
    pending: Option<Pending>,
    link: Option<Link>,
}

/// The byte with the number i is i * 7 + i / 256, modulo 256. `driver/pattern.py` makes the same ones.
fn pattern(start: usize, count: usize) -> Vec<u8> {
    (start..start + count).map(|i| ((i % 65536) * 7 + (i % 65536) / 256) as u8).collect()
}

fn number(word: &str) -> Result<usize, String> {
    word.parse::<usize>().map_err(|_| format!("bad number {word}"))
}

fn millis(word: &str) -> Result<Duration, String> {
    Ok(Duration::from_millis(number(word)? as u64))
}

fn bytes(word: &str) -> Result<Vec<u8>, String> {
    if word == "-" {
        return Ok(Vec::new());
    }
    hex::decode(word.as_bytes()).ok_or_else(|| String::from("bad hexadecimal digits"))
}

/// The public key of a certificate, for `handshake`.
fn key_of(der: &[u8]) -> Option<LeafKey> {
    let certificate = x509::parse_certificate(der).ok()?;
    Some(match certificate.body().key() {
        PublicKey::Rsa { n, e } => LeafKey::Rsa(n.to_vec(), e.to_vec()),
        PublicKey::P256 { point } => LeafKey::P256(point.to_vec()),
        PublicKey::P384 { point } => LeafKey::P384(point.to_vec()),
        PublicKey::Ed25519 { key } => LeafKey::Ed25519(key.to_vec()),
    })
}

impl Client {
    pub fn new() -> Client {
        Client { pin: Vec::new(), pending: None, link: None }
    }

    pub fn run(&mut self, words: &[&str]) -> String {
        match self.answer(words) {
            Ok(answer) => answer,
            Err(why) => why,
        }
    }

    fn link(&mut self) -> Result<&mut Link, String> {
        self.link.as_mut().ok_or_else(|| String::from("no link"))
    }

    fn answer(&mut self, words: &[&str]) -> Answer {
        let done = |came: Result<(), Failure>| match came {
            Ok(()) => Ok(String::from("ok")),
            Err(why) => Err(show::failure(why)),
        };
        match words {
            ["pin", path] => {
                self.pin = std::fs::read(path).map_err(|_| String::from("no such file"))?;
                Ok(String::from("ok"))
            }
            ["connect", address, name, protocols, session, time] => {
                self.connect(address, name, protocols, session, millis(time)?)
            }
            ["judge", how, time] => self.judge(how, millis(time)?),
            ["write", content, time] => {
                let content = bytes(content)?;
                done(self.link()?.write(&content, millis(time)?))
            }
            ["pattern", count, piece, time] => self.pattern(number(count)?, number(piece)?, millis(time)?),
            ["read", time] => match self.link()?.read(millis(time)?) {
                Ok(Received::Content(content)) => Ok(format!("content {}", show::hex(&content))),
                Ok(Received::Closed) => Ok(String::from("closed")),
                Err(why) => Err(show::failure(why)),
            },
            ["collect", count, time] => self.collect(number(count)?, millis(time)?),
            ["update", ask, time] => done(self.link()?.update_keys(*ask == "ask", millis(time)?)),
            ["close", time] => done(self.link()?.close(millis(time)?)),
            ["leaf"] => Ok(format!("leaf {}", show::hex(self.link()?.leaf()))),
            ["over"] => Ok(format!("{}", self.link()?.is_over())),
            ["drop"] => {
                self.pending = None;
                self.link = None;
                Ok(String::from("ok"))
            }
            _ => Err(String::from("unknown command")),
        }
    }

    fn connect(&mut self, address: &str, name: &str, protocols: &str, session: &str, time: Duration) -> Answer {
        let address = address.parse::<SocketAddr>().map_err(|_| String::from("bad address"))?;
        let names: Vec<Vec<u8>> =
            protocols.split(',').filter(|it| *it != "-").map(|it| it.as_bytes().to_vec()).collect();
        let session_id = if session == "fresh" { Vec::new() } else { bytes(session)? };
        let hello = Hello {
            server: if name == "-" { Server::Address } else { Server::Name(name.as_bytes()) },
            protocols: &names,
            session: if session == "fresh" { Session::Fresh } else { Session::Exactly(&session_id) },
            limits: handshake::standard_limits(),
        };
        let pending = tlslink::connect(&address, &hello, time).map_err(show::failure)?;
        let mut count = 0;
        while pending.certificate(count).is_some() {
            count += 1;
        }
        self.pending = Some(pending);
        Ok(format!("judge {count}"))
    }

    /// Nothing but a comparison with the certificate that the driver made. No chain is validated here.
    fn judge(&mut self, how: &str, time: Duration) -> Answer {
        let pending = self.pending.take().ok_or_else(|| String::from("nothing to judge"))?;
        let leaf = pending.certificate(0).unwrap_or_default().to_vec();
        let verdict = match key_of(&leaf) {
            Some(key) if how == "pin" && leaf == self.pin => Verdict::Accepted(key),
            _ => Verdict::Refused(ChainFault::Bad),
        };
        let link = pending.judge(verdict, time).map_err(show::failure)?;
        let protocol = match link.protocol() {
            Some(name) => String::from_utf8_lossy(name).into_owned(),
            None => String::from("-"),
        };
        self.link = Some(link);
        Ok(format!("open {protocol}"))
    }

    fn pattern(&mut self, count: usize, piece: usize, time: Duration) -> Answer {
        let link = self.link()?;
        let mut start = 0;
        while start < count {
            let size = piece.min(count - start);
            link.write(&pattern(start, size), time).map_err(show::failure)?;
            start += size;
        }
        Ok(String::from("ok"))
    }

    fn collect(&mut self, count: usize, time: Duration) -> Answer {
        let link = self.link()?;
        let mut hash = sha256::Sha256::new();
        let mut came = 0;
        let mut reads = 0;
        while came < count {
            match link.read(time) {
                Ok(Received::Content(content)) => {
                    hash.update(&content);
                    came += content.len();
                    reads += 1;
                }
                Ok(Received::Closed) => return Err(format!("closed after {came}")),
                Err(why) => return Err(format!("{} after {came}", show::failure(why))),
            }
        }
        Ok(format!("collected {came} {} {reads}", show::hex(&hash.finish())))
    }
}
