from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import security_ioc  # noqa: E402
import security_selfcheck  # noqa: E402


class IocFeedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state = self.root / "ioc-feed.json"

    def write(self, name: str, text: str) -> Path:
        path = self.root / name
        path.write_text(text)
        return path

    def test_import_csv_and_list(self):
        csv_path = self.write("ioc.csv",
                              "type,value,note\n"
                              "sha256,AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA,bad file\n"
                              "domain,evil.surge.sh,bad host\n"
                              "filename,helper.js,bad helper\n"
                              "skill_name,vvercel-react-best-practices,bad name\n")
        result = security_ioc.import_file(csv_path, self.state)
        self.assertEqual(result["added"], 4)
        self.assertEqual(result["counts"]["domain"], 1)
        listing = security_ioc.list_feed(self.state)
        self.assertEqual(listing["count"], 4)
        again = security_ioc.import_file(csv_path, self.state)
        self.assertEqual(again["added"], 0)
        self.assertEqual(again["total"], 4)

    def test_json_forms_and_wildcards(self):
        mapping = self.write("mapping.json", json.dumps({
            "sha256": ["sha256:0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"],
            "domain": ["*.surge.sh"],
            "skill_name": ["BadSkill"],
        }))
        result = security_ioc.import_file(mapping, self.state)
        self.assertEqual(result["total"], 3)
        list_json = self.write("list.json", json.dumps(
            [{"type": "filename", "value": "helper.js"}]))
        self.assertEqual(security_ioc.import_file(list_json, self.state)["added"], 1)

    def test_check_matches_names_hashes_hosts_files(self):
        content = "print(1)\n"
        digest = hashlib.sha256(content.encode()).hexdigest()
        feed = self.write("feed.json", json.dumps({"indicators": [
            {"type": "sha256", "value": digest},
            {"type": "domain", "value": "*.surge.sh"},
            {"type": "filename", "value": "run.py"},
            {"type": "skill_name", "value": "demo"},
            {"type": "url", "value": "https://bad.example/x"},
        ]}))
        security_ioc.import_file(feed, self.state)
        index = security_ioc.build_index(self.state)["index"]
        matches = security_ioc.check("demo", {digest}, {"run.py"},
                                      {"evil.surge.sh", "bad.example"}, index)
        kinds = {item["type"] for item in matches}
        self.assertEqual(kinds, {"sha256", "domain", "filename", "skill_name", "url"})

    def test_check_no_match_is_clean(self):
        index = security_ioc.build_index(self.state)["index"]
        self.assertEqual(security_ioc.check("demo", set(), set(), set(), index), [])

    def test_audit_marks_ioc_hit(self):
        skill = self.root / "skills" / "demo"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("# Demo\n\nHarmless.\n")
        (skill / "run.py").write_text("print(1)\n")
        digest = hashlib.sha256(b"print(1)\n").hexdigest()
        feed = self.write("feed.json", json.dumps(
            [{"type": "sha256", "value": digest}]))
        result = security_ioc.import_file(feed, self.state)
        self.assertEqual(result["status"], "imported")
        report = security_selfcheck.audit([str(self.root / "skills")], ioc_state=self.state)
        self.assertEqual(report["summary"]["ioc"]["hit_entries"], 1)
        self.assertEqual(report["summary"]["ioc"]["hit_names"], ["demo"])
        self.assertEqual(report["skills"][0]["ioc"]["status"], "hit")
        self.assertEqual(report["skills"][0]["ioc"]["matches"][0]["type"], "sha256")

    def test_cli_import_list(self):
        csv_path = self.write("ioc.csv", "type,value\ndomain,evil.surge.sh\n")
        script = str(ROOT / "scripts" / "skill_atlas.py")
        imported = subprocess.run(
            [sys.executable, script, "security", "ioc", "import", "--file", str(csv_path),
             "--state", str(self.state), "--format", "json"],
            capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(imported.stdout)["added"], 1)
        listing = subprocess.run(
            [sys.executable, script, "security", "ioc", "list",
             "--state", str(self.state), "--format", "json"],
            capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(listing.stdout)["count"], 1)


if __name__ == "__main__":
    unittest.main()
