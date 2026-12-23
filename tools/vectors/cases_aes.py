"""Mappings for the `aes_gcm` crate: the block cipher and AES-128-GCM and AES-256-GCM."""

from __future__ import annotations

from typing import Any, Callable, Iterator

from core import Case, Check, check, refused, wycheproof_tests


def block(op: str) -> Callable[[dict[str, Any]], Iterator[Case]]:
    def cases(doc: dict[str, Any]) -> Iterator[Case]:
        for c in doc["cases"]:
            yield Case(c["id"], [check(c["expect"], op, c["key"], c["plaintext"])])

    return cases


def shape_skip(key: str, nonce: str, tag: str) -> str | None:
    """Why the API cannot take these, or None."""
    if len(key) not in (32, 64):
        return f"AES-{len(key) * 4} is not offered"
    if len(nonce) != 24:
        return "the nonce is not 96 bits; the API takes exactly 96"
    if len(tag) != 32:
        return f"tag of {len(tag) * 4} bits; the API takes exactly 128"
    return None


def both_ways(key: str, nonce: str, aad: str, plaintext: str, sealed: str) -> list[Check]:
    return [
        check(sealed, "aes-gcm-seal", key, nonce, aad, plaintext),
        check(plaintext, "aes-gcm-open", key, nonce, aad, sealed),
    ]


def gcm(doc: dict[str, Any]) -> Iterator[Case]:
    """The NIST file has two shapes: encryptions, whose `expect` holds ciphertext and tag, and
    decryptions that must fail, which give them as inputs."""
    for c in doc["cases"]:
        expect = c["expect"]
        decryption = "tag" in c
        tag = c["tag"] if decryption else expect["tag"]
        skip = shape_skip(c["key"], c["iv"], tag)
        if skip is not None:
            yield Case(c["id"], skip=skip)
            continue
        key, nonce, aad = c["key"], c["iv"], c["aad"]
        if decryption:
            if expect["valid"]:
                raise ValueError(f"{c['id']}: a valid decryption, which this mapping does not know")
            sealed = c["ciphertext"] + tag
            yield Case(c["id"], [refused("not-authentic", "aes-gcm-open", key, nonce, aad, sealed)])
        else:
            if not expect["valid"]:
                raise ValueError(f"{c['id']}: an invalid encryption")
            sealed = expect["ciphertext"] + tag
            yield Case(c["id"], both_ways(key, nonce, aad, c["plaintext"], sealed))


def wycheproof_gcm(doc: dict[str, Any]) -> Iterator[Case]:
    for group, c in wycheproof_tests(doc):
        name = f"tcId {c['tcId']}"
        if c["result"] not in ("valid", "invalid"):
            raise ValueError(f"{name}: unexpected result {c['result']!r}")
        if (len(c["key"]) * 4, len(c["iv"]) * 4) != (group["keySize"], group["ivSize"]):
            raise ValueError(f"{name}: key or nonce is not of the group's size")
        skip = shape_skip(c["key"], c["iv"], c["tag"])
        if skip is not None:
            yield Case(name, skip=skip)
            continue
        sealed = c["ct"] + c["tag"]
        if c["result"] == "valid":
            yield Case(name, both_ways(c["key"], c["iv"], c["aad"], c["msg"], sealed))
        else:
            fields = (c["key"], c["iv"], c["aad"], sealed)
            yield Case(name, [refused("not-authentic", "aes-gcm-open", *fields)])
