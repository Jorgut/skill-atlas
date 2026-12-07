from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "examples" / "handoff-fixture"))
import agent_handoff  # noqa: E402
import build_fixtures  # noqa: E402


class FixtureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.target = Path(self.temp.name) / "fixtures"
        self.result = build_fixtures.build(self.target)

    def test_builds_five_scenarios(self):
        self.assertEqual(len(self.result["scenarios"]), 5)
        for path in self.result["scenarios"].values():
            self.assertTrue(Path(path).is_dir())
            self.assertTrue((Path(path) / "SCENARIO.txt").is_file())

    def test_success_fixture_is_consistent(self):
        project = self.target / "success-clean"
        result = agent_handoff.inspect_checkpoint(
            type("Options", (), {"project": str(project), "task": "task-1"})())
        self.assertEqual(result["status"], "checkpoint-consistent")
        self.assertEqual(result["test_evidence"]["status"], "valid")

    def test_mismatch_fixture_needs_review(self):
        project = self.target / "mismatch-after-edit"
        result = agent_handoff.inspect_checkpoint(
            type("Options", (), {"project": str(project), "task": "task-1"})())
        self.assertEqual(result["status"], "review-required")
        self.assertIn("snapshot", result["changed_fields"])

    def test_test_failure_fixture_is_not_a_pass(self):
        project = self.target / "test-failure"
        result = agent_handoff.inspect_checkpoint(
            type("Options", (), {"project": str(project), "task": "task-1"})())
        self.assertEqual(result["checkpoint"]["tests"]["result"], "failed")
        self.assertEqual(result["checkpoint"]["tests"]["exit_code"], 1)

    def test_insufficient_fixture_has_no_test_result(self):
        project = self.target / "insufficient-evidence"
        result = agent_handoff.inspect_checkpoint(
            type("Options", (), {"project": str(project), "task": "task-1"})())
        self.assertEqual(result["test_evidence"]["status"], "not-run")

    def test_unsupported_fixture_has_no_eligible_candidate(self):
        project = self.target / "unsupported-agent"
        data = json.loads((project / "ADVISE.json").read_text())
        self.assertEqual(data["status"], "no-eligible-candidates")
        self.assertTrue(data["exclusions"])

    def test_builder_cli(self):
        target = Path(self.temp.name) / "cli"
        completed = subprocess.run(
            [sys.executable, str(ROOT / "examples" / "handoff-fixture" / "build_fixtures.py"),
             "--target", str(target)],
            capture_output=True, text=True, check=True)
        self.assertEqual(len(json.loads(completed.stdout)["scenarios"]), 5)


if __name__ == "__main__":
    unittest.main()
