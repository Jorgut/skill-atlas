"""Characterization tests for v1 checkpoint handling of build artifacts.

These tests pin the *current* behaviour so the audit and the Omnitrix
discussion have reproducible evidence. Several expectations here are known
limitations and are expected to change in checkpoint schema v2:

- ignored files are invisible rather than classified;
- untracked files are identified by size and mtime, not content;
- test evidence is never invalidated when the workspace changes.

When v2 lands, update the ``v1_`` expectations instead of deleting the cases.
"""

from __future__ import annotations

import os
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


def checkpoint_options(project: Path, task: str, test_command: str | None = None,
                       test_result: str = "not-run"):
    return type("Options", (), {
        "project": str(project), "task": task, "command": "checkpoint",
        "agent": "Codex", "summary": "baseline", "completed": [], "remaining": [],
        "next_action": "continue", "test_command": test_command, "test_result": test_result,
    })()


class ArtifactBaselineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir()
        git(self.project, "init", "-q", "-b", "main")
        git(self.project, "config", "user.email", "test@example.invalid")
        git(self.project, "config", "user.name", "Tests")
        (self.project / "src").mkdir()
        (self.project / "src/app.py").write_text("print(1)\n")
        (self.project / ".gitignore").write_text("build/\n*.log\n")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-qm", "initial")
        (self.project / "build").mkdir()
        (self.project / "build/out.bin").write_text("v1")

    def checkpoint(self, task: str, **kwargs):
        return agent_handoff.write_checkpoint(
            checkpoint_options(self.project, task, **kwargs))

    def resume(self, task: str) -> dict:
        return agent_handoff.inspect_checkpoint(
            type("Options", (), {"project": str(self.project), "task": task})())

    def test_v1_ignored_build_artifact_change_is_invisible(self):
        self.checkpoint("ignored")
        (self.project / "build/out.bin").write_text("v2-changed")
        result = self.resume("ignored")
        self.assertEqual(result["status"], "checkpoint-consistent")
        self.assertEqual(result["changed_fields"], [])

    def test_v1_ignored_files_are_not_counted(self):
        (self.project / "build/other.bin").write_text("x")
        self.assertEqual(agent_handoff.fingerprint(self.project)["working_tree_changes"], 0)

    def test_v1_new_untracked_artifact_triggers_review(self):
        self.checkpoint("untracked")
        (self.project / "dist.bin").write_text("x")
        result = self.resume("untracked")
        self.assertEqual(result["status"], "review-required")
        self.assertIn("content_digest", result["changed_fields"])

    def test_v1_tracked_source_change_triggers_review(self):
        self.checkpoint("tracked")
        (self.project / "src/app.py").write_text("print(2)\n")
        result = self.resume("tracked")
        self.assertEqual(result["status"], "review-required")
        self.assertIn("content_digest", result["changed_fields"])

    def test_v1_staged_change_triggers_review(self):
        self.checkpoint("staged")
        (self.project / "src/app.py").write_text("print(3)\n")
        git(self.project, "add", "src/app.py")
        result = self.resume("staged")
        self.assertEqual(result["status"], "review-required")
        self.assertIn("working_tree_digest", result["changed_fields"])

    def test_v1_same_size_and_mtime_untracked_change_is_missed(self):
        artifact = self.project / "same.bin"
        artifact.write_text("AAAA")
        self.checkpoint("blindspot")
        before = artifact.lstat()
        artifact.write_text("BBBB")
        os.utime(artifact, ns=(before.st_atime_ns, before.st_mtime_ns))
        result = self.resume("blindspot")
        self.assertEqual(result["status"], "checkpoint-consistent")

    def test_v1_gitignore_negation_makes_an_artifact_visible(self):
        # A file-level negation works only when the directory itself is not
        # ignored at directory level, which is Git semantics, not Atlas policy.
        (self.project / ".gitignore").write_text("build/*\n!build/keep.bin\n*.log\n")
        git(self.project, "add", ".gitignore")
        git(self.project, "commit", "-qm", "negate")
        (self.project / "build/keep.bin").write_text("fixture")
        self.assertEqual(agent_handoff.fingerprint(self.project)["working_tree_changes"], 1)

    def test_v1_directory_ignore_cannot_be_negated_per_file(self):
        (self.project / ".gitignore").write_text("build/\n!build/keep.bin\n*.log\n")
        git(self.project, "add", ".gitignore")
        git(self.project, "commit", "-qm", "directory ignore")
        (self.project / "build/keep.bin").write_text("fixture")
        self.assertEqual(agent_handoff.fingerprint(self.project)["working_tree_changes"], 0)

    def test_v1_test_evidence_survives_a_source_change(self):
        self.checkpoint("evidence", test_command="pytest -q", test_result="passed")
        (self.project / "src/app.py").write_text("print(4)\n")
        result = self.resume("evidence")
        self.assertEqual(result["status"], "review-required")
        tests = result["checkpoint"]["tests"]
        self.assertEqual(tests["result"], "passed")
        self.assertEqual(tests["evidence"], "agent-reported")
        # No invalidation field exists in v1: the claim is unchanged.
        self.assertNotIn("valid", tests)
        self.assertNotIn("snapshot", tests)


if __name__ == "__main__":
    unittest.main()
