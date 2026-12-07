from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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
                  next_action="continue", test_command=None, test_result="not-run")
    params.update(overrides)
    return type("Options", (), params)()


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir()
        git(self.project, "init", "-q", "-b", "main")
        git(self.project, "config", "user.email", "test@example.invalid")
        git(self.project, "config", "user.name", "Tests")
        (self.project / "a.txt").write_text("one\n")
        (self.project / "b.txt").write_text("one\n")
        (self.project / ".gitignore").write_text("build/\n")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-qm", "initial")
        (self.project / "build").mkdir()
        (self.project / "build/out.bin").write_text("ignored")

    def checkpoint(self, task: str, **overrides) -> dict:
        return agent_handoff.write_checkpoint(options(self.project, task, **overrides))

    def resume(self, task: str) -> dict:
        return agent_handoff.inspect_checkpoint(options(self.project, task))

    def test_checkpoint_writes_schema_two_with_a_snapshot(self):
        state = self.checkpoint("schema")["checkpoint"]
        self.assertEqual(state["schema_version"], 2)
        snapshot = state["snapshot"]
        self.assertEqual(len(snapshot["snapshot_id"]), 64)
        self.assertEqual(snapshot["commit"], git(self.project, "rev-parse", "HEAD"))
        self.assertEqual(snapshot["head_tree"], git(self.project, "rev-parse", "HEAD^{tree}"))
        self.assertFalse(snapshot["linked_worktree"])
        self.assertEqual(snapshot["worktree"], str(self.project.resolve()))

    def test_classification_splits_staged_unstaged_and_untracked(self):
        self.checkpoint("classes")
        (self.project / "a.txt").write_text("two\n")
        git(self.project, "add", "a.txt")
        (self.project / "b.txt").write_text("two\n")
        (self.project / "new.txt").write_text("hello")
        result = self.resume("classes")
        counts = result["snapshot"]["changes"]["counts"]
        self.assertEqual(counts["staged"], 1)
        self.assertEqual(counts["unstaged"], 1)
        self.assertEqual(counts["untracked"], 1)
        diff = result["snapshot_diff"]["changes"]
        self.assertEqual(diff["tracked_staged"]["added"], ["a.txt"])
        self.assertEqual(diff["tracked_unstaged"]["added"], ["b.txt"])
        self.assertEqual(diff["untracked"]["added"], ["new.txt"])

    def test_ignored_files_stay_out_of_the_snapshot(self):
        self.checkpoint("ignored")
        (self.project / "build/out.bin").write_text("changed")
        result = self.resume("ignored")
        self.assertEqual(result["status"], "checkpoint-consistent")
        self.assertIn("ignored files (.gitignore)", result["checkpoint"]["snapshot"]["coverage"]["excludes"])

    def test_untracked_content_change_with_restored_mtime_is_detected(self):
        artifact = self.project / "same.bin"
        artifact.write_text("AAAA")
        self.checkpoint("mtime")
        before = artifact.lstat()
        artifact.write_text("BBBB")
        os.utime(artifact, ns=(before.st_atime_ns, before.st_mtime_ns))
        result = self.resume("mtime")
        self.assertEqual(result["status"], "review-required")
        self.assertIn("snapshot", result["changed_fields"])

    def test_untracked_symlink_is_hashed_by_target_text(self):
        target = self.project / "target.txt"
        target.write_text("secret")
        (self.project / "link").symlink_to("target.txt")
        snapshot = self.checkpoint("symlink")["checkpoint"]["snapshot"]
        entry = next(item for item in snapshot["changes"]["untracked"] if item["path"] == "link")
        self.assertEqual(entry["state"], "symlink-target")
        self.assertEqual(len(entry["sha256"]), 64)

    def test_oversized_untracked_file_is_listed_as_not_hashed(self):
        (self.project / "big.bin").write_text("0123456789")
        with patch.object(agent_handoff, "UNTRACKED_HASH_LIMIT", 4):
            snapshot = self.checkpoint("big")["checkpoint"]["snapshot"]
        entry = next(item for item in snapshot["changes"]["untracked"] if item["path"] == "big.bin")
        self.assertIsNone(entry["sha256"])
        self.assertEqual(entry["state"], "over-limit")
        self.assertIn("big.bin", snapshot["coverage"]["untracked_not_hashed"])

    def test_list_truncation_keeps_counts_complete(self):
        for name in ("one.txt", "two.txt", "three.txt"):
            (self.project / name).write_text(name)
        with patch.object(agent_handoff, "MAX_SNAPSHOT_LIST", 2):
            snapshot = self.checkpoint("truncate")["checkpoint"]["snapshot"]
        self.assertEqual(len(snapshot["changes"]["untracked"]), 2)
        self.assertEqual(snapshot["changes"]["counts"]["untracked"], 3)
        self.assertTrue(snapshot["changes"]["truncated"])

    def test_resume_accepts_a_v1_checkpoint(self):
        git_state = agent_handoff.fingerprint(self.project)
        git_state["sync"] = agent_handoff.sync_status(self.project)
        legacy = {
            "schema_version": 1, "task": "legacy", "kind": "checkpoint",
            "recorded_at": "2026-12-03T00:00:00+00:00", "agent": "Codex",
            "summary": "old", "completed": [], "remaining": [],
            "next_action": "continue", "git": git_state,
            "tests": {"command": None, "result": "not-run", "evidence": "not-run"},
        }
        target = agent_handoff.state_path(self.project, "legacy")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(legacy), encoding="utf-8")
        result = self.resume("legacy")
        self.assertEqual(result["status"], "checkpoint-consistent")
        self.assertNotIn("snapshot", result)

    def test_linked_worktree_identity_is_recorded(self):
        linked = Path(self.temp.name) / "linked"
        git(self.project, "worktree", "add", "-q", "-b", "side", str(linked))
        result = agent_handoff.write_checkpoint(options(linked, "linked"))
        snapshot = result["checkpoint"]["snapshot"]
        self.assertTrue(snapshot["linked_worktree"])
        self.assertEqual(snapshot["git_common_dir"], str((self.project / ".git").resolve()))
        # EBH-05: a sibling worktree resolves the record and verifies the origin.
        sibling = agent_handoff.inspect_checkpoint(options(self.project, "linked"))
        self.assertEqual(sibling["status"], "checkpoint-consistent")
        self.assertEqual(sibling["resolved_from"], str(linked.resolve()))


if __name__ == "__main__":
    unittest.main()
