from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import host_hook_guard  # noqa: E402


class HostHookGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / "home"
        (self.home / ".codex" / "skills").mkdir(parents=True)
        (self.home / ".agents" / "skills").mkdir(parents=True)
        self.roots = host_hook_guard.skill_roots(self.home, {})
        self.cwd = self.home

    def bash(self, command):
        return host_hook_guard.evaluate({
            "hook_event_name": "PreToolUse", "tool_name": "Bash",
            "tool_input": {"command": command}, "cwd": str(self.cwd),
        }, self.roots, home=self.home, cwd=self.cwd)

    def test_skill_roots_include_the_temp_home_roots(self):
        self.assertIn((self.home / ".codex" / "skills").resolve(), self.roots)
        self.assertIn((self.home / ".agents" / "skills").resolve(), self.roots)

    def test_read_only_command_is_allowed(self):
        result = self.bash("ls -la ~/.codex/skills")
        self.assertEqual(result["action"], "allow")

    def test_copy_into_skill_root_is_blocked(self):
        result = self.bash("cp -R /tmp/candidate ~/.codex/skills/new-skill")
        self.assertEqual(result["action"], "deny")
        self.assertEqual(result["rule"], "write-command")

    def test_relative_path_in_cwd_is_blocked(self):
        result = self.bash("mv candidate .codex/skills/new-skill")
        self.assertEqual(result["action"], "deny")

    def test_shell_redirect_into_skill_root_is_blocked(self):
        result = self.bash("echo hello > ~/.codex/skills/new-skill/SKILL.md")
        self.assertEqual(result["action"], "deny")
        self.assertEqual(result["rule"], "shell-redirection")

    def test_implicit_skills_add_is_blocked(self):
        result = self.bash("npx skills add some-owner/some-skill")
        self.assertEqual(result["action"], "deny")
        self.assertEqual(result["rule"], "implicit-install")

    def test_explicit_quarantine_approve_is_allowed(self):
        result = self.bash(
            "python3 scripts/skill_atlas.py quarantine approve --name example "
            "--dest ~/.agents/skills --by \"A Person\" --confirm --accept-review")
        self.assertEqual(result["action"], "allow")
        self.assertEqual(result["rule"], "quarantine-approve-allow")

    def test_quarantine_approve_without_confirmation_is_not_allowed(self):
        result = self.bash(
            "python3 scripts/skill_atlas.py quarantine approve --name example "
            "--dest ~/.agents/skills --by \"A Person\"")
        self.assertEqual(result["action"], "deny")

    def test_edit_of_skill_file_is_blocked(self):
        result = host_hook_guard.evaluate({
            "hook_event_name": "PreToolUse", "tool_name": "Edit",
            "tool_input": {"file_path": str(self.home / ".codex/skills/x/SKILL.md")},
        }, self.roots, home=self.home, cwd=self.cwd)
        self.assertEqual(result["action"], "deny")
        self.assertEqual(result["rule"], "direct-write-tool")

    def test_apply_patch_to_skill_file_is_blocked(self):
        result = host_hook_guard.evaluate({
            "hook_event_name": "PreToolUse", "tool_name": "apply_patch",
            "tool_input": {"command": "*** Begin Patch\n*** Update File: "
                                       + str(self.home / ".codex/skills/x/SKILL.md")},
        }, self.roots, home=self.home, cwd=self.cwd)
        self.assertEqual(result["action"], "deny")

    def test_write_outside_skill_root_is_allowed(self):
        result = host_hook_guard.evaluate({
            "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_input": {"file_path": str(self.home / "notes.txt")},
        }, self.roots, home=self.home, cwd=self.cwd)
        self.assertEqual(result["action"], "allow")

    def test_non_pretooluse_event_is_not_handled(self):
        result = host_hook_guard.evaluate({
            "hook_event_name": "PostToolUse", "tool_name": "Bash",
            "tool_input": {"command": "cp x ~/.codex/skills/y"},
        }, self.roots, home=self.home, cwd=self.cwd)
        self.assertEqual(result["action"], "allow")

    def test_warn_response_does_not_deny(self):
        result = self.bash("cp -R /tmp/candidate ~/.codex/skills/new-skill")
        response = host_hook_guard.hook_response(result, "warn")
        self.assertIn("systemMessage", response)
        self.assertNotIn("permissionDecision", json.dumps(response))

    def test_block_response_uses_pretooluse_deny_shape(self):
        result = self.bash("cp -R /tmp/candidate ~/.codex/skills/new-skill")
        response = host_hook_guard.hook_response(result, "block")
        out = response["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertEqual(out["permissionDecision"], "deny")

    def test_cli_block_mode_emits_json_and_private_log(self):
        state = Path(self.temp.name) / "state"
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash",
                   "tool_input": {"command": "cp -R /tmp/candidate ~/.codex/skills/new-skill --token topsecret"}}
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "host_hook_guard.py"),
             "--mode", "block", "--home", str(self.home), "--state-dir", str(state)],
            input=json.dumps(payload), text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        response = json.loads(proc.stdout)
        self.assertEqual(response["hookSpecificOutput"]["permissionDecision"], "deny")
        log = (state / "host-hook-events.jsonl").read_text()
        self.assertNotIn("topsecret", log)
        self.assertIn("write-command", log)

    def test_cli_invalid_json_fails_closed_in_block_mode(self):
        state = Path(self.temp.name) / "state"
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "host_hook_guard.py"),
             "--mode", "block", "--home", str(self.home), "--state-dir", str(state)],
            input="{not json", text=True, capture_output=True)
        response = json.loads(proc.stdout)
        self.assertEqual(response["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("invalid-payload", proc.stdout)

    def test_print_config_is_valid_and_has_a_pretooluse_hook(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "host_hook_guard.py"), "--mode", "warn", "--print-config", "codex"],
            text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        hook = data["hooks"]["PreToolUse"][0]["hooks"][0]
        self.assertIn("host_hook_guard.py", hook["command"])
        self.assertIn("--mode warn", hook["command"])


if __name__ == "__main__":
    unittest.main()
