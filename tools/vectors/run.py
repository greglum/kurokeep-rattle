#!/usr/bin/env python3
"""Run the published vectors under vectors/ against the compiled crates. See README.md."""

from __future__ import annotations

import argparse
import collections
import dataclasses
import os
import subprocess
import sys
from pathlib import Path

from cases import FILES, HANDWRITTEN, load_cases
from cases_x509 import downloaded
from core import PROTOCOL_ERROR, Case, Check, Mismatch
from coverage import uncovered

ROOT = Path(__file__).resolve().parents[2]
IN_CONTAINER_ROOT = f"/work/{ROOT.name}"
BINARY = "bazel-bin/crates/vecrun/vecrun"
TIMEOUT = 1800


@dataclasses.dataclass
class Result:
    case: Case
    checks: list[Check] = dataclasses.field(default_factory=list)
    answers: list[str | None] = dataclasses.field(default_factory=list)
    bad: list[tuple[Check, str | None]] = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class Totals:
    cases: int = 0
    passed: int = 0
    failed: int = 0
    crashes: int = 0
    informational: int = 0
    known: list[tuple[str, str]] = dataclasses.field(default_factory=list)  # (finding, case id)
    skipped: collections.Counter = dataclasses.field(default_factory=collections.Counter)
    refusals: collections.Counter = dataclasses.field(default_factory=collections.Counter)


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


def judge(result: Result, check: Check, answer: str | None) -> None:
    result.checks.append(check)
    result.answers.append(answer)
    if result.case.informational:
        # A parser may accept or refuse these, but it has to understand the request and answer.
        failed = answer is None or answer.startswith(PROTOCOL_ERROR)
    else:
        failed = not check.holds(answer)
    if failed:
        result.bad.append((check, answer))


def run_cases(container: str, cases: list[Case]) -> tuple[list[Result], list[str]]:
    """Run the cases side by side, one batch of requests per step. A case goes on to its next step
    only if every check of this one held."""
    results = [Result(case) for case in cases]
    live = {}
    for index, case in enumerate(cases):
        steps = case.steps()
        live[index] = (steps, next(steps))
    crashes: list[str] = []
    while live:
        for index, (_, checks) in live.items():
            if not checks:
                sys.exit(f"{cases[index].id}: a step with no check, which would pass untested")
        batch = [check.request for _, checks in live.values() for check in checks]
        answers, crashed = ask(container, batch)
        crashes.extend(crashed)
        remaining = iter(answers)
        for index, (steps, checks) in list(live.items()):
            got = [next(remaining) for _ in checks]
            result = results[index]
            for check, answer in zip(checks, got, strict=True):
                judge(result, check, answer)
            if not result.bad:
                try:
                    live[index] = (steps, steps.send(got))
                    continue
                except StopIteration:
                    pass
                except Mismatch as m:
                    check = Check(f"(compared by the driver: {m.what})", m.expected)
                    result.bad.append((check, m.actual))
            del live[index]
    return results, crashes


def run_file(container: str, name: str, cases: list[Case], verbose: bool, totals: Totals) -> None:
    """Print the file's totals and failures, and add them to `totals`."""
    if not cases:
        sys.exit(f"{name}: no case")
    results, crashes = run_cases(container, [case for case in cases if case.skip is None])

    passed, failures, informational, known = 0, [], [], []
    refusals: collections.Counter = collections.Counter()
    for result in results:
        if result.bad:
            failures.append(result)
        elif result.case.informational:
            informational.append(result)
        elif result.case.known is not None:
            known.append(result)
        else:
            passed += 1
            refusals.update({c.refusal for c in result.checks if c.refusal is not None})
            refusals.update(a for c, a in zip(result.checks, result.answers) if c.how == "refused-any")

    skipped = collections.Counter(case.skip for case in cases if case.skip is not None)
    total = passed + len(failures) + len(informational) + len(known) + sum(skipped.values())
    if total != len(cases):
        sys.exit(f"{name}: counted {total} cases of {len(cases)}")

    extra = f", informational {len(informational)}" if informational else ""
    if known:
        extra += f", known disagreements {len(known)}"
    print(
        f"{name}: {len(cases)} cases, passed {passed}, failed {len(failures)}, "
        f"skipped {sum(skipped.values())}{extra}"
    )
    for reason, count in sorted(skipped.items()):
        print(f"  skipped {count}: {reason}")
    for label, count in sorted(refusals.items()):
        print(f"  expected refusal {count}: {label}")
    for result in known:
        print(f"  KNOWN {result.case.known} {result.case.id}: {shorten(result.answers[0], 80)}")
    for result in informational:
        answers = [shorten(a, 80) for a in result.answers]
        print(f"  informational {result.case.id}: {answers}")
    for result in failures[:20]:
        for check, answer in result.bad:
            print(f"  FAIL {result.case.id}")
            print(f"    request:  {shorten(check.request)}")
            print(f"    expected: {shorten(check.describe())}")
            print(f"    actual:   {shorten(answer)}")
    if len(failures) > 20:
        print(f"  ... and {len(failures) - 20} more failed cases")
    for crash in crashes[:20]:
        print(f"  CRASH {crash}")
    if verbose:
        notes = collections.Counter(case.note for case in cases if case.note)
        for note, count in sorted(notes.items()):
            print(f"  note, {count} cases: {note}")

    totals.cases += len(cases)
    totals.passed += passed
    totals.failed += len(failures)
    totals.crashes += len(crashes)
    totals.informational += len(informational)
    totals.known.extend((result.case.known, result.case.id) for result in known)
    totals.skipped.update(skipped)
    totals.refusals.update(refusals)


def report(totals: Totals) -> None:
    print(
        f"all files: {totals.cases} cases, passed {totals.passed}, failed {totals.failed}, "
        f"skipped {sum(totals.skipped.values())}, informational {totals.informational}, "
        f"known disagreements {len(totals.known)}"
    )
    for finding, count in sorted(collections.Counter(f for f, _ in totals.known).items()):
        print(f"  known disagreement {count}: {finding}")
    for reason, count in sorted(totals.skipped.items()):
        print(f"  skipped {count}: {reason}")
    print(f"  cases with an expected refusal, by reason (a case can have more than one):")
    for label, count in sorted(totals.refusals.items()):
        print(f"  expected refusal {count}: {label}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", help="vector files under vectors/ (default: all)")
    parser.add_argument("--container", default="rattle-dev", help="the toolchain container")
    parser.add_argument("--no-build", action="store_true", help="use the binary already built")
    parser.add_argument("--limbo", type=Path, help="limbo.json of x509-limbo: also run its cases that are not stored here")
    parser.add_argument("--quiet", action="store_true", help="leave out the notes")
    options = parser.parse_args()

    unknown = [name for name in options.files if name not in FILES]
    if unknown:
        parser.error(f"no mapping for {', '.join(unknown)}")
    if not options.no_build:
        build(options.container)

    missing = uncovered(lambda requests: ask(options.container, requests)[0])
    for problem in missing:
        print(f"UNCOVERED {problem}")

    names = list(options.files or FILES)
    if HANDWRITTEN not in names:
        names.append(HANDWRITTEN)
    totals = Totals()
    for name in names:
        run_file(options.container, name, load_cases(ROOT / "vectors", name), not options.quiet, totals)
    if options.limbo:
        run_file(options.container, options.limbo.name, list(downloaded(options.limbo)), not options.quiet, totals)
    report(totals)
    failed = totals.failed + totals.crashes + len(missing)
    print(f"total failures: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
