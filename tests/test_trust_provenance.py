from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import trust_pins  # noqa: E402
import trust_signature  # noqa: E402


def args(**overrides):
    params = dict(path=None, id=None, uri=None, version=None, state_dir=None,
                  format="json", action="pin", commit=None, tag=None)
    params.update(overrides)
    return type("Options", (), params)()


def git(directory: Path, *argv: str, check: bool = True):
    return subprocess.run(["git", "-C", str(directory), *argv], check=check,
                          capture_output=True, text=True)


class TrustSignatureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "skill"
        self.repo.mkdir()
        (self.repo / "SKILL.md").write_text("# Demo\n")
        git(self.repo, "init", "-q")
        git(self.repo, "config", "user.email", "test@example.com")
        git(self.repo, "config", "user.name", "Test")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "initial")

    def head(self):
        return git(self.repo, "rev-parse", "HEAD").stdout.strip()

    def test_unsigned_git_checkout(self):
        result = trust_signature.inspect(self.repo)
        self.assertTrue(result["is_git_checkout"])
        self.assertEqual(result["local_head"], self.head())
        self.assertNotEqual(result["signature"]["status"], "verified")

    def test_not_git_directory(self):
        plain = self.root / "plain"
        plain.mkdir()
        result = trust_signature.inspect(plain)
        self.assertFalse(result["is_git_checkout"])
        self.assertEqual(result["signature"]["status"], "not-git")

    def test_recorded_commit_match_and_mismatch(self):
        head = self.head()
        result = trust_signature.inspect(self.repo, head[:12])
        self.assertTrue(result["commit_found"])
        self.assertTrue(result["commit_matches_head"])
        self.assertEqual(result["recorded_commit"], head[:12].lower())
        self.assertFalse(trust_signature.inspect(self.repo, "0" * 40)["commit_found"])

    def test_invalid_commit_is_refused(self):
        with self.assertRaises(ValueError):
            trust_signature.normalize_commit("not-hex")
        with self.assertRaises(ValueError):
            trust_signature.normalize_commit("z" * 40)

    def test_pin_records_provenance_and_verify_reports_it(self):
        state = self.root / "state"
        head = self.head()
        pinned = trust_pins.pin(args(path=str(self.repo), state_dir=str(state), commit=head))
        self.assertEqual(pinned["status"], "pinned")
        result = trust_pins.verify(args(action="verify", id="skill", state_dir=str(state)))
        provenance = result["provenance"]
        self.assertEqual(provenance["recorded_commit"], head)
        self.assertTrue(provenance["commit_matches_head"])
        self.assertIn(provenance["signature"]["status"],
                      {"unsigned", "verified", "cannot-verify"})

    def test_pin_rejects_bad_commit(self):
        state = self.root / "state"
        with self.assertRaises(trust_pins.TrustError):
            trust_pins.pin(args(path=str(self.repo), state_dir=str(state), commit="nope"))

    def test_signed_commit_verified_with_allowed_signer(self):
        if not shutil.which("ssh-keygen"):
            self.skipTest("ssh-keygen not available")
        key = self.root / "id_ed25519"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)],
                       check=True, capture_output=True)
        allowed = self.root / "allowed_signers"
        allowed.write_text(f"test@example.com {key.with_suffix('.pub').read_text().strip()}\n")
        git(self.repo, "config", "gpg.format", "ssh")
        git(self.repo, "config", "user.signingkey", str(key))
        git(self.repo, "config", "gpg.ssh.allowedSignersFile", str(allowed))
        git(self.repo, "commit", "--allow-empty", "-qm", "signed", "-S")
        result = trust_signature.inspect(self.repo)
        self.assertEqual(result["signature"]["status"], "verified")
        self.assertIn("test@example.com", result["signature"]["signer"] or "")


if __name__ == "__main__":
    unittest.main()
