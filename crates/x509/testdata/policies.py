"""The cases about what the caller asks of a chain, and about trust anchors that were certificates. Also one of each refusal
that the first cases don't have."""

from __future__ import annotations

from pathlib import Path

from build import *
from cases import FROM_SECONDS, HOST, NOW

LONG_AGO = dict(start=utc("260101000000Z"), end=LONG)
OPENS, CLOSES = 1782864000, 1796083200  # 2026-07-01 and 2026-12-01
ENDED = dict(start=utc("200101000000Z"), end=utc("210101000000Z"))


def policies(folder: Path, pool: dict[str, bytes]) -> list[dict]:
    out: list[dict] = []
    root, middle, other, leaf = (Key(folder, f"p-{x}") for x in ("root", "int", "other", "leaf"))
    good = [SIGNS, purposes(SERVER), dns(HOST.encode())]
    ca = [basic(), CERTIFIES]

    def case(ident, leaf, middle, expect, why, anchors=("p-root",), now=NOW, host=HOST, **asked):
        out.append(dict(id=ident, kind="chain", why=why, leaf=leaf, intermediates=list(middle), anchors=list(anchors), now=now,
                        most=8, policy=policy(**asked), expect=expect, host=host))

    def add(label, issuer, signer, subject, info, extensions, **change) -> str:
        change.setdefault("serial", integer(bytes([1 + len(pool)])))
        more = [] if extensions is None else extensions + linked(signer, info)
        pool[label] = certificate(issuer, signer, subject, info, None if extensions is None else more, **change)
        return label

    def anchor(ident, extensions, **change) -> str:
        """A certificate of the root itself: the same name and key, and something else about its use."""
        fields = dict(LONG_AGO)
        fields.update(change)
        return add("p-root-" + ident, "p root", root, "p root", root.info, extensions, **fields)

    add("p-root", "p root", root, "p root", root.info, ca, **LONG_AGO)
    add("p-int", "p root", root, "p int", middle.info, ca, **LONG_AGO)
    add("p-leaf", "p int", middle, "p leaf", leaf.info, good)
    add("p-direct", "p root", root, "p leaf", leaf.info, good)

    # Wildcards right below a suffix of the caller. openssl has no such list.
    add("p-wild", "p int", middle, "p leaf", leaf.info,
        [SIGNS, purposes(SERVER), dns(b"*.co.example", b"*.shop.co.example", b"one.co.example")])
    wild = ("p-wild", ["p-int"])
    case("wildcard_below_a_suffix", *wild, "WrongName", "*.co.example, and co.example is a suffix.", host="a.co.example",
         suffixes=["co.example"])
    case("wildcard_below_the_second_suffix", *wild, "WrongName", "Each suffix counts.", host="a.co.example",
         suffixes=["example", "co.example"])
    case("suffix_in_capitals", *wild, "WrongName", "The case of the letters of the name doesn't count.", host="A.CO.example",
         suffixes=["co.example"])
    case("wildcard_without_a_list", *wild, "OK", "No list means that only names of one label are suffixes.", host="a.co.example")
    case("wildcard_below_other_suffixes", *wild, "OK", "Neither the name nor the parent of the wildcard is a suffix.", host="a.co.example",
         suffixes=["example", "o.example", "shop.co.example"])
    case("wildcard_two_below_a_suffix", *wild, "OK", "*.shop.co.example has a label between.", host="a.shop.co.example",
         suffixes=["co.example"])
    case("name_below_a_suffix", *wild, "OK", "A name without a wildcard.", host="one.co.example", suffixes=["co.example"])
    case("no_wildcards", *wild, "WrongName", "The caller wants none.", host="a.shop.co.example", wildcards=False)
    case("name_without_wildcards", *wild, "OK", "Names without one still count.", host="one.co.example", wildcards=False)

    # The other rules of the Public Suffix List.
    case("wildcard_rule", *wild, "WrongName", "*.example makes co.example a suffix.", host="a.co.example", suffixes=["*.example"])
    case("wildcard_rule_two_below", *wild, "OK", "Its star is one label.", host="a.shop.co.example", suffixes=["*.example"])
    case("exception_rule", *wild, "OK", "co.example is an exception.", host="a.co.example", suffixes=["*.example", "!co.example"])
    case("exception_for_another", *wild, "WrongName", "The exception is for another name.", host="a.co.example",
         suffixes=["*.example", "!no.example"])
    case("longest_rule", *wild, "WrongName", "*.co.example is longer than example.", host="a.shop.co.example",
         suffixes=["example", "*.co.example"])
    case("wildcard_rule_for_the_name", *wild, "WrongName", "*.co.example makes a.co.example a suffix, and co.example is none.",
         host="a.co.example", suffixes=["example", "*.co.example"])
    case("wildcard_rule_and_exception", *wild, "WrongName", "a.co.example is an exception, and *.co.example is a rule.",
         host="a.co.example", suffixes=["example", "*.co.example", "!a.co.example"])
    case("exception_to_the_longest", *wild, "OK", "An exception counts before a longer rule.", host="a.shop.co.example",
         suffixes=["*.co.example", "co.example", "!shop.co.example"])

    # For how long the leaf is valid: 365 days and one second, because both ends count.
    year = 365 * 24 * 60 * 60
    case("lifetime_as_long", "p-leaf", ["p-int"], "OK", "As long as is allowed.", lifetime=year + 1)
    case("lifetime_too_long", "p-leaf", ["p-int"], "LifetimeTooLong", "One second longer.", lifetime=year)

    # The dates of the anchor. Both ends belong to it.
    dated = anchor("dated", ca, start=utc("260701000000Z"), end=utc("261201000000Z"))
    one = ("p-direct", [])
    case("anchor_one_second_early", *one, "AnchorNotYetValid", "One second before notBefore of the anchor.", [dated], OPENS - 1)
    case("anchor_first_second", *one, "OK", "notBefore of the anchor.", [dated], OPENS)
    case("anchor_last_second", *one, "OK", "notAfter of the anchor.", [dated], CLOSES)
    case("anchor_one_second_late", *one, "AnchorExpired", "One second after notAfter of the anchor.", [dated], CLOSES + 1)
    case("anchor_ended_under_a_chain", "p-leaf", ["p-int"], "AnchorExpired", "The same with a certificate between.", [dated])
    case("ended_and_good_anchor", *one, "OK", "Another anchor with the same name and key hasn't ended.", [dated, "p-root"])
    case("leaf_before_anchor", *one, "NotYetValid", "The leaf is looked at first.", [dated], FROM_SECONDS - 1)

    # Its purposes.
    clients = anchor("clients", [*ca, purposes(CLIENT)])
    case("anchor_for_clients", *one, "AnchorPurpose", "extKeyUsage of the anchor without serverAuth.", [clients])
    case("anchor_for_any", *one, "AnchorPurpose", "anyExtendedKeyUsage isn't enough.", [anchor("any", [*ca, purposes(ANYTHING)])])
    case("anchor_for_servers", *one, "OK", "serverAuth and clientAuth.", [anchor("servers", [*ca, purposes(CLIENT, SERVER)])])
    case("anchor_ended_for_clients", *one, "AnchorExpired", "The dates come first.", [anchor("both", [*ca, purposes(CLIENT)], **ENDED)])

    # Its pathLenConstraint, which RFC 5280 has no rule for: an anchor there is only a name and a key.
    zero = anchor("zero", [basic(TRUE, integer(b"\x00")), CERTIFIES])
    single = anchor("one", [basic(TRUE, integer(b"\x01")), CERTIFIES])
    add("p-low", "p int", middle, "p low", other.info, ca, **LONG_AGO)
    add("p-low-leaf", "p low", other, "p leaf", leaf.info, good)
    case("anchor_with_length_0", *one, "OK", "Nothing is between.", [zero])
    case("anchor_with_length_0_too_long", "p-leaf", ["p-int"], "AnchorPathTooLong", "One certificate is between.", [zero])
    case("anchor_with_length_1", "p-leaf", ["p-int"], "OK", "One certificate is between.", [single])
    case("anchor_with_length_1_too_long", "p-low-leaf", ["p-low", "p-int"], "AnchorPathTooLong", "Two are between.", [single])
    renewed = add("p-renewed", "p root", root, "p root", other.info, ca, **LONG_AGO)
    add("p-renewed-leaf", "p root", other, "p leaf", leaf.info, good)
    case("anchor_with_length_0_self_issued", "p-renewed-leaf", [renewed], "OK", "The one between is self-issued.", [zero])

    # Its name constraints, and roots that only `parse_anchor` reads.
    constraint = ext(30, seq(tlv(0xA0, seq(tlv(0x82, b"example.com")))), TRUE)
    case("anchor_with_constraints", *one, "OK", "nameConstraints that allow the name.", [anchor("limited", [*ca, constraint])])
    old = anchor("v1", None, version=b"")
    case("anchor_of_version_1", *one, "OK", "A root without a version and without extensions.", [old])
    case("anchor_of_version_1_ended", *one, "AnchorExpired", "Its dates count too.", [anchor("v1-ended", None, version=b"", **ENDED)])

    # The leaf.
    def server(ident, expect, why, extensions=good, info=leaf.info, **asked):
        label = add("p-" + ident.replace("_", "-"), "p int", middle, "p leaf", info, extensions)
        case(ident, label, ["p-int"], expect, why, **asked)

    server("leaf_with_ca", "LeafIsAuthority", "cA is TRUE.", [basic(), *good])
    server("leaf_with_1024_bits", "BadKey", "RSA with 1024 bits.",
           info=Key(folder, "p-weak", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:1024").info)
    curve = Key(folder, "p-curve", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256").info
    server("leaf_with_no_point", "BadKey", "A last byte that isn't on P-256.", info=curve[:-1] + bytes([curve[-1] ^ 1]))
    server("leaf_with_small_order", "BadKey", "The neutral element of edwards25519.", info=seq(ED25519, bits(bytes([1]) + bytes(31))))
    server("leaf_certifies", "WrongUsage", "keyCertSign without cA.", [usage(0x84, 2), *good[1:]])
    return out
