"""Writes vectors/x509/limbo-*.json from limbo.json of C2SP/x509-limbo, and vectors/x509/fields.json from
certificates.json. It needs the `cryptography` version that vectors/verify.py pins, for the verifier's verdicts.

    python3 tools/vectors/limbo_convert.py <limbo.json> <output folder>
    python3 tools/vectors/limbo_convert.py --fields <output folder>       only fields.json, without the download

The download is https://raw.githubusercontent.com/C2SP/x509-limbo/<COMMIT>/limbo.json. A case keeps the suite's
field names; a certificate or a CRL is written as the hex of its DER, and `expect` repeats `expected_result`.
The private keys of the download (`peer_certificate_key`) are not copied.

The cases of its `bettertls` part with nameConstraints in the leaf or an intermediate are left out, to keep the
files small: the crate refuses every such certificate. Only their numbers are kept, by expected result.
"""

from __future__ import annotations

import base64
import hashlib
import json
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "vectors"))

from verifiers.x509_suite import anchor_report, field_report, suite_verdict  # noqa: E402

COMMIT = "815c1fbd1e84768bfb7d4b830f358a3e234a0901"
SHA256 = "5251fb2c621b3d3e46fb2ed618ee4a93097751479eb2d234306d487d99fac540"
RETRIEVED = "2026-12-22"
FIELDS_READ = "2026-12-23"
# The suite's "now", for the cases without a validation_time.
NULL_TIME = "2026-12-22T00:00:00+00:00"
FILES = {
    "limbo-rfc5280.json": ("rfc5280", "rfc9881", "invalid"),
    "limbo-other.json": ("webpki", "pathlen", "pathological", "cve", "online"),
    "limbo-bettertls.json": ("bettertls",),
}
KEPT = ("validation_kind", "validation_time", "expected_peer_name", "expected_peer_names", "max_chain_depth",
        "key_usage", "extended_key_usage", "signature_algorithms", "features", "conflicts_with", "expected_result")
EXPECT = {"SUCCESS": "accept", "FAILURE": "refuse"}


def der(pem: str) -> bytes:
    lines = [line for line in pem.strip().splitlines() if not line.startswith("-----")]
    return base64.b64decode("".join(lines), validate=True)


def constrained(case: dict) -> bool:
    """Whether the leaf or an intermediate has nameConstraints."""
    from cryptography import x509

    for pem in [case["peer_certificate"], *case["untrusted_intermediates"]]:
        try:
            x509.load_der_x509_certificate(der(pem)).extensions.get_extension_for_class(x509.NameConstraints)
            return True
        except (ValueError, x509.ExtensionNotFound):
            pass
    return False


def convert(name: str, cases: list[dict]) -> dict:
    names: dict[bytes, str] = {}
    pool: dict[str, bytes] = {}

    def keep(pem: str) -> str:
        data = der(pem)
        if data not in names:
            names[data] = f"c{len(names) + 1}"
            pool[names[data]] = data
        return names[data]

    # expected result -> part of bettertls -> the numbers of its cases
    out, left = [], {"accept": {}, "refuse": {}}
    for case in cases:
        if name == "limbo-bettertls.json" and constrained(case):
            part, number = case["id"].removeprefix("bettertls::").split("::tc")
            left[EXPECT[case["expected_result"]]].setdefault(part, []).append(int(number))
            continue
        item = {"id": case["id"], "kind": "limbo", "why": case["description"]}
        item.update({key: case[key] for key in KEPT})
        item["peer_certificate"] = keep(case["peer_certificate"])
        item["untrusted_intermediates"] = [keep(p) for p in case["untrusted_intermediates"]]
        item["trusted_certs"] = [keep(p) for p in case["trusted_certs"]]
        item["crls"] = [der(p).hex() for p in case["crls"]]
        item["expect"] = EXPECT[case["expected_result"]]
        item["cryptography"] = suite_verdict(item, pool, NULL_TIME)
        out.append(item)
    doc = {
        "source": "C2SP/x509-limbo, limbo.json, the parts " + ", ".join(FILES[name]),
        "url": f"https://github.com/C2SP/x509-limbo/blob/{COMMIT}/limbo.json",
        "retrieved": RETRIEVED,
        "license": "Apache-2.0",
        "note": f"Converted by tools/vectors/limbo_convert.py from limbo.json at commit {COMMIT} "
        f"(SHA-256 {SHA256}). `cryptography` is the verdict of its path verifier, not of the suite.",
        "null_time": NULL_TIME,
        "certificates": {label: data.hex() for label, data in pool.items()},
        "cases": out,
    }
    if name == "limbo-bettertls.json":
        doc["left_out"] = {"reason": "nameConstraints in the leaf or an intermediate",
                           "id": "bettertls::<part>::tc<number>", **left}
    return doc


# Read by the crate, but not by `cryptography`: the point of the first is not on the curve, and the second has a
# TeletexString with a byte that isn't ASCII.
NO_FIELDS = {"m-p384-key", "f-teletex-text"}


def version(der: str) -> int:
    from cryptography import x509

    return {x509.Version.v1: 1, x509.Version.v3: 3}[x509.load_der_x509_certificate(bytes.fromhex(der)).version]


def fields() -> dict:
    """The fields of each certificate of certificates.json that is expected to be read, but those of
    NO_FIELDS. One that is an anchor, or is read as one, is also reported as an anchor."""
    source = json.loads((ROOT / "vectors/x509/certificates.json").read_text(encoding="utf-8"))
    pool = source["certificates"]
    wanted: set[str] = set()
    roots: set[str] = set()
    for case in source["cases"]:
        if case["expect"] != "OK":
            continue
        if case["kind"] == "chain":
            wanted.update([case["leaf"], *case["intermediates"]])
            roots.update(case["anchors"])
            wanted.update(label for label in case["anchors"] if version(pool[label]) == 3)
        else:
            (roots if case["kind"] == "root" else wanted).add(case["certificate"])
    cases = []
    for label in pool:
        der = bytes.fromhex(pool[label])
        if label in wanted - NO_FIELDS:
            cases.append({"id": label, "as": "certificate", "certificate": label, "expect": field_report(der)})
        if label in roots - NO_FIELDS:
            cases.append({"id": f"{label} as an anchor", "as": "anchor", "certificate": label, "expect": anchor_report(der)})
    return {
        "source": "The fields of the certificates of x509/certificates.json, as `cryptography` reads them",
        "url": "tools/vectors/limbo_convert.py",
        "retrieved": FIELDS_READ,
        "license": "The license of this repository",
        "note": "Only certificates that an accepting case uses, without the two that `cryptography` cannot load. "
        "`as` says which function reads it: `parse_certificate` or `parse_anchor`.",
        "cases": cases,
    }


def write(path: Path, doc: dict) -> None:
    path.write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{path.name}: {len(doc['cases'])} cases, {path.stat().st_size} bytes")


def main() -> None:
    if sys.argv[1] == "--fields":
        write(Path(sys.argv[2]) / "fields.json", fields())
        return
    download, out = Path(sys.argv[1]).read_bytes(), Path(sys.argv[2])
    found = hashlib.sha256(download).hexdigest()
    if found != SHA256:
        sys.exit(f"limbo.json has SHA-256 {found}, not {SHA256}")
    cases = json.loads(download)["testcases"]
    total = 0
    for name, parts in FILES.items():
        doc = convert(name, [c for c in cases if c["id"].split("::")[0] in parts])
        total += len(doc["cases"])
        if "left_out" in doc:
            total += sum(len(n) for result in ("accept", "refuse") for n in doc["left_out"][result].values())
        write(out / name, doc)
    if total != len(cases):
        sys.exit(f"{total} cases converted, of {len(cases)}")
    write(out / "fields.json", fields())


if __name__ == "__main__":
    main()
