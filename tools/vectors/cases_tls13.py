"""RFC 8448: every value in a trace's `expect` is recomputed from the other published values, as
RFC 8446 sections 4.4 and 7.1 define them. Transcript hashes and the message_hash of a retried hello
are computed here with `hashlib`; every key, secret, MAC and key exchange is a request. All five
traces use TLS_AES_128_GCM_SHA256."""

from __future__ import annotations

import hashlib
from typing import Any, Iterator

from core import Case, Check, check

ZEROS = "00" * 32
# Transcript-Hash of no messages, the context of the "derived" and binder secrets (RFC 8446, 7.1).
EMPTY_HASH = hashlib.sha256(b"").hexdigest()
# The x25519 base point u = 9 and the P-256 base point G (SEC 2), as public keys are written.
X25519_BASE = "09" + "00" * 31
P256_G = (
    "04"
    "6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296"
    "4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5"
)


def transcript(messages: dict[str, str], *names: str) -> str:
    """The hash of the named messages in a row. Names that the trace lacks are not messages of it."""
    data = b"".join(bytes.fromhex(messages[name]) for name in names if name in messages)
    return hashlib.sha256(data).hexdigest()


def hello_prefix(messages: dict[str, str]) -> dict[str, str]:
    """RFC 8446, section 4.4.1: after a HelloRetryRequest the first hello counts as its hash, in a
    message of type message_hash."""
    if "client_hello_1" not in messages:
        return messages
    first = hashlib.sha256(bytes.fromhex(messages["client_hello_1"])).hexdigest()
    return {**messages, "message_hash": "fe000020" + first}


def key_shares(trace: dict[str, Any]) -> Iterator[tuple[str, list[Check]]]:
    """The public keys and the shared secret from the published private keys."""
    values = trace["expect"]
    group = trace["group"]
    pairs = [("client_public_key", "client_ephemeral_private", group)]
    pairs.append(("server_public_key", "server_ephemeral_private", group))
    if "client_initial_public_key" in values:
        initial = trace["client_initial_group"]
        pairs.append(("client_initial_public_key", "client_initial_ephemeral_private", initial))
    for name, private, curve in pairs:
        if curve == "x25519":
            yield name, [check(values[name], "x25519", trace[private], X25519_BASE)]
        elif curve == "secp256r1":
            # No request makes a public key, so only the x coordinate is recomputed.
            x = values[name][2:66]
            yield name, [
                check(x, "p256-ecdh", trace[private], P256_G),
                check(values[name][2:], "p256-decode-point", values[name]),
            ]
        else:
            raise ValueError(f"{trace['id']}: unknown group {curve!r}")
    secret = values["shared_secret"]
    client = trace["client_ephemeral_private"]
    server = trace["server_ephemeral_private"]
    op = {"x25519": "x25519", "secp256r1": "p256-ecdh"}[group]
    yield "shared_secret", [
        check(secret, op, client, values["server_public_key"]),
        check(secret, op, server, values["client_public_key"]),
    ]


def schedule(trace: dict[str, Any]) -> Iterator[tuple[str, list[Check]]]:
    """Each field of `expect` with the requests that must give it."""
    values = trace["expect"]
    messages = hello_prefix(trace["messages"])

    def expand(name: str, secret: str, label: str, context: str = "") -> tuple[str, list[Check]]:
        size = len(values[name]) // 2
        fields = (values[secret], label.encode().hex(), context, size)
        return name, [check(values[name], "hkdf-expand-label", *fields)]

    def extract(name: str, salt: str, ikm: str) -> tuple[str, list[Check]]:
        return name, [check(values[name], "hkdf-extract", salt, ikm)]

    def mac(name: str, key: str, data: str) -> tuple[str, list[Check]]:
        return name, [check(values[name], "hmac-sha256", values[key], data)]

    hellos = ["message_hash", "hello_retry_request", "client_hello_2"]
    if "message_hash" not in messages:
        hellos = ["client_hello"]
    server_hello = [*hellos, "server_hello"]
    certificate_verify = [
        *server_hello,
        "encrypted_extensions",
        "certificate_request",
        "server_certificate",
        "server_certificate_verify",
    ]
    server_finished = [*certificate_verify, "server_finished"]
    before_finished = [
        *server_finished,
        "end_of_early_data",
        "client_certificate",
        "client_certificate_verify",
    ]
    client_finished = [*before_finished, "client_finished"]

    yield from key_shares(trace)
    yield extract("early_secret", ZEROS, trace.get("psk", ZEROS))
    if "binder_key" in values:
        yield expand("binder_key", "early_secret", "res binder", EMPTY_HASH)
        yield expand("binder_finished_key", "binder_key", "finished")
        yield mac("psk_binder", "binder_finished_key", transcript(messages, "client_hello_prefix"))
        first_hello = transcript(messages, "client_hello")
        yield expand("client_early_traffic_secret", "early_secret", "c e traffic", first_hello)
        yield expand("early_exporter_master_secret", "early_secret", "e exp master", first_hello)
        yield expand("early_write_key", "client_early_traffic_secret", "key")
        yield expand("early_write_iv", "client_early_traffic_secret", "iv")
    yield expand("derived_handshake_secret", "early_secret", "derived", EMPTY_HASH)
    yield extract(
        "handshake_secret", values["derived_handshake_secret"], values["shared_secret"]
    )
    yield expand("derived_master_secret", "handshake_secret", "derived", EMPTY_HASH)
    yield extract("master_secret", values["derived_master_secret"], ZEROS)
    for side, tag, verify_data_over in (
        ("client", "c", before_finished),
        ("server", "s", certificate_verify),
    ):
        handshake = f"{side}_handshake_traffic_secret"
        application = f"{side}_application_traffic_secret_0"
        hashed = transcript(messages, *server_hello)
        yield expand(handshake, "handshake_secret", f"{tag} hs traffic", hashed)
        yield expand(f"{side}_handshake_key", handshake, "key")
        yield expand(f"{side}_handshake_iv", handshake, "iv")
        yield expand(f"{side}_finished_key", handshake, "finished")
        yield mac(
            f"{side}_finished_verify_data",
            f"{side}_finished_key",
            transcript(messages, *verify_data_over),
        )
        hashed = transcript(messages, *server_finished)
        yield expand(application, "master_secret", f"{tag} ap traffic", hashed)
        yield expand(f"{side}_application_key", application, "key")
        yield expand(f"{side}_application_iv", application, "iv")
    exported = transcript(messages, *server_finished)
    yield expand("exporter_master_secret", "master_secret", "exp master", exported)
    resumption = transcript(messages, *client_finished)
    yield expand("resumption_master_secret", "master_secret", "res master", resumption)
    if "resumption_psk" in values:
        nonce = trace["resumption_ticket_nonce"]
        yield expand("resumption_psk", "resumption_master_secret", "resumption", nonce)


def rfc8448(doc: dict[str, Any]) -> Iterator[Case]:
    """One case per published value. A value with no requests here stops the run."""
    for trace in doc["cases"]:
        if trace["hash"] != "sha256":
            raise ValueError(f"{trace['id']}: this mapping knows SHA-256 traces only")
        made = []
        for name, checks in schedule(trace):
            made.append(name)
            yield Case(f"{trace['id']} {name}", checks)
        if sorted(made) != sorted(trace["expect"]):
            left = sorted(set(trace["expect"]) - set(made))
            raise ValueError(f"{trace['id']}: not covered: {left}, or covered twice")
