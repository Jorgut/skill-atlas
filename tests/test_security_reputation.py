from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import security_reputation  # noqa: E402
import security_sources  # noqa: E402
import security_selfcheck  # noqa: E402


class ReputationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state = self.root / "reputation.json"

    def report(self):
        return {"skills": [
            {"digest": "sha256:aaa", "file_count": 3, "verdict": "safe",
             "source": {"types": ["github"], "repo_age_days": 120,
                        "first_seen": "2026-12-20T10:00:00+00:00",
                        "hash_stability": "stable"}},
            {"digest": "sha256:bbb", "file_count": 2, "verdict": "review-needed",
             "source": {"types": ["static-host"], "repo_age_days": None,
                        "first_seen": None, "hash_stability": "changed"}},
        ]}

    def test_export_contains_no_paths_names_hosts(self):
        exported = security_reputation.export_from_report(self.report())
        self.assertEqual(exported["kind"], "skill-atlas-reputation-export")
        self.assertEqual(len(exported["records"]), 2)
        text = json.dumps(exported["records"])
        for forbidden in ("directory", "hosts", "owners", "SKILL.md"):
            self.assertNotIn(forbidden, text)
        for record in exported["records"]:
            self.assertEqual(set(record),
                             {"digest", "file_count", "verdict", "source_types",
                              "repo_age_days", "first_seen", "hash_stability"})
        self.assertEqual(exported["records"][0]["digest"], "sha256:aaa")
        self.assertEqual(exported["records"][0]["first_seen"], "2026-12-20")

    def test_import_merges_and_counts_sightings(self):
        exported = security_reputation.export_from_report(self.report())
        file = self.root / "share.json"
        file.write_text(json.dumps(exported))
        first = security_reputation.import_file(file, self.state)
        self.assertEqual(first["added"], 2)
        second = security_reputation.import_file(file, self.state)
        self.assertEqual(second["updated"], 2)
        data = security_reputation.load(self.state)
        self.assertEqual(data["records"]["sha256:aaa"]["sightings"], 2)
        self.assertEqual(data["records"]["sha256:aaa"]["first_seen"], "2026-12-20")

    def test_annotate_marks_known_and_unknown(self):
        file = self.root / "share.json"
        file.write_text(json.dumps(security_reputation.export_from_report(self.report())))
        security_reputation.import_file(file, self.state)
        entries = [{"digest": "sha256:aaa"}, {"digest": "sha256:zzz"}]
        summary = security_reputation.annotate(entries, self.state)
        self.assertEqual(summary["matched_entries"], 1)
        self.assertEqual(entries[0]["reputation"]["status"], "known")
        self.assertEqual(entries[0]["reputation"]["first_seen"], "2026-12-20")
        self.assertEqual(entries[1]["reputation"]["status"], "unknown")

    def test_audit_integrates_reputation(self):
        skill = self.root / "skills" / "demo"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("# Demo\n")
        # First audit to get the digest, then build an export for it.
        first = security_selfcheck.audit([str(self.root / "skills")])
        digest = first["skills"][0]["digest"]
        file = self.root / "share.json"
        file.write_text(json.dumps({"records": [{"digest": digest, "first_seen": "2026-12-01"}]}))
        security_reputation.import_file(file, self.state)
        report = security_selfcheck.audit([str(self.root / "skills")],
                                          reputation_state=self.state)
        self.assertEqual(report["skills"][0]["reputation"]["status"], "known")
        self.assertEqual(report["summary"]["reputation"]["matched_entries"], 1)

    def test_cli_roundtrip(self):
        script = str(ROOT / "scripts" / "skill_atlas.py")
        share = self.root / "export.json"
        completed = subprocess.run(
            [sys.executable, script, "security", "reputation", "export",
             "--report", str(self.root / "missing.json")],
            capture_output=True, text=True)
        self.assertEqual(completed.returncode, 2)
        report_file = self.root / "report.json"
        report_file.write_text(json.dumps(self.report()))
        exported = subprocess.run(
            [sys.executable, script, "security", "reputation", "export",
             "--report", str(report_file), "--output", str(share)],
            capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(exported.stdout)["records"], 2)
        imported = subprocess.run(
            [sys.executable, script, "security", "reputation", "import",
             "--file", str(share), "--state", str(self.state)],
            capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(imported.stdout)["total"], 2)
        status = subprocess.run(
            [sys.executable, script, "security", "reputation", "status",
             "--state", str(self.state)],
            capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(status.stdout)["records"], 2)


class HashStabilityTests(unittest.TestCase):
    def test_stable_then_changed(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        state = Path(temp.name) / "registry.json"
        entry = {"name": "demo", "directory": "/tmp/x", "upstream_urls": [],
                 "digest": "sha256:aaa"}
        registry = security_sources.record([entry], state)
        security_sources.annotate([entry], registry, [])
        self.assertEqual(entry["source"]["hash_stability"], "stable")
        changed = {**entry, "digest": "sha256:bbb"}
        registry = security_sources.record([changed], state)
        security_sources.annotate([changed], registry, [])
        self.assertEqual(changed["source"]["hash_stability"], "changed")


if __name__ == "__main__":
    unittest.main()
