#!/usr/bin/env python3
"""Local source registry for installed skills.

The registry records where a skill name was first seen and which upstream
hosts/owners the inventory reports for it. It is a local observation ledger;
it never resolves a URL, calls GitHub, or uses install counts or rankings as a
reputation score.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_STATE = Path.home() / ".local" / "share" / "skill-atlas" / "source-registry.json"
SCHEMA_VERSION = 1
STATIC_HOST_SUFFIXES = (".surge.sh",)
NEW_REPO_DAYS = 30
RECENT_FIRST_SEEN_DAYS = 7


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load(path: str | Path | None = None) -> dict:
    target = Path(path).expanduser() if path else DEFAULT_STATE
    if not target.is_file():
        return {"schema_version": SCHEMA_VERSION, "skills": {}, "owners": {}}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Source registry is unreadable: {target}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Source registry requires schema_version=1")
    data.setdefault("skills", {})
    data.setdefault("owners", {})
    return data


def save(data: dict, path: str | Path | None = None) -> Path:
    target = Path(path).expanduser() if path else DEFAULT_STATE
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    handle, name = tempfile.mkstemp(prefix=".source-registry-", dir=target.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(payload)
        os.replace(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return target


def hosts(entry: dict) -> list[str]:
    found = set()
    for url in entry.get("upstream_urls") or []:
        try:
            host = (urlparse(url).hostname or "").lower()
        except ValueError:
            host = ""
        if host:
            found.add(host)
    return sorted(found)


def owners(entry: dict) -> list[str]:
    found = set()
    for url in entry.get("upstream_urls") or []:
        try:
            parsed = urlparse(url)
        except ValueError:
            continue
        if (parsed.hostname or "").lower() not in ("github.com", "raw.githubusercontent.com"):
            continue
        parts = [part for part in parsed.path.split("/") if part]
        if parts:
            found.add(parts[0])
    return sorted(found)


def source_types(entry: dict) -> list[str]:
    kinds = set()
    for host in hosts(entry):
        if host in ("github.com", "raw.githubusercontent.com"):
            kinds.add("github")
        elif host == "surge.sh" or host.endswith(".surge.sh"):
            kinds.add("static-host")
        else:
            kinds.add("url")
    if not kinds:
        kinds.add("unknown")
    return sorted(kinds)


def repo_age_days(directory: str | Path) -> int | None:
    """Age of the local Git history, when the skill directory has one."""
    root = Path(directory)
    if not (root / ".git").exists():
        return None
    try:
        completed = subprocess.run(
            ["git", "-C", str(root), "log", "--reverse", "--format=%ct"],
            capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
    if completed.returncode != 0 or not lines:
        return None
    try:
        first = datetime.fromtimestamp(int(lines[0]), tz=timezone.utc)
    except (ValueError, OSError):
        return None
    return max(0, (datetime.now(timezone.utc) - first).days)


def _collision_names(collisions: list[dict]) -> set[str]:
    return {item.get("name", "") for item in collisions if item.get("name")}


def record(entries: list[dict], path: str | Path | None = None) -> dict:
    """Update first_seen for new names and remember observed hosts/owners."""
    data = load(path)
    now = _now()
    for entry in entries:
        name = entry.get("name") or "(unnamed)"
        item = data["skills"].setdefault(name, {"first_seen": now, "hosts": [], "owners": []})
        item["first_seen"] = item.get("first_seen") or now
        item["last_seen"] = now
        item["hosts"] = sorted(set(item.get("hosts", [])) | set(hosts(entry)))
        item["owners"] = sorted(set(item.get("owners", [])) | set(owners(entry)))
        digest = entry.get("digest")
        if digest:
            item.setdefault("first_digest", digest)
            history = item.setdefault("digests", [])
            if digest not in history:
                history.append(digest)
                del history[:-20]
        for owner in owners(entry):
            record_owner = data["owners"].setdefault(owner, {})
            record_owner.setdefault("first_seen", now)
    save(data, path)
    return data


def _age_since(stamp: str | None) -> int | None:
    if not stamp:
        return None
    try:
        start = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return max(0, (datetime.now(timezone.utc) - start).days)


def annotate(entries: list[dict], registry: dict, collisions: list[dict] | None = None) -> dict:
    """Attach a 'source' assessment to each entry; return a summary dict."""
    conflicts = _collision_names(collisions or [])
    owner_counts = Counter(owner for entry in entries for owner in owners(entry))
    flagged = 0
    for entry in entries:
        types = source_types(entry)
        entry_hosts = hosts(entry)
        entry_owners = owners(entry)
        name = entry.get("name") or ""
        saved = (registry.get("skills") or {}).get(name, {})
        first_seen = saved.get("first_seen")
        seen_age = _age_since(first_seen)
        age = repo_age_days(entry.get("directory", ""))
        flags = []
        if "static-host" in types:
            flags.append("static-host")
        if "unknown" in types:
            flags.append("unknown-source")
        if age is not None and age < NEW_REPO_DAYS:
            flags.append("new-repo")
        if name in conflicts:
            flags.append("name-collision")
        if seen_age is not None and seen_age <= RECENT_FIRST_SEEN_DAYS:
            flags.append("first-seen-recently")
        first_digest = saved.get("first_digest")
        if not first_digest:
            hash_stability = None
        elif first_digest == entry.get("digest"):
            hash_stability = "stable"
        else:
            hash_stability = "changed"
        entry["source"] = {
            "types": types,
            "hosts": entry_hosts,
            "owners": entry_owners,
            "first_seen": first_seen,
            "repo_age_days": age,
            "author_skills_seen": max((owner_counts[owner] for owner in entry_owners), default=0),
            "hash_stability": hash_stability,
            "flags": flags,
        }
        if flags:
            flagged += 1
    return {"flagged": flagged,
            "known_names": len(registry.get("skills") or {}),
            "tracked_owners": len(registry.get("owners") or {}),
            "notes": ["Local observations only; install counts and rankings are not used",
                      "Repo age is only available when the skill directory contains local Git history"]}
