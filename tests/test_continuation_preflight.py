import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import continuation_preflight as cp


def task(name, status="pending", evidence=()):
    return {"id": name, "status": status, "depends_on": [], "evidence_ids": list(evidence)}


def state(*tasks, **overrides):
    return {"schema_version": 1, "goal": "fixture", "authorized": True,
            "cancelled": False, "paused": False, "human_required": False,
            "iterations": 0, "max_iterations": 10, "no_progress": 0,
            "max_no_progress": 2, "tasks": list(tasks), **overrides}


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.root = patch.object(cp.agent_handoff, "repo_root", return_value=Path("/fixture"))
        self.check = patch.object(cp.agent_handoff, "inspect_checkpoint")
        self.lease = patch.object(cp.task_lease, "status", return_value={"status": "no-lease"})
        self.root_mock = self.root.start()
        self.check_mock = self.check.start()
        self.lease_mock = self.lease.start()
        self.addCleanup(self.root.stop)
        self.addCleanup(self.check.stop)
        self.addCleanup(self.lease.stop)

    def test_cancel_does_not_read_local_state(self):
        result = cp.preflight(".", "Codex", state(task("a"), cancelled=True))
        self.assertEqual(result["candidate"]["reason"], "cancelled")
        self.root_mock.assert_not_called()
        self.assertFalse(result["dispatch_authorized"])

    def test_ready_is_advisory(self):
        result = cp.preflight(".", "Codex", state(task("a")))
        self.assertEqual(result["status"], "candidate-only")
        self.assertFalse(result["dispatch_authorized"])

    def test_lease_conflict(self):
        self.lease_mock.return_value = {"status": "active", "lease": {"agent": "Other"}}
        result = cp.preflight(".", "Codex", state(task("a")))
        self.assertEqual(result["findings"][0]["reason"], "active-lease-other-agent")

    def test_same_name_is_not_authentication(self):
        self.lease_mock.return_value = {"status": "active", "lease": {"agent": "Codex"}}
        result = cp.preflight(".", "Codex", state(task("a")))
        self.assertEqual(result["findings"][0]["reason"], "active-lease-same-label-not-authenticated")

    def test_stale_checkpoint(self):
        self.check_mock.return_value = {"status": "review-required"}
        result = cp.preflight(".", "Codex", state(task("a", "verified", ["test"])))
        self.assertEqual(result["status"], "review-required")
        self.assertEqual(result["findings"][0]["reason"], "checkpoint-missing-or-changed")

    def test_cross_worktree(self):
        self.check_mock.return_value = {"status": "checkpoint-consistent", "receiver": {"relation": "same-commit"}}
        result = cp.preflight(".", "Codex", state(task("a", "verified", ["test"])))
        self.assertEqual(result["findings"][0]["reason"], "receiver-worktree-differs")

    def test_unbound_evidence(self):
        self.check_mock.return_value = {"status": "checkpoint-consistent", "test_evidence": {"status": "unbound"}}
        result = cp.preflight(".", "Codex", state(task("a", "verified", ["test"])))
        self.assertEqual(result["findings"][0]["reason"], "test-evidence-not-current")

    def test_fresh_claim_not_independent_evidence(self):
        self.check_mock.return_value = {"status": "checkpoint-consistent", "test_evidence": {"status": "valid"},
                                       "checkpoint": {"tests": {"result": "passed", "evidence": "agent-reported"}}}
        result = cp.preflight(".", "Codex", state(task("a", "verified", ["test"])))
        self.assertEqual(result["candidate"]["action"], "complete")
        self.assertEqual(result["findings"][0]["reason"], "independent-verification-required")
        self.assertEqual(result["status"], "review-required")
        self.assertFalse(result["dispatch_authorized"])

    def test_local_failure(self):
        self.root_mock.side_effect = cp.agent_handoff.HandoffError("fixture")
        result = cp.preflight(".", "Codex", state(task("a")))
        self.assertEqual(result["findings"][0]["reason"], "local-evidence-unavailable")


class PreflightGitIntegrationTests(unittest.TestCase):
    def setUp(self):
        import subprocess
        import tempfile
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)
        def git(*args):
            subprocess.run(["git", "-C", str(self.project), *args], check=True,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        git("init", "-q")
        git("config", "user.email", "test@example.invalid")
        git("config", "user.name", "Tests")
        (self.project / "README.md").write_text("# fixture\n", encoding="utf-8")
        git("add", "README.md")
        git("commit", "-qm", "initial")

    def test_live_local_lease(self):
        cp.task_lease.acquire(self.project, "a", "Other", ttl_minutes=10)
        result = cp.preflight(self.project, "Codex", state(task("a")))
        self.assertEqual(result["findings"][0]["reason"], "active-lease-other-agent")
        self.assertFalse(result["dispatch_authorized"])

    def test_live_checkpoint_freshness(self):
        from argparse import Namespace
        cp.agent_handoff.run(Namespace(command="checkpoint", project=str(self.project),
            task="a", agent="Codex", summary="fixture", next_action="verify",
            completed=["a"], remaining=[], test_command="fixture claim",
            test_result="passed", test_exit_code=0, export=None, web_export=None,
            include_diff=False))
        snapshot = state(task("a", "verified", ["test"]))
        before = cp.preflight(self.project, "Codex", snapshot)
        self.assertEqual(before["findings"][0]["reason"], "independent-verification-required")
        (self.project / "README.md").write_text("# changed\n", encoding="utf-8")
        after = cp.preflight(self.project, "Codex", snapshot)
        self.assertEqual(after["findings"][0]["reason"], "checkpoint-missing-or-changed")
        self.assertFalse(after["dispatch_authorized"])


if __name__ == "__main__":
    unittest.main()
