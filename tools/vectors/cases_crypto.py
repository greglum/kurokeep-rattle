"""Mappings for the digests, ChaCha20-Poly1305 and X25519."""

from __future__ import annotations

from typing import Any, Callable, Iterator

from core import Case, Check, check, refused, wycheproof_tests


def digest(op: str) -> Callable[[dict[str, Any]], Iterator[Case]]:
    def cases(doc: dict[str, Any]) -> Iterator[Case]:
        for c in doc["cases"]:
            message = c["msg"] * c.get("repeat", 1)
            yield Case(c["id"], [check(c["expect"], op, message)])

    return cases


def chacha20(doc: dict[str, Any]) -> Iterator[Case]:
    for c in doc["cases"]:
        fields = (c["key"], c["counter"], c["nonce"], c["plaintext"])
        yield Case(c["id"], [check(c["expect"], "chacha20", *fields)])


def poly1305(doc: dict[str, Any]) -> Iterator[Case]:
    for c in doc["cases"]:
        yield Case(c["id"], [check(c["expect"], "poly1305", c["key"], c["msg"])])


def poly1305_keygen(doc: dict[str, Any]) -> Iterator[Case]:
    """RFC 8439 section 2.6: the first 32 bytes of the key stream at counter 0."""
    for c in doc["cases"]:
        yield Case(c["id"], [check(c["expect"], "chacha20", c["key"], 0, c["nonce"], "00" * 32)])


def both_ways(key: str, nonce: str, aad: str, plaintext: str, sealed: str) -> list[Check]:
    return [
        check(sealed, "aead-seal", key, nonce, aad, plaintext),
        check(plaintext, "aead-open", key, nonce, aad, sealed),
    ]


def aead(doc: dict[str, Any]) -> Iterator[Case]:
    for c in doc["cases"]:
        sealed = c["expect"]["ciphertext"] + c["expect"]["tag"]
        yield Case(
            c["id"], both_ways(c["key"], c["nonce"], c["aad"], c["plaintext"], sealed)
        )


def wycheproof_aead(doc: dict[str, Any]) -> Iterator[Case]:
    for group, c in wycheproof_tests(doc):
        name = f"tcId {c['tcId']}"
        if group["ivSize"] != 96:
            reason = f"nonce of {group['ivSize']} bits; the API takes exactly 96"
            yield Case(name, skip=reason)
            continue
        sealed = c["ct"] + c["tag"]
        if c["result"] == "valid":
            yield Case(name, both_ways(c["key"], c["iv"], c["aad"], c["msg"], sealed))
        elif c["result"] == "invalid":
            fields = (c["key"], c["iv"], c["aad"], sealed)
            yield Case(name, [refused("not-authentic", "aead-open", *fields)])
        else:
            raise ValueError(f"{name}: unexpected result {c['result']!r}")


def x25519_rfc(doc: dict[str, Any]) -> Iterator[Case]:
    """RFC 7748. One round of the iterated test is a single call."""
    for c in doc["cases"]:
        if c["kind"] == "iterated" and c["iterations"] != 1:
            reason = f"{c['iterations']} chained calls; the runner does not loop that far"
            yield Case(c["id"], skip=reason)
            continue
        yield Case(c["id"], [check(c["expect"], "x25519", c["scalar"], c["u"])])


def wycheproof_x25519(doc: dict[str, Any]) -> Iterator[Case]:
    for _, c in wycheproof_tests(doc):
        if c["result"] not in ("valid", "acceptable"):
            raise ValueError(f"tcId {c['tcId']}: unexpected result {c['result']!r}")
        note = None
        if c["shared"] == "00" * 32:
            note = "all-zero shared secret, which a protocol must refuse"
        yield Case(
            f"tcId {c['tcId']}",
            [check(c["shared"], "x25519", c["private"], c["public"])],
            note=note,
        )
