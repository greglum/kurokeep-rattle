"""The mapping from each vector file to request lines and expected answers.

To add an algorithm: add a request handler to crates/vecrun, write one mapping function here and
list its files in FILES.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any, Callable, Iterator


@dataclasses.dataclass
class Check:
    """One request line and its answer. `expected` is `None` for "accepted, whatever the text"."""

    request: str
    expected: str | None

    def holds(self, answer: str | None) -> bool:
        if answer is None:
            return False
        if self.expected is None:
            return answer != "none" and not answer.startswith("error")
        return answer == self.expected

    def describe(self) -> str:
        return "accepted (hex of the printed text)" if self.expected is None else self.expected


@dataclasses.dataclass
class Case:
    """A vector case passes when all its checks hold."""

    id: str
    checks: list[Check] = dataclasses.field(default_factory=list)
    skip: str | None = None
    informational: bool = False
    note: str | None = None


def field(hex_text: str) -> str:
    """A byte string as the protocol writes it."""
    return hex_text or "-"


def line(op: str, *fields: object) -> str:
    return " ".join([op, *(field(str(value)) for value in fields)])


def check(expected: str | None, op: str, *fields: object) -> Check:
    return Check(line(op, *fields), None if expected is None else field(expected))


def sha256(doc: dict[str, Any]) -> Iterator[Case]:
    for c in doc["cases"]:
        message = c["msg"] * c.get("repeat", 1)
        yield Case(c["id"], [check(c["expect"], "sha256", message)])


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


def wycheproof_tests(doc: dict[str, Any]) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    tests = [(group, test) for group in doc["testGroups"] for test in group["tests"]]
    if len(tests) != doc["numberOfTests"]:
        raise ValueError(f"{len(tests)} tests, but numberOfTests is {doc['numberOfTests']}")
    yield from tests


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
            yield Case(name, [check("none", "aead-open", c["key"], c["iv"], c["aad"], sealed)])
        else:
            raise ValueError(f"{name}: unexpected result {c['result']!r}")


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


def base64_text(doc: dict[str, Any]) -> Iterator[Case]:
    """`expect` holds the ASCII bytes of the published text."""
    for c in doc["cases"]:
        yield Case(
            c["id"],
            [
                check(c["expect"], "base64-encode", c["input"]),
                check(c["input"], "base64-decode", c["expect"]),
            ],
        )


def base16_text(doc: dict[str, Any]) -> Iterator[Case]:
    """The published text is uppercase and the hex crate is lowercase, so lowercase it first."""
    for c in doc["cases"]:
        text = bytes.fromhex(c["expect"]).lower().hex()
        yield Case(
            c["id"],
            [check(text, "hex-encode", c["input"]), check(c["input"], "hex-decode", text)],
            note="published uppercase text compared in lowercase",
        )


def json_texts(doc: dict[str, Any]) -> Iterator[Case]:
    for c in doc["cases"]:
        if c["id"].startswith("i_"):
            checks = [check(None, "json-parse-print", c["input"])]
            yield Case(c["id"], checks, informational=True)
        elif c["expect"] == "accept":
            yield Case(c["id"], [check(None, "json-parse-print", c["input"])])
        elif c["expect"] == "reject":
            yield Case(c["id"], [check("none", "json-parse-print", c["input"])])
        else:
            raise ValueError(f"{c['id']}: unexpected expect {c['expect']!r}")


FILES: dict[str, Callable[[dict[str, Any]], Iterator[Case]]] = {
    "hash/sha256.json": sha256,
    "hash/sha256-extra.json": sha256,
    "aead/chacha20.json": chacha20,
    "aead/poly1305.json": poly1305,
    "aead/poly1305-keygen.json": poly1305_keygen,
    "aead/chacha20-poly1305.json": aead,
    "wycheproof/chacha20_poly1305_test.json": wycheproof_aead,
    "wycheproof/x25519_test.json": wycheproof_x25519,
    "encoding/base64.json": base64_text,
    "encoding/base16.json": base16_text,
    "json/rfc8259.json": json_texts,
    "json/jsontestsuite.json": json_texts,
}


def load_cases(vectors: Path, name: str) -> list[Case]:
    doc = json.loads((vectors / name).read_text(encoding="utf-8"))
    return list(FILES[name](doc))
