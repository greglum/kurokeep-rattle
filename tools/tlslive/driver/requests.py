"""Servers that ask for a certificate of the client. It has none, so it answers with an empty Certificate."""

import re

from exchanges import REQUEST, RESPONSE, clean, is_retried, talk
from process import ensure, same
from servers import alerts, messages


def flight(records):
    """The handshake messages of the client's last flight, in their order."""
    names = re.compile(r"^    (Certificate|CertificateVerify|Finished), Length=(\d+)", re.M)
    return [(name, int(size)) for it in records if not it.is_sent for name, size in names.findall(it.text)]


def answered(records, *rest):
    """The server asked once, and the client answered with a Certificate without a context and without certificates, which has 4
    bytes. `rest` is what the server read after it."""
    same(len(messages(records, "CertificateRequest", True)), 1, "requests from the server")
    same(flight(records), [("Certificate", 4), *rest], "the last flight of the client")


def openssl_asks(*options, finished=32, retried=False, session="fresh"):
    def run(bench):
        key = bench.keys["p256"]
        server = bench.openssl(key, "-verify", "1", *(it.format(ca=bench.keys["rsa"].pem) for it in options))
        client = bench.client()
        client.open(server.port, key, session=session)
        talk(client, server)
        records = server.end()
        clean(records)
        answered(records, ("Finished", finished))  # and no CertificateVerify
        same(is_retried(records), retried, "whether there was a HelloRetryRequest")
        if "-CAfile" in options:
            asked = messages(records, "CertificateRequest", True)[0].text
            ensure("certificate_authorities(47)" in asked, f"no names of authorities: {asked}")
    return run


def openssl_demands(bench):
    """The handshake is complete for the client before the server says no. So the first read has the server's alert."""
    key = bench.keys["p256"]
    server = bench.openssl(key, "-Verify", "1")
    client = bench.client()
    client.open(server.port, key)
    client.expect("read 10000", "failed theirs 116")
    client.expect("over", "true")
    client.expect("read 10000", "failed already-over")
    records = server.end()
    answered(records)  # s_server reads no further
    same((alerts(records, True), alerts(records, False)), ([116], []), "alerts from the server and from the client")
    ensure(b"peer did not return a certificate" in server.output(), "s_server doesn't say why")


def gnutls_asks(bench):
    key = bench.keys["p256"]
    server = bench.gnutls(key, client_certificate=1)
    client = bench.client()
    client.open(server.port, key)
    ensure(server.hear().startswith("handshake ok"), "the handshake failed")
    client.expect(f"write {REQUEST.hex()} 10000", "ok")
    server.expect(f"receive {len(REQUEST)}", f"ok {len(REQUEST)} {bench.digest(REQUEST)}")
    server.expect(f"send {RESPONSE.hex()}", "ok")
    same(client.content(len(RESPONSE)), RESPONSE, "the response")
    client.expect("close 10000", "ok")
    server.expect("receive 1", f"closed 0 {bench.digest(b'')}")
    server.expect("bye write", "ok")
    client.expect("read 10000", "closed")
    log = server.end()
    ensure("CERTIFICATE REQUEST was queued" in log, "GnuTLS didn't ask")
    same((log.count("CERTIFICATE (11) was received"), log.count("CERTIFICATE VERIFY (15) was received")), (1, 0),
         "what GnuTLS got")


def gnutls_demands(bench):
    key = bench.keys["p256"]
    server = bench.gnutls(key, client_certificate=2)
    client = bench.client()
    client.open(server.port, key)
    said = server.hear()
    ensure(said.startswith("handshake failed"), f"GnuTLS said {said}")
    client.expect("read 10000", "failed theirs 116")
    client.expect("over", "true")


SCENARIOS = [
    ("openssl_asks_for_a_certificate", openssl_asks()),
    ("openssl_asks_for_a_certificate_with_names", openssl_asks("-CAfile", "{ca}")),
    ("openssl_asks_for_a_certificate_after_a_retry", openssl_asks("-groups", "P-256", retried=True)),
    ("openssl_asks_for_a_certificate_aes256", openssl_asks("-ciphersuites", "TLS_AES_256_GCM_SHA384", finished=48, session="-")),
    ("openssl_demands_a_certificate", openssl_demands),
    ("gnutls_asks_for_a_certificate", gnutls_asks),
    ("gnutls_demands_a_certificate", gnutls_demands),
]
