"""More cases about certificates that are only read: strings of four bytes for each character, extensions that say how they have to
be written, the bases of nameConstraints, and which certificate can't be the one of a trust anchor."""

from __future__ import annotations

from pathlib import Path

from build import *
from fields import common


def rules(folder: Path, pool: dict[str, bytes]) -> list[dict]:
    """Their signature is one byte, because nobody looks at it."""
    out: list[dict] = []
    key = Key(folder, "r")
    small = common(12, b"r")
    ca = [basic(), CERTIFIES]

    def case(ident, expect, why, extensions, subject=small, root=None, **change):
        """`root` is what `parse_anchor` says. Without it that function isn't asked."""
        label = "r-" + ident.replace("_", "-")
        pool[label] = certificate(small, key, subject, key.info, extensions, signature=lambda _: b"\x00", **change)
        out.append(dict(id=ident, kind="reading", why=why, certificate=label, expect=expect))
        if root is not None:
            out.append(dict(id=ident + "_root", kind="root", why="The same as the certificate of a root.", certificate=label, expect=root))

    # UniversalString: each character is a Unicode scalar value.
    fine = [dns(b"a.example")]
    for ident, text, expect, why in [
        ("universal_far", "😀".encode("utf-32-be"), "OK", "A character above U+FFFF."),
        ("universal_last", b"\x00\x10\xff\xff", "OK", "U+10FFFF is the last one."),
        ("universal_too_far", b"\x00\x11\x00\x00", "Malformed", "One more."),
        ("universal_high_byte", b"\x01\x00\x00Z", "Malformed", "The first byte is always 0."),
        ("universal_surrogate", b"\x00\x00\xd8\x00", "Malformed", "U+D800 is no character."),
        ("universal_last_surrogate", b"\x00\x00\x00Z\x00\x00\xdf\xff", "Malformed", "U+DFFF, after a good one."),
    ]:
        case(ident, expect, why, fine, subject=common(28, text))

    # policyConstraints has to be critical (RFC 5280, section 4.2.1.11), and a critical one isn't read here.
    never = seq(tlv(0x80, b"\x00"))
    case("policy_constraints_not_critical", "NotCritical", "It has to be.", [*ca, ext(36, never)], root="NotCritical")
    case("policy_constraints_critical", "UnknownCriticalExtension", "It isn't read here.", [*ca, ext(36, never, TRUE)],
         root="UnknownCriticalExtension")

    # The key identifiers of a root, if they are critical (sections 4.2.1.1 and 4.2.1.2).
    unknown, bad = "UnknownCriticalExtension", "BadExtension"
    issuer = tlv(0xA1, tlv(0xA4, small))
    serial = tlv(0x82, b"\x05")
    for ident, number, value, root, why in [
        ("subject_key_plain_bytes", 14, b"\x01\x02", bad, "No OCTET STRING."),
        ("subject_key_twice", 14, octets(b"\x01") + octets(b"\x01"), bad, "Two of them."),
        ("authority_key_empty", 35, seq(), "OK", "Every part of it may be absent."),
        ("authority_key_full", 35, seq(tlv(0x80, b"\x01"), issuer, serial), "OK", "All three parts."),
        ("authority_key_issuer", 35, seq(issuer, serial), "OK", "The issuer and the serial number."),
        ("authority_key_no_serial", 35, seq(tlv(0x80, b"\x01"), issuer), bad, "The issuer without the serial number."),
        ("authority_key_no_issuer", 35, seq(serial), bad, "The serial number without the issuer."),
        ("authority_key_no_names", 35, seq(tlv(0xA1), serial), bad, "GeneralNames is SIZE (1..MAX)."),
        ("authority_key_long_serial", 35, seq(issuer, tlv(0x82, b"\x00\x05")), bad, "Not the shortest form of the number."),
        ("authority_key_set", 35, tlv(0x31, tlv(0x80, b"\x01")), bad, "A SET in the place of the SEQUENCE."),
        ("authority_key_and_more", 35, seq(tlv(0x80, b"\x01"), NULL), bad, "Something after the parts."),
    ]:
        case(ident, unknown, why, [*ca, ext(number, value, TRUE)], root=root)
    case("subject_key_not_read", "OK", "It isn't critical, so it isn't read.", [*ca, ext(14, b"\x01\x02")], root="OK")
    case("authority_key_not_read", "OK", "The same.", [*ca, ext(35, seq(serial))], root="OK")

    # The bases inside nameConstraints (section 4.2.1.10).
    def network(address: str, mask: str) -> bytes:
        return tlv(0x87, bytes.fromhex(address) + bytes.fromhex(mask))

    for ident, base, expect, why in [
        ("base_empty_name", tlv(0x82), "OK", "An empty name means each name."),
        ("base_last_dot", tlv(0x82, b"example.com."), bad, "A dot at the end."),
        ("base_first_dot", tlv(0x82, b".example.com"), bad, "The RFC has no such form for a dNSName."),
        ("base_wildcard", tlv(0x82, b"*.example.com"), bad, "A constraint has no wildcards."),
        ("base_space", tlv(0x82, b" "), bad, "No host name."),
        ("base_not_ascii", tlv(0x82, b"\xfc.example"), bad, "IA5String."),
        ("base_network", network("0a000000", "ff000000"), "OK", "10.0.0.0/8."),
        ("base_one_address", network("0a000001", "ffffffff"), "OK", "One address."),
        ("base_every_address", network("00000000", "00000000"), "OK", "Every address."),
        ("base_network_edge", network("0a800000", "ff800000"), "OK", "10.128.0.0/9."),
        ("base_network_6", network("20010db8" + "00" * 12, "ffffffff" + "00" * 12), "OK", "2001:db8::/32."),
        ("base_address_only", tlv(0x87, bytes.fromhex("0a000001")), bad, "An address without a mask."),
        ("base_five_bytes", tlv(0x87, bytes.fromhex("0a000000ff")), bad, "5 bytes."),
        ("base_address_only_6", tlv(0x87, bytes(16)), bad, "16 bytes: an IPv6 address without a mask."),
        ("base_no_address", tlv(0x87), bad, "No bytes."),
        ("base_mask_with_hole", network("0a000000", "ff00ff00"), bad, "A 1 after a 0."),
        ("base_mask_with_hole_in_byte", network("0a000000", "ffa00000"), bad, "The same inside of a byte."),
        ("base_mask_backwards", network("0a000000", "000000ff"), bad, "The bits at the end."),
        ("base_mask_with_hole_6", network("20010db8" + "00" * 12, "ffff00ff" + "00" * 12), bad, "The same for IPv6."),
        ("base_bits_after_mask", network("0a0102ff", "ffffff00"), "OK", "Bits of the address where the mask has none don't count."),
        ("base_bad_mail", tlv(0x81, b"\xfc@example.com"), bad, "rfc822Name is IA5String."),
        ("base_bad_directory", tlv(0xA4, common(19, b"*")), bad, "The Name in it isn't right."),
        ("base_bad_registered_id", tlv(0x88, b"\x2a\x83"), bad, "The last number isn't complete."),
        ("base_directory", tlv(0xA4, small), "OK", "directoryName."),
    ]:
        case(ident, expect, why, [*ca, ext(30, seq(tlv(0xA0, seq(base))), TRUE)])
    good = seq(tlv(0x82, b"a.example"))
    case("base_second_is_bad", bad, "The second of two.", [*ca, ext(30, seq(tlv(0xA1, good, seq(tlv(0x82, b"b.")))), TRUE)], root=bad)

    # Which certificates of version 3 can't be the one of a root (sections 4.2.1.3 and 4.2.1.9).
    no = "AnchorNotAuthority"
    case("root_no_authority", "OK", "basicConstraints without cA.", [basic(b""), CERTIFIES], root=no)
    case("root_only_cuts", "OK", "keyUsage without keyCertSign.", [basic(), usage(0x02, 1)], root=no)
    case("root_signs", "OK", "keyUsage of a server.", [SIGNS], root=no)
    case("root_of_a_server", "OK", "Both.", [basic(b""), SIGNS, *fine], root=no)
    case("root_no_basic", "OK", "No basicConstraints: an old root may leave it out.", [CERTIFIES], root="OK")
    case("root_no_usage", "OK", "No keyUsage.", [basic()], root="OK")
    case("root_neither", "OK", "None of the two.", [ext(14, octets(b"\x01"))], root="OK")
    return out
