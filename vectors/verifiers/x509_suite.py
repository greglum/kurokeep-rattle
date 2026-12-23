"""What `cryptography` says: the verdicts of its path verifier on the cases converted from x509-limbo, and the fields that it
reads from the certificates of x509/certificates.json."""

from __future__ import annotations

import ipaddress
import json
import warnings
from datetime import datetime
from typing import Any

from .common import VECTORS_DIR, from_hex

# Some cases are about serial numbers that are zero or negative. `cryptography` warns about each.
warnings.filterwarnings("ignore", message="Parsed a serial number")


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


def constraints_report(der: bytes) -> str:
    """The value of nameConstraints, after `critical:` if it is."""
    from cryptography import x509

    try:
        found = x509.load_der_x509_certificate(der).extensions.get_extension_for_class(x509.NameConstraints)
    except x509.ExtensionNotFound:
        return "-"
    return ("critical:" if found.critical else "") + found.value.public_bytes().hex()


def anchor_report(der: bytes) -> str:
    """The same for `x509-anchor`: what the certificate of a root says about its use. It may be of version 1."""
    said = dict(field.split("=", 1) for field in field_report(der).split(" "))
    servers = said["eku"] == "-" or der_identifier("1.3.6.1.5.5.7.3.1").hex() in said["eku"].split(",")
    return " ".join([
        f"subject={said['subject']}", f"key={said['key']}", f"from={said['from']}", f"to={said['to']}",
        f"servers={str(servers).lower()}", f"pathlen={said['pathlen']}", f"constraints={constraints_report(der)}",
    ])


def verify_x509_fields(doc: dict[str, Any]) -> tuple[int, int]:
    source = json.loads((VECTORS_DIR / "x509/certificates.json").read_text(encoding="utf-8"))["certificates"]
    for c in doc["cases"]:
        report = {"certificate": field_report, "anchor": anchor_report}[c["as"]]
        got = report(from_hex(source[c["certificate"]]))
        if got != c["expect"]:
            raise AssertionError(f"{c['id']}: got {got}, expect {c['expect']}")
    return len(doc["cases"]), len(doc["cases"])
