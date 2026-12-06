from __future__ import annotations

import argparse
import json
import subprocess
import time
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import agent_handoff  # noqa: E402
import skill_atlas  # noqa: E402


def git(directory: Path, *argv: str) -> None:
    subprocess.run(["git", "-C", str(directory), *argv], check=True, stdout=subprocess.PIPE)


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)
        git(self.project, "init", "-q")
        git(self.project, "config", "user.email", "test@example.invalid")
        git(self.project, "config", "user.name", "Tests")
        (self.project / "README.md").write_text("# test\n")
        git(self.project, "add", "README.md")
        git(self.project, "commit", "-qm", "initial")

    def options(self, action="checkpoint", **overrides):
        params = dict(command=action, project=str(self.project), task="issue-28",
                      agent="Codex", summary="Completed basic camera",
                      next_action="Implement selection", completed=["camera"],
                      remaining=["selection"], test_command=None, test_result="not-run",
                      export=None, web_export=None, include_diff=False)
        params.update(overrides)
        return argparse.Namespace(**params)

    def make_remote(self, name="remote.git"):
        temp = tempfile.TemporaryDirectory(prefix="skill-atlas-remote-")
        self.addCleanup(temp.cleanup)
        remote = Path(temp.name) / name
        remote.mkdir()
        git(remote, "init", "--bare", "-q")
        return remote

    def test_checkpoint_exports_web_handoff_bundle(self):
        export = self.project / "web-handoff"
        (self.project / "README.md").write_text("# changed\n", encoding="utf-8")
        written = agent_handoff.run(self.options(web_export=str(export), include_diff=True))
        bundle = written["web_handoff"]
        self.assertTrue(Path(bundle["files"]["prompt"]).is_file())
        self.assertTrue(Path(bundle["files"]["tree"]).is_file())
        self.assertTrue(Path(bundle["files"]["diff"]).is_file())
        prompt = Path(bundle["files"]["prompt"]).read_text(encoding="utf-8")
        self.assertIn("Web Agent Handoff", prompt)
        self.assertIn("Do not claim you edited the local repository", prompt)
        self.assertIn("README.md", Path(bundle["files"]["tree"]).read_text(encoding="utf-8"))

    def test_export_does_not_make_resume_stale(self):
        export = self.project / "HANDOFF.md"
        web = self.project / ".handoff/web"
        agent_handoff.run(self.options(export=str(export), web_export=str(web), include_diff=True))
        resumed = agent_handoff.run(self.options("resume"))
        self.assertEqual(resumed["status"], "checkpoint-consistent")

    def test_checkpoint_exports_portable_handoff(self):
        export = self.project / "HANDOFF.md"
        written = agent_handoff.run(self.options(export=str(export)))
        self.assertTrue(export.is_file())
        text = export.read_text(encoding="utf-8")
        self.assertIn("# Agent handoff — issue-28", text)
        self.assertIn("Implement selection", text)
        self.assertIn("## Next action", text)
        self.assertNotIn("accessToken", text)
        self.assertEqual(written["portable_handoff"], str(export))

    def test_checkpoint_and_resume_are_consistent(self):
        written = agent_handoff.run(self.options())
        self.assertEqual(written["status"], "recorded")
        self.assertTrue(Path(written["history_file"]).exists())
        resumed = agent_handoff.run(self.options("resume"))
        self.assertEqual(resumed["status"], "checkpoint-consistent")
        self.assertEqual(resumed["checkpoint"]["next_action"], "Implement selection")

    def test_resume_detects_changes_without_overwriting(self):
        agent_handoff.run(self.options("handoff"))
        (self.project / "README.md").write_text("# changed\n")
        result = agent_handoff.run(self.options("resume"))
        self.assertEqual(result["status"], "review-required")
        self.assertIn("working_tree_digest", result["changed_fields"])
        self.assertEqual((self.project / "README.md").read_text(), "# changed\n")

    def test_modified_content_with_same_git_status_is_detected(self):
        (self.project / "README.md").write_text("# alpha\n")
        agent_handoff.run(self.options())
        (self.project / "README.md").write_text("# beta\n")
        result = agent_handoff.run(self.options("resume"))
        self.assertEqual(result["status"], "review-required")
        self.assertIn("content_digest", result["changed_fields"])
        self.assertNotIn("working_tree_digest", result["changed_fields"])

    def test_untracked_content_change_is_detected(self):
        path = self.project / "draft.ts"
        path.write_text("console.log(1)\n")
        agent_handoff.run(self.options())
        path.write_text("console.log(12)\n")
        result = agent_handoff.run(self.options("resume"))
        self.assertEqual(result["status"], "review-required")
        self.assertIn("content_digest", result["changed_fields"])

    def test_resume_without_checkpoint_is_read_only(self):
        result = agent_handoff.run(self.options("resume"))
        self.assertEqual(result["status"], "no-checkpoint")
        self.assertFalse((self.project / ".agent-state").exists())

    def test_sync_status_without_upstream_warns(self):
        status = agent_handoff.sync_status(self.project)
        self.assertFalse(status["has_upstream"])
        self.assertTrue(any("no upstream" in warning for warning in status["warnings"]))

    def test_checkpoint_embeds_local_only_warning(self):
        written = agent_handoff.run(self.options())
        sync = written["checkpoint"]["git"]["sync"]
        self.assertFalse(sync["has_upstream"])
        self.assertTrue(written["warnings"])
        resumed = agent_handoff.run(self.options("resume"))
        self.assertTrue(resumed["warnings"])

    def test_sync_status_reports_ahead_after_local_commit(self):
        remote = self.make_remote("remote.git")
        git(self.project, "remote", "add", "origin", str(remote))
        git(self.project, "push", "-q", "-u", "origin", "HEAD")
        (self.project / "README.md").write_text("# ahead\n")
        git(self.project, "add", "README.md")
        git(self.project, "commit", "-qm", "ahead")
        status = agent_handoff.sync_status(self.project)
        self.assertTrue(status["has_upstream"])
        self.assertEqual(status["ahead"], 1)
        self.assertTrue(any("not on the remote" in warning for warning in status["warnings"]))

    def test_sync_status_reports_behind_after_fetch(self):
        remote = self.make_remote("remote-behind.git")
        git(self.project, "remote", "add", "origin", str(remote))
        git(self.project, "push", "-q", "-u", "origin", "HEAD")
        other_temp = tempfile.TemporaryDirectory(prefix="skill-atlas-other-")
        self.addCleanup(other_temp.cleanup)
        other = Path(other_temp.name) / "other"
        subprocess.run(["git", "clone", "-q", str(remote), str(other)], check=True)
        git(other, "config", "user.email", "test@example.invalid")
        git(other, "config", "user.name", "Tests")
        (other / "remote.txt").write_text("remote\n")
        git(other, "add", "remote.txt")
        git(other, "commit", "-qm", "remote change")
        git(other, "push", "-q")
        git(self.project, "fetch", "-q")
        status = agent_handoff.sync_status(self.project)
        self.assertEqual(status["behind"], 1)
        self.assertTrue(any("Remote-tracking" in warning for warning in status["warnings"]))

    def test_sync_status_reports_dirty_and_detached(self):
        (self.project / "README.md").write_text("# dirty\n")
        dirty = agent_handoff.sync_status(self.project)
        self.assertGreater(dirty["dirty"], 0)
        self.assertTrue(any("uncommitted" in warning for warning in dirty["warnings"]))
        git(self.project, "checkout", "--detach", "-q")
        detached = agent_handoff.sync_status(self.project)
        self.assertTrue(detached["detached"])
        self.assertTrue(any("Detached HEAD" in warning for warning in detached["warnings"]))

    def test_sync_report_is_read_only(self):
        before = sorted(str(p) for p in self.project.rglob("*"))
        report = agent_handoff.sync_report(argparse.Namespace(project=str(self.project)))
        after = sorted(str(p) for p in self.project.rglob("*"))
        self.assertEqual(before, after)
        self.assertEqual(report["status"], "ok")
        self.assertIn("warnings", report)

    def notify_options(self, **overrides):
        params = dict(
            project=[],
            registry=None,
            channel="json",
            min_interval=60,
            state=str(self.project.parent / "notify-state.json") if False else str(self.project / "notify-state.json"),
            fetch=False,
            fetch_timeout=10,
            include_dirty=False,
            dirty_min_files=1,
        )
        params.update(overrides)
        return argparse.Namespace(**params)

    def test_sync_notify_dedupes_same_state(self):
        args = self.notify_options(project=[str(self.project)])
        first = agent_handoff.sync_notify(args)
        self.assertEqual(first["status"], "notified")
        self.assertEqual(len(first["notified"]), 1)
        second = agent_handoff.sync_notify(args)
        self.assertEqual(second["status"], "clean")
        self.assertEqual(len(second["suppressed"]), 1)

    def test_sync_notify_clean_pushed_repo_is_silent(self):
        remote = self.make_remote()
        git(self.project, "remote", "add", "origin", str(remote))
        git(self.project, "push", "-q", "-u", "origin", "HEAD")
        args = self.notify_options(project=[str(self.project)], channel="stderr")
        out = StringIO()
        with redirect_stdout(out):
            result = agent_handoff.sync_notify(args)
        self.assertEqual(result["status"], "clean")
        self.assertEqual(out.getvalue(), "")

    def test_sync_notify_includes_linked_worktrees(self):
        worktree_temp = tempfile.TemporaryDirectory(prefix="skill-atlas-wt-")
        self.addCleanup(worktree_temp.cleanup)
        worktree = Path(worktree_temp.name) / "linked"
        git(self.project, "worktree", "add", "-q", "-b", "linked-branch", str(worktree))
        args = self.notify_options(project=[str(self.project)], state=str(Path(worktree_temp.name) / "state.json"))
        result = agent_handoff.sync_notify(args)
        self.assertGreaterEqual(result["checked"], 2)
        paths = {item["path"] for item in result["notified"]}
        self.assertIn(str(self.project.resolve()), paths)
        self.assertIn(str(worktree.resolve()), paths)

    def test_sync_notify_registry_and_requires_targets(self):
        registry = self.project / "registry.json"
        registry.write_text(json.dumps({"projects": [str(self.project)]}))
        args = self.notify_options(project=[], registry=str(registry))
        result = agent_handoff.sync_notify(args)
        self.assertEqual(result["status"], "notified")
        with self.assertRaises(agent_handoff.HandoffError):
            agent_handoff.sync_notify(self.notify_options())

    def test_sync_notify_registry_ignore_rules(self):
        registry = self.project / "registry-ignore.json"
        registry.write_text(json.dumps({
            "projects": [str(self.project)],
            "ignore": [{"path": str(self.project.resolve()), "reason": "local-only worktree"}],
        }))
        result = agent_handoff.sync_notify(self.notify_options(project=[], registry=str(registry),
                                                              state=str(self.project / "ignore-state.json")))
        self.assertEqual(result["status"], "clean")
        self.assertEqual(result["notified"], [])
        self.assertEqual(len(result["ignored"]), 1)
        self.assertEqual(result["ignored"][0]["reason"], "local-only worktree")

    def test_sync_notify_registry_ignore_branch_glob(self):
        registry = self.project / "registry-branch.json"
        registry.write_text(json.dumps({
            "projects": [str(self.project)],
            "ignore": [{"branch": "linked-*"}],
        }))
        worktree_temp = tempfile.TemporaryDirectory(prefix="skill-atlas-wt-ignore-")
        self.addCleanup(worktree_temp.cleanup)
        worktree = Path(worktree_temp.name) / "linked"
        git(self.project, "worktree", "add", "-q", "-b", "linked-ignore", str(worktree))
        result = agent_handoff.sync_notify(self.notify_options(
            project=[], registry=str(registry), state=str(Path(worktree_temp.name) / "state.json")))
        self.assertTrue(any(item["branch"] == "linked-ignore" for item in result["ignored"]))
        self.assertFalse(any(item["branch"] == "linked-ignore" for item in result["notified"]))

    def test_sync_notify_fetch_detects_behind(self):
        remote = self.make_remote()
        git(self.project, "remote", "add", "origin", str(remote))
        git(self.project, "push", "-q", "-u", "origin", "HEAD")
        other_temp = tempfile.TemporaryDirectory(prefix="skill-atlas-other-")
        self.addCleanup(other_temp.cleanup)
        other = Path(other_temp.name) / "other"
        subprocess.run(["git", "clone", "-q", str(remote), str(other)], check=True)
        git(other, "config", "user.email", "test@example.invalid")
        git(other, "config", "user.name", "Tests")
        (other / "remote.txt").write_text("remote\n")
        git(other, "add", "remote.txt")
        git(other, "commit", "-qm", "remote change")
        git(other, "push", "-q")
        state = str(Path(other_temp.name) / "state.json")
        without = agent_handoff.sync_notify(self.notify_options(project=[str(self.project)], state=state))
        self.assertEqual(without["notified"], [])
        with_fetch = agent_handoff.sync_notify(self.notify_options(project=[str(self.project)], state=state, fetch=True))
        self.assertEqual(with_fetch["status"], "notified")
        self.assertTrue(any("behind remote" in warning for item in with_fetch["notified"] for warning in item["warnings"]))

    def test_sync_notify_macos_channel_calls_notifier(self):
        args = self.notify_options(project=[str(self.project)], channel="macos")
        with patch.object(agent_handoff, "_send_macos_notification") as notifier:
            result = agent_handoff.sync_notify(args)
        self.assertEqual(result["status"], "notified")
        notifier.assert_called_once()

    def test_sync_notify_test_notification(self):
        args = self.notify_options(project=[], channel="macos", test_notification=True,
                                   log=str(self.project / "notify.log"))
        with patch.object(agent_handoff, "_send_macos_notification") as notifier:
            result = agent_handoff.sync_notify(args)
        self.assertEqual(result["status"], "test-notification")
        notifier.assert_called_once()
        self.assertTrue((self.project / "notify.log").exists())

    def test_sync_notify_idle_suppression(self):
        args = self.notify_options(project=[str(self.project)], idle_minutes=15,
                                   log=str(self.project / "notify.log"))
        with patch.object(agent_handoff, "_recent_activity", return_value=__import__("time").time()):
            result = agent_handoff.sync_notify(args)
        self.assertEqual(result["status"], "clean")
        self.assertTrue(any(item.get("reason") == "recent activity" for item in result["suppressed"]))
        with patch.object(agent_handoff, "_recent_activity", return_value=__import__("time").time() - 3600):
            result = agent_handoff.sync_notify(self.notify_options(
                project=[str(self.project)], idle_minutes=15,
                log=str(self.project / "notify2.log")))
        self.assertEqual(result["status"], "notified")

    def test_sync_summary_suggests_commit(self):
        for index in range(22):
            (self.project / f"dirty-{index}.txt").write_text("x\n")
        summary = agent_handoff.sync_summary(self.project)
        self.assertEqual(summary["dirty"], 22)
        self.assertTrue(summary["commit_suggested"])
        self.assertTrue(summary["checkpoint_suggested"])
        self.assertIn("22 dirty", summary["summary"])

    def test_sync_notify_dirty_threshold(self):
        remote = self.make_remote()
        git(self.project, "remote", "add", "origin", str(remote))
        git(self.project, "push", "-q", "-u", "origin", "HEAD")
        (self.project / "dirty-a.txt").write_text("a\n")
        (self.project / "dirty-b.txt").write_text("b\n")
        low = self.notify_options(project=[str(self.project)], include_dirty=True,
                                  dirty_min_files=5, state=str(self.project / "dirty-low.json"),
                                  log=str(self.project / "dirty-low.log"))
        result = agent_handoff.sync_notify(low)
        self.assertEqual(result["notified"], [])
        high = self.notify_options(project=[str(self.project)], include_dirty=True,
                                   dirty_min_files=2, state=str(self.project / "dirty-high.json"),
                                   log=str(self.project / "dirty-high.log"))
        result = agent_handoff.sync_notify(high)
        self.assertEqual(result["status"], "notified")
        self.assertTrue(any("uncommitted" in warning for item in result["notified"] for warning in item["warnings"]))

    def test_sync_notify_forced_digest_while_active(self):
        status = agent_handoff.sync_status(Path(self.project))
        key = "|".join(str(status[field]) for field in
                       ("branch", "commit", "ahead", "behind", "has_upstream", "detached"))
        key = f"{Path(self.project).resolve()}|{key}"
        state = self.project / "digest-state.json"
        now = time.time()
        state.write_text(json.dumps({str(Path(self.project).resolve()): {
            "key": key, "first_seen_at": now - 300 * 60, "notified_at": now - 3600,
        }}))
        args = self.notify_options(project=[str(self.project)], idle_minutes=30,
                                   force_after_minutes=240, state=str(state),
                                   log=str(self.project / "digest.log"))
        with patch.object(agent_handoff, "_recent_activity", return_value=now):
            result = agent_handoff.sync_notify(args)
        self.assertEqual(result["status"], "notified")
        saved = json.loads(state.read_text())[str(Path(self.project).resolve())]
        self.assertGreater(saved["first_seen_at"], now - 60)

    def test_sync_notify_writes_log(self):
        log = self.project / "notify.log"
        args = self.notify_options(project=[str(self.project)], log=str(log))
        agent_handoff.sync_notify(args)
        self.assertTrue(log.exists())
        self.assertIn(str(self.project.resolve()), log.read_text())

    def test_sync_notify_cli_wiring(self):
        args = skill_atlas.parse_args(
            ["sync", "notify", "--project", str(self.project), "--channel", "json",
             "--state", str(self.project / "cli-state.json")]
        )
        out = StringIO()
        with redirect_stdout(out):
            args.handler(args)
        result = json.loads(out.getvalue())
        self.assertEqual(result["status"], "notified")

    def test_rejects_unsafe_task_identifier(self):
        with self.assertRaises(agent_handoff.HandoffError):
            agent_handoff.run(self.options(task="../secrets"))

    def test_cannot_claim_passed_test_without_command(self):
        with self.assertRaises(agent_handoff.HandoffError):
            agent_handoff.run(self.options(test_result="passed"))

    def test_multiple_agents_create_history(self):
        agent_handoff.run(self.options())
        agent_handoff.run(self.options("handoff", agent="OpenCode", next_action="Review final build"))
        entries = list((self.project / ".agent-state/history/issue-28").glob("*.json"))
        self.assertEqual(len(entries), 2)
        self.assertEqual(agent_handoff.run(self.options("resume"))["checkpoint"]["agent"], "OpenCode")


if __name__ == "__main__":
    unittest.main()
