//! Somebody between the store and the server, who does one harm at one place.
//!
//! The store sends one batch and then reads its answer. So the messages up to a Sync or a Query are one step, and the
//! place is the number of a step after the login. Step 0 sets the session up, and step 1 is the first batch of a job.

use crate::base::{Place, ask};
use std::io::{Read, Write};
use std::net::{Shutdown, TcpListener, TcpStream};
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::thread;
use std::time::{Duration, Instant};

/// How long a step is on its way after its sender is gone.
const LATE: Duration = Duration::from_millis(150);
/// Longer than `Settings::server_wait` in the scenario that uses `Stall`.
const STALL: Duration = Duration::from_millis(900);

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Harm {
    /// The connection ends before the server gets the step.
    Cut,
    /// The server does the step, and its answer is lost with the connection.
    Unheard,
    /// The connection ends for the store at once. The server gets the step a while later, and does it.
    Late,
    /// The server process of the session is ended before it gets the step.
    Terminate,
    /// The same, right after it was sent the step.
    TerminateAfter,
    /// The step comes so late that the server has given the transaction up.
    Stall,
    /// The step waits until the scenario calls `go_on`. Nothing is lost.
    Pause,
    /// The whole server is killed before it gets the step.
    Crash,
    /// The server does the step, and is killed before the store hears of it.
    CrashUnheard,
    /// The whole server is killed right after it was sent the step.
    CrashAfter,
}

struct Shared {
    place: Place,
    harm: Harm,
    step: usize,
    /// Whether the harm has begun. It comes only once, so what the store does then goes well.
    begun: AtomicBool,
    /// Whether the harm is done, and all that it holds back has arrived.
    over: AtomicBool,
    go_on: AtomicBool,
}

pub struct Relay {
    pub address: String,
    shared: Arc<Shared>,
}

/// One connection of the store.
struct Link {
    client: TcpStream,
    server: TcpStream,
    /// The process id of the session.
    process: AtomicU32,
    /// The store hears nothing more.
    mute: AtomicBool,
    /// A step was answered, or the server is gone, while `mute` was set.
    answered: AtomicBool,
}

impl Relay {
    pub fn start(place: &Place, harm: Harm, step: usize) -> Result<Relay, String> {
        let listener = TcpListener::bind("127.0.0.1:0").map_err(|_| "no port for the relay".to_string())?;
        let port = listener.local_addr().map_err(|_| "no address for the relay".to_string())?.port();
        let shared = Arc::new(Shared {
            place: place.clone(),
            harm,
            step,
            begun: AtomicBool::new(false),
            over: AtomicBool::new(false),
            go_on: AtomicBool::new(false),
        });
        let inner = shared.clone();
        // This thread lives as long as the program.
        thread::spawn(move || {
            while let Ok((client, _)) = listener.accept() {
                let shared = inner.clone();
                thread::spawn(move || connect(client, shared));
            }
        });
        Ok(Relay { address: format!("127.0.0.1:{port}"), shared })
    }

    pub fn go_on(&self) {
        self.shared.go_on.store(true, Ordering::SeqCst);
    }

    /// Waits until the step has come.
    pub fn await_step(&self) -> Result<(), String> {
        wait_for(&self.shared.begun, "the step never came")
    }

    pub fn await_over(&self) -> Result<(), String> {
        wait_for(&self.shared.over, "the harm did not end")
    }
}

fn wait_for(flag: &AtomicBool, what: &str) -> Result<(), String> {
    let start = Instant::now();
    while !flag.load(Ordering::SeqCst) {
        if start.elapsed() > Duration::from_secs(20) {
            return Err(what.to_string());
        }
        thread::sleep(Duration::from_millis(1));
    }
    Ok(())
}

fn connect(client: TcpStream, shared: Arc<Shared>) {
    let Ok(server) = TcpStream::connect(&shared.place.address) else {
        let _ = client.shutdown(Shutdown::Both);
        return;
    };
    let _ = client.set_nodelay(true);
    let _ = server.set_nodelay(true);
    let link = Arc::new(Link {
        client,
        server,
        process: AtomicU32::new(0),
        mute: AtomicBool::new(false),
        answered: AtomicBool::new(false),
    });
    let back = link.clone();
    thread::spawn(move || down(&back));
    up(&link, &shared);
    link.end();
}

impl Link {
    fn end(&self) {
        let _ = self.client.shutdown(Shutdown::Both);
        let _ = self.server.shutdown(Shutdown::Both);
    }

    fn send(&self, bytes: &[u8]) -> bool {
        (&self.server).write_all(bytes).is_ok()
    }

    /// Sends the step, and waits until the server has done it. The store hears nothing.
    fn send_unheard(&self, bytes: &[u8]) {
        self.mute.store(true, Ordering::SeqCst);
        if self.send(bytes) {
            let _ = wait_for(&self.answered, "");
        }
    }
}

/// One message: its type, unless it is the first of a client, its length and its body.
fn message(mut from: &TcpStream, has_type: bool) -> Option<Vec<u8>> {
    let before = if has_type { 1 } else { 0 };
    let mut out = vec![0u8; before + 4];
    from.read_exact(&mut out).ok()?;
    let length = u32::from_be_bytes([out[before], out[before + 1], out[before + 2], out[before + 3]]) as usize;
    if length < 4 || length > 100_000_000 {
        return None;
    }
    let mut body = vec![0u8; length - 4];
    from.read_exact(&mut body).ok()?;
    out.extend_from_slice(&body);
    Some(out)
}

/// From the server to the store.
fn down(link: &Link) {
    while let Some(message) = message(&link.server, true) {
        if message[0] == b'K' && message.len() >= 9 {
            let process = u32::from_be_bytes([message[5], message[6], message[7], message[8]]);
            link.process.store(process, Ordering::SeqCst);
        }
        if link.mute.load(Ordering::SeqCst) {
            if message[0] == b'Z' {
                link.answered.store(true, Ordering::SeqCst);
            }
        } else if (&link.client).write_all(&message).is_err() {
            break;
        }
    }
    link.answered.store(true, Ordering::SeqCst);
    // What the server said last has been passed on. The store sees the end of the connection after it.
    let _ = link.client.shutdown(Shutdown::Both);
}

/// From the store to the server.
fn up(link: &Link, shared: &Shared) {
    let Some(first) = message(&link.client, false) else { return };
    if !link.send(&first) {
        return;
    }
    let mut steps = 0;
    let mut step: Vec<u8> = Vec::new();
    while let Some(message) = message(&link.client, true) {
        step.extend_from_slice(&message);
        match message[0] {
            b'S' | b'Q' => {
                let is_here = steps == shared.step && !shared.begun.swap(true, Ordering::SeqCst);
                if is_here {
                    let goes_on = harm(link, shared, &step);
                    shared.over.store(true, Ordering::SeqCst);
                    if !goes_on {
                        return;
                    }
                } else if !link.send(&step) {
                    return;
                }
                steps += 1;
                step.clear();
            }
            b'p' | b'X' => {
                if !link.send(&step) {
                    return;
                }
                step.clear();
            }
            _ => {}
        }
    }
}

/// Does the harm. False if the connection is over.
fn harm(link: &Link, shared: &Shared, step: &[u8]) -> bool {
    match shared.harm {
        Harm::Cut => false,
        Harm::Unheard => {
            link.send_unheard(step);
            false
        }
        Harm::Late => {
            link.mute.store(true, Ordering::SeqCst);
            let _ = link.client.shutdown(Shutdown::Both);
            thread::sleep(LATE);
            link.send_unheard(step);
            false
        }
        Harm::Terminate => {
            terminate(link, shared);
            link.send(step)
        }
        Harm::TerminateAfter => {
            let sent = link.send(step);
            terminate(link, shared);
            sent
        }
        Harm::Stall => {
            thread::sleep(STALL);
            link.send(step)
        }
        Harm::Pause => {
            let _ = wait_for(&shared.go_on, "");
            link.send(step)
        }
        Harm::Crash => {
            crash(&shared.place);
            false
        }
        Harm::CrashUnheard => {
            link.send_unheard(step);
            crash(&shared.place);
            false
        }
        Harm::CrashAfter => {
            link.send(step);
            crash(&shared.place);
            false
        }
    }
}

fn terminate(link: &Link, shared: &Shared) {
    let process = link.process.load(Ordering::SeqCst);
    if let Ok(mut session) = shared.place.open("postgres") {
        let _ = ask(&mut session, &format!("SELECT pg_terminate_backend({process}, 5000)"));
    }
}

/// Kills the server as an immediate stop does: nothing is written out, and it has to recover from its log. The
/// container starts it again.
fn crash(place: &Place) {
    if let Ok(mut session) = place.open("postgres") {
        let _ = ask(&mut session, "COPY (SELECT 1) TO PROGRAM 'kill -QUIT $(head -n 1 \"$PGDATA/postmaster.pid\")'");
        // The session ends with the server.
        while ask(&mut session, "SELECT 1").is_ok() {
            thread::sleep(Duration::from_millis(5));
        }
    }
}

/// Waits until the server takes sessions again.
pub fn await_server(place: &Place) -> Result<(), String> {
    let start = Instant::now();
    while start.elapsed() < Duration::from_secs(30) {
        if let Ok(mut session) = place.open("postgres") {
            if ask(&mut session, "SELECT 1").is_ok() {
                return Ok(());
            }
        }
        thread::sleep(Duration::from_millis(20));
    }
    Err("the server did not come back".to_string())
}
