from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import security_selfcheck  # noqa: E402


class AuditChangesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.skills = self.root / "skills"
        self.skills.mkdir()
        self.snapshot = self.root / "last-audit.json"

    def make_skill(self, name: str, body: str = "# Demo\n") -> Path:
        directory = self.skills / name
        directory.mkdir()
        (directory / "SKILL.md").write_text(body)
        return directory

    def test_no_baseline(self):
        self.make_skill("one")
        report = security_selfcheck.audit([str(self.skills)], snapshot_path=self.snapshot)
        self.assertEqual(report["changes"]["status"], "no-baseline")
        self.assertFalse(self.snapshot.exists())

    def test_baseline_then_new_changed_removed(self):
        self.make_skill("one")
        self.make_skill("two")
        security_selfcheck.audit([str(self.skills)], snapshot_path=self.snapshot,
                                 save_snapshot=True)
        self.assertTrue(self.snapshot.exists())
        self.make_skill("three")
        (self.skills / "one" / "SKILL.md").write_text("# changed\n")
        import shutil
        shutil.rmtree(self.skills / "two")
        report = security_selfcheck.audit([str(self.skills)], snapshot_path=self.snapshot)
        changes = report["changes"]
        self.assertEqual(changes["status"], "compared")
        self.assertEqual([item["name"] for item in changes["new"]], ["three"])
        self.assertEqual([item["name"] for item in changes["changed"]], ["one"])
        self.assertEqual([item["name"] for item in changes["removed"]], ["two"])
        self.assertEqual(changes["counts"], {"new": 1, "changed": 1, "removed": 1})

    def test_second_same_run_has_no_changes(self):
        self.make_skill("one")
        security_selfcheck.audit([str(self.skills)], snapshot_path=self.snapshot,
                                 save_snapshot=True)
        report = security_selfcheck.audit([str(self.skills)], snapshot_path=self.snapshot)
        self.assertEqual(report["changes"]["counts"], {"new": 0, "changed": 0, "removed": 0})

    def test_record_sources_also_saves_snapshot_and_renders_changes(self):
        self.make_skill("one")
        report = security_selfcheck.audit([str(self.skills)], snapshot_path=self.snapshot,
                                          record_sources=True)
        self.assertTrue(self.snapshot.exists())
        self.assertTrue(report["changes"].get("saved"))
        report2 = security_selfcheck.audit([str(self.skills)], snapshot_path=self.snapshot)
        text = security_selfcheck.render_changes(report2["changes"])
        self.assertIn("status: compared", text)

    def test_cli_changes_json(self):
        script = str(ROOT / "scripts" / "skill_atlas.py")
        subprocess.run(
            [sys.executable, script, "security", "audit", "--root", str(self.skills),
             "--snapshot", str(self.snapshot), "--save-snapshot", "--format", "json"],
            capture_output=True, text=True, check=True)
        self.make_skill("fresh")
        completed = subprocess.run(
            [sys.executable, script, "security", "audit", "--root", str(self.skills),
             "--snapshot", str(self.snapshot), "--changes", "--format", "json"],
            capture_output=True, text=True, check=True)
        data = json.loads(completed.stdout)
        self.assertEqual(data["status"], "compared")
        self.assertEqual([item["name"] for item in data["new"]], ["fresh"])


if __name__ == "__main__":
    unittest.main()
