//! The client of the live check. It takes commands from standard input, one on each line, does them with `tlslink`, and
//! answers each with one line. The scenarios are in ../driver, which runs this against servers.
//!
//! See `commands` for what it understands.

#![targets("x86_64-linux")]

mod commands;
mod show;
mod timing;

use commands::Client;
use std::io::{self, BufRead, Write};

fn main() {
    let mut input = io::stdin().lock();
    let mut output = io::stdout().lock();
    let mut client = Client::new();
    let mut line = String::new();
    loop {
        line.clear();
        match input.read_line(&mut line) {
            Ok(0) => break,
            Ok(_) => {}
            Err(_) => std::process::exit(1),
        }
        let words: Vec<&str> = line.split_whitespace().collect();
        let answer = client.run(&words);
        if writeln!(output, "{answer}").is_err() || output.flush().is_err() {
            std::process::exit(1);
        }
    }
}
