from __future__ import annotations

import json
import subprocess
from contextlib import redirect_stdout
from io import StringIO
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


class TestEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir()
        git(self.project, "init", "-q", "-b", "main")
        git(self.project, "config", "user.email", "test@example.invalid")
        git(self.project, "config", "user.name", "Tests")
        (self.project / "src.py").write_text("print(1)\n")
        (self.project / ".gitignore").write_text("build/\n")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-qm", "initial")
        (self.project / "build").mkdir()
        (self.project / "build/out.bin").write_text("ignored")

    def checkpoint(self, task: str, **overrides) -> dict:
        return agent_handoff.write_checkpoint(options(self.project, task, **overrides))

    def resume(self, task: str) -> dict:
        return agent_handoff.inspect_checkpoint(options(self.project, task))

    def test_passed_record_binds_snapshot_and_details(self):
        state = self.checkpoint("bound", test_command="pytest -q", test_result="passed",
                                test_exit_code=0, test_passed=12, test_failed=0,
                                test_skipped=1, test_duration=3.5)["checkpoint"]
        tests = state["tests"]
        self.assertEqual(tests["result"], "passed")
        self.assertEqual(tests["evidence"], "agent-reported")
        self.assertEqual(tests["status"], "bound")
        self.assertEqual(tests["snapshot_id"], state["snapshot"]["snapshot_id"])
        self.assertEqual(tests["exit_code"], 0)
        self.assertEqual(tests["counts"], {"passed": 12, "failed": 0, "skipped": 1})
        self.assertEqual(tests["duration_seconds"], 3.5)
        self.assertEqual(tests["executed_at_source"], "checkpoint-time")

    def test_reported_execution_time_is_kept(self):
        tests = self.checkpoint("reported", test_command="pytest",
                                test_result="failed",
                                test_executed_at="2026-12-06T10:00:00+05:00")["checkpoint"]["tests"]
        self.assertEqual(tests["executed_at"], "2026-12-06T10:00:00+05:00")
        self.assertEqual(tests["executed_at_source"], "reported")

    def test_resume_reports_valid_when_workspace_is_unchanged(self):
        self.checkpoint("valid", test_command="pytest", test_result="passed", test_exit_code=0)
        result = self.resume("valid")
        self.assertEqual(result["status"], "checkpoint-consistent")
        self.assertEqual(result["test_evidence"]["status"], "valid")

    def test_resume_reports_stale_after_a_source_change(self):
        self.checkpoint("stale", test_command="pytest", test_result="passed", test_exit_code=0)
        (self.project / "src.py").write_text("print(2)\n")
        result = self.resume("stale")
        self.assertEqual(result["status"], "review-required")
        self.assertEqual(result["test_evidence"]["status"], "stale")
        self.assertIn("test_evidence", result["changed_fields"])
        self.assertIn("tracked_unstaged", result["test_evidence"]["changes"])

    def test_ignored_build_artifact_does_not_stale_the_evidence(self):
        self.checkpoint("ignored", test_command="pytest", test_result="passed", test_exit_code=0)
        (self.project / "build/out.bin").write_text("changed after tests")
        result = self.resume("ignored")
        self.assertEqual(result["test_evidence"]["status"], "valid")
        self.assertEqual(result["status"], "checkpoint-consistent")

    def test_legacy_record_without_a_snapshot_is_unbound(self):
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
        result = self.resume("legacy")
        self.assertEqual(result["test_evidence"]["status"], "unbound")

    def test_passed_with_nonzero_exit_code_is_rejected(self):
        with self.assertRaises(agent_handoff.HandoffError):
            self.checkpoint("bad-exit", test_command="pytest", test_result="passed",
                            test_exit_code=1)

    def test_passed_with_failed_count_is_rejected(self):
        with self.assertRaises(agent_handoff.HandoffError):
            self.checkpoint("bad-count", test_command="pytest", test_result="passed",
                            test_exit_code=0, test_failed=2)

    def test_test_details_require_a_result(self):
        with self.assertRaises(agent_handoff.HandoffError):
            self.checkpoint("no-result", test_exit_code=0)

    def test_failed_result_with_counts_is_accepted(self):
        tests = self.checkpoint("failed", test_command="pytest", test_result="failed",
                                test_exit_code=1, test_failed=2, test_passed=10)["checkpoint"]["tests"]
        self.assertEqual(tests["status"], "bound")
        self.assertEqual(tests["counts"], {"passed": 10, "failed": 2, "skipped": 0})

    def test_executed_at_requires_a_timezone(self):
        with self.assertRaises(agent_handoff.HandoffError):
            self.checkpoint("naive", test_command="pytest", test_result="passed",
                            test_executed_at="2026-12-06T10:00:00")

    def test_stale_line_reports_removed_paths(self):
        (self.project / "scratch.txt").write_text("x\n")
        self.checkpoint("removed", test_command="pytest", test_result="passed", test_exit_code=0)
        (self.project / "scratch.txt").unlink()
        result = self.resume("removed")
        self.assertEqual(result["test_evidence"]["status"], "stale")
        output = StringIO()
        with redirect_stdout(output):
            agent_handoff.emit_markdown(result)
        self.assertIn("untracked +0 -1 ~0", output.getvalue())

    def test_no_test_result_keeps_old_shape(self):
        tests = self.checkpoint("none")["checkpoint"]["tests"]
        self.assertEqual(tests["result"], "not-run")
        self.assertEqual(tests["status"], "not-run")
        self.assertIsNone(tests["snapshot_id"])


if __name__ == "__main__":
    unittest.main()
