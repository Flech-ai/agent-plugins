"""Check the packaged offline glossary helper against a temporary Git checkout."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import uuid

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "plugins/flech-beta/skills/flech-domain-language/scripts/glossary-review.py"


class ReviewTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.file = self.repo / "CONTEXT.md"
        self.base = b"| Term | Meaning |\r\n|---|---|\r\n| Credit | Entry |\r\n"
        self.file.write_bytes(self.base)
        self.workspace = str(uuid.uuid4())
        self.git("init", "-q")
        self.git("config", "core.autocrlf", "false")
        self.git("remote", "add", "origin", "git@example.test:company/product.git")
        self.git("add", "CONTEXT.md")
        self.git("-c", "user.name=Fixture", "-c", "user.email=test@example.test",
                 "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
        pin = json.loads(self.call().stdout)
        self.assertEqual(pin["repository"], "example.test/company/product")
        self.out = self.root / "candidate.md"
        self.review = self.root / "review.json"
        self.next = self.base.replace(b"Entry", b"Confirmed")
        self.data = dict(pin=pin, workspaceId=self.workspace, digest=pin["digest"],
                         rows=[dict(line=3, termId=str(uuid.uuid4()), revisionId=str(uuid.uuid4()))],
                         changes=[dict(line=3, before="| Credit | Entry |\r\n", after="| Credit | Confirmed |\r\n")],
                         candidate=self.next.decode(), candidateDigest=hashlib.sha256(self.next).hexdigest())

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.repo, check=True, capture_output=True)

    def call(self, *args, ok=True):
        result = subprocess.run([sys.executable, "-I", str(HELPER), self.workspace, *args],
                                cwd=self.repo, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result

    def verify(self, ok=False):
        self.review.write_text(json.dumps(self.data))
        return self.call("--review", str(self.review), "--candidate", str(self.out), ok=ok)

    def test_only_a_separate_file_and_no_overwrite(self):
        self.assertIn("+| Credit | Confirmed |", self.verify(True).stdout)
        self.assertEqual(self.out.read_bytes(), self.next)
        self.assertEqual(self.file.read_bytes(), self.base)
        self.verify()
        self.assertEqual(self.out.read_bytes(), self.next)

    def test_conflicting_workspace_and_missing_review(self):
        self.workspace = str(uuid.uuid4())
        self.verify()
        self.workspace = self.data["workspaceId"]
        self.data["rows"] = []
        self.verify()
        self.assertFalse(self.out.exists())

    def test_local_and_staged_changes(self):
        self.file.write_bytes(self.next)
        self.verify()
        self.git("add", "CONTEXT.md")
        self.file.write_bytes(self.base)
        self.verify()
        self.assertFalse(self.out.exists())

    def test_unverified_changes_and_credentials(self):
        self.data["candidate"] += "additional changes"
        self.verify()
        self.git("remote", "set-url", "origin", "https://person:sample@example.test/company/product")
        self.assertNotIn("sample", self.call(ok=False).stderr)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
