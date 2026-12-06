from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import task_lease  # noqa: E402


def git(directory: Path, *argv: str) -> None:
    subprocess.run(["git", "-C", str(directory), *argv], check=True, stdout=subprocess.PIPE)


class TaskLeaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)
        git(self.project, "init", "-q")
        git(self.project, "config", "user.email", "test@example.invalid")
        git(self.project, "config", "user.name", "Tests")
        (self.project / "README.md").write_text("# test\n", encoding="utf-8")
        git(self.project, "add", "README.md")
        git(self.project, "commit", "-qm", "initial")

    def test_acquire_status_and_release(self) -> None:
        lease = task_lease.acquire(self.project, "issue-1", "Codex", 60)
        self.assertEqual(lease["agent"], "Codex")
        self.assertEqual(lease["task"], "issue-1")
        self.assertFalse(lease["expired"])
        self.assertTrue(Path(lease["path"]).is_file())
        current = task_lease.status(self.project, "issue-1")
        self.assertEqual(current["status"], "active")
        self.assertEqual(current["lease"]["branch"], "master" if "master" in git_output(self.project) else "main")
        released = task_lease.release(self.project, "issue-1", "Codex")
        self.assertEqual(released["status"], "released")
        self.assertEqual(task_lease.status(self.project, "issue-1")["status"], "no-lease")

    def test_other_agent_cannot_steal_active_lease(self) -> None:
        task_lease.acquire(self.project, "issue-1", "Codex", 60)
        with self.assertRaises(task_lease.LeaseError):
            task_lease.acquire(self.project, "issue-1", "Claude Code", 60)
        # Same owner can renew.
        renewed = task_lease.acquire(self.project, "issue-1", "Codex", 120)
        self.assertEqual(renewed["agent"], "Codex")

    def test_expired_lease_can_be_reclaimed(self) -> None:
        lease = task_lease.acquire(self.project, "issue-1", "Codex", 60)
        path = Path(lease["path"])
        data = json.loads(path.read_text(encoding="utf-8"))
        data["expires_at"] = "2000-01-01T00:00:00+00:00"
        path.write_text(json.dumps(data), encoding="utf-8")
        status = task_lease.status(self.project, "issue-1")
        self.assertEqual(status["status"], "expired")
        reclaimed = task_lease.acquire(self.project, "issue-1", "OpenCode", 30)
        self.assertEqual(reclaimed["agent"], "OpenCode")

    def test_list_leases(self) -> None:
        task_lease.acquire(self.project, "issue-1", "Codex", 60)
        task_lease.acquire(self.project, "issue-2", "OpenCode", 60)
        result = task_lease.list_leases(self.project)
        self.assertEqual({item["task"] for item in result["leases"]}, {"issue-1", "issue-2"})

    def test_lease_dir_override(self) -> None:
        lease = task_lease.acquire(self.project, "issue-1", "Codex", 60, lease_dir="coordination")
        self.assertIn("coordination", lease["path"])
        self.assertEqual(task_lease.status(self.project, "issue-1", lease_dir="coordination")["status"], "active")

    def test_invalid_task_id_rejected(self) -> None:
        with self.assertRaises(task_lease.LeaseError):
            task_lease.acquire(self.project, "../bad", "Codex", 60)


def git_output(directory: Path) -> str:
    return subprocess.run(
        ["git", "-C", str(directory), "branch", "--show-current"],
        check=True, capture_output=True, text=True
    ).stdout


if __name__ == "__main__":
    unittest.main()
