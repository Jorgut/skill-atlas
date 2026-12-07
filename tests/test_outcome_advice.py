from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import handoff_advisor  # noqa: E402


def git(directory: Path, *argv: str) -> None:
    subprocess.run(["git", "-C", str(directory), *argv], check=True,
                   capture_output=True, text=True)


def options(project: Path, **overrides):
    params = dict(project=str(project), task="relay", description="Fix the code bug",
                  task_type="code", required_tool=[], profiles=None, outcomes=None,
                  no_outcomes=False, format="json")
    params.update(overrides)
    return type("Options", (), params)()


class OutcomeAdviceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir()
        git(self.project, "init", "-q", "-b", "main")
        registry = {
            "schema_version": 1,
            "models": [
                {"id": "gpt", "capabilities": ["code"], "capability_evidence": "declared",
                 "user_cost_score": 0.5, "access_status": "configured",
                 "task_evaluations": {"code": {"success_rate": 0.2, "sample_size": 10,
                                               "measured_at": "2026-12-01T00:00:00+00:00"}}},
                {"id": "other", "capabilities": ["code"], "capability_evidence": "declared",
                 "user_cost_score": 0.8, "access_status": "configured"},
            ],
            "agents": [
                {"id": "Codex", "supported_models": ["gpt"],
                 "tools": ["filesystem", "terminal", "git"],
                 "access_status": "configured", "handoff_safety_score": 0.8},
                {"id": "OpenCode", "supported_models": ["other"],
                 "tools": ["filesystem", "terminal", "git"],
                 "access_status": "configured", "handoff_safety_score": 0.6},
            ],
        }
        (self.project / ".skill-atlas").mkdir()
        (self.project / ".skill-atlas/model-agent-profiles.json").write_text(
            json.dumps(registry))

    def write_outcomes(self, rows):
        data = {"schema_version": 1, "outcomes": {}}
        for index, row in enumerate(rows):
            base = {
                "outcome_id": f"oc_test{index}",
                "task_id": "task-1", "task_type": "code", "skill_id": "pdf",
                "skill_version": None, "skill_source": None, "agent": "Codex",
                "model_id": "gpt", "model_version": None, "model_version_known": False,
                "git_commit": None, "executed_at": "2026-12-06T10:00:00+00:00",
                "automated_test_result": "passed", "human_review_result": "passed",
                "outcome_status": "passed", "evidence_refs": ["tests/x.py:1"],
                "evidence_confidence": "medium", "created_at": "2026-12-06T10:00:00+00:00",
                "updated_at": None,
            }
            base.update(row)
            data["outcomes"][base["outcome_id"]] = base
        store = self.project / ".agent-state" / "outcomes.json"
        store.parent.mkdir(parents=True, exist_ok=True)
        store.write_text(json.dumps(data))

    def candidate(self, result, agent, model):
        return next(item for item in result["shortlist"]
                    if item["agent"] == agent and item["model"] == model)

    def test_five_evidence_backed_outcomes_override_declared_rate(self):
        self.write_outcomes([{} for _ in range(5)])
        result = handoff_advisor.advise(options(self.project))
        candidate = self.candidate(result, "Codex", "gpt")
        self.assertEqual(candidate["quality_source"], "observed")
        self.assertEqual(candidate["outcome_evidence"]["decided"], 5)
        self.assertEqual(candidate["outcome_evidence"]["pass_rate"], 1.0)
        self.assertEqual(result["outcome_evidence"]["evidence_status"], "sufficient")

    def test_four_outcomes_are_not_enough(self):
        self.write_outcomes([{} for _ in range(4)])
        result = handoff_advisor.advise(options(self.project))
        candidate = self.candidate(result, "Codex", "gpt")
        self.assertEqual(candidate["quality_source"], "declared")
        self.assertEqual(result["outcome_evidence"]["evidence_status"], "insufficient")

    def test_stale_outcomes_are_not_used(self):
        self.write_outcomes([{"executed_at": "2025-01-01T00:00:00+00:00"} for _ in range(5)])
        result = handoff_advisor.advise(options(self.project))
        candidate = self.candidate(result, "Codex", "gpt")
        self.assertEqual(candidate["quality_source"], "declared")
        self.assertIn("stale", candidate["outcome_evidence"]["reason"])

    def test_other_task_types_are_ignored(self):
        self.write_outcomes([{"task_type": "writing"} for _ in range(5)])
        result = handoff_advisor.advise(options(self.project))
        candidate = self.candidate(result, "Codex", "gpt")
        self.assertEqual(candidate["outcome_evidence"]["samples"], 0)
        self.assertEqual(candidate["quality_source"], "declared")

    def test_outcomes_without_evidence_do_not_count(self):
        self.write_outcomes([{"evidence_refs": []} for _ in range(5)])
        result = handoff_advisor.advise(options(self.project))
        candidate = self.candidate(result, "Codex", "gpt")
        self.assertEqual(candidate["outcome_evidence"]["decided"], 0)
        self.assertEqual(candidate["quality_source"], "declared")

    def test_no_outcomes_flag_ignores_the_store(self):
        self.write_outcomes([{} for _ in range(5)])
        result = handoff_advisor.advise(options(self.project, no_outcomes=True))
        self.assertIsNone(result["outcomes_file"])
        self.assertEqual(result["outcome_evidence"]["evidence_status"], "none")
        self.assertEqual(self.candidate(result, "Codex", "gpt")["quality_source"], "declared")

    def test_missing_store_reports_none(self):
        result = handoff_advisor.advise(options(self.project))
        self.assertEqual(result["outcome_evidence"]["evidence_status"], "none")
        self.assertEqual(result["outcome_evidence"]["records"], 0)


if __name__ == "__main__":
    unittest.main()
