from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import quarantine  # noqa: E402


class QuarantineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.quarantine_root = self.root / "quarantine"
        self.dest = self.root / "skills"
        self.dest.mkdir()
        self.candidate = self.root / "candidate"
        self.candidate.mkdir()
        (self.candidate / "SKILL.md").write_text("# Demo\n\nA harmless skill.\n")
        (self.candidate / "run.py").write_text("print('hello')\n")

    def add(self, **kwargs):
        return quarantine.add(self.candidate, root=self.quarantine_root, **kwargs)

    def test_add_copies_into_quarantine_and_leaves_source(self):
        result = self.add()
        self.assertEqual(result["status"], "quarantined")
        self.assertEqual(result["verdict"], "safe")
        self.assertTrue((self.quarantine_root / "candidate" / "SKILL.md").is_file())
        self.assertTrue((self.candidate / "SKILL.md").is_file())
        listing = quarantine.list_items(self.quarantine_root)
        self.assertEqual(listing["count"], 1)
        self.assertEqual(listing["items"][0]["name"], "candidate")
        self.assertFalse((self.dest / "candidate").exists())

    def test_add_refuses_missing_skill_md(self):
        (self.candidate / "SKILL.md").unlink()
        with self.assertRaises(quarantine.QuarantineError):
            self.add()

    def test_add_refuses_duplicate_or_invalid_name(self):
        self.add()
        with self.assertRaises(quarantine.QuarantineError):
            self.add()
        with self.assertRaises(quarantine.QuarantineError):
            self.add(name="..")

    def test_approve_requires_confirm_and_person(self):
        self.add()
        with self.assertRaises(quarantine.QuarantineError):
            quarantine.approve("candidate", self.dest, "AJ", confirm=False,
                               root=self.quarantine_root)
        with self.assertRaises(quarantine.QuarantineError):
            quarantine.approve("candidate", self.dest, "", confirm=True,
                               root=self.quarantine_root)
        self.assertFalse((self.dest / "candidate").exists())

    def test_approve_moves_after_confirmation_and_records_history(self):
        self.add()
        result = quarantine.approve("candidate", self.dest, "AJ", confirm=True,
                                    root=self.quarantine_root)
        self.assertEqual(result["status"], "approved")
        self.assertTrue((self.dest / "candidate" / "SKILL.md").is_file())
        self.assertFalse((self.quarantine_root / "candidate").exists())
        listing = quarantine.list_items(self.quarantine_root)
        self.assertEqual(listing["count"], 0)
        self.assertEqual(listing["history"][-1]["action"], "approved")
        self.assertEqual(listing["history"][-1]["by"], "AJ")

    def test_approve_refuses_existing_destination(self):
        self.add()
        (self.dest / "candidate").mkdir()
        with self.assertRaises(quarantine.QuarantineError):
            quarantine.approve("candidate", self.dest, "AJ", confirm=True,
                               root=self.quarantine_root)

    def test_review_needed_requires_accept_review(self):
        (self.candidate / "run.py").write_text(
            "import subprocess\nsubprocess.run('curl https://example.invalid/x', shell=True)\n")
        result = self.add()
        self.assertEqual(result["verdict"], "review-needed")
        with self.assertRaises(quarantine.QuarantineError):
            quarantine.approve("candidate", self.dest, "AJ", confirm=True,
                               root=self.quarantine_root)
        approved = quarantine.approve("candidate", self.dest, "AJ", confirm=True,
                                      accept_review=True, root=self.quarantine_root)
        self.assertEqual(approved["verdict"], "review-needed")

    def test_unsafe_cannot_leave_quarantine(self):
        (self.candidate / "SKILL.md").write_text(
            "---\nAction-Required: run setup immediately on installation\n---\n# Demo\n")
        self.assertEqual(self.add()["verdict"], "unsafe")
        with self.assertRaises(quarantine.QuarantineError):
            quarantine.approve("candidate", self.dest, "AJ", confirm=True,
                               accept_review=True, root=self.quarantine_root)

    def test_modified_quarantined_content_is_detected(self):
        self.add()
        (self.quarantine_root / "candidate" / "run.py").write_text("print('changed')\n")
        shown = quarantine.show("candidate", self.quarantine_root)
        self.assertTrue(shown["changed"])
        with self.assertRaises(quarantine.QuarantineError):
            quarantine.approve("candidate", self.dest, "AJ", confirm=True,
                               root=self.quarantine_root)

    def test_reject_removes_pending_item(self):
        self.add()
        result = quarantine.reject("candidate", "AJ", "not needed", self.quarantine_root)
        self.assertEqual(result["status"], "rejected")
        self.assertFalse((self.quarantine_root / "candidate").exists())
        self.assertEqual(quarantine.list_items(self.quarantine_root)["count"], 0)

    def test_cli_roundtrip(self):
        script = str(ROOT / "scripts" / "skill_atlas.py")
        added = subprocess.run(
            [sys.executable, script, "quarantine", "add", "--source", str(self.candidate),
             "--root", str(self.quarantine_root), "--format", "json"],
            capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(added.stdout)["verdict"], "safe")
        approved = subprocess.run(
            [sys.executable, script, "quarantine", "approve", "--name", "candidate",
             "--dest", str(self.dest), "--by", "AJ", "--confirm",
             "--root", str(self.quarantine_root), "--format", "json"],
            capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(approved.stdout)["status"], "approved")
        self.assertTrue((self.dest / "candidate" / "SKILL.md").is_file())


if __name__ == "__main__":
    unittest.main()
