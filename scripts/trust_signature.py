#!/usr/bin/env python3
"""Offline Git provenance and signature status for a pinned skill directory.

Uses the user's own Git configuration and trust roots (for example
gpg.ssh.allowedSignersFile or the local GPG keyring). It never fetches, never
changes Git state, and never writes key material.
"""

from __future__ import annotations

import subprocess
from pathlib import Path



def normalize_commit(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip().lower()
    if not value:
        return None
    if len(value) not in range(7, 41) or any(ch not in "0123456789abcdef" for ch in value):
        raise ValueError("--commit must be 7-40 hexadecimal characters")
    return value


def normalize_tag(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if any(ch.isspace() for ch in value) or value.startswith("-"):
        raise ValueError("--tag must not be empty, contain whitespace or start with '-'")
    return value


def _git(root: Path, *arguments: str) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(["git", "-C", str(root), *arguments],
                              capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None


def _base(commit: str | None, tag: str | None) -> dict:
    return {
        "recorded_commit": commit,
        "recorded_tag": tag,
        "is_git_checkout": False,
        "local_head": None,
        "commit_matches_head": None,
        "commit_found": None,
        "signature": {
            "status": "not-git",
            "signer": None,
            "checked_commit": None,
            "method": "git log %G?",
            "notes": "Signature status needs the skill directory itself to be a Git checkout",
        },
    }


STATUS_MAP = {
    "G": "verified",
    "U": "signed-unknown-key",
    "B": "invalid",
    "N": "unsigned",
    "E": "cannot-verify",
    "X": "expired",
    "Y": "expired-key",
    "R": "revoked-key",
}


def inspect(root: str | Path, commit: str | None = None,
            tag: str | None = None) -> dict:
    """Return local Git + signature status for a skill directory."""
    root = Path(root).expanduser().resolve()
    commit = normalize_commit(commit)
    tag = normalize_tag(tag)
    base = _base(commit, tag)
    top = _git(root, "rev-parse", "--show-toplevel")
    if top is None or top.returncode != 0:
        return base
    try:
        toplevel = Path(top.stdout.strip()).resolve()
    except OSError:
        return base
    if toplevel != root:
        base["signature"]["notes"] = "The directory is inside a Git repository but is not its root"
        return base
    head = _git(root, "rev-parse", "HEAD")
    if head is None or head.returncode != 0:
        return base
    local_head = head.stdout.strip()
    base["is_git_checkout"] = True
    base["local_head"] = local_head
    target = commit or local_head
    if commit:
        exists = _git(root, "cat-file", "-e", commit + "^{commit}")
        base["commit_found"] = exists is not None and exists.returncode == 0
        if exists is None or exists.returncode != 0:
            base["signature"] = {
                "status": "unknown", "signer": None, "checked_commit": commit,
                "method": "git log %G?",
                "notes": "The recorded commit is not present in this local checkout",
            }
            return base
        base["commit_matches_head"] = local_head.lower().startswith(commit) or commit == local_head.lower()
    if tag:
        tag_commit = _git(root, "rev-list", "-n", "1", tag)
        if tag_commit is None or tag_commit.returncode != 0:
            base["tag_found"] = False
        else:
            base["tag_found"] = True
            base["tag_commit"] = tag_commit.stdout.strip()
    shown = _git(root, "show", "-s", "--format=%G?%x00%GS", target, "--")
    if shown is None or shown.returncode != 0:
        base["signature"] = {
            "status": "unknown", "signer": None, "checked_commit": target,
            "method": "git log %G?", "notes": "Git could not read the commit status",
        }
        return base
    parts = shown.stdout.strip().split("\x00")
    code = (parts[0].strip() if parts else "")
    signer = (parts[1].strip() if len(parts) > 1 else "") or None
    base["signature"] = {
        "status": STATUS_MAP.get(code, "unknown"),
        "signer": signer,
        "code": code,
        "checked_commit": target,
        "method": "git log %G? (uses your local Git trust configuration)",
        "notes": "A verified signature proves signer identity, not that the content is safe",
    }
    return base
