"""A verifier for x509/certificates.json: the repository's own certificates and chains.

It reads each certificate with x509_read.py and walks each chain with its own rules, written from RFC 5280 and the README of
crates/x509. Only the signatures are checked with `cryptography`. A case passes when the reason is the expected one, not only
the verdict. The fields of a case are checked first, outside every `try`: a missing or malformed one fails the file.
"""

from __future__ import annotations

import ipaddress
from typing import Any

from .common import from_hex
from .x509_read import ED25519, Certificate, Refused, elements, is_authority, need, one, read

SERVER = bytes.fromhex("2b06010505070301")
PSS_SHA256 = bytes.fromhex(
    "304106092a864886f70d01010a3034a00f300d06096086480165030402010500a11c301a06092a864886f70d010108300d0609608648016503"
    "0402010500a203020120"
)
ALGORITHMS = {
    bytes.fromhex("300d06092a864886f70d01010b0500"): "rsa",
    PSS_SHA256: "pss",
    # The hash is in the signature algorithm, and the curve is that of the issuer's key (RFC 5758, section 3.2).
    bytes.fromhex("300a06082a8648ce3d040302"): "ecdsa-sha256",
    bytes.fromhex("300a06082a8648ce3d040303"): "ecdsa-sha384",
    ED25519: "eddsa",
}


def signed_by(child: Certificate, key: tuple[str, bytes]) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding

    kind, algorithm = key[0], ALGORITHMS[child.algorithm]
    takes = {"rsa": ("rsa",), "pss": ("rsa",), "ecdsa-sha256": ("p256", "p384"), "ecdsa-sha384": ("p256", "p384"),
             "eddsa": ("ed25519",)}
    if kind not in takes[algorithm]:
        return False
    sha = hashes.SHA384() if algorithm == "ecdsa-sha384" else hashes.SHA256()
    if kind == "rsa":
        pad = padding.PKCS1v15() if algorithm == "rsa" else padding.PSS(mgf=padding.MGF1(sha), salt_length=32)
        public, more = serialization.load_der_public_key(key[1]), (pad, sha)
    elif kind in ("p256", "p384"):
        curve = ec.SECP256R1() if kind == "p256" else ec.SECP384R1()
        public, more = ec.EllipticCurvePublicKey.from_encoded_point(curve, key[1]), (ec.ECDSA(sha),)
    else:
        public, more = ed25519.Ed25519PublicKey.from_public_bytes(key[1]), ()
    try:
        public.verify(child.signature, child.signed, *more)
        return True
    except InvalidSignature:
        return False


P = 2**255 - 19
D = -121665 * pow(121666, -1, P) % P


def small_or_no_point(key: bytes) -> bool:
    """Whether an Ed25519 key decodes to no point (RFC 8032, section 5.1.3), or to one whose order is 1, 2, 4 or 8."""
    number = int.from_bytes(key, "little")
    y, sign = number & (1 << 255) - 1, number >> 255
    if y >= P:
        return True
    square = (y * y - 1) * pow(D * y * y + 1, -1, P) % P
    x = pow(square, (P + 3) // 8, P)
    if x * x % P != square:
        x = x * pow(2, (P - 1) // 4, P) % P
    if x * x % P != square or x == 0 and sign:
        return True
    for _ in range(3):  # Three times the double, in affine coordinates.
        product = D * x * x * y * y % P
        x, y = 2 * x * y * pow(1 + product, -1, P) % P, (y * y + x * x) * pow(1 - product, -1, P) % P
    return (x, y) == (0, 1)


def is_good_key(key: tuple[str, bytes]) -> bool:
    """Whether a signature under this key would be accepted at all: the table "Keys and algorithms" of the README."""
    from cryptography.hazmat.primitives.asymmetric import ec

    kind, data = key
    if kind == "rsa":
        pair = elements(one(data, 0x30), "UnsupportedKey")[1][1][1:]
        n, e = (int.from_bytes(number[1], "big") for number in elements(one(pair, 0x30), "UnsupportedKey"))
        size = n.bit_length()
        return 2048 <= size <= 4096 and size % 8 == 0 and n % 2 == 1 and e % 2 == 1 and 3 <= e <= 2**32 + 1
    if kind == "ed25519":
        return not small_or_no_point(data)
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1() if kind == "p256" else ec.SECP384R1(), data)
        return True
    except ValueError:
        return False


def values(certificate: Certificate, number: int) -> list[tuple[int, bytes]] | None:
    """The elements of the SEQUENCE in this extension."""
    value = certificate.extensions.get(number)
    return None if value is None else [(p[0], p[1]) for p in elements(one(value, 0x30), "Malformed")]


def path_length(certificate: Certificate) -> int | None:
    basic = values(certificate, 19) or []
    return basic[1][1][0] if len(basic) == 2 else None


def usage_bit(certificate: Certificate, bit: int, absent: bool) -> bool:
    usage = certificate.extensions.get(15)
    return absent if usage is None else one(usage, 3)[1] & bit != 0


def for_servers(certificate: Certificate, absent: bool) -> bool:
    listed = values(certificate, 37)
    return absent if listed is None else any(v == SERVER for _, v in listed)


def is_for(certificate: Certificate, case: dict[str, Any]) -> bool:
    names = values(certificate, 17) or []
    if "ip" in case:
        return (0x87, ipaddress.ip_address(case["ip"]).packed) in names
    host = case["host"].lower()
    wanted = {host}
    parent = host.partition(".")[2]
    listed = {suffix.lower() for suffix in case["policy"]["suffixes"]}
    if "." in parent and case["policy"]["wildcards"] and parent not in listed:
        wanted.add("*." + parent)
    return any(tag == 0x82 and name.decode("ascii").lower() in wanted for tag, name in names)


def current(certificate: Certificate, now: int, before: str = "NotYetValid", after: str = "Expired") -> None:
    need(certificate.start <= now, before)
    need(now <= certificate.end, after)


def check_leaf(leaf: Certificate, case: dict[str, Any]) -> None:
    current(leaf, case["now"])
    need(30 not in leaf.extensions, "NameConstraints")
    need(not is_authority(leaf.extensions), "LeafIsAuthority")
    # digitalSignature, and no keyCertSign.
    need(usage_bit(leaf, 0x80, True) and not usage_bit(leaf, 0x04, False), "WrongUsage")
    need(for_servers(leaf, case["policy"]["purpose"] == "IfPresent"), "WrongPurpose")
    need(is_for(leaf, case), "WrongName")
    need(is_good_key(leaf.key), "BadKey")


def check_anchor(anchor: Certificate, now: int, below: int) -> None:
    """What the certificate of a trust anchor says about its use."""
    current(anchor, now, "AnchorNotYetValid", "AnchorExpired")
    need(30 not in anchor.extensions, "ConstrainedAnchor")
    need(for_servers(anchor, True), "AnchorPurpose")
    most = path_length(anchor)
    need(most is None or below <= most, "AnchorPathTooLong")


def anchored(child: Certificate, anchors: list[Certificate], now: int, below: int) -> str:
    """OK if an anchor signed the certificate and may be used. Otherwise the reason of the first one that signed it."""
    reasons = []
    for anchor in anchors:
        if anchor.subject == child.issuer and child.algorithm in ALGORITHMS and signed_by(child, anchor.key):
            try:
                check_anchor(anchor, now, below)
                return "OK"
            except Refused as reason:
                reasons.append(str(reason))
    if reasons:
        return reasons[0]
    return "UntrustedRoot" if child.algorithm in ALGORITHMS else "UnknownAlgorithm"


def walk(leaf: Certificate, middle: list[Certificate], anchors: list[Certificate], case: dict[str, Any]) -> None:
    now = case["now"]
    need(len(middle) < case["most"], "TooLong")
    check_leaf(leaf, case)
    child, below = leaf, 0
    for issuer in middle:
        if anchored(child, anchors, now, below) == "OK":
            return  # What the server sent above that isn't looked at.
        need(child.issuer == issuer.subject, "IssuerMismatch")
        current(issuer, now)
        need(30 not in issuer.extensions, "NameConstraints")
        need(is_authority(issuer.extensions), "NotAuthority")
        need(usage_bit(issuer, 0x04, True), "WrongUsage")
        # anyExtendedKeyUsage is not serverAuth. The RFC does not say what the extension means on an authority; asking
        # for serverAuth there is the crate's rule.
        need(for_servers(issuer, True), "WrongPurpose")
        most = path_length(issuer)
        need(most is None or below <= most, "PathTooLong")
        need(child.algorithm in ALGORITHMS, "UnknownAlgorithm")
        need(signed_by(child, issuer.key), "BadSignature")
        below += issuer.issuer != issuer.subject
        child = issuer
    end = anchored(child, anchors, now, below)
    need(end == "OK", end)


def check_fields(case: dict[str, Any], pool: dict[str, bytes]) -> None:
    """Every field of a case, before anything is done with it."""
    label = case["id"]
    if not isinstance(case["expect"], str) or not isinstance(case["why"], str):
        raise ValueError(f"{label}: expect and why are texts")
    if case["kind"] in ("reading", "root"):
        pool[case["certificate"]]
        return
    if case["kind"] != "chain":
        raise ValueError(f"{label}: unknown kind")
    for name in [case["leaf"], *case["intermediates"], *case["anchors"]]:
        pool[name]
    if type(case["now"]) is not int or type(case["most"]) is not int or not isinstance(case["openssl"], str):
        raise ValueError(f"{label}: now and most are numbers, and openssl is a text")
    asked = case["policy"]
    if set(asked) != {"purpose", "wildcards", "suffixes"} or asked["purpose"] not in ("Required", "IfPresent"):
        raise ValueError(f"{label}: the policy has other fields")
    if type(asked["wildcards"]) is not bool or not all(isinstance(s, str) and s.isascii() for s in asked["suffixes"]):
        raise ValueError(f"{label}: wildcards is true or false, and suffixes are names")
    if ("ip" in case) == ("host" in case):
        raise ValueError(f"{label}: one of ip and host")
    if "ip" in case:
        ipaddress.ip_address(case["ip"])
    elif not isinstance(case["host"], str) or not case["host"].isascii():
        raise ValueError(f"{label}: host isn't a name")


def answer(case: dict[str, Any], pool: dict[str, bytes]) -> str:
    chain = case["kind"] == "chain"
    if chain:
        # These are read outside the `try`: a chain is about certificates that can be read.
        leaf = read(pool[case["leaf"]])
        middle = [read(pool[n]) for n in case["intermediates"]]
        anchors = [read(pool[n], root=True) for n in case["anchors"]]
    try:
        if chain:
            walk(leaf, middle, anchors, case)
        else:
            read(pool[case["certificate"]], root=case["kind"] == "root")
        return "OK"
    except Refused as reason:
        return str(reason)


def verify_x509(doc: dict[str, Any]) -> tuple[int, int]:
    pool = {name: from_hex(text) for name, text in doc["certificates"].items()}
    for c in doc["cases"]:
        check_fields(c, pool)
    for c in doc["cases"]:
        got = answer(c, pool)
        if got != c["expect"]:
            raise AssertionError(f"{c['id']}: got {got}, expect {c['expect']}")
    return len(doc["cases"]), len(doc["cases"])
