#!/usr/bin/env python3
"""PreToolUse guard proof of concept for Skill Atlas skill roots.

This is a host hook adapter, not a sandbox. It reads the JSON that Codex or
Claude Code sends to a PreToolUse command hook on stdin, looks for likely
writes into a known agent skill root, and returns a deny decision (or a
warning in warn mode).

It is intentionally narrow:

- it inspects the hook payload only; it does not run the candidate;
- it recognises common write shapes (cp/mv/ln/rm, redirects, apply_patch,
  Edit/Write) and explicit skill installs;
- it cannot see an arbitrary program's future filesystem writes. A skill can
  still write through an opaque command or a helper this detector does not
  understand. A sandbox is required for that boundary.

Not installed by default. Review the code before adding it to a host.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import agent_environments

_WRITE_VERBS = {
    "cp", "mv", "ln", "install", "rsync", "ditto", "rm", "rmdir", "mkdir",
    "touch", "chmod", "chown", "tee", "dd", "truncate",
}
_WRITE_TOOLS = {"apply_patch", "edit", "write", "notebookedit"}
_READ_TOOLS = {"read", "grep", "glob", "browser"}
_INSTALL_RE = re.compile(r"(?:^|[;&|]\s*|\b)(?:npx|pnpm|yarn|bunx)\s+skills\s+add\b")
_APPROVE_RE = re.compile(r"\bquarantine\s+approve\b")


def skill_roots(home: Path | None = None, environ: dict[str, str] | None = None) -> list[Path]:
    """Return the skill roots the local environment scanner knows about."""
    home = Path(home or Path.home()).resolve()
    env = dict(os.environ if environ is None else environ)
    result = agent_environments.scan(home, env, None)
    roots = {
        Path(item["path"]).resolve()
        for tool in result.get("tools", [])
        for item in tool.get("skill_roots", [])
        if item.get("path")
    }
    return sorted(roots)


def _expand(value: str, home: Path) -> str:
    text = value.replace("${HOME}", str(home)).replace("$HOME", str(home))
    if text == "~":
        return str(home)
    if text.startswith("~/"):
        return str(home) + text[1:]
    return text


def _norm(value: str, home: Path, cwd: Path) -> Path:
    text = _expand(value, home)
    path = Path(text).expanduser()
    if not path.is_absolute():
        path = cwd / path
    return Path(os.path.normpath(str(path))).resolve()


def _under(path: Path, roots: list[Path]) -> bool:
    for root in roots:
        if path == root:
            return True
        try:
            path.relative_to(root)
            return True
        except ValueError:
            continue
    return False


def _root_paths(text: str, roots: list[Path], home: Path, cwd: Path) -> list[Path]:
    """Find literal path tokens (from a shell command or a patch) under a root."""
    found: list[Path] = []
    expanded = _expand(text, home)
    # Fast path: the command mentions the root as one literal path.
    for root in roots:
        if str(root) in expanded:
            found.append(root)
    # Normalise quoted, tilde or relative path tokens from a shell-like input.
    try:
        tokens = shlex.split(text)
    except ValueError:
        tokens = text.split()
    for token in tokens:
        cleaned = token.strip("\"'(),")
        cleaned = cleaned.lstrip("<>|&;")
        cleaned = cleaned.split("=", 1)[-1] if "=" in cleaned else cleaned
        if not cleaned or cleaned in {"-", ".", ".."}:
            continue
        try:
            candidate = _norm(cleaned, home, cwd)
        except (OSError, ValueError):
            continue
        if _under(candidate, roots) and candidate not in found:
            found.append(candidate)
    return found


def _write_intent(command: str) -> str | None:
    """Return a rule id when a shell command looks like it writes something."""
    if _INSTALL_RE.search(command):
        return "implicit-install"
    if re.search(r"(?<![<>&])>{1,2}(?![>&])", command):
        return "shell-redirection"
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()
    for token in tokens[:12]:
        base = os.path.basename(token)
        if base in _WRITE_VERBS:
            return "write-command"
    for i, token in enumerate(tokens[:-1]):
        if token == "git" and tokens[i + 1] in {"clone", "restore", "checkout", "worktree"}:
            return "git-write"
        if token in {"sed", "perl"} and any(t == "-i" or t.startswith("-i") for t in tokens[i + 1:]):
            return "in-place-edit"
    return None


def _is_explicit_quarantine_approve(command: str) -> bool:
    """The one sanctioned path for moving a reviewed item into a skill root."""
    if "skill_atlas.py" not in command or not _APPROVE_RE.search(command):
        return False
    return all(flag in command for flag in ("--name", "--dest", "--by", "--confirm"))


def evaluate(payload: Any, roots: list[Path], home: Path | None = None,
             cwd: Path | None = None) -> dict[str, Any]:
    """Evaluate one PreToolUse payload. Pure: no filesystem writes."""
    home = Path(home or Path.home()).resolve()
    cwd = Path(cwd or payload.get("cwd") or os.getcwd()).resolve() if isinstance(payload, dict) else Path.cwd()
    allow = {"action": "allow", "rule": "no-skill-root-write", "path": None, "reason": "no likely skill-root write"}
    if not isinstance(payload, dict):
        return {**allow, "rule": "invalid-payload", "action": "deny", "reason": "hook payload is not a JSON object"}
    if payload.get("parse_error"):
        return {**allow, "rule": "invalid-payload", "action": "deny", "reason": "hook payload was not valid JSON"}
    if payload.get("hook_event_name") not in (None, "PreToolUse"):
        return {**allow, "rule": "not-pretooluse"}
    tool = str(payload.get("tool_name") or "")
    lowered = tool.lower()
    tool_input = payload.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        tool_input = {"value": tool_input}

    if lowered in _READ_TOOLS:
        return allow
    if lowered in _WRITE_TOOLS:
        text = "\n".join(str(v) for v in tool_input.values())
        hits = _root_paths(text, roots, home, cwd)
        if hits:
            return {"action": "deny", "rule": "direct-write-tool", "path": str(hits[0]),
                    "reason": "a host file-write tool targets a Skill Atlas skill root"}
        return allow

    if tool != "Bash" and "bash" not in lowered:
        return allow
    command = tool_input.get("command")
    if not isinstance(command, str):
        return allow
    hits = _root_paths(command, roots, home, cwd)
    if not hits:
        if _INSTALL_RE.search(command):
            return {"action": "deny", "rule": "implicit-install", "path": None,
                    "reason": "an implicit skill install would write without a quarantine approval"}
        return allow
    if _is_explicit_quarantine_approve(command):
        return {**allow, "rule": "quarantine-approve-allow", "path": str(hits[0]),
                "reason": "explicit Skill Atlas quarantine approval"}
    if "skill_atlas.py" in command and _APPROVE_RE.search(command):
        return {"action": "deny", "rule": "quarantine-approve-incomplete", "path": str(hits[0]),
                "reason": "quarantine approve is missing --name/--dest/--by/--confirm"}
    intent = _write_intent(command)
    if intent:
        return {"action": "deny", "rule": intent, "path": str(hits[0]),
                "reason": "a shell command would write into a Skill Atlas skill root"}
    return allow


def _decision_reason(result: dict[str, Any]) -> str:
    where = f" ({result['path']})" if result.get("path") else ""
    return ("Skill Atlas hook blocked a likely write into a skill root" + where + ". "
            "Review a candidate with: security_review_skills.py --path DIR --strict, "
            "quarantine add --source DIR, quarantine show --name NAME, then "
            "quarantine approve --name NAME --dest DEST --by YOU --confirm [--accept-review], "
            "and trust pin the result. Hook rule: " + str(result.get("rule")) + ".")


def hook_response(result: dict[str, Any], mode: str) -> dict[str, Any] | None:
    """Turn a deny result into the JSON a PreToolUse command hook should print."""
    if result.get("action") != "deny":
        return None
    if mode == "warn":
        return {"systemMessage": "Skill Atlas hook would block: " + _decision_reason(result)}
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": _decision_reason(result),
    }}


def _print_config(host: str, mode: str) -> dict[str, Any]:
    script = str(Path(__file__).resolve())
    command = 'python3 "' + script + '" --mode ' + mode
    return {"hooks": {"PreToolUse": [{"matcher": "Bash|apply_patch|Edit|Write", "hooks": [{
        "type": "command", "command": command, "timeout": 30,
        "statusMessage": "Skill Atlas hook: checking a skill-root write",
    }]}]}}


def _log_decision(state_dir: Path, mode: str, result: dict[str, Any], payload: dict[str, Any]) -> None:
    """Append a small local record. Never log the command or its arguments."""
    record: dict[str, Any] = {
        "at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "action": result.get("action"),
        "rule": result.get("rule"),
        "path": result.get("path"),
        "tool": payload.get("tool_name"),
    }
    command = ""
    tool_input = payload.get("tool_input")
    if isinstance(tool_input, dict) and isinstance(tool_input.get("command"), str):
        command = tool_input["command"]
    if command:
        record["command_sha256"] = hashlib.sha256(command.encode("utf-8")).hexdigest()
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
        with (state_dir / "host-hook-events.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("warn", "block"), default="warn")
    parser.add_argument("--home", type=Path, default=None)
    parser.add_argument("--state-dir", type=Path, default=None)
    parser.add_argument("--print-config", choices=("codex", "claude"), help="print a host hook JSON snippet and exit")
    args = parser.parse_args(argv)
    if args.print_config:
        print(json.dumps(_print_config(args.print_config, args.mode), indent=2))
        return 0

    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
    except (TypeError, ValueError):
        payload = {"parse_error": True}
    home = (args.home or Path.home()).resolve()
    try:
        result = evaluate(payload, skill_roots(home), home=home)
    except Exception:
        result = {"action": "deny", "rule": "evaluator-error", "path": None,
                  "reason": "Skill Atlas hook failed to evaluate the payload"}
    state_dir = args.state_dir or (home / ".local" / "share" / "skill-atlas")
    _log_decision(state_dir, args.mode, result, payload if isinstance(payload, dict) else {})
    response = hook_response(result, args.mode)
    if response:
        print(json.dumps(response, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
