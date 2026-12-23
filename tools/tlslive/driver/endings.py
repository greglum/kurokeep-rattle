"""Alerts, closes and resets in the middle of data, and floods of records that carry nothing."""

import time

from exchanges import REQUEST, RESPONSE
from pattern import pattern
from process import ensure, same, wait_until
from relay import Relay
from servers import unsent

FATAL, WARNING = 2, 1
INTERNAL_ERROR, USER_CANCELED = 80, 90


def opened(bench, port=None, **options):
    key = bench.keys["p256"]
    server = bench.gnutls(key, **options)
    client = bench.client()
    client.open(port(server) if port else server.port, key)
    ensure(server.hear().startswith("handshake ok"), "the handshake failed")
    return server, client


def both_talk(bench, server, client):
    client.expect(f"write {REQUEST.hex()} 10000", "ok")
    server.expect(f"receive {len(REQUEST)}", f"ok {len(REQUEST)} {bench.digest(REQUEST)}")
    server.expect(f"send {RESPONSE.hex()}", "ok")
    same(client.content(len(RESPONSE)), RESPONSE, "the response")


def fatal_alert(bench):
    """What came before the alert is given to the caller first."""
    server, client = opened(bench)
    server.expect("pattern 40000", "ok")
    server.expect(f"alert {FATAL} {INTERNAL_ERROR}", "ok")
    same(client.content(40000), pattern(40000), "the data before the alert")
    client.expect("read 10000", "failed theirs 80")
    client.expect("over", "true")
    for call in ("read 10000", "write 00 10000", "write - 10000", "update ask 10000", "close 10000", "read 0"):
        client.expect(call, "failed already-over")


def canceled(bench):
    """RFC 8446, section 6.1: user_canceled is no end by itself. A close_notify comes after it."""
    server, client = opened(bench)
    server.expect(f"send {RESPONSE.hex()}", "ok")
    server.expect(f"alert {WARNING} {USER_CANCELED}", "ok")
    server.expect(f"send {RESPONSE.hex()}", "ok")
    same(client.content(2 * len(RESPONSE)), 2 * RESPONSE, "the data around the alert")
    server.expect(f"alert {WARNING} {USER_CANCELED}", "ok")
    server.expect("bye write", "ok")
    client.expect("read 10000", "closed")
    client.expect("close 10000", "ok")


def client_closes_first(bench):
    """The server still sends after it got the client's close_notify, and all of it is read."""
    server, client = opened(bench)
    client.expect("close 10000", "ok")
    server.expect("receive 1", f"closed 0 {bench.digest(b'')}")
    client.expect("write 00 10000", "failed shut")
    client.expect("write - 10000", "failed shut")
    server.expect("pattern 100000", "ok")
    same(client.content(100000), pattern(100000), "the data after the close")
    server.expect("bye write", "ok")
    client.expect("read 10000", "closed")
    client.expect("over", "false")


def server_closes_first(bench):
    """The client still sends after it read the server's close_notify."""
    server, client = opened(bench)
    server.expect("bye write", "ok")
    client.expect("read 10000", "closed")
    client.expect("pattern 100000 30000 10000", "ok")
    server.expect("receive 100000", f"ok 100000 {bench.pattern_digest(100000)}")
    client.expect("update quiet 10000", "ok")
    client.expect(f"write {REQUEST.hex()} 10000", "ok")
    server.expect(f"receive {len(REQUEST)}", f"ok {len(REQUEST)} {bench.digest(REQUEST)}")
    client.expect("read 10000", "closed")
    client.expect("close 10000", "ok")
    server.expect("receive 1", f"closed 0 {bench.digest(b'')}")


def empty_write(bench):
    """It sends no record, and is refused after a close like any other write."""
    server, client = opened(bench)
    client.expect("write - 10000", "ok")
    client.expect("write - 0", "failed zero-timeout")
    both_talk(bench, server, client)
    client.expect("close 10000", "ok")
    client.expect("write - 10000", "failed shut")
    server.expect("bye write", "ok")
    client.expect("read 10000", "closed")
    server.end()


def fills_up(port):
    """Waits until the client can send no more: then what waits in its socket stays the same."""
    seen = [0]

    def is_full():
        time.sleep(0.1)
        seen.append(unsent(port))
        return seen[-1] > 0 and seen[-3:] == [seen[-1]] * 3

    wait_until(is_full, "the client to fill the connection")


def reset_during_a_write(bench):
    """The server stops reading, and the connection is reset while the client still has much to send."""
    relays = []

    def between(server):
        relays.append(bench.keep(Relay(server.port)))
        return relays[0].port

    _, client = opened(bench, between)
    relays[0].reading.clear()
    client.tell("pattern 67108864 67108864 10000")
    fills_up(relays[0].port)
    relays[0].reset()
    same(client.hear(), "failed write-failed", "the write")
    client.expect("over", "true")
    client.expect("read 10000", "failed already-over")


def stalled_reply(bench):
    """The server asks for new keys again and again, and reads none of the answers. `read` has to send them, so in the end one
    of them can't go out, and that ends the connection, though the call only reads."""
    relays = []

    def between(server):
        relays.append(bench.keep(Relay(server.port, narrow=True)))
        return relays[0].port

    server, client = opened(bench, between)
    relays[0].reading.clear()
    server.tell("updates 1000000 ask 78")
    answer = client.ask("collect 1000000 1000")
    ensure(answer.startswith("failed stalled after "), f"collect: {answer}")
    ensure(int(answer.split()[-1]) > 0, "the first answer didn't go out")
    client.expect("over", "true")
    client.expect("read 10000", "failed already-over")


def empty_records(bench):
    """32 records of application data without any are allowed one after the other, and the count begins again after data."""
    server, client = opened(bench)
    for _ in range(3):
        server.expect("empty 32", "ok")
        server.expect(f"send {RESPONSE.hex()}", "ok")
        same(client.content(len(RESPONSE)), RESPONSE, "the data after empty records")
    server.expect("empty 33", "ok")
    client.expect("read 10000", "failed ours 10")
    client.expect("over", "true")


def key_updates(bench):
    """8 KeyUpdates are allowed without data after them, whether or not they ask for an answer."""
    for how in ("quiet", "ask"):
        server, client = opened(bench)
        for _ in range(2):
            server.expect(f"updates 8 {how}", "ok")
            server.expect(f"send {RESPONSE.hex()}", "ok")
            same(client.content(len(RESPONSE)), RESPONSE, "the data after 8 KeyUpdates")
        server.expect(f"updates 9 {how}", "ok")
        client.expect("read 10000", "failed ours 10")
        client.expect("over", "true")


SCENARIOS = [
    ("fatal_alert_in_the_middle_of_data", fatal_alert),
    ("user_canceled_in_the_middle_of_data", canceled),
    ("client_closes_first", client_closes_first),
    ("server_closes_first", server_closes_first),
    ("empty_write", empty_write),
    ("reset_during_a_large_write", reset_during_a_write),
    ("stalled_answer_to_a_key_update", stalled_reply),
    ("flood_of_empty_records", empty_records),
    ("flood_of_key_updates", key_updates),
]
