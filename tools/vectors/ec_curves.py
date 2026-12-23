"""What the mappings have to know about each NIST curve. The constants are those of SEC 2."""

from __future__ import annotations

import dataclasses

from cases_tls13 import P256_G


@dataclasses.dataclass(frozen=True)
class Curve:
    op: str  # the start of its request names
    name: str  # as NIST writes it
    size: int  # the bytes of a number
    message_hash: str  # what `<op>-verify-message` hashes with
    digest_cut: int | None  # the hex digits of a longer digest that the runner passes on; None: all
    p: int
    b: int
    g: str  # the base point, uncompressed
    spki_point: str  # the DER before the point in a SubjectPublicKeyInfo (RFC 5480)
    spki_compressed: str


P256 = Curve(
    op="p256",
    name="P-256",
    size=32,
    message_hash="sha256",
    digest_cut=64,  # `p256::verify` takes 32 bytes, so the cut (FIPS 186-5, 6.4) is made here
    p=0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF,
    b=0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B,
    g=P256_G,
    spki_point="3059301306072a8648ce3d020106082a8648ce3d030107034200",
    spki_compressed="3039301306072a8648ce3d020106082a8648ce3d030107032200",
)

P384 = Curve(
    op="p384",
    name="P-384",
    size=48,
    message_hash="sha384",
    digest_cut=None,  # `p384::verify` takes any length and makes the cut itself
    p=int("ff" * 31 + "fe" + "ff" * 4 + "00" * 8 + "ff" * 4, 16),
    b=0xB3312FA7E23EE7E4988E056BE3F82D19181D9C6EFE8141120314088F5013875AC656398D8A2ED19D2A85C8EDD3EC2AEF,
    g=(
        "04aa87ca22be8b05378eb1c71ef320ad746e1d3b628ba79b9859f741e082542a385502f25dbf55296c3a545e"
        "3872760ab73617de4a96262c6f5d9e98bf9292dc29f8f41dbd289a147ce9da3113b5f0b8c00a60b1ce1d7e81"
        "9d7a431d7c90ea0e5f"
    ),
    spki_point="3076301006072a8648ce3d020106052b81040022036200",
    spki_compressed="3046301006072a8648ce3d020106052b81040022033200",
)

# By the name in a NIST case, and by the name in a Wycheproof group.
BY_NAME = {curve.name: curve for curve in (P256, P384)}
BY_WYCHEPROOF = {"secp256r1": P256, "secp384r1": P384}
