"""Exercise the generated plugin as a consumer, including the local inventory check."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins/flech-beta"
SKILLS = PLUGIN / "skills"
CHECKER = SKILLS / "flech-reconcile/scripts/check_coverage.py"
WORKFLOWS = set("""
reconcile audit-workspace resolve-drift review-decisions resolve-questions
capture-learning verify-delivery triage-bug discover shape design impact-analysis
plan break-down build-unit review-unit resume domain-language
""".split())


class PackageTests(unittest.TestCase):
    def test_skill_discovery(self):
        codex = json.loads((PLUGIN / ".codex-plugin/plugin.json").read_text())
        self.assertEqual((PLUGIN / codex["skills"]).resolve(), SKILLS)
        expected = {"start", "working-in-flech"} | {"flech-" + name for name in WORKFLOWS}
        skills = list(SKILLS.glob("*/SKILL.md"))
        self.assertEqual({s.parent.name for s in skills}, expected)
        for path in skills:
            with self.subTest(path=path):
                header, body = path.read_text().split("\n---\n", 1)
                fields = dict(line.split(": ", 1) for line in header.splitlines()[1:])
                self.assertEqual(fields["name"], path.parent.name)
                self.assertTrue(fields["description"].strip())
                for target in re.findall(r"\]\(([^)]+)\)", body):
                    if "://" not in target:
                        self.assertTrue((path.parent / target).is_file(), target)


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.fresh = dict(workspace="w", scope="all owners", baseline="a" * 40,
                          inventory=["intent:i", "unit:u:v1", "unit:u:v2", "question:q"],
                          gaps=[])
        self.old = dict(self.fresh, status=dict.fromkeys(self.fresh["inventory"], "checked"))
        self.old["status"]["question:q"] = "resolved"

    def check(self, code):
        with tempfile.TemporaryDirectory() as folder:
            files = [Path(folder) / name for name in ("checkpoint", "fresh")]
            for path, value in zip(files, (self.old, self.fresh)):
                path.write_text(json.dumps(value))
            before = [p.read_bytes() for p in files]
            result = subprocess.run([sys.executable, "-I", str(CHECKER), *files],
                                    cwd=folder, text=True, capture_output=True, timeout=10)
            self.assertEqual(result.returncode, code, result.stderr + result.stdout)
            self.assertEqual(before, [p.read_bytes() for p in files])
            return json.loads(result.stderr if code == 2 else result.stdout)

    def test_same_records_in_different_order(self):
        self.fresh["inventory"] = list(reversed(self.fresh["inventory"]))
        self.assertFalse(any(self.check(0).values()))

    def test_pending_and_unread_with_repeated_gap(self):
        self.old["status"]["question:q"] = "pending"
        del self.old["status"]["unit:u:v2"]
        self.fresh["gaps"] = self.old["gaps"] = ["unread draft"]
        result = self.check(1)
        self.assertEqual(result["unfinished"], ["question:q", "unit:u:v2"])
        self.assertEqual(result["gaps"], ["unread draft"])

    def test_equal_counts_cannot_hide_version_change(self):
        self.fresh["inventory"] = ["intent:i", "unit:u:v1", "unit:u:v3", "question:q"]
        result = self.check(1)
        self.assertEqual(result["missing"], ["unit:u:v2"])
        self.assertEqual(result["added"], ["unit:u:v3"])

    def test_unknown_scope_or_changed_commit(self):
        for key in ("baseline", "workspace", "scope"):
            with self.subTest(key=key):
                self.fresh[key] = "b" * 40
                self.assertIn(key, self.check(2)["error"])
                self.fresh[key] = self.old[key]

    def test_empty_scans(self):
        self.fresh["inventory"] = self.old["inventory"] = []
        self.old["status"] = {}
        self.assertTrue(self.check(1)["gaps"])

    def test_lost_version_on_both_sides(self):
        self.fresh["inventory"] = self.old["inventory"] = ["unit:u"]
        self.old["status"] = {"unit:u": "checked"}
        self.assertIn("version", self.check(2)["error"])

    def test_duplicate_inventory(self):
        self.fresh["inventory"] = ["intent:i", "intent:i"]
        self.assertIn("duplicate", self.check(2)["error"])

    def test_unrecognised_status(self):
        self.old["status"]["question:q"] = "submitted"
        self.assertIn("status", self.check(2)["error"])

    def test_missing_paths(self):
        result = subprocess.run([sys.executable, "-I", str(CHECKER)], capture_output=True)
        self.assertEqual(result.returncode, 2)


if __name__ == "__main__":
    unittest.main()
