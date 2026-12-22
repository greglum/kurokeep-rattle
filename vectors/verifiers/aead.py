"""Verifiers for symmetric ciphers and AEAD primitives."""

from __future__ import annotations

import struct
from typing import Any

from .common import from_hex


def verify_chacha20(doc: dict[str, Any]) -> tuple[int, int]:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms

    passed = 0
    for c in doc["cases"]:
        key = from_hex(c["key"])
        nonce12 = from_hex(c["nonce"])
        nonce16 = struct.pack("<I", c["counter"]) + nonce12
        pt = from_hex(c["plaintext"])
        enc = Cipher(algorithms.ChaCha20(key, nonce16), mode=None).encryptor()
        ct = enc.update(pt) + enc.finalize()
        if ct.hex() != c["expect"]:
            raise AssertionError(f"{c['id']}: ChaCha20 ciphertext mismatch")
        passed += 1
    return passed, len(doc["cases"])


def verify_poly1305(doc: dict[str, Any]) -> tuple[int, int]:
    from cryptography.hazmat.primitives.poly1305 import Poly1305

    passed = 0
    for c in doc["cases"]:
        tag = Poly1305.generate_tag(from_hex(c["key"]), from_hex(c["msg"]))
        if tag.hex() != c["expect"]:
            raise AssertionError(f"{c['id']}: Poly1305 tag mismatch")
        passed += 1
    return passed, len(doc["cases"])


def verify_poly1305_keygen(doc: dict[str, Any]) -> tuple[int, int]:
    """RFC 8439 Section 2.6: the first 32 bytes of the ChaCha20 block with counter 0."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms

    passed = 0
    for c in doc["cases"]:
        nonce16 = struct.pack("<I", 0) + from_hex(c["nonce"])
        enc = Cipher(algorithms.ChaCha20(from_hex(c["key"]), nonce16), mode=None).encryptor()
        got = enc.update(bytes(32)) + enc.finalize()
        if got.hex() != c["expect"]:
            raise AssertionError(f"{c['id']}: Poly1305 one-time key mismatch")
        passed += 1
    return passed, len(doc["cases"])


def verify_chacha20_poly1305(doc: dict[str, Any]) -> tuple[int, int]:
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

    passed = 0
    for c in doc["cases"]:
        aead = ChaCha20Poly1305(from_hex(c["key"]))
        nonce = from_hex(c["nonce"])
        aad = from_hex(c["aad"])
        pt = from_hex(c["plaintext"])
        ct_tag = aead.encrypt(nonce, pt, aad)
        ct, tag = ct_tag[:-16], ct_tag[-16:]
        if ct.hex() != c["expect"]["ciphertext"] or tag.hex() != c["expect"]["tag"]:
            raise AssertionError(f"{c['id']}: ChaCha20-Poly1305 mismatch")
        dec = aead.decrypt(nonce, ct_tag, aad)
        if dec != pt:
            raise AssertionError(f"{c['id']}: ChaCha20-Poly1305 round-trip mismatch")
        passed += 1
    return passed, len(doc["cases"])


def verify_aes_block(doc: dict[str, Any]) -> tuple[int, int]:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    passed = 0
    for c in doc["cases"]:
        key = from_hex(c["key"])
        pt = from_hex(c["plaintext"])
        exp = from_hex(c["expect"])
        cipher = Cipher(algorithms.AES(key), modes.ECB())
        enc = cipher.encryptor()
        ct = enc.update(pt) + enc.finalize()
        if ct != exp:
            raise AssertionError(f"{c['id']}: AES-ECB encrypt mismatch")
        dec = cipher.decryptor()
        rt = dec.update(ct) + dec.finalize()
        if rt != pt:
            raise AssertionError(f"{c['id']}: AES-ECB decrypt mismatch")
        passed += 1
    return passed, len(doc["cases"])


def verify_aes_gcm(doc: dict[str, Any]) -> tuple[int, int]:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    passed = 0
    for c in doc["cases"]:
        key = from_hex(c["key"])
        iv = from_hex(c["iv"])
        aad = from_hex(c["aad"])
        exp = c["expect"]
        if exp["valid"]:
            pt = from_hex(c["plaintext"])
            exp_ct = from_hex(exp["ciphertext"])
            exp_tag = from_hex(exp["tag"])
            enc = Cipher(algorithms.AES(key), modes.GCM(iv, min_tag_length=len(exp_tag))).encryptor()
            if aad:
                enc.authenticate_additional_data(aad)
            ct = enc.update(pt) + enc.finalize()
            tag = enc.tag[: len(exp_tag)]
            if ct != exp_ct or tag != exp_tag:
                raise AssertionError(f"{c['id']}: AES-GCM encrypt mismatch")
            dec = Cipher(algorithms.AES(key), modes.GCM(iv, exp_tag, min_tag_length=len(exp_tag))).decryptor()
            if aad:
                dec.authenticate_additional_data(aad)
            rt = dec.update(exp_ct) + dec.finalize()
            if rt != pt:
                raise AssertionError(f"{c['id']}: AES-GCM decrypt mismatch")
        else:
            ct = from_hex(c["ciphertext"])
            tag = from_hex(c["tag"])
            dec = Cipher(algorithms.AES(key), modes.GCM(iv, tag, min_tag_length=len(tag))).decryptor()
            if aad:
                dec.authenticate_additional_data(aad)
            try:
                dec.update(ct) + dec.finalize()
                raise AssertionError(f"{c['id']}: expected AES-GCM decrypt failure, succeeded")
            except InvalidTag:
                pass
        passed += 1
    return passed, len(doc["cases"])
