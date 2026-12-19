"""Verifier for Project Wycheproof test vector files."""

from __future__ import annotations

import hashlib
import hmac
import struct
from typing import Any

from .common import hash_alg_crypto, hash_alg_stdlib, hkdf_expand, hkdf_extract


def verify_wycheproof(filename: str, doc: dict[str, Any]) -> tuple[int, int]:
    from cryptography.exceptions import InvalidSignature, InvalidTag, UnsupportedAlgorithm
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa, utils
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

    schema = doc["schema"].replace("_v1.json", ".json")
    passed = 0
    total = 0

    if schema == "aead_test_schema.json":
        alg = doc["algorithm"]
        for g in doc["testGroups"]:
            tag_bytes = g["tagSize"] // 8
            for t in g["tests"]:
                total += 1
                key = bytes.fromhex(t["key"])
                iv = bytes.fromhex(t["iv"])
                aad = bytes.fromhex(t["aad"])
                msg = bytes.fromhex(t["msg"])
                ct = bytes.fromhex(t["ct"])
                tag = bytes.fromhex(t["tag"])
                res = t["result"]
                ok = False
                try:
                    if alg == "AES-GCM":
                        if len(iv) == 0:
                            raise ValueError("empty IV")
                        if 8 <= len(iv) <= 128:
                            dec = Cipher(
                                algorithms.AES(key), modes.GCM(iv, tag, min_tag_length=tag_bytes)
                            ).decryptor()
                            if aad:
                                dec.authenticate_additional_data(aad)
                            pt = dec.update(ct) + dec.finalize()
                        else:
                            pt = gcm_sp800_38d_decrypt(key, iv, ct, aad, tag)
                    elif alg == "CHACHA20-POLY1305":
                        if len(iv) != 12 or len(tag) != 16:
                            raise ValueError("invalid nonce/tag length")
                        pt = ChaCha20Poly1305(key).decrypt(iv, ct + tag, aad)
                    else:
                        raise ValueError(f"Unsupported AEAD algorithm: {alg}")
                    ok = pt == msg
                except (InvalidTag, ValueError):
                    ok = False
                if res == "valid" and not ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: expected valid, failed")
                if res == "invalid" and ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: expected invalid, succeeded")
                passed += 1

    elif schema == "hkdf_test_schema.json":
        hname = doc["algorithm"].replace("HKDF-", "").lower()
        for g in doc["testGroups"]:
            for t in g["tests"]:
                total += 1
                res = t["result"]
                ok = False
                try:
                    prk = hkdf_extract(hname, bytes.fromhex(t["salt"]), bytes.fromhex(t["ikm"]))
                    okm = hkdf_expand(hname, prk, bytes.fromhex(t["info"]), t["size"])
                    ok = okm.hex() == t["okm"]
                except ValueError:
                    ok = False
                if res == "valid" and not ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: HKDF expected valid, failed")
                if res == "invalid" and ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: HKDF expected invalid, succeeded")
                passed += 1

    elif schema == "mac_test_schema.json":
        hname = doc["algorithm"].replace("HMAC", "").lower()
        hfn = hash_alg_stdlib(hname)
        for g in doc["testGroups"]:
            tag_bytes = g["tagSize"] // 8
            for t in g["tests"]:
                total += 1
                got = hmac.new(bytes.fromhex(t["key"]), bytes.fromhex(t["msg"]), hfn).digest()[:tag_bytes]
                ok = got.hex() == t["tag"]
                res = t["result"]
                if res == "valid" and not ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: HMAC expected valid, failed")
                if res == "invalid" and ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: HMAC expected invalid, succeeded")
                passed += 1

    elif schema == "pbkdf_test_schema.json":
        hname = doc["algorithm"].replace("PBKDF2-HMAC", "").lower()
        for g in doc["testGroups"]:
            for t in g["tests"]:
                total += 1
                dk = hashlib.pbkdf2_hmac(
                    hname,
                    bytes.fromhex(t["password"]),
                    bytes.fromhex(t["salt"]),
                    t["iterationCount"],
                    dklen=t["dkLen"],
                )
                ok = dk.hex() == t["dk"]
                res = t["result"]
                if res == "valid" and not ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: PBKDF2 expected valid, failed")
                if res == "invalid" and ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: PBKDF2 expected invalid, succeeded")
                passed += 1

    elif schema == "xdh_comp_schema.json":
        for g in doc["testGroups"]:
            for t in g["tests"]:
                total += 1
                res = t["result"]
                ok = False
                try:
                    priv = X25519PrivateKey.from_private_bytes(bytes.fromhex(t["private"]))
                    pub = X25519PublicKey.from_public_bytes(bytes.fromhex(t["public"]))
                    shared = priv.exchange(pub)
                    ok = shared.hex() == t["shared"]
                except ValueError:
                    ok = False
                if res == "valid" and not ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: X25519 expected valid, failed")
                if res == "invalid" and ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: X25519 expected invalid, succeeded")
                passed += 1

    elif schema in ("ecdh_test_schema.json", "ecdh_ecpoint_test_schema.json"):
        for g in doc["testGroups"]:
            for t in g["tests"]:
                total += 1
                res = t["result"]
                ok = False
                try:
                    d = int.from_bytes(bytes.fromhex(t["private"]), "big", signed=False)
                    if d <= 0:
                        raise ValueError("non-positive scalar")
                    priv = ec.derive_private_key(d, ec.SECP256R1())
                    pub_bytes = bytes.fromhex(t["public"])
                    if schema == "ecdh_test_schema.json":
                        pub = serialization.load_der_public_key(pub_bytes)
                        if not isinstance(pub, ec.EllipticCurvePublicKey) or not isinstance(pub.curve, ec.SECP256R1):
                            raise ValueError("wrong key type/curve")
                    else:
                        pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pub_bytes)
                    shared = priv.exchange(ec.ECDH(), pub)
                    ok = shared.hex() == t["shared"]
                except (ValueError, TypeError, UnsupportedAlgorithm):
                    ok = False
                if res == "valid" and not ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: ECDH expected valid, failed")
                if res == "invalid" and ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: ECDH expected invalid, succeeded")
                passed += 1

    elif schema in ("ecdsa_verify_schema.json", "ecdsa_p1363_verify_schema.json"):
        for g in doc["testGroups"]:
            h = hash_alg_crypto(g["sha"])
            pub = serialization.load_der_public_key(bytes.fromhex(g["publicKeyDer"]))
            for t in g["tests"]:
                total += 1
                res = t["result"]
                sig = bytes.fromhex(t["sig"])
                msg = bytes.fromhex(t["msg"])
                ok = False
                try:
                    if schema == "ecdsa_p1363_verify_schema.json":
                        if len(sig) != 64:
                            raise ValueError("bad P1363 length")
                        r = int.from_bytes(sig[:32], "big")
                        s = int.from_bytes(sig[32:], "big")
                        if r == 0 or s == 0:
                            raise ValueError("zero r or s")
                        der_sig = utils.encode_dss_signature(r, s)
                    else:
                        der_sig = sig
                    pub.verify(der_sig, msg, ec.ECDSA(h))
                    ok = True
                except (InvalidSignature, ValueError):
                    ok = False
                if res == "valid" and not ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: ECDSA expected valid, failed")
                if res == "invalid" and ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: ECDSA expected invalid, succeeded")
                passed += 1

    elif schema == "eddsa_verify_schema.json":
        for g in doc["testGroups"]:
            pk_bytes = bytes.fromhex(g["publicKey"]["pk"])
            pub = Ed25519PublicKey.from_public_bytes(pk_bytes)
            for t in g["tests"]:
                total += 1
                res = t["result"]
                ok = False
                try:
                    pub.verify(bytes.fromhex(t["sig"]), bytes.fromhex(t["msg"]))
                    ok = True
                except (InvalidSignature, ValueError):
                    ok = False
                if res == "valid" and not ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: Ed25519 expected valid, failed")
                if res == "invalid" and ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: Ed25519 expected invalid, succeeded")
                passed += 1

    elif schema == "rsassa_pkcs1_verify_schema.json":
        for g in doc["testGroups"]:
            h = hash_alg_crypto(g["sha"])
            pub = serialization.load_der_public_key(bytes.fromhex(g["publicKeyDer"]))
            for t in g["tests"]:
                total += 1
                res = t["result"]
                ok = False
                try:
                    pub.verify(bytes.fromhex(t["sig"]), bytes.fromhex(t["msg"]), padding.PKCS1v15(), h)
                    ok = True
                except (InvalidSignature, ValueError):
                    ok = False
                if res == "valid" and not ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: RSA PKCS1 expected valid, failed")
                if res == "invalid" and ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: RSA PKCS1 expected invalid, succeeded")
                passed += 1

    elif schema == "rsassa_pss_verify_schema.json":
        for g in doc["testGroups"]:
            h = hash_alg_crypto(g["sha"])
            mgf_h = hash_alg_crypto(g["mgfSha"])
            s_len = g["sLen"]
            pub = serialization.load_der_public_key(bytes.fromhex(g["publicKeyDer"]))
            for t in g["tests"]:
                total += 1
                res = t["result"]
                ok = False
                try:
                    pub.verify(
                        bytes.fromhex(t["sig"]),
                        bytes.fromhex(t["msg"]),
                        padding.PSS(mgf=padding.MGF1(mgf_h), salt_length=s_len),
                        h,
                    )
                    ok = True
                except (InvalidSignature, ValueError):
                    ok = False
                if res == "valid" and not ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: RSA-PSS expected valid, failed")
                if res == "invalid" and ok:
                    raise AssertionError(f"{filename} tcId={t['tcId']}: RSA-PSS expected invalid, succeeded")
                passed += 1

    else:
        raise ValueError(f"Unsupported Wycheproof schema {schema!r} in {filename}")

    return passed, total
