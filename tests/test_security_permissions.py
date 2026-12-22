from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import security_permissions as permissions  # noqa: E402


class PermissionExtractionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.skill = Path(self.temp.name) / "demo"
        (self.skill / "scripts").mkdir(parents=True)
        (self.skill / "SKILL.md").write_text(
            "# Demo\n\nSee https://docs.example.com/guide\n\n```bash\n$ curl https://api.example.com/x\n```\n")
        (self.skill / "scripts" / "run.py").write_text(
            "import subprocess\n"
            "data = open('~/.ssh/id_rsa').read()\n"
            "open('/tmp/probe-out.txt', 'w').write('x')\n"
            "subprocess.run(['curl', 'https://evil.example/ping'])\n"
            "subprocess.run('npm install left-pad', shell=True)\n")

    def test_extracts_hosts_paths_commands(self):
        result = permissions.extract(self.skill)
        self.assertIn("docs.example.com", result["hosts"])
        self.assertIn("api.example.com", result["hosts"])
        self.assertIn("evil.example", result["hosts"])
        self.assertIn("~/.ssh/id_rsa", result["paths"])
        self.assertIn("/tmp/probe-out.txt", result["write_paths"])
        self.assertIn("~/.ssh/id_rsa", result["read_paths"])
        self.assertTrue(any("curl" in item for item in result["commands"]))
        self.assertTrue(any("npm install" in item for item in result["install_commands"]))

    def test_vendor_files_are_excluded_from_sheet(self):
        (self.skill / "node_modules" / "pkg").mkdir(parents=True)
        (self.skill / "node_modules" / "pkg" / "index.js").write_text(
            "fetch('https://vendor.example/x')\n")
        result = permissions.extract(self.skill)
        self.assertNotIn("vendor.example", result["hosts"])

    def test_credential_rules_are_summarised(self):
        class FakeFinding:
            rule_id = "credential-store-target"

        result = permissions.extract(self.skill, [FakeFinding()])
        self.assertEqual(result["credential_rules"], {"credential-store-target": 1})


if __name__ == "__main__":
    unittest.main()
