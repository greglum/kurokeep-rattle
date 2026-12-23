"""Probes of the digests, HMAC, HKDF, PBKDF2, the comparisons, the ciphers and X25519."""

from __future__ import annotations

import hashlib
import hmac
from typing import Iterator

import probes_data as data
from core import Case
from probes_common import gives, refuses

K32 = bytes(range(32))
K16 = bytes(range(16))
NONCE = bytes(range(12)).hex()
AAD = b"aad".hex()
BLOCK = bytes(range(16, 32)).hex()
SALT = b"salt"
MESSAGE = bytes.fromhex(data.MESSAGE)


def extract(name: str, salt: bytes, ikm: bytes) -> str:
    return hmac.new(salt, ikm, name).hexdigest()


def expand(name: str, prk: bytes, info: bytes, size: int) -> str:
    out, last, count = b"", b"", 1
    while len(out) < size:
        last = hmac.new(prk, last + info + bytes([count]), name).digest()
        out, count = out + last, count + 1
    return out[:size].hex()


def label_info(label: bytes, context: bytes, size: int) -> bytes:
    """The HkdfLabel structure of RFC 8446, section 7.1."""
    full = b"tls13 " + label
    return size.to_bytes(2, "big") + bytes([len(full)]) + full + bytes([len(context)]) + context


def flipped(hex_text: str) -> str:
    """The same bytes with the lowest bit of the last one changed."""
    return hex_text[:-2] + f"{int(hex_text[-2:], 16) ^ 1:02x}"


def digest_probes() -> Iterator[Case]:
    for name in ("sha256", "sha384", "sha512"):
        yield gives(f"{name} of the probe message", hashlib.new(name, MESSAGE).hexdigest(), name,
                    data.MESSAGE)


def mac_probes() -> Iterator[Case]:
    for name, verify in (
        ("sha256", "hmac-verify"),
        ("sha384", "hmac-sha384-verify"),
        ("sha512", "hmac-sha512-verify"),
    ):
        tag = hmac.new(K32, MESSAGE, name).hexdigest()
        yield gives(f"hmac-{name}", tag, f"hmac-{name}", K32.hex(), data.MESSAGE)
        yield gives(f"{verify} takes the tag", "ok", verify, K32.hex(), data.MESSAGE, tag)
        yield refuses(f"{verify} refuses a changed tag", "tag-mismatch", verify, K32.hex(),
                      data.MESSAGE, flipped(tag))
        yield refuses(f"{verify} refuses a tag one byte short", "tag-mismatch", verify, K32.hex(),
                      data.MESSAGE, tag[:-2])


def hkdf_probes() -> Iterator[Case]:
    for name, suffix, size in (("sha256", "", 32), ("sha384", "384", 48)):
        prk = extract(name, SALT, K32)
        yield gives(f"hkdf-extract over {name}", prk, f"hkdf-extract{suffix}", SALT.hex(), K32.hex())
        op = f"hkdf-expand{suffix}"
        yield gives(f"{op}, 100 bytes", expand(name, bytes.fromhex(prk), b"info", 100), op, prk,
                    b"info".hex(), 100)
        yield refuses(f"{op} refuses one byte too many", "size", op, prk, "", 255 * size + 1)

        op = f"hkdf-expand-label{suffix}"
        info = label_info(b"key", b"context", 40)
        okm = expand(name, K32, info, 40)
        yield gives(f"{op}, 40 bytes", okm, op, K32.hex(), b"key".hex(), b"context".hex(), 40)
        # Each of these four reaches the crate's `_fits` function.
        for what, label, context, length in (
            ("an empty label", "", "", 32),
            ("a label of 250 bytes", "61" * 250, "", 32),
            ("a context of 256 bytes", "61", "00" * 256, 32),
            ("one byte too many", "61", "", 255 * size + 1),
        ):
            yield refuses(f"{op} refuses {what}", "label-context-or-size", op, K32.hex(), label,
                          context, length)
        yield refuses(f"vecrun refuses a size of 65536 for {op}, as kdf takes 16 bits",
                      "size-over-16-bits", op, K32.hex(), "61", "", 65536)


def other_probes() -> Iterator[Case]:
    key = hashlib.pbkdf2_hmac("sha256", b"password", SALT, 2, 40).hex()
    yield gives("pbkdf2, 2 iterations", key, "pbkdf2", b"password".hex(), SALT.hex(), 2, 40)
    yield refuses("pbkdf2 refuses 0 iterations", "iterations-or-size", "pbkdf2", "", "", 0, 32)

    for name, left, right, same in (
        ("equal", "010203", "010203", True),
        ("both empty", "", "", True),
        ("first byte differs", "810203", "010203", False),
        ("last byte differs", "010203", "010202", False),
        ("right is longer", "0102", "010200", False),
        ("left is longer", "010200", "0102", False),
    ):
        if same:
            yield gives(f"ct-equal, {name}", "true", "ct-equal", left, right)
        else:
            yield refuses(f"ct-equal, {name}", "unequal", "ct-equal", left, right)
    for name, value, zero in (
        ("empty", "", True),
        ("zeros", "00" * 33, True),
        ("last byte is 1", "00" * 32 + "01", False),
        ("first byte is 0x80", "80" + "00" * 32, False),
    ):
        if zero:
            yield gives(f"ct-is-zero, {name}", "true", "ct-is-zero", value)
        else:
            yield refuses(f"ct-is-zero, {name}", "nonzero", "ct-is-zero", value)


def cipher_probes() -> Iterator[Case]:
    key = K32.hex()
    yield gives("chacha20", data.CHACHA20, "chacha20", key, 1, NONCE, data.MESSAGE)
    yield gives("poly1305", data.POLY1305, "poly1305", key, data.MESSAGE)
    yield gives("aead-seal", data.AEAD_SEALED, "aead-seal", key, NONCE, AAD, data.MESSAGE)
    yield gives("aead-open", data.MESSAGE, "aead-open", key, NONCE, AAD, data.AEAD_SEALED)
    yield refuses("aead-open refuses a changed tag", "not-authentic", "aead-open", key, NONCE, AAD,
                  flipped(data.AEAD_SEALED))
    yield gives("x25519", data.X25519_SHARED, "x25519", key, data.X25519_PEER)

    yield gives("aes128-block", data.AES128_BLOCK, "aes128-block", K16.hex(), BLOCK)
    yield gives("aes256-block", data.AES256_BLOCK, "aes256-block", key, BLOCK)
    for bits, cipher_key, sealed in (
        (128, K16.hex(), data.GCM128_SEALED),
        (256, key, data.GCM256_SEALED),
    ):
        yield gives(f"aes-gcm-seal, AES-{bits}", sealed, "aes-gcm-seal", cipher_key, NONCE, AAD,
                    data.MESSAGE)
        yield gives(f"aes-gcm-open, AES-{bits}", data.MESSAGE, "aes-gcm-open", cipher_key, NONCE,
                    AAD, sealed)
        yield refuses(f"aes-gcm-open refuses a changed tag, AES-{bits}", "not-authentic",
                      "aes-gcm-open", cipher_key, NONCE, AAD, flipped(sealed))
    yield refuses("aes-gcm-open refuses a key of 24 bytes", "key-length", "aes-gcm-open",
                  "00" * 24, NONCE, AAD, data.GCM128_SEALED)


def kdf_probes() -> Iterator[Case]:
    yield from digest_probes()
    yield from mac_probes()
    yield from hkdf_probes()
    yield from other_probes()
    yield from cipher_probes()
