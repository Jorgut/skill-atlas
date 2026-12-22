#!/usr/bin/env python3
"""Harmless sandbox-trial probe. Prints isolation facts; never touches real data."""
from __future__ import annotations

import os
import platform
import socket
from pathlib import Path

print("uid", os.getuid(), "gid", os.getgid())
print("home", os.environ.get("HOME"))
print("cwd", os.getcwd())
print("python", platform.python_version())
print("candidate_exists", Path("/candidate/SKILL.md").exists())

try:
    Path("/work/probe-write.txt").write_text("written from the trial container\n")
    print("workdir_write", "ok")
except OSError as exc:
    print("workdir_write", "failed:", exc.__class__.__name__)

try:
    Path("/candidate/probe-write.txt").write_text("should not work\n")
    print("candidate_write", "unexpectedly-allowed")
except OSError as exc:
    print("candidate_write", "blocked:", exc.__class__.__name__)

try:
    sock = socket.create_connection(("1.1.1.1", 80), timeout=1)
    sock.close()
    print("network", "unexpectedly-allowed")
except OSError as exc:
    print("network", "blocked:", exc.__class__.__name__)

print("host_auth_file_present", Path("/Users/aj/.codex/auth.json").exists())
print("done")
