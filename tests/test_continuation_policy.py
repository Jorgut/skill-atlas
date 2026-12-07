import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from continuation_policy import decide


def task(name, status="pending", deps=(), evidence=()):
    return {"id": name, "status": status, "depends_on": list(deps),
            "evidence_ids": list(evidence)}


def state(*tasks, **overrides):
    return {"schema_version": 1, "goal": "fixture", "authorized": True,
            "cancelled": False, "paused": False, "human_required": False,
            "iterations": 0, "max_iterations": 10, "no_progress": 0,
            "max_no_progress": 2, "tasks": list(tasks), **overrides}


class ContinuationTests(unittest.TestCase):
    def test_ready(self):
        self.assertEqual(decide(state(task("a"), task("b", deps=["a"]))),
                         {"action": "continue", "reason": "ready-pending", "task": "a"})

    def test_claim_requires_verification(self):
        self.assertEqual(decide(state(task("a", "claimed")))["action"], "verify")

    def test_complete(self):
        self.assertEqual(decide(state(task("a", "verified", evidence=["test-1"])))["action"], "complete")

    def test_missing_evidence(self):
        self.assertEqual(decide(state(task("a", "verified")))["reason"], "missing-evidence")

    def test_independent_work(self):
        self.assertEqual(decide(state(task("a", "blocked"), task("b", deps=["a"]), task("c")))["task"], "c")

    def test_running_not_dispatched(self):
        self.assertEqual(decide(state(task("a", "running"), task("b", deps=["a"])))["reason"], "no-ready-task")

    def test_stop_controls(self):
        for key, value, reason in (("cancelled", True, "cancelled"), ("paused", True, "paused"),
                                   ("authorized", False, "not-authorized"), ("human_required", True, "human-required")):
            with self.subTest(key=key):
                self.assertEqual(decide(state(task("a"), **{key: value}))["reason"], reason)

    def test_limits(self):
        self.assertEqual(decide(state(task("a"), iterations=10))["reason"], "budget-exhausted")
        self.assertEqual(decide(state(task("a"), no_progress=2))["reason"], "no-progress")
        self.assertEqual(decide(state(task("a"), max_iterations=True))["reason"], "invalid-budget")

    def test_dependency_cycle(self):
        self.assertEqual(decide(state(task("a", deps=["b"]), task("b", deps=["a"])))["reason"], "dependency-cycle")

    def test_unknown_dependency(self):
        self.assertEqual(decide(state(task("a", deps=["missing"])))["reason"], "unknown-dependency")

    def test_inconsistent_verification(self):
        self.assertEqual(decide(state(task("a"), task("b", "verified", ["a"], ["test-1"])))["reason"], "inconsistent-verification")

    def test_invalid_state(self):
        for value in (None, {}, state(), state(task("a"), task("a")), state(task("../bad")),
                      state(task("a", status=[])), state(task("a", deps=[[]])), state(task("a"), authorized="true")):
            with self.subTest(value=value):
                self.assertEqual(decide(value)["action"], "stop")

    def test_no_mutation(self):
        s = state(task("a"))
        before = copy.deepcopy(s)
        decide(s)
        self.assertEqual(s, before)


if __name__ == "__main__":
    unittest.main()
