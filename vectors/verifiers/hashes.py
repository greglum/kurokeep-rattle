"""Verifiers for hashes, HMAC, HKDF, PBKDF2, Base16, Base64, and SCRAM-SHA-256."""

from __future__ import annotations

import base64
import hashlib
import hmac
from typing import Any

from .common import from_hex, hash_alg_stdlib, hkdf_expand, hkdf_extract


def verify_hash(doc: dict[str, Any], alg: str) -> tuple[int, int]:
    hfn = hash_alg_stdlib(alg)
    passed = 0
    for c in doc["cases"]:
        got = hfn(from_hex(c["msg"]) * c.get("repeat", 1)).hexdigest()
        if got != c["expect"]:
            raise AssertionError(f"{c['id']}: digest mismatch: got {got}, expect {c['expect']}")
        passed += 1
    return passed, len(doc["cases"])


def verify_hmac(doc: dict[str, Any], alg: str) -> tuple[int, int]:
    hfn = hash_alg_stdlib(alg)
    passed = 0
    for c in doc["cases"]:
        tag = hmac.new(from_hex(c["key"]), from_hex(c["data"]), hfn).digest()
        if "truncate_bytes" in c:
            tag = tag[: c["truncate_bytes"]]
        got = tag.hex()
        if got != c["expect"]:
            raise AssertionError(f"{c['id']}: HMAC mismatch: got {got}, expect {c['expect']}")
        passed += 1
    return passed, len(doc["cases"])


def verify_hkdf(doc: dict[str, Any]) -> tuple[int, int]:
    passed = 0
    for c in doc["cases"]:
        salt = None if c["salt"] is None else from_hex(c["salt"])
        ikm = from_hex(c["ikm"])
        info = from_hex(c["info"])
        prk = hkdf_extract(c["hash"], salt, ikm)
        okm = hkdf_expand(c["hash"], prk, info, c["length"])
        if prk.hex() != c["expect"]["prk"]:
            raise AssertionError(f"{c['id']}: PRK mismatch")
        if okm.hex() != c["expect"]["okm"]:
            raise AssertionError(f"{c['id']}: OKM mismatch")
        passed += 1
    return passed, len(doc["cases"])


def verify_pbkdf2(doc: dict[str, Any]) -> tuple[int, int]:
    passed = 0
    for c in doc["cases"]:
        dk = hashlib.pbkdf2_hmac(
            "sha256",
            from_hex(c["password"]),
            from_hex(c["salt"]),
            c["iterations"],
            dklen=c["dk_len"],
        )
        if dk.hex() != c["expect"]:
            raise AssertionError(f"{c['id']}: PBKDF2 mismatch")
        passed += 1
    return passed, len(doc["cases"])


def verify_base16(doc: dict[str, Any]) -> tuple[int, int]:
    passed = 0
    for c in doc["cases"]:
        raw = from_hex(c["input"])
        exp = from_hex(c["expect"])
        if base64.b16encode(raw) != exp:
            raise AssertionError(f"{c['id']}: base16 encode mismatch")
        if base64.b16decode(exp) != raw:
            raise AssertionError(f"{c['id']}: base16 decode mismatch")
        passed += 1
    return passed, len(doc["cases"])


def verify_base64(doc: dict[str, Any]) -> tuple[int, int]:
    passed = 0
    for c in doc["cases"]:
        raw = from_hex(c["input"])
        exp = from_hex(c["expect"])
        enc = base64.b64encode(raw)
        if enc != exp:
            raise AssertionError(f"{c['id']}: base64 encode mismatch")
        dec = base64.b64decode(exp, validate=True)
        if dec != raw:
            raise AssertionError(f"{c['id']}: base64 decode mismatch")
        passed += 1
    return passed, len(doc["cases"])


def verify_scram_sha256(doc: dict[str, Any]) -> tuple[int, int]:
    passed = 0
    for c in doc["cases"]:
        pw = from_hex(c["password"])
        salt = from_hex(c["salt"])
        iters = c["iterations"]
        c1 = from_hex(c["client_first_message"]).decode("utf-8")
        s1 = from_hex(c["server_first_message"]).decode("utf-8")
        c2_exp = from_hex(c["expect"]["client_final_message"]).decode("utf-8")
        s2_exp = from_hex(c["expect"]["server_final_message"]).decode("utf-8")

        # RFC 5802 / RFC 7677 SCRAM-SHA-256 derivation
        salted_pw = hashlib.pbkdf2_hmac("sha256", pw, salt, iters, dklen=32)
        client_key = hmac.new(salted_pw, b"Client Key", hashlib.sha256).digest()
        stored_key = hashlib.sha256(client_key).digest()
        gs2_header = c1.split(",", 2)[0] + "," + c1.split(",", 2)[1] + ","
        client_first_bare = c1[len(gs2_header) :]
        combined_nonce = from_hex(c["combined_nonce"]).decode("ascii")
        channel_binding = base64.b64encode(gs2_header.encode("ascii")).decode("ascii")
        client_final_without_proof = f"c={channel_binding},r={combined_nonce}"
        auth_message = f"{client_first_bare},{s1},{client_final_without_proof}".encode("utf-8")

        client_sig = hmac.new(stored_key, auth_message, hashlib.sha256).digest()
        client_proof = bytes(a ^ b for a, b in zip(client_key, client_sig))
        server_key = hmac.new(salted_pw, b"Server Key", hashlib.sha256).digest()
        server_sig = hmac.new(server_key, auth_message, hashlib.sha256).digest()

        c2_got = f"{client_final_without_proof},p={base64.b64encode(client_proof).decode('ascii')}"
        s2_got = f"v={base64.b64encode(server_sig).decode('ascii')}"
        if client_proof.hex() != c["expect"]["client_proof"]:
            raise AssertionError(f"{c['id']}: client_proof mismatch")
        if server_sig.hex() != c["expect"]["server_signature"]:
            raise AssertionError(f"{c['id']}: server_signature mismatch")
        if c2_got != c2_exp or s2_got != s2_exp:
            raise AssertionError(f"{c['id']}: wire message mismatch")
        passed += 1
    return passed, len(doc["cases"])
