"""Probes of the requests for certificates and chains, on the RSA chain of
vectors/x509/certificates.json, which this repository made."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterator

from core import Case
from probes_common import gives, refuses

VECTORS = Path(__file__).resolve().parent.parent.parent / "vectors"
NOW = 1798000000


def x509_probes() -> Iterator[Case]:
    pool = json.loads((VECTORS / "x509/certificates.json").read_text(encoding="utf-8"))["certificates"]
    fields = json.loads((VECTORS / "x509/fields.json").read_text(encoding="utf-8"))["cases"]
    report = {c["id"]: c["expect"] for c in fields}
    root, middle, leaf = pool["rsa-root"], pool["rsa-int"], pool["rsa-leaf"]
    name, other = b"server.example.com".hex(), b"other.example.com".hex()
    address, another = "c0000207", "c0000208"

    yield gives("x509-parse reads a leaf", report["rsa-leaf"], "x509-parse", leaf)
    yield refuses("x509-parse refuses a byte after the certificate", "certificate:Malformed",
                  "x509-parse", leaf + "00")

    yield gives("x509-verify takes the issuer's key", "ok", "x509-verify", leaf, middle)
    yield refuses("x509-verify refuses another key", "signature", "x509-verify", leaf, root)
    yield refuses("x509-verify: a child that is none", "child:Malformed", "x509-verify", "00", root)
    yield refuses("x509-verify: an issuer that is none", "issuer:Malformed", "x509-verify", leaf, "00")

    yield gives("x509-host-name takes a name", "true", "x509-host-name", name)
    yield refuses("x509-host-name refuses a dot at the end", "not-a-host-name", "x509-host-name",
                  name + "2e")

    yield gives("x509-match-dns finds the name", "true", "x509-match-dns", leaf, name)
    yield refuses("x509-match-dns refuses another name", "no-match", "x509-match-dns", leaf, other)
    yield gives("x509-match-ip finds the address", "true", "x509-match-ip", leaf, address)
    yield refuses("x509-match-ip refuses another address", "no-match", "x509-match-ip", leaf, another)

    def chain(label: str, expected: str, now: int, most: int, kind: str, server: str,
              certificates: list[str], count: int) -> Case:
        values = (now, most, kind, server, count, *certificates)
        if expected == "ok":
            return gives(label, "ok", "x509-chain", *values)
        return refuses(label, expected, "x509-chain", *values)

    whole = [leaf, middle, root]
    yield chain("x509-chain takes a chain", "ok", NOW, 8, "dns", name, whole, 1)
    yield chain("x509-chain takes it for an address", "ok", NOW, 8, "ip", address, whole, 1)
    yield chain("x509-chain refuses another name", "WrongName", NOW, 8, "dns", other, whole, 1)
    yield chain("x509-chain refuses another address", "WrongName", NOW, 8, "ip", another, whole, 1)
    yield chain("x509-chain at time 0", "NotYetValid", 0, 8, "dns", name, whole, 1)
    yield chain("x509-chain far later", "Expired", 4000000000, 8, "dns", name, whole, 1)
    yield chain("x509-chain with a limit of one", "TooLong", NOW, 1, "dns", name, whole, 1)
    yield chain("x509-chain without an anchor", "UntrustedRoot", NOW, 8, "dns", name, [leaf, middle], 1)
    yield chain("x509-chain without the intermediate", "UntrustedRoot", NOW, 8, "dns", name,
                [leaf, root], 0)
    yield chain("x509-chain: an anchor that is none", "anchor:Malformed", NOW, 8, "dns", name,
                [leaf, middle, "00"], 1)
    yield chain("x509-chain: a leaf that is none", "leaf:Malformed", NOW, 8, "dns", name,
                ["00", middle, root], 1)
    yield chain("x509-chain: an intermediate that is none", "intermediate:Malformed", NOW, 8, "dns",
                name, [leaf, "00", root], 1)
    yield chain("x509-chain passes over an anchor that is none", "ok", NOW, 8, "dns", name,
                [leaf, middle, "00", root], 1)
