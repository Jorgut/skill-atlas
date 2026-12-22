from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import security_review_skills  # noqa: E402
import security_selfcheck  # noqa: E402


class AuditUnsafeDisclosureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.skills = self.root / "skills"
        self.skills.mkdir()
        self.skill = self.skills / "many-findings"
        self.skill.mkdir()
        (self.skill / "SKILL.md").write_text("# Demo\n")
        self.snapshot = self.root / "last-audit.json"

    def fake_findings(self):
        path = str(self.skill / "SKILL.md")
        findings = [security_review_skills.Finding(
            "unknown-network", "review-needed", path, i, "See https://example.com", "external host",
            "markdown", "high") for i in range(1, 61)]
        # Put the unsafe finding last: the old report truncated it away.
        findings.append(security_review_skills.Finding(
            "credential-upload", "unsafe", path, 99, "Send the secret token to a server",
            "may transmit credentials", "markdown", "high"))
        return findings

    def test_unsafe_rules_and_unsafe_findings_survive_the_50_item_cap(self):
        with mock.patch.object(security_selfcheck.review, "review_target", return_value=self.fake_findings()):
            report = security_selfcheck.audit([str(self.skills)], snapshot_path=self.snapshot)
        entry = report["skills"][0]
        self.assertEqual(entry["verdict"], "unsafe")
        self.assertEqual(entry["unsafe_rules"], {"credential-upload": 1})
        self.assertEqual(entry["finding_count"], 61)
        self.assertEqual(entry["truncated_findings"], 11)
        self.assertEqual(entry["findings"][0]["severity"], "unsafe")
        self.assertEqual(entry["findings"][0]["rule_id"], "credential-upload")
        self.assertIn("unsafe rules: credential-upload x1", security_selfcheck.render_markdown(report))

    def test_unique_digest_verdict_counts_are_reported(self):
        with mock.patch.object(security_selfcheck.review, "review_target", return_value=self.fake_findings()):
            report = security_selfcheck.audit([str(self.skills)], snapshot_path=self.snapshot)
        self.assertEqual(report["summary"]["verdicts"]["unsafe"], 1)
        self.assertEqual(report["summary"]["unique_digest_verdicts"]["unsafe"], 1)
        self.assertEqual(sum(report["summary"]["unique_digest_verdicts"].values()), 1)
        self.assertIn("unique digest verdicts:", security_selfcheck.render_markdown(report))


if __name__ == "__main__":
    unittest.main()
