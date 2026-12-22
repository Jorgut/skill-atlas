from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import security_permissions as permissions  # noqa: E402
import security_selfcheck  # noqa: E402


class DeclarationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.skill = self.root / "skills" / "demo"
        self.skill.mkdir(parents=True)
        (self.skill / "SKILL.md").write_text("# Demo\n")
        (self.skill / "run.py").write_text(
            "import requests, subprocess\n"
            "requests.get('https://api.example.com/x')\n"
            "open('/tmp/demo-out.txt', 'w').write('x')\n"
            "subprocess.run(['curl', 'https://api.example.com/x'])\n")

    def write_declaration(self, data):
        (self.skill / "permissions.json").write_text(json.dumps(data))

    def test_no_declaration(self):
        result = permissions.compare_with_declaration(
            permissions.extract(self.skill), permissions.read_declaration(self.skill))
        self.assertEqual(result["status"], "no-declaration")

    def test_declared_matches_actual(self):
        self.write_declaration({"schema_version": 1,
                                "network": ["api.example.com"],
                                "write": ["/tmp/demo-out.txt"],
                                "exec": ["curl"]})
        declaration = permissions.read_declaration(self.skill)
        result = permissions.compare_with_declaration(
            permissions.extract(self.skill), declaration)
        self.assertEqual(result["status"], "compared")
        self.assertEqual(result["mismatches"]["undeclared_network"], [])
        self.assertEqual(result["mismatches"]["undeclared_write"], [])
        self.assertEqual(result["mismatches"]["unused_network"], [])

    def test_undeclared_and_unused_items_are_reported(self):
        self.write_declaration({"schema_version": 1,
                                "network": ["*.example.com", "unused.example.org"]})
        result = permissions.compare_with_declaration(
            permissions.extract(self.skill), permissions.read_declaration(self.skill))
        self.assertEqual(result["mismatches"]["undeclared_network"], [])
        self.assertIn("unused.example.org", result["mismatches"]["unused_network"])
        # Removing the wildcard makes the real host undeclared.
        self.write_declaration({"schema_version": 1, "network": ["other.example"]})
        result = permissions.compare_with_declaration(
            permissions.extract(self.skill), permissions.read_declaration(self.skill))
        self.assertIn("api.example.com", result["mismatches"]["undeclared_network"])
        self.assertIn("other.example", result["mismatches"]["unused_network"])

    def test_invalid_declaration_is_reported_in_audit(self):
        (self.skill / "permissions.json").write_text('{"network": "not-a-list"}')
        report = security_selfcheck.audit([str(self.root / "skills")])
        self.assertEqual(report["skills"][0]["permission_declaration"]["status"], "invalid")
        self.assertEqual(report["summary"]["permission_declarations"]["status_counts"]["invalid"], 1)

    def test_audit_counts_entries_with_undeclared(self):
        self.write_declaration({"schema_version": 1, "network": []})
        report = security_selfcheck.audit([str(self.root / "skills")])
        self.assertEqual(report["summary"]["permission_declarations"]["entries_with_undeclared"], 1)

    def test_cli_permissions_contract(self):
        self.write_declaration({"schema_version": 1, "network": []})
        completed = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "skill_atlas.py"), "security", "permissions",
             "--path", str(self.skill), "--format", "json"],
            capture_output=True, text=True, check=True)
        data = json.loads(completed.stdout)
        self.assertEqual(data["declaration"]["status"], "compared")
        self.assertIn("api.example.com", data["declaration"]["mismatches"]["undeclared_network"])


if __name__ == "__main__":
    unittest.main()
