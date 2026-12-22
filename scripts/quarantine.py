#!/usr/bin/env python3
"""Local quarantine for candidate skills before they enter an agent skill root.

A candidate is copied into a quarantine directory, reviewed there, and only
moved into a destination root after an explicit `approve --confirm` by a named
person. Skill Atlas never downloads a skill or installs it automatically.
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import security_review_skills as review
import trust_pins

SCHEMA_VERSION = 1
DEFAULT_ROOT = Path.home() / ".local" / "share" / "skill-atlas" / "quarantine"
MANIFEST_NAME = "quarantine.json"


class QuarantineError(ValueError):
    """Refused quarantine operation."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _root(value: str | Path | None) -> Path:
    return Path(value).expanduser() if value else DEFAULT_ROOT


def _manifest_path(root: Path) -> Path:
    return root / MANIFEST_NAME


def _load(root: Path) -> dict:
    path = _manifest_path(root)
    if not path.is_file():
        return {"schema_version": SCHEMA_VERSION, "items": {}, "history": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise QuarantineError(f"Quarantine manifest is unreadable: {path}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise QuarantineError("Quarantine manifest requires schema_version=1")
    data.setdefault("items", {})
    data.setdefault("history", [])
    return data


def _save(root: Path, data: dict) -> None:
    root.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    handle, name = tempfile.mkstemp(prefix=".quarantine-", dir=root)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(payload)
        os.replace(name, _manifest_path(root))
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _valid_name(name: str) -> bool:
    return bool(trust_pins.PIN_ID.match(name or "")) and name != MANIFEST_NAME


def _snapshot(directory: Path) -> dict:
    return trust_pins.tree_snapshot(directory, trust_pins.DEFAULT_EXCLUDES)


def _findings(directory: Path) -> list[dict]:
    return [finding.__dict__ for finding in review.review_target(directory)]


def add(source: str | Path, name: str | None = None, root: str | Path | None = None,
        uri: str | None = None) -> dict:
    root_path = _root(root)
    source_path = Path(source).expanduser().resolve()
    if not source_path.is_dir() or not (source_path / "SKILL.md").is_file():
        raise QuarantineError("Source must be a skill directory containing SKILL.md")
    name = name or source_path.name
    if not _valid_name(name):
        raise QuarantineError("Skill name must be 1-64 chars of letters, digits, . _ -")
    data = _load(root_path)
    if name in data["items"]:
        raise QuarantineError(f"{name} is already quarantined")
    if (root_path / name).exists():
        raise QuarantineError("Quarantine already has a directory with that name")
    root_path.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".incoming-", dir=root_path))
    try:
        target = temporary / "tree"
        shutil.copytree(source_path, target, symlinks=True,
                        ignore=shutil.ignore_patterns(".git"))
        snapshot = _snapshot(target)
        finding_objects = review.review_target(target)
        findings = [finding.__dict__ for finding in finding_objects]
        verdict = review.verdict(finding_objects)
        final = root_path / name
        os.replace(target, final)
    finally:
        shutil.rmtree(temporary, ignore_errors=True)
    item = {
        "name": name,
        "added_at": _now(),
        "source": str(source_path),
        "uri": uri,
        "digest": snapshot["digest"],
        "file_count": snapshot["file_count"],
        "verdict": verdict,
        "finding_count": len(findings),
        "rules": {},
    }
    item["rules"] = dict(Counter(f["rule_id"] for f in findings).most_common())
    data["items"][name] = item
    _save(root_path, data)
    return {"status": "quarantined", "name": name, "path": str(final),
            "quarantine_root": str(root_path), "verdict": verdict,
            "digest": snapshot["digest"], "file_count": snapshot["file_count"],
            "finding_count": len(findings), "rules": item["rules"],
            "notes": "Review it with quarantine show; nothing entered an agent skill root yet"}


def list_items(root: str | Path | None = None) -> dict:
    root_path = _root(root)
    data = _load(root_path)
    items = []
    for name, item in sorted(data["items"].items()):
        current = root_path / name
        items.append({**{key: item.get(key) for key in
                         ("name", "added_at", "source", "uri", "digest", "file_count",
                          "verdict", "finding_count", "rules")},
                      "pending_path": str(current), "present": current.is_dir()})
    return {"status": "ok", "root": str(root_path), "count": len(items), "items": items,
            "history": data.get("history", [])[-20:],
            "notes": "Pending candidates are in the quarantine root, not in an agent skill root"}


def _current(root_path: Path, name: str, item: dict) -> tuple[Path, dict, list]:
    directory = root_path / name
    if not directory.is_dir():
        raise QuarantineError("The quarantined directory is missing")
    snapshot = _snapshot(directory)
    findings = review.review_target(directory)
    return directory, snapshot, findings


def show(name: str, root: str | Path | None = None) -> dict:
    root_path = _root(root)
    data = _load(root_path)
    item = data["items"].get(name)
    if not item:
        raise QuarantineError(f"No pending quarantine item named {name}")
    directory, snapshot, findings = _current(root_path, name, item)
    changed = snapshot["digest"] != item["digest"]
    verdict = review.verdict(findings)
    return {"status": "ok", "name": name, "path": str(directory), "changed": changed,
            "verdict": verdict, "digest": snapshot["digest"],
            "recorded_digest": item["digest"], "file_count": snapshot["file_count"],
            "findings": [finding.__dict__ for finding in findings[:200]], "finding_count": len(findings),
            "notes": "Read-only quarantine view; approve with --confirm to move it"}


def approve(name: str, destination: str | Path, by: str, confirm: bool = False,
            root: str | Path | None = None, accept_review: bool = False) -> dict:
    if not confirm:
        raise QuarantineError("--confirm is required to move a quarantined skill")
    if not (by or "").strip():
        raise QuarantineError("--by is required: approve records who confirmed the move")
    root_path = _root(root)
    data = _load(root_path)
    item = data["items"].get(name)
    if not item:
        raise QuarantineError(f"No pending quarantine item named {name}")
    destination_path = Path(destination).expanduser().resolve()
    if not destination_path.is_dir():
        raise QuarantineError("Destination must be an existing directory")
    target = destination_path / name
    if target.exists():
        raise QuarantineError(f"Destination already has {target}; refusing to overwrite")
    directory, snapshot, findings = _current(root_path, name, item)
    if snapshot["digest"] != item["digest"]:
        raise QuarantineError("Quarantined content changed since review; re-add it before approving")
    verdict = review.verdict(findings)
    if verdict == "unsafe":
        raise QuarantineError("The review verdict is unsafe; it cannot leave quarantine")
    if verdict == "review-needed" and not accept_review:
        raise QuarantineError("The review verdict is review-needed; pass --accept-review to confirm")
    shutil.move(str(directory), str(target))
    del data["items"][name]
    data["history"].append({
        "name": name, "action": "approved", "at": _now(), "by": by,
        "destination": str(target), "digest": snapshot["digest"], "verdict": verdict})
    _save(root_path, data)
    return {"status": "approved", "name": name, "destination": str(target),
            "by": by, "digest": snapshot["digest"], "verdict": verdict,
            "notes": "Moved from quarantine into the destination root; no further installation was run"}


def reject(name: str, by: str | None = None, reason: str | None = None,
           root: str | Path | None = None) -> dict:
    root_path = _root(root)
    data = _load(root_path)
    item = data["items"].get(name)
    if not item:
        raise QuarantineError(f"No pending quarantine item named {name}")
    directory = root_path / name
    if directory.exists():
        shutil.rmtree(directory)
    del data["items"][name]
    data["history"].append({"name": name, "action": "rejected", "at": _now(),
                            "by": by, "reason": reason or "rejected"})
    _save(root_path, data)
    return {"status": "rejected", "name": name, "by": by,
            "reason": reason or "rejected",
            "notes": "Removed from quarantine; nothing was installed"}


def emit_markdown(action: str, result: dict) -> None:
    if action == "list":
        print("# Quarantine")
        print(f"- root: `{result['root']}`")
        print(f"- pending: {result['count']}")
        for item in result["items"]:
            print(f"- {item['name']}: {item['verdict']} ({item['finding_count']} findings) "
                  f"at `{item['pending_path']}`")
        for item in result.get("history") or []:
            print(f"- history: {item.get('name')} {item.get('action')} {item.get('at')}")
        print(f"- note: {result['notes']}")
        return
    if action == "show":
        print(f"# Quarantine: {result['name']}")
        print(f"- verdict: {result['verdict']}")
        print(f"- changed since add: {result['changed']}")
        print(f"- digest: {result['digest']}")
        print(f"- path: `{result['path']}`")
        for item in result.get("findings", [])[:20]:
            print(f"- {item['severity']} `{item['rule_id']}` {item['file']}:{item['line']}")
        print(f"- note: {result['notes']}")
        return
    print(f"# Quarantine {action}: {result['status']}")
    for key in ("name", "verdict", "digest", "destination", "path", "by", "reason"):
        if result.get(key):
            print(f"- {key}: {result[key]}")
    if result.get("notes"):
        print(f"- note: {result['notes']}")
