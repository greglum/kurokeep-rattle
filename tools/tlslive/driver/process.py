"""Programs that are run by a scenario, and the client among them."""

import queue
import subprocess
import threading
import time


# How much later than its deadline a call may end, in seconds, but for the time in which the client got no processor.
SLACK = 0.3


class Failed(Exception):
    """A scenario didn't go as it should."""


def ensure(is_so, why):
    if not is_so:
        raise Failed(why)


def same(came, wanted, what):
    if came != wanted:
        raise Failed(f"{what}: expected {str(wanted)[:300]!r}, got {str(came)[:300]!r}")


def wait_until(is_so, what, seconds=10):
    end = time.monotonic() + seconds
    while not is_so():
        ensure(time.monotonic() < end, f"waited {seconds} s for {what}")
        time.sleep(0.005)


class Lines:
    """A program that answers lines with lines."""

    def __init__(self, command, log):
        self.process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=open(log, "wb"), text=True, bufsize=1)
        self.answers = queue.Queue()
        threading.Thread(target=self.follow, daemon=True).start()

    def follow(self):
        for line in self.process.stdout:
            self.answers.put(line.rstrip("\n"))
        self.answers.put(None)

    def tell(self, line):
        self.process.stdin.write(line + "\n")
        self.process.stdin.flush()

    def hear(self, seconds=20):
        try:
            answer = self.answers.get(timeout=seconds)
        except queue.Empty:
            raise Failed(f"no answer within {seconds} s") from None
        ensure(answer is not None, "the program ended")
        return answer

    def ask(self, line, seconds=20):
        self.tell(line)
        return self.hear(seconds)

    def stop(self):
        """Only this program is stopped."""
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()


class Client(Lines):
    """The program in ../client. Each answer is compared as text."""

    def __init__(self, program, log):
        super().__init__([program], log)

    def expect(self, line, wanted, seconds=20):
        same(self.ask(line, seconds), wanted, line[:80])

    def late(self, line, wanted, allowed):
        """The call ends this way, at its deadline: not before it, and not much later.

        The client itself measures how long the call took. So the time to start the client doesn't count, which on a busy machine can be
        seconds by itself. It also says for how much of that it was ready to run and got no processor. No program can end a call
        while it doesn't run, so that time is taken off the upper bound, and off no other one. The kernel may wake a waiting read up
        to one of its ticks early, which is less than 10 ms.
        """
        self.expect(line, wanted)
        took, waited = (int(it) / 1e6 for it in self.ask("took").split()[1:])
        ensure(allowed - 0.01 <= took and took - waited <= allowed + SLACK,
               f"{line[:60]}: took {took:.3f} s, of which {waited:.3f} s without a processor, not {allowed} s")

    def begin(self, port, key, name="server.example", protocols="-", session="fresh", time_ms=10000):
        """Everything up to the verdict."""
        self.expect(f"pin {key.der}", "ok")
        self.expect(f"connect 127.0.0.1:{port} {name} {protocols} {session} {time_ms}", "judge 1")

    def open(self, port, key, chosen="-", **options):
        self.begin(port, key, **options)
        self.expect("judge pin 10000", f"open {chosen}")

    def content(self, count):
        """So many bytes, from as many reads as it takes."""
        out = b""
        while len(out) < count:
            answer = self.ask("read 10000")
            ensure(answer.startswith("content "), f"read: {answer}")
            out += bytes.fromhex(answer.split()[1])
        return out

    def finish(self):
        """A clean close in both directions, and the certificate is kept until the end."""
        self.expect("close 10000", "ok")
        self.expect("read 10000", "closed")
        self.expect("read 10000", "closed")
        self.expect("write 00 10000", "failed shut")
        self.expect("write - 10000", "failed shut")
        self.expect("over", "false")
