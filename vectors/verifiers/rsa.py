"""Verifiers for RSA signature schemes."""

from __future__ import annotations

from typing import Any

from .common import from_hex, hash_alg_crypto


def verify_rsa_pkcs1v15(doc: dict[str, Any]) -> tuple[int, int]:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    passed = 0
    for c in doc["cases"]:
        ok = False
        try:
            pub = rsa.RSAPublicNumbers(int(c["e"], 16), int(c["n"], 16)).public_key()
            pub.verify(from_hex(c["signature"]), from_hex(c["msg"]), padding.PKCS1v15(), hash_alg_crypto(c["hash"]))
            ok = True
        except (InvalidSignature, ValueError):
            ok = False
        if ok != c["expect"]["valid"]:
            raise AssertionError(f"{c['id']}: RSA PKCS#1 v1.5 got {ok}, expect {c['expect']['valid']}")
        passed += 1
    return passed, len(doc["cases"])


def verify_rsa_pss(doc: dict[str, Any]) -> tuple[int, int]:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    passed = 0
    for c in doc["cases"]:
        ok = False
        try:
            pub = rsa.RSAPublicNumbers(int(c["e"], 16), int(c["n"], 16)).public_key()
            h = hash_alg_crypto(c["hash"])
            pub.verify(
                from_hex(c["signature"]),
                from_hex(c["msg"]),
                padding.PSS(mgf=padding.MGF1(h), salt_length=c["salt_len"]),
                h,
            )
            ok = True
        except (InvalidSignature, ValueError):
            ok = False
        if ok != c["expect"]["valid"]:
            raise AssertionError(f"{c['id']}: RSA-PSS got {ok}, expect {c['expect']['valid']}")
        passed += 1
    return passed, len(doc["cases"])
