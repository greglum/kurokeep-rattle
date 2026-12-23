"""Handwritten self-check. None of these is a published vector. They reach requests and limits that
no file under vectors/ reaches."""

from __future__ import annotations

from typing import Iterator

from core import Case, check


def text(value: str) -> str:
    return value.encode().hex()


def refused(name: str, op: str, *fields: object) -> Case:
    return Case(name, [check("", op, *fields, how="error")])


def probes() -> Iterator[Case]:
    for name, left, right, same in (
        ("equal", "010203", "010203", "true"),
        ("both empty", "", "", "true"),
        ("first byte differs", "810203", "010203", "false"),
        ("last byte differs", "010203", "010202", "false"),
        ("right is longer", "0102", "010200", "false"),
        ("left is longer", "010200", "0102", "false"),
    ):
        yield Case(f"ct-equal, {name}", [check(same, "ct-equal", left, right)])

    for name, data, zero in (
        ("empty", "", "true"),
        ("zeros", "00" * 33, "true"),
        ("last byte is 1", "00" * 32 + "01", "false"),
        ("first byte is 0x80", "80" + "00" * 32, "false"),
    ):
        yield Case(f"ct-is-zero, {name}", [check(zero, "ct-is-zero", data)])

    # RFC 4648 section 5: 62 is `-` and 63 is `_`; section 3.2 lets padding be left out.
    for name, data, encoded in (
        ("empty", "", ""),
        ("one byte", "66", "Zg"),
        ("two bytes", "666f", "Zm8"),
        ("letters 62 and 63", "fbff", "-_8"),
    ):
        yield Case(
            f"base64url, {name}",
            [
                check(text(encoded), "base64url-encode", data),
                check(data, "base64url-decode", text(encoded)),
            ],
        )
    for name, encoded in (
        ("padding", "Zg=="),
        ("standard alphabet", "+/8"),
        ("one leftover letter", "Zm9vY"),
        ("nonzero unused bits", "Zh"),
    ):
        yield Case(
            f"base64url refuses {name}", [check("none", "base64url-decode", text(encoded))]
        )

    secret = "0b" * 32
    yield refused("pbkdf2 refuses 0 iterations", "pbkdf2", "", "", 0, 32)
    yield refused("expand-label refuses an empty label", "hkdf-expand-label", secret, "", "", 32)
    yield refused(
        "expand-label refuses a label of 250 bytes", "hkdf-expand-label", secret, "61" * 250, "", 32
    )
    yield refused(
        "expand-label refuses a context of 256 bytes",
        "hkdf-expand-label",
        secret,
        "61",
        "00" * 256,
        32,
    )
    yield refused(
        "expand-label refuses 8161 bytes", "hkdf-expand-label", secret, "61", "", 8161
    )
    yield refused(
        "expand-label refuses 65536 bytes", "hkdf-expand-label", secret, "61", "", 65536
    )
