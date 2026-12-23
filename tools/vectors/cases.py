"""The list of what runs: each vector file and its mapping to request lines.

To add an algorithm: add a request handler to crates/vecrun, write one mapping function in a
`cases_*.py` file and list its files in FILES. A name may end in `#tag`, to map one file twice.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Iterator

import cases_aes as aes
import cases_crypto as crypto
import cases_ecdh as ecdh
import cases_kdf as kdf
import cases_sig as sig
import cases_text as text
import cases_x509 as x509
from cases_tls13 import rfc8448
from core import Case
from probes import probes

HANDWRITTEN = "handwritten self-check"

Mapping = Callable[[dict[str, Any]], Iterator[Case]]

FILES: dict[str, Mapping] = {
    "hash/sha256.json": crypto.digest("sha256"),
    "hash/sha256-extra.json": crypto.digest("sha256"),
    "hash/sha384.json": crypto.digest("sha384"),
    "hash/sha512.json": crypto.digest("sha512"),
    "hmac/hmac-sha256.json": kdf.hmac_rfc(256),
    "hmac/hmac-sha384.json": kdf.hmac_rfc(384),
    "hmac/hmac-sha512.json": kdf.hmac_rfc(512),
    "wycheproof/hmac_sha256_test.json": kdf.wycheproof_hmac(256),
    "wycheproof/hmac_sha384_test.json": kdf.wycheproof_hmac(384),
    "wycheproof/hmac_sha512_test.json": kdf.wycheproof_hmac(512),
    "kdf/hkdf.json": kdf.hkdf_rfc,
    "wycheproof/hkdf_sha256_test.json": kdf.wycheproof_hkdf(256),
    "wycheproof/hkdf_sha384_test.json": kdf.wycheproof_hkdf(384),
    "wycheproof/hkdf_sha512_test.json": kdf.wycheproof_hkdf(512),
    "tls13/rfc8448.json": rfc8448,
    "kdf/pbkdf2-hmac-sha256.json": kdf.pbkdf2_rfc,
    "wycheproof/pbkdf2_hmacsha256_test.json": kdf.wycheproof_pbkdf2,
    "pgwire/scram-sha256.json": kdf.scram,
    "aead/chacha20.json": crypto.chacha20,
    "aead/poly1305.json": crypto.poly1305,
    "aead/poly1305-keygen.json": crypto.poly1305_keygen,
    "aead/chacha20-poly1305.json": crypto.aead,
    "wycheproof/chacha20_poly1305_test.json": crypto.wycheproof_aead,
    "aes/aes128-block.json": aes.block("aes128-block"),
    "aes/aes256-block.json": aes.block("aes256-block"),
    "aes/aes-gcm.json": aes.gcm,
    "wycheproof/aes_gcm_test.json": aes.wycheproof_gcm,
    "dh/x25519.json": crypto.x25519_rfc,
    "wycheproof/x25519_test.json": crypto.wycheproof_x25519,
    "sig/ed25519.json": sig.ed25519_rfc,
    "wycheproof/ed25519_test.json": sig.wycheproof_ed25519,
    "ec/p256-ecdsa-verify.json": sig.cavp_ecdsa,
    "wycheproof/ecdsa_secp256r1_sha256_test.json": sig.wycheproof_ecdsa_der,
    "wycheproof/ecdsa_secp256r1_sha256_p1363_test.json": sig.wycheproof_ecdsa_p1363,
    "ec/p256-ecdh.json": ecdh.cavp_ecdh,
    "wycheproof/ecdh_secp256r1_ecpoint_test.json": ecdh.wycheproof_ecpoint,
    "wycheproof/ecdh_secp256r1_test.json": ecdh.wycheproof_ecdh_spki,
    "ec/p384-ecdsa-verify.json": sig.cavp_ecdsa,
    "ec/p384-ecdsa-rfc6979.json": sig.cavp_ecdsa,
    "wycheproof/ecdsa_secp384r1_sha384_test.json": sig.wycheproof_ecdsa_der,
    "wycheproof/ecdsa_secp384r1_sha384_p1363_test.json": sig.wycheproof_ecdsa_p1363,
    "ec/p384-ecdh.json": ecdh.cavp_ecdh,
    "wycheproof/ecdh_secp384r1_ecpoint_test.json": ecdh.wycheproof_ecpoint,
    "wycheproof/ecdh_secp384r1_test.json": ecdh.wycheproof_ecdh_spki,
    "rsa/rsa-pkcs1v15-verify.json": sig.cavp_rsa("pkcs1v15"),
    "rsa/rsa-pss-verify.json": sig.cavp_rsa("pss"),
    "x509/certificates.json": x509.own,
    "x509/fields.json": x509.fields,
    "x509/limbo-rfc5280.json": x509.limbo,
    "x509/limbo-other.json": x509.limbo,
    "x509/limbo-bettertls.json": x509.limbo,
}

for _bits, _hash in (("2048", "sha256"), ("2048", "sha384"), ("3072", "sha256"), ("4096", "sha256")):
    _name = f"wycheproof/rsa_signature_{_bits}_{_hash}_test.json"
    FILES[_name] = sig.wycheproof_rsa("pkcs1v15")
    FILES[f"{_name}#key"] = sig.wycheproof_rsa_keys
for _name in ("2048_sha256_mgf1_32", "2048_sha384_mgf1_48", "3072_sha256_mgf1_32",
              "4096_sha256_mgf1_32"):
    FILES[f"wycheproof/rsa_pss_{_name}_test.json"] = sig.wycheproof_rsa("pss")

FILES.update(
    {
        "encoding/base64.json": text.base64_text,
        "encoding/base16.json": text.base16_text,
        "json/rfc8259.json": text.json_texts,
        "json/jsontestsuite.json": text.json_texts,
        "json/rfc8259.json#utf8": text.utf8_of_json_suite(()),
        "json/jsontestsuite.json#utf8": text.utf8_of_json_suite(text.ILL_FORMED_UTF8),
        HANDWRITTEN: lambda _: probes(),
    }
)


def load_cases(vectors: Path, name: str) -> list[Case]:
    doc: dict[str, Any] = {}
    if name != HANDWRITTEN:
        doc = json.loads((vectors / name.split("#")[0]).read_text(encoding="utf-8"))
    return list(FILES[name](doc))
