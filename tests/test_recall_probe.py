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
import handoff_context  # noqa: E402


def git(directory: Path, *argv: str) -> None:
    subprocess.run(["git", "-C", str(directory), *argv], check=True,
                   capture_output=True, text=True)


def options(project: Path, task: str, **overrides):
    params = dict(project=str(project), task=task, command="checkpoint",
                  agent="Codex", summary="baseline", completed=[], remaining=[],
                  next_action="continue", test_command=None, test_result="not-run",
                  critical_fact=[])
    params.update(overrides)
    return type("Options", (), params)()


class RecallProbeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir()
        git(self.project, "init", "-q", "-b", "main")
        git(self.project, "config", "user.email", "test@example.invalid")
        git(self.project, "config", "user.name", "Tests")
        (self.project / "a.py").write_text("1\n")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-qm", "initial")

    def checkpoint(self, task: str = "t1", facts=None):
        return agent_handoff.write_checkpoint(
            options(self.project, task, critical_fact=facts or []))

    def test_checkpoint_stores_critical_facts_with_kinds(self):
        state = self.checkpoint(facts=[
            "decision: keep the cache key unchanged",
            "invariant: output is sorted",
            "plain fact without a kind",
        ])["checkpoint"]
        facts = state["critical_facts"]
        self.assertEqual(len(facts), 3)
        self.assertEqual(facts[0]["kind"], "decision")
        self.assertEqual(facts[1]["kind"], "invariant")
        self.assertEqual(facts[2]["kind"], "fact")
        self.assertTrue(facts[0]["text"].startswith("keep the cache key"))

    def test_no_facts_leaves_the_field_absent(self):
        state = self.checkpoint()["checkpoint"]
        self.assertNotIn("critical_facts", state)

    def test_empty_or_oversized_fact_is_refused(self):
        with self.assertRaises(agent_handoff.HandoffError):
            self.checkpoint(facts=["decision: "])
        with self.assertRaises(agent_handoff.HandoffError):
            self.checkpoint(facts=["x" * 301])

    def test_probe_without_checkpoint(self):
        result = handoff_context.probe(self.project, "absent")
        self.assertEqual(result["status"], "no-checkpoint")

    def test_probe_without_facts(self):
        self.checkpoint()
        result = handoff_context.probe(self.project, "t1")
        self.assertEqual(result["status"], "no-critical-facts")

    def test_probe_lists_facts(self):
        self.checkpoint(facts=["decision: keep the cache key unchanged"])
        result = handoff_context.probe(self.project, "t1")
        self.assertEqual(result["status"], "ok")
        self.assertEqual(len(result["facts"]), 1)
        self.assertIn("restate", result["instructions"])

    def test_probe_records_recall(self):
        self.checkpoint(facts=[
            "decision: keep the cache key unchanged",
            "invariant: output is sorted",
        ])
        facts = handoff_context.probe(self.project, "t1")["facts"]
        first, second = facts[0]["id"], facts[1]["id"]
        result = handoff_context.probe(self.project, "t1", "OpenCode",
                                       [f"{first}=correct", f"{second}=partial"])
        self.assertEqual(result["status"], "recorded")
        self.assertEqual(result["probe"]["recall"], 0.75)
        self.assertEqual(result["probe"]["probe_status"], "partial-recall")
        report = handoff_context.report(self.project, "t1")
        self.assertEqual(report["metrics"]["probe_recall"], 0.75)
        self.assertEqual(report["probe"]["agent"], "OpenCode")

    def test_unanswered_facts_count_as_missing(self):
        self.checkpoint(facts=["decision: keep the cache key unchanged",
                               "invariant: output is sorted"])
        facts = handoff_context.probe(self.project, "t1")["facts"]
        result = handoff_context.probe(self.project, "t1", "OpenCode",
                                       [f"{facts[0]['id']}=correct"])
        self.assertEqual(result["probe"]["counts"]["missing"], 1)
        self.assertEqual(result["probe"]["recall"], 0.5)
        self.assertEqual(len(result["missing"]), 1)

    def test_unknown_fact_and_bad_value_are_refused(self):
        self.checkpoint(facts=["decision: keep the cache key unchanged"])
        with self.assertRaises(handoff_context.ContextError):
            handoff_context.probe(self.project, "t1", "OpenCode", ["cf_nope=correct"])
        facts = handoff_context.probe(self.project, "t1")["facts"]
        with self.assertRaises(handoff_context.ContextError):
            handoff_context.probe(self.project, "t1", "OpenCode",
                                  [f"{facts[0]['id']}=maybe"])
        with self.assertRaises(handoff_context.ContextError):
            handoff_context.probe(self.project, "t1", None,
                                  [f"{facts[0]['id']}=correct"])

    def test_cli_probe_contract(self):
        self.checkpoint(facts=["decision: keep the cache key unchanged"])
        script = str(ROOT / "scripts" / "skill_atlas.py")
        listing = subprocess.run(
            [sys.executable, script, "context", "probe", "--project", str(self.project),
             "--task", "t1", "--format", "json"],
            capture_output=True, text=True, check=True)
        fact_id = json.loads(listing.stdout)["facts"][0]["id"]
        recorded = subprocess.run(
            [sys.executable, script, "context", "probe", "--project", str(self.project),
             "--task", "t1", "--agent", "OpenCode", "--result", f"{fact_id}=correct",
             "--format", "json"],
            capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(recorded.stdout)["probe"]["recall"], 1.0)


if __name__ == "__main__":
    unittest.main()
