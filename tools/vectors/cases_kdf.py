"""Mappings for the `kdf` crate: HMAC-SHA-256, HKDF-SHA-256, PBKDF2 and SCRAM-SHA-256."""

from __future__ import annotations

import hashlib
from typing import Any, Iterator

from core import Case, Check, Steps, accepted, check, unhex, wycheproof_tests

# Transcript-Hash of no messages, the context of the "derived" and binder secrets (RFC 8446, 7.1).
EMPTY_HASH = hashlib.sha256(b"").hexdigest()
ZEROS = "00" * 32


def tag_checks(key: str, message: str, tag: str, valid: bool, truncated: bool) -> list[Check]:
    """`hmac-verify` takes only whole tags, so a truncated tag is compared here as a prefix of the
    HMAC, and `hmac-verify` must refuse it whether it is valid or not."""
    if truncated:
        how = "prefix" if valid else "not-prefix"
    else:
        how = "equal" if valid else "not-equal"
    verdict = "ok" if valid and not truncated else "bad"
    return [
        check(tag, "hmac-sha256", key, message, how=how),
        check(verdict, "hmac-verify", key, message, tag),
    ]


TRUNCATED_NOTE = (
    "truncated tag: compared as a prefix of hmac-sha256, and hmac-verify must answer bad"
)


def hmac_rfc(doc: dict[str, Any]) -> Iterator[Case]:
    for c in doc["cases"]:
        truncated = "truncate_bytes" in c
        if truncated and len(c["expect"]) != 2 * c["truncate_bytes"]:
            raise ValueError(f"{c['id']}: expect is not truncate_bytes long")
        yield Case(
            c["id"],
            tag_checks(c["key"], c["data"], c["expect"], True, truncated),
            note=TRUNCATED_NOTE if truncated else None,
        )


def wycheproof_hmac(doc: dict[str, Any]) -> Iterator[Case]:
    for group, c in wycheproof_tests(doc):
        name = f"tcId {c['tcId']}"
        if c["result"] not in ("valid", "invalid"):
            raise ValueError(f"{name}: unexpected result {c['result']!r}")
        if len(c["tag"]) * 4 != group["tagSize"]:
            raise ValueError(f"{name}: the tag is not tagSize bits")
        truncated = group["tagSize"] != 256
        yield Case(
            name,
            tag_checks(c["key"], c["msg"], c["tag"], c["result"] == "valid", truncated),
            note=TRUNCATED_NOTE if truncated else None,
        )


def hkdf_rfc(doc: dict[str, Any]) -> Iterator[Case]:
    for c in doc["cases"]:
        if c["hash"] != "sha256":
            yield Case(c["id"], skip=f"the hash is {c['hash']}; the crate is SHA-256 only")
            continue
        prk, okm = c["expect"]["prk"], c["expect"]["okm"]
        yield Case(
            c["id"],
            [
                check(prk, "hkdf-extract", c["salt"], c["ikm"]),
                check(okm, "hkdf-expand", prk, c["info"], c["length"]),
            ],
        )


def expand_after_extract(c: dict[str, Any]) -> Any:
    """The file publishes no pseudorandom key, so `hkdf-expand` is fed the one just extracted."""

    def follow(answers: list[str]) -> Steps:
        prk = answers[0]
        if c["result"] == "valid":
            yield [check(c["okm"], "hkdf-expand", prk, c["info"], c["size"])]
        else:
            yield [check("", "hkdf-expand", prk, c["info"], c["size"], how="error")]

    return follow


def wycheproof_hkdf(doc: dict[str, Any]) -> Iterator[Case]:
    for _, c in wycheproof_tests(doc):
        name = f"tcId {c['tcId']}"
        if c["result"] not in ("valid", "invalid"):
            raise ValueError(f"{name}: unexpected result {c['result']!r}")
        if c["result"] == "invalid" and "SizeTooLarge" not in c["flags"]:
            raise ValueError(f"{name}: invalid for a reason this mapping does not know")
        yield Case(
            name,
            [accepted("hkdf-extract", c["salt"], c["ikm"])],
            follow=expand_after_extract(c),
        )


def pbkdf2_rfc(doc: dict[str, Any]) -> Iterator[Case]:
    for c in doc["cases"]:
        fields = (c["password"], c["salt"], c["iterations"], c["dk_len"])
        yield Case(c["id"], [check(c["expect"], "pbkdf2", *fields)])


def wycheproof_pbkdf2(doc: dict[str, Any]) -> Iterator[Case]:
    for _, c in wycheproof_tests(doc):
        if c["result"] != "valid":
            raise ValueError(f"tcId {c['tcId']}: unexpected result {c['result']!r}")
        fields = (c["password"], c["salt"], c["iterationCount"], c["dkLen"])
        yield Case(f"tcId {c['tcId']}", [check(c["dk"], "pbkdf2", *fields)])


def scram_exchange(c: dict[str, Any]) -> Any:
    """RFC 5802 section 3. The crates compute every HMAC, hash, key and base64 text; this file
    joins the messages and xors the client key with the client signature."""

    def follow(first: list[str]) -> Steps:
        salted, gs2_header = first
        client_key, server_key = yield [
            accepted("hmac-sha256", salted, b"Client Key".hex()),
            accepted("hmac-sha256", salted, b"Server Key".hex()),
        ]
        [stored_key] = yield [accepted("sha256", client_key)]

        client_first = bytes.fromhex(c["client_first_message"])
        if not client_first.startswith(b"n,,"):
            raise ValueError(f"{c['id']}: the client uses channel binding")
        channel = unhex(gs2_header)
        without_proof = b"c=" + channel + b",r=" + bytes.fromhex(c["combined_nonce"])
        auth = b",".join(
            [client_first[3:], bytes.fromhex(c["server_first_message"]), without_proof]
        ).hex()
        server_signature = c["expect"]["server_signature"]
        client_signature, _, _ = yield [
            accepted("hmac-sha256", stored_key, auth),
            check(server_signature, "hmac-sha256", server_key, auth),
            check("ok", "hmac-verify", server_key, auth, server_signature),
        ]

        proof = bytes(a ^ b for a, b in zip(unhex(client_key), unhex(client_signature))).hex()
        proof_text, signature_text, _ = yield [
            accepted("base64-encode", proof),
            accepted("base64-encode", server_signature),
            check("true", "ct-equal", proof, c["expect"]["client_proof"]),
        ]

        client_final = (without_proof + b",p=" + unhex(proof_text)).hex()
        server_final = (b"v=" + unhex(signature_text)).hex()
        yield [
            check("true", "ct-equal", client_final, c["expect"]["client_final_message"]),
            check("true", "ct-equal", server_final, c["expect"]["server_final_message"]),
        ]

    return follow


def scram(doc: dict[str, Any]) -> Iterator[Case]:
    for c in doc["cases"]:
        yield Case(
            c["id"],
            [
                accepted("pbkdf2", c["password"], c["salt"], c["iterations"], 32),
                accepted("base64-encode", b"n,,".hex()),
            ],
            follow=scram_exchange(c),
        )


def rfc8448(doc: dict[str, Any]) -> Iterator[Case]:
    """RFC 8448: every published value of the key schedule that follows from other published
    values. Those that need a transcript hash are left out. One case per value."""
    for trace in doc["cases"]:
        if trace["hash"] != "sha256":
            yield Case(trace["id"], skip=f"the hash is {trace['hash']}; the crate is SHA-256 only")
            continue
        yield from trace_values(trace)


def trace_values(trace: dict[str, Any]) -> Iterator[Case]:
    values = trace["expect"]

    def case(name: str, expected_of: str, op: str, *fields: object) -> Case:
        return Case(f"{trace['id']} {name}", [check(values[expected_of], op, *fields)])

    def label(name: str, secret: str, text: str, context: str = "") -> Iterator[Case]:
        if name in values:
            size = len(values[name]) // 2
            fields = (values[secret], text.encode().hex(), context, size)
            yield case(name, name, "hkdf-expand-label", *fields)

    yield case("early_secret", "early_secret", "hkdf-extract", ZEROS, trace.get("psk", ZEROS))
    yield from label("binder_key", "early_secret", "res binder", EMPTY_HASH)
    if "binder_finished_key" in values:
        yield from label("binder_finished_key", "binder_key", "finished")
    if "early_write_key" in values:
        yield from label("early_write_key", "client_early_traffic_secret", "key")
        yield from label("early_write_iv", "client_early_traffic_secret", "iv")
    yield from label("derived_handshake_secret", "early_secret", "derived", EMPTY_HASH)
    yield case(
        "handshake_secret",
        "handshake_secret",
        "hkdf-extract",
        values["derived_handshake_secret"],
        values["shared_secret"],
    )
    yield from label("derived_master_secret", "handshake_secret", "derived", EMPTY_HASH)
    yield case(
        "master_secret", "master_secret", "hkdf-extract", values["derived_master_secret"], ZEROS
    )
    for side in ("client", "server"):
        handshake = f"{side}_handshake_traffic_secret"
        application = f"{side}_application_traffic_secret_0"
        yield from label(f"{side}_handshake_key", handshake, "key")
        yield from label(f"{side}_handshake_iv", handshake, "iv")
        yield from label(f"{side}_finished_key", handshake, "finished")
        yield from label(f"{side}_application_key", application, "key")
        yield from label(f"{side}_application_iv", application, "iv")
    if "resumption_psk" in values:
        nonce = trace["resumption_ticket_nonce"]
        yield from label("resumption_psk", "resumption_master_secret", "resumption", nonce)
