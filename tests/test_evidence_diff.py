from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import agent_handoff  # noqa: E402


def git(directory: Path, *argv: str) -> str:
    result = subprocess.run(["git", "-C", str(directory), *argv],
                            check=True, capture_output=True, text=True)
    return result.stdout.strip()


def options(project: Path, task: str, **overrides):
    params = dict(project=str(project), task=task, command="checkpoint",
                  agent="Codex", summary="baseline", completed=[], remaining=[],
                  next_action="continue", test_command=None, test_result="not-run",
                  test_exit_code=None, test_passed=None, test_failed=None,
                  test_skipped=None, test_duration=None, test_executed_at=None)
    params.update(overrides)
    return type("Options", (), params)()


class EvidenceDiffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir()
        git(self.project, "init", "-q", "-b", "main")
        git(self.project, "config", "user.email", "test@example.invalid")
        git(self.project, "config", "user.name", "Tests")
        (self.project / "a.py").write_text("one\n")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-qm", "initial")

    def checkpoint(self, task: str, **overrides) -> dict:
        return agent_handoff.write_checkpoint(options(self.project, task, **overrides))

    def diff(self, task: str) -> dict:
        return agent_handoff.evidence_diff(self.project, task)

    def test_identical_state_reports_no_differences(self):
        self.checkpoint("same")
        result = self.diff("same")
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["same_snapshot"])
        self.assertFalse([item for item in result["fields"] if item["changed"]])
        self.assertEqual(result["summary"], ["No recorded evidence differs from the current workspace"])

    def test_tracked_change_names_the_field_and_the_file(self):
        self.checkpoint("tracked")
        (self.project / "a.py").write_text("two\n")
        result = self.diff("tracked")
        self.assertFalse(result["same_snapshot"])
        changed = {item["field"] for item in result["fields"] if item["changed"]}
        self.assertIn("content_digest", changed)
        self.assertIn("snapshot_id", changed)
        self.assertEqual(result["classes"]["tracked_unstaged"]["added"], ["a.py"])
        self.assertIn("tracked_unstaged: +1 -0 ~0", result["summary"])

    def test_staged_and_untracked_are_reported_separately(self):
        self.checkpoint("classes")
        (self.project / "a.py").write_text("two\n")
        git(self.project, "add", "a.py")
        (self.project / "new.txt").write_text("x\n")
        result = self.diff("classes")
        self.assertEqual(result["classes"]["tracked_staged"]["counts"]["added"], 1)
        self.assertEqual(result["classes"]["untracked"]["counts"]["added"], 1)

    def test_stale_test_evidence_is_reported(self):
        self.checkpoint("evidence", test_command="pytest", test_result="passed",
                        test_exit_code=0)
        (self.project / "a.py").write_text("two\n")
        result = self.diff("evidence")
        self.assertEqual(result["test_evidence"]["status"], "stale")
        self.assertTrue(any("stale" in line for line in result["summary"]))

    def test_no_checkpoint_is_explicit(self):
        result = self.diff("absent")
        self.assertEqual(result["status"], "no-checkpoint")
        self.assertEqual(result["searched_worktrees"], [str(self.project.resolve())])

    def test_v1_record_reports_unavailable_snapshot(self):
        git_state = agent_handoff.fingerprint(self.project)
        git_state["sync"] = agent_handoff.sync_status(self.project)
        legacy = {
            "schema_version": 1, "task": "legacy", "kind": "checkpoint",
            "recorded_at": "2026-12-03T00:00:00+00:00", "agent": "Codex",
            "summary": "old", "completed": [], "remaining": [], "next_action": "continue",
            "git": git_state,
            "tests": {"command": "pytest", "result": "passed", "evidence": "agent-reported"},
        }
        target = agent_handoff.state_path(self.project, "legacy")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(legacy), encoding="utf-8")
        result = self.diff("legacy")
        self.assertIsNone(result["same_snapshot"])
        self.assertEqual(result["schema_version"], 1)
        self.assertEqual(result["test_evidence"]["status"], "unbound")
        self.assertTrue(all(item["field"] in {
            "branch", "commit", "working_tree_changes", "working_tree_digest", "content_digest"}
            for item in result["fields"]))

    def test_diff_resolves_a_sibling_worktree(self):
        linked = Path(self.temp.name) / "linked"
        git(self.project, "worktree", "add", "-q", "-b", "side", str(linked))
        self.checkpoint("shared")
        result = agent_handoff.evidence_diff(linked, "shared")
        self.assertEqual(result["resolved_from"], str(self.project.resolve()))
        self.assertIn("receiver", result)
        self.assertTrue(result["same_snapshot"])

    def test_cli_returns_structured_json(self):
        self.checkpoint("cli")
        (self.project / "a.py").write_text("two\n")
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/skill_atlas.py"), "evidence", "diff",
             "--project", str(self.project), "--task", "cli", "--format", "json"],
            capture_output=True, text=True, check=True,
        )
        data = json.loads(result.stdout)
        self.assertEqual(data["status"], "ok")
        self.assertIn("fields", data)
        self.assertTrue(any(item["changed"] for item in data["fields"]))


if __name__ == "__main__":
    unittest.main()
