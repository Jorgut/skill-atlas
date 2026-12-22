from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import security_references as references  # noqa: E402


def fetched(digest_letter="a", size=16, final_url="https://example.com/a"):
    return {
        "url": final_url,
        "final_url": final_url,
        "digest": "sha256:" + digest_letter * 64,
        "bytes": size,
        "content_type": "text/markdown",
        "etag": "",
        "last_modified": "",
    }


class SecurityReferencesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.skill = self.root / "skill"
        self.skill.mkdir()
        (self.skill / "SKILL.md").write_text("# Demo\n")
        self.state = self.root / "state"

    def test_pin_then_verify_unchanged(self):
        with mock.patch.object(references, "fetch_reference", return_value=fetched()) as fetch:
            result = references.pin(str(self.skill), ["https://example.com/a#part"],
                                    state_dir=str(self.state))
        self.assertEqual(result["status"], "pinned")
        self.assertEqual(result["references"][0]["url"], "https://example.com/a")
        self.assertEqual(fetch.call_args.args[0], "https://example.com/a")
        self.assertTrue((self.state / "remote-references.json").exists())
        with mock.patch.object(references, "fetch_reference", return_value=fetched()):
            verification = references.verify(str(self.skill), state_dir=str(self.state))
        self.assertEqual(verification["status"], "unchanged")
        self.assertEqual(verification["summary"]["unchanged"], 1)
        self.assertEqual(verification["references"][0]["expected_digest"],
                         "sha256:" + "a" * 64)

    def test_verify_reports_changed_digest(self):
        with mock.patch.object(references, "fetch_reference", return_value=fetched("a")):
            references.pin(str(self.skill), ["https://example.com/a"], state_dir=str(self.state))
        with mock.patch.object(references, "fetch_reference", return_value=fetched("b", size=17)):
            verification = references.verify(str(self.skill), state_dir=str(self.state))
        self.assertEqual(verification["status"], "changed")
        self.assertEqual(verification["summary"]["changed"], 1)
        item = verification["references"][0]
        self.assertEqual(item["expected_digest"], "sha256:" + "a" * 64)
        self.assertEqual(item["observed_digest"], "sha256:" + "b" * 64)
        self.assertEqual(item["observed_bytes"], 17)

    def test_verify_reports_unreachable_without_raising(self):
        with mock.patch.object(references, "fetch_reference", return_value=fetched()):
            references.pin(str(self.skill), ["https://example.com/a"], state_dir=str(self.state))
        with mock.patch.object(references, "fetch_reference",
                               side_effect=references.FetchError("unreachable", "timeout")):
            verification = references.verify(str(self.skill), state_dir=str(self.state))
        self.assertEqual(verification["status"], "check-incomplete")
        self.assertEqual(verification["summary"]["unreachable"], 1)
        self.assertEqual(verification["references"][0]["detail"], "timeout")

    def test_verify_without_pins_is_no_references(self):
        result = references.verify(str(self.skill), state_dir=str(self.state))
        self.assertEqual(result["status"], "no-references")
        self.assertEqual(result["references"], [])

    def test_same_url_can_belong_to_two_skill_paths(self):
        other = self.root / "other"
        other.mkdir()
        with mock.patch.object(references, "fetch_reference", return_value=fetched()):
            references.pin(str(self.skill), ["https://example.com/a"], state_dir=str(self.state))
            references.pin(str(other), ["https://example.com/a"], state_dir=str(self.state))
        self.assertEqual(references.list_references(str(self.skill), state_dir=str(self.state))["count"], 1)
        self.assertEqual(references.list_references(str(other), state_dir=str(self.state))["count"], 1)
        self.assertEqual(references.list_references(str(self.root / "missing"),
                                                         state_dir=str(self.state))["count"], 0)
        state = json.loads((self.state / "remote-references.json").read_text())
        self.assertEqual(len(state["references"]["https://example.com/a"]["skills"]), 2)

    def test_non_public_and_insecure_urls_are_refused(self):
        bad = [
            "http://example.com/a",
            "https://127.0.0.1/a",
            "https://[::1]/a",
            "https://localhost/a",
            "https://example.com/a?token=abc",
            "https://user:pw@example.com/a",
        ]
        for url in bad:
            with self.subTest(url=url), self.assertRaises(references.RemoteReferenceError):
                references.normalize_url(url)

    def test_private_dns_answer_is_blocked_before_opening(self):
        with mock.patch.object(references.socket, "getaddrinfo",
                               return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]):
            with self.assertRaises(references.FetchError) as caught:
                references._check_public_address("https://example.com/a")
        self.assertEqual(caught.exception.status, "blocked")

    def test_fetch_reference_hashes_bytes_without_keeping_body(self):
        class Response:
            def __init__(self):
                self.headers = Message()
                self.headers["Content-Type"] = "text/plain; charset=utf-8"
                self.headers["ETag"] = "abc"
                self._chunks = [b"abc", b"123"]
                self.reads = 0

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def geturl(self):
                return "https://example.com/a"

            def read(self, size=-1):
                self.reads += 1
                return self._chunks.pop(0) if self._chunks else b""

        class Opener:
            def open(self, request, timeout=None):
                self.request = request
                return response

        response = Response()
        opener = Opener()
        with mock.patch.object(references, "_check_public_address"), \
             mock.patch.object(references, "build_opener", return_value=opener):
            result = references.fetch_reference("https://example.com/a")
        self.assertEqual(result["digest"], "sha256:" + hashlib.sha256(b"abc123").hexdigest())
        self.assertEqual(result["bytes"], 6)
        self.assertEqual(result["content_type"], "text/plain")
        self.assertEqual(result["etag"], "abc")

    def test_cli_list_json_reads_a_pin(self):
        with mock.patch.object(references, "fetch_reference", return_value=fetched()):
            references.pin(str(self.skill), ["https://example.com/a"], state_dir=str(self.state))
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "skill_atlas.py"),
             "security", "references", "list", "--state-dir", str(self.state), "--format", "json"],
            text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["count"], 1)
        self.assertEqual(data["references"][0]["url"], "https://example.com/a")

    def test_cli_refuses_http_url_without_network(self):
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "skill_atlas.py"),
             "security", "references", "pin", "--path", str(self.skill),
             "--url", "http://example.com/a", "--state-dir", str(self.state)],
            text=True, capture_output=True)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("only public HTTPS", proc.stderr)

    def test_private_dns_answer_can_be_allowed_only_by_explicit_flag(self):
        with mock.patch.object(references.socket, "getaddrinfo",
                               return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]):
            references._check_public_address("https://example.com/a", allow_private=True)
        with mock.patch.object(references, "fetch_reference", return_value=fetched()) as fetch:
            references.pin(str(self.skill), ["https://example.com/a"],
                           state_dir=str(self.state), allow_private=True)
        self.assertTrue(fetch.call_args.kwargs["allow_private"])


if __name__ == "__main__":
    unittest.main()
