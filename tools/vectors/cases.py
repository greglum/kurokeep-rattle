"""The list of what runs: each vector file and its mapping to request lines.

To add an algorithm: add a request handler to crates/vecrun, write one mapping function in a
`cases_*.py` file and list its files in FILES. A name may end in `#tag`, to map one file twice.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Iterator

import cases_crypto as crypto
import cases_kdf as kdf
import cases_text as text
from core import Case
from probes import probes

HANDWRITTEN = "handwritten self-check"

FILES: dict[str, Callable[[dict[str, Any]], Iterator[Case]]] = {
    "hash/sha256.json": crypto.digest("sha256"),
    "hash/sha256-extra.json": crypto.digest("sha256"),
    "hash/sha384.json": crypto.digest("sha384"),
    "hash/sha512.json": crypto.digest("sha512"),
    "hmac/hmac-sha256.json": kdf.hmac_rfc,
    "wycheproof/hmac_sha256_test.json": kdf.wycheproof_hmac,
    "kdf/hkdf.json": kdf.hkdf_rfc,
    "wycheproof/hkdf_sha256_test.json": kdf.wycheproof_hkdf,
    "tls13/rfc8448.json": kdf.rfc8448,
    "kdf/pbkdf2-hmac-sha256.json": kdf.pbkdf2_rfc,
    "wycheproof/pbkdf2_hmacsha256_test.json": kdf.wycheproof_pbkdf2,
    "pgwire/scram-sha256.json": kdf.scram,
    "aead/chacha20.json": crypto.chacha20,
    "aead/poly1305.json": crypto.poly1305,
    "aead/poly1305-keygen.json": crypto.poly1305_keygen,
    "aead/chacha20-poly1305.json": crypto.aead,
    "wycheproof/chacha20_poly1305_test.json": crypto.wycheproof_aead,
    "dh/x25519.json": crypto.x25519_rfc,
    "wycheproof/x25519_test.json": crypto.wycheproof_x25519,
    "encoding/base64.json": text.base64_text,
    "encoding/base16.json": text.base16_text,
    "json/rfc8259.json": text.json_texts,
    "json/jsontestsuite.json": text.json_texts,
    "json/jsontestsuite.json#utf8": text.utf8_of_json_suite,
    HANDWRITTEN: lambda _: probes(),
}


def load_cases(vectors: Path, name: str) -> list[Case]:
    doc: dict[str, Any] = {}
    if name != HANDWRITTEN:
        doc = json.loads((vectors / name.split("#")[0]).read_text(encoding="utf-8"))
    return list(FILES[name](doc))
