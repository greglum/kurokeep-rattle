"""A verifier for x509/certificates.json: the repository's own certificates and chains.

It reads each certificate with x509_read.py and walks each chain with its own rules, written from RFC 5280 and the README of
crates/x509. Only the signatures are checked with `cryptography`. A case passes when the reason is the expected one, not only
the verdict. The fields of a case are checked first, outside every `try`: a missing or malformed one fails the file.
"""

from __future__ import annotations

import ipaddress
from typing import Any

from .common import from_hex
from .x509_constraints import check_names, count_names, count_subtrees
from .x509_read import ED25519, Certificate, Refused, elements, is_authority, is_host, is_mapped, need, one, read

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


# The limit of the crate for the public exponent. The authorities of the public web use 65537, and some old roots 3.
MOST_EXPONENT = 65537


def rsa_numbers(info: bytes) -> tuple[int, int]:
    """The modulus and the exponent in a subjectPublicKeyInfo."""
    pair = elements(one(info, 0x30), "UnsupportedKey")[1][1][1:]
    n, e = (int.from_bytes(number[1], "big") for number in elements(one(pair, 0x30), "UnsupportedKey"))
    return n, e


def signed_by(child: Certificate, key: tuple[str, bytes]) -> bool:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding

    kind, algorithm = key[0], ALGORITHMS[child.algorithm]
    takes = {"rsa": ("rsa",), "pss": ("rsa",), "ecdsa-sha256": ("p256", "p384"), "ecdsa-sha384": ("p256", "p384"),
             "eddsa": ("ed25519",)}
    if kind not in takes[algorithm] or kind == "rsa" and rsa_numbers(key[1])[1] > MOST_EXPONENT:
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
        n, e = rsa_numbers(data)
        size = n.bit_length()
        return 2048 <= size <= 4096 and size % 8 == 0 and n % 2 == 1 and e % 2 == 1 and 3 <= e <= MOST_EXPONENT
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


def is_public_suffix(name: str, rules: list[str]) -> bool:
    """The algorithm of the Public Suffix List, as its page about the format has it. Of all rules that match the end of the
    name, an exception counts first, and then the one with the most labels. The suffix has as many labels as the rule, and one
    less for an exception. If no rule matches, the rule is `*`."""
    labels = name.split(".")[::-1]
    sizes = {}
    for rule in rules:
        words = rule.removeprefix("!").split(".")[::-1]
        if len(words) <= len(labels) and all(w in ("*", label) for w, label in zip(words, labels)):
            sizes[rule] = len(words)
    exceptions = [rule for rule in sizes if rule.startswith("!")]
    if exceptions:
        return len(labels) == sizes[exceptions[0]] - 1
    return len(labels) == max(sizes.values(), default=1)


def is_for(certificate: Certificate, case: dict[str, Any]) -> bool:
    names = values(certificate, 17) or []
    if "ip" in case:
        address = ipaddress.ip_address(case["ip"]).packed
        return not is_mapped(address) and (0x87, address) in names
    host = case["host"].lower()
    wanted = {host}
    parent = host.partition(".")[2]
    # A wildcard is for no name that is a public suffix, for none right below one, and for none that the list has a rule `*.` for, which
    # says that the names there belong to many owners.
    rules = case["policy"]["suffixes"]
    shared = is_public_suffix(host, rules) or is_public_suffix(parent, rules) or "*." + parent in rules
    if "." in parent and case["policy"]["wildcards"] and not shared:
        wanted.add("*." + parent)
    return any(tag == 0x82 and name.decode("ascii").lower() in wanted for tag, name in names)


def current(certificate: Certificate, now: int, before: str = "NotYetValid", after: str = "Expired") -> None:
    need(certificate.start <= now, before)
    need(now <= certificate.end, after)


def check_leaf(leaf: Certificate, case: dict[str, Any]) -> None:
    current(leaf, case["now"])
    # The validity is from notBefore through notAfter (section 4.1.2.5), so both seconds count.
    most = case["policy"]["lifetime"]
    need(most is None or leaf.end - leaf.start + 1 <= most, "LifetimeTooLong")
    need(30 not in leaf.extensions, "NameConstraints")
    need(not is_authority(leaf.extensions), "LeafIsAuthority")
    # digitalSignature, and no keyCertSign.
    need(usage_bit(leaf, 0x80, True) and not usage_bit(leaf, 0x04, False), "WrongUsage")
    need(for_servers(leaf, case["policy"]["purpose"] == "IfPresent"), "WrongPurpose")
    need(is_for(leaf, case), "WrongName")
    need(is_good_key(leaf.key), "BadKey")


def check_anchor(anchor: Certificate, now: int, below: int, leaf: Certificate, between: list[Certificate], room: int) -> None:
    """What the certificate of a trust anchor says about its use, and about the names of the certificates below it. For those
    `room` is how many of its subtrees may be compared with every name of the chain."""
    current(anchor, now, "AnchorNotYetValid", "AnchorExpired")
    need(for_servers(anchor, True), "AnchorPurpose")
    most = path_length(anchor)
    need(most is None or below <= most, "AnchorPathTooLong")
    need(count_subtrees(anchor) <= room, "TooMuchWork")
    if 30 in anchor.extensions:
        check_names(anchor.extensions[30], leaf, between)


def anchored(child: Certificate, anchors: list[Certificate], *rest: Any) -> str:
    """OK if an anchor signed the certificate and may be used. Otherwise the reason of the first one that signed it."""
    reasons = []
    for anchor in anchors:
        if anchor.subject == child.issuer and child.algorithm in ALGORITHMS and signed_by(child, anchor.key):
            try:
                check_anchor(anchor, *rest)
                return "OK"
            except Refused as reason:
                reasons.append(str(reason))
    if reasons:
        return reasons[0]
    return "UntrustedRoot" if child.algorithm in ALGORITHMS else "UnknownAlgorithm"


def walk(leaf: Certificate, middle: list[Certificate], anchors: list[Certificate], case: dict[str, Any]) -> None:
    now = case["now"]
    need(len(middle) < case["most"], "TooLong")
    # Each certificate may be signed by each anchor with the name of its issuer, and by the certificate after it.
    signers = sum(anchor.subject == child.issuer for child in [leaf, *middle] for anchor in anchors)
    need(len(middle) + signers <= case["policy"]["signatures"], "TooMuchWork")
    # Each name of the chain with each subtree of the chain and of the anchor: so many comparisons are allowed.
    names, trees, work = count_names(leaf, middle), sum(map(count_subtrees, middle)), case["policy"]["work"]
    need(names * trees <= work, "TooMuchWork")
    room = work // names - trees
    check_leaf(leaf, case)
    child, below = leaf, 0
    for at, issuer in enumerate(middle):
        if anchored(child, anchors, now, below, leaf, middle[:at], room) == "OK":
            return  # What the server sent above that isn't looked at.
        need(child.issuer == issuer.subject, "IssuerMismatch")
        current(issuer, now)
        need(is_authority(issuer.extensions), "NotAuthority")
        need(usage_bit(issuer, 0x04, True), "WrongUsage")
        # anyExtendedKeyUsage is not serverAuth. The RFC does not say what the extension means on an authority; asking
        # for serverAuth there is the crate's rule.
        need(for_servers(issuer, True), "WrongPurpose")
        most = path_length(issuer)
        need(most is None or below <= most, "PathTooLong")
        if 30 in issuer.extensions:
            check_names(issuer.extensions[30], leaf, middle[:at])
        need(child.algorithm in ALGORITHMS, "UnknownAlgorithm")
        need(signed_by(child, issuer.key), "BadSignature")
        below += issuer.issuer != issuer.subject
        child = issuer
    end = anchored(child, anchors, now, below, leaf, middle, room)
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
    if set(asked) != {"purpose", "wildcards", "suffixes", "lifetime", "work", "signatures"} or asked["purpose"] not in ("Required", "IfPresent"):
        raise ValueError(f"{label}: the policy has other fields")
    if type(asked["wildcards"]) is not bool or not all(isinstance(s, str) and s.isascii() for s in asked["suffixes"]):
        raise ValueError(f"{label}: wildcards is true or false, and suffixes are names")
    if asked["lifetime"] is not None and type(asked["lifetime"]) is not int:
        raise ValueError(f"{label}: lifetime is a number of seconds, or null")
    if type(asked["work"]) is not int or type(asked["signatures"]) is not int:
        raise ValueError(f"{label}: work is a number of comparisons, and signatures one of checks")
    if not all(is_host(s.removeprefix("!" if s[:1] == "!" else "*.").encode()) and s == s.lower() for s in asked["suffixes"]):
        raise ValueError(f"{label}: one of the suffixes is no rule")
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
