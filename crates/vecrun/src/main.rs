//! Test-vector runner: answers each request line from standard input with one line on standard
//! output. This is the unconfined I/O shell; the proved crates do the computing.

#![targets("x86_64-linux")]

mod aes;
mod ciphers;
mod guard;
mod keys;
mod p384_ops;
mod requests;
mod signatures;
mod text;
mod x509_ops;

use std::io::{self, BufRead, Write};

fn main() {
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    let mut line = Vec::new();
    loop {
        line.clear();
        match input.read_until(b'\n', &mut line) {
            Ok(0) => break,
            Ok(_) => {}
            Err(_) => std::process::exit(1),
        }
        if line.last() == Some(&b'\n') {
            line.pop();
        }
        let mut answer = requests::answer(&line);
        answer.push(b'\n');
        // Flushed at once, so that after a crash the caller can tell which request caused it.
        if output.write_all(&answer).is_err() || output.flush().is_err() {
            std::process::exit(1);
        }
    }
}
