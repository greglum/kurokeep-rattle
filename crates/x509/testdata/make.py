#!/usr/bin/env python3
"""Make one of the two sets of certificates of the tests anew, ask `openssl verify` about every chain, and write

    a JSON file                         the certificates and the cases, with both answers
    crates/x509/src/tests/SET_*.rt      the same as tests

Usage: python3 testdata/make.py made|strict [--check | --tests]. The set `made` is from cases.py, and is stored in
vectors/x509/certificates.json. The set `strict` is from strict.py, and is stored in crates/x509/testdata/strict.json.
With --check nothing is written, and the stored chains are only shown to openssl again. With --tests the tests are written
again from the stored file. The keys are thrown away.
"""

from __future__ import annotations

import ipaddress
import json
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from build import openssl
from cases import chains, malformed
from issue import COMMANDS
from strict import readings, strict_chains

HERE = Path(__file__).resolve().parent
STORES = {"made": HERE.parents[2] / "vectors" / "x509" / "certificates.json", "strict": HERE / "strict.json"}
SOURCES = {"made": (chains, malformed), "strict": (strict_chains, readings)}


def ask(folder: Path, pool: dict[str, str], case: dict) -> str:
    """What openssl says about a chain: "OK", or its first error."""

    def pem(label: str, names: list[str]) -> str:
        out = folder / f"{label}.pem"
        text = ""
        for n in names:
            text += openssl("x509", "-inform", "DER", stdin=bytes.fromhex(pool[n])).decode()
        out.write_text(text)
        return str(out)

    server = ("-verify_ip", case["ip"]) if "ip" in case else ("-verify_hostname", case["host"])
    try:
        leaf, middle, root = pem("leaf", [case["leaf"]]), pem("middle", case["intermediates"]), pem("root", case["anchors"])
    except RuntimeError as e:
        return f"unreadable: {e}"
    args = ["openssl", "verify", "-x509_strict", "-purpose", "sslserver", "-attime", str(case["now"]), *server]
    args += ["-CAfile", root] + (["-untrusted", middle] if case["intermediates"] else []) + [leaf]
    done = subprocess.run(args, capture_output=True, text=True, check=False)
    if done.returncode == 0:
        return "OK"
    for line in (done.stdout + done.stderr).splitlines():
        if line.startswith("error "):
            return line.split(": ", 1)[1]
    return "refused"


def constant(label: str) -> str:
    return label.upper().replace("-", "_")


def chain_test(case: dict) -> str:
    middle = ", ".join(constant(n) for n in case["intermediates"])
    roots = ", ".join(constant(n) for n in case["anchors"])
    chain = f"{constant(case['leaf'])}, &[{middle}], &[{roots}], {case['now']}"
    if "ip" in case:
        call = f"outcome_for_address({chain}, b\"{ipaddress.ip_address(case['ip']).packed.hex()}\")"
    else:
        call = f"outcome({chain}, host(b\"{case['host']}\"), {case['most']})"
    want = "None" if case["expect"] == "OK" else f"Some(ChainError::{case['expect']})"
    return (
        f"// {case['why']} openssl: {case['openssl']}.\n#[test]\nfn {case['id']}() {{\n"
        f"    let found = {call};\n    assert!(found == {want});\n}}\n"
    )


def parse_test(case: dict) -> str:
    want = "None" if case["expect"] == "OK" else f"Some(Error::{case['expect']})"
    return f"// {case['why']}\n#[test]\nfn {case['id']}() {{\n    assert!(refusal({constant(case['certificate'])}) == {want});\n}}\n"


def write_tests(kind: str, doc: dict) -> None:
    """The constants and the tests, in files of a bounded size."""
    pool, size, part, body = doc["certificates"], 0, 0, ""
    folder = HERE.parent / "src" / "tests"
    for old in folder.glob(f"{kind}_*.rt"):
        old.unlink()
    head = "//! Written by testdata/make.py: throwaway certificates, as hexadecimal text.\n\n"
    files = []

    def flush() -> None:
        nonlocal size, part, body
        if body:
            label = f"{kind}_certificates_{part}"
            (folder / f"{label}.rt").write_text(head + body.rstrip() + "\n")
            files.append(label)
            size, part, body = 0, part + 1, ""

    for label, text in pool.items():
        if size + len(text) > 11000:
            flush()
        body += f"pub const {constant(label)}: &[u8] = b\"{text}\";\n\n"
        size += len(text)
    flush()
    uses = "".join(f"use super::{f}::*;\n" for f in files)
    first = "//! Written by testdata/make.py. The answer of `openssl verify` stands beside each chain.\n\n" + uses + "use super::*;\n\n"
    (folder / f"{kind}_chains.rt").write_text(first + "\n".join(chain_test(c) for c in doc["cases"] if c["kind"] == "chain"))
    first = "//! Written by testdata/make.py: certificates that `parse_certificate` refuses, and some that it takes.\n\n"
    tests = [parse_test(c) for c in doc["cases"] if c["kind"] == "reading"]
    for at in range(0, len(tests), 60):
        label = f"{kind}_certificates" if len(tests) <= 60 else f"{kind}_readings_{at // 60}"
        (folder / f"{label}.rt").write_text(first + uses + "use super::*;\n\n" + "\n".join(tests[at : at + 60]))


def main() -> int:
    check = "--check" in sys.argv
    kind = next((a for a in sys.argv[1:] if a in STORES), None)
    if kind is None:
        print(__doc__)
        return 2
    store = STORES[kind]
    if "--tests" in sys.argv:
        write_tests(kind, json.loads(store.read_text()))
        return 0
    with tempfile.TemporaryDirectory() as t:
        folder = Path(t)
        if check:
            doc = json.loads(store.read_text())
            wrong = [c["id"] for c in doc["cases"] if c["kind"] == "chain" and ask(folder, doc["certificates"], c) != c["openssl"]]
            print(f"{sum(c['kind'] == 'chain' for c in doc['cases'])} chains shown to openssl again, {len(wrong)} other answers {wrong}")
            return 1 if wrong else 0
        pool: dict[str, bytes] = {}
        cases, parses = (make(folder, pool) for make in SOURCES[kind])
        texts = {k: v.hex() for k, v in pool.items()}
        for case in cases:
            case["openssl"] = ask(folder, texts, case)
    doc = {
        "source": "Generated, throwaway keys. Not published by anyone.",
        "url": "crates/x509/testdata/make.py",
        "retrieved": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "license": "The license of this repository",
        "note": f"Made by `python3 crates/x509/testdata/make.py {kind}` with " + openssl("version").decode().split(" (")[0].strip()
        + (f". The chains rsa, pss, ec and ed come from these commands: {COMMANDS}. build.py and cases.py write the others by hand."
           if kind == "made" else ". build.py and strict.py write them by hand, except for the p384 chain, which is as in issue.py.")
        + " The private keys were deleted. `openssl` is the answer of `openssl verify -x509_strict -purpose sslserver`.",
        "certificates": texts,
        "cases": cases + parses,
    }
    store.write_text(json.dumps(doc, indent=1) + "\n")
    write_tests(kind, doc)
    for c in cases:
        same = (c["openssl"] == "OK") == (c["expect"] == "OK")
        print(f"{'   ' if same else '***'} {c['id']}: expect {c['expect']}, openssl {c['openssl']}")
    print(f"{len(texts)} certificates, {len(cases)} chains, {len(parses)} readings")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
