"""Reads limbo.json, the download of C2SP/x509-limbo, and writes its cases the way vectors/x509/limbo-*.json has them."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from typing import Any

COMMIT = "815c1fbd1e84768bfb7d4b830f358a3e234a0901"
SHA256 = "5251fb2c621b3d3e46fb2ed618ee4a93097751479eb2d234306d487d99fac540"
KEPT = ("validation_kind", "validation_time", "expected_peer_name", "expected_peer_names", "max_chain_depth",
        "key_usage", "extended_key_usage", "signature_algorithms", "features", "conflicts_with", "expected_result")
EXPECT = {"SUCCESS": "accept", "FAILURE": "refuse"}


def read_suite(path: Path) -> list[dict[str, Any]]:
    """The cases of the download, which has to be the one with this SHA-256."""
    download = path.read_bytes()
    found = hashlib.sha256(download).hexdigest()
    if found != SHA256:
        raise SystemExit(f"{path.name} has SHA-256 {found}, not {SHA256}")
    return json.loads(download)["testcases"]


def der(pem: str) -> bytes:
    lines = [line for line in pem.strip().splitlines() if not line.startswith("-----")]
    return base64.b64decode("".join(lines), validate=True)


def pack(cases: list[dict[str, Any]], null_time: str) -> dict[str, Any]:
    """The cases, with each certificate once as the hex of its DER, and without the private keys."""
    names: dict[bytes, str] = {}

    def keep(pem: str) -> str:
        return names.setdefault(der(pem), f"c{len(names) + 1}")

    out = []
    for case in cases:
        item = {"id": case["id"], "kind": "limbo", "why": case["description"]}
        item.update({key: case[key] for key in KEPT})
        item["peer_certificate"] = keep(case["peer_certificate"])
        item["untrusted_intermediates"] = [keep(p) for p in case["untrusted_intermediates"]]
        item["trusted_certs"] = [keep(p) for p in case["trusted_certs"]]
        item["crls"] = [der(p).hex() for p in case["crls"]]
        item["expect"] = EXPECT[case["expected_result"]]
        out.append(item)
    return {"null_time": null_time, "certificates": {label: data.hex() for data, label in names.items()}, "cases": out}
