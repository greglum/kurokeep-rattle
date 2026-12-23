#!/usr/bin/env python3
"""Run the published vectors under vectors/ against the compiled crates. See README.md."""

from __future__ import annotations

import argparse
import collections
import os
import subprocess
import sys
from pathlib import Path

from cases import FILES, load_cases
from core import Case, Check

ROOT = Path(__file__).resolve().parents[2]
IN_CONTAINER_ROOT = f"/work/{ROOT.name}"
BINARY = "bazel-bin/crates/vecrun/vecrun"
TIMEOUT = 1800


def docker_env() -> dict[str, str]:
    return dict(os.environ)


def build(container: str) -> None:
    command = f"cd {IN_CONTAINER_ROOT} && bazel build //crates/vecrun:all"
    done = subprocess.run(
        ["docker", "exec", container, "bash", "-c", command], env=docker_env()
    )
    if done.returncode != 0:
        sys.exit(f"build failed with exit status {done.returncode}")


def ask(container: str, requests: list[str]) -> tuple[list[str | None], list[str]]:
    """One answer per request, in order. `None` marks a request that stopped the binary; a new
    process then takes the requests after it."""
    answers: list[str | None] = []
    crashes: list[str] = []
    while len(answers) < len(requests):
        pending = requests[len(answers):]
        done = subprocess.run(
            ["docker", "exec", "-i", container, f"{IN_CONTAINER_ROOT}/{BINARY}"],
            input="".join(f"{request}\n" for request in pending).encode(),
            capture_output=True,
            env=docker_env(),
            timeout=TIMEOUT,
        )
        # A line with no newline was cut off, so it is not an answer.
        got = done.stdout.decode("ascii", "replace").split("\n")[:-1]
        if len(got) > len(pending):
            sys.exit("the binary wrote more answers than it got requests")
        answers.extend(got)
        if len(got) == len(pending):
            if done.returncode != 0:
                crashes.append(
                    f"exit status {done.returncode} after the last answer: "
                    f"{done.stderr.decode(errors='replace').strip()}"
                )
            break
        # Docker's own failures (125 to 127) are not crashes of a request.
        if done.returncode in (0, 125, 126, 127):
            sys.exit(
                f"cannot run the binary (exit status {done.returncode}): "
                f"{done.stderr.decode(errors='replace').strip()}"
            )
        crashes.append(
            f"exit status {done.returncode} on request {shorten(pending[len(got)])}: "
            f"{done.stderr.decode(errors='replace').strip()[:300]}"
        )
        answers.append(None)
    return answers, crashes


def shorten(text: str | None, limit: int = 400) -> str:
    if text is None:
        return "(no answer)"
    if len(text) <= limit:
        return text
    return f"{text[:limit]}... ({len(text)} characters)"


def run_cases(
    container: str, cases: list[Case]
) -> tuple[list[tuple[Case, list[str | None], list[tuple[Check, str | None]]]], list[str]]:
    """Run the cases side by side, one batch of requests per step. A case goes on to its next step
    only if every check of this one held. Returns each case with its answers and failed checks."""
    results = [(case, [], []) for case in cases]
    live = {}
    for index, case in enumerate(cases):
        steps = case.steps()
        live[index] = (steps, next(steps))
    crashes: list[str] = []
    while live:
        batch = [check.request for _, checks in live.values() for check in checks]
        answers, crashed = ask(container, batch)
        crashes.extend(crashed)
        remaining = iter(answers)
        for index, (steps, checks) in list(live.items()):
            got = [next(remaining) for _ in checks]
            _, seen, bad = results[index]
            seen.extend(got)
            bad.extend((check, a) for check, a in zip(checks, got) if not check.holds(a))
            if not bad:
                try:
                    live[index] = (steps, steps.send(got))
                    continue
                except StopIteration:
                    pass
            del live[index]
    return results, crashes


def run_file(container: str, name: str, verbose: bool) -> int:
    """Print the file's totals and failures. Returns the number of failures."""
    cases = load_cases(ROOT / "vectors", name)
    results, crashes = run_cases(container, [case for case in cases if case.skip is None])

    passed, failures, informational = 0, [], []
    for case, answers, bad in results:
        if case.informational:
            informational.append((case.id, answers))
        elif bad:
            failures.append((case.id, bad))
        else:
            passed += 1

    skipped = collections.Counter(case.skip for case in cases if case.skip is not None)
    total = passed + len(failures) + len(informational) + sum(skipped.values())
    if total != len(cases):
        sys.exit(f"{name}: counted {total} cases of {len(cases)}")

    extra = f", informational {len(informational)}" if informational else ""
    print(
        f"{name}: {len(cases)} cases, passed {passed}, failed {len(failures)}, "
        f"skipped {sum(skipped.values())}{extra}"
    )
    for reason, count in sorted(skipped.items()):
        print(f"  skipped {count}: {reason}")
    for case_id, answers_of_case in informational:
        print(f"  informational {case_id}: {[shorten(a, 80) for a in answers_of_case]}")
    for case_id, bad in failures:
        for check, answer in bad:
            print(f"  FAIL {case_id}")
            print(f"    request:  {shorten(check.request)}")
            print(f"    expected: {shorten(check.describe())}")
            print(f"    actual:   {shorten(answer)}")
    for crash in crashes:
        print(f"  CRASH {crash}")
    if verbose:
        notes = collections.Counter(case.note for case in cases if case.note)
        for note, count in sorted(notes.items()):
            print(f"  note, {count} cases: {note}")
    return len(failures) + len(crashes)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", help="vector files under vectors/ (default: all)")
    parser.add_argument("--container", default="rattle-dev", help="the toolchain container")
    parser.add_argument("--no-build", action="store_true", help="use the binary already built")
    parser.add_argument("--quiet", action="store_true", help="leave out the notes")
    options = parser.parse_args()

    unknown = [name for name in options.files if name not in FILES]
    if unknown:
        parser.error(f"no mapping for {', '.join(unknown)}")
    if not options.no_build:
        build(options.container)
    failed = sum(
        run_file(options.container, name, not options.quiet)
        for name in options.files or FILES
    )
    print(f"total failures: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
