"""The second set of cases: what a certificate may not be, and where a path ends."""

from __future__ import annotations

from pathlib import Path

from build import *
from cases import FROM_SECONDS, HOST, NOW
from issue import P384, chain

START_2050 = 2524608000
AS_LONG = dict(start=utc("260101000000Z"), end=LONG)
SMALL_ORDER = bytes([1]) + bytes(31)
TLS_FEATURE = oid("2b06010505070118")


def rsa_info(n: bytes, e: bytes) -> bytes:
    return seq(RSA_KEY, bits(seq(integer(n), integer(e))))


def flipped(info: bytes) -> bytes:
    """The same key with another last bit, so that a point is no longer on its curve."""
    return info[:-1] + bytes([info[-1] ^ 1])


def strict_chains(folder: Path, pool: dict[str, bytes]) -> list[dict]:
    out: list[dict] = []
    root, middle, other = Key(folder, "s-root"), Key(folder, "s-int"), Key(folder, "s-other")
    leaf = Key(folder, "s-leaf")
    good = [SIGNS, purposes(SERVER), dns(HOST.encode())]
    ca = [basic(), CERTIFIES]
    constraint = seq(tlv(0xA0, seq(tlv(0x82, b"example.com"))))

    def case(ident, leaf, middle, expect, why, anchors=("s-root",), now=NOW, most=8, bare=False, **asked):
        """With `bare` an anchor is only the name and the key of the certificate."""
        out.append(dict(id=ident, kind="chain", why=why, leaf=leaf, intermediates=list(middle), anchors=list(anchors),
                        now=now, most=most, policy=policy(**asked), expect=expect, host=HOST, **({"bare": True} if bare else {})))

    def add(label, issuer, signer, subject, info, extensions, **change) -> str:
        change.setdefault("serial", integer(bytes([1 + len(pool)])))
        pool[label] = certificate(issuer, signer, subject, info, extensions + linked(signer, info), **change)
        return label

    def server(ident, expect, why, extensions=good, info=leaf.info, now=NOW, subject="s leaf", **change):
        label = add(ident.replace("_", "-"), "s int", middle, subject, info, extensions, **change)
        case(ident, label, ["s-int"], expect, why, now=now)

    add("s-root", "s root", root, "s root", root.info, ca, **AS_LONG)
    add("s-int", "s root", root, "s int", middle.info, ca, **AS_LONG)
    add("s-leaf", "s int", middle, "s leaf", leaf.info, good)

    # Time (RFC 5280, section 4.1.2.5).
    late = add("s-int-late", "s root", root, "s int", middle.info, ca, start=utc("270101000000Z"), end=LONG)
    case("authority_not_yet_valid", "s-leaf", [late], "NotYetValid", "The intermediate certificate begins later.")
    turned = dict(start=utc("270201000000Z"), end=utc("260601000000Z"))
    server("ends_before_it_begins", "NotYetValid", "notAfter is before notBefore. The time is between them.", **turned)
    case("ends_before_it_begins_later", "ends-before-it-begins", ["s-int"], "Expired", "The same, after notBefore.", now=NOW + 5000000)
    server("from_1950", "OK", "UTCTime 50 is 1950.", start=utc("500101000000Z"))
    server("until_1950", "Expired", "UTCTime 50 isn't 2050.", start=utc("500101000000Z"), end=utc("500101000000Z"))
    server("until_2049", "OK", "UTCTime 49 is 2049.", end=utc("491231235959Z"), now=START_2050 - 1)
    case("after_2049", "until-2049", ["s-int"], "Expired", "One second later.", now=START_2050)
    server("until_2050", "OK", "GeneralizedTime.", end=general("20500101000000Z"), now=START_2050)
    case("after_2050", "until-2050", ["s-int"], "Expired", "One second later.", now=START_2050 + 1)
    server("from_generalized", "OK", "GeneralizedTime before 2050.", start=general("20260601000000Z"), now=FROM_SECONDS)
    case("before_generalized", "from-generalized", ["s-int"], "NotYetValid", "One second earlier.", now=FROM_SECONDS - 1)

    # Names (section 4.1.2.6).
    named = [SIGNS, purposes(SERVER), ext(17, seq(tlv(0x82, HOST.encode())), TRUE)]
    server("empty_subject", "OK", "The subject is empty, and subjectAltName is critical.", named, subject=seq())

    # Where the path ends (section 6.1.1 (d)).
    case("no_anchors", "s-leaf", ["s-int"], "UntrustedRoot", "Nothing is trusted.", [])
    add("direct", "s root", root, "s leaf", leaf.info, good)
    case("no_intermediate_needed", "direct", [], "OK", "The anchor signed the certificate of the server.")
    case("more_than_needed", "direct", ["s-int"], "OK", "What the server sends above that isn't looked at.")
    old = add("s-root-old", "s root", root, "s root", root.info, [SIGNS], start=utc("200101000000Z"), end=utc("210101000000Z"))
    out.append(dict(id="anchor_expired", kind="root", why="It ended, and its keyUsage has no keyCertSign.", certificate=old,
                    expect="AnchorNotAuthority"))
    case("expired_root_sent", "s-leaf", ["s-int", old], "OK", "The root of the server ended, and the anchor is the same.")
    cross = add("s-root-cross", "s other", other, "s root", root.info, ca, **AS_LONG)
    far = add("s-far", "s other", other, "s other", other.info, ca, **AS_LONG)
    case("cross_signed_tail", "s-leaf", ["s-int", cross], "OK", "Another root signed the root too, and isn't trusted.")
    case("cross_signed_used", "s-leaf", ["s-int", cross], "OK", "Only that other root is trusted.", [far])
    case("anchor_is_intermediate", "s-leaf", ["s-int"], "OK", "The intermediate certificate is trusted itself.", ["s-int"])
    ended = add("s-int-old", "s root", root, "s int", middle.info, ca, start=utc("200101000000Z"), end=utc("210101000000Z"))
    case("anchor_is_intermediate_expired", "s-leaf", [ended], "Expired", "The same, with one that ended. The server sent it too.", [ended])
    case("anchor_is_intermediate_expired_alone", "s-leaf", [], "AnchorExpired", "The server didn't send it.", [ended])
    case("anchor_is_leaf", "s-leaf", [], "UntrustedRoot", "Its own key didn't sign it.", ["s-leaf"], bare=True)
    own = add("own", "s leaf", leaf, "s leaf", leaf.info, good)
    case("anchor_is_self_signed_leaf", own, [], "OK", "Its own key signed it.", [own], bare=True)
    clients = add("own-for-clients", "s leaf", leaf, "s leaf", leaf.info, [SIGNS, purposes(CLIENT), dns(HOST.encode())])
    case("anchor_is_leaf_for_clients", clients, [], "WrongPurpose", "The certificate of the server is always checked.", [clients],
         bare=True)

    # nameConstraints of an anchor.
    limited = add("s-root-limited", "s root", root, "s root", root.info, ca + [ext(30, constraint, TRUE)], **AS_LONG)
    softly = add("s-root-softly", "s root", root, "s root", root.info, ca + [ext(30, constraint)], **AS_LONG)
    case("constrained_anchor", "s-leaf", ["s-int"], "OK", "The anchor has nameConstraints, which allow the name.", [limited])
    case("constrained_anchor_not_critical", "s-leaf", ["s-int"], "OK", "The same, not critical.", [softly])
    case("constrained_anchor_of_leaf", "direct", [], "OK", "It signed the certificate of the server.", [limited])
    case("constrained_anchor_sent", "s-leaf", ["s-int", limited], "OK", "The server sent it too.", [limited])
    case("constrained_and_free_anchor", "s-leaf", ["s-int"], "OK", "The same name and key is trusted without them too.", [limited, "s-root"])
    case("constrained_above_the_anchor", "s-leaf", ["s-int", limited], "OK", "It is above the anchor.", ["s-int"])

    # Order and length.
    add("s-low", "s int", middle, "s low", other.info, ca, **AS_LONG)
    add("s-low-leaf", "s low", other, "s leaf", leaf.info, good)
    case("two_intermediates", "s-low-leaf", ["s-low", "s-int"], "OK", "In the order of the chain.")
    case("wrong_order", "s-low-leaf", ["s-int", "s-low"], "IssuerMismatch", "The two in the other order.")
    case("as_many_as_allowed", "s-leaf", ["s-int", "s-root"], "OK", "Three certificates, with the root.", most=3)
    case("root_counts_for_the_length", "s-leaf", ["s-int", "s-root"], "TooLong", "Three, where two are allowed.", most=2)
    case("none_allowed", "direct", [], "TooLong", "Not even the certificate of the server.", most=0)
    below, deep = "s root", []
    for n in range(7, 0, -1):
        deep.insert(0, add(f"deep-{n}", below, root if n == 7 else middle, f"deep {n}", middle.info, ca, **AS_LONG))
        below = f"deep {n}"
    add("deep-leaf", below, middle, "s leaf", leaf.info, good)
    case("eight_certificates", "deep-leaf", deep, "OK", "As long as `USUAL_LENGTH`.")
    case("nine_certificates", "deep-leaf", [*deep, "s-root"], "TooLong", "One more.")

    # pathLenConstraint (sections 4.2.1.9 and 6.1.4 (l) and (m)).
    first = add("s-first", "s root", root, "s int", other.info, ca, **AS_LONG)
    renewed = add("s-renewed", "s int", other, "s int", middle.info, [basic(TRUE, integer(b"\x00")), CERTIFIES], **AS_LONG)
    case("self_issued_with_length_0", "s-leaf", [renewed, first], "OK", "Nothing is below the self-issued certificate.")
    case("self_issued_limits_too", "s-low-leaf", ["s-low", renewed, first], "PathTooLong", "Its own limit counts.")
    # Without names for authorities, nobody can look self-issued by leaving both names out: see `authority_without_subject`.

    # The certificate of the server itself.
    server("leaf_is_authority", "LeafIsAuthority", "cA is TRUE.", [basic(), *good])
    server("leaf_is_authority_with_usage", "LeafIsAuthority", "keyCertSign too.", [basic(), usage(0x84, 2), *good[1:]])
    server("leaf_may_certify", "WrongUsage", "keyCertSign without cA (section 4.2.1.9).", [usage(0x84, 2), *good[1:]])
    server("leaf_may_certify_basic", "WrongUsage", "The same, with basicConstraints.", [ext(19, seq(), TRUE), usage(0x84, 2), *good[1:]])
    server("leaf_for_any_and_servers", "OK", "anyExtendedKeyUsage beside serverAuth.", [SIGNS, purposes(ANYTHING, SERVER), good[2]])

    # Its key.
    weak = Key(folder, "s-weak", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:1024")
    server("rsa_of_1024_bits", "BadKey", "RSA with 1024 bits.", info=weak.info)
    server("rsa_modulus_zero", "BadKey", "RSA with the modulus 0.", info=rsa_info(b"\x00", b"\x01\x00\x01"))
    curve = Key(folder, "s-curve", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256")
    large = Key(folder, "s-large", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-384")
    server("leaf_on_p256", "OK", "A point of P-256.", info=curve.info)
    server("leaf_off_p256", "BadKey", "Another last bit.", info=flipped(curve.info))
    server("leaf_on_p384", "OK", "A point of P-384.", info=large.info)
    server("leaf_off_p384", "BadKey", "Another last bit.", info=flipped(large.info))
    server("leaf_of_small_order", "BadKey", "The neutral element of edwards25519.", info=seq(ED25519, bits(SMALL_ORDER)))

    # extKeyUsage of an authority.
    both = add("s-int-both", "s root", root, "s int", middle.info, [*ca, purposes(ANYTHING, SERVER)], **AS_LONG)
    case("authority_for_any_and_servers", "s-leaf", [both], "OK", "serverAuth beside anyExtendedKeyUsage.")

    # P-384 and the two hashes.
    pool.update(chain(folder, "p384", P384))
    case("good_p384", "p384-leaf", ["p384-int"], "OK", "A chain of three.", ["p384-root"])
    damaged = bytearray(pool["p384-leaf"])
    damaged[-1] ^= 1
    pool["p384-bad-signature"] = bytes(damaged)
    case("wrong_signature_p384", "p384-bad-signature", ["p384-int"], "BadSignature", "The last bit of the signature.", ["p384-root"])
    add("large-int", "s root", root, "s large", large.info, ca, **AS_LONG)
    add("curve-int", "s root", root, "s curve", curve.info, ca, **AS_LONG)

    def signed(ident, expect, why, signer, by, inner, digest, **change):
        label = add(ident.replace("_", "-"), f"s {by}", signer, "s leaf", leaf.info, good, inner=inner, digest=digest, **change)
        case(ident, label, [f"{by}-int"], expect, why)

    signed("p384_with_sha256", "OK", "ecdsa-with-SHA256 under a P-384 key.", large, "large", ECDSA_SHA256, "sha256")
    signed("p256_with_sha384", "OK", "ecdsa-with-SHA384 under a P-256 key.", curve, "curve", ECDSA_SHA384, "sha384")
    signed("p384_with_sha512", "UnknownAlgorithm", "ecdsa-with-SHA512 isn't known here.", large, "large", seq(oid("2a8648ce3d040304")), "sha512")
    signed("ecdsa_with_null", "UnsupportedParameters", "RFC 5758, section 3.2: no parameters.", curve, "curve",
           seq(oid("2a8648ce3d040302"), NULL), "sha256")

    # RSA (RFC 4055, section 5).
    modulus = Key(folder, "s-rsa", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048")
    add("rsa-int", "s root", root, "s rsa", modulus.info, ca, **AS_LONG)
    signed("rsa_without_null", "OK", "sha256WithRSAEncryption without NULL.", modulus, "rsa", seq(oid("2a864886f70d01010b")), "sha256")
    signed("rsa_with_sha1", "UnknownAlgorithm", "sha1WithRSAEncryption.", modulus, "rsa", seq(oid("2a864886f70d010105"), NULL), "sha1")
    top = add("s-int-unknown", "s root", root, "s int", middle.info, ca, inner=seq(oid("2b6571")), **AS_LONG)
    case("unknown_under_the_anchor", "s-leaf", [top], "UnknownAlgorithm", "Ed448, and the anchor should have signed it.")
    return out


SMALL = seq(tlv(0x31, seq(oid("550403"), tlv(12, b"m"))))


def readings(folder: Path, pool: dict[str, bytes]) -> list[dict]:
    """Certificates that are only read. Their signature is one byte, because nobody looks at it."""
    out: list[dict] = []
    key = Key(folder, "m")
    fine = [dns(b"a.example")]

    def case(ident, expect, why, extensions=fine, issuer=SMALL, subject=SMALL, info=key.info, **change):
        label = "m-" + ident.replace("_", "-")
        change.setdefault("signature", lambda _: b"\x00")
        pool[label] = certificate(issuer, key, subject, info, extensions, **change)
        out.append(dict(id=ident, kind="reading", why=why, certificate=label, expect=expect))

    case("small", "OK", "Nothing is wrong with it.")

    # Critical extensions (RFC 5280, section 4.2).
    unread = {
        "authority_key": (35, seq(tlv(0x80, b"\x01")), "authorityKeyIdentifier"),
        "subject_key": (14, octets(b"\x01"), "subjectKeyIdentifier"),
        "policies": (32, seq(seq(oid("551d2000"))), "certificatePolicies"),
        "policy_mappings": (33, seq(seq(oid("2a03"), oid("2a04"))), "policyMappings"),
        "policy_constraints": (36, seq(tlv(0x80, b"\x00")), "policyConstraints"),
        "any_policy": (54, integer(b"\x00"), "inhibitAnyPolicy"),
        "issuer_names": (18, seq(tlv(0x82, b"a.example")), "issuerAltName"),
        "revocation_lists": (31, seq(seq(tlv(0xA0, tlv(0xA0, tlv(0x86, b"x:y"))))), "cRLDistributionPoints"),
    }
    for ident, (number, value, words) in unread.items():
        case(f"critical_{ident}", "UnknownCriticalExtension", f"{words} isn't read here.", [*fine, ext(number, value, TRUE)])
        # Of these only policyConstraints has to be critical (section 4.2.1.11).
        case(f"plain_{ident}", "NotCritical" if number == 36 else "OK", f"{words}, not critical.", [*fine, ext(number, value)])
    feature = seq(integer(b"\x05"))
    case("critical_tls_feature", "UnknownCriticalExtension", "RFC 7633.", [*fine, seq(TLS_FEATURE, TRUE, octets(feature))])
    case("plain_tls_feature", "OK", "The same, not critical.", [*fine, seq(TLS_FEATURE, octets(feature))])
    twice = seq(oid("2a0304"), octets(NULL))
    case("unknown_extension_twice", "DuplicateExtension", "Also if it isn't known here.", [*fine, twice, twice])

    # Names (sections 4.1.2.4, 4.1.2.6 and 4.2.1.6).
    critical = [ext(17, seq(tlv(0x82, b"a.example")), TRUE)]
    case("empty_issuer", "EmptyName", "The issuer has to have a name.", critical, issuer=seq())
    case("both_names_empty", "EmptyName", "It would look self-issued.", [basic()], issuer=seq(), subject=seq())
    case("authority_without_subject", "EmptyName", "An authority has to have a name.", [basic(), *critical], subject=seq())
    case("no_subject", "OK", "subjectAltName is critical.", critical, subject=seq())
    case("no_subject_not_critical", "EmptyName", "subjectAltName isn't critical.", subject=seq())
    case("no_subject_no_names", "EmptyName", "There is no subjectAltName.", [SIGNS], subject=seq())
    part = seq(oid("550403"), tlv(12, b"m"))
    organization = seq(oid("55040a"), tlv(12, b"m"))
    forms = {
        "name_is_a_set": (tlv(0x31, tlv(0x31, part)), "A SET in the place of the SEQUENCE."),
        "part_is_a_sequence": (seq(seq(part)), "A SEQUENCE in the place of the SET."),
        "part_is_empty": (seq(tlv(0x31)), "SET SIZE (1..MAX)."),
        "attribute_without_value": (seq(tlv(0x31, seq(oid("550403")))), "Only a type."),
        "attribute_with_more": (seq(tlv(0x31, seq(oid("550403"), tlv(12, b"m"), NULL))), "Something after the value."),
        "attribute_without_type": (seq(tlv(0x31, seq(tlv(12, b"m"), tlv(12, b"m")))), "The type is no OBJECT IDENTIFIER."),
        "attributes_out_of_order": (seq(tlv(0x31, organization, part)), "DER orders the elements of a SET OF."),
    }
    for ident, (words, why) in forms.items():
        case(ident, "Malformed", why, issuer=words)
    case("subject_part_is_empty", "Malformed", "The same rule for the subject.", subject=seq(tlv(0x31)))
    case("two_attributes", "OK", "In the order that DER asks for.", issuer=seq(tlv(0x31, part, organization)))

    # The AlgorithmIdentifier of the signature (section 4.1.1.2).
    for ident, words, why in [
        ("algorithm_without_type", seq(NULL), "It doesn't start with an OBJECT IDENTIFIER."),
        ("algorithm_empty", seq(), "Nothing in it."),
        ("algorithm_with_two_parameters", seq(oid("2b6570"), NULL, NULL), "One element at most."),
    ]:
        case(ident, "Malformed", why, inner=words)
    case("algorithm_unknown", "OK", "It is only refused where the signature counts.", inner=seq(oid("2b6571")))
    short = seq(oid("2a864886f70d01010b"))
    case("inner_null_only", "AlgorithmMismatch", "Only the inner one has NULL.", inner=RSA_SHA256, outer=short)
    case("outer_null_only", "AlgorithmMismatch", "Only the outer one has NULL.", inner=short, outer=RSA_SHA256)
    case("pss_key", "UnsupportedKey", "id-RSASSA-PSS (RFC 4055, section 1.2).",
         info=seq(seq(oid("2a864886f70d01010a")), bits(seq(integer(b"\x01" * 9), integer(b"\x03")))))
    case("version_4", "UnsupportedVersion", "There is no such version.", version=tlv(0xA0, integer(b"\x03")))
    case("version_1_written", "UnsupportedVersion", "DER leaves the default out.", version=tlv(0xA0, integer(b"\x00")))

    # Forms that aren't DER (X.690, sections 8.1.3, 10.1 and 11.2).
    def longer(der: bytes) -> bytes:
        return b"\x30\x83\x00" + der[2:4] + der[4:] if der[1] == 0x82 else b"\x30\x82\x00" + der[2:]

    case("length_not_minimal", "Malformed", "One more byte in the outermost length.", whole=longer)
    case("length_indefinite", "Malformed", "Only BER has it.", whole=lambda der: b"\x30\x80" + der[2 + (der[1] & 0x7F) :] + b"\x00\x00")
    case("length_of_a_field", "Malformed", "81 05 for 5.", serial=b"\x02\x81\x01\x05")
    case("signature_unused_bits", "Malformed", "A signature is whole bytes.", bits=bits(b"\x80", 7))
    case("signature_octets", "Malformed", "An OCTET STRING.", bits=octets(b"\x00\x00"))
    case("key_unused_bits", "Malformed", "A key is whole bytes too.", info=seq(ED25519, bits(bytes(32), 1)))
    case("serial_empty", "Malformed", "An INTEGER has at least one byte.", serial=integer(b""))
    case("subject_unique_identifier", "Malformed", "subjectUniqueID.", unique=tlv(0x82, b"\x00\x01"))

    # keyUsage (RFC 5280, section 4.2.1.3).
    for ident, words, why in [
        ("usage_bit_9", bits(b"\x80\x40", 6), "There is no bit 9."),
        ("usage_bit_15", bits(b"\x80\x01", 0), "There is no bit 15."),
        ("usage_bits_8_and_9", bits(b"\x80\xc0", 6), "Bit 8 is there, and bit 9 isn't."),
        ("usage_three_bytes", bits(b"\x80\x00\x80", 7), "Three bytes."),
        ("usage_8_unused", bits(b"\x80", 8), "At most 7 bits are unused."),
        ("usage_unused_set", bits(b"\xc0", 7), "An unused bit is set."),
        ("usage_not_minimal", bits(b"\x80", 6), "A zero bit at the end."),
        ("usage_nothing", tlv(3), "Not even the number of unused bits."),
        ("usage_octets", octets(b"\x07\x80"), "An OCTET STRING."),
    ]:
        case(ident, "BadExtension", why, [ext(15, words, TRUE)])

    # basicConstraints (section 4.2.1.9).
    for ident, words, why in [
        ("path_negative", integer(b"\xff"), "pathLenConstraint is -1."),
        ("path_not_minimal", integer(b"\x00\x05"), "5 in two bytes."),
        ("path_empty", integer(b""), "No bytes."),
        ("path_and_more", integer(b"\x05") + NULL, "Something after it."),
    ]:
        case(ident, "BadExtension", why, [ext(19, seq(TRUE, words), TRUE)])

    # Time (section 4.1.2.5).
    for ident, words, why in [
        ("utc_without_seconds", utc("2606010000Z"), "UTCTime has seconds."),
        ("utc_with_offset", utc("260601000000+0000"), "Only Z."),
        ("utc_small_z", utc("260601000000z"), "Only Z."),
        ("generalized_with_fraction", general("20260601000000.5Z"), "No fractional seconds."),
        ("generalized_without_z", general("20260601000000"), "Only Z."),
        ("generalized_two_digits", general("260601000000Z"), "Four digits for the year."),
        ("february_29", utc("270229000000Z"), "2027 has no such day."),
        ("second_60", utc("260601000060Z"), "No leap seconds."),
    ]:
        case(ident, "Malformed", why, start=words)
    case("leap_day", "OK", "2028 has one.", start=utc("280229000000Z"))

    # GeneralName (section 4.2.1.6).
    for tag, expect in [(0xA0, "OK"), (0xA3, "OK"), (0xA4, "BadExtension"), (0xA5, "OK"), (0x88, "OK")]:
        why = "A form that is never matched." if expect == "OK" else "A directoryName without a Name."
        case(f"name_tag_{tag:x}", expect, why, [ext(17, seq(tlv(tag, NULL)))])
    for tag in (0x80, 0xA1, 0xA2, 0x83, 0x84, 0xA7, 0x89, 0x02):
        case(f"name_tag_{tag:x}", "BadExtension", "GeneralName has no such tag.", [ext(17, seq(tlv(tag, b"\x01\x00")))])
    for size in (0, 3, 8, 15, 17, 32):
        case(f"address_of_{size}_bytes", "BadExtension", "4 or 16.", [ext(17, seq(tlv(0x87, bytes(size))))])
    case("empty_name", "OK", "It is kept, and stands for no host.", [dns(b"")])
    case("name_of_a_space", "OK", "The same.", [dns(b" ")])
    return out
