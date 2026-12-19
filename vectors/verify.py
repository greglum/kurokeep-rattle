#!/usr/bin/env python3
"""Independent verification harness for kurokeep-rattle published test vectors.

Uses Python standard library (hashlib, hmac, base64) where sufficient and the
`cryptography` package in an isolated virtualenv under $TMPDIR otherwise.
Nothing is installed globally.

Usage:
    python3 vectors/verify.py             # verify all vector files
    python3 vectors/verify.py --manifest  # check MANIFEST.sha256 integrity
"""

from __future__ import annotations

import argparse
import json
import sys

from verifiers import (
    DISPATCH,
    NOT_MACHINE_VERIFIED,
    VECTORS_DIR,
    all_vector_files,
    check_manifest,
    check_uniform_schema,
    ensure_cryptography,
    verify_shape_list,
    verify_wycheproof,
    write_manifest,
)


def run_verify() -> int:
    ensure_cryptography()
    files = all_vector_files()
    if not files:
        print("ERROR: no vector JSON files found", file=sys.stderr)
        return 1

    rows: list[tuple[str, str, int]] = []
    failures: list[str] = []
    total_verified = 0
    total_unverified = 0

    for p in files:
        rel = p.relative_to(VECTORS_DIR).as_posix()
        size = p.stat().st_size
        if size >= 2 * 1024 * 1024:
            failures.append(f"{rel}: file size {size} bytes exceeds 2 MB limit")
            rows.append((rel, "FAIL (size)", 0))
            continue

        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except Exception as exc:
            failures.append(f"{rel}: JSON parse error: {exc}")
            rows.append((rel, "FAIL (json)", 0))
            continue

        try:
            if rel.startswith("wycheproof/"):
                passed, total = verify_wycheproof(rel, doc)
                rows.append((rel, f"PASS ({passed}/{total})", total))
                total_verified += passed
            elif rel in NOT_MACHINE_VERIFIED:
                n = verify_shape_list(rel, doc)
                rows.append((rel, f"not machine-verified ({n} cases, schema OK)", n))
                total_unverified += n
            elif rel in DISPATCH:
                check_uniform_schema(rel, doc)
                passed, total = DISPATCH[rel](doc)
                rows.append((rel, f"PASS ({passed}/{total})", total))
                total_verified += passed
            else:
                failures.append(f"{rel}: no verifier registered (refusing to skip)")
                rows.append((rel, "FAIL (unhandled)", 0))
        except Exception as exc:
            failures.append(f"{rel}: {exc}")
            rows.append((rel, "FAIL", 0))

    col_w = max(len(r[0]) for r in rows) + 2
    print(f"{'FILE':<{col_w}}STATUS")
    print("-" * (col_w + 46))
    for rel, status, _ in rows:
        print(f"{rel:<{col_w}}{status}")
    print("-" * (col_w + 46))
    print(
        f"Summary: {len(files)} files, {total_verified} cases machine-verified, "
        f"{total_unverified} cases not machine-verified, {len(failures)} failures"
    )

    if failures:
        print("\nFAILURES:", file=sys.stderr)
        for f in failures:
            print(f"  - {f}", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify published test vectors.")
    parser.add_argument("--manifest", action="store_true", help="Check SHA-256 of every vector file against MANIFEST.sha256")
    parser.add_argument("--write-manifest", action="store_true", help="Regenerate MANIFEST.sha256")
    args = parser.parse_args()

    if args.write_manifest:
        return write_manifest()
    if args.manifest:
        return check_manifest()
    return run_verify()


if __name__ == "__main__":
    raise SystemExit(main())
