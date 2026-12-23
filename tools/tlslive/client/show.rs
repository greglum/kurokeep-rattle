//! Failures as words, for the driver to compare.

use handshake::{Ending, StartFault};
use tlslink::Failure;

fn ending(ending: Ending) -> String {
    match ending {
        // The second byte of the alert is its number.
        Ending::Ours(alert) => format!("ours {}", tls13::alert(alert)[1]),
        Ending::Theirs(number) => format!("theirs {number}"),
        Ending::Truncated => String::from("truncated"),
        Ending::Canceled => String::from("canceled"),
    }
}

fn fault(fault: StartFault) -> &'static str {
    match fault {
        StartFault::BadName => "bad-name",
        StartFault::BadProtocol => "bad-protocol",
        StartFault::BadSessionId => "bad-session-id",
        StartFault::BadKey => "bad-key",
        StartFault::BadLimits => "bad-limits",
    }
}

pub fn failure(failure: Failure) -> String {
    let words = match failure {
        Failure::ZeroTimeout => String::from("zero-timeout"),
        Failure::NoClock => String::from("no-clock"),
        Failure::NoRandomness => String::from("no-randomness"),
        Failure::BadHello(why) => format!("bad-hello {}", fault(why)),
        Failure::NotConnected => String::from("not-connected"),
        Failure::TimeoutRefused => String::from("timeout-refused"),
        Failure::TimedOut => String::from("timed-out"),
        Failure::Stalled => String::from("stalled"),
        Failure::ReadFailed => String::from("read-failed"),
        Failure::WriteFailed => String::from("write-failed"),
        Failure::LeafUnread => String::from("leaf-unread"),
        Failure::Ended(how) => ending(how),
        Failure::Shut => String::from("shut"),
        Failure::AlreadyOver => String::from("already-over"),
        Failure::Stuck => String::from("stuck"),
        Failure::Unexpected => String::from("unexpected"),
    };
    format!("failed {words}")
}

pub fn hex(bytes: &[u8]) -> String {
    String::from_utf8(hex::encode(bytes)).unwrap_or_default()
}
