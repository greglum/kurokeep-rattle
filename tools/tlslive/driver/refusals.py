"""What is refused, by either side, and streams that are cut."""

import re

from exchanges import REQUEST, RESPONSE
from process import ensure, same
from relay import Relay, Script
from servers import alerts, free_port


def hello(port, name="server.example", protocols="-", session="fresh", time_ms=10000):
    return f"connect 127.0.0.1:{port} {name} {protocols} {session} {time_ms}"


def openssl_older(bench):
    """The ClientHello offers TLS 1.3 alone, so a server that has only TLS 1.2 is the one that says no."""
    server = bench.openssl(bench.keys["p256"], "-tls1_2")
    bench.client().expect(hello(server.port), "failed theirs 70")
    same(alerts(server.end(), True), [70], "alerts from the server")
    ensure(b"unsupported protocol" in server.output(), "s_server gives another reason")


def gnutls_older(bench):
    """Without TLS 1.3, GnuTLS doesn't look at supported_versions. What it then misses is a suite of TLS 1.2."""
    server = bench.gnutls(bench.keys["p256"], versions="+VERS-TLS1.2")
    bench.client().expect(hello(server.port), "failed theirs 40")
    same(server.hear(), "handshake failed GNUTLS_E_NO_CIPHER_SUITES", "the reason that GnuTLS gives")


def older_hello(bench):
    """A server that answers with a ServerHello of TLS 1.2 all the same gets this client's alert."""
    body = b"\x03\x03" + bytes(range(32)) + b"\x00" + b"\xc0\x2f" + b"\x00"
    message = b"\x02" + len(body).to_bytes(3, "big") + body
    script = bench.keep(Script(b"\x16\x03\x03" + len(message).to_bytes(2, "big") + message))
    bench.client().expect(hello(script.port), "failed ours 70")
    same(script.after_hello().hex(), "15030300020246", "the alert on the wire")


def no_tls(bench):
    script = bench.keep(Script(b"HTTP/1.1 400 Bad Request\r\n\r\n"))
    bench.client().expect(hello(script.port), "failed ours 10")
    same(script.after_hello().hex(), "1503030002020a", "the alert on the wire")


def openssl_not_pinned(bench):
    """The server has another certificate than the one that the client wants, so the verdict is a refusal."""
    server = bench.openssl(bench.keys["other"])
    client = bench.client()
    client.begin(server.port, bench.keys["p256"])
    client.expect("judge pin 10000", "failed ours 42")
    records = server.end()
    same(alerts(records, False), [42], "alerts from the client")
    ensure(all(it.is_protected for it in records if it.kind == "Alert"), "the alert has no protection")
    ensure(b"alert bad certificate" in server.output(), "s_server doesn't say why")


def gnutls_not_pinned(bench):
    server = bench.gnutls(bench.keys["other"])
    client = bench.client()
    client.begin(server.port, bench.keys["p256"])
    client.expect("judge pin 10000", "failed ours 42")
    ensure(server.hear().endswith("alert 42"), "GnuTLS got another alert")


def openssl_wants_a_certificate(option):
    """The client has no certificates, and refuses the question itself. RFC 8446 lets a client answer with none."""
    def run(bench):
        server = bench.openssl(bench.keys["p256"], option, "1")
        bench.client().expect(hello(server.port), "failed ours 10")
        records = server.end()
        ensure(any(re.search("CertificateRequest", it.text) for it in records if it.is_sent), "the server didn't ask")
        same(alerts(records, False), [10], "alerts from the client")
        ensure(b"alert unexpected message" in server.output(), "s_server doesn't say why")
    return run


def gnutls_wants_a_certificate(bench):
    """1 is a request, and 2 would be a demand."""
    server = bench.gnutls(bench.keys["p256"], client_certificate=1)
    bench.client().expect(hello(server.port), "failed ours 10")
    ensure(server.hear().endswith("alert 10"), "GnuTLS got another alert")


def unknown_key(bench):
    """The client offers no scheme for P-521."""
    server = bench.openssl(bench.keys["p521"])
    bench.client().expect(hello(server.port), "failed theirs 40")
    same(alerts(server.end(), True), [40], "alerts from the server")


# ---- Streams that end without a close_notify

def cut_after_the_response(bench):
    """All of the response is there, and then the stream ends. That isn't a clean close."""
    key = bench.keys["p256"]
    server = bench.gnutls(key)
    client = bench.client()
    client.open(server.port, key)
    ensure(server.hear().startswith("handshake ok"), "the handshake failed")
    client.expect(f"write {REQUEST.hex()} 10000", "ok")
    server.expect(f"receive {len(REQUEST)}", f"ok {len(REQUEST)} {bench.digest(REQUEST)}")
    server.expect(f"send {RESPONSE.hex()}", "ok")
    server.expect("cut", "ok")
    same(client.content(len(RESPONSE)), RESPONSE, "the response")
    client.expect("read 10000", "failed truncated")
    client.expect("over", "true")
    client.expect("read 10000", "failed already-over")


def server_killed(bench):
    key = bench.keys["p256"]
    server = bench.openssl(key, "-num_tickets", "0")
    client = bench.client()
    client.open(server.port, key)
    client.expect(f"write {REQUEST.hex()} 10000", "ok")
    server.wait_for(REQUEST)
    server.stop()
    client.expect("read 10000", "failed truncated")


def cut_in_the_handshake(bench):
    """After each record of the server's flight, and in the middle of the next one: ServerHello, change_cipher_spec,
    EncryptedExtensions, Certificate, CertificateVerify and Finished."""
    key = bench.keys["p256"]
    for records in range(6):
        for extra in (0, 7) if records != 1 else (0, 5):
            server = bench.openssl(key)
            relay = bench.keep(Relay(server.port, records=records, extra=extra, cut=True))
            client = bench.client()
            answer = client.ask(hello(relay.port))
            if records >= 4:
                same(answer, "judge 1", f"after {records} records")
                client.expect(f"pin {key.der}", "ok")
                answer = client.ask("judge pin 10000")
            same(answer, "failed truncated", f"after {records} records and {extra} bytes")
            server.stop()


def reset(bench):
    """A reset is an end of the stream like any other."""
    script = bench.keep(Script(b"", then="reset"))
    bench.client().expect(hello(script.port), "failed truncated")


def closed_at_once(bench):
    script = bench.keep(Script(b"", then="close"))
    bench.client().expect(hello(script.port), "failed truncated")


# ---- What the client doesn't even try

def nothing_there(bench):
    bench.client().expect(hello(free_port()), "failed not-connected")


def bad_questions(bench):
    """None of these reaches a server."""
    client = bench.client()
    port = free_port()
    client.expect(hello(port, name="a..b"), "failed bad-hello bad-name")
    client.expect(hello(port, name="127.0.0.1"), "failed bad-hello bad-name")
    client.expect(hello(port, session="00" * 33), "failed bad-hello bad-session-id")
    client.expect(hello(port, protocols="x" * 256), "failed bad-hello bad-protocol")
    client.expect(hello(port, time_ms=0), "failed zero-timeout")


def no_time_does_no_harm(bench):
    """After the handshake, a timeout of nothing is refused, and the connection goes on."""
    key = bench.keys["p256"]
    server = bench.openssl(key)
    client = bench.client()
    client.open(server.port, key)
    for call in ("read 0", "write 00 0", "update ask 0", "close 0"):
        client.expect(call, "failed zero-timeout")
    client.expect(f"write {REQUEST.hex()} 10000", "ok")
    server.wait_for(REQUEST)
    client.finish()
    client.expect("close 10000", "failed shut")
    client.expect("update ask 10000", "failed shut")


SCENARIOS = [
    ("openssl_has_only_tls12", openssl_older),
    ("gnutls_has_only_tls12", gnutls_older),
    ("server_hello_of_tls12", older_hello),
    ("server_without_tls", no_tls),
    ("openssl_certificate_not_pinned", openssl_not_pinned),
    ("gnutls_certificate_not_pinned", gnutls_not_pinned),
    ("openssl_asks_for_a_certificate", openssl_wants_a_certificate("-verify")),
    ("openssl_demands_a_certificate", openssl_wants_a_certificate("-Verify")),
    ("gnutls_asks_for_a_certificate", gnutls_wants_a_certificate),
    ("server_key_of_another_kind", unknown_key),
    ("cut_after_the_response", cut_after_the_response),
    ("server_killed", server_killed),
    ("cut_in_the_handshake", cut_in_the_handshake),
    ("reset_by_the_server", reset),
    ("closed_at_once", closed_at_once),
    ("nothing_listens", nothing_there),
    ("bad_questions", bad_questions),
    ("zero_timeouts", no_time_does_no_harm),
]
