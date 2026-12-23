"""Mappings for P-256 key agreement and point decoding."""

from __future__ import annotations

from typing import Any, Iterator

from cases_tls13 import P256_G
from core import Case, check, refused, wycheproof_tests

# The DER before the point in a SubjectPublicKeyInfo with the named curve P-256 (RFC 5480): the two
# object identifiers and the head of the BIT STRING, for a point of 65 bytes and one of 33.
SPKI_POINT = "3059301306072a8648ce3d020106082a8648ce3d030107034200"
SPKI_COMPRESSED = "3039301306072a8648ce3d020106082a8648ce3d030107032200"
NOT_PLAIN_SPKI = (
    "the key is not the plain named-curve P-256 SubjectPublicKeyInfo; vecrun reads no other "
    "(that is certificate parsing, which is not in the runner)"
)
COMPRESSED = "compressed points are not taken"
CHANGED_POINT = "the file allows the answer or a refusal, and the changed point is off the curve"

# The prime and the constant b of the curve (SEC 2), to say on which side of the choice that the
# file leaves open a point falls.
P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B


def on_curve(point: str) -> bool:
    """Whether 0x04 and two coordinates below p are a point: y^2 = x^3 - 3x + b."""
    x, y = int(point[2:66], 16), int(point[66:], 16)
    return point[:2] == "04" and x < P and y < P and (y * y - (x * x * x - 3 * x + B)) % P == 0


def scalar(hex_number: str) -> str:
    """A private key as the 32 bytes that the API takes. The files write it as a number, with a sign
    byte or without its leading zeros."""
    return int(hex_number, 16).to_bytes(32, "big").hex()


def cavp_ecdh(doc: dict[str, Any]) -> Iterator[Case]:
    """NIST CAVP ECC CDH: the shared secret, the x coordinate of the own public key (as d * G),
    and both points decoded."""
    for c in doc["cases"]:
        private = scalar(c["private_d"])
        peer = "04" + c["peer_x"] + c["peer_y"]
        expect = c["expect"]
        own = "04" + expect["public_x"] + expect["public_y"]
        yield Case(
            c["id"],
            [
                check(expect["shared_z"], "p256-ecdh", private, peer),
                check(expect["public_x"], "p256-ecdh", private, P256_G),
                check(peer[2:], "p256-decode-point", peer),
                check(own[2:], "p256-decode-point", own),
            ],
        )


def point_case(name: str, c: dict[str, Any], point: str) -> Case:
    """The verdict on one point. `point` is the public key in SEC 1 form."""
    result, private = c["result"], scalar(c["private"])
    if len(point) == 66 and point[:2] in ("02", "03"):
        return Case(
            name,
            [
                refused("point", "p256-ecdh", private, point, why=COMPRESSED),
                refused("point", "p256-decode-point", point, why=COMPRESSED),
            ],
        )
    if result not in ("valid", "invalid", "acceptable"):
        raise ValueError(f"{name}: unexpected result {result!r}")
    if result == "valid" or (result == "acceptable" and on_curve(point)):
        return Case(
            name,
            [
                check(c["shared"], "p256-ecdh", private, point),
                check(point[2:], "p256-decode-point", point),
            ],
        )
    why = CHANGED_POINT if result == "acceptable" else None
    return Case(
        name,
        [
            refused("point", "p256-ecdh", private, point, why=why),
            refused("point", "p256-decode-point", point, why=why),
        ],
    )


def wycheproof_ecpoint(doc: dict[str, Any]) -> Iterator[Case]:
    for _, c in wycheproof_tests(doc):
        yield point_case(f"tcId {c['tcId']}", c, c["public"])


def wycheproof_ecdh_spki(doc: dict[str, Any]) -> Iterator[Case]:
    """The public keys are SubjectPublicKeyInfo. Only the two plain forms are read, by their fixed
    start; every other case is skipped."""
    for _, c in wycheproof_tests(doc):
        name = f"tcId {c['tcId']}"
        public = c["public"]
        if public.startswith(SPKI_POINT) and len(public) == len(SPKI_POINT) + 130:
            yield point_case(name, c, public[len(SPKI_POINT) :])
        elif public.startswith(SPKI_COMPRESSED) and len(public) == len(SPKI_COMPRESSED) + 66:
            yield point_case(name, c, public[len(SPKI_COMPRESSED) :])
        else:
            yield Case(name, skip=NOT_PLAIN_SPKI)
