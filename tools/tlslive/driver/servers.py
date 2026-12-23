"""The two servers: `openssl s_server`, and the one of gnutls_server.py. And the keys that they use."""

import fcntl
import json
import os
import random
import re
import socket
import struct
import subprocess
import sys
import termios

from process import Failed, Lines, ensure, same, wait_until

HERE = os.path.dirname(os.path.abspath(__file__))

KEYS = {
    "rsa": ["-newkey", "rsa:2048"],
    "p256": ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256"],
    "p384": ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-384"],
    "p521": ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-521"],
    "ed25519": ["-newkey", "ed25519"],
    "other": ["-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256"],
}


class Key:
    """A new private key, and a certificate for it that nobody but itself signed."""

    def __init__(self, folder, kind, name="server.example"):
        self.private, self.pem, self.der = (f"{folder}/{kind}.{end}" for end in ("key", "pem", "der"))
        subject = ["-subj", f"/CN={name}", "-addext", f"subjectAltName=DNS:{name}", "-days", "2"]
        subprocess.run(["openssl", "req", "-x509", "-nodes", "-keyout", self.private, "-out", self.pem]
                       + KEYS[kind] + subject, check=True, capture_output=True)
        subprocess.run(["openssl", "x509", "-in", self.pem, "-outform", "DER", "-out", self.der],
                       check=True, capture_output=True)


PORTS = iter(random.sample(range(20000, 32000), 4000))


def free_port():
    """Below the ports that the kernel gives to others, and never the same one twice, since scenarios run side by side."""
    while True:
        port = next(PORTS)
        try:
            with socket.create_server(("127.0.0.1", port)):
                return port
        except OSError:
            pass


def waiting(port, which):
    with open("/proc/net/tcp", encoding="ascii") as table:
        lines = [line.split() for line in list(table)[1:]]
    counts = [int(it[4].split(":")[which], 16) for it in lines if it[2].endswith(f":{port:04X}") and it[3] == "01"]
    same(len(counts), 1, "the number of connections to the port")
    return counts[0]


def unsent(port):
    """How many bytes the socket that is connected to this port has still to send, or has sent and got no answer for."""
    return waiting(port, 0)


def unread(port):
    """How many bytes wait there to be read."""
    return waiting(port, 1)


def is_listening(port):
    """From the kernel's table, since a connection to try would be the one that the server waits for."""
    with open("/proc/net/tcp", encoding="ascii") as table:
        return any(line.split()[1].endswith(f":{port:04X}") and line.split()[3] == "0A" for line in list(table)[1:])


class Record:
    """A record in the trace of s_server."""

    def __init__(self, is_sent, text):
        self.is_sent, self.text = is_sent, text
        kinds = re.findall(r"Content Type = (\w+)", text)
        self.kind = kinds[-1] if kinds else "?"
        self.is_protected = len(kinds) > 1
        size = re.search(r"Length = (\d+)", text)
        self.size = int(size.group(1)) if size else 0


class OpenSsl:
    """s_server for one connection. Its trace has each record in both directions, decrypted."""

    def __init__(self, folder, key, *options, quiet=False):
        self.port = free_port()
        self.quiet = quiet
        self.out_path, self.trace_path = f"{folder}/openssl.out", f"{folder}/openssl.trace"
        command = ["openssl", "s_server", "-accept", f"127.0.0.1:{self.port}", "-naccept", "1",
                   "-key", key.private, "-cert", key.pem, "-trace", "-msgfile", self.trace_path, *options]
        if quiet:
            command.append("-quiet")
        self.process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=open(self.out_path, "wb"), stderr=subprocess.STDOUT)
        wait_until(lambda: is_listening(self.port) or self.process.poll() is not None, "s_server")
        ensure(self.process.poll() is None, f"s_server didn't start: {self.output()[-300:]!r}")

    def output(self):
        with open(self.out_path, "rb") as it:
            return it.read()

    def wait_for(self, content, seconds=10):
        wait_until(lambda: content in self.output(), f"s_server to print {content[:60]!r}", seconds)

    def say(self, content):
        self.process.stdin.write(content)
        self.process.stdin.flush()

    def command(self, letter):
        """A line that s_server takes as a command: K and k change the keys. It has to be read alone, so this waits until
        the pipe is empty. The trace says in the end whether it was done."""
        self.say(letter.encode() + b"\n")
        wait_until(lambda: self.unread_input() == 0, f"s_server to read {letter}")

    def unread_input(self):
        return struct.unpack("i", fcntl.ioctl(self.process.stdin, termios.FIONREAD, bytes(4)))[0]

    def end(self, status=0):
        """The server ends by itself after its one connection. Its trace is whole only then."""
        try:
            came = self.process.wait(10)
        except subprocess.TimeoutExpired:
            raise Failed("s_server didn't end") from None
        same(came, status, "exit status of s_server")
        return self.records()

    def records(self):
        with open(self.trace_path, encoding="utf-8", errors="replace") as it:
            parts = re.split(r"^(Sent|Received) Record$", it.read(), flags=re.M)
        return [Record(way == "Sent", text) for way, text in zip(parts[1::2], parts[2::2])]

    def stop(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()


def messages(records, name, is_sent):
    """The records in one direction in which a message of this name begins."""
    return [it for it in records if it.is_sent == is_sent and re.search(rf"^    {name}, Length=", it.text, re.M)]


def alerts(records, is_sent):
    return [int(number) for it in records if it.is_sent == is_sent and it.kind == "Alert"
            for number in re.findall(r"description=.*\((\d+)\)", it.text)]


class GnuTls(Lines):
    """The server of gnutls_server.py. `priority` is added to TLS 1.3 alone."""

    def __init__(self, folder, key, priority="", versions="+VERS-TLS1.3", **options):
        self.log_path = f"{folder}/gnutls.log"
        everything = dict(options, cert=key.pem, key=key.private, priority=f"NORMAL:-VERS-ALL:{versions}{priority}")
        super().__init__([sys.executable, f"{HERE}/gnutls_server.py", json.dumps(everything)], self.log_path)
        words = self.hear().split()
        same(words[0], "listening", "the first line of the GnuTLS server")
        self.port, self.version = int(words[1]), words[2]

    def expect(self, line, wanted):
        same(self.ask(line), wanted, f"GnuTLS, {line[:60]}")

    def log(self):
        with open(self.log_path, encoding="utf-8", errors="replace") as it:
            return it.read()

    def end(self):
        self.process.stdin.close()
        try:
            same(self.process.wait(10), 0, "exit status of the GnuTLS server")
        except subprocess.TimeoutExpired:
            raise Failed("the GnuTLS server didn't end") from None
        return self.log()
