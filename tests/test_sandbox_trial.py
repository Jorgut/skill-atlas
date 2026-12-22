from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import sandbox_trial  # noqa: E402


class SandboxTrialTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.candidate = Path(self.temp.name) / "candidate"
        self.candidate.mkdir()
        (self.candidate / "SKILL.md").write_text("# demo\n")
        (self.candidate / "probe.py").write_text("print('hi')\n")

    def plan(self, **kwargs):
        return sandbox_trial.build_plan(self.candidate, "python3 /candidate/probe.py", **kwargs)

    def test_plan_records_candidate_and_isolation_defaults(self):
        plan = self.plan()
        self.assertEqual(plan["status"], "plan")
        self.assertFalse(plan["applied"])
        self.assertTrue(plan["confirmation_required"])
        self.assertEqual(plan["isolation"]["network"], "none")
        self.assertEqual(plan["isolation"]["user"], "65534:65534")
        self.assertFalse(plan["isolation"]["host_home_mounted"])
        self.assertFalse(plan["isolation"]["host_docker_socket_mounted"])
        self.assertTrue(plan["candidate"]["digest"].startswith("sha256:"))
        self.assertEqual(plan["candidate"]["file_count"], 2)

    def test_docker_argv_has_strict_isolation_flags(self):
        argv = sandbox_trial.docker_argv(self.plan(), "test-name")
        joined = " ".join(argv)
        self.assertEqual(argv[:3], ["docker", "run", "--rm"])
        for need in ("--network none", "--read-only", "--cap-drop ALL",
                     "--security-opt no-new-privileges", "--pids-limit 64",
                     "--memory 256m", "--cpus 0.5", "--user 65534:65534"):
            self.assertIn(need, joined)
        self.assertIn("type=bind,source=" + str(self.candidate.resolve()), joined)
        self.assertIn("target=/candidate,readonly", joined)
        self.assertIn("--workdir /work", joined)
        self.assertIn("--pull never", joined)
        self.assertNotIn("--privileged", argv)
        self.assertNotIn("docker.sock", joined)

    def test_plan_needs_an_explicit_command(self):
        with self.assertRaises(sandbox_trial.SandboxTrialError):
            sandbox_trial.build_plan(self.candidate, "")

    def test_timeout_is_bounded(self):
        with self.assertRaises(sandbox_trial.SandboxTrialError):
            sandbox_trial.build_plan(self.candidate, "true", timeout_seconds=0)
        with self.assertRaises(sandbox_trial.SandboxTrialError):
            sandbox_trial.build_plan(self.candidate, "true", timeout_seconds=301)

    def test_plan_rejects_a_comma_in_candidate_path(self):
        odd = Path(self.temp.name) / "a,b"
        odd.mkdir()
        (odd / "SKILL.md").write_text("# demo\n")
        with self.assertRaises(sandbox_trial.SandboxTrialError):
            sandbox_trial.build_plan(odd, "true")

    def test_run_requires_confirm_and_by(self):
        with self.assertRaises(sandbox_trial.SandboxTrialError):
            sandbox_trial.run_trial(self.plan())
        with self.assertRaises(sandbox_trial.SandboxTrialError):
            sandbox_trial.run_trial(self.plan(), confirm=True, by="")

    def test_run_rechecks_candidate_digest(self):
        plan = self.plan()
        (self.candidate / "probe.py").write_text("print('changed')\n")
        with self.assertRaises(sandbox_trial.SandboxTrialError):
            sandbox_trial.run_trial(plan, confirm=True, by="tester")

    def test_run_without_docker_is_refused(self):
        plan = self.plan()
        with mock.patch("sandbox_trial.shutil.which", return_value=None):
            with self.assertRaises(sandbox_trial.SandboxTrialError):
                sandbox_trial.run_trial(plan, confirm=True, by="tester")

    def test_captured_text_is_hashed_and_truncated(self):
        result = sandbox_trial._captured("x" * (sandbox_trial.MAX_CAPTURE_BYTES + 5))
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["text"]), sandbox_trial.MAX_CAPTURE_BYTES)
        self.assertEqual(result["bytes"], sandbox_trial.MAX_CAPTURE_BYTES + 5)

    def test_successful_mock_run_records_and_writes_file(self):
        plan = self.plan()
        state = Path(self.temp.name) / "state"

        class FakeProc:
            returncode = 0

            def communicate(self, timeout=None):
                return ("\n".join(["uid 65534", "network blocked"]), "")

        with mock.patch("sandbox_trial.shutil.which", return_value="/usr/bin/docker"), \
             mock.patch("sandbox_trial.subprocess.Popen", return_value=FakeProc()) as popen, \
             mock.patch("sandbox_trial.subprocess.run") as run:
            result = sandbox_trial.run_trial(plan, confirm=True, by="tester", state_dir=state)
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["exit_code"], 0)
        self.assertIn("uid 65534", result["stdout"]["text"])
        self.assertTrue(Path(result["record_path"]).exists())
        self.assertIn("--network", popen.call_args.args[0])
        self.assertIn("rm", " ".join(run.call_args.args[0]))

    def test_cli_plan_json(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "skill_atlas.py"),
             "security", "sandbox", "plan", "--path", str(self.candidate),
             "--command", "python3 /candidate/probe.py", "--format", "json"],
            text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["status"], "plan")
        self.assertEqual(data["isolation"]["network"], "none")

    def test_cli_run_without_confirm_exits_two(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "skill_atlas.py"),
             "security", "sandbox", "run", "--path", str(self.candidate),
             "--command", "true", "--format", "json"],
            text=True, capture_output=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("--confirm", proc.stderr)

    def test_trace_plan_wraps_the_command_with_strace(self):
        plan = sandbox_trial.build_plan(self.candidate, "python3 /candidate/probe.py", trace=True)
        self.assertTrue(plan["trace"])
        self.assertIn("strace", plan["isolation"]["trace"])
        argv = sandbox_trial.docker_argv(plan, "test-name")
        self.assertIn("strace -f -qq -e trace=execve,socket,connect", argv[-1])
        self.assertIn("__SKILL_ATLAS_TRACE__", argv[-1])
        self.assertIn("python3 /candidate/probe.py", argv[-1])

    def test_trace_summary_counts_execve_and_connect(self):
        text = ('17    execve("/usr/local/bin/python3", ["python3"], 0x0) = 0\n'
                '17    socket(AF_INET, SOCK_STREAM, IPPROTO_TCP) = 3\n'
                '17    connect(3, {sa_family=AF_INET, sin_port=htons(80)}, 16) = -1 ENETUNREACH\n')
        summary = sandbox_trial._summarize_trace(text)
        self.assertEqual(summary["counts"], {"execve": 1, "socket": 1, "connect": 1})
        self.assertEqual(summary["execve_paths"], ["/usr/local/bin/python3"])
        self.assertIn("ENETUNREACH", summary["connect_attempts"][0])

    def test_mock_trace_run_splits_program_stderr_from_trace(self):
        plan = sandbox_trial.build_plan(self.candidate, "python3 /candidate/probe.py", trace=True)

        class FakeProc:
            returncode = 0

            def communicate(self, timeout=None):
                return ("probe output\n",
                        "program stderr\n\n__SKILL_ATLAS_TRACE__\n"
                        '17    execve("/usr/local/bin/python3", ["python3"], 0x0) = 0\n'
                        '17    connect(3, {sa_family=AF_INET, sin_port=htons(80)}, 16) = -1 ENETUNREACH\n')

        with mock.patch("sandbox_trial.shutil.which", return_value="/usr/bin/docker"), \
             mock.patch("sandbox_trial.subprocess.Popen", return_value=FakeProc()), \
             mock.patch("sandbox_trial.subprocess.run"):
            result = sandbox_trial.run_trial(plan, confirm=True, by="tester")
        self.assertEqual(result["stderr"]["text"], "program stderr\n")
        self.assertEqual(result["trace"]["summary"]["counts"],
                         {"execve": 1, "connect": 1})
        self.assertIn("ENETUNREACH", result["trace"]["summary"]["connect_attempts"][0])


if __name__ == "__main__":
    unittest.main()
