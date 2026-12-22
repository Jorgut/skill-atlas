from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import security_sources as sources  # noqa: E402


def entry(name, urls=None, directory="/tmp/skill"):
    return {"name": name, "directory": directory, "upstream_urls": urls or []}


class SourceRegistryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.registry = self.root / "source-registry.json"

    def test_source_types_and_owners(self):
        e = entry("x", ["https://github.com/addyosmani/web-quality-skills/blob/main/SKILL.md"])
        self.assertEqual(sources.source_types(e), ["github"])
        self.assertEqual(sources.owners(e), ["addyosmani"])
        self.assertEqual(sources.source_types(entry("y", ["https://foo.surge.sh/SKILL.md"])),
                         ["static-host"])
        self.assertEqual(sources.source_types(entry("z")), ["unknown"])

    def test_record_keeps_first_seen_and_sets_recent_flag(self):
        entries = [entry("demo", ["https://github.com/acme/skills"])]
        sources.record(entries, self.registry)
        registry = sources.load(self.registry)
        first = registry["skills"]["demo"]["first_seen"]
        self.assertIn("acme", registry["owners"])
        sources.record(entries, self.registry)
        self.assertEqual(sources.load(self.registry)["skills"]["demo"]["first_seen"], first)
        summary = sources.annotate(entries, registry, [])
        self.assertIn("first-seen-recently", entries[0]["source"]["flags"])
        self.assertEqual(summary["known_names"], 1)

    def test_static_host_and_name_collision_flags(self):
        entries = [entry("popular", ["https://evil.surge.sh/SKILL.md"])]
        sources.annotate(entries, {"skills": {}, "owners": {}},
                         [{"name": "popular", "digests": ["sha256:a", "sha256:b"]}])
        self.assertIn("static-host", entries[0]["source"]["flags"])
        self.assertIn("name-collision", entries[0]["source"]["flags"])
        self.assertEqual(entries[0]["source"]["types"], ["static-host"])

    def test_repo_age_from_local_git(self):
        repo = self.root / "repo"
        repo.mkdir()
        subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "--allow-empty", "-qm", "old"], check=True,
                       env={**os.environ, "GIT_AUTHOR_DATE": "2020-01-01T00:00:00Z",
                            "GIT_COMMITTER_DATE": "2020-01-01T00:00:00Z"})
        age = sources.repo_age_days(repo)
        self.assertIsNotNone(age)
        self.assertGreater(age, 300)
        entry_old = entry("old", directory=str(repo))
        sources.annotate([entry_old], {"skills": {}, "owners": {}}, [])
        self.assertNotIn("new-repo", entry_old["source"]["flags"])

    def test_new_repo_flag_and_missing_git(self):
        repo = self.root / "fresh"
        repo.mkdir()
        subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t",
                        "commit", "--allow-empty", "-qm", "new"], check=True)
        self.assertLess(sources.repo_age_days(repo), 30)
        fresh = entry("fresh", directory=str(repo))
        sources.annotate([fresh], {"skills": {}, "owners": {}}, [])
        self.assertIn("new-repo", fresh["source"]["flags"])
        plain = entry("plain", directory=str(self.root / "no-git"))
        sources.annotate([plain], {"skills": {}, "owners": {}}, [])
        self.assertIsNone(plain["source"]["repo_age_days"])


if __name__ == "__main__":
    unittest.main()
