"""After the handshake: much data in records of many sizes, KeyUpdate in both directions, and session tickets."""

import re
import threading

from exchanges import REQUEST, clean, talk
from pattern import pattern
from process import ensure, same, wait_until
from relay import Relay
from servers import alerts, messages, unread

MANY = 4 * 1024 * 1024


def content_sizes(records, is_sent):
    """The sizes of the records with application data, without the type and the tag."""
    return [it.size - 17 for it in records if it.is_sent == is_sent and it.kind == "ApplicationData"]


def collected(bench, client, count):
    answer = client.ask(f"collect {count} 10000", 60)
    words = answer.split()
    same(words[:3], ["collected", str(count), bench.digest(pattern(count))], "what the client collected")
    return int(words[3])


def openssl_large(options, largest):
    """4 MiB to the client, then 4 MiB from it, and the records have the sizes that were asked for."""
    def run(bench):
        key = bench.keys["p256"]
        server = bench.openssl(key, *options, quiet=True)
        client = bench.client()
        client.open(server.port, key)
        feeder = threading.Thread(target=server.say, args=(pattern(MANY),), daemon=True)
        feeder.start()
        collected(bench, client, MANY)
        feeder.join()
        client.expect(f"pattern {MANY} 1000000 10000", "ok", 60)
        wait_until(lambda: len(server.output()) >= MANY, "s_server to print everything", 30)
        client.finish()
        records = server.end()
        clean(records)
        ensure(server.output() == pattern(MANY), "what the server got differs")
        sizes = content_sizes(records, True)
        same((sum(sizes) if "-record_padding" not in options else MANY, max(sizes)), (MANY, largest), "sizes from the server")
        came = content_sizes(records, False)
        same((sum(came), max(came)), (MANY, 16384), "sizes from the client")
    return run


def openssl_in_turns(bench):
    """64 pieces of 64 KiB in each direction, one after the other."""
    key = bench.keys["p256"]
    server = bench.openssl(key, quiet=True)
    client = bench.client()
    client.open(server.port, key)
    for turn in range(1, 65):
        client.expect("pattern 65536 65536 10000", "ok")
        wait_until(lambda: len(server.output()) >= turn * 65536, "s_server to print a piece")
        server.say(pattern(65536))
        collected(bench, client, 65536)
    client.finish()
    clean(server.end())
    ensure(server.output() == pattern(65536) * 64, "what the server got differs")


def openssl_small_writes(bench):
    """3000 writes of 7 bytes are 3000 records."""
    key = bench.keys["p256"]
    server = bench.openssl(key, quiet=True)
    client = bench.client()
    client.open(server.port, key)
    client.expect("pattern 21000 7 10000", "ok", 60)
    wait_until(lambda: len(server.output()) >= 21000, "s_server to print everything")
    client.finish()
    records = server.end()
    clean(records)
    ensure(server.output() == pattern(21000), "what the server got differs")
    same(content_sizes(records, False), [7] * 3000, "sizes from the client")


def gnutls_large(piece, pad):
    """The same with GnuTLS. The padding of records is taken off by the client."""
    def run(bench):
        key = bench.keys["p256"]
        server = bench.gnutls(key, tickets=True, piece=piece, pad=pad)
        client = bench.client()
        client.open(server.port, key)
        ensure(server.hear().startswith("handshake ok"), "the handshake failed")
        server.tell(f"pattern {MANY}")
        reads = collected(bench, client, MANY)
        same(server.hear(), "ok", "GnuTLS, sending")
        same(reads, -(-MANY // piece), "the number of records")
        server.tell(f"receive {MANY}")
        client.expect(f"pattern {MANY} 1000000 10000", "ok", 60)
        same(server.hear(60), f"ok {MANY} {bench.digest(pattern(MANY))}", "what GnuTLS got")
        client.expect("close 10000", "ok")
        server.expect("bye write", "ok")
        client.expect("read 10000", "closed")
    return run


# ---- KeyUpdate

def openssl_server_updates(bench):
    """K asks for an answer and k doesn't. Data goes both ways after each one."""
    key = bench.keys["p256"]
    server = bench.openssl(key)
    client = bench.client()
    client.open(server.port, key)
    for turn, letter in enumerate("KkKKk"):
        server.command(letter)
        there, back = f"5 to client {turn}\n".encode(), f"to server {turn}\n".encode()
        server.say(there)
        same(client.content(len(there)), there, f"data after {letter}")
        client.expect(f"write {back.hex()} 10000", "ok")
        server.wait_for(back)
    talk(client, server)
    records = server.end()
    clean(records)
    same(updates(records, True), [1, 0, 1, 1, 0], "KeyUpdates from the server")
    same(updates(records, False), [0, 0, 0], "KeyUpdates from the client")


def updates(records, is_sent):
    """What each KeyUpdate in this direction says: 1 asks for an answer."""
    return [int(re.search(r"update_\w+ \((\d)\)", it.text).group(1)) for it in messages(records, "KeyUpdate", is_sent)]


def openssl_client_updates(bench):
    key = bench.keys["p256"]
    server = bench.openssl(key)
    client = bench.client()
    client.open(server.port, key)
    for turn, how in enumerate(["ask", "quiet", "ask", "ask"]):
        client.expect(f"update {how} 10000", "ok")
        there, back = f"5 to client {turn}\n".encode(), f"to server {turn}\n".encode()
        client.expect(f"write {back.hex()} 10000", "ok")
        server.wait_for(back)
        server.say(there)
        same(client.content(len(there)), there, f"data after {how}")
    talk(client, server)
    records = server.end()
    clean(records)
    same(updates(records, False), [1, 0, 1, 1], "KeyUpdates from the client")
    same(updates(records, True), [0, 0, 0], "KeyUpdates from the server")


def openssl_both_update(bench):
    """Both ask at the same time, so that each request crosses the other one."""
    key = bench.keys["p256"]
    server = bench.openssl(key)
    client = bench.client()
    client.open(server.port, key)
    server.command("K")
    client.expect("update ask 10000", "ok")
    client.expect(f"write {b'crossed'.hex()} 10000", "ok")
    server.wait_for(b"crossed")
    talk(client, server)
    records = server.end()
    clean(records)
    same((updates(records, True), sorted(updates(records, False))), ([1, 0], [0, 1]), "KeyUpdates")


def gnutls_updates(bench):
    key = bench.keys["p256"]
    server = bench.gnutls(key)
    client = bench.client()
    client.open(server.port, key)
    ensure(server.hear().startswith("handshake ok"), "the handshake failed")
    for turn in range(3):
        text = f"turn {turn}".encode()
        good = f"ok {len(text)} {bench.digest(text)}"
        for asks in ("server", "client"):
            if asks == "server":
                server.expect("update ask", "ok")
            else:
                client.expect("update ask 10000", "ok")
                client.expect(f"write {text.hex()} 10000", "ok")
                server.expect(f"receive {len(text)}", good)
            server.expect(f"send {text.hex()}", "ok")
            same(client.content(len(text)), text, f"data after the {asks} asked")
            client.expect(f"write {text.hex()} 10000", "ok")
            server.expect(f"receive {len(text)}", good)
    client.expect("close 10000", "ok")
    log = server.end()
    same(log.count("received TLS 1.3 key update (1)"), 3, "requests that GnuTLS received")
    same(log.count("received TLS 1.3 key update (0)"), 3, "answers that GnuTLS received")


# ---- Data that comes with the end of the server's flight

def data_with_the_finished(bench):
    """The server sends three records right after its Finished, before it heard anything but the ClientHello, and then
    nothing more. All of it reaches the client in one piece, before the verdict. A client that waits for the socket after the
    handshake, and doesn't look first at what it has, would wait in vain."""
    key = bench.keys["p256"]
    server = bench.gnutls(key, early_start=True)
    relay = bench.keep(Relay(server.port, gather=True))
    client = bench.client()
    client.expect(f"pin {key.der}", "ok")
    client.tell(f"connect 127.0.0.1:{relay.port} server.example - fresh 10000")
    ensure(server.hear().startswith("handshake ok"), "the handshake failed")
    pieces = [b"first", b"second", b"third"]
    for piece in pieces:
        server.expect(f"send {piece.hex()}", "ok")
    ensure("FINISHED (20) was received" not in server.log(), "the server heard the client's Finished before it sent data")
    relay.release()
    same(client.hear(), "judge 1", "connect")
    same(unread(relay.port), 0, "bytes that the client left in the socket")
    client.expect("judge pin 10000", "open -")
    for piece in pieces:
        client.expect("read 2000", f"content {piece.hex()}")
    client.late("read 300", "failed timed-out", 0.3)
    client.expect(f"write {REQUEST.hex()} 10000", "ok")
    server.expect(f"receive {len(REQUEST)}", f"ok {len(REQUEST)} {bench.digest(REQUEST)}")
    ensure("FINISHED (20) was received" in server.log(), "the log of GnuTLS has other words for a Finished")
    server.expect("bye write", "ok")
    client.expect("read 10000", "closed")


# ---- Tickets

def tickets(count):
    """They come with nothing else, so a read has nothing to give until its time is over. Then the data comes."""
    def run(bench):
        key = bench.keys["p256"]
        server = bench.openssl(key, "-num_tickets", str(count))
        client = bench.client()
        client.open(server.port, key)
        client.late("read 300", "failed timed-out", 0.3)
        client.expect("over", "false")
        talk(client, server)
        records = server.end()
        clean(records)
        same(len(messages(records, "NewSessionTicket", True)), count, "tickets from the server")
    return run


def too_many_tickets(bench):
    """33 are one more than `standard_limits` allows."""
    key = bench.keys["p256"]
    server = bench.openssl(key, "-num_tickets", "33")
    client = bench.client()
    client.open(server.port, key)
    client.expect("read 10000", "failed ours 10")
    client.expect("over", "true")
    client.expect("read 10000", "failed already-over")
    client.expect(f"write {REQUEST.hex()} 10000", "failed already-over")
    same(alerts(server.end(), False), [10], "alerts from the client")


SCENARIOS = [
    ("openssl_large", openssl_large([], 16384)),
    ("openssl_large_records_of_512", openssl_large(["-max_send_frag", "512"], 512)),
    ("openssl_large_records_of_1000", openssl_large(["-max_send_frag", "4000", "-split_send_frag", "1000"], 1000)),
    ("openssl_large_padded", openssl_large(["-max_send_frag", "4096", "-split_send_frag", "3000",
                                            "-record_padding", "4096"], 4095)),
    ("openssl_large_padded_to_the_limit", openssl_large(["-split_send_frag", "10000",
                                                         "-record_padding", "16384"], 16383)),
    ("openssl_large_in_turns", openssl_in_turns),
    ("openssl_small_writes", openssl_small_writes),
    ("gnutls_large", gnutls_large(16384, 0)),
    ("gnutls_large_records_of_1500", gnutls_large(1500, 0)),
    ("gnutls_large_padded", gnutls_large(5000, 3000)),
    ("gnutls_large_padded_to_the_limit", gnutls_large(10000, 6384)),
    ("openssl_server_updates_keys", openssl_server_updates),
    ("openssl_client_updates_keys", openssl_client_updates),
    ("openssl_both_update_keys", openssl_both_update),
    ("gnutls_both_update_keys", gnutls_updates),
    ("data_with_the_finished_of_the_server", data_with_the_finished),
    ("tickets_none", tickets(0)),
    ("tickets_two", tickets(2)),
    ("tickets_thirty_two", tickets(32)),
    ("tickets_too_many", too_many_tickets),
]
