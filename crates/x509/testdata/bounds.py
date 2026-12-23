"""The cases about wildcards right below a rule `*.` of the Public Suffix List, about what can't be a trust anchor, about how many
signatures may be checked, and about the exponents of RSA keys. The limits for the size and the lists of one certificate are in
src/tests/caps.rt and in tools/vectors/probes_caps.py, because such certificates are large."""

from __future__ import annotations

from pathlib import Path

from build import *
from cases import HOST, NOW


def bounds(folder: Path, pool: dict[str, bytes]) -> list[dict]:
    out: list[dict] = []
    root, middle, leaf = (Key(folder, f"b-{k}") for k in ("root", "int", "leaf"))
    ca, good = [basic(), CERTIFIES], [SIGNS, purposes(SERVER)]
    long_ago = dict(start=utc("260101000000Z"), end=LONG)

    def add(label, issuer, signer, subject, info, extensions, **change):
        pool[label] = certificate(issuer, signer, subject, info, [*extensions, *linked(signer, info)], **change)
        return label

    def case(ident, leaf, middle, expect, why, anchors=("b-root",), host=HOST, **asked):
        out.append(dict(id="bounds_" + ident, kind="chain", why=why, leaf=leaf, intermediates=list(middle), anchors=list(anchors), now=NOW,
                        most=8, policy=policy(**asked), expect=expect, host=host))

    add("b-root", "b root", root, "b root", root.info, ca, **long_ago)
    add("b-int", "b root", root, "b int", middle.info, ca, **long_ago)

    # A rule `*.P` without one for P, as the list has them.
    add("b-wild", "b int", middle, "b leaf", leaf.info,
        [names_of(b"*.sch.uk", b"*.kobe.jp", b"*.city.kobe.jp", b"*.compute.example.com", b"city.kobe.jp"), *good])
    wild = ("b-wild", ["b-int"])
    schools, city, hosting = ["uk", "*.sch.uk"], ["jp", "*.kobe.jp", "!city.kobe.jp"], ["com", "*.compute.example.com"]
    no = "WrongName"
    case("wildcard_for_suffixes", *wild, no, "myschool.sch.uk is a public suffix.", host="myschool.sch.uk", suffixes=schools)
    case("wildcard_for_suffixes_two", *wild, no, "The same for c.kobe.jp.", host="c.kobe.jp", suffixes=city)
    case("wildcard_for_suffixes_three", *wild, no, "The same for a.compute.example.com.", host="a.compute.example.com", suffixes=hosting)
    case("wildcard_beside_an_exception", *wild, "OK", "city.kobe.jp is in the certificate itself.", host="city.kobe.jp", suffixes=city)
    case("wildcard_below_an_exception", *wild, "OK", "The exception is no public suffix.", host="www.city.kobe.jp", suffixes=city)
    add("b-exception", "b int", middle, "b leaf", leaf.info, [names_of(b"*.kobe.jp"), *good])
    case("wildcard_for_an_exception", "b-exception", ["b-int"], no, "city.kobe.jp is no public suffix, and *.kobe.jp is a rule.",
         host="city.kobe.jp", suffixes=city)
    case("wildcard_without_that_rule", "b-exception", ["b-int"], "OK", "Without it, *.kobe.jp is like others.", host="city.kobe.jp", suffixes=["jp"])
    case("wildcard_for_a_listed_name", "b-exception", ["b-int"], no, "The name of the server is a suffix by a rule of its own.",
         host="shops.kobe.jp", suffixes=["jp", "shops.kobe.jp"])

    # Each certificate counts once for each anchor that has the name of its issuer, and each one between once more.
    add("b-direct", "b root", root, "b leaf", leaf.info, [names_of(HOST.encode()), *good])
    add("b-leaf", "b int", middle, "b leaf", leaf.info, [names_of(HOST.encode()), *good])
    pair, many = ("b-leaf", ["b-int"]), "TooMuchWork"
    case("signatures", *pair, "OK", "One certificate between, and one anchor.", signatures=2)
    case("signatures_over", *pair, many, "One less.", signatures=1)
    case("signatures_usual", *pair, "OK", "31 anchors with the same name.", ["b-root"] * 31)
    case("signatures_usual_over", *pair, many, "32 of them.", ["b-root"] * 32)
    case("signatures_of_leaf", "b-direct", [], "OK", "Two anchors that may have signed the leaf.", ["b-root"] * 2, signatures=2)
    case("signatures_of_leaf_over", "b-direct", [], many, "Three.", ["b-root"] * 3, signatures=2)
    case("signatures_of_others", *pair, "OK", "Anchors with other names don't count.", ["b-int-as-root", "b-root"], signatures=3)
    case("signatures_of_what_is_not_used", "b-direct", ["b-int", "b-int"], many, "What was sent above the anchor counts.", signatures=4)
    add("b-int-as-root", "b int", middle, "b int", middle.info, ca, **long_ago)

    # The exponent of an RSA key is at most 65537. The rsa crate takes more.
    for size, expect, bad in ((3, "OK", "OK"), (43147, "OK", "OK"), (65539, "BadKey", "BadSignature")):
        key = Key(folder, f"b-rsa-{size}", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048", "-pkeyopt", f"rsa_keygen_pubexp:{size}")
        add(f"b-leaf-e{size}", "b int", middle, "b leaf", key.info, [names_of(HOST.encode()), *good])
        case(f"exponent_{size}", f"b-leaf-e{size}", ["b-int"], expect, f"The key of the server has the exponent {size}.")
        add(f"b-int-e{size}", "b root", root, "b int", key.info, ca, **long_ago)
        add(f"b-leaf-of-e{size}", "b int", key, "b leaf", leaf.info, [names_of(HOST.encode()), *good], inner=RSA_SHA256)
        case(f"exponent_{size}_of_authority", f"b-leaf-of-e{size}", [f"b-int-e{size}"], bad, "The key of the authority has it.")

    # What can't be the certificate of a root.
    def reading(ident, extensions, expect, why, **change):
        label = "b-as-root-" + ident.replace("_", "-")
        pool[label] = certificate("b", root, "b", root.info, extensions, signature=lambda _: b"\x00", **change)
        out.append(dict(id="as_root_" + ident, kind="root", why=why, certificate=label, expect=expect))

    refused = "AnchorNotAuthority"
    reading("only_a_name", [names_of(HOST.encode())], refused, "A server with a subjectAltName and nothing that says what it may do.")
    reading("a_server", [names_of(HOST.encode()), purposes(SERVER)], refused, "The same with extKeyUsage.")
    reading("unknown_only", [seq(oid("2a03"), octets(b"\x00"))], refused, "Its only extension isn't known here.")
    reading("no_extensions", None, "OK", "Version 3 without extensions, as some old roots.")
    reading("version_1", None, "OK", "Version 1.", version=b"")
    reading("authority", [basic()], "OK", "basicConstraints with cA.")
    return out


def names_of(*hosts: bytes) -> bytes:
    return ext(17, seq(*(tlv(0x82, h) for h in hosts)))
