"""Whole exchanges: each suite, group and kind of key, HelloRetryRequest, protocols and server names."""

import re

from process import ensure, same
from servers import alerts, messages

REQUEST = b"GET /in HTTP/1.1\r\nhost: server.example\r\n\r\n"
RESPONSE = b"200 the answer\n"

# The name in the options of s_server, and in the priorities of GnuTLS and its description of a session.
SUITES = {
    "aes128": ("TLS_AES_128_GCM_SHA256", "AES-128-GCM"),
    "aes256": ("TLS_AES_256_GCM_SHA384", "AES-256-GCM"),
    "chacha": ("TLS_CHACHA20_POLY1305_SHA256", "CHACHA20-POLY1305"),
}
GROUPS = {
    "x25519": ("X25519", "ecdh_x25519 (29)", "X25519"),
    "p256": ("P-256", "secp256r1 (P-256) (23)", "SECP256R1"),
}
SCHEMES = {
    "rsa": ("rsa_pss_rsae_sha256", "RSA-PSS-RSAE-SHA256"),
    "p256": ("ecdsa_secp256r1_sha256", "ECDSA-SECP256R1-SHA256"),
    "p384": ("ecdsa_secp384r1_sha384", "ECDSA-SECP384R1-SHA384"),
    "ed25519": ("ed25519", "EdDSA-Ed25519"),
}


def talk(client, server):
    """A request and a response with s_server, and a clean close both ways."""
    client.expect(f"write {REQUEST.hex()} 10000", "ok")
    server.wait_for(REQUEST)
    server.say(RESPONSE)
    same(client.content(len(RESPONSE)), RESPONSE, "the response")
    client.finish()


def clean(records):
    """Both sides sent close_notify and no other alert, and what the client sent after its keys were there is protected."""
    same(alerts(records, False), [0], "alerts from the client")
    same(alerts(records, True), [0], "alerts from the server")
    odd = [it.text for it in records if not it.is_sent and not it.is_protected
           and not messages([it], "ClientHello", False) and it.kind != "ChangeCipherSpec"]
    same(odd, [], "records from the client without protection")


def is_retried(records):
    """Whether the server asked for a second ClientHello, with nothing but the number of a group or a cookie."""
    answers = messages(records, "ServerHello", True)
    hellos = messages(records, "ClientHello", False)
    ensure(len(answers) == len(hellos) and len(answers) in (1, 2), "the number of hellos is odd")
    return len(answers) == 2


def openssl_exchange(suite, group, kind):
    def run(bench):
        key = bench.keys[kind]
        server = bench.openssl(key, "-ciphersuites", SUITES[suite][0], "-groups", GROUPS[group][0])
        client = bench.client()
        client.open(server.port, key)
        with open(key.der, "rb") as it:
            client.expect("leaf", f"leaf {it.read().hex()}")
        talk(client, server)
        records = server.end()
        clean(records)
        hello = messages(records, "ServerHello", True)[-1].text
        ensure(f"}} {SUITES[suite][0]}\n" in hello, f"another suite: {hello}")
        ensure(f"NamedGroup: {GROUPS[group][1]}\n" in hello, f"another group: {hello}")
        # The client sends a share for x25519 only, so the other group has to be asked for.
        same(is_retried(records), group != "x25519", "whether there was a HelloRetryRequest")
        proof = messages(records, "CertificateVerify", True)[0].text
        ensure(f"Signature Algorithm: {SCHEMES[kind][0]} (" in proof, f"another scheme: {proof}")
        ensure(messages(records, "Finished", False), "no Finished from the client")
    return run


def gnutls_exchange(suite, group, kind):
    def run(bench):
        key = bench.keys[kind]
        priority = f":-CIPHER-ALL:+{SUITES[suite][1]}:-GROUP-ALL:+GROUP-{GROUPS[group][2]}"
        server = bench.gnutls(key, priority, tickets=True)
        client = bench.client()
        client.begin(server.port, key)
        client.expect("judge pin 10000", "open -")
        same(server.hear(), f"handshake ok (TLS1.3)-(ECDHE-{GROUPS[group][2]})-({SCHEMES[kind][1]})-({SUITES[suite][1]})"
             " protocol=- name=server.example", "what GnuTLS agreed to")
        client.expect(f"write {REQUEST.hex()} 10000", "ok")
        server.expect(f"receive {len(REQUEST)}", f"ok {len(REQUEST)} {bench.digest(REQUEST)}")
        server.expect(f"send {RESPONSE.hex()}", "ok")
        same(client.content(len(RESPONSE)), RESPONSE, "the response")
        client.expect("close 10000", "ok")
        server.expect("receive 1", f"closed 0 {bench.digest(b'')}")
        server.expect("bye write", "ok")
        client.expect("read 10000", "closed")
        log = server.end()
        same(log.count("CLIENT HELLO (1) was received"), 1 if group == "x25519" else 2, "the number of ClientHellos")
        same(re.findall(r"Alert\[(\d+)\|(\d+)\] - .* - was received", log), [("1", "0")], "alerts that GnuTLS received")
    return run


# ---- HelloRetryRequest

def retry_with_a_cookie(bench):
    """The group is fine, so the second ClientHello differs only in the cookie. There is no session id here, because
    `-stateless` takes no change_cipher_spec before the second ClientHello: s_client can't connect to it with one either."""
    key = bench.keys["p256"]
    server = bench.openssl(key, "-stateless", "-groups", "X25519")
    client = bench.client()
    client.open(server.port, key, session="-")
    talk(client, server)
    records = server.end()
    clean(records)
    ensure(is_retried(records), "there was no HelloRetryRequest")
    ensure("extension_type=cookie_ext(44)" in messages(records, "ServerHello", True)[0].text, "the server sent no cookie")
    first, second = (it.text for it in messages(records, "ClientHello", False))
    ensure("cookie_ext(44)" not in first and "cookie_ext(44)" in second, "the cookie didn't come back")


def retry_with_a_cookie_and_a_group(bench):
    key = bench.keys["p256"]
    server = bench.openssl(key, "-stateless", "-groups", "P-256")
    client = bench.client()
    client.open(server.port, key, session="-")
    talk(client, server)
    records = server.end()
    clean(records)
    first, second = (it.text for it in messages(records, "ClientHello", False))
    ensure("cookie_ext(44)" in second and "NamedGroup: secp256r1" in second, "the second ClientHello lacks something")
    ensure("NamedGroup: ecdh_x25519" in first and "NamedGroup: ecdh_x25519" not in second, "the shares are odd")


def no_group_in_common(bench):
    """The client doesn't know P-384 for the key exchange, so there is nothing to ask for."""
    server = bench.openssl(bench.keys["p256"], "-groups", "P-384")
    bench.client().expect(f"connect 127.0.0.1:{server.port} server.example - fresh 10000", "failed theirs 40")
    same(alerts(server.end(), True), [40], "alerts from the server")


def session_id_modes(bench):
    """With a session id there is a change_cipher_spec before the second flight, and without one there is none."""
    key = bench.keys["p256"]
    for session, size, count in (("fresh", 32, 1), ("-", 0, 0)):
        for group in ("X25519", "P-256"):
            server = bench.openssl(key, "-groups", group)
            client = bench.client()
            client.open(server.port, key, session=session)
            talk(client, server)
            records = server.end()
            clean(records)
            hello = messages(records, "ClientHello", False)[0].text
            ensure(f"session_id (len={size})" in hello, f"another session id: {hello[:400]}")
            changes = [it for it in records if not it.is_sent and it.kind == "ChangeCipherSpec"]
            same(len(changes), count, f"change_cipher_spec records with the session id {session} and {group}")


# ---- Protocols and names

def protocols(offered, options, chosen, line):
    def run(bench):
        key = bench.keys["p256"]
        server = bench.openssl(key, *options)
        client = bench.client()
        client.open(server.port, key, protocols=offered, chosen=chosen)
        talk(client, server)
        clean(server.end())
        if line is None:
            ensure(b"ALPN protocols selected" not in server.output(), "the server chose a protocol")
        else:
            ensure(f"ALPN protocols selected: {line}\n".encode() in server.output(), "the server chose another protocol")
    return run


def no_protocol_in_common(bench):
    server = bench.openssl(bench.keys["p256"], "-alpn", "h2")
    client = bench.client()
    client.expect(f"connect 127.0.0.1:{server.port} server.example postgresql fresh 10000", "failed theirs 120")
    same(alerts(server.end(), True), [120], "alerts from the server")


def gnutls_protocol(bench):
    key = bench.keys["p256"]
    server = bench.gnutls(key, protocols=["postgresql"])
    client = bench.client()
    client.open(server.port, key, protocols="http/1.1,postgresql", chosen="postgresql")
    ensure(server.hear().endswith("protocol=postgresql name=server.example"), "GnuTLS chose another protocol")
    client.expect("close 10000", "ok")
    server.expect("bye write", "ok")
    client.expect("read 10000", "closed")
    server.end()


def unknown_name(bench):
    """The server has another certificate for another name. It isn't asked to stop, so it goes on with its first one."""
    key, other = bench.keys["p256"], bench.keys["other"]
    server = bench.openssl(key, "-servername", "other.example", "-cert2", other.pem, "-key2", other.private)
    client = bench.client()
    client.open(server.port, key, name="unknown.example")
    talk(client, server)
    clean(server.end())
    ensure(b'Hostname in TLS extension: "unknown.example"' in server.output(), "the server saw another name")


def known_name(bench):
    key, other = bench.keys["p256"], bench.keys["other"]
    server = bench.openssl(key, "-servername", "other.example", "-cert2", other.pem, "-key2", other.private)
    client = bench.client()
    client.open(server.port, other, name="other.example")
    talk(client, server)
    clean(server.end())


def refused_name(bench):
    key, other = bench.keys["p256"], bench.keys["other"]
    server = bench.openssl(key, "-servername", "other.example", "-cert2", other.pem, "-key2", other.private,
                           "-servername_fatal")
    client = bench.client()
    client.expect(f"connect 127.0.0.1:{server.port} unknown.example - fresh 10000", "failed theirs 112")
    same(alerts(server.end(), True), [112], "alerts from the server")


def address(bench):
    key = bench.keys["p256"]
    server = bench.openssl(key)
    client = bench.client()
    client.open(server.port, key, name="-")
    talk(client, server)
    records = server.end()
    clean(records)
    ensure("server_name(0)" not in messages(records, "ClientHello", False)[0].text, "there is a server_name")


SCENARIOS = [
    (f"{name}_{suite}_{group}_{kind}", make(suite, group, kind))
    for name, make in (("openssl", openssl_exchange), ("gnutls", gnutls_exchange))
    for suite in SUITES for group in GROUPS for kind in SCHEMES
] + [
    ("retry_with_a_cookie", retry_with_a_cookie),
    ("retry_with_a_cookie_and_a_group", retry_with_a_cookie_and_a_group),
    ("no_group_in_common", no_group_in_common),
    ("session_id_modes", session_id_modes),
    ("protocol_http", protocols("http/1.1", ["-alpn", "http/1.1"], "http/1.1", "http/1.1")),
    ("protocol_postgresql", protocols("postgresql", ["-alpn", "postgresql"], "postgresql", "postgresql")),
    ("protocol_second_choice", protocols("h2,http/1.1", ["-alpn", "http/1.1"], "http/1.1", "http/1.1")),
    ("protocol_not_offered", protocols("-", ["-alpn", "http/1.1"], "-", None)),
    ("protocol_not_picked", protocols("http/1.1", [], "-", None)),
    ("no_protocol_in_common", no_protocol_in_common),
    ("gnutls_protocol_postgresql", gnutls_protocol),
    ("name_unknown_to_the_server", unknown_name),
    ("name_that_picks_a_certificate", known_name),
    ("name_refused_by_the_server", refused_name),
    ("address_without_a_name", address),
]
