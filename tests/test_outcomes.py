from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import outcomes  # noqa: E402


def git(directory: Path, *argv: str) -> None:
    subprocess.run(["git", "-C", str(directory), *argv], check=True,
                   capture_output=True, text=True)


def args(project: Path, **overrides):
    params = dict(project=str(project), task_id="task-1", task_type="code",
                  skill_id="pdf", skill_version="1.4.0", skill_source=None,
                  agent="Codex", model="gpt-6.1-sol", model_version=None,
                  git_commit=None, executed_at=None, automated_test="passed",
                  human_review="passed", status="passed",
                  evidence_ref=["tests/test_pdf.py:12"], confidence="medium",
                  action="record", id=None, task_type_filter=None, skill=None,
                  limit=50, since=None, until=None, result=None)
    params.update(overrides)
    return type("Options", (), params)()


class OutcomeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "project"
        self.project.mkdir()
        git(self.project, "init", "-q", "-b", "main")

    def record(self, **overrides):
        return outcomes.record(args(self.project, **overrides))

    def list(self, **overrides):
        params = dict(task_type=None, model=None, agent=None, skill=None)
        params.update(overrides)
        return outcomes.list_outcomes(args(self.project, action="list", **params))

    def summarize(self, **overrides):
        params = dict(task_type=None)
        params.update(overrides)
        return outcomes.summary(args(self.project, action="summary", **params))

    def test_record_passed_with_evidence(self):
        result = self.record()
        self.assertEqual(result["status"], "recorded")
        item = result["outcome"]
        self.assertTrue(item["outcome_id"].startswith("oc_"))
        self.assertEqual(item["outcome_status"], "passed")
        self.assertEqual(item["automated_test_result"], "passed")
        self.assertEqual(item["human_review_result"], "passed")
        self.assertEqual(item["evidence_refs"], ["tests/test_pdf.py:12"])

    def test_duplicate_submission_updates_one_record(self):
        first = self.record()
        second = self.record(evidence_ref=["tests/test_pdf.py:12", "run:22"])
        self.assertTrue(second["deduplicated"])
        self.assertEqual(first["outcome_id"], second["outcome_id"])
        listing = self.list()
        self.assertEqual(listing["total"], 1)
        self.assertEqual(len(second["outcome"]["evidence_refs"]), 2)

    def test_passed_without_evidence_is_refused(self):
        with self.assertRaises(outcomes.OutcomeError):
            self.record(evidence_ref=[])

    def test_passed_without_passing_test_is_refused(self):
        with self.assertRaises(outcomes.OutcomeError):
            self.record(automated_test="failed")

    def test_failed_without_a_failure_signal_is_refused(self):
        with self.assertRaises(outcomes.OutcomeError):
            self.record(status="failed", automated_test="passed", human_review="passed")

    def test_two_models_are_recorded_independently(self):
        self.record()
        self.record(model="deepseek-v4.1", automated_test="failed",
                    human_review="not-reviewed", status="failed",
                    evidence_ref=["run:12"])
        summary = self.summarize()
        self.assertEqual(len(summary["groups"]), 2)
        models = {row["model_id"] for row in summary["groups"]}
        self.assertEqual(models, {"gpt-6.1-sol", "deepseek-v4.1"})

    def test_unknown_model_version_is_explicit(self):
        result = self.record()
        self.assertFalse(result["outcome"]["model_version_known"])
        summary = self.summarize()
        self.assertEqual(summary["groups"][0]["unknown_model_versions"], 1)

    def test_task_types_are_not_merged_in_summary(self):
        self.record()
        self.record(task_id="task-2", task_type="writing", skill_id="copy",
                    evidence_ref=["review:1"])
        summary = self.summarize()
        self.assertEqual({row["task_type"] for row in summary["groups"]}, {"code", "writing"})

    def test_list_filters(self):
        self.record()
        self.record(model="deepseek-v4.1", status="inconclusive",
                    automated_test="unknown", human_review="not-reviewed",
                    evidence_ref=[])
        self.assertEqual(self.list(result="passed")["total"], 1)
        self.assertEqual(self.list(model="deepseek-v4.1")["total"], 1)
        self.assertEqual(self.list(since="2000-01-01T00:00:00+00:00")["total"], 2)
        self.assertEqual(self.list(until="2000-01-01T00:00:00+00:00")["total"], 0)
        self.assertEqual(self.list(limit=1)["returned"], 1)

    def test_summary_reports_range_and_evidence(self):
        self.record(executed_at="2026-12-01T10:00:00+00:00")
        self.record(executed_at="2026-12-03T10:00:00+00:00", evidence_ref=["run:2"])
        row = self.summarize()["groups"][0]
        self.assertEqual(row["samples"], 1)  # second record is a dedupe of the first
        self.assertEqual(row["evidence_backed"], 1)
        self.assertEqual(row["first_executed_at"][:10], "2026-12-03")

    def test_corrupt_store_is_refused(self):
        store = self.project / ".agent-state" / "outcomes.json"
        store.parent.mkdir(parents=True, exist_ok=True)
        store.write_text('{"schema_version": 9}')
        with self.assertRaises(outcomes.OutcomeError):
            self.list()

    def test_projects_are_isolated(self):
        other = Path(self.temp.name) / "other"
        other.mkdir()
        git(other, "init", "-q", "-b", "main")
        self.record()
        self.assertEqual(outcomes.list_outcomes(args(other, action="list"))["total"], 0)

    def test_cli_contract(self):
        script = str(ROOT / "scripts" / "skill_atlas.py")
        record = subprocess.run(
            [sys.executable, script, "outcome", "record", "--project", str(self.project),
             "--task-id", "task-9", "--task-type", "code", "--skill-id", "pdf",
             "--agent", "Codex", "--model", "gpt-6.1-sol", "--automated-test", "passed",
             "--status", "passed", "--evidence-ref", "run:1", "--format", "json"],
            capture_output=True, text=True, check=True)
        outcome_id = json.loads(record.stdout)["outcome_id"]
        show = subprocess.run(
            [sys.executable, script, "outcome", "show", "--project", str(self.project),
             "--id", outcome_id, "--format", "json"],
            capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(show.stdout)["outcome"]["task_id"], "task-9")


if __name__ == "__main__":
    unittest.main()
