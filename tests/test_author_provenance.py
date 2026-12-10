from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import unittest
from io import StringIO
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import agent_handoff  # noqa: E402
import agent_messages  # noqa: E402
import author_provenance  # noqa: E402
import skill_atlas  # noqa: E402


HEADER = """<!-- skill-atlas:provenance
agent: Codex
written_at: 2026-12-10T06:40:00+00:00
task: issue-28
project: skill-atlas
-->
"""

LEGACY = """# Agent handoff — issue-28

- project: `/tmp/demo`
- kind: `handoff`
- agent: `Codex`
- recorded_at: `2026-12-10T06:40:00+00:00`
"""


def git(directory: Path, *argv: str) -> None:
    subprocess.run(["git", "-C", str(directory), *argv], check=True, stdout=subprocess.PIPE)


class ParseTests(unittest.TestCase):
    def test_header_block_is_full_provenance(self):
        parsed = author_provenance.parse_text(HEADER + "# Notes\n", filename="notes.md")
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["form"], "header")
        self.assertEqual(parsed["coverage"], "full")
        self.assertEqual(parsed["agent"], "Codex")
        self.assertEqual(parsed["written_at"], "2026-12-10T06:40:00+00:00")
        self.assertEqual(parsed["task"], "issue-28")
        self.assertEqual(parsed["project"], "skill-atlas")

    def test_front_matter_block(self):
        text = """---
title: notes
skill-atlas-provenance:
  agent: "Claude Code"
  written_at: "2026-12-10T06:40:00Z"
  task: issue-28
  project: skill-atlas
---
# Body
"""
        parsed = author_provenance.parse_text(text, filename="notes.md")
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["form"], "front-matter")
        self.assertEqual(parsed["agent"], "Claude Code")
        self.assertEqual(parsed["written_at"], "2026-12-10T06:40:00Z")

    def test_header_after_unrelated_front_matter(self):
        text = "---\ntitle: notes\n---\n" + HEADER + "# Body\n"
        parsed = author_provenance.parse_text(text, filename="notes.md")
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["form"], "header")

    def test_marker_later_in_the_file_is_not_a_header(self):
        text = "# Notes\n\nExample:\n\n" + HEADER
        parsed = author_provenance.parse_text(text, filename="notes.md")
        self.assertEqual(parsed["status"], "missing")

    def test_templates_do_not_treat_the_example_as_a_header(self):
        for name in ("global-AGENTS.template.md", "project-AGENTS.template.md", "CONTEXT.template.md"):
            text = (ROOT / "templates" / name).read_text(encoding="utf-8")
            parsed = author_provenance.parse_text(text, filename=name)
            self.assertEqual(parsed["status"], "missing", name)

    def test_filename_prefix_is_lightweight(self):
        parsed = author_provenance.parse_text("# 协作\n", filename="Claude_2026-12-10_协作规则.md")
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["form"], "filename")
        self.assertEqual(parsed["coverage"], "lightweight")
        self.assertEqual(parsed["agent"], "Claude")
        self.assertEqual(parsed["written_at"], "2026-12-10")
        self.assertIsNone(parsed["task"])
        self.assertIsNone(parsed["project"])

    def test_hyphenated_agent_filename(self):
        info = author_provenance.parse_filename("Claude-Code_2026-12-10_creator-notes.md")
        self.assertEqual(info["agent"], "Claude-Code")
        self.assertEqual(info["name"], "creator-notes")

    def test_filename_without_a_real_date_is_not_provenance(self):
        self.assertIsNone(author_provenance.parse_filename("Codex_2026-13-40_notes.md"))
        self.assertIsNone(author_provenance.parse_filename("Claude_协作规则.md"))
        parsed = author_provenance.parse_text("# x\n", filename="Codex_2026-13-40_notes.md")
        self.assertEqual(parsed["status"], "missing")

    def test_partial_header_lists_missing_fields(self):
        text = "<!-- skill-atlas:provenance\nagent: Codex\nwritten_at: 2026-12-10\n-->\n"
        parsed = author_provenance.parse_text(text, filename="notes.md")
        self.assertEqual(parsed["status"], "partial")
        self.assertEqual(parsed["missing_fields"], ["task", "project"])

    def test_invalid_agent_in_header(self):
        text = "<!-- skill-atlas:provenance\nagent: ***\nwritten_at: 2026-12-10T00:00:00Z\ntask: issue-28\nproject: demo\n-->\n"
        parsed = author_provenance.parse_text(text, filename="notes.md")
        self.assertEqual(parsed["status"], "invalid")
        self.assertIn("agent", parsed["reason"])

    def test_filename_conflict(self):
        parsed = author_provenance.parse_text(HEADER, filename="Claude_2026-12-10_notes.md")
        self.assertEqual(parsed["status"], "conflict")
        self.assertIn("Claude", parsed["reason"])
        self.assertIn("Codex", parsed["reason"])

    def test_filename_date_conflict(self):
        parsed = author_provenance.parse_text(HEADER, filename="Codex_2026-12-11_notes.md")
        self.assertEqual(parsed["status"], "conflict")
        self.assertIn("2026-12-11", parsed["reason"])

    def test_legacy_handoff_without_a_header_still_parses(self):
        parsed = author_provenance.parse_text(LEGACY, filename="HANDOFF.md")
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["form"], "legacy-handoff")
        self.assertEqual(parsed["agent"], "Codex")
        self.assertEqual(parsed["task"], "issue-28")
        self.assertEqual(parsed["project"], "/tmp/demo")

    def test_checkpoint_json_without_a_provenance_object(self):
        data = {
            "schema_version": 1,
            "agent": "Codex",
            "recorded_at": "2026-12-10T06:40:00+00:00",
            "task": "issue-28",
            "project": "/tmp/demo",
        }
        parsed = author_provenance.parse_json_value(
            data, relative=".agent-state/tasks/issue-28.json", project_name="demo"
        )
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["form"], "record")
        self.assertEqual(parsed["project_source"], "field")

    def test_message_envelope_uses_the_scan_root_for_project(self):
        data = {
            "from": "Codex",
            "to": "Claude Code",
            "created_at": "2026-12-10T06:40:00+00:00",
            "task": "issue-28",
            "summary": "Review",
        }
        parsed = author_provenance.parse_json_value(
            data,
            relative=".agent-state/messages/issue-28/envelopes/msg_1.json",
            project_name="demo",
        )
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["agent"], "Codex")
        self.assertEqual(parsed["project"], "demo")
        self.assertEqual(parsed["project_source"], "scan-root")

    def test_outcome_entries_keep_each_author(self):
        data = {
            "schema_version": 1,
            "outcomes": {
                "a": {"agent": "Codex", "task_id": "issue-28", "created_at": "2026-12-10T06:40:00Z"},
                "b": {"agent": "Claude Code", "task_id": "issue-28", "executed_at": "2026-12-10T07:00:00Z"},
            },
        }
        parsed = author_provenance.parse_json_value(data, relative=".agent-state/outcomes.json", project_name="demo")
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["coverage"], "per-entry")
        self.assertEqual(parsed["agents"], ["Codex", "Claude Code"])

    def test_jsonl_receipt(self):
        text = '{"agent": "Codex", "at": "2026-12-10T06:40:00+00:00", "event": "queued"}\n'
        parsed = author_provenance.parse_jsonl(
            text, relative=".agent-state/messages/issue-28/receipts/msg.jsonl", project_name="demo"
        )
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["task"], "issue-28")
        self.assertEqual(parsed["coverage"], "per-entry")

    def test_render_comment_round_trip(self):
        comment = author_provenance.render_comment(
            "Claude Code", "2026-12-10T06:40:00+00:00", "issue-28", "skill-atlas"
        )
        parsed = author_provenance.parse_text(comment + "# Title\n", filename="notes.md")
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["agent"], "Claude Code")


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)
        git(self.project, "init", "-q")
        git(self.project, "config", "user.email", "test@example.invalid")
        git(self.project, "config", "user.name", "Tests")
        (self.project / "README.md").write_text("# test\n", encoding="utf-8")
        git(self.project, "add", "README.md")
        git(self.project, "commit", "-qm", "initial")

    def options(self, **overrides):
        params = dict(
            project=str(self.project),
            path=[],
            agent=None,
            task=None,
            provenance_project=None,
            written_at=None,
            apply=False,
            confirm=False,
            format="json",
        )
        params.update(overrides)
        return argparse.Namespace(**params)

    def test_scope_ignores_ordinary_project_files(self):
        (self.project / "src").mkdir()
        (self.project / "src" / "notes.md").write_text("# unmarked\n", encoding="utf-8")
        state = self.project / ".agent-state"
        state.mkdir()
        (state / "draft.md").write_text("# unmarked\n", encoding="utf-8")
        (state / "Claude_2026-12-10_协作规则.md").write_text("# marked by name\n", encoding="utf-8")
        report = author_provenance.run(self.options())
        paths = {item["path"]: item["status"] for item in report["files"]}
        self.assertEqual(paths[".agent-state/draft.md"], "missing")
        self.assertEqual(paths[".agent-state/Claude_2026-12-10_协作规则.md"], "ok")
        self.assertNotIn("src/notes.md", paths)
        self.assertNotIn("README.md", paths)
        self.assertEqual(report["status"], "review")

    def test_extra_path_and_refuses_escape(self):
        (self.project / "notes").mkdir()
        (self.project / "notes" / "a.md").write_text("# x\n", encoding="utf-8")
        report = author_provenance.run(self.options(path=["notes"]))
        paths = [item["path"] for item in report["files"]]
        self.assertIn("notes/a.md", paths)
        with self.assertRaises(author_provenance.ProvenanceError):
            author_provenance.run(self.options(path=["/etc/passwd"]))
        with self.assertRaises(author_provenance.ProvenanceError):
            author_provenance.run(self.options(path=["../outside.md"]))

    def test_symlink_is_not_followed_or_stamped(self):
        outside = Path(self.temp.name) / "outside.md"
        outside.write_text("secret-token\n", encoding="utf-8")
        state = self.project / ".agent-state"
        state.mkdir()
        (state / "linked.md").symlink_to(outside)
        nested = Path(self.temp.name) / "nested"
        nested.mkdir()
        (nested / "hidden.md").write_text("hidden-secret\n", encoding="utf-8")
        (state / "nested").symlink_to(nested)
        report = author_provenance.run(self.options(
            agent="Codex", task="issue-28", apply=True, confirm=True, written_at="2026-12-10T06:40:00Z",
        ))
        blob = json.dumps(report)
        self.assertNotIn("secret-token", blob)
        self.assertNotIn("hidden-secret", blob)
        self.assertEqual(outside.read_text(encoding="utf-8"), "secret-token\n")
        with self.assertRaises(author_provenance.ProvenanceError):
            author_provenance.run(self.options(path=[".agent-state/linked.md"]))

    def test_apply_requires_confirm_and_does_not_rewrite_json(self):
        state = self.project / ".agent-state"
        state.mkdir()
        note = state / "draft.md"
        note.write_text("# draft\n", encoding="utf-8")
        blob = state / "orphan.json"
        blob.write_text('{"hello": true}\n', encoding="utf-8")
        with self.assertRaises(author_provenance.ProvenanceError):
            author_provenance.run(self.options(agent="Codex", task="issue-28", apply=True))
        self.assertEqual(note.read_text(encoding="utf-8"), "# draft\n")
        preview = author_provenance.run(self.options(
            agent="Codex", task="issue-28", provenance_project="skill-atlas",
            written_at="2026-12-10T06:40:00+00:00",
        ))
        self.assertFalse(preview["apply"])
        self.assertEqual(preview["stamp_preview"]["files"], [".agent-state/draft.md"])
        self.assertEqual(note.read_text(encoding="utf-8"), "# draft\n")
        applied = author_provenance.run(self.options(
            agent="Codex", task="issue-28", provenance_project="skill-atlas",
            written_at="2026-12-10T06:40:00+00:00", apply=True, confirm=True,
        ))
        self.assertEqual(applied["stamped"], [".agent-state/draft.md"])
        stamped = note.read_text(encoding="utf-8")
        self.assertTrue(stamped.startswith("<!-- skill-atlas:provenance\n"))
        self.assertIn("# draft\n", stamped)
        self.assertEqual(blob.read_text(encoding="utf-8"), '{"hello": true}\n')
        again = author_provenance.run(self.options(
            agent="Codex", task="issue-28", apply=True, confirm=True,
            written_at="2026-12-10T06:40:00+00:00",
        ))
        self.assertEqual(again["stamped"], [])
        self.assertEqual(note.read_text(encoding="utf-8"), stamped)
        parsed = author_provenance.parse_text(stamped, filename="draft.md")
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["project"], "skill-atlas")

    def test_stamp_keeps_existing_front_matter_first(self):
        state = self.project / ".agent-state"
        state.mkdir()
        note = state / "rules.md"
        note.write_text("---\nalwaysApply: true\n---\n# Rules\n", encoding="utf-8")
        author_provenance.run(self.options(
            agent="OpenCode", task="issue-28", provenance_project="skill-atlas",
            written_at="2026-12-10T06:40:00Z", apply=True, confirm=True,
        ))
        text = note.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\nalwaysApply: true\n---\n"))
        self.assertIn("agent: OpenCode", text)
        self.assertIn("# Rules\n", text)
        parsed = author_provenance.parse_text(text, filename="rules.md")
        self.assertEqual(parsed["status"], "ok")
        self.assertEqual(parsed["form"], "header")

    def test_partial_header_is_not_rewritten(self):
        state = self.project / ".agent-state"
        state.mkdir()
        note = state / "partial.md"
        original = "<!-- skill-atlas:provenance\nagent: Codex\nwritten_at: 2026-12-10T06:40:00Z\n-->\n# x\n"
        note.write_text(original, encoding="utf-8")
        report = author_provenance.run(self.options(
            agent="Codex", task="issue-28", apply=True, confirm=True,
            written_at="2026-12-10T06:40:00Z",
        ))
        self.assertEqual(note.read_text(encoding="utf-8"), original)
        self.assertEqual(report["counts"]["partial"], 1)
        self.assertEqual(report["stamped"], [])

    def test_message_files_are_recognized_and_request_indexes_are_exempt(self):
        agent_messages.send(argparse.Namespace(
            project=str(self.project), task="issue-28", from_agent="Codex", to="Claude Code",
            summary="Review the camera diff", conclusion="", evidence=[], ttl_hours=24,
            request_id="review-28", reply_to=None, pass_count=None, requires_approval=False,
        ))
        report = author_provenance.run(self.options())
        paths = [item["path"] for item in report["files"]]
        self.assertTrue(any(path.endswith(".json") and "/envelopes/" in path for path in paths))
        self.assertFalse(any("/requests/" in path for path in paths))
        self.assertEqual(report["counts"]["missing"], 0)
        self.assertEqual(report["status"], "clean")

    def test_checkpoint_export_carries_a_header_and_resume_stays_consistent(self):
        export = self.project / "HANDOFF.md"
        web = self.project / ".handoff" / "web"
        written = agent_handoff.run(argparse.Namespace(
            command="checkpoint", project=str(self.project), task="issue-28", agent="Claude Code",
            summary="Camera control", next_action="Review selection", completed=["camera"],
            remaining=["selection"], test_command=None, test_result="not-run",
            export=str(export), web_export=str(web), include_diff=False,
        ))
        self.assertEqual(written["checkpoint"]["provenance"]["agent"], "Claude Code")
        self.assertEqual(written["checkpoint"]["provenance"]["task"], "issue-28")
        text = export.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("<!-- skill-atlas:provenance\n"))
        self.assertIn("agent: Claude Code", text)
        self.assertIn("# Agent handoff — issue-28", text)
        prompt = (web / "WEB_AGENT_PROMPT.md").read_text(encoding="utf-8")
        self.assertTrue(prompt.startswith("<!-- skill-atlas:provenance\n"))
        self.assertIn("agent: `Claude Code`", prompt)
        self.assertIn("not a signature", prompt)
        resumed = agent_handoff.run(argparse.Namespace(command="resume", project=str(self.project), task="issue-28"))
        self.assertEqual(resumed["status"], "checkpoint-consistent")
        report = author_provenance.run(self.options())
        statuses = {item["path"]: item["status"] for item in report["files"]}
        self.assertEqual(statuses["HANDOFF.md"], "ok")
        self.assertEqual(statuses[".handoff/web/HANDOFF.md"], "ok")
        self.assertEqual(statuses[".handoff/web/WEB_AGENT_PROMPT.md"], "ok")
        self.assertNotIn(".handoff/web/PROJECT_TREE.txt", statuses)
        self.assertEqual(report["counts"]["missing"], 0)

    def test_cli_markdown_and_refused_stamp(self):
        state = self.project / ".agent-state"
        state.mkdir()
        (state / "draft.md").write_text("# draft\n", encoding="utf-8")
        args = skill_atlas.parse_args(["provenance", "check", "--project", str(self.project), "--format", "markdown"])
        buf = StringIO()
        with redirect_stdout(buf):
            args.handler(args)
        output = buf.getvalue()
        self.assertIn("# Author provenance", output)
        self.assertIn(".agent-state/draft.md", output)
        self.assertIn("no provenance header or filename prefix", output)
        refused = skill_atlas.parse_args([
            "provenance", "check", "--project", str(self.project),
            "--agent", "Codex", "--task", "issue-28", "--apply",
        ])
        err = StringIO()
        with redirect_stderr(err):
            with self.assertRaises(SystemExit) as raised:
                refused.handler(refused)
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("--apply", err.getvalue())
        self.assertIn("--confirm", err.getvalue())
        self.assertEqual((state / "draft.md").read_text(encoding="utf-8"), "# draft\n")


if __name__ == "__main__":
    unittest.main()
