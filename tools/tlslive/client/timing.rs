//! How long a command took, as this process saw it.

use std::time::{Duration, Instant};

/// How long this thread could have run so far, but got no processor. The kernel counts that, in nanoseconds, as the second number
/// in this file.
fn unscheduled() -> Duration {
    let text = std::fs::read_to_string("/proc/thread-self/schedstat").unwrap_or_default();
    let count = text.split_whitespace().nth(1).and_then(|it| it.parse::<u64>().ok());
    Duration::from_nanos(count.unwrap_or(0))
}

pub struct Watch {
    start: Instant,
    before: Duration,
}

impl Watch {
    pub fn new() -> Watch {
        let before = unscheduled();
        Watch { start: Instant::now(), before }
    }

    /// The time since `new`, and how much of it this process waited for a processor.
    pub fn stop(&self) -> (Duration, Duration) {
        let took = self.start.elapsed();
        (took, unscheduled().saturating_sub(self.before))
    }
}
