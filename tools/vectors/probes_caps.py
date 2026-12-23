"""Probes of the limits for one certificate, at the limit and one above it. They would be large as stored vectors, so they are
made here from a stored certificate with other extensions or another subject. `x509-parse` checks no signature."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Iterator

from cases_x509 import parts
from core import Case, accepted
from probes_common import refuses

VECTORS = Path(__file__).resolve().parent.parent.parent / "vectors"
SUBJECT, EXTENSIONS = 5, 7


def tlv(tag: int, *values: bytes) -> bytes:
    value = b"".join(values)
    size = len(value)
    digits = size.to_bytes((size.bit_length() + 7) // 8, "big")
    return bytes([tag]) + (bytes([size]) if size < 128 else bytes([0x80 + len(digits)]) + digits) + value


def extension(number: int, value: bytes) -> bytes:
    return tlv(0x30, tlv(6, bytes([0x55, 0x1D, number])), tlv(4, value))


def with_field(der: bytes, place: int, value: bytes) -> bytes:
    """The certificate with another field in its tbsCertificate."""
    outer = parts(parts(der)[0][1])
    fields = [p[2] for p in parts(outer[0][1])]
    fields[place] = value
    return tlv(0x30, tlv(0x30, *fields), outer[1][2], outer[2][2])


def cap_probes() -> Iterator[Case]:
    pool = json.loads((VECTORS / "x509/certificates.json").read_text(encoding="utf-8"))["certificates"]
    leaf = bytes.fromhex(pool["ed-leaf"])

    def extended(*extensions: bytes) -> bytes:
        return with_field(leaf, EXTENSIONS, tlv(0xA3, tlv(0x30, *extensions)))

    def names(count: int) -> bytes:
        return extended(extension(17, tlv(0x30, *[tlv(0x82, b"a.example")] * count)))

    def purposes(count: int) -> bytes:
        return extended(extension(37, tlv(0x30, *[tlv(6, b"\x2a\x03")] * count)))

    def subtrees(tag: int) -> Callable[[int], bytes]:
        return lambda count: extended(extension(30, tlv(0x30, tlv(tag, *[tlv(0x30, tlv(0x82, b"a.example"))] * count))))

    def dns_name(size: int) -> bytes:
        return extended(extension(17, tlv(0x30, tlv(0x82, b"a" * size))))

    def subject(count: int) -> bytes:
        attribute = tlv(0x30, tlv(6, b"\x55\x04\x03"), tlv(12, b"x"))
        return with_field(leaf, SUBJECT, tlv(0x30, *[tlv(0x31, attribute)] * count))

    def many(count: int) -> bytes:
        """Unknown extensions, each with an identifier of its own. A last byte above 127 wouldn't end one."""
        return extended(*(tlv(0x30, tlv(6, bytes([0x2A, 0x03, n])), tlv(4, b"x")) for n in range(count)))

    def size(count: int) -> bytes:
        """A certificate of so many bytes, with one unknown extension that fills it."""
        fill = count - len(extended(extension(100, bytes(count - 1000)))) + count - 1000
        made = extended(extension(100, bytes(fill)))
        if len(made) != count:
            raise ValueError(f"{len(made)} bytes and not {count}")
        return made

    for what, make, most, reason in [
        ("bytes", size, 65536, "TooLarge"),
        ("extensions", many, 64, "BadExtension"),
        ("names", names, 2048, "BadExtension"),
        ("bytes of a dNSName", dns_name, 253, "BadExtension"),
        ("purposes", purposes, 64, "BadExtension"),
        ("permitted subtrees", subtrees(0xA0), 1024, "BadExtension"),
        ("excluded subtrees", subtrees(0xA1), 1024, "BadExtension"),
        ("parts of a Name", subject, 32, "Malformed"),
    ]:
        yield Case(f"x509-parse takes {most} {what}", [accepted("x509-parse", make(most).hex())])
        yield refuses(f"x509-parse refuses {most + 1} {what}", f"certificate:{reason}", "x509-parse", make(most + 1).hex())
