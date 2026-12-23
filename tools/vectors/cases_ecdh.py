"""Mappings for key agreement and point decoding on P-256 and P-384. The curve is the one that the
case or its group names."""

from __future__ import annotations

from typing import Any, Iterator

from core import Case, check, refused, wycheproof_tests
from ec_curves import BY_NAME, BY_WYCHEPROOF, Curve

COMPRESSED = "compressed points are not taken"
CHANGED_POINT = "the file allows the answer or a refusal, and the changed point is off the curve"


def not_plain_spki(curve: Curve) -> str:
    return (
        f"the key is not the plain named-curve {curve.name} SubjectPublicKeyInfo; vecrun reads no "
        "other (that is certificate parsing, which is not in the runner)"
    )


def on_curve(curve: Curve, point: str) -> bool:
    """Whether 0x04 and two coordinates below p are a point: y^2 = x^3 - 3x + b."""
    end = 2 + 2 * curve.size
    x, y = int(point[2:end], 16), int(point[end:], 16)
    p = curve.p
    return point[:2] == "04" and x < p and y < p and (y * y - (x * x * x - 3 * x + curve.b)) % p == 0


def scalar(curve: Curve, hex_number: str) -> str:
    """A private key as the bytes that the API takes. The files write it as a number, with a sign
    byte or without its leading zeros."""
    return int(hex_number, 16).to_bytes(curve.size, "big").hex()


def cavp_ecdh(doc: dict[str, Any]) -> Iterator[Case]:
    """NIST CAVP ECC CDH: the shared secret, the x coordinate of the own public key (as d * G),
    and both points decoded."""
    for c in doc["cases"]:
        curve = BY_NAME[c["curve"]]
        private = scalar(curve, c["private_d"])
        peer = "04" + c["peer_x"] + c["peer_y"]
        expect = c["expect"]
        own = "04" + expect["public_x"] + expect["public_y"]
        yield Case(
            c["id"],
            [
                check(expect["shared_z"], f"{curve.op}-ecdh", private, peer),
                check(expect["public_x"], f"{curve.op}-ecdh", private, curve.g),
                check(peer[2:], f"{curve.op}-decode-point", peer),
                check(own[2:], f"{curve.op}-decode-point", own),
            ],
        )


def point_case(curve: Curve, name: str, c: dict[str, Any], point: str) -> Case:
    """The verdict on one point. `point` is the public key in SEC 1 form. Whenever a secret is
    expected it is the published one, also in an `acceptable` case."""
    result, private = c["result"], scalar(curve, c["private"])
    ecdh, decode = f"{curve.op}-ecdh", f"{curve.op}-decode-point"
    if len(point) == 2 + 2 * curve.size and point[:2] in ("02", "03"):
        return Case(
            name,
            [
                refused("point", ecdh, private, point, why=COMPRESSED),
                refused("point", decode, point, why=COMPRESSED),
            ],
        )
    if result not in ("valid", "invalid", "acceptable"):
        raise ValueError(f"{name}: unexpected result {result!r}")
    if result == "valid" or (result == "acceptable" and on_curve(curve, point)):
        return Case(
            name,
            [check(c["shared"], ecdh, private, point), check(point[2:], decode, point)],
        )
    why = CHANGED_POINT if result == "acceptable" else None
    return Case(
        name,
        [
            refused("point", ecdh, private, point, why=why),
            refused("point", decode, point, why=why),
        ],
    )


def wycheproof_ecpoint(doc: dict[str, Any]) -> Iterator[Case]:
    for group, c in wycheproof_tests(doc):
        curve = BY_WYCHEPROOF[group["curve"]]
        yield point_case(curve, f"tcId {c['tcId']}", c, c["public"])


def wycheproof_ecdh_spki(doc: dict[str, Any]) -> Iterator[Case]:
    """The public keys are SubjectPublicKeyInfo. Only the two plain forms are read, by their fixed
    start; every other case is skipped."""
    for group, c in wycheproof_tests(doc):
        curve = BY_WYCHEPROOF[group["curve"]]
        name = f"tcId {c['tcId']}"
        public = c["public"]
        forms = ((curve.spki_point, 2 + 4 * curve.size), (curve.spki_compressed, 2 + 2 * curve.size))
        for start, length in forms:
            if public.startswith(start) and len(public) == len(start) + length:
                yield point_case(curve, name, c, public[len(start) :])
                break
        else:
            yield Case(name, skip=not_plain_spki(curve))
