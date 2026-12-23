"""Verifier for Project Wycheproof test vector files.

Every field a check uses is read before any `try`, and a `try` catches only what the library raises
to refuse an input. So a missing or malformed field fails the file and never counts as a refusal.
"""

from __future__ import annotations

import hashlib
import hmac
import struct
from typing import Any

from .common import from_hex, hash_alg_crypto, hash_alg_stdlib, hkdf_expand, hkdf_extract

RESULTS = ("valid", "invalid", "acceptable")


def hex_fields(t: dict[str, Any], *names: str) -> list[bytes]:
    return [from_hex(t[name]) for name in names]


def size(obj: dict[str, Any], name: str) -> int:
    value = obj[name]
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} is not a size: {value!r}")
    return value


def expected_result(t: dict[str, Any]) -> str:
    if t["result"] not in RESULTS:
        raise ValueError(f"tcId {t['tcId']}: unknown result {t['result']!r}")
    return t["result"]


def judge(filename: str, t: dict[str, Any], what: str, res: str, ok: bool) -> None:
    if res == "valid" and not ok:
        raise AssertionError(f"{filename} tcId={t['tcId']}: {what} expected valid, failed")
    if res == "invalid" and ok:
        raise AssertionError(f"{filename} tcId={t['tcId']}: {what} expected invalid, succeeded")


def judge_secret(
    filename: str, t: dict[str, Any], what: str, res: str, got: bytes | None, want: bytes
) -> None:
    """For a key agreement: `got` is the computed secret, or None for a refused input. Every case
    leaves only its verdict open: a secret that is computed has to be the published one, also in an
    `acceptable` case."""
    if got is not None and got != want:
        raise AssertionError(f"{filename} tcId={t['tcId']}: {what} computed another secret")
    judge(filename, t, what, res, got is not None)


def verify_wycheproof(filename: str, doc: dict[str, Any]) -> tuple[int, int]:
    from cryptography.exceptions import InvalidSignature, InvalidTag, UnsupportedAlgorithm
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec, padding, utils
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

    def gcm_sp800_38d_decrypt(key: bytes, iv: bytes, ct: bytes, aad: bytes, tag: bytes) -> bytes:
        """SP 800-38D AES-GCM decryption backed by cryptography AES-ECB for IVs outside OpenSSL's [8,128]-byte bound."""
        def aes_block(blk: bytes) -> bytes:
            enc = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
            return enc.update(blk) + enc.finalize()

        def gf_mul(x: int, y: int) -> int:
            z = 0
            v = y
            for i in range(128):
                if (x >> (127 - i)) & 1:
                    z ^= v
                if v & 1:
                    v = (v >> 1) ^ 0xE1000000000000000000000000000000
                else:
                    v >>= 1
            return z

        def ghash(h_int: int, data: bytes) -> bytes:
            y = 0
            for off in range(0, len(data), 16):
                blk = data[off : off + 16].ljust(16, b"\x00")
                y = gf_mul(y ^ int.from_bytes(blk, "big"), h_int)
            return y.to_bytes(16, "big")

        h_int = int.from_bytes(aes_block(b"\x00" * 16), "big")
        if len(iv) == 12:
            j0 = iv + b"\x00\x00\x00\x01"
        else:
            pad_len = (-len(iv)) % 16
            j0 = ghash(h_int, iv + (b"\x00" * (pad_len + 8)) + struct.pack("!Q", len(iv) * 8))

        def gctr(icb: bytes, data: bytes) -> bytes:
            out = bytearray()
            ctr = int.from_bytes(icb[12:], "big")
            prefix = icb[:12]
            for off in range(0, len(data), 16):
                cb = prefix + (ctr & 0xFFFFFFFF).to_bytes(4, "big")
                ks = aes_block(cb)
                chunk = data[off : off + 16]
                out.extend(a ^ b for a, b in zip(chunk, ks))
                ctr += 1
            return bytes(out)

        aad_pad = (-len(aad)) % 16
        ct_pad = (-len(ct)) % 16
        s = ghash(
            h_int,
            aad + (b"\x00" * aad_pad) + ct + (b"\x00" * ct_pad) + struct.pack("!QQ", len(aad) * 8, len(ct) * 8),
        )
        t_full = bytes(a ^ b for a, b in zip(s, aes_block(j0)))
        if not hmac.compare_digest(t_full[: len(tag)], tag):
            raise InvalidTag()
        inc_j0 = j0[:12] + ((int.from_bytes(j0[12:], "big") + 1) & 0xFFFFFFFF).to_bytes(4, "big")
        return gctr(inc_j0, ct)

    curves = {"secp256r1": ec.SECP256R1(), "secp384r1": ec.SECP384R1()}
    schema = doc["schema"].replace("_v1.json", ".json")
    passed = 0
    total = 0

    if schema == "aead_test_schema.json":
        alg = doc["algorithm"]
        if alg not in ("AES-GCM", "CHACHA20-POLY1305"):
            raise ValueError(f"Unsupported AEAD algorithm: {alg!r}")
        for g in doc["testGroups"]:
            tag_bytes = size(g, "tagSize") // 8
            for t in g["tests"]:
                total += 1
                res = expected_result(t)
                key, iv, aad, msg, ct, tag = hex_fields(t, "key", "iv", "aad", "msg", "ct", "tag")
                # Refused without a call: an empty GCM IV, and any ChaCha20 nonce that is not 12
                # bytes (those cases may come without a tag).
                usable = len(iv) != 0 if alg == "AES-GCM" else len(iv) == 12
                if usable and len(tag) != tag_bytes:
                    raise ValueError(f"tcId {t['tcId']}: tag is not {tag_bytes} bytes")
                ok = False
                if usable:
                    try:
                        if alg == "CHACHA20-POLY1305":
                            pt = ChaCha20Poly1305(key).decrypt(iv, ct + tag, aad)
                        elif 8 <= len(iv) <= 128:
                            dec = Cipher(
                                algorithms.AES(key), modes.GCM(iv, tag, min_tag_length=tag_bytes)
                            ).decryptor()
                            if aad:
                                dec.authenticate_additional_data(aad)
                            pt = dec.update(ct) + dec.finalize()
                        else:
                            pt = gcm_sp800_38d_decrypt(key, iv, ct, aad, tag)
                        ok = pt == msg
                    except InvalidTag:
                        ok = False
                judge(filename, t, "AEAD", res, ok)
                passed += 1

    elif schema == "hkdf_test_schema.json":
        hname = doc["algorithm"].replace("HKDF-", "").lower()
        limit = 255 * hash_alg_stdlib(hname)().digest_size
        for g in doc["testGroups"]:
            for t in g["tests"]:
                total += 1
                res = expected_result(t)
                salt, ikm, info, want = hex_fields(t, "salt", "ikm", "info", "okm")
                length = size(t, "size")
                # RFC 5869 section 2.3 refuses more than 255 hash lengths.
                ok = False
                if length <= limit:
                    ok = hkdf_expand(hname, hkdf_extract(hname, salt, ikm), info, length) == want
                judge(filename, t, "HKDF", res, ok)
                passed += 1

    elif schema == "mac_test_schema.json":
        hname = doc["algorithm"].replace("HMAC", "").lower()
        hfn = hash_alg_stdlib(hname)
        for g in doc["testGroups"]:
            tag_bytes = size(g, "tagSize") // 8
            for t in g["tests"]:
                total += 1
                res = expected_result(t)
                key, msg, tag = hex_fields(t, "key", "msg", "tag")
                if len(tag) != tag_bytes:
                    raise ValueError(f"tcId {t['tcId']}: tag is not {tag_bytes} bytes")
                judge(filename, t, "HMAC", res, hmac.new(key, msg, hfn).digest()[:tag_bytes] == tag)
                passed += 1

    elif schema == "pbkdf_test_schema.json":
        hname = doc["algorithm"].replace("PBKDF2-HMAC", "").lower()
        for g in doc["testGroups"]:
            for t in g["tests"]:
                total += 1
                res = expected_result(t)
                password, salt, want = hex_fields(t, "password", "salt", "dk")
                iterations, length = size(t, "iterationCount"), size(t, "dkLen")
                if len(want) != length:
                    raise ValueError(f"tcId {t['tcId']}: dk is not {length} bytes")
                dk = hashlib.pbkdf2_hmac(hname, password, salt, iterations, dklen=length)
                judge(filename, t, "PBKDF2", res, dk == want)
                passed += 1

    elif schema == "xdh_comp_schema.json":
        for g in doc["testGroups"]:
            for t in g["tests"]:
                total += 1
                res = expected_result(t)
                private, public, want = hex_fields(t, "private", "public", "shared")
                priv = X25519PrivateKey.from_private_bytes(private)
                pub = X25519PublicKey.from_public_bytes(public)
                try:
                    got = priv.exchange(pub)
                except ValueError:  # the library refuses an all-zero shared secret
                    got = None
                judge_secret(filename, t, "X25519", res, got, want)
                passed += 1

    elif schema in ("ecdh_test_schema.json", "ecdh_ecpoint_test_schema.json"):
        for g in doc["testGroups"]:
            curve = curves[g["curve"]]
            for t in g["tests"]:
                total += 1
                res = expected_result(t)
                private, public, want = hex_fields(t, "private", "public", "shared")
                priv = ec.derive_private_key(int.from_bytes(private, "big"), curve)
                try:
                    if schema == "ecdh_test_schema.json":
                        pub = serialization.load_der_public_key(public)
                    else:
                        pub = ec.EllipticCurvePublicKey.from_encoded_point(curve, public)
                except (ValueError, UnsupportedAlgorithm):
                    pub = None
                # A key of another type or curve is refused too.
                same = isinstance(pub, ec.EllipticCurvePublicKey) and pub.curve.name == curve.name
                got = priv.exchange(ec.ECDH(), pub) if same else None
                judge_secret(filename, t, "ECDH", res, got, want)
                passed += 1

    elif schema in ("ecdsa_verify_schema.json", "ecdsa_p1363_verify_schema.json"):
        for g in doc["testGroups"]:
            curve = curves[g["publicKey"]["curve"]]
            width = (curve.key_size + 7) // 8
            h = hash_alg_crypto(g["sha"])
            pub = serialization.load_der_public_key(from_hex(g["publicKeyDer"]))
            if pub.curve.name != curve.name:
                raise ValueError(f"{filename}: publicKeyDer is not on {curve.name}")
            for t in g["tests"]:
                total += 1
                res = expected_result(t)
                sig, msg = hex_fields(t, "sig", "msg")
                der_sig = sig
                if schema == "ecdsa_p1363_verify_schema.json":
                    # Refused without a call: not two numbers of the curve's size, or r or s is zero.
                    r, s = int.from_bytes(sig[:width], "big"), int.from_bytes(sig[width:], "big")
                    usable = len(sig) == 2 * width and r and s
                    der_sig = utils.encode_dss_signature(r, s) if usable else None
                ok = False
                if der_sig is not None:
                    try:
                        pub.verify(der_sig, msg, ec.ECDSA(h))
                        ok = True
                    except InvalidSignature:
                        ok = False
                judge(filename, t, "ECDSA", res, ok)
                passed += 1

    elif schema == "eddsa_verify_schema.json":
        for g in doc["testGroups"]:
            pub = Ed25519PublicKey.from_public_bytes(from_hex(g["publicKey"]["pk"]))
            for t in g["tests"]:
                total += 1
                res = expected_result(t)
                sig, msg = hex_fields(t, "sig", "msg")
                try:
                    pub.verify(sig, msg)
                    ok = True
                except InvalidSignature:
                    ok = False
                judge(filename, t, "Ed25519", res, ok)
                passed += 1

    elif schema in ("rsassa_pkcs1_verify_schema.json", "rsassa_pss_verify_schema.json"):
        pss = schema == "rsassa_pss_verify_schema.json"
        for g in doc["testGroups"]:
            h = hash_alg_crypto(g["sha"])
            if pss:
                mgf = padding.MGF1(hash_alg_crypto(g["mgfSha"]))
                pad = padding.PSS(mgf=mgf, salt_length=size(g, "sLen"))
            else:
                pad = padding.PKCS1v15()
            pub = serialization.load_der_public_key(from_hex(g["publicKeyDer"]))
            for t in g["tests"]:
                total += 1
                res = expected_result(t)
                sig, msg = hex_fields(t, "sig", "msg")
                try:
                    pub.verify(sig, msg, pad, h)
                    ok = True
                except InvalidSignature:
                    ok = False
                judge(filename, t, "RSA-PSS" if pss else "RSA PKCS1", res, ok)
                passed += 1

    else:
        raise ValueError(f"Unsupported Wycheproof schema {schema!r} in {filename}")

    return passed, total
