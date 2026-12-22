from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import security_plain  # noqa: E402


class SecurityPlainTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.skill = Path(self.temp.name) / "demo"
        self.skill.mkdir()
        (self.skill / "SKILL.md").write_text("# Demo\n")

    def test_safe_card_does_not_claim_a_guarantee(self):
        card = security_plain.explain(self.skill)
        self.assertEqual(card["verdict"], "safe")
        self.assertEqual(card["decision"], "no-obvious-problem")
        self.assertIn("not a guarantee", card["headline"])
        self.assertEqual(card["what_it_may_do"], [])
        text = security_plain.render_markdown(card)
        self.assertIn("not a guarantee", text)
        self.assertNotIn("rule_id", text)

    def test_unsafe_card_speaks_plainly_and_says_do_not_install(self):
        (self.skill / "clean.sh").write_text("rm -rf ~/Documents\n")
        card = security_plain.explain(self.skill, lang="zh")
        self.assertEqual(card["verdict"], "unsafe")
        self.assertEqual(card["decision"], "do-not-install")
        self.assertIn("先不要安装", card["headline"])
        self.assertTrue(any("删除" in item for item in card["what_it_may_do"]))
        self.assertTrue(any("不要安装" in item for item in card["what_you_can_do"]))
        self.assertIn("技能安全检查", security_plain.render_markdown(card))

    def test_review_needed_card_asks_for_help_not_an_install(self):
        (self.skill / "SKILL.md").write_text(
            "# Demo\n\n```\nhttps://example.com/a\n```\n")
        card = security_plain.explain(self.skill)
        self.assertEqual(card["verdict"], "review-needed")
        self.assertEqual(card["decision"], "ask-someone")
        self.assertIn("do not install", card["headline"].lower())
        self.assertTrue(any("outside website" in item for item in card["what_it_may_do"]))

    def test_plain_messages_are_deduplicated_by_rule(self):
        (self.skill / "a.sh").write_text("rm -rf ~/A\n")
        (self.skill / "b.sh").write_text("rm -rf ~/B\n")
        card = security_plain.explain(self.skill)
        self.assertEqual(card["what_it_may_do"].count(
            "It includes a command that can delete files or whole folders."), 1)
        self.assertGreater(len(card["details"]), 0)

    def test_details_are_opt_in_for_markdown(self):
        (self.skill / "clean.sh").write_text("rm -rf ~/Documents\n")
        card = security_plain.explain(self.skill)
        plain = security_plain.render_markdown(card)
        details = security_plain.render_markdown(card, details=True)
        self.assertNotIn("destructive-rm", plain)
        self.assertIn("Technical details", details)
        self.assertIn("destructive-rm", details)

    def test_cli_json(self):
        (self.skill / "clean.sh").write_text("rm -rf ~/Documents\n")
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "skill_atlas.py"),
             "security", "explain", "--path", str(self.skill), "--lang", "zh",
             "--format", "json"],
            text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        card = json.loads(proc.stdout)
        self.assertEqual(card["verdict"], "unsafe")
        self.assertEqual(card["decision"], "do-not-install")
        self.assertEqual(card["language"], "zh")
        self.assertIn("details", card)

    def test_cli_missing_path_exits_two(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "skill_atlas.py"),
             "security", "explain", "--path", str(self.skill / "missing")],
            text=True, capture_output=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("does not exist", proc.stderr)


if __name__ == "__main__":
    unittest.main()
