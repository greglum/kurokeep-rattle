#!/usr/bin/env python3
"""Validate every `source` field (path:line) in spec/*.json against a Kurokeep checkout."""

from __future__ import annotations

import json
import pathlib
import re
import sys

SOURCE_RE = re.compile(r"^([^:\s]+):(\d+)(?:-(\d+))?$")
DEFAULT_KUROKEEP_ROOT = pathlib.Path("../kuro-keep")
SPEC_DIR = pathlib.Path(__file__).resolve().parent


def walk_sources(obj: object, location: str, out: list[tuple[str, str]]) -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            here = f"{location}.{key}" if location else key
            if key == "source":
                if isinstance(value, str):
                    out.append((here, value))
                elif isinstance(value, list):
                    for idx, item in enumerate(value):
                        if isinstance(item, str):
                            out.append((f"{here}[{idx}]", item))
                        else:
                            out.append((f"{here}[{idx}]", repr(item)))
                else:
                    out.append((here, repr(value)))
            else:
                walk_sources(value, here, out)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            walk_sources(item, f"{location}[{idx}]", out)


def main(argv: list[str]) -> int:
    root = pathlib.Path(argv[1]).resolve() if len(argv) > 1 else DEFAULT_KUROKEEP_ROOT
    if not root.is_dir():
        print(f"ERROR: kurokeep root not found: {root}", file=sys.stderr)
        return 2

    json_files = sorted(SPEC_DIR.glob("*.json"))
    if not json_files:
        print(f"ERROR: no JSON files found in {SPEC_DIR}", file=sys.stderr)
        return 2

    line_counts: dict[str, int] = {}
    checked = 0
    errors: list[str] = []

    for jf in json_files:
        data = json.loads(jf.read_text(encoding="utf-8"))
        refs: list[tuple[str, str]] = []
        walk_sources(data, "", refs)
        for where, ref in refs:
            checked += 1
            m = SOURCE_RE.match(ref)
            if not m:
                errors.append(f"{jf.name}:{where}: malformed source reference {ref!r}")
                continue
            rel_path, start_s, end_s = m.group(1), m.group(2), m.group(3)
            start = int(start_s)
            end = int(end_s) if end_s else start
            target = (root / rel_path).resolve()
            try:
                target.relative_to(root)
            except ValueError:
                errors.append(f"{jf.name}:{where}: path escapes root: {rel_path}")
                continue
            if not target.is_file():
                errors.append(f"{jf.name}:{where}: missing file: {rel_path}")
                continue
            if rel_path not in line_counts:
                with target.open("rb") as fh:
                    content = fh.read()
                count = content.count(b"\n")
                if content and not content.endswith(b"\n"):
                    count += 1
                line_counts[rel_path] = count
            total = line_counts[rel_path]
            if start < 1 or end < start or end > total:
                errors.append(
                    f"{jf.name}:{where}: line range {start}-{end} out of bounds for {rel_path} (1..{total})"
                )

    if errors:
        for err in errors:
            print(f"FAIL: {err}", file=sys.stderr)
        print(f"Checked {checked} source references across {len(json_files)} JSON files; {len(errors)} error(s).", file=sys.stderr)
        return 1

    print(f"OK: verified {checked} source references across {len(json_files)} JSON files ({len(line_counts)} distinct files) under {root}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
