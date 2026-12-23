"""Independent verification modules for published test vectors."""

from __future__ import annotations

from .aead import (
    verify_aes_block,
    verify_aes_gcm,
    verify_chacha20,
    verify_chacha20_poly1305,
    verify_poly1305,
    verify_poly1305_keygen,
)
from .common import (
    VECTORS_DIR,
    all_vector_files,
    check_manifest,
    check_uniform_schema,
    ensure_cryptography,
    write_manifest,
)
from .curves import (
    verify_ed25519,
    verify_p256_ecdh,
    verify_p256_ecdsa,
    verify_p384_ecdh,
    verify_p384_ecdsa,
    verify_x25519,
)
from .hashes import (
    verify_base16,
    verify_base64,
    verify_hash,
    verify_hkdf,
    verify_hmac,
    verify_pbkdf2,
    verify_scram_sha256,
)
from .rsa import verify_rsa_pkcs1v15, verify_rsa_pss
from .shapes import NOT_MACHINE_VERIFIED, verify_shape_list
from .tls13 import verify_tls13_rfc8448
from .wycheproof import verify_wycheproof
from .x509 import verify_x509
from .x509_suite import verify_limbo, verify_x509_fields

DISPATCH = {
    "hash/sha256.json": lambda d: verify_hash(d, "sha256"),
    "hash/sha256-extra.json": lambda d: verify_hash(d, "sha256"),
    "hash/sha384.json": lambda d: verify_hash(d, "sha384"),
    "hash/sha512.json": lambda d: verify_hash(d, "sha512"),
    "hmac/hmac-sha256.json": lambda d: verify_hmac(d, "sha256"),
    "hmac/hmac-sha384.json": lambda d: verify_hmac(d, "sha384"),
    "hmac/hmac-sha512.json": lambda d: verify_hmac(d, "sha512"),
    "kdf/hkdf.json": verify_hkdf,
    "kdf/pbkdf2-hmac-sha256.json": verify_pbkdf2,
    "encoding/base16.json": verify_base16,
    "encoding/base64.json": verify_base64,
    "pgwire/scram-sha256.json": verify_scram_sha256,
    "aead/chacha20.json": verify_chacha20,
    "aead/poly1305.json": verify_poly1305,
    "aead/poly1305-keygen.json": verify_poly1305_keygen,
    "aead/chacha20-poly1305.json": verify_chacha20_poly1305,
    "aes/aes128-block.json": verify_aes_block,
    "aes/aes256-block.json": verify_aes_block,
    "aes/aes-gcm.json": verify_aes_gcm,
    "dh/x25519.json": verify_x25519,
    "ec/p256-ecdh.json": verify_p256_ecdh,
    "ec/p256-ecdsa-verify.json": verify_p256_ecdsa,
    "ec/p384-ecdh.json": verify_p384_ecdh,
    "ec/p384-ecdsa-rfc6979.json": verify_p384_ecdsa,
    "ec/p384-ecdsa-verify.json": verify_p384_ecdsa,
    "sig/ed25519.json": verify_ed25519,
    "rsa/rsa-pkcs1v15-verify.json": verify_rsa_pkcs1v15,
    "rsa/rsa-pss-verify.json": verify_rsa_pss,
    "tls13/rfc8448.json": verify_tls13_rfc8448,
    "x509/certificates.json": verify_x509,
    "x509/fields.json": verify_x509_fields,
    "x509/limbo-rfc5280.json": verify_limbo,
    "x509/limbo-other.json": verify_limbo,
    "x509/limbo-bettertls.json": verify_limbo,
}

__all__ = [
    "DISPATCH",
    "NOT_MACHINE_VERIFIED",
    "VECTORS_DIR",
    "all_vector_files",
    "check_manifest",
    "check_uniform_schema",
    "ensure_cryptography",
    "verify_shape_list",
    "verify_wycheproof",
    "write_manifest",
]
