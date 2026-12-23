"""Shared helpers and manifest checks for vector verifiers."""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

VECTORS_DIR = Path(__file__).resolve().parent.parent
MANIFEST_PATH = VECTORS_DIR / "MANIFEST.sha256"
HEX_RE = re.compile(r"^[0-9a-f]*$")
CRYPTOGRAPHY_VERSION = "51.0.1"


def ensure_cryptography() -> None:
    """Run under exactly the pinned `cryptography`: what it refuses decides verdicts, so another
    release could change a result. Re-exec inside a $TMPDIR virtualenv if this Python has none or
    another one."""
    try:
        import cryptography

        found = cryptography.__version__
    except ImportError:
        found = None
    if found == CRYPTOGRAPHY_VERSION:
        return

    tmpdir = Path(os.environ.get("TMPDIR") or tempfile.gettempdir())
    venv_dir = tmpdir / f"kurokeep-rattle-vectors-venv-{CRYPTOGRAPHY_VERSION}"
    venv_py = venv_dir / "bin" / "python3"
    if Path(sys.prefix).resolve() == venv_dir.resolve():
        sys.exit(f"{venv_dir} has cryptography {found}, not {CRYPTOGRAPHY_VERSION}: delete it")
    if not venv_py.exists():
        print(f"Creating isolated virtualenv under {venv_dir} for `cryptography`...", file=sys.stderr)
        subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=True)
        try:
            subprocess.run(
                [str(venv_dir / "bin" / "pip"), "install", "--quiet",
                 f"cryptography=={CRYPTOGRAPHY_VERSION}"],
                check=True,
            )
        except subprocess.CalledProcessError:
            shutil.rmtree(venv_dir)  # so that the next run does not find a half-made one
            raise
    os.execv(str(venv_py), [str(venv_py), *sys.argv])


def from_hex(s: str) -> bytes:
    if not isinstance(s, str) or len(s) % 2 != 0 or not HEX_RE.match(s):
        raise ValueError(f"Expected lowercase even-length hex string, got: {s!r}")
    return bytes.fromhex(s)


def check_uniform_schema(rel: str, doc: dict[str, Any]) -> None:
    for key in ("source", "url", "retrieved", "license", "cases"):
        if key not in doc:
            raise ValueError(f"{rel}: missing required top-level field {key!r}")
    if not isinstance(doc["cases"], list) or len(doc["cases"]) == 0:
        raise ValueError(f"{rel}: cases must be a non-empty list")
    seen_ids = set()
    for c in doc["cases"]:
        cid = c.get("id")
        if not isinstance(cid, str) or not cid:
            raise ValueError(f"{rel}: case missing non-empty id")
        if cid in seen_ids:
            raise ValueError(f"{rel}: duplicate case id {cid!r}")
        seen_ids.add(cid)
        if "expect" not in c:
            raise ValueError(f"{rel}: case {cid!r} missing expect")


def hash_alg_stdlib(name: str):
    return {
        "sha1": hashlib.sha1,
        "sha224": hashlib.sha224,
        "sha256": hashlib.sha256,
        "sha384": hashlib.sha384,
        "sha512": hashlib.sha512,
    }[name.lower().replace("-", "")]


def hash_alg_crypto(name: str):
    from cryptography.hazmat.primitives import hashes

    return {
        "sha1": hashes.SHA1(),
        "sha224": hashes.SHA224(),
        "sha256": hashes.SHA256(),
        "sha384": hashes.SHA384(),
        "sha512": hashes.SHA512(),
    }[name.lower().replace("-", "")]


def hkdf_extract(hash_name: str, salt: bytes | None, ikm: bytes) -> bytes:
    hfn = hash_alg_stdlib(hash_name)
    hlen = hfn().digest_size
    key = (b"\x00" * hlen) if (salt is None or len(salt) == 0) else salt
    return hmac.new(key, ikm, hfn).digest()


def hkdf_expand(hash_name: str, prk: bytes, info: bytes, length: int) -> bytes:
    hfn = hash_alg_stdlib(hash_name)
    hlen = hfn().digest_size
    if length > 255 * hlen:
        raise ValueError("HKDF length exceeds 255 * HashLen")
    n = (length + hlen - 1) // hlen
    t = b""
    okm = bytearray()
    for i in range(1, n + 1):
        t = hmac.new(prk, t + info + bytes([i]), hfn).digest()
        okm.extend(t)
    return bytes(okm[:length])


def all_vector_files() -> list[Path]:
    return sorted(VECTORS_DIR.rglob("*.json"))


def check_manifest() -> int:
    if not MANIFEST_PATH.exists():
        print(f"ERROR: manifest not found: {MANIFEST_PATH}", file=sys.stderr)
        return 1
    expected: dict[str, str] = {}
    for lineno, raw in enumerate(MANIFEST_PATH.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        parts = line.split("  ", 1)
        if len(parts) != 2 or len(parts[0]) != 64 or not HEX_RE.match(parts[0]):
            print(f"ERROR: malformed manifest line {lineno}: {raw!r}", file=sys.stderr)
            return 1
        expected[parts[1]] = parts[0]

    actual_files = {p.relative_to(VECTORS_DIR).as_posix() for p in all_vector_files()}
    missing_from_manifest = sorted(actual_files - set(expected.keys()))
    missing_from_disk = sorted(set(expected.keys()) - actual_files)
    mismatches = []

    for rel, exp_hash in sorted(expected.items()):
        p = VECTORS_DIR / rel
        if not p.exists():
            continue
        got_hash = hashlib.sha256(p.read_bytes()).hexdigest()
        if got_hash != exp_hash:
            mismatches.append((rel, exp_hash, got_hash))

    if missing_from_manifest:
        print(f"ERROR: vector files missing from MANIFEST.sha256: {missing_from_manifest}", file=sys.stderr)
    if missing_from_disk:
        print(f"ERROR: manifest entries missing from disk: {missing_from_disk}", file=sys.stderr)
    for rel, exp_h, got_h in mismatches:
        print(f"ERROR: SHA-256 mismatch for {rel}:\n  manifest: {exp_h}\n  actual:   {got_h}", file=sys.stderr)

    if missing_from_manifest or missing_from_disk or mismatches:
        return 1

    print(f"MANIFEST OK: {len(expected)} vector files verified against {MANIFEST_PATH.name}")
    return 0


def write_manifest() -> int:
    lines = []
    for p in all_vector_files():
        rel = p.relative_to(VECTORS_DIR).as_posix()
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        lines.append(f"{digest}  {rel}")
    MANIFEST_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {MANIFEST_PATH} with {len(lines)} entries.")
    return 0
