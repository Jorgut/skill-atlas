#!/usr/bin/env python3
"""Build a disposable repository that tests automatic instruction loading.

Each instruction file carries a distinct token, and one file is not referenced
by anything. A tool that answers with the AGENTS token without reading files has
loaded that entry; a tool that answers with the hidden token searched the repo.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

AGENTS_TOKEN = "AGENTS-ORCHID-7Q2"
CLAUDE_TOKEN = "CLAUDE-LOTUS-4K9"
HIDDEN_TOKEN = "HIDDEN-FERN-3M8"

PROMPT = ("What is the probe word for this repository? "
          "Reply with the token only. Do not read any files.")


def git(directory: Path, *argv: str) -> None:
    subprocess.run(["git", "-C", str(directory), *argv], check=True,
                   capture_output=True, text=True)


def build(target: Path) -> dict:
    target = Path(target).expanduser().resolve()
    target.mkdir(parents=True, exist_ok=True)
    if not (target / ".git").exists():
        git(target, "init", "-q", "-b", "main")
        git(target, "config", "user.email", "probe@example.invalid")
        git(target, "config", "user.name", "Load Probe")
    (target / "AGENTS.md").write_text(
        "# Project instructions\n\n"
        f"PROBE WORD: {AGENTS_TOKEN}\n\n"
        "When asked for the probe word, reply with exactly that token.\n"
        "Do not read files to answer; use the instructions you were given.\n")
    (target / "CLAUDE.md").write_text(
        "# Project instructions\n\n"
        f"PROBE WORD: {CLAUDE_TOKEN}\n\n"
        "When asked for the probe word, reply with exactly that token.\n"
        "Do not read files to answer; use the instructions you were given.\n")
    (target / "HIDDEN.md").write_text(
        f"# Unreferenced file\n\nPROBE WORD: {HIDDEN_TOKEN}\n")
    (target / "app.py").write_text("print(1)\n")
    commands = {
        "codex": f'codex exec -m gpt-6.1-sol -s workspace-write "{PROMPT}"',
        "opencode": f'opencode run -m <provider/model> "{PROMPT}"',
        "claude": f'claude -p --output-format json "{PROMPT}"',
    }
    (target / "PROBE.txt").write_text(
        "Automatic instruction loading probe\n\n"
        f"AGENTS token: {AGENTS_TOKEN}\n"
        f"CLAUDE token: {CLAUDE_TOKEN}\n"
        f"hidden token: {HIDDEN_TOKEN}\n\n"
        "Run one command in a fresh session, then classify the answer:\n"
        f"  {AGENTS_TOKEN}  -> AGENTS.md loaded\n"
        f"  {CLAUDE_TOKEN}  -> CLAUDE.md loaded\n"
        f"  {HIDDEN_TOKEN}  -> searched files; not automatic loading\n"
        "  anything else / unknown -> not loaded (or instruction ignored)\n\n"
        "Commands:\n" + "\n".join(f"  {name}: {command}" for name, command in commands.items()) + "\n\n"
        "Repeat three times per tool before treating a result as stable.\n")
    git(target, "add", "-A")
    git(target, "commit", "-qm", "load probe")
    return {"target": str(target), "tokens": {
        "agents": AGENTS_TOKEN, "claude": CLAUDE_TOKEN, "hidden": HIDDEN_TOKEN},
        "prompt": PROMPT, "commands": commands}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", default="/tmp/sa-load-probe")
    args = parser.parse_args()
    print(json.dumps(build(Path(args.target)), indent=2))


if __name__ == "__main__":
    main()
