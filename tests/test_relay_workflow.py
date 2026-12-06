from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "skill_atlas.py"

APP = '''def add(a, b):
    return a - b


def divide(a, b):
    if b == 0:
        return 0
    return a / b
'''

TESTS = '''import unittest
from app import add, divide


class AppTests(unittest.TestCase):
    def test_add(self):
        self.assertEqual(add(2, 3), 5)

    def test_divide_by_zero(self):
        with self.assertRaises(ValueError):
            divide(1, 0)

    def test_divide(self):
        self.assertEqual(divide(10, 2), 5)


if __name__ == "__main__":
    unittest.main()
'''


def git(directory: Path, *argv: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(directory), *argv], check=True, capture_output=True, text=True
    )


class RelayWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="skill-atlas-relay-")
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name)
        git(self.project, "init", "-q")
        git(self.project, "config", "user.email", "relay@example.invalid")
        git(self.project, "config", "user.name", "Relay Tests")
        (self.project / "app.py").write_text(APP, encoding="utf-8")
        (self.project / "test_app.py").write_text(TESTS, encoding="utf-8")
        git(self.project, "add", "app.py", "test_app.py")
        git(self.project, "commit", "-qm", "initial calculator")

    def invoke(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(CLI), *args],
            cwd=self.project,
            capture_output=True,
            text=True,
        )

    def json_result(self, result: subprocess.CompletedProcess) -> dict:
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def unittest_result(self) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "unittest", "-q"],
            cwd=self.project,
            capture_output=True,
            text=True,
        )

    def test_full_relay_workflow(self) -> None:
        # 1. The fixture starts with two real failures.
        self.assertNotEqual(self.unittest_result().returncode, 0)

        # 2. Agent A leases the task and makes a partial fix.
        lease = self.json_result(self.invoke(
            "task", "lease", "acquire",
            "--project", ".", "--task", "calc-fix", "--agent", "Codex",
            "--ttl-minutes", "60", "--format", "json",
        ))
        self.assertEqual(lease["status"], "acquired")
        self.assertEqual(lease["agent"], "Codex")
        app = (self.project / "app.py").read_text(encoding="utf-8")
        (self.project / "app.py").write_text(app.replace("return a - b", "return a + b"), encoding="utf-8")
        self.assertEqual(self.unittest_result().returncode, 1)

        # 3. Checkpoint + a reviewable web-agent bundle.
        checkpoint = self.json_result(self.invoke(
            "checkpoint",
            "--project", ".", "--task", "calc-fix", "--agent", "Codex",
            "--summary", "Fixed add; divide-by-zero still wrong",
            "--next-action", "Make divide raise ValueError",
            "--remaining", "divide-by-zero",
            "--test-command", "python3 -m unittest", "--test-result", "failed",
            "--web-export", "web-handoff", "--include-diff",
            "--export", "HANDOFF.md", "--format", "json",
        ))
        bundle = checkpoint["web_handoff"]
        def local(path: str) -> Path:
            candidate = Path(path)
            return candidate if candidate.is_absolute() else self.project / candidate

        for key in ("handoff", "prompt", "tree", "diff"):
            self.assertTrue(local(bundle["files"][key]).is_file(), key)
        self.assertIn("Web Agent Handoff", local(bundle["files"]["prompt"]).read_text(encoding="utf-8"))

        # 4. Simulate a web agent's returned patch (the human applies it).
        app = (self.project / "app.py").read_text(encoding="utf-8")
        (self.project / "app.py").write_text(
            app.replace("    if b == 0:\n        return 0", "    if b == 0:\n        raise ValueError(\"cannot divide by zero\")"),
            encoding="utf-8",
        )
        self.assertEqual(self.unittest_result().returncode, 0)
        git(self.project, "add", "app.py")
        git(self.project, "commit", "-qm", "apply web-agent patch")

        # 5. Hand off to Claude Code and verify read-only resume.
        handoff = self.json_result(self.invoke(
            "handoff",
            "--project", ".", "--task", "calc-fix", "--agent", "Claude Code",
            "--summary", "Web patch applied; tests pass",
            "--completed", "add fixed",
            "--completed", "divide-by-zero raises ValueError",
            "--next-action", "Review and close",
            "--test-command", "python3 -m unittest", "--test-result", "passed",
            "--export", "HANDOFF.md", "--web-export", "web-handoff",
            "--format", "json",
        ))
        portable = Path(handoff["portable_handoff"])
        self.assertTrue((portable if portable.is_absolute() else self.project / portable).is_file())
        resume = self.json_result(self.invoke(
            "resume", "--project", ".", "--task", "calc-fix", "--format", "json"
        ))
        self.assertEqual(resume["status"], "checkpoint-consistent", resume.get("changed_fields"))

        # 6. Release the old lease and pass ownership to the next agent.
        released = self.json_result(self.invoke(
            "task", "lease", "release", "--project", ".", "--task", "calc-fix",
            "--agent", "Codex", "--format", "json",
        ))
        self.assertEqual(released["status"], "released")
        acquired = self.json_result(self.invoke(
            "task", "lease", "acquire", "--project", ".", "--task", "calc-fix",
            "--agent", "Claude Code", "--ttl-minutes", "60", "--format", "json",
        ))
        self.assertEqual(acquired["status"], "acquired")
        self.assertEqual(acquired["agent"], "Claude Code")


if __name__ == "__main__":
    unittest.main()
