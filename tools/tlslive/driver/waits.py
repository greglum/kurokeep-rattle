"""Servers that are silent or slow: each call ends at its deadline. And bytes that come one at a time."""

import socket
import time

from exchanges import RESPONSE, clean, talk
from pattern import pattern
from process import ensure, same
from refusals import hello
from relay import Relay, Script


def not_accepted(bench):
    """The queue of the listener is full, so the TCP handshake isn't answered."""
    listener = bench.keep(socket.create_server(("127.0.0.1", 0), backlog=0), "close")
    port = listener.getsockname()[1]
    for _ in range(4):
        it = bench.keep(socket.socket(), "close")
        it.setblocking(False)
        it.connect_ex(("127.0.0.1", port))
    time.sleep(0.1)
    bench.client().late(hello(port, time_ms=500), "failed timed-out", 0.5)


def silent(bench):
    script = bench.keep(Script())
    bench.client().late(hello(script.port, time_ms=500), "failed timed-out", 0.5)
    # The time was over, so nothing is said about it: the ClientHello is all that came.
    same(script.after_hello(), b"", "what the client sent after its ClientHello")


def stops_in_the_handshake(bench):
    """Before the certificates the first call ends, and after them the verdict's call."""
    key = bench.keys["p256"]
    for records, extra in ((0, 9), (1, 0), (3, 0), (3, 100), (4, 0), (5, 11)):
        server = bench.openssl(key)
        relay = bench.keep(Relay(server.port, records=records, extra=extra))
        client = bench.client()
        client.expect(f"pin {key.der}", "ok")
        if records < 4:
            client.late(hello(relay.port, time_ms=400), "failed timed-out", 0.4)
        else:
            client.expect(hello(relay.port), "judge 1")
            client.late("judge pin 400", "failed timed-out", 0.4)
        server.stop()


def stops_in_a_response(bench):
    """A record stops in its middle. The read ends in time and loses nothing: when the rest comes, so does the record."""
    key = bench.keys["p256"]
    server = bench.openssl(key, "-num_tickets", "0")
    relay = bench.keep(Relay(server.port, records=6, extra=12))
    client = bench.client()
    client.open(relay.port, key)
    server.say(RESPONSE)
    ensure(relay.held.wait(10), "nothing was held back")
    client.late("read 400", "failed timed-out", 0.4)
    client.late("read 300", "failed timed-out", 0.3)
    client.expect("over", "false")
    relay.release()
    same(client.content(len(RESPONSE)), RESPONSE, "the response")
    client.finish()
    clean(server.end())


def slow(bench):
    """A byte every 50 ms: each read brings something, and the call ends in time all the same."""
    key = bench.keys["p256"]
    server = bench.openssl(key)
    relay = bench.keep(Relay(server.port, drip=0.05))
    bench.client().late(hello(relay.port, time_ms=700), "failed timed-out", 0.7)
    server.stop()


def one_byte_at_a_time(bench):
    key = bench.keys["rsa"]
    server = bench.openssl(key, "-groups", "P-256")
    relay = bench.keep(Relay(server.port, drip=0))
    client = bench.client()
    client.open(relay.port, key)
    server.command("K")
    talk(client, server)
    clean(server.end())


def nobody_reads(bench):
    """The server stops reading, so a large write can't be done. After that the connection is closed for good."""
    key = bench.keys["p256"]
    server = bench.openssl(key, quiet=True)
    relay = bench.keep(Relay(server.port))
    client = bench.client()
    client.open(relay.port, key)
    relay.reading.clear()
    client.late("pattern 67108864 67108864 700", "failed stalled", 0.7)
    client.expect("over", "true")
    for call in ("read 10000", "write 00 10000", "update ask 10000", "close 10000"):
        client.expect(call, "failed already-over")
    server.stop()
    got = server.output()
    ensure(got == pattern(len(got)), "what the server got isn't the start of what was sent")


def quiet_link(bench):
    """Nothing comes for a while, many times, and then everything still works."""
    key = bench.keys["p256"]
    server = bench.gnutls(key, tickets=True)
    client = bench.client()
    client.open(server.port, key)
    ensure(server.hear().startswith("handshake ok"), "the handshake failed")
    for _ in range(5):
        client.late("read 100", "failed timed-out", 0.1)
    server.expect(f"send {RESPONSE.hex()}", "ok")
    same(client.content(len(RESPONSE)), RESPONSE, "the response")
    client.expect("close 10000", "ok")
    server.expect("bye write", "ok")
    client.expect("read 10000", "closed")


SCENARIOS = [
    ("connection_not_accepted", not_accepted),
    ("server_says_nothing", silent),
    ("server_stops_in_the_handshake", stops_in_the_handshake),
    ("server_stops_in_a_response", stops_in_a_response),
    ("server_sends_slowly", slow),
    ("one_byte_at_a_time", one_byte_at_a_time),
    ("server_does_not_read", nobody_reads),
    ("quiet_link", quiet_link),
]
