"""Verifiers for elliptic-curve Diffie-Hellman and signature primitives."""

from __future__ import annotations

from typing import Any

from .common import from_hex, hash_alg_crypto


def verify_x25519(doc: dict[str, Any]) -> tuple[int, int]:
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey

    def x25519_raw(k: bytes, u: bytes) -> bytes:
        priv = X25519PrivateKey.from_private_bytes(k)
        pub = X25519PublicKey.from_public_bytes(u)
        return priv.exchange(pub)

    passed = 0
    for c in doc["cases"]:
        if c["kind"] == "scalarmult":
            got = x25519_raw(from_hex(c["scalar"]), from_hex(c["u"])).hex()
        elif c["kind"] == "iterated":
            k = from_hex(c["scalar"])
            u = from_hex(c["u"])
            for _ in range(c["iterations"]):
                nxt = x25519_raw(k, u)
                u = k
                k = nxt
            got = k.hex()
        else:
            raise ValueError(f"Unknown X25519 kind: {c['kind']}")
        if got != c["expect"]:
            raise AssertionError(f"{c['id']}: X25519 mismatch: got {got}, expect {c['expect']}")
        passed += 1
    return passed, len(doc["cases"])


def nist_curve(curve: str) -> tuple[Any, int]:
    """The curve object and the number of bytes of its numbers."""
    from cryptography.hazmat.primitives.asymmetric import ec

    return {"P-256": (ec.SECP256R1(), 32), "P-384": (ec.SECP384R1(), 48)}[curve]


def curve_number(c: dict[str, Any], name: str, size: int) -> int:
    value = from_hex(c[name])
    if len(value) != size:
        raise ValueError(f"{c['id']}: {name} is not {size} bytes")
    return int.from_bytes(value, "big")


def same_curve(c: dict[str, Any], curve: str) -> None:
    if c["curve"] != curve:
        raise ValueError(f"{c['id']}: curve is {c['curve']!r}, not {curve}")


def verify_nist_ecdh(doc: dict[str, Any], curve: str) -> tuple[int, int]:
    from cryptography.hazmat.primitives.asymmetric import ec

    group, size = nist_curve(curve)
    passed = 0
    for c in doc["cases"]:
        same_curve(c, curve)
        d, peer_x, peer_y = (curve_number(c, name, size) for name in ("private_d", "peer_x", "peer_y"))
        want = c["expect"]
        public_x, public_y, shared = (curve_number(want | {"id": c["id"]}, name, size)
                                      for name in ("public_x", "public_y", "shared_z"))
        priv = ec.derive_private_key(d, group)
        own = priv.public_key().public_numbers()
        if (own.x, own.y) != (public_x, public_y):
            raise AssertionError(f"{c['id']}: {curve} public key mismatch")
        peer = ec.EllipticCurvePublicNumbers(peer_x, peer_y, group).public_key()
        if int.from_bytes(priv.exchange(ec.ECDH(), peer), "big") != shared:
            raise AssertionError(f"{c['id']}: {curve} ECDH shared secret mismatch")
        passed += 1
    return passed, len(doc["cases"])


def verify_nist_ecdsa(doc: dict[str, Any], curve: str) -> tuple[int, int]:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric import ec, utils

    group, size = nist_curve(curve)
    passed = 0
    for c in doc["cases"]:
        same_curve(c, curve)
        qx, qy, r, s = (curve_number(c, name, size) for name in ("qx", "qy", "r", "s"))
        msg = from_hex(c["msg"])
        h = hash_alg_crypto(c["hash"])
        valid = c["expect"]["valid"]
        if not isinstance(valid, bool):
            raise ValueError(f"{c['id']}: expect.valid is not true or false")
        pub = ec.EllipticCurvePublicNumbers(qx, qy, group).public_key()
        der_sig = utils.encode_dss_signature(r, s)
        try:
            pub.verify(der_sig, msg, ec.ECDSA(h))
            sig_valid = True
        except InvalidSignature:
            sig_valid = False
        if sig_valid != valid:
            raise AssertionError(f"{c['id']}: ECDSA verify got {sig_valid}, expect {valid}")
        passed += 1
    return passed, len(doc["cases"])


def verify_p256_ecdh(doc: dict[str, Any]) -> tuple[int, int]:
    return verify_nist_ecdh(doc, "P-256")


def verify_p256_ecdsa(doc: dict[str, Any]) -> tuple[int, int]:
    return verify_nist_ecdsa(doc, "P-256")


def verify_p384_ecdh(doc: dict[str, Any]) -> tuple[int, int]:
    return verify_nist_ecdh(doc, "P-384")


def verify_p384_ecdsa(doc: dict[str, Any]) -> tuple[int, int]:
    return verify_nist_ecdsa(doc, "P-384")


def verify_ed25519(doc: dict[str, Any]) -> tuple[int, int]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

    passed = 0
    for c in doc["cases"]:
        priv = Ed25519PrivateKey.from_private_bytes(from_hex(c["secret_key"]))
        pub_bytes = priv.public_key().public_bytes(
            serialization.Encoding.Raw, serialization.PublicFormat.Raw
        )
        if pub_bytes.hex() != c["expect"]["public_key"]:
            raise AssertionError(f"{c['id']}: Ed25519 public key mismatch")
        msg = from_hex(c["msg"])
        sig = priv.sign(msg)
        if sig.hex() != c["expect"]["signature"]:
            raise AssertionError(f"{c['id']}: Ed25519 signature mismatch")
        Ed25519PublicKey.from_public_bytes(pub_bytes).verify(sig, msg)
        passed += 1
    return passed, len(doc["cases"])
