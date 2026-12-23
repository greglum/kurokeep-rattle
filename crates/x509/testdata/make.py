#!/usr/bin/env python3
"""Work on one of the two sets of certificates of the tests. Each set is a JSON file with the certificates and the cases, and
the same cases as tests in crates/x509/src/tests/SET_*.rt.

Usage: python3 testdata/make.py made|strict --add | --check | --tests | --anew

    --add     Read the cases from the Python files again. The stored certificates stay as they are, and only a group of cases
              that is new gets certificates. `openssl verify` is asked about every chain. Then both files are written.
    --check   Nothing is written. The stored chains are shown to openssl again, and the cases have to be those of the Python files.
    --tests   Only write the tests again, from the stored file.
    --anew    Make every certificate of the set anew.

The set `made` is from cases.py, policies.py, fields.py, rules.py, constraints.py, forms.py and bounds.py, and is stored in
vectors/x509/certificates.json. The set `strict` is from strict.py, and is stored in crates/x509/testdata/strict.json. The keys
are thrown away each time, so a stored certificate can't be signed again: to change one, add another in a new group.
"""

from __future__ import annotations

import ipaddress
import json
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from bounds import bounds
from build import openssl
from cases import chains, malformed
from constraints import constraints
from fields import fields
from forms import forms
from issue import COMMANDS
from policies import policies
from rules import rules
from strict import readings, strict_chains

HERE = Path(__file__).resolve().parent
STORES = {"made": HERE.parents[2] / "vectors" / "x509" / "certificates.json", "strict": HERE / "strict.json"}
# The groups of cases. No two groups of a set share a certificate.
SOURCES = {"made": (chains, malformed, policies, fields, rules, constraints, forms, bounds), "strict": (strict_chains, readings)}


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


def policy_text(case: dict) -> str:
    """The `Policy` of a chain."""
    asked = case["policy"]
    suffixes = ", ".join(f"b\"{s}\"" for s in asked["suffixes"])
    fields = [f"purpose: LeafPurpose::{asked['purpose']}"] if asked["purpose"] != "Required" else []
    fields += ["wildcards: false"] if not asked["wildcards"] else []
    fields += [f"max_lifetime: Some({asked['lifetime']})"] if asked["lifetime"] is not None else []
    fields += [f"work: {asked['work']}"] if asked["work"] != 250000 else []
    fields += [f"signatures: {asked['signatures']}"] if asked["signatures"] != 32 else []
    fields += [f"most: {case['most']}"] if case["most"] != 8 else []
    usual = f"public_policy(&[{suffixes}])"
    return f"Policy {{ {', '.join(fields)}, ..{usual} }}" if fields else usual


def chain_test(case: dict) -> str:
    middle = ", ".join(constant(n) for n in case["intermediates"])
    roots = ", ".join(constant(n) for n in case["anchors"])
    chain = f"{constant(case['leaf'])}, &[{middle}], &[{roots}], {case['now']}"
    if "ip" in case:
        call = f"outcome_for_address({chain}, b\"{ipaddress.ip_address(case['ip']).packed.hex()}\", {policy_text(case)})"
    else:
        call = f"{'outcome_bare' if 'bare' in case else 'outcome'}({chain}, host(b\"{case['host']}\"), {policy_text(case)})"
    want = "None" if case["expect"] == "OK" else f"Some(ChainError::{case['expect']})"
    return (
        f"// {case['why']} openssl: {case['openssl']}.\n#[test]\nfn {case['id']}() {{\n"
        f"    let found = {call};\n    assert!(found == {want});\n}}\n"
    )


def parse_test(case: dict) -> str:
    want = "None" if case["expect"] == "OK" else f"Some(Error::{case['expect']})"
    ask = "root_refusal" if case["kind"] == "root" else "refusal"
    return f"// {case['why']}\n#[test]\nfn {case['id']}() {{\n    assert!({ask}({constant(case['certificate'])}) == {want});\n}}\n"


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
    tests = [chain_test(c) for c in doc["cases"] if c["kind"] == "chain"]
    for at in range(0, len(tests), 50):
        (folder / f"{kind}_chains_{at // 50}.rt").write_text(first + "\n".join(tests[at : at + 50]))
    first = "//! Written by testdata/make.py: certificates that `parse_certificate` or `parse_anchor` refuses, and some that they take.\n\n"
    tests = [parse_test(c) for c in doc["cases"] if c["kind"] != "chain"]
    for at in range(0, len(tests), 60):
        (folder / f"{kind}_readings_{at // 60}.rt").write_text(first + uses + "use super::*;\n\n" + "\n".join(tests[at : at + 60]))
    declared = (folder.parent / "tests.rt").read_text()
    missing = [f.stem for f in sorted(folder.glob("*.rt")) if f"mod {f.stem};" not in declared]
    if missing:
        raise SystemExit(f"src/tests.rt doesn't declare {missing}, so their tests wouldn't run")


def gather(folder: Path, kind: str, stored: dict[str, str] | None) -> tuple[dict[str, str], list[dict]]:
    """The certificates and the cases. A group whose certificates are all stored keeps them, and the new ones are dropped."""
    texts, cases = {}, []
    for make in SOURCES[kind]:
        pool: dict[str, bytes] = {}
        cases += make(folder, pool)
        have = [label for label in pool if label in (stored or {})]
        if have and len(have) != len(pool):
            raise SystemExit(f"{make.__name__}: some certificates are stored and some not: {sorted(set(pool) - set(have))}")
        texts.update({label: stored[label] if have else der.hex() for label, der in pool.items()})
    if set(stored or {}) - set(texts):
        raise SystemExit(f"no case makes these stored certificates: {sorted(set(stored) - set(texts))}")
    if len({c["id"] for c in cases}) != len(cases):
        raise SystemExit("two cases have the same id")
    return texts, cases


def check(folder: Path, kind: str, doc: dict) -> int:
    """The stored file against the Python files and openssl."""
    chains = [c for c in doc["cases"] if c["kind"] == "chain"]
    wrong = [c["id"] for c in chains if ask(folder, doc["certificates"], c) != c["openssl"]]
    print(f"{len(chains)} chains shown to openssl again, {len(wrong)} other answers {wrong}")
    texts, cases = gather(folder, kind, doc["certificates"])
    written = [{k: v for k, v in c.items() if k != "openssl"} for c in doc["cases"]]
    same = cases == written and texts == doc["certificates"]
    print(f"{len(cases)} cases, {'the same as' if same else 'OTHER THAN'} in the Python files")
    return 0 if same and not wrong else 1


def main() -> int:
    kind = next((a for a in sys.argv[1:] if a in STORES), None)
    modes = [a for a in sys.argv[1:] if a in ("--add", "--check", "--tests", "--anew")]
    if kind is None or len(modes) != 1:
        print(__doc__)
        return 2
    store, mode = STORES[kind], modes[0]
    if mode == "--tests":
        write_tests(kind, json.loads(store.read_text()))
        return 0
    with tempfile.TemporaryDirectory() as t:
        folder = Path(t)
        old = None if mode == "--anew" else json.loads(store.read_text())
        if mode == "--check":
            return check(folder, kind, old)
        texts, cases = gather(folder, kind, old and old["certificates"])
        for case in cases:
            if case["kind"] == "chain":
                case["openssl"] = ask(folder, texts, case)
    doc = {
        "source": "Generated, throwaway keys. Not published by anyone.",
        "url": "crates/x509/testdata/make.py",
        "retrieved": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "license": "The license of this repository",
        "note": f"Made by `python3 crates/x509/testdata/make.py {kind}` with " + openssl("version").decode().split(" (")[0].strip()
        + (f". The chains rsa, pss, ec and ed come from these commands: {COMMANDS}. The Python files beside it write the others by hand."
           if kind == "made" else ". build.py and strict.py write them by hand, except for the p384 chain, which is as in issue.py.")
        + " The private keys were deleted. `openssl` is the answer of `openssl verify -x509_strict -purpose sslserver`, which"
        " isn't told the policy. A case of the kind `reading` is for `parse_certificate`, and one of the kind `root` for"
        " `parse_anchor`.",
        "certificates": texts,
        "cases": cases,
    }
    store.write_text(json.dumps(doc, indent=1) + "\n")
    write_tests(kind, doc)
    chains = [c for c in cases if c["kind"] == "chain"]
    for c in chains:
        same = (c["openssl"] == "OK") == (c["expect"] == "OK")
        print(f"{'   ' if same else '***'} {c['id']}: expect {c['expect']}, openssl {c['openssl']}")
    print(f"{len(texts)} certificates, {len(chains)} chains, {len(cases) - len(chains)} readings")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
