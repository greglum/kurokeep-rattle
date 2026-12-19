"""The suite's own rules: ids, documents, file sizes, and that nothing passes against nothing."""

import contextlib
import io
import json
import os
import pathlib
import re
import socket
import tempfile
import unittest
from unittest import mock

from suite import __main__ as runner
from suite import catalog, registry, wire, world
from suite.areas import releases

ROOT = pathlib.Path(__file__).resolve().parent.parent


def closed_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Documents(unittest.TestCase):
    def test_documents_match_the_registry(self):
        self.assertEqual(sorted(catalog.stale()), [], "run python3 -m suite.catalog")

    def test_every_case_has_one_line(self):
        listed = re.findall(r"^- `([A-Z-]+-\d{3})` ", (ROOT / "CASES.md").read_text(), re.M)
        self.assertEqual(listed, [c.id for c in registry.load()])

    def test_every_test_method_is_registered(self):
        """A test without @case would never run, because the runner goes by the registry."""
        registry.load()
        known = {c.test for c in registry.CASES.values()}
        for path in (ROOT / "suite" / "areas").glob("*.py"):
            for owner, name in re.findall(r"^class (\w+)|^    def (test_\w+)", path.read_text(), re.M):
                if owner:
                    current = owner
                else:
                    self.assertIn(f"suite.areas.{path.stem}.{current}.{name}", known)

    def test_no_case_can_hide(self):
        for path in (ROOT / "suite").rglob("*.py"):
            if path.name != "__main__.py":
                found = re.search(r"skipTest|@unittest\.skip|expectedFailure|setUpClass|subTest", path.read_text())
                self.assertIsNone(found, path.name)

    def test_files_stay_small(self):
        for path in [*ROOT.rglob("*.py"), *ROOT.glob("*.md"), ROOT / "run.sh"]:
            self.assertLess(len(path.read_text().splitlines()), 500, path.name)


class Runner(unittest.TestCase):
    def test_nothing_passes_against_a_closed_port(self):
        port = closed_port()
        env = {"KEEP_URL": f"http://127.0.0.1:{port}"}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, env), mock.patch.object(world, "_world", None):
            out = pathlib.Path(tmp) / "scorecard.json"
            with contextlib.redirect_stdout(io.StringIO()):
                code = runner.main(["--out", str(out)])
            card = json.loads(out.read_text())
        self.assertEqual(code, 1)
        self.assertIs(card["ok"], False)
        self.assertEqual(card["totals"]["passed"], 0)
        self.assertEqual(card["totals"]["total"], len(registry.load()))
        self.assertEqual({c["status"] for c in card["cases"]} - {"failed", "errored"}, set())

    def test_a_skipped_case_is_an_error(self):
        case = registry.load()[0]
        module, owner, name = case.test.rsplit(".", 2)
        cls = getattr(__import__(module, fromlist=[owner]), owner)

        def skipping(self):
            self.skipTest("no")

        skipping.case_id = case.id
        with mock.patch.object(cls, name, skipping), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(runner.run([case])[case.id]["status"], "errored")

    def test_tokens_are_cut_from_output(self):
        token = "kkp_" + "Abcd1234" + "." + "x" * 32
        self.assertNotIn("x" * 8, wire.redact(f"got {token}"))


class Fixtures(unittest.TestCase):
    def test_release_archive_is_reproducible(self):
        one, two = (releases.archive("a1", "r1", releases.site("x"), {"schema": 2}) for _ in range(2))
        self.assertEqual(one, two)
        self.assertEqual(one[:2], b"\x1f\x8b")


if __name__ == "__main__":
    unittest.main()
