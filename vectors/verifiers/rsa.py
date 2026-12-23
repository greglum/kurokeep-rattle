"""Verifiers for RSA signature schemes.

Every field is read before the signature check, outside its `try`: a missing or malformed field
fails the file and never counts as an invalid signature.
"""

from __future__ import annotations

from typing import Any

from .common import from_hex, hash_alg_crypto


def rsa_fields(c: dict[str, Any]) -> tuple[Any, bytes, bytes, Any, bool]:
    """The public key, signature, message, hash and expected verdict of one case."""
    from cryptography.hazmat.primitives.asymmetric import rsa

    n = int.from_bytes(from_hex(c["n"]), "big")
    e = int.from_bytes(from_hex(c["e"]), "big")
    valid = c["expect"]["valid"]
    if not isinstance(valid, bool):
        raise ValueError(f"{c['id']}: expect.valid is not true or false")
    pub = rsa.RSAPublicNumbers(e, n).public_key()
    return pub, from_hex(c["signature"]), from_hex(c["msg"]), hash_alg_crypto(c["hash"]), valid


def verify_rsa_pkcs1v15(doc: dict[str, Any]) -> tuple[int, int]:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric import padding

    passed = 0
    for c in doc["cases"]:
        pub, signature, msg, h, valid = rsa_fields(c)
        try:
            pub.verify(signature, msg, padding.PKCS1v15(), h)
            ok = True
        except InvalidSignature:
            ok = False
        if ok != valid:
            raise AssertionError(f"{c['id']}: RSA PKCS#1 v1.5 got {ok}, expect {valid}")
        passed += 1
    return passed, len(doc["cases"])


def verify_rsa_pss(doc: dict[str, Any]) -> tuple[int, int]:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric import padding

    passed = 0
    for c in doc["cases"]:
        pub, signature, msg, h, valid = rsa_fields(c)
        salt_len = c["salt_len"]
        if type(salt_len) is not int or salt_len < 0:
            raise ValueError(f"{c['id']}: salt_len is not a size")
        pss = padding.PSS(mgf=padding.MGF1(h), salt_length=salt_len)
        try:
            pub.verify(signature, msg, pss, h)
            ok = True
        except InvalidSignature:
            ok = False
        if ok != valid:
            raise AssertionError(f"{c['id']}: RSA-PSS got {ok}, expect {valid}")
        passed += 1
    return passed, len(doc["cases"])
