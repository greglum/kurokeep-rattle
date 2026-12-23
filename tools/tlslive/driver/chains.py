"""Chains of several certificates and of many bytes, the certificate that counts, and TLS after words in the clear."""

import re
import subprocess

from exchanges import clean, talk
from process import ensure, same
from relay import Relay
from servers import alerts, messages

# The most that the client takes as the body of a message.
LARGEST = 131072


def der(path):
    with open(path, "rb") as it:
        return it.read()


def joined(folder, keys):
    """A file with these certificates, for `s_server -cert_chain`."""
    path = f"{folder}/chain.pem"
    with open(path, "w", encoding="ascii") as out:
        for key in keys:
            with open(key.pem, encoding="ascii") as it:
                out.write(it.read())
    return path


def several(bench):
    """Four certificates, and the client gets them in the order in which the server sent them."""
    key, others = bench.keys["p256"], [bench.keys[kind] for kind in ("rsa", "p384", "ed25519")]
    server = bench.openssl(key, "-cert_chain", joined(bench.place(), others))
    client = bench.client()
    client.expect(f"pin {key.der}", "ok")
    client.expect(f"connect 127.0.0.1:{server.port} server.example - fresh 10000", "judge 4")
    for number, it in enumerate([key, *others]):
        client.expect(f"certificate {number}", f"certificate {der(it.der).hex()}")
    client.expect("certificate 4", "no such certificate")
    client.expect("judge pin 10000", "open -")
    client.expect("leaf", f"leaf {der(key.der).hex()}")
    talk(client, server)
    clean(server.end())


class Filler:
    """A certificate with a long comment."""

    def __init__(self, folder, count):
        self.pem, self.der = f"{folder}/{count}.pem", f"{folder}/{count}.der"
        config = f"{folder}/{count}.cnf"
        with open(config, "w", encoding="ascii") as out:
            out.write("[req]\ndistinguished_name=name\nx509_extensions=more\nprompt=no\n[name]\nCN=filler\n"
                      f"[more]\nnsComment={'x' * count}\n")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ed25519", "-nodes", "-keyout", f"{folder}/filler.key",
                        "-out", self.pem, "-days", "2", "-config", config], check=True, capture_output=True)
        subprocess.run(["openssl", "x509", "-in", self.pem, "-outform", "DER", "-out", self.der], check=True, capture_output=True)


def of_size(bench, size):
    """A chain whose Certificate message has a body of exactly so many bytes: the certificate of the key, and a filler."""
    key, folder = bench.keys["p256"], bench.place()
    # An empty context, the size of the list, and for each certificate its size and that of its extensions.
    around = 1 + 3 + 2 * (3 + 2) + len(der(key.der))
    count = 100000
    count += size - around - len(der(Filler(folder, count).der))
    filler = Filler(folder, count)
    same(around + len(der(filler.der)), size, "the size of the Certificate message")
    return key, filler, joined(folder, [filler])


def largest(bench):
    """A body of 2^17 bytes, which is just allowed."""
    key, filler, chain = of_size(bench, LARGEST)
    server = bench.openssl(key, "-cert_chain", chain)
    client = bench.client()
    client.expect(f"pin {key.der}", "ok")
    client.expect(f"connect 127.0.0.1:{server.port} server.example - fresh 10000", "judge 2")
    client.expect("certificate 1", f"certificate {der(filler.der).hex()}")
    client.expect("judge pin 10000", "open -")
    talk(client, server)
    records = server.end()
    clean(records)
    ensure(f"Certificate, Length={LARGEST}\n" in messages(records, "Certificate", True)[0].text, "another size")


def too_large(bench):
    """One byte more is refused as soon as the size is there."""
    key, _, chain = of_size(bench, LARGEST + 1)
    server = bench.openssl(key, "-cert_chain", chain)
    bench.client().expect(f"connect 127.0.0.1:{server.port} server.example - fresh 10000", "failed ours 80")
    server.stop()


def key_of_another(bench):
    """`Pending::judge` takes the caller's word for the key. With that of another certificate the handshake fails, since the
    server can't have signed with it. With the right key it goes on. `Pending::answer` takes no key at all."""
    key, other = bench.keys["p256"], bench.keys["other"]
    server = bench.openssl(key)
    client = bench.client()
    client.begin(server.port, key)
    client.expect(f"verdict {other.der} 10000", "failed ours 51")
    same(alerts(server.end(), False), [51], "alerts from the client")
    server = bench.openssl(key)
    client.begin(server.port, key)
    client.expect(f"verdict {key.der} 10000", "open -")
    talk(client, server)
    clean(server.end())


# ---- Words in the clear first, as PostgreSQL has them

SSL_REQUEST = bytes.fromhex("0000000804d2162f")


def preamble_openssl(bench):
    """The relay reads SSLRequest, answers S, and only then connects to a server of TLS. The client reads that one byte, and gives
    the socket to `tlslink::begin`."""
    key = bench.keys["p256"]
    for group in ("X25519", "P-256"):
        server = bench.openssl(key, "-alpn", "postgresql", "-groups", group)
        relay = bench.keep(Relay(server.port, preamble=(SSL_REQUEST, b"S")))
        client = bench.client()
        client.expect(f"pin {key.der}", "ok")
        client.expect(f"begin 127.0.0.1:{relay.port} server.example postgresql fresh 10000", "judge 1")
        client.expect("judge pin 10000", "open postgresql")
        client.expect("leaf", f"leaf {der(key.der).hex()}")
        talk(client, server)
        clean(server.end())
        same(relay.came_first, SSL_REQUEST, "what came in the clear")


def preamble_gnutls(bench):
    """The same with GnuTLS, a request for a certificate, and much data."""
    key = bench.keys["ed25519"]
    server = bench.gnutls(key, client_certificate=1)
    relay = bench.keep(Relay(server.port, preamble=(SSL_REQUEST, b"S")))
    client = bench.client()
    client.expect(f"pin {key.der}", "ok")
    client.expect(f"begin 127.0.0.1:{relay.port} server.example - fresh 10000", "judge 1")
    client.expect("judge pin 10000", "open -")
    client.expect("leaf", f"leaf {der(key.der).hex()}")
    ensure(server.hear().startswith("handshake ok"), "the handshake failed")
    server.tell("pattern 300000")
    ensure(re.match("collected 300000 ", client.ask("collect 300000 10000")), "the data didn't come")
    same(server.hear(), "ok", "GnuTLS, sending")
    client.expect("pattern 300000 100000 10000", "ok")
    server.expect("receive 300000", f"ok 300000 {bench.pattern_digest(300000)}")
    client.expect("close 10000", "ok")
    server.expect("bye write", "ok")
    client.expect("read 10000", "closed")
    server.end()


SCENARIOS = [
    ("chain_of_four_certificates", several),
    ("chain_of_the_largest_size", largest),
    ("chain_that_is_too_large", too_large),
    ("verdict_with_the_key_of_another_certificate", key_of_another),
    ("begin_after_a_preamble_openssl", preamble_openssl),
    ("begin_after_a_preamble_gnutls", preamble_gnutls),
]
