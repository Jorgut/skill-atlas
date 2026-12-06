from __future__ import annotations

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


class CrossWorktreeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.main = self.root / "main"
        self.main.mkdir()
        git(self.main, "init", "-q", "-b", "main")
        git(self.main, "config", "user.email", "test@example.invalid")
        git(self.main, "config", "user.name", "Tests")
        (self.main / "file.txt").write_text("one\n")
        git(self.main, "add", "-A")
        git(self.main, "commit", "-qm", "initial")
        self.linked = self.root / "linked"
        git(self.main, "worktree", "add", "-q", "-b", "side", str(self.linked))

    def checkpoint(self, project: Path, task: str, **overrides) -> dict:
        return agent_handoff.write_checkpoint(options(project, task, **overrides))

    def resume(self, project: Path, task: str) -> dict:
        return agent_handoff.inspect_checkpoint(options(project, task))

    def test_resume_finds_a_record_in_a_sibling_worktree(self):
        self.checkpoint(self.main, "shared")
        result = self.resume(self.linked, "shared")
        self.assertEqual(result["status"], "checkpoint-consistent")
        self.assertEqual(result["resolved_from"], str(self.main.resolve()))
        self.assertEqual(result["receiver"]["worktree"], str(self.linked.resolve()))
        self.assertIn(result["receiver"]["relation"], {"identical", "same-commit"})

    def test_local_record_is_preferred_over_a_sibling(self):
        self.checkpoint(self.main, "shared", summary="from main")
        self.checkpoint(self.linked, "shared", summary="from linked")
        result = self.resume(self.linked, "shared")
        self.assertNotIn("resolved_from", result)
        self.assertEqual(result["checkpoint"]["summary"], "from linked")

    def test_origin_drift_is_detected_from_a_sibling(self):
        self.checkpoint(self.main, "shared")
        (self.main / "file.txt").write_text("two\n")
        result = self.resume(self.linked, "shared")
        self.assertEqual(result["status"], "review-required")
        self.assertIn("snapshot", result["changed_fields"])
        self.assertEqual(result["resolved_from"], str(self.main.resolve()))

    def test_stale_test_evidence_is_reported_from_a_sibling(self):
        self.checkpoint(self.main, "shared", test_command="pytest", test_result="passed",
                        test_exit_code=0)
        (self.main / "file.txt").write_text("two\n")
        result = self.resume(self.linked, "shared")
        self.assertEqual(result["test_evidence"]["status"], "stale")
        self.assertEqual(result["receiver"]["relation"], "identical")

    def test_receiver_on_a_different_commit_is_labelled(self):
        self.checkpoint(self.main, "shared")
        (self.linked / "extra.txt").write_text("side work\n")
        git(self.linked, "add", "-A")
        git(self.linked, "commit", "-qm", "side change")
        result = self.resume(self.linked, "shared")
        self.assertEqual(result["receiver"]["relation"], "different-branch")

    def test_other_repositories_are_not_searched(self):
        other = self.root / "other"
        other.mkdir()
        git(other, "init", "-q", "-b", "main")
        git(other, "config", "user.email", "test@example.invalid")
        git(other, "config", "user.name", "Tests")
        (other / "x.txt").write_text("x\n")
        git(other, "add", "-A")
        git(other, "commit", "-qm", "initial")
        self.checkpoint(self.main, "shared")
        result = self.resume(other, "shared")
        self.assertEqual(result["status"], "no-checkpoint")
        self.assertEqual(result["searched_worktrees"], [str(other.resolve())])

    def test_missing_record_lists_searched_worktrees(self):
        result = self.resume(self.linked, "absent")
        self.assertEqual(result["status"], "no-checkpoint")
        paths = result["searched_worktrees"]
        self.assertIn(str(self.main.resolve()), paths)
        self.assertIn(str(self.linked.resolve()), paths)


if __name__ == "__main__":
    unittest.main()
