"""The cases about what the fields of a certificate may hold: strings and names, nameConstraints, and what only the certificate of
a root may be."""

from __future__ import annotations

from pathlib import Path

from build import *

COMMON, UNIT = oid("550403"), oid("55040b")


def named(*attributes: bytes) -> bytes:
    """A Name with one set of these."""
    return seq(tlv(0x31, *attributes))


def common(tag: int, text: bytes) -> bytes:
    return named(seq(COMMON, tlv(tag, text)))


def fields(folder: Path, pool: dict[str, bytes]) -> list[dict]:
    """Certificates that are only read. Their signature is one byte, because nobody looks at it."""
    out: list[dict] = []
    key = Key(folder, "f")
    small = common(12, b"f")
    fine = [dns(b"a.example")]

    def case(ident, expect, why, extensions=fine, issuer=small, subject=small, info=key.info, root=None, **change):
        """`root` is what `parse_anchor` says. Without it that function isn't asked."""
        label = "f-" + ident.replace("_", "-")
        pool[label] = certificate(issuer, key, subject, info, extensions, signature=lambda _: b"\x00", **change)
        out.append(dict(id=ident, kind="reading", why=why, certificate=label, expect=expect))
        if root is not None:
            out.append(dict(id=ident + "_root", kind="root", why="The same as the certificate of a root.", certificate=label, expect=root))

    # The strings of a Name, by tag (RFC 5280, section 4.1.2.4 and appendix A.1).
    for ident, tag, text, expect, why in [
        ("utf8_text", 12, "Zürich 東京 😀".encode(), "OK", "UTF8String."),
        ("utf8_cut", 12, b"Z\xc3", "Malformed", "The second byte is missing."),
        ("utf8_too_long", 12, b"\xc0\xaf", "Malformed", "Not the shortest form."),
        ("utf8_surrogate", 12, b"\xed\xa0\x80", "Malformed", "U+D800 is no character."),
        ("utf8_empty", 12, b"", "Malformed", "SIZE (1..MAX)."),
        ("printable_text", 19, b"Az 09 '()+,-./:=?", "OK", "The whole alphabet of PrintableString."),
        ("printable_star", 19, b"*.example.com", "Malformed", "PrintableString has no star."),
        ("printable_underline", 19, b"a_b", "Malformed", "PrintableString has no underline."),
        ("printable_empty", 19, b"", "Malformed", "SIZE (1..MAX)."),
        ("ia5_text", 22, b"ops@example.com", "OK", "IA5String is ASCII."),
        ("ia5_not_ascii", 22, b"\x80", "Malformed", "IA5String is ASCII."),
        ("numeric_text", 18, b"12 34", "OK", "NumericString: digits and spaces."),
        ("numeric_letter", 18, b"12a", "Malformed", "A letter in it."),
        ("bmp_text", 30, "Zür".encode("utf-16-be"), "OK", "BMPString: two bytes for each character."),
        ("bmp_odd", 30, b"\x00Z\x00", "Malformed", "Three bytes."),
        ("bmp_surrogates", 30, "😀".encode("utf-16-be"), "Malformed", "BMPString has no surrogates."),
        ("universal_text", 28, "Zür".encode("utf-32-be"), "OK", "UniversalString: four bytes for each character."),
        ("universal_odd", 28, b"\x00\x00\x00Z\x00", "Malformed", "Five bytes."),
        ("teletex_text", 20, b"Z\xfcrich", "OK", "TeletexString: any bytes are taken."),
        ("teletex_empty", 20, b"", "Malformed", "SIZE (1..MAX)."),
    ]:
        case(ident, expect, why, subject=common(tag, text))
    case("issuer_with_a_star", "Malformed", "The same rule for the issuer.", issuer=common(19, b"*"))

    # No attribute twice in one set (X.501, section 9.3).
    a, b = seq(COMMON, tlv(12, b"a")), seq(COMMON, tlv(12, b"b"))
    unit = seq(UNIT, tlv(12, b"a"))
    case("attribute_twice", "Malformed", "The same attribute twice in one set.", subject=named(a, a))
    case("attribute_twice_of_three", "Malformed", "The last two are the same.", subject=named(a, unit, unit))
    case("two_values_of_one_type", "OK", "Another value, so another attribute.", subject=named(a, b))
    case("attribute_in_two_sets", "OK", "The same attribute in two sets.", subject=seq(tlv(0x31, a), tlv(0x31, a)))

    # GeneralName (section 4.2.1.6).
    for ident, words, expect, why in [
        ("mail_not_ascii", tlv(0x81, b"\xc3\xbc@example.com"), "BadExtension", "rfc822Name is IA5String."),
        ("mail", tlv(0x81, b"ops@example.com"), "OK", "rfc822Name."),
        ("uri_not_ascii", tlv(0x86, b"https://b\xc3\xbccher.example"), "BadExtension", "A URI is IA5String."),
        ("registered_id", tlv(0x88, bytes.fromhex("2a0304")), "OK", "registeredID."),
        ("registered_id_cut", tlv(0x88, b"\x2a\x83"), "BadExtension", "The last number isn't complete."),
        ("registered_id_empty", tlv(0x88), "BadExtension", "No number."),
        ("directory", tlv(0xA4, small), "OK", "directoryName."),
        ("directory_with_a_star", tlv(0xA4, common(19, b"*")), "BadExtension", "The Name in it isn't right."),
        ("directory_of_two", tlv(0xA4, small, small), "BadExtension", "One Name, and not two."),
        ("dns_with_nul", tlv(0x82, b"a.example\x00.b.example"), "BadExtension", "A zero byte in a dNSName."),
        ("dns_with_newline", tlv(0x82, b"a.example\n"), "BadExtension", "A control character in a dNSName."),
        ("dns_with_delete", tlv(0x82, b"a\x7f.example"), "BadExtension", "The last control character of ASCII."),
        ("dns_with_underline", tlv(0x82, b"_a.example"), "OK", "No host name, and no control character."),
    ]:
        case(ident, expect, why, [ext(17, seq(words))])

    # nameConstraints (section 4.2.1.10). Its form is read, and `validate_chain` refuses every certificate that has it.
    tree = seq(tlv(0x82, b"example.com"))
    for ident, words, expect, why in [
        ("constraints_permitted", seq(tlv(0xA0, tree)), "OK", "permittedSubtrees."),
        ("constraints_excluded", seq(tlv(0xA1, tree, tree)), "OK", "excludedSubtrees, with two."),
        ("constraints_both", seq(tlv(0xA0, tree), tlv(0xA1, tree)), "OK", "Both."),
        ("constraints_empty", seq(), "BadExtension", "One of the two has to be there."),
        ("constraints_no_subtree", seq(tlv(0xA0)), "BadExtension", "GeneralSubtrees is SIZE (1..MAX)."),
        ("constraints_out_of_order", seq(tlv(0xA1, tree), tlv(0xA0, tree)), "BadExtension", "excludedSubtrees comes second."),
        ("constraints_twice", seq(tlv(0xA0, tree), tlv(0xA0, tree)), "BadExtension", "permittedSubtrees twice."),
        ("constraints_other_tag", seq(tlv(0xA2, tree)), "BadExtension", "There is no third field."),
        ("constraints_a_set", tlv(0x31, tlv(0xA0, tree)), "BadExtension", "A SET in the place of the SEQUENCE."),
        ("constraints_null", NULL, "BadExtension", "NULL."),
        ("constraints_and_more", seq(tlv(0xA0, tree)) + NULL, "BadExtension", "Something after it."),
        ("constraints_base_missing", seq(tlv(0xA0, seq())), "BadExtension", "A subtree without its base."),
        ("constraints_base_unknown", seq(tlv(0xA0, seq(tlv(0x83, b"a")))), "BadExtension", "GeneralName has no such tag."),
        ("constraints_minimum", seq(tlv(0xA0, seq(tlv(0x82, b"a.example"), tlv(0x80, b"\x01")))), "BadExtension", "minimum has to be 0."),
        ("constraints_maximum", seq(tlv(0xA0, seq(tlv(0x82, b"a.example"), tlv(0x81, b"\x01")))), "BadExtension", "maximum has to be absent."),
    ]:
        case(ident, expect, why, [basic(), ext(30, words, TRUE)])
    case("constraints_empty_not_critical", "BadExtension", "The same rule if it isn't critical.", [basic(), ext(30, seq())])

    # Names that have to be there (sections 4.1.2.4 and 4.1.2.6).
    critical = ext(17, seq(tlv(0x82, b"a.example")), TRUE)
    case("issuer_empty", "EmptyName", "The issuer has to have a name.", [critical], issuer=seq())
    case("subject_empty", "EmptyName", "subjectAltName isn't critical.", subject=seq())
    case("subject_empty_of_authority", "EmptyName", "An authority has to have a name.", [basic(), critical], subject=seq())
    case("subject_empty_with_names", "OK", "subjectAltName is critical.", [critical], subject=seq())

    # What only the certificate of a root may be.
    ca = [basic(), CERTIFIES]
    kid = ext(14, octets(b"\x01"), TRUE)
    aid = ext(35, seq(tlv(0x80, b"\x01")), TRUE)
    case("root_plain", "OK", "Nothing is wrong with it.", ca, root="OK")
    case("root_version_1", "UnsupportedVersion", "No version, and no extensions.", None, version=b"", root="OK")
    case("root_without_extensions", "Malformed", "Version 3 without extensions.", None, root="OK")
    case("root_critical_subject_key", "UnknownCriticalExtension", "A critical subjectKeyIdentifier.", [*ca, kid], root="OK")
    case("root_critical_authority_key", "UnknownCriticalExtension", "A critical authorityKeyIdentifier.", [*ca, aid], root="OK")
    unknown = "UnknownCriticalExtension"
    policies = ext(32, seq(seq(oid("551d2000"))), TRUE)
    case("root_critical_policies", unknown, "A critical certificatePolicies.", [*ca, policies], root=unknown)
    case("root_version_1_with_extensions", "UnsupportedVersion", "Extensions need version 3.", ca, version=b"", root="Malformed")
    case("root_version_1_written", "UnsupportedVersion", "DER leaves the default out.", None, version=tlv(0xA0, integer(b"\x00")),
         root="UnsupportedVersion")
    case("root_version_2", "UnsupportedVersion", "Version 2.", None, version=tlv(0xA0, integer(b"\x01")), root="UnsupportedVersion")
    case("root_empty_extensions", "BadExtension", "The list is there and empty.", [], root="Malformed")
    case("root_unknown_key", "UnsupportedKey", "Ed448.", ca, info=seq(seq(oid("2b6571")), bits(bytes(57))), root="UnsupportedKey")
    case("root_empty_name", "EmptyName", "A root has to have a name.", ca, issuer=seq(), subject=seq(), root="EmptyName")
    case("root_bytes_after", "Malformed", "A byte after the certificate.", ca, after=b"\x00", root="Malformed")
    case("root_bad_constraints", "BadExtension", "nameConstraints without subtrees.", [*ca, ext(30, seq(), TRUE)], root="BadExtension")
    return out
