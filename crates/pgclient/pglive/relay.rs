//! Somebody between the client and the server, who changes what the server says, delays it, or ends it.
//!
//! It cuts both directions into messages first, so an edit never depends on how the bytes were delivered.

use crate::server::{Server, TIMEOUT};
use pgclient::{Answer, Connection};
use std::io::{Read, Write};
use std::net::{Shutdown, TcpListener, TcpStream};
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};

/// What the relay does. All that a plan doesn't name passes as it is.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Plan {
    Keep,
    /// One character of the server's signature is another one.
    ChangeSignature,
    /// The message with the signature is missing.
    DropSignature,
    /// The nonce in the server's first message doesn't begin with the client's.
    ChangeNonce,
    /// The server's last message says `e=`, and not `v=`.
    SignatureIsError,
    /// AuthenticationOk comes right after AuthenticationSASL.
    OkAtOnce,
    /// After the signature the server asks for SASL once more.
    AskAgain,
    /// 300 notices before anything else.
    Flood,
    /// The header of a DataRow before anything else.
    RowFirst,
    /// The login ends in a transaction.
    ReadyInTransaction,
    /// Every byte of the login takes its time.
    SlowLogin,
    /// So does every byte after the login.
    SlowAnswer,
    /// Every byte is sent alone.
    OneByte,
    /// A ParameterStatus follows each ReadyForQuery.
    NewsAfterReady,
    /// The first message after the login ends within its header, and the connection with it.
    CloseInHeader,
    /// The same, one byte before the end of the message.
    CloseInBody,
    /// After the login, nothing that the client sends is read.
    StopReading,
    /// The client's Sync is held back until a CommandComplete has passed, or for half a second.
    HoldSync,
}

/// What the two directions know of each other.
struct Shared {
    /// The first ReadyForQuery has passed.
    is_ready: AtomicBool,
    /// A CommandComplete has passed.
    is_done: AtomicBool,
    /// It passed before the client's Sync was let through.
    was_early: AtomicBool,
}

/// One direction, cut into messages.
struct Frames {
    from: TcpStream,
    bytes: Vec<u8>,
    /// The StartupMessage has no type byte, so its length comes first.
    is_typed: bool,
}

impl Frames {
    fn new(from: TcpStream, is_typed: bool) -> Frames {
        Frames { from, bytes: Vec::new(), is_typed }
    }

    /// The next message with its header, or `None` at the end of the stream, or before a read if `is_over` says so.
    fn next(&mut self, is_over: impl Fn() -> bool) -> Option<Vec<u8>> {
        let mut chunk = [0u8; 16384];
        loop {
            let start = if self.is_typed { 1 } else { 0 };
            if self.bytes.len() >= start + 4 {
                let field = &self.bytes[start..start + 4];
                let size = start + u32::from_be_bytes([field[0], field[1], field[2], field[3]]) as usize;
                if self.bytes.len() >= size {
                    let rest = self.bytes.split_off(size);
                    self.is_typed = true;
                    return Some(std::mem::replace(&mut self.bytes, rest));
                }
            }
            if is_over() {
                return None;
            }
            match self.from.read(&mut chunk) {
                Ok(count) if count > 0 => self.bytes.extend_from_slice(&chunk[..count]),
                _ => return None,
            }
        }
    }
}

/// A message of the server: the type, the length, and the body.
fn message(kind: u8, body: &[u8]) -> Vec<u8> {
    let mut out = vec![kind];
    out.extend_from_slice(&(body.len() as u32 + 4).to_be_bytes());
    out.extend_from_slice(body);
    out
}

/// An authentication request: its code, and what follows.
fn request(code: u32, rest: &[u8]) -> Vec<u8> {
    let mut body = code.to_be_bytes().to_vec();
    body.extend_from_slice(rest);
    message(b'R', &body)
}

const SASL: &[u8] = b"SCRAM-SHA-256\0\0";

/// The code of an authentication request: 10, 11 and 12 are the three steps of SASL, and 0 is the end.
fn code_of(frame: &[u8]) -> Option<u32> {
    if frame.len() < 9 || frame[0] != b'R' {
        return None;
    }
    Some(u32::from_be_bytes([frame[5], frame[6], frame[7], frame[8]]))
}

/// Another character in place of the one at `at`.
fn changed(mut frame: Vec<u8>, at: usize) -> Vec<u8> {
    frame[at] = if frame[at] == b'A' { b'B' } else { b'A' };
    frame
}

/// What goes to the client in place of one message, and whether the connection ends there.
fn edited(plan: Plan, is_first: bool, is_ready: bool, frame: Vec<u8>) -> (Vec<u8>, bool) {
    let code = code_of(&frame);
    let kind = frame[0];
    let out = match plan {
        // `v=` or `r=` starts after the type, the length and the code.
        Plan::ChangeSignature if code == Some(12) => changed(frame, 11),
        Plan::ChangeNonce if code == Some(11) => changed(frame, 11),
        Plan::DropSignature if code == Some(12) => Vec::new(),
        Plan::SignatureIsError if code == Some(12) => request(12, b"e=other-error"),
        Plan::OkAtOnce if code == Some(10) => [frame, request(0, b"")].concat(),
        Plan::AskAgain if code == Some(12) => [frame, request(10, SASL)].concat(),
        Plan::Flood if is_first => message(b'N', b"SNOTICE\0Mhello\0\0").repeat(300),
        Plan::RowFirst if is_first => vec![b'D', 0, 0, 0, 6],
        Plan::ReadyInTransaction if kind == b'Z' && !is_ready => message(b'Z', b"T"),
        Plan::NewsAfterReady if kind == b'Z' => [frame, message(b'S', b"pglive.news\0yes\0")].concat(),
        Plan::CloseInHeader if is_ready => return (frame[..3].to_vec(), true),
        Plan::CloseInBody if is_ready => return (frame[..frame.len() - 1].to_vec(), true),
        _ => frame,
    };
    (out, false)
}

/// Sends the bytes at once, or each alone after a pause.
fn send(to: &mut TcpStream, bytes: &[u8], pause: Option<Duration>) -> bool {
    let Some(pause) = pause else {
        return to.write_all(bytes).is_ok();
    };
    for byte in bytes {
        thread::sleep(pause);
        if to.write_all(&[*byte]).is_err() {
            return false;
        }
    }
    true
}

fn pause_of(plan: Plan, is_ready: bool) -> Option<Duration> {
    match plan {
        Plan::OneByte => Some(Duration::from_micros(50)),
        Plan::SlowLogin if !is_ready => Some(Duration::from_millis(100)),
        Plan::SlowAnswer if is_ready => Some(Duration::from_millis(100)),
        _ => None,
    }
}

fn from_server(plan: Plan, from: TcpStream, mut to: TcpStream, shared: &Shared) {
    let _ = to.set_nodelay(true);
    let mut frames = Frames::new(from, true);
    let mut is_first = true;
    while let Some(frame) = frames.next(|| false) {
        let is_ready = shared.is_ready.load(Ordering::SeqCst);
        let kind = frame[0];
        let (out, is_over) = edited(plan, is_first, is_ready, frame);
        if kind == b'Z' {
            shared.is_ready.store(true, Ordering::SeqCst);
        }
        if !send(&mut to, &out, pause_of(plan, is_ready)) || is_over {
            break;
        }
        if kind == b'C' {
            shared.is_done.store(true, Ordering::SeqCst);
        }
        is_first = false;
    }
    let _ = to.shutdown(Shutdown::Both);
    let _ = frames.from.shutdown(Shutdown::Both);
}

/// Waits for a CommandComplete, but not for long.
fn hold(shared: &Shared) {
    let start = Instant::now();
    while start.elapsed() < Duration::from_millis(500) {
        if shared.is_done.load(Ordering::SeqCst) {
            shared.was_early.store(true, Ordering::SeqCst);
            return;
        }
        thread::sleep(Duration::from_millis(5));
    }
}

fn from_client(plan: Plan, from: TcpStream, mut to: TcpStream, shared: &Shared) {
    let mut frames = Frames::new(from, false);
    let is_deaf = || plan == Plan::StopReading && shared.is_ready.load(Ordering::SeqCst);
    while let Some(frame) = frames.next(is_deaf) {
        if plan == Plan::HoldSync && frame == pgwire::SYNC {
            hold(shared);
        }
        if to.write_all(&frame).is_err() {
            break;
        }
    }
    if is_deaf() {
        // Longer than the client's timeout.
        thread::sleep(Duration::from_secs(2));
    }
    let _ = to.shutdown(Shutdown::Both);
    let _ = frames.from.shutdown(Shutdown::Both);
}

pub struct Relay {
    pub address: String,
    shared: Arc<Shared>,
    work: JoinHandle<()>,
}

impl Relay {
    /// Listens for one client, and passes its bytes on to the server.
    pub fn start(server: &Server, plan: Plan) -> Result<Relay, String> {
        let failed = |_| String::from("no relay");
        let listener = TcpListener::bind("127.0.0.1:0").map_err(failed)?;
        let address = listener.local_addr().map_err(failed)?.to_string();
        let upstream = TcpStream::connect(&server.address).map_err(failed)?;
        let back = upstream.try_clone().map_err(failed)?;
        let shared = Arc::new(Shared {
            is_ready: AtomicBool::new(false),
            is_done: AtomicBool::new(false),
            was_early: AtomicBool::new(false),
        });
        let (one, two) = (shared.clone(), shared.clone());
        let work = thread::spawn(move || {
            if let Ok((client, _)) = listener.accept() {
                if let Ok(client_back) = client.try_clone() {
                    let other = thread::spawn(move || from_client(plan, client, upstream, &one));
                    from_server(plan, back, client_back, &two);
                    let _ = other.join();
                }
            }
        });
        Ok(Relay { address, shared, work })
    }

    pub fn login(&self, server: &Server, timeout: Duration) -> (Option<Connection>, Answer) {
        let (mut connection, answer) = pgclient::login(
            &self.address,
            server.user.as_bytes(),
            server.database.as_bytes(),
            b"pglive",
            &server.password,
            timeout,
        );
        if let Some(it) = &mut connection {
            it.keep_trace();
        }
        (connection, answer)
    }

    /// Whether the answer came before the server had the client's Sync.
    pub fn was_early(&self) -> bool {
        self.shared.was_early.load(Ordering::SeqCst)
    }

    /// Waits for the relay to end, which it does when the client is gone.
    pub fn finish(self) {
        let _ = self.work.join();
    }
}

/// A session through a relay that leaves the login alone.
pub fn open_through(server: &Server, plan: Plan) -> Result<(Relay, Connection), String> {
    let relay = Relay::start(server, plan)?;
    let (connection, answer) = relay.login(server, TIMEOUT);
    match connection {
        Some(connection) => Ok((relay, connection)),
        None => Err(format!("no session through the relay: {}", crate::show::end(answer.end))),
    }
}
