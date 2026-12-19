"""CASES.md and the area table in README.md, built from the registry.

`python3 -m suite.catalog` rewrites both. `--check` only compares, and exits 1 when they differ.
"""

import pathlib
import re
import sys

from . import registry

ROOT = pathlib.Path(__file__).resolve().parent.parent
BEGIN = "<!-- areas: written by python3 -m suite.catalog -->"
END = "<!-- /areas -->"

HEAD = """# Conformance cases

One line per case: id, what it asserts, and the Kurokeep source file the expectation came from.
Source paths are relative to the root of the existing Kurokeep repository.
`python3 -m suite.catalog` writes this file from the `@case` lines; do not edit it by hand.

Every case that signs in also depends on two facts in `suite/session.py`. The sign-in routes share
10 calls per client and then one a second, which no setting changes, so the suite paces itself
(`crates/access/src/ratelimit.rs:20`). The fixture issuer redirects with 303, not 302
(`crates/fixtures/src/oidc.rs:263`).

**Provisional** cases carry an expectation that source did not settle. The note says why. Confirm
them against a running Kurokeep before treating a failure as a defect of the target.
"""


def cases_md(cases):
    out = [HEAD, f"{len(cases)} cases, {sum(bool(c.provisional) for c in cases)} provisional.\n"]
    for code, _, title in registry.AREAS:
        out.append(f"## {code}: {title}\n")
        for c in cases:
            if c.area == code:
                note = f" **Provisional:** {c.provisional}." if c.provisional else ""
                out.append(f"- `{c.id}` {c.asserts}. Source: `{c.source}`.{note}")
        out.append("")
    return "\n".join(out).rstrip() + "\n"


def area_table(cases):
    out = ["| Area | Covers | Cases | Provisional |", "| --- | --- | ---: | ---: |"]
    for code, _, title in registry.AREAS:
        mine = [c for c in cases if c.area == code]
        out.append(f"| `{code}` | {title} | {len(mine)} | {sum(bool(c.provisional) for c in mine)} |")
    out.append(f"| **All** | | **{len(cases)}** | **{sum(bool(c.provisional) for c in cases)}** |")
    return "\n".join(out)


def readme_md(text, cases):
    if text.count(BEGIN) != 1 or text.count(END) != 1:
        raise SystemExit("README.md must hold the area markers once each")
    return re.sub(
        re.escape(BEGIN) + ".*?" + re.escape(END),
        lambda _: f"{BEGIN}\n{area_table(cases)}\n{END}",
        text,
        flags=re.S,
    )


def stale():
    """{file name: text it should hold} for each generated file that differs."""
    cases = registry.load()
    readme = (ROOT / "README.md").read_text()
    want = {"CASES.md": cases_md(cases), "README.md": readme_md(readme, cases)}
    found = {name: (ROOT / name).read_text() if (ROOT / name).exists() else "" for name in want}
    return {name: text for name, text in want.items() if found[name] != text}


def main(argv):
    changed = stale()
    for name, text in changed.items():
        if "--check" in argv:
            print(f"{name} is out of date; run python3 -m suite.catalog", file=sys.stderr)
        else:
            (ROOT / name).write_text(text)
            print(f"wrote {name}")
    return 1 if changed and "--check" in argv else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
