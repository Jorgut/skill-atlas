from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import agent_handoff  # noqa: E402


def git(directory: Path, *argv: str) -> str:
    result = subprocess.run(["git", "-C", str(directory), *argv],
                            check=True, capture_output=True, text=True)
    return result.stdout.strip()


class MirrorFixture(unittest.TestCase):
    """A project pushed to a bare ``backup`` remote without upstream tracking."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project = self.root / "project"
        self.project.mkdir()
        git(self.project, "init", "-q", "-b", "main")
        git(self.project, "config", "user.email", "test@example.invalid")
        git(self.project, "config", "user.name", "Tests")
        (self.project / "file.txt").write_text("one\n")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-qm", "initial")
        self.mirror = self.root / "backup.git"
        self.mirror.mkdir()
        git(self.mirror, "init", "--bare", "-q")
        git(self.project, "remote", "add", "backup", str(self.mirror))
        self.push_to_mirror()

    def push_to_mirror(self) -> None:
        git(self.project, "push", "-q", "backup", "main:main")
        git(self.project, "fetch", "-q", "backup")

    def commit(self, text: str, name: str = "file.txt") -> None:
        (self.project / name).write_text(text + "\n")
        git(self.project, "add", "-A")
        git(self.project, "commit", "-qm", text)

    def mirror_commit(self, text: str) -> None:
        other = self.root / "other"
        if not other.exists():
            git(self.root, "clone", "-q", str(self.mirror), str(other))
            git(other, "config", "user.email", "test@example.invalid")
            git(other, "config", "user.name", "Tests")
        git(other, "checkout", "-q", "-B", "main", "origin/main")
        (other / "remote.txt").write_text(text + "\n")
        git(other, "add", "-A")
        git(other, "commit", "-qm", text)
        git(other, "push", "-q", "origin", "main:main")
        git(self.project, "fetch", "-q", "backup")

    def status(self, mirrors: tuple[str, ...] = ("backup",)) -> dict:
        return agent_handoff.sync_status(self.project, mirror_remotes=mirrors)


class MirrorStatusTests(MirrorFixture):
    def test_mirrored_branch_is_not_a_warning(self):
        status = self.status()
        self.assertEqual(status["mirror"]["state"], "in-sync")
        self.assertEqual(status["mirror"]["using"], "backup")
        self.assertEqual(status["warnings"], [])
        # The fix reports evidence; it must not invent a Git tracking branch.
        self.assertFalse(status["has_upstream"])

    def test_mirror_behind_reports_local_only_commits(self):
        self.commit("second")
        status = self.status()
        self.assertEqual(status["mirror"]["state"], "mirror-behind")
        self.assertEqual(status["mirror"]["local_only_commits"], 1)
        self.assertIn("not on the backup remote 'backup'", " ".join(status["warnings"]))

    def test_mirror_ahead_is_reported(self):
        self.mirror_commit("remote work")
        status = self.status()
        self.assertEqual(status["mirror"]["state"], "mirror-ahead")
        self.assertEqual(status["mirror"]["mirror_only_commits"], 1)
        self.assertIn("not on this branch", " ".join(status["warnings"]))

    def test_diverged_is_reported(self):
        self.mirror_commit("remote work")
        self.commit("local work")
        status = self.status()
        self.assertEqual(status["mirror"]["state"], "diverged")
        self.assertIn("diverged", " ".join(status["warnings"]))

    def test_missing_mirror_branch_falls_back_to_no_upstream(self):
        spare = self.root / "spare.git"
        spare.mkdir()
        git(spare, "init", "--bare", "-q")
        git(self.project, "remote", "add", "spare", str(spare))
        status = self.status(("spare",))
        self.assertEqual(status["mirror"]["state"], "not-mirrored")
        self.assertIn("no upstream", " ".join(status["warnings"]))

    def test_no_mirror_configured_keeps_previous_behaviour(self):
        status = self.status(())
        self.assertEqual(status["mirror"]["state"], "not-configured")
        self.assertIn("no upstream", " ".join(status["warnings"]))

    def test_notes_state_the_fetch_limitation(self):
        status = self.status()
        self.assertTrue(status["mirror"]["based_on_last_fetch"])
        self.assertTrue(any("last fetch" in note for note in status["notes"]))


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "registry.json"

    def test_registry_reads_mirror_remotes(self):
        self.path.write_text(json.dumps({"projects": ["/tmp/a"],
                                         "mirror_remotes": ["backup", "private"]}))
        projects, ignore, mirrors = agent_handoff.load_registry_data(self.path)
        self.assertEqual([str(p) for p in projects], ["/tmp/a"])
        self.assertEqual(ignore, [])
        self.assertEqual(mirrors, ["backup", "private"])

    def test_ignore_rules_and_mirrors_share_one_loader(self):
        self.path.write_text(json.dumps({
            "projects": ["/tmp/a"],
            "ignore": [{"branch": "android/*", "reason": "local-only"}],
            "mirror_remotes": ["backup"],
        }))
        projects, ignore, mirrors = agent_handoff.load_registry_data(self.path)
        self.assertEqual([str(p) for p in projects], ["/tmp/a"])
        self.assertEqual(ignore[0]["branch"], "android/*")
        self.assertEqual(ignore[0]["reason"], "local-only")
        self.assertEqual(mirrors, ["backup"])

    def test_bare_list_has_no_mirrors(self):
        self.path.write_text(json.dumps(["/tmp/a"]))
        projects, ignore, mirrors = agent_handoff.load_registry_data(self.path)
        self.assertEqual([str(p) for p in projects], ["/tmp/a"])
        self.assertEqual(ignore, [])
        self.assertEqual(mirrors, [])

    def test_invalid_mirror_name_is_rejected(self):
        self.path.write_text(json.dumps({"projects": ["/tmp/a"],
                                         "mirror_remotes": ["../escape"]}))
        with self.assertRaises(agent_handoff.HandoffError):
            agent_handoff.load_registry_data(self.path)

    def test_mirror_list_must_be_strings(self):
        self.path.write_text(json.dumps({"projects": ["/tmp/a"], "mirror_remotes": [1]}))
        with self.assertRaises(agent_handoff.HandoffError):
            agent_handoff.load_registry_data(self.path)


class NotifyTests(MirrorFixture):
    def notify(self, **overrides) -> dict:
        params = dict(project=[str(self.project)], registry=None, channel="json",
                      min_interval=0, state=str(self.root / "state.json"), fetch=False,
                      fetch_timeout=10, include_dirty=False, dirty_min_files=1,
                      mirror_remote=["backup"])
        params.update(overrides)
        return agent_handoff.sync_notify(argparse.Namespace(**params))

    def test_mirrored_repo_stays_silent(self):
        result = self.notify()
        self.assertEqual(result["status"], "clean")
        self.assertEqual(result["notified"], [])

    def test_behind_mirror_reports_backup_gap(self):
        self.commit("second")
        result = self.notify()
        self.assertEqual(result["status"], "notified")
        self.assertIn("1 not in backup", result["notified"][0]["warnings"])

    def test_registry_mirror_remotes_apply(self):
        registry = self.root / "registry.json"
        registry.write_text(json.dumps({"projects": [str(self.project)],
                                        "mirror_remotes": ["backup"]}))
        result = self.notify(project=[], registry=str(registry), mirror_remote=[])
        self.assertEqual(result["status"], "clean")


class SummaryTests(MirrorFixture):
    def test_mirrored_branch_does_not_suggest_a_checkpoint(self):
        summary = agent_handoff.sync_summary(self.project, mirror_remotes=("backup",))
        self.assertFalse(summary["checkpoint_suggested"])
        self.assertIn("backup in-sync", summary["summary"])
        self.assertEqual(summary["actions"], ["Working tree and branch are clean."])

    def test_behind_mirror_suggests_action(self):
        self.commit("second")
        summary = agent_handoff.sync_summary(self.project, mirror_remotes=("backup",))
        self.assertTrue(summary["checkpoint_suggested"])
        self.assertIn("backup", summary["actions"][0])


class NotificationFormatTests(unittest.TestCase):
    def item(self, branch: str, project: str = "/x/FlowCue-Development",
             warnings: tuple[str, ...] = ("no upstream",)) -> dict:
        return {"path": f"/x/FlowCue-Worktrees/{branch}", "project": project,
                "branch": branch, "has_upstream": False, "ahead": 0, "behind": 0,
                "detached": False, "mirror": "not-configured", "mirror_remote": None,
                "warnings": list(warnings)}

    def test_two_entries_fit_and_do_not_repeat_the_directory_name(self):
        _, subtitle, body = agent_handoff._compact_notification(
            [self.item("android/mvp"), self.item("feat/device-tokens")])
        self.assertLessEqual(len(body), agent_handoff.MAX_NOTIFICATION_BODY)
        self.assertNotIn("android · android/mvp", body)
        self.assertIn("android/mvp: no upstream", body)
        self.assertIn("feat/device-tokens: no upstream", body)
        self.assertEqual(subtitle, "2 repository issues")

    def test_many_entries_collapse(self):
        items = [self.item(name) for name in
                 ("a/one", "b/two", "c/three", "d/four")]
        _, _, body = agent_handoff._compact_notification(items)
        self.assertIn("+2 more", body)
        self.assertLessEqual(len(body), agent_handoff.MAX_NOTIFICATION_BODY)

    def test_multiple_projects_add_a_project_label(self):
        items = [self.item("main", project="/x/Alpha"),
                 self.item("main", project="/x/Beta")]
        _, _, body = agent_handoff._compact_notification(items)
        self.assertIn("Alpha", body)
        self.assertIn("Beta", body)


class CliTests(MirrorFixture):
    def test_status_cli_reports_mirror_json(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/skill_atlas.py"), "sync", "status",
             "--project", str(self.project), "--mirror-remote", "backup", "--format", "json"],
            capture_output=True, text=True, check=True,
        )
        data = json.loads(result.stdout)
        self.assertEqual(data["git"]["mirror"]["state"], "in-sync")
        self.assertEqual(data["warnings"], [])

    def test_summary_cli_mentions_mirror(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/skill_atlas.py"), "sync", "summary",
             "--project", str(self.project), "--mirror-remote", "backup"],
            capture_output=True, text=True, check=True,
        )
        self.assertIn("mirror: backup (in-sync)", result.stdout)


if __name__ == "__main__":
    unittest.main()
