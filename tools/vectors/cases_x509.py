"""Mappings for certificates and chains: the repository's own cases, the fields of their certificates,
and the cases converted from x509-limbo.

A limbo case is classified before it is run, from its own fields and certificates and never from an
answer. It is skipped only where the crate has to refuse, or cannot be asked, for a reason apart from
the point of the case.
"""

from __future__ import annotations

import ipaddress
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Iterator

from core import Case, Check, accepted, check, line, refused
from limbo_suite import pack, read_suite
from x509_known import KNOWN

VECTORS = Path(__file__).resolve().parent.parent.parent / "vectors"

CLIENT = "client authentication; the crate validates servers only"
NO_NAME = "no server name; validate_chain requires one"
CRL = "needs CRL or OCSP, which the crate does not do"
ALGORITHM = "unsupported key or signature algorithm (ML-DSA, DSA, P-192, ECDSA with SHA-1 and others)"
NOT_HERE = "has name constraints, and is only in the download of the suite: run with --limbo"
PATH = "needs path building; the given order is not a chain, and another one is"

KEYS = {
    "300d06092a864886f70d0101010500",  # rsaEncryption
    "301306072a8648ce3d020106082a8648ce3d030107",  # P-256
    "301006072a8648ce3d020106052b81040022",  # P-384
    "300506032b6570",  # Ed25519
}
SIGNATURES = {
    "300d06092a864886f70d01010b0500",  # RSA PKCS#1 v1.5 with SHA-256, SHA-384, SHA-512
    "300d06092a864886f70d01010c0500",
    "300d06092a864886f70d01010d0500",
    "300a06082a8648ce3d040302",  # ECDSA with SHA-256
    "300a06082a8648ce3d040303",  # ECDSA with SHA-384
    "300506032b6570",  # Ed25519
}


def parts(data: bytes) -> list[tuple[int, bytes, bytes]]:
    """The elements that fill `data`: tag, contents and all bytes of each. Lengths are not checked for
    their form; this only sorts cases."""
    out, at = [], 0
    while at < len(data):
        size, start = data[at + 1], at + 2
        if size >= 128:
            count = size - 128
            size, start = int.from_bytes(data[start : start + count], "big"), start + count
        if start + size > len(data):
            raise ValueError("an element ends after its input")
        out.append((data[at], data[start : start + size], data[at : start + size]))
        at = start + size
    return out


def outline(der: bytes) -> dict[str, Any] | None:
    """What the classification reads from a certificate, or None for one that has another shape."""
    try:
        outer = parts(parts(der)[0][1])
        tbs = parts(outer[0][1])
        if tbs[0][0] != 0xA0:
            tbs.insert(0, (0, b"", b""))
        return {
            "signature": outer[1][2].hex(),
            "issuer": tbs[3][2],
            "subject": tbs[5][2],
            "key": parts(tbs[6][1])[0][2].hex(),
        }
    except (IndexError, ValueError):
        return None


def links(leaf: dict[str, Any], middle: list[dict[str, Any]], anchors: list[dict[str, Any]]) -> bool:
    """Whether the certificates, in this order, are a chain by their names up to an anchor."""
    below = leaf
    for certificate in middle:
        if below["issuer"] != certificate["subject"]:
            return False
        below = certificate
    return any(below["issuer"] == anchor["subject"] for anchor in anchors)


def some_path(leaf: dict[str, Any], middle: list[dict[str, Any]], anchors: list[dict[str, Any]]) -> bool:
    """Whether some of the intermediates, in some order, lead by their names to an anchor."""
    seen: set[bytes] = set()
    wanted = [leaf["issuer"]]
    while wanted:
        name = wanted.pop()
        if name in seen:
            continue
        seen.add(name)
        if any(anchor["subject"] == name for anchor in anchors):
            return True
        wanted += [c["issuer"] for c in middle if c["subject"] == name]
    return False


def classify(case: dict[str, Any], pool: dict[str, bytes]) -> str | None:
    """Why the case is not run, or None. The first reason that fits is given."""
    if case["validation_kind"] != "SERVER":
        return CLIENT
    if case["expected_peer_name"] is None:
        return NO_NAME
    if case["crls"]:
        return CRL
    leaf = outline(pool[case["peer_certificate"]])
    middle = [outline(pool[n]) for n in case["untrusted_intermediates"]]
    anchors = [outline(pool[n]) for n in case["trusted_certs"]]
    if leaf is None or None in middle or None in anchors:
        return None
    if any(c["key"] not in KEYS for c in [leaf, *middle, *anchors]):
        return ALGORITHM
    if any(c["signature"] not in SIGNATURES for c in [leaf, *middle]):
        return ALGORITHM
    if not links(leaf, middle, anchors) and some_path(leaf, middle, anchors):
        return PATH
    return None


def most_of(case: dict[str, Any], pool: dict[str, bytes]) -> int:
    """`most` for validate_chain, which counts every certificate below the anchor. limbo's
    max_chain_depth counts intermediates that are not self-issued. Without one, the limit is set so
    that it cannot be the reason."""
    middle = case["untrusted_intermediates"]
    if case["max_chain_depth"] is None:
        return len(middle) + 1
    outlines = [outline(pool[n]) for n in middle]
    self_issued = sum(1 for c in outlines if c is not None and c["issuer"] == c["subject"])
    return case["max_chain_depth"] + 1 + self_issued


def asked(purpose: str = "Required", wildcards: bool = True, suffixes: Iterable[str] = (),
          lifetime: int | None = None, work: int = 250000, signatures: int = 32) -> tuple[str, ...]:
    """The fields of a request that say the policy. Without arguments they are what a client of the public
    web asks, without a list of suffixes and without a limit for the lifetime of the leaf: many leaves of
    x509-limbo are valid for a thousand years."""
    return (
        {"Required": "required", "IfPresent": "if-present"}[purpose],
        "wildcards" if wildcards else "no-wildcards",
        ",".join(suffix.encode("ascii").hex() for suffix in suffixes),
        "-" if lifetime is None else str(lifetime),
        str(work),
        str(signatures),
    )


def limbo_request(case: dict[str, Any], doc: dict[str, Any]) -> str:
    pool = doc["certificates"]
    when = datetime.fromisoformat(case["validation_time"] or doc["null_time"])
    peer = case["expected_peer_name"]
    if peer["kind"] == "IP":
        kind, name = "ip", ipaddress.ip_address(peer["value"]).packed
    elif peer["kind"] == "DNS":
        kind, name = "dns", peer["value"].encode("utf-8")
    else:
        raise ValueError(f"{case['id']}: unexpected kind of name {peer['kind']}")
    ders = {n: bytes.fromhex(h) for n, h in pool.items()}
    return line(
        "x509-chain",
        int(when.timestamp() // 1),
        most_of(case, ders),
        *asked(),
        kind,
        name.hex(),
        len(case["untrusted_intermediates"]),
        pool[case["peer_certificate"]],
        *(pool[n] for n in case["untrusted_intermediates"]),
        *(pool[n] for n in case["trusted_certs"]),
    )


def left_out(doc: dict[str, Any]) -> list[str]:
    """The cases that a file only counts."""
    left = doc.get("left_out", {"accept": {}, "refuse": {}})
    ids = [f"bettertls::{part}::tc{number}"
           for result in ("accept", "refuse") for part, numbers in left[result].items() for number in numbers]
    if len(set(ids) | {c["id"] for c in doc["cases"]}) != len(ids) + len(doc["cases"]):
        raise ValueError("a case is there twice")
    return ids


def downloaded(download: Path) -> Iterator[Case]:
    """The cases that limbo-bettertls.json only counts, from limbo.json itself."""
    doc = json.loads((VECTORS / "x509/limbo-bettertls.json").read_text(encoding="utf-8"))
    wanted = set(left_out(doc))
    refused_ones = {f"bettertls::{part}::tc{n}" for part, numbers in doc["left_out"]["refuse"].items() for n in numbers}
    for case in read_suite(download):
        if case["id"] in wanted:
            one = pack([case], doc["null_time"])
            if (one["cases"][0]["expect"] == "refuse") != (case["id"] in refused_ones):
                raise ValueError(f"{case['id']}: the file says another result")
            wanted.remove(case["id"])
            yield from limbo(one)
    if wanted:
        raise ValueError(f"{len(wanted)} cases are not in the download")


def limbo(doc: dict[str, Any]) -> Iterator[Case]:
    ders = {name: bytes.fromhex(text) for name, text in doc["certificates"].items()}
    for c in doc["cases"]:
        reason = classify(c, ders)
        if reason is not None:
            if c["id"] in KNOWN:
                raise ValueError(f"{c['id']}: a known disagreement that is not run")
            yield Case(c["id"], skip=reason)
            continue
        request = limbo_request(c, doc)
        if c["id"] in KNOWN:
            finding, answer = KNOWN[c["id"]]
            if (answer == "ok") == (c["expect"] == "accept"):
                raise ValueError(f"{c['id']}: the known answer {answer} is no disagreement")
            yield Case(c["id"], [Check(request, answer)], known=finding)
        elif c["expect"] == "accept":
            yield Case(c["id"], [Check(request, "ok")])
        else:
            yield Case(c["id"], [Check(request, how="refused-any")])
    for label in left_out(doc):
        yield Case(label, skip=NOT_HERE)


def has_version(der: str) -> bool:
    """Whether a version is written, as in every certificate but those of version 1."""
    return parts(parts(parts(bytes.fromhex(der))[0][1])[0][1])[0][0] == 0xA0


def own_chain(c: dict[str, Any], pool: dict[str, str]) -> Case:
    """A chain case of certificates.json. An accepted one also checks every signature on its own and
    the name of the leaf; a WrongName one, that the name does not match. `x509-match-dns` knows no
    policy, so a case where the policy refuses a wildcard asks for the opposite there."""
    if "ip" in c:
        kind, name, match = "ip", ipaddress.ip_address(c["ip"]).packed.hex(), "x509-match-ip"
    else:
        kind, name, match = "dns", c["host"].encode().hex(), "x509-match-dns"
    chain = [c["leaf"], *c["intermediates"]]
    fields = (c["now"], c["most"], *asked(**c["policy"]), kind, name, len(c["intermediates"]),
              *(pool[n] for n in chain), *(pool[n] for n in c["anchors"]))
    if c["expect"] != "OK":
        checks = [refused(c["expect"], "x509-chain", *fields)]
        if c["expect"] == "WrongName":
            policy = c["policy"]
            if policy["suffixes"] or not policy["wildcards"]:
                checks.append(check("true", match, pool[c["leaf"]], name))
            else:
                checks.append(refused("no-match", match, pool[c["leaf"]], name))
        return Case(c["id"], checks)
    checks = [check("ok", "x509-chain", *fields), check("true", match, pool[c["leaf"]], name)]
    checks += [check("ok", "x509-verify", pool[low], pool[high]) for low, high in zip(chain, chain[1:])]
    # `x509-verify` reads the issuer with `parse_certificate`, which takes no root of version 1.
    if len(c["anchors"]) == 1 and has_version(pool[c["anchors"][0]]):
        checks.append(check("ok", "x509-verify", pool[chain[-1]], pool[c["anchors"][0]]))
    return Case(c["id"], checks)


def own(doc: dict[str, Any]) -> Iterator[Case]:
    pool = doc["certificates"]
    for c in doc["cases"]:
        if c["kind"] == "chain":
            yield own_chain(c, pool)
        elif c["kind"] in ("reading", "root"):
            place, request = {"reading": ("certificate", "x509-parse"), "root": ("anchor", "x509-anchor")}[c["kind"]]
            der = pool[c["certificate"]]
            if c["expect"] == "OK":
                yield Case(c["id"], [accepted(request, der)])
            else:
                yield Case(c["id"], [refused(f"{place}:{c['expect']}", request, der)])
        else:
            raise ValueError(f"{c['id']}: unknown kind {c['kind']}")


def fields(doc: dict[str, Any]) -> Iterator[Case]:
    pool = json.loads((VECTORS / "x509/certificates.json").read_text(encoding="utf-8"))["certificates"]
    for c in doc["cases"]:
        request = {"certificate": "x509-parse", "anchor": "x509-anchor"}[c["as"]]
        yield Case(c["id"], [check(c["expect"], request, pool[c["certificate"]])])
