"""Probes of Ed25519, P-256, P-384, RSA and the DER reader."""

from __future__ import annotations

import hashlib
from typing import Iterator

import probes_data as data
from core import Case
from probes_common import gives, refuses

# 0x04 and the coordinates, with the lowest bit of y changed: no point of the curve.
OFF_CURVE = data.P256_PUBLIC[:-2] + f"{int(data.P256_PUBLIC[-2:], 16) ^ 1:02x}"
SECOND_KEY = bytes(range(32, 64)).hex()
OTHER_MESSAGE = b"vecrun probe.".hex()


def ed25519_probes() -> Iterator[Case]:
    for op in ("ed25519-verify", "ed25519-verify-strict"):
        yield gives(f"{op} takes a signature", "ok", op, data.ED_PUBLIC, data.MESSAGE,
                    data.ED_SIGNATURE)
        yield refuses(f"{op} refuses another message", "signature", op, data.ED_PUBLIC,
                      OTHER_MESSAGE, data.ED_SIGNATURE)
        yield refuses(f"{op}: a key of 31 bytes", "key-length", op, data.ED_PUBLIC[:-2],
                      data.MESSAGE, data.ED_SIGNATURE)
    small = (data.ED_SMALL_ORDER, data.MESSAGE, data.ED_SMALL_SIGNATURE)
    yield gives("ed25519-verify takes the neutral point as a key", "ok", "ed25519-verify", *small)
    yield refuses("ed25519-verify-strict refuses it", "signature", "ed25519-verify-strict", *small)


def p256_probes() -> Iterator[Case]:
    public = data.P256_PUBLIC
    digest = hashlib.sha256(bytes.fromhex(data.MESSAGE)).hexdigest()
    other_digest = hashlib.sha256(bytes.fromhex(OTHER_MESSAGE)).hexdigest()
    yield gives("p256-verify-message", "ok", "p256-verify-message", public, data.MESSAGE,
                data.P256_RS)
    yield refuses("p256-verify-message refuses another message", "signature",
                  "p256-verify-message", public, OTHER_MESSAGE, data.P256_RS)
    yield gives("p256-verify-digest", "ok", "p256-verify-digest", public, digest, data.P256_RS)
    yield refuses("p256-verify-digest refuses another digest", "signature", "p256-verify-digest",
                  public, other_digest, data.P256_RS)
    yield gives("p256-verify-der", "ok", "p256-verify-der", public, data.MESSAGE, data.P256_DER)
    yield refuses("p256-verify-der refuses another message", "signature", "p256-verify-der",
                  public, OTHER_MESSAGE, data.P256_DER)
    yield refuses("p256-verify-der refuses a byte after the signature", "der", "p256-verify-der",
                  public, data.MESSAGE, data.P256_DER + "00")
    long_r = "30260221" + "01" + "00" * 32 + "020101"
    yield refuses("p256-verify-der refuses an r of 33 bytes", "integer-too-long",
                  "p256-verify-der", public, data.MESSAGE, long_r)

    yield gives("p256-ecdh", data.P256_SHARED, "p256-ecdh", SECOND_KEY, public)
    yield refuses("p256-ecdh refuses a point off the curve", "point", "p256-ecdh", SECOND_KEY,
                  OFF_CURVE)
    yield gives("p256-decode-point", public[2:], "p256-decode-point", public)
    yield refuses("p256-decode-point refuses a point off the curve", "point", "p256-decode-point",
                  OFF_CURVE)


def p384_probes() -> Iterator[Case]:
    public = data.P384_PUBLIC
    off_curve = public[:-2] + f"{int(public[-2:], 16) ^ 1:02x}"
    second = bytes(range(48, 96)).hex()
    message = bytes.fromhex(data.MESSAGE)
    other = bytes.fromhex(OTHER_MESSAGE)
    digest = hashlib.sha384(message).hexdigest()
    short = hashlib.sha1(message).hexdigest()
    yield gives("p384-verify-message", "ok", "p384-verify-message", public, data.MESSAGE,
                data.P384_RS)
    yield refuses("p384-verify-message refuses another message", "signature",
                  "p384-verify-message", public, OTHER_MESSAGE, data.P384_RS)
    yield gives("p384-verify-digest", "ok", "p384-verify-digest", public, digest, data.P384_RS)
    yield refuses("p384-verify-digest refuses another digest", "signature", "p384-verify-digest",
                  public, hashlib.sha384(other).hexdigest(), data.P384_RS)
    yield gives("p384-verify-digest takes a digest of 20 bytes", "ok", "p384-verify-digest",
                public, short, data.P384_SHA1_RS)
    yield refuses("p384-verify-digest refuses another digest of 20 bytes", "signature",
                  "p384-verify-digest", public, hashlib.sha1(other).hexdigest(), data.P384_SHA1_RS)
    yield gives("p384-verify-der", "ok", "p384-verify-der", public, data.MESSAGE, data.P384_DER)
    yield refuses("p384-verify-der refuses another message", "signature", "p384-verify-der",
                  public, OTHER_MESSAGE, data.P384_DER)
    yield refuses("p384-verify-der refuses a byte after the signature", "der", "p384-verify-der",
                  public, data.MESSAGE, data.P384_DER + "00")
    long_r = "30360231" + "01" + "00" * 48 + "020101"
    yield refuses("p384-verify-der refuses an r of 49 bytes", "integer-too-long",
                  "p384-verify-der", public, data.MESSAGE, long_r)

    yield gives("p384-ecdh", data.P384_SHARED, "p384-ecdh", second, public)
    yield refuses("p384-ecdh refuses a point off the curve", "point", "p384-ecdh", second,
                  off_curve)
    yield gives("p384-decode-point", public[2:], "p384-decode-point", public)
    yield refuses("p384-decode-point refuses a point off the curve", "point", "p384-decode-point",
                  off_curve)


def rsa_probes() -> Iterator[Case]:
    for op, signature, other in (
        ("rsa-pkcs1v15-verify", data.RSA_PKCS1, data.RSA_PSS),
        ("rsa-pss-verify", data.RSA_PSS, data.RSA_PKCS1),
    ):
        key = ("sha256", data.RSA_N, data.RSA_E)
        yield gives(f"{op} takes a signature", "ok", op, *key, data.MESSAGE, signature)
        yield refuses(f"{op} refuses another message", "signature", op, *key, OTHER_MESSAGE,
                      signature)
        yield refuses(f"{op} refuses the other scheme's signature", "signature", op, *key,
                      data.MESSAGE, other)
        yield refuses(f"{op} refuses a zero byte before n", "signature", op, "sha256",
                      "00" + data.RSA_N, data.RSA_E, data.MESSAGE, signature)


def der_probes() -> Iterator[Case]:
    yield gives("der-two-integers, 1 and 255", "01 ff", "der-two-integers", "3007020101020200ff")
    yield gives("der-two-integers, zero is empty", "- 01", "der-two-integers", "3006020100020101")
    yield refuses("der-two-integers refuses a negative one", "der", "der-two-integers",
                  "3006020180020101")
    yield refuses("der-two-integers refuses a long length form", "der", "der-two-integers",
                  "308106020101020101")


def signature_probes() -> Iterator[Case]:
    yield from ed25519_probes()
    yield from p256_probes()
    yield from p384_probes()
    yield from rsa_probes()
    yield from der_probes()
