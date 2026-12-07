from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import agent_handoff  # noqa: E402
import handoff_context  # noqa: E402


def git(directory: Path, *argv: str) -> None:
    subprocess.run(["git", "-C", str(directory), *argv], check=True,
                   capture_output=True, text=True)


def checkpoint_options(project: Path, task: str):
    return type("Options", (), {
        "project": str(project), "task": task, "command": "checkpoint",
        "agent": "Codex", "summary": "baseline", "completed": [], "remaining": [],
        "next_action": "continue", "test_command": None, "test_result": "not-run",
    })()


class ContextBudgetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir()
        git(self.project, "init", "-q", "-b", "main")
        git(self.project, "config", "user.email", "test@example.invalid")
        git(self.project, "config", "user.name", "Tests")
        (self.project / "app.py").write_text("x" * 1000)
        git(self.project, "add", "-A")
        git(self.project, "commit", "-qm", "initial")

    def checkpoint_with_changes(self, task: str = "t1") -> None:
        (self.project / "app.py").write_text("y" * 1200)
        (self.project / "new.txt").write_text("z" * 50)
        agent_handoff.write_checkpoint(checkpoint_options(self.project, task))

    def test_budget_counts_pointers_and_rescan_cost(self):
        self.checkpoint_with_changes()
        result = handoff_context.budget(self.project, "t1")
        budget = result["budget"]
        self.assertEqual(budget["pointer_count"], 2)
        self.assertEqual(budget["referenced_bytes"], 1250)
        self.assertGreaterEqual(budget["full_rescan_bytes"], 1250)
        self.assertGreater(budget["artifact_bytes"], 0)
        self.assertEqual(budget["artifact_tokens_estimate"], budget["artifact_bytes"] // 4)
        self.assertEqual(budget["history_records"], 1)

    def test_report_combines_usage_and_evidence(self):
        self.checkpoint_with_changes()
        handoff_context.record(self.project, "t1", "OpenCode", "pre-verification",
                               "handoff", 1000, evidence="locally-observed")
        handoff_context.record(self.project, "t1", "OpenCode", "pre-verification",
                               "source-rescan", 500, evidence="locally-observed")
        result = handoff_context.report(self.project, "t1")
        metrics = result["metrics"]
        self.assertEqual(metrics["recorded_bytes"], 1500)
        self.assertEqual(metrics["handoff_bytes"], 1000)
        self.assertEqual(metrics["rescan_bytes"], 500)
        self.assertEqual(metrics["pointer_reads"], 0)
        self.assertEqual(metrics["compensation_reads"], 1)
        self.assertEqual(metrics["evidence_status"], "observed-only")
        self.assertEqual(metrics["unverified_records"], 0)
        self.assertIsNotNone(metrics["rescan_ratio"])

    def test_agent_reported_usage_is_labelled(self):
        self.checkpoint_with_changes()
        handoff_context.record(self.project, "t1", "OpenCode", "pre-verification", "handoff", 900)
        result = handoff_context.report(self.project, "t1")
        self.assertEqual(result["metrics"]["evidence_status"], "agent-reported-only")
        self.assertEqual(result["metrics"]["unverified_records"], 1)

    def test_mixed_evidence_is_labelled(self):
        self.checkpoint_with_changes()
        handoff_context.record(self.project, "t1", "OpenCode", "pre-verification",
                               "handoff", 900, evidence="locally-observed")
        handoff_context.record(self.project, "t1", "OpenCode", "pre-verification", "handoff", 900)
        self.assertEqual(handoff_context.report(self.project, "t1")["metrics"]["evidence_status"],
                         "mixed")

    def test_no_checkpoint_is_explicit(self):
        result = handoff_context.budget(self.project, "absent")
        self.assertEqual(result["status"], "no-checkpoint")

    def test_invalid_record_is_refused(self):
        self.checkpoint_with_changes()
        with self.assertRaises(handoff_context.ContextError):
            handoff_context.record(self.project, "t1", "OpenCode", "bogus", "handoff", 1)
        with self.assertRaises(handoff_context.ContextError):
            handoff_context.record(self.project, "t1", "OpenCode", "pre-verification", "bogus", 1)
        with self.assertRaises(handoff_context.ContextError):
            handoff_context.record(self.project, "t1", "OpenCode", "pre-verification",
                                   "handoff", -1)
        with self.assertRaises(handoff_context.ContextError):
            handoff_context.record(self.project, "t1", "OpenCode", "pre-verification",
                                   "handoff", 1, evidence="trusted")

    def test_record_cap(self):
        self.checkpoint_with_changes()
        with patch.object(handoff_context, "MAX_RECORDS", 2):
            handoff_context.record(self.project, "t1", "OpenCode", "pre-verification", "handoff", 1)
            handoff_context.record(self.project, "t1", "OpenCode", "pre-verification", "handoff", 1)
            with self.assertRaises(handoff_context.ContextError):
                handoff_context.record(self.project, "t1", "OpenCode", "pre-verification",
                                       "handoff", 1)

    def test_budget_resolves_a_sibling_worktree(self):
        linked = Path(self.temp.name) / "linked"
        git(self.project, "worktree", "add", "-q", "-b", "side", str(linked))
        self.checkpoint_with_changes()
        result = handoff_context.budget(linked, "t1")
        self.assertEqual(result["resolved_from"], str(self.project.resolve()))

    def test_cli_contract(self):
        self.checkpoint_with_changes()
        script = str(ROOT / "scripts" / "skill_atlas.py")
        budget = subprocess.run(
            [sys.executable, script, "context", "budget", "--project", str(self.project),
             "--task", "t1", "--format", "json"],
            capture_output=True, text=True, check=True)
        data = json.loads(budget.stdout)
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["budget"]["pointer_count"], 2)
        record = subprocess.run(
            [sys.executable, script, "context", "record", "--project", str(self.project),
             "--task", "t1", "--agent", "OpenCode", "--source", "handoff",
             "--bytes", "1200", "--format", "json"],
            capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(record.stdout)["status"], "recorded")


if __name__ == "__main__":
    unittest.main()
