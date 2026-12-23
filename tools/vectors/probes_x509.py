"""Probes of the requests for certificates and chains, on the RSA chain of
vectors/x509/certificates.json, which this repository made."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator

from cases_x509 import asked
from core import Case
from probes_common import gives, refuses

VECTORS = Path(__file__).resolve().parent.parent.parent / "vectors"
NOW = 1798000000


def listed(*rules: str) -> str:
    return ",".join(rule.encode().hex() for rule in rules)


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

    limits = "from=1767225600 to=2713910399 servers=true pathlen=- constraints=-"
    subject = report["rsa-root"].split(" subject=")[1].split(" ")[0]
    yield gives("x509-anchor reads a root", f"subject={subject} key=rsa {limits}", "x509-anchor", root)
    yield refuses("x509-anchor refuses a byte after the certificate", "anchor:Malformed", "x509-anchor", root + "00")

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
              certificates: list[str], count: int, **policy: Any) -> Case:
        values = (now, most, *asked(**policy), kind, server, count, *certificates)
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
    yield chain("x509-chain with a short lifetime", "LifetimeTooLong", NOW, 8, "dns", name, whole, 1, lifetime=86400)
    yield chain("x509-chain with no work allowed", "ok", NOW, 8, "dns", name, whole, 1, work=0)
    limited = [pool["n-leaf"], pool["n-two-trees"], pool["n-root"]]
    yield chain("x509-chain with name constraints", "ok", NOW, 8, "dns", name, limited, 1, work=6)
    yield chain("x509-chain with too many of them", "TooMuchWork", NOW, 8, "dns", name, limited, 1, work=5)
    yield chain("x509-chain with as many signatures as it needs", "ok", NOW, 8, "dns", name, whole, 1, signatures=2)
    yield chain("x509-chain with one less", "TooMuchWork", NOW, 8, "dns", name, whole, 1, signatures=1)
    yield gives("x509-suffix-rules takes a list", "ok", "x509-suffix-rules", listed("com", "*.ck", "!www.ck"))
    yield gives("x509-suffix-rules takes no rules", "ok", "x509-suffix-rules", "-")
    yield gives("x509-suffix-rules finds the first bad rule", "1", "x509-suffix-rules", listed("com", "a.*.com", "Com"))
    yield chain("x509-chain with a list in capitals", "BadSuffixRules", NOW, 8, "dns", name, whole, 1, suffixes=["Com"])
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

    # x509-limbo has a chain with the name *.co.uk and says that clients should refuse it, but it brings no
    # list of suffixes. With one that has co.uk, the crate does.
    limbo = json.loads((VECTORS / "x509/limbo-other.json").read_text(encoding="utf-8"))
    [case] = [c for c in limbo["cases"] if c["id"] == "webpki::san::public-suffix-multi-label-wildcard-san"]
    pair = [limbo["certificates"][case["peer_certificate"]], limbo["certificates"][case["trusted_certs"][0]]]
    host = case["expected_peer_name"]["value"].encode().hex()
    yield chain("x509-chain takes *.co.uk without a list", "ok", NOW, 8, "dns", host, pair, 0)
    yield chain("x509-chain refuses *.co.uk with co.uk in the list", "WrongName", NOW, 8, "dns", host, pair, 0,
                suffixes=["com", "co.uk"])
    yield chain("x509-chain refuses *.co.uk with *.uk in the list", "WrongName", NOW, 8, "dns", host, pair, 0,
                suffixes=["*.uk"])
    yield chain("x509-chain takes *.co.uk with an exception", "ok", NOW, 8, "dns", host, pair, 0,
                suffixes=["*.uk", "!co.uk"])
    yield chain("x509-chain refuses *.co.uk without wildcards", "WrongName", NOW, 8, "dns", host, pair, 0,
                wildcards=False)
