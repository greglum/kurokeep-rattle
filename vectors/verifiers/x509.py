"""Verifiers for the files under x509/: the repository's own certificates and chains, the fields of those
certificates, and the cases converted from x509-limbo.

For certificates.json it reads each certificate with its own DER reader and walks each chain with its own rules, written from RFC 5280 and
the README of crates/x509. Only the signatures are checked with `cryptography`. A case passes when the reason is the
expected one, not only the verdict. The fields of a case are checked first, outside every `try`: a missing or malformed
one fails the file. `Refused` is what the rules say about a certificate, and nothing else raises it.
"""

from __future__ import annotations

import ipaddress
import json
import warnings
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from .common import VECTORS_DIR, from_hex

# Some cases are about serial numbers that are zero or negative. `cryptography` warns about each.
warnings.filterwarnings("ignore", message="Parsed a serial number")

SERVER = bytes.fromhex("2b06010505070301")
RSA_KEY, ED25519 = bytes.fromhex("300d06092a864886f70d0101010500"), bytes.fromhex("300506032b6570")
# id-ecPublicKey with the named curve (RFC 5480, section 2.1.1): the kind, and the length of an uncompressed point.
EC_KEYS = {
    bytes.fromhex("301306072a8648ce3d020106082a8648ce3d030107"): ("p256", 65),
    bytes.fromhex("301006072a8648ce3d020106052b81040022"): ("p384", 97),
}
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


class Refused(Exception):
    """The rules refuse this certificate or chain, for this reason."""


def need(condition: bool, reason: str = "Malformed") -> None:
    if not condition:
        raise Refused(reason)


def elements(data: bytes, reason: str) -> list[tuple[int, bytes, bytes]]:
    """The elements that fill `data`: the tag, the contents, and all the bytes of each."""
    out, at = [], 0
    while at < len(data):
        need(at + 2 <= len(data) and data[at] & 31 != 31, reason)
        size, start = data[at + 1], at + 2
        if size >= 128:
            count = size - 128
            need(1 <= count <= 4 and start + count <= len(data) and data[start] != 0, reason)
            size, start = int.from_bytes(data[start : start + count], "big"), start + count
            need(size >= 128 and size >= 1 << (8 * (count - 1)), reason)
        need(start + size <= len(data), reason)
        out.append((data[at], data[start : start + size], data[at : start + size]))
        at = start + size
    return out


def one(data: bytes, tag: int, reason: str = "Malformed") -> bytes:
    """The contents of the only element."""
    found = elements(data, reason)
    need(len(found) == 1 and found[0][0] == tag, reason)
    return found[0][1]


def shortest(number: bytes) -> bool:
    return len(number) == 1 or len(number) > 1 and not (number[0] == 0 and number[1] < 128 or number[0] == 255 and number[1] >= 128)


def moment(tag: int, text: bytes) -> int:
    """Seconds since 1970. UTCTime is for 1950 to 2049. GeneralizedTime is read for every year: an authority writes it only
    from 2050, but a client has to read both forms (section 4.1.2.5)."""
    digits = {23: 12, 24: 14}.get(tag, 0)
    need(digits > 0 and len(text) == digits + 1 and text[:-1].isdigit() and text[-1:] == b"Z")
    whole = text[:-1].decode()
    if tag == 23:
        whole = ("19" if whole >= "50" else "20") + whole
    parts = [int(whole[:4])] + [int(whole[i : i + 2]) for i in range(4, 14, 2)]
    year, month, day, hour, minute, second = parts
    days = [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    need(1 <= month <= 12 and 1 <= day <= days[month - 1] and hour < 24 and minute < 60 and second < 60)
    return int(datetime(*parts, tzinfo=timezone.utc).timestamp())


@dataclass
class Certificate:
    signed: bytes
    algorithm: bytes
    issuer: bytes
    start: int
    end: int
    subject: bytes
    key: tuple[str, bytes]
    extensions: dict[bytes, bytes]
    signature: bytes


def read_key(info: bytes) -> tuple[str, bytes]:
    """The kind, and the subjectPublicKeyInfo or the bytes of the key."""
    parts = elements(info, "Malformed")
    need([p[0] for p in parts] == [0x30, 3], "UnsupportedKey")
    algorithm, key = parts[0][2], parts[1][1][1:]
    need(parts[1][1][:1] == b"\x00", "UnsupportedKey")
    if algorithm == RSA_KEY:
        numbers = elements(one(key, 0x30, "UnsupportedKey"), "UnsupportedKey")
        need([n[0] for n in numbers] == [2, 2], "UnsupportedKey")
        need(all(shortest(n[1]) and n[1][0] < 128 for n in numbers), "UnsupportedKey")
        return "rsa", info
    if algorithm in EC_KEYS:
        # Only the form is checked here. Whether the point is on the curve is a question for whoever uses the key.
        kind, length = EC_KEYS[algorithm]
        need(len(key) == length and key[0] == 4, "UnsupportedKey")
        return kind, key
    need(algorithm == ED25519 and len(key) == 32, "UnsupportedKey")
    return "ed25519", key


def check_extension(number: int, value: bytes) -> None:
    """The extensions that the crate reads (section 4.2.1)."""
    bad = "BadExtension"
    if number == 19:
        parts = elements(one(value, 0x30, bad), bad)
        need([p[0] for p in parts] in ([], [1], [1, 2]), bad)
        need(not parts or parts[0][1] == b"\xff", bad)
        need(len(parts) < 2 or len(parts[1][1]) == 1 and parts[1][1][0] < 128, bad)
    elif number == 15:
        bits = one(value, 3, bad)
        need(2 <= len(bits) <= 3 and bits[0] < 8 and bits[-1] & -bits[-1] == 1 << bits[0], bad)
    elif number == 37:
        parts = elements(one(value, 0x30, bad), bad)
        need(len(parts) > 0 and all(p[0] == 6 for p in parts), bad)
    elif number == 17:
        parts = elements(one(value, 0x30, bad), bad)
        need(len(parts) > 0, bad)
        for tag, content, _ in parts:
            need(tag != 0x82 or max(content, default=0) < 128, bad)
            need(tag != 0x87 or len(content) in (4, 16), bad)


def read_extensions(items: bytes) -> dict[bytes, bytes]:
    bad, out = "BadExtension", {}
    parts = elements(items, bad)
    need(1 <= len(parts) <= 64, bad)
    critical = []
    for tag, content, _ in parts:
        need(tag == 0x30, bad)
        fields = elements(content, bad)
        need([f[0] for f in fields] in ([6, 4], [6, 1, 4]), bad)
        need(len(fields) == 2 or fields[1][1] == b"\xff", bad)
        oid = fields[0][1]
        need(oid not in out, "DuplicateExtension")
        out[oid] = fields[-1][1]
        if len(fields) == 3:
            critical.append(oid)
    for oid, value in out.items():
        if oid[:2] == b"\x55\x1d" and len(oid) == 3:
            check_extension(oid[2], value)
    known = [bytes([0x55, 0x1D, n]) for n in (14, 15, 17, 19, 30, 35, 37)]
    need(all(c in known for c in critical), "UnknownCriticalExtension")
    return out


def read(der: bytes) -> Certificate:
    outer = elements(one(der, 0x30), "Malformed")
    need([p[0] for p in outer] == [0x30, 0x30, 3] and outer[2][1][:1] == b"\x00")
    fields = elements(outer[0][1], "Malformed")
    need(len(fields) > 0)
    need(fields[0][0] == 0xA0 and one(fields[0][1], 2) == b"\x02", "UnsupportedVersion")
    need([f[0] for f in fields[1:7]] == [2, 0x30, 0x30, 0x30, 0x30, 0x30] and shortest(fields[1][1]))
    need(fields[2][2] == outer[1][2], "AlgorithmMismatch")
    need([f[0] for f in fields[7:]] == [0xA3])
    times = elements(fields[4][1], "Malformed")
    need(len(times) == 2)
    start, end = (moment(t[0], t[1]) for t in times)
    key = read_key(fields[6][1])
    extensions = read_extensions(one(fields[7][1], 0x30))
    if key[0] == "rsa":
        key = ("rsa", fields[6][2])
    return Certificate(outer[0][2], fields[2][2], fields[3][2], start, end, fields[5][2], key, extensions, outer[2][1][1:])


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


def values(certificate: Certificate, number: int) -> list[tuple[int, bytes]] | None:
    """The elements of the SEQUENCE in this extension."""
    value = certificate.extensions.get(bytes([0x55, 0x1D, number]))
    return None if value is None else [(p[0], p[1]) for p in elements(one(value, 0x30), "Malformed")]


def allows(certificate: Certificate, bit: int, purposes: set[bytes]) -> None:
    usage = certificate.extensions.get(b"\x55\x1d\x0f")
    need(usage is None or one(usage, 3)[1] & bit != 0, "WrongUsage")
    listed = values(certificate, 37)
    need(listed is None or any(v in purposes for _, v in listed), "WrongPurpose")


def is_for(certificate: Certificate, case: dict[str, Any]) -> bool:
    names = values(certificate, 17) or []
    if "ip" in case:
        return (0x87, ipaddress.ip_address(case["ip"]).packed) in names
    host = case["host"].lower().encode()
    under = b"*." + host.split(b".", 1)[1] if host.count(b".") >= 2 else host
    return any(tag == 0x82 and name.lower() in (host, under) for tag, name in names)


def walk(leaf: Certificate, middle: list[Certificate], anchors: list[Certificate], case: dict[str, Any]) -> None:
    now = case["now"]
    need(len(middle) < case["most"], "TooLong")

    def current(certificate: Certificate) -> None:
        need(certificate.start <= now, "NotYetValid")
        need(now <= certificate.end, "Expired")
        need(b"\x55\x1d\x1e" not in certificate.extensions, "NameConstraints")

    current(leaf)
    allows(leaf, 0x80, {SERVER})
    need(is_for(leaf, case), "WrongName")
    child, below = leaf, 0
    for issuer in middle:
        need(child.issuer == issuer.subject, "IssuerMismatch")
        current(issuer)
        basic = values(issuer, 19)
        need(bool(basic), "NotAuthority")
        # anyExtendedKeyUsage is not serverAuth. The RFC does not say what the extension means on an authority; asking
        # for serverAuth there is the crate's rule.
        allows(issuer, 0x04, {SERVER})
        need(len(basic) < 2 or below <= basic[1][1][0], "PathTooLong")
        need(child.algorithm in ALGORITHMS, "UnknownAlgorithm")
        need(signed_by(child, issuer.key), "BadSignature")
        below += issuer.issuer != issuer.subject
        child = issuer
    need(child.algorithm in ALGORITHMS, "UnknownAlgorithm")
    need(any(a.subject == child.issuer and signed_by(child, a.key) for a in anchors), "UntrustedRoot")


def check_fields(case: dict[str, Any], pool: dict[str, bytes]) -> None:
    """Every field of a case, before anything is done with it."""
    label = case["id"]
    if not isinstance(case["expect"], str) or not isinstance(case["why"], str):
        raise ValueError(f"{label}: expect and why are texts")
    if case["kind"] == "reading":
        pool[case["certificate"]]
        return
    if case["kind"] != "chain":
        raise ValueError(f"{label}: unknown kind")
    for name in [case["leaf"], *case["intermediates"], *case["anchors"]]:
        pool[name]
    if type(case["now"]) is not int or type(case["most"]) is not int or not isinstance(case["openssl"], str):
        raise ValueError(f"{label}: now and most are numbers, and openssl is a text")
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
        middle, anchors = ([read(pool[n]) for n in case[k]] for k in ("intermediates", "anchors"))
    try:
        if chain:
            walk(leaf, middle, anchors, case)
        else:
            read(pool[case["certificate"]])
        return "OK"
    except Refused as reason:
        return str(reason)


def suite_verdict(case: dict[str, Any], pool: dict[str, bytes], null_time: str) -> str:
    """What the path verifier of `cryptography` says about a case of x509-limbo, with its default (web PKI) profile:
    `accept`, `refuse`, or `unable` where it cannot put the question (no server name, a client, revocation lists, or
    a certificate or name that it cannot read)."""
    from cryptography import x509
    from cryptography.x509 import verification

    peer = case["expected_peer_name"]
    if case["validation_kind"] != "SERVER" or peer is None or case["crls"]:
        return "unable"
    moment_of = datetime.fromisoformat(case["validation_time"] or null_time)
    try:
        leaf = x509.load_der_x509_certificate(pool[case["peer_certificate"]])
        middle = [x509.load_der_x509_certificate(pool[n]) for n in case["untrusted_intermediates"]]
        anchors = [x509.load_der_x509_certificate(pool[n]) for n in case["trusted_certs"]]
        if peer["kind"] == "IP":
            subject = x509.IPAddress(ipaddress.ip_address(peer["value"]))
        else:
            subject = x509.DNSName(peer["value"])
        builder = verification.PolicyBuilder().store(verification.Store(anchors)).time(moment_of)
        if case["max_chain_depth"] is not None:
            builder = builder.max_chain_depth(case["max_chain_depth"])
        builder.build_server_verifier(subject).verify(leaf, middle)
        return "accept"
    except verification.VerificationError:
        return "refuse"
    except (ValueError, TypeError):
        return "unable"


def verify_limbo(doc: dict[str, Any]) -> tuple[int, int]:
    """Recomputes the stored verdict of `cryptography` for each case. The count is of the cases where that verdict is
    also the suite's: the rest are the suite's word alone."""
    pool = {name: from_hex(text) for name, text in doc["certificates"].items()}
    agreed = 0
    for c in doc["cases"]:
        if c["expect"] not in ("accept", "refuse") or c["expect"] != {"SUCCESS": "accept", "FAILURE": "refuse"}[c["expected_result"]]:
            raise ValueError(f"{c['id']}: expect does not say what expected_result says")
        got = suite_verdict(c, pool, doc["null_time"])
        if got != c["cryptography"]:
            raise AssertionError(f"{c['id']}: cryptography says {got}, the file says {c['cryptography']}")
        agreed += got == c["expect"]
    left = doc.get("left_out")
    if left:
        ids = [f"bettertls::{part}::tc{number}" for result in ("accept", "refuse")
               for part, numbers in left[result].items() for number in numbers]
        ids += [c["id"] for c in doc["cases"]]
        if len(set(ids)) != len(ids):
            raise ValueError("left_out: a case is there twice")
    return agreed, len(doc["cases"])


def der_identifier(dotted: str) -> bytes:
    """The contents of the OBJECT IDENTIFIER."""
    first, second, *rest = (int(part) for part in dotted.split("."))
    out = bytearray()
    for number in (40 * first + second, *rest):
        group = [number & 127]
        while number > 127:
            number >>= 7
            group.append(128 | number & 127)
        out += bytes(reversed(group))
    return bytes(out)


def field_report(der: bytes) -> str:
    """The fields of a certificate as `vecrun` prints them, read by `cryptography`."""
    from cryptography import x509
    from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa

    cert = x509.load_der_x509_certificate(der)
    key = cert.public_key()
    if isinstance(key, ec.EllipticCurvePublicKey):
        kind = {"secp256r1": "p256", "secp384r1": "p384"}[key.curve.name]
    else:
        kinds = {rsa.RSAPublicKey: "rsa", ed25519.Ed25519PublicKey: "ed25519"}
        kind = next(name for base, name in kinds.items() if isinstance(key, base))
    serial = cert.serial_number
    size = (serial + (serial < 0)).bit_length() // 8 + 1

    def extension(of: type) -> Any:
        try:
            return cert.extensions.get_extension_for_class(of).value
        except x509.ExtensionNotFound:
            return None

    names = extension(x509.SubjectAlternativeName)
    dns, addresses, others = [], [], 0
    for name in names or []:
        if isinstance(name, x509.DNSName):
            dns.append(name.value.encode("ascii").hex())
        elif isinstance(name, x509.IPAddress):
            addresses.append(name.value.packed.hex())
        else:
            others += 1
    basic, usage, purposes = (extension(t) for t in (x509.BasicConstraints, x509.KeyUsage, x509.ExtendedKeyUsage))
    bits = "-"
    if usage is not None:
        flags = [usage.digital_signature, usage.content_commitment, usage.key_encipherment, usage.data_encipherment,
                 usage.key_agreement, usage.key_cert_sign, usage.crl_sign]
        if usage.key_agreement:
            flags += [usage.encipher_only, usage.decipher_only]
        bits = f"{sum(0x8000 >> i for i, on in enumerate(flags) if on):04x}"
    return " ".join([
        f"serial={serial.to_bytes(size, 'big', signed=True).hex()}",
        f"from={int(cert.not_valid_before_utc.timestamp())}",
        f"to={int(cert.not_valid_after_utc.timestamp())}",
        f"subject={cert.subject.public_bytes().hex()}",
        f"issuer={cert.issuer.public_bytes().hex()}",
        f"key={kind}",
        f"names={'-' if names is None else 'yes'}",
        f"dns={','.join(dns) or '-'}",
        f"ip={','.join(addresses) or '-'}",
        f"other={others}",
        f"ca={'-' if basic is None else str(basic.ca).lower()}",
        f"pathlen={'-' if basic is None or basic.path_length is None else basic.path_length}",
        f"usage={bits}",
        f"eku={'-' if purposes is None else ','.join(der_identifier(p.dotted_string).hex() for p in purposes)}",
    ])


def verify_x509_fields(doc: dict[str, Any]) -> tuple[int, int]:
    source = json.loads((VECTORS_DIR / "x509/certificates.json").read_text(encoding="utf-8"))["certificates"]
    for c in doc["cases"]:
        got = field_report(from_hex(source[c["id"]]))
        if got != c["expect"]:
            raise AssertionError(f"{c['id']}: got {got}, expect {c['expect']}")
    return len(doc["cases"]), len(doc["cases"])


def verify_x509(doc: dict[str, Any]) -> tuple[int, int]:
    pool = {name: from_hex(text) for name, text in doc["certificates"].items()}
    for c in doc["cases"]:
        check_fields(c, pool)
    for c in doc["cases"]:
        got = answer(c, pool)
        if got != c["expect"]:
            raise AssertionError(f"{c['id']}: got {got}, expect {c['expect']}")
    return len(doc["cases"]), len(doc["cases"])
