"""Run the suite: `python3 -m suite [--area GW-CHAT] [--case GW-CHAT-001] [--out file]`.

Every registered case gets exactly one verdict: passed, failed or errored. A case that is
skipped, missing, or that never reports counts as errored. Exit status is 0 only when at least
one case ran and every selected case passed.
"""

import argparse
import json
import pathlib
import sys
import time
import traceback
import unittest

from . import registry, wire, world

VERDICTS = ("passed", "failed", "errored")


class Recorder(unittest.TestResult):
    def __init__(self, verbose):
        super().__init__()
        self.verdicts = {}
        self.verbose = verbose
        self._begun = 0.0

    def startTest(self, test):
        super().startTest(test)
        self._begun = time.monotonic()

    def _set(self, test, verdict, message=""):
        case_id = getattr(getattr(test, getattr(test, "_testMethodName", ""), None), "case_id", None)
        if case_id is None:  # a class or module fixture failed; the suite has none, so report it
            print(f"unregistered test failed: {test}: {message}", file=sys.stderr)
            return
        spent = round((time.monotonic() - self._begun) * 1000)
        if case_id in self.verdicts and self.verdicts[case_id]["status"] != "passed":
            return  # keep the first problem
        self.verdicts[case_id] = {"status": verdict, "message": wire.redact(message)[:1200], "ms": spent}
        if self.verbose or verdict != "passed":
            line = message.strip().splitlines()[-1] if message.strip() else ""
            print(f"  {verdict:8} {case_id}  {wire.redact(line)[:300]}", flush=True)

    @staticmethod
    def _text(err):
        return "".join(traceback.format_exception_only(err[0], err[1]))

    def addSuccess(self, test):
        self._set(test, "passed")

    def addFailure(self, test, err):
        self._set(test, "failed", self._text(err))

    def addError(self, test, err):
        self._set(test, "errored", self._text(err))

    def addSkip(self, test, reason):
        self._set(test, "errored", f"skipped is not allowed: {reason}")

    def addExpectedFailure(self, test, err):
        self._set(test, "errored", "expectedFailure is not allowed")

    def addUnexpectedSuccess(self, test):
        self._set(test, "errored", "expectedFailure is not allowed")

    def addSubTest(self, test, subtest, err):
        if err is not None:
            self._set(test, "failed", self._text(err))


def selected(cases, areas, ids):
    unknown = (set(areas) - {a[0] for a in registry.AREAS}) | (set(ids) - {c.id for c in cases})
    if unknown:
        raise SystemExit(f"unknown area or case: {', '.join(sorted(unknown))}")
    return [c for c in cases if (not areas and not ids) or c.area in areas or c.id in ids]


def run(cases, verbose=False):
    """{case id: verdict} for every case given, whatever happened to its test."""
    result = Recorder(verbose)
    loader = unittest.TestLoader()
    suite = unittest.TestSuite(loader.loadTestsFromName(c.test) for c in cases)
    suite.run(result)
    missing = {"status": "errored", "message": "the case did not report a verdict", "ms": 0}
    return {c.id: result.verdicts.get(c.id, missing) for c in cases}


def scorecard(cases, verdicts, config):
    rows = []
    for code, _, title in registry.AREAS:
        mine = [verdicts[c.id]["status"] for c in cases if c.area == code]
        if mine:
            rows.append({"area": code, "title": title, **{v: mine.count(v) for v in VERDICTS}, "total": len(mine)})
    totals = {v: sum(r[v] for r in rows) for v in (*VERDICTS, "total")}
    return {
        "schema": 1,
        "target": f"http://{config.address[0]}:{config.address[1]}",
        "run_id": config.run_id,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "ok": totals["total"] > 0 and totals["passed"] == totals["total"],
        "totals": totals,
        "areas": rows,
        "cases": [
            {"id": c.id, "area": c.area, "provisional": bool(c.provisional), **verdicts[c.id]} for c in cases
        ],
    }


def table(card):
    lines = [f"{'area':10} {'title':30} {'pass':>5} {'fail':>5} {'error':>5} {'total':>5}"]
    for r in [*card["areas"], {"area": "all", "title": "", **card["totals"]}]:
        lines.append(
            f"{r['area']:10} {r['title']:30} {r['passed']:5} {r['failed']:5} {r['errored']:5} {r['total']:5}"
        )
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(prog="suite", description=__doc__)
    p.add_argument("--area", action="append", default=[], help="run one area; repeat for more")
    p.add_argument("--case", action="append", default=[], help="run one case id; repeat for more")
    p.add_argument("--list", action="store_true", help="print the case ids and stop")
    p.add_argument("--out", help="write the scorecard JSON here")
    p.add_argument("-v", "--verbose", action="store_true", help="print passing cases too")
    a = p.parse_args(argv)
    cases = selected(registry.load(), a.area, a.case)
    if a.list:
        for c in cases:
            print(f"{c.id}  {c.asserts}")
        return 0
    config = world.current().config
    print(f"target {config.address[0]}:{config.address[1]}  run {config.run_id}  cases {len(cases)}", flush=True)
    card = scorecard(cases, run(cases, a.verbose), config)
    print("\n" + table(card))
    if a.out:
        out = pathlib.Path(a.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(card, indent=2) + "\n")
        print(f"\nscorecard {out}")
    return 0 if card["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
