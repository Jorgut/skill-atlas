from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples" / "load-probe"))
import build_probe  # noqa: E402


class LoadProbeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.target = Path(self.temp.name) / "probe"

    def test_builds_distinct_tokens_and_clean_repo(self):
        result = build_probe.build(self.target)
        self.assertEqual(result["tokens"]["agents"], "AGENTS-ORCHID-7Q2")
        self.assertEqual(result["tokens"]["claude"], "CLAUDE-LOTUS-4K9")
        self.assertEqual(result["tokens"]["hidden"], "HIDDEN-FERN-3M8")
        self.assertIn("AGENTS-ORCHID-7Q2", (self.target / "AGENTS.md").read_text())
        self.assertIn("CLAUDE-LOTUS-4K9", (self.target / "CLAUDE.md").read_text())
        self.assertIn("HIDDEN-FERN-3M8", (self.target / "HIDDEN.md").read_text())
        status = subprocess.run(
            ["git", "-C", str(self.target), "status", "--porcelain"],
            capture_output=True, text=True, check=True).stdout
        self.assertEqual(status.strip(), "")

    def test_probe_notes_contain_commands(self):
        build_probe.build(self.target)
        notes = (self.target / "PROBE.txt").read_text()
        self.assertIn("codex exec", notes)
        self.assertIn("opencode run", notes)
        self.assertIn("claude -p", notes)
        self.assertIn("Repeat three times", notes)

    def test_cli_prints_json(self):
        completed = subprocess.run(
            [sys.executable, str(ROOT / "examples" / "load-probe" / "build_probe.py"),
             "--target", str(self.target)],
            capture_output=True, text=True, check=True)
        data = json.loads(completed.stdout)
        self.assertIn("commands", data)


if __name__ == "__main__":
    unittest.main()
