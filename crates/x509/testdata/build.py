"""Certificates by hand: a small DER writer, and keys and signatures from the openssl command.

Keys are made in a temporary directory that is deleted at the end. None is ever printed or stored.
"""

from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path


def tlv(tag: int, *parts: bytes) -> bytes:
    value = b"".join(parts)
    n = len(value)
    if n < 128:
        length = bytes([n])
    else:
        digits = n.to_bytes((n.bit_length() + 7) // 8, "big")
        length = bytes([0x80 + len(digits)]) + digits
    return bytes([tag]) + length + value


def seq(*parts: bytes) -> bytes:
    return tlv(0x30, *parts)


def integer(content: bytes) -> bytes:
    return tlv(2, content)


def oid(hexadecimal: str) -> bytes:
    return tlv(6, bytes.fromhex(hexadecimal))


def octets(value: bytes) -> bytes:
    return tlv(4, value)


def bits(value: bytes, unused: int = 0) -> bytes:
    return tlv(3, bytes([unused]) + value)


NULL = tlv(5)
TRUE = tlv(1, b"\xff")
FALSE = tlv(1, b"\x00")

ED25519 = seq(oid("2b6570"))
RSA_SHA256 = seq(oid("2a864886f70d01010b"), NULL)
RSA_KEY = seq(oid("2a864886f70d010101"), NULL)
EC_KEY = seq(oid("2a8648ce3d0201"), oid("2a8648ce3d030107"))
P384_KEY = seq(oid("2a8648ce3d0201"), oid("2b81040022"))
ECDSA_SHA256 = seq(oid("2a8648ce3d040302"))
ECDSA_SHA384 = seq(oid("2a8648ce3d040303"))

SERVER = oid("2b06010505070301")
CLIENT = oid("2b06010505070302")
ANYTHING = oid("551d2500")


def name(common: str | bytes) -> bytes:
    """A Name of two parts. Bytes are taken for a Name that is written already."""
    if isinstance(common, bytes):
        return common

    def part(attribute: str, text: str) -> bytes:
        return tlv(0x31, seq(oid(attribute), tlv(12, text.encode())))

    return seq(part("55040a", "Kurokeep Test"), part("550403", common))


def utc(text: str) -> bytes:
    return tlv(23, text.encode())


def general(text: str) -> bytes:
    return tlv(24, text.encode())


def ext(number: int, value: bytes, critical: bytes = b"") -> bytes:
    return seq(tlv(6, bytes([0x55, 0x1D, number])), critical, octets(value))


def basic(ca: bytes = TRUE, path: bytes = b"") -> bytes:
    return ext(19, seq(ca, path), TRUE)


def usage(first: int, unused: int) -> bytes:
    return ext(15, bits(bytes([first]), unused), TRUE)


SIGNS = usage(0x80, 7)
CERTIFIES = usage(0x06, 1)


def purposes(*which: bytes) -> bytes:
    return ext(37, seq(*which))


def dns(*names: bytes) -> bytes:
    return ext(17, seq(*(tlv(0x82, n) for n in names)))


def policy(purpose: str = "Required", wildcards: bool = True, suffixes: list[str] | None = None, lifetime: int | None = None,
           work: int = 250000, signatures: int = 32) -> dict:
    """What the caller of `validate_chain` asks, apart from `most`. Without arguments it is `for_public` with no list and
    without its limit for the lifetime of the leaf, which is in seconds. `work` is the limit for nameConstraints, and `signatures` the
    one for the checks of signatures."""
    return {"purpose": purpose, "wildcards": wildcards, "suffixes": suffixes or [], "lifetime": lifetime, "work": work,
            "signatures": signatures}


def key_id(info: bytes) -> bytes:
    return hashlib.sha256(info).digest()[:20]


def linked(signer: Key, info: bytes) -> list[bytes]:
    """subjectKeyIdentifier and authorityKeyIdentifier, which `openssl verify -x509_strict` asks for."""
    return [ext(14, octets(key_id(info))), ext(35, seq(tlv(0x80, key_id(signer.info))))]


def openssl(*args: str, stdin: bytes = b"") -> bytes:
    done = subprocess.run(["openssl", *args], input=stdin, capture_output=True, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"openssl {args[0]}: {done.stderr.decode()}")
    return done.stdout


class Key:
    """An Ed25519 key, or another one from `openssl genpkey` with these arguments."""

    def __init__(self, folder: Path, label: str, *args: str) -> None:
        self.path = folder / f"{label}.key"
        openssl("genpkey", *(args or ("-algorithm", "ED25519")), "-out", str(self.path))
        self.info = openssl("pkey", "-in", str(self.path), "-pubout", "-outform", "DER")

    def sign(self, message: bytes, digest: str = "sha256") -> bytes:
        """Ed25519, or ECDSA or RSASSA-PKCS1-v1_5 with this hash."""
        source = self.path.with_suffix(".message")
        source.write_bytes(message)
        hashed = () if b"\x2b\x65\x70" in self.info[:12] else ("-digest", digest)
        return openssl("pkeyutl", "-sign", "-rawin", *hashed, "-inkey", str(self.path), "-in", str(source))


VERSION_3 = tlv(0xA0, integer(b"\x02"))
FROM = utc("260601000000Z")
UNTIL = utc("270601000000Z")
LONG = general("20551231235959Z")


def certificate(issuer: str | bytes, signer: Key, subject: str | bytes, info: bytes, extensions: list[bytes] | None, **change) -> bytes:
    """`change` replaces one field with other bytes."""
    inner = change.get("inner", ED25519)
    fields = [
        change.get("version", VERSION_3),
        change.get("serial", integer(b"\x05")),
        inner,
        name(issuer),
        seq(change.get("start", FROM), change.get("end", UNTIL)),
        name(subject),
        info,
        change.get("unique", b""),
    ]
    if extensions is not None:
        fields.append(tlv(0xA3, seq(*extensions)))
    signed = seq(*fields)
    signature = signer.sign(signed, change.get("digest", "sha256"))
    if "signature" in change:
        signature = change["signature"](signature)
    done = seq(signed, change.get("outer", inner), change.get("bits", bits(signature))) + change.get("after", b"")
    return change["whole"](done) if "whole" in change else done
