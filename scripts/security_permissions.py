#!/usr/bin/env python3
"""Static capability sheet for a skill directory.

Reads the skill's text files and extracts the capabilities they mention or use:
network hosts, referenced filesystem paths, write paths, commands and install
commands. This is a heuristic reading aid, not a complete runtime capability
model: it cannot prove what a program does when executed.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

import security_review_skills as review

MAX_ITEMS = 20
VENDOR_DIRS = {"node_modules", "dist", "build"}

URL_RE = review.URL_RE
PATH_RE = re.compile(
    r"(?:~|\$HOME|\$\{HOME\}|%USERPROFILE%|%APPDATA%|%LOCALAPPDATA%)"
    r"(?:[/\\][^\s\"'`;,)]+)?"
    r"|(?<![A-Za-z0-9_])/(?:etc|var|tmp|opt|usr|bin|sbin|private|Library|System|Users|Applications)"
    r"(?:/[^\s\"'`;,)]+)?"
    r"|[A-Za-z]:\\[^\s\"'`;,)]+")
WRITE_HINTS = re.compile(
    r"writeFile|writeFileSync|write_text|write_bytes|mkdir|makedirs|unlink|rmtree|rmSync|"
    r"renameSync|rename\(|copyFile|copySync|copy2\(|chmod|chown|touch\(|createWriteStream|"
    r"open\([^)]*['\"](?:w|a|x)b?['\"]|\btee\b|\bshutil\.move|\bos\.replace")
READ_HINTS = re.compile(
    r"readFile|readFileSync|read_text|read_bytes|readlines|createReadStream|\blistdir|"
    r"scandir|readdir|read_dir|\bglob\b|os\.walk|read_csv|\.read\s*\(|open\([^)]*['\"]r")
SUBPROCESS_RE = re.compile(
    r"\b(?:subprocess\.(?:run|Popen|call|check_call|check_output)|os\.system|os\.popen|"
    r"execSync|spawnSync|spawn|execFile)\s*\(")
INSTALL_RE = re.compile(r"\b(?:pip3?|npm|pnpm|yarn|brew|uv|cargo)\s+(?:install|add)\b[^\n]*")
QUOTED_RE = re.compile(r"['\"]([^'\"]{1,100})['\"]")
CREDENTIAL_RULES = {"credential-store-target", "secret-path", "credential-upload", "env-secret"}
KNOWN_COMMANDS = {
    "curl", "wget", "git", "npm", "npx", "pnpm", "yarn", "pip", "pip3", "uv", "python",
    "python3", "node", "bash", "sh", "zsh", "powershell", "pwsh", "chmod", "rm", "mv",
    "cp", "cat", "tee", "osascript", "launchctl", "screencapture", "ssh", "scp", "rsync",
    "security", "open",
}


def _limited(values: set[str]) -> list[str]:
    return sorted(values)[:MAX_ITEMS]


def _vendor(path: Path, root: Path) -> bool:
    try:
        relative = path.relative_to(root)
    except ValueError:
        return any(part in VENDOR_DIRS for part in path.parts)
    return any(part in VENDOR_DIRS for part in relative.parts)


def extract(root: str | Path, findings=None) -> dict:
    root = Path(root)
    hosts: set[str] = set()
    paths: set[str] = set()
    write_paths: set[str] = set()
    read_paths: set[str] = set()
    commands: set[str] = set()
    installs: set[str] = set()
    for file_path in review.iter_files(root):
        if _vendor(file_path, root):
            continue
        try:
            lines = review.read_text(file_path).splitlines()
        except OSError:
            continue
        in_code = False
        for line in lines:
            compact = line.strip()
            if file_path.suffix.lower() == ".md" and compact.startswith("```"):
                in_code = not in_code
                continue
            if not compact:
                continue
            context = review.line_context(file_path, in_code)
            for url in URL_RE.findall(compact):
                try:
                    host = (urlparse(url).hostname or "").lower()
                except ValueError:
                    host = ""
                if host:
                    hosts.add(host)
            line_paths = PATH_RE.findall(compact)
            if line_paths:
                paths.update(line_paths)
                if WRITE_HINTS.search(compact):
                    write_paths.update(line_paths)
                elif READ_HINTS.search(compact):
                    read_paths.update(line_paths)
            if context in {"executable", "markdown-code"}:
                if SUBPROCESS_RE.search(compact):
                    for value in QUOTED_RE.findall(compact):
                        commands.add(value)
                if compact.startswith("$ ") or "sudo " in compact:
                    token = compact.lstrip("$ ").split()[0].lstrip("sudo ").strip()
                    if token in KNOWN_COMMANDS:
                        commands.add(token)
                for match in INSTALL_RE.finditer(compact):
                    installs.add(match.group(0).strip()[:200])
    by_rule = Counter(getattr(finding, "rule_id", None) or finding.get("rule_id", "")
                      for finding in (findings or []))
    credential_rules = {rule: count for rule, count in by_rule.items() if rule in CREDENTIAL_RULES}
    return {
        "hosts": _limited(hosts),
        "paths": _limited(paths),
        "write_paths": _limited(write_paths),
        "read_paths": _limited(read_paths),
        "commands": _limited(commands),
        "install_commands": _limited(installs),
        "credential_rules": credential_rules,
        "notes": [
            "Static text extraction only; not a complete runtime capability model",
            "Vendored node_modules/dist/build files are excluded from this sheet",
            "A finding is a review prompt, not proof of malicious behavior",
        ],
    }
