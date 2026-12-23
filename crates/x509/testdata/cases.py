"""The cases: which certificates there are, what is asked, and what the answer should be."""

from __future__ import annotations

from pathlib import Path

from build import *
from issue import KINDS, LEAF, chain, issue

NOW = 1798000000  # 2026-12-23
FROM_SECONDS = 1780272000  # 2026-06-01, notBefore of the server certificates
UNTIL_SECONDS = 1811808000  # 2027-06-01, notAfter
IN_2045 = 2366841600
HOST = "server.example.com"


def chains(folder: Path, pool: dict[str, bytes]) -> list[dict]:
    out: list[dict] = []

    def case(ident, leaf, middle, expect, why, host=HOST, ip=None, now=NOW, most=8, anchors=None, **asked):
        roots = ["ed-root"] if anchors is None else anchors
        c = dict(id=ident, kind="chain", why=why, leaf=leaf, intermediates=middle, anchors=roots, now=now, most=most,
                 policy=policy(**asked), expect=expect)
        c.update({"ip": ip} if ip else {"host": host})
        out.append(c)

    for kind in KINDS:
        pool.update(chain(folder, kind))
        case(f"good_{kind}", f"{kind}-leaf", [f"{kind}-int"], "OK", "A chain of three.", anchors=[f"{kind}-root"])
        damaged = bytearray(pool[f"{kind}-leaf"])
        damaged[-1] ^= 1
        pool[f"{kind}-bad-signature"] = bytes(damaged)
        case(f"wrong_signature_{kind}", f"{kind}-bad-signature", [f"{kind}-int"], "BadSignature", "The last bit of the signature.",
             anchors=[f"{kind}-root"])
        damaged = bytearray(pool[f"{kind}-leaf"])
        damaged[damaged.index(b"\x02\x01\x03") + 2] = 4
        if kind == "ed":
            pool["ed-bad-serial"] = bytes(damaged)
            case("mutated_tbs_byte", "ed-bad-serial", ["ed-int"], "BadSignature", "Another serial number.")

    ed = ["ed-int"]
    # Names (RFC 6125, section 6.4, and RFC 9525, section 6).
    case("name_in_capitals", "ed-leaf", ed, "OK", "The case of letters doesn't count.", host="SERVER.Example.COM")
    case("name_of_a_wildcard", "ed-leaf", ed, "OK", "*.wild.example.com.", host="a.wild.example.com")
    case("wildcard_for_no_label", "ed-leaf", ed, "WrongName", "*.wild.example.com needs a label.", host="wild.example.com")
    case("wildcard_for_two_labels", "ed-leaf", ed, "WrongName", "A wildcard is one label.", host="a.b.wild.example.com")
    case("other_name", "ed-leaf", ed, "WrongName", "Another host.", host="other.example.com")
    case("common_name", "ed-leaf", ed, "WrongName", "The common name with subjectAltName there.", host="cn-only.example.com")
    case("ip_version_4", "ed-leaf", ed, "OK", "iPAddress.", ip="192.0.2.7")
    case("ip_version_6", "ed-leaf", ed, "OK", "iPAddress.", ip="2001:db8::7")
    case("other_ip", "ed-leaf", ed, "WrongName", "Another address.", ip="192.0.2.8")

    # Time (RFC 5280, section 4.1.2.5): both ends belong to it.
    case("first_second", "ed-leaf", ed, "OK", "notBefore itself.", now=FROM_SECONDS)
    case("one_second_early", "ed-leaf", ed, "NotYetValid", "One second before notBefore.", now=FROM_SECONDS - 1)
    case("last_second", "ed-leaf", ed, "OK", "notAfter itself.", now=UNTIL_SECONDS)
    case("one_second_late", "ed-leaf", ed, "Expired", "One second after notAfter.", now=UNTIL_SECONDS + 1)

    # The path.
    case("other_intermediate", "ed-leaf", ["ec-int"], "IssuerMismatch", "The certificate of another authority.")
    case("no_intermediate", "ed-leaf", [], "UntrustedRoot", "The intermediate certificate is missing.")
    case("untrusted_root", "ed-leaf", ed, "UntrustedRoot", "The anchor is another root.", anchors=["ec-root"])
    case("second_anchor", "ed-leaf", ed, "OK", "Any anchor will do.", anchors=["ec-root", "ed-root"])
    case("root_in_the_chain", "ed-leaf", ["ed-int", "ed-root"], "OK", "The server sent its root too.")

    root, middle, other = Key(folder, "h-root"), Key(folder, "h-int"), Key(folder, "h-other")
    leaf = Key(folder, "h-leaf")
    good = [SIGNS, purposes(SERVER), dns(HOST.encode())]
    old = dict(start=utc("260101000000Z"), end=LONG)

    def add(label: str, issuer, signer, subject, info, extensions, **change) -> str:
        change.setdefault("serial", integer(bytes([1 + len(pool)])))  # One of its own (section 4.1.2.2).
        pool[label] = certificate(issuer, signer, subject, info, extensions + linked(signer, info), **change)
        return label

    add("h-root", "h root", root, "h root", root.info, [basic(), CERTIFIES], **old)
    add("h-int", "h root", root, "h int", middle.info, [basic(), CERTIFIES], **old)
    add("h-leaf", "h int", middle, "h leaf", leaf.info, good)
    trust, up = ["h-root"], ["h-int"]

    def server(ident, expect, why, extensions, host=HOST, **change):
        add(ident.replace("_", "-"), "h int", middle, "h leaf", leaf.info, extensions, **change)
        case(ident, ident.replace("_", "-"), up, expect, why, host=host, anchors=trust)

    def names(*entries: bytes) -> list[bytes]:
        return [SIGNS, purposes(SERVER), dns(*entries)]

    case("good_by_hand", "h-leaf", up, "OK", "A chain written by hand.", anchors=trust)
    case("most_two", "h-leaf", up, "OK", "As long as is allowed.", anchors=trust, most=2)
    case("chain_too_long", "h-leaf", up, "TooLong", "Longer than is asked for.", anchors=trust, most=1)
    server("star_com", "WrongName", "*.com.", names(b"*.com"), host="example.com")
    server("star_alone", "WrongName", "A wildcard alone.", names(b"*"), host="localhost")
    server("part_of_a_label", "WrongName", "a*.example.com.", names(b"a*.example.com"), host="abc.example.com")
    server("two_stars", "WrongName", "*.*.example.com.", names(b"*.*.example.com"), host="a.b.example.com")
    server("star_inside", "WrongName", "The second label.", names(b"www.*.example.com"), host="www.a.example.com")
    add("name-with-nul", "h int", middle, "h leaf", leaf.info, names(b"server.example.com\x00.example.org"))
    out.append(dict(id="name_with_nul", kind="reading", why="A zero byte in a dNSName.", certificate="name-with-nul", expect="BadExtension"))
    server("entry_with_last_dot", "WrongName", "A dot at the end of the entry.", names(b"server.example.com."))
    add("common-name-only", "h int", middle, HOST, leaf.info, [SIGNS, purposes(SERVER)])
    case("common_name_only", "common-name-only", up, "WrongName", "The common name without subjectAltName.", anchors=trust)
    server("client_only", "WrongPurpose", "Only clientAuth.", [SIGNS, purposes(CLIENT), dns(HOST.encode())])
    server("any_purpose_leaf", "WrongPurpose", "Only anyExtendedKeyUsage.", [SIGNS, purposes(oid("551d2500")), dns(HOST.encode())])
    server("no_purposes", "WrongPurpose", "Without extKeyUsage.", [SIGNS, dns(HOST.encode())])
    private = dict(anchors=trust, purpose="IfPresent")
    case("no_purposes_private", "no-purposes", up, "OK", "The same, where the policy allows it.", **private)
    case("client_only_private", "client-only", up, "WrongPurpose", "What extKeyUsage says still counts there.", **private)
    server("no_usage", "OK", "Without keyUsage.", [purposes(SERVER), dns(HOST.encode())])
    server("encipherment_only", "WrongUsage", "keyEncipherment: TLS 1.3 needs digitalSignature.", [usage(0x20, 5), dns(HOST.encode())])
    server("unknown_extension", "OK", "Not critical, so it is skipped.", good + [seq(oid("2a0304"), octets(b"\x05\x00"))])
    server("other_algorithm", "BadSignature", "It says RSA, and the key is Ed25519.", good, inner=RSA_SHA256)
    server("short_signature", "BadSignature", "63 bytes.", good, signature=lambda s: s[:-1])
    server("constrained_leaf", "NameConstraints", "nameConstraints on the leaf.", good + [ext(30, seq(tlv(0xA0, seq(tlv(0x82, b"example.com")))), TRUE)])

    def authority(ident, expect, why, extensions, now=NOW, **change):
        fields = dict(old)
        fields.update(change)
        label = add(ident.replace("_", "-"), "h root", root, "h int", middle.info, extensions, **fields)
        case(ident, "h-leaf", [label], expect, why, anchors=trust, now=now)

    authority("no_basic", "NotAuthority", "Without basicConstraints.", [CERTIFIES])
    authority("basic_without_ca", "NotAuthority", "cA is absent.", [basic(b""), SIGNS])
    authority("not_for_signing", "WrongUsage", "keyUsage without keyCertSign.", [basic(), SIGNS])
    authority("authority_for_clients", "WrongPurpose", "extKeyUsage without serverAuth.", [basic(), CERTIFIES, purposes(CLIENT)])
    authority("authority_for_any", "WrongPurpose", "anyExtendedKeyUsage without serverAuth.", [basic(), CERTIFIES, purposes(oid("551d2500"))])
    constraint = seq(tlv(0xA0, seq(tlv(0x82, b"example.com"))))
    authority("constrained", "NameConstraints", "nameConstraints that allow the name.", [basic(), CERTIFIES, ext(30, constraint, TRUE)])
    authority("constrained_not_critical", "NameConstraints", "The same, not critical.", [basic(), CERTIFIES, ext(30, constraint)])
    authority("authority_expired", "Expired", "The intermediate certificate ended.", [basic(), CERTIFIES], end=utc("261201000000Z"))

    # pathLenConstraint (RFC 5280, sections 4.2.1.9 and 6.1.4 (l)).
    zero = basic(TRUE, integer(b"\x00"))
    add("limited", "h root", root, "h limited", other.info, [zero, CERTIFIES], **old)
    add("below", "h limited", other, "h int", middle.info, [basic(), CERTIFIES], **old)
    case("path_too_long", "h-leaf", ["below", "limited"], "PathTooLong", "One authority below a limit of 0.", anchors=trust)
    add("one-more", "h root", root, "h limited", other.info, [basic(TRUE, integer(b"\x01")), CERTIFIES], **old)
    case("path_as_long", "h-leaf", ["below", "one-more"], "OK", "One authority below a limit of 1.", anchors=trust)
    add("renewed-from", "h root", root, "h int", other.info, [zero, CERTIFIES], **old)
    add("renewed", "h int", other, "h int", middle.info, [zero, CERTIFIES], **old)
    case("self_issued", "h-leaf", ["renewed", "renewed-from"], "OK", "A self-issued certificate doesn't count.", anchors=trust)
    impostor = add("impostor", "h root", other, "h root", other.info, [basic(), CERTIFIES], **old)
    case("same_name_other_key", "h-leaf", up, "UntrustedRoot", "An anchor of the same name.", anchors=[impostor])

    # ECDSA.
    pool["ec-sha384"] = issue(folder, "ec-leaf", "cn-only.example.com", "ec-int", 3, "20260601000000Z", "20270601000000Z", LEAF, ("-sha384",))
    case("ecdsa_with_sha384", "ec-sha384", ["ec-int"], "OK", "ecdsa-with-SHA384 under a P-256 key.", anchors=["ec-root"])
    curve = Key(folder, "h-curve", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256")
    ecdsa = seq(oid("2a8648ce3d040302"))
    add("curve-int", "h root", root, "h curve", curve.info, [basic(), CERTIFIES], **old)
    serial = 1
    while True:  # Until r or s has a leading zero byte, which the DER leaves out.
        number = integer(b"\x01" + serial.to_bytes(3, "big"))
        add("short-number", "h curve", curve, "h leaf", leaf.info, good, inner=ecdsa, serial=number)
        if shortest(pool["short-number"]) < 32:
            break
        serial += 1
    case("short_ecdsa_number", "short-number", ["curve-int"], "OK", "r or s has 31 bytes.", anchors=trust)

    def longer(signature: bytes) -> bytes:
        r = signature[4 : 4 + signature[3]]
        return seq(tlv(2, b"\x00" + r), signature[4 + len(r) :])

    add("long-number", "h curve", curve, "h leaf", leaf.info, good, inner=ecdsa, signature=longer)
    case("ecdsa_not_minimal", "long-number", ["curve-int"], "BadSignature", "r has one more zero byte.", anchors=trust)
    return out


def shortest(der: bytes) -> int:
    """The bytes of the shorter one of r and s. The signature is the last thing in the certificate."""
    start = next(k for k in range(len(der) - 72, len(der) - 60) if der[k] == 0x30 and der[k + 1] == len(der) - k - 2 and der[k + 2] == 2)
    r = der[start + 4 : start + 4 + der[start + 3]]
    s = der[start + 6 + len(r) :]
    return min(len(r.lstrip(b"\x00")), len(s.lstrip(b"\x00")))


def malformed(folder: Path, pool: dict[str, bytes]) -> list[dict]:
    out: list[dict] = []
    key = Key(folder, "m")
    fine = [SIGNS, dns(b"a.example")]

    def case(ident, expect, why, extensions=fine, info=key.info, **change):
        label = "m-" + ident.replace("_", "-")
        pool[label] = certificate("m", key, "m", info, extensions, **change)
        out.append(dict(id=ident, kind="reading", why=why, certificate=label, expect=expect))

    case("plain", "OK", "Nothing is wrong with it.")
    case("bytes_after", "Malformed", "A byte after the certificate.", after=b"\x00")
    case("algorithms_differ", "AlgorithmMismatch", "RFC 5280, section 4.1.1.2.", outer=RSA_SHA256)
    case("version_1", "UnsupportedVersion", "The version is absent, which is v1.", extensions=None, version=b"")
    case("version_2", "UnsupportedVersion", "v2.", extensions=None, version=tlv(0xA0, integer(b"\x01")))
    case("no_extensions", "Malformed", "v3 without extensions.", extensions=None)
    case("empty_extensions", "BadExtension", "SIZE (1..MAX).", extensions=[])
    case("negative_serial", "OK", "Kept as it is.", serial=integer(b"\xff"))
    case("long_serial", "Malformed", "Not the shortest form.", serial=integer(b"\x00\x05"))
    case("unique_identifier", "Malformed", "issuerUniqueID.", unique=tlv(0x81, b"\x00\x01"))
    case("time_without_z", "Malformed", "RFC 5280, section 4.1.2.5.1.", start=utc("260601000000"))
    case("time_in_the_wrong_form", "OK", "GeneralizedTime before 2050: clients read both forms (RFC 5280, section 4.1.2.5).", start=general("20260601000000Z"))
    case("month_13", "Malformed", "No such month.", end=utc("271301000000Z"))
    case("duplicate_extension", "DuplicateExtension", "RFC 5280, section 4.2.", extensions=fine + [dns(b"b.example")])
    unknown = oid("2a0304")
    case("unknown_critical", "UnknownCriticalExtension", "RFC 5280, section 4.2.", extensions=fine + [seq(unknown, TRUE, octets(NULL))])
    case("explicit_false", "BadExtension", "critical FALSE is the default.", extensions=fine + [seq(unknown, FALSE, octets(NULL))])
    case("true_as_1", "BadExtension", "TRUE is 0xFF.", extensions=fine + [seq(unknown, tlv(1, b"\x01"), octets(NULL))])
    case("explicit_false_ca", "BadExtension", "cA FALSE is the default.", extensions=[ext(19, seq(FALSE), TRUE)])
    case("path_without_ca", "BadExtension", "RFC 5280, section 4.2.1.9.", extensions=[ext(19, seq(integer(b"\x00")), TRUE)])
    case("path_127", "OK", "The longest path that is read.", extensions=[ext(19, seq(TRUE, integer(b"\x7f")), TRUE)])
    case("path_128", "BadExtension", "A longer one is refused here.", extensions=[ext(19, seq(TRUE, integer(b"\x00\x80")), TRUE)])
    case("usage_without_bits", "BadExtension", "RFC 5280, section 4.2.1.3.", extensions=[ext(15, bits(b""), TRUE)])
    case("usage_with_zeros", "BadExtension", "Zero bits at the end (X.690, 11.2.2).", extensions=[ext(15, bits(b"\x80", 0), TRUE)])
    case("usage_of_two_bytes", "OK", "keyAgreement and decipherOnly.", extensions=[ext(15, bits(b"\x08\x80", 7), TRUE)])
    case("no_purpose", "BadExtension", "SIZE (1..MAX).", extensions=[ext(37, seq())])
    case("no_name", "BadExtension", "SIZE (1..MAX).", extensions=[ext(17, seq())])
    case("ip_of_5_bytes", "BadExtension", "RFC 5280, section 4.2.1.6.", extensions=[ext(17, seq(tlv(0x87, b"\x01\x02\x03\x04\x05")))])
    case("name_not_ascii", "BadExtension", "IA5String.", extensions=[ext(17, seq(tlv(0x82, b"b\xc3\xbccher.example")))])
    case("other_forms", "OK", "An address and a URI.", extensions=[ext(17, seq(tlv(0x81, b"a@b"), tlv(0x86, b"x:y")))])
    many = [seq(tlv(6, bytes([0x2A, n])), octets(b"")) for n in range(65)]
    case("extensions_64", "OK", "As many as are read.", extensions=many[:64])
    case("extensions_65", "BadExtension", "One more.", extensions=many)
    point = Key(folder, "m-curve", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256").info[-65:]
    case("compressed_point", "UnsupportedKey", "RFC 5480, section 2.2.", info=seq(EC_KEY, bits(b"\x02" + point[1:33])))
    case("p384_key", "OK", "The parser doesn't check that the point is on the curve.", info=seq(P384_KEY, bits(b"\x04" + bytes(96))))
    numbers = seq(integer(b"\x01" * 256), integer(b"\x01\x00\x01"))
    case("rsa_without_null", "UnsupportedKey", "RFC 3279, section 2.3.1.", info=seq(seq(oid("2a864886f70d010101")), bits(numbers)))
    case("rsa_negative", "UnsupportedKey", "The modulus is negative.", info=seq(RSA_KEY, bits(seq(integer(b"\x81" * 256), integer(b"\x03")))))
    case("short_ed25519_key", "UnsupportedKey", "31 bytes.", info=seq(ED25519, bits(bytes(31))))
    return out
