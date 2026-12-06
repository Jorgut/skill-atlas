#!/usr/bin/env python3
"""Local, Git-aware task leases for multi-agent and multi-person projects.

A lease is a small JSON file under ``.skill-atlas/leases/``. It records who is
working on a task, on which branch/commit, and until when. The file contains no
credentials and is safe to commit when a team wants the lease visible to other
people; otherwise it remains a local coordination record.

The lease is advisory. It never locks files, changes Git state, launches an
agent, or prevents a person from editing. It gives agents and people a cheap
conflict check before starting overlapping work.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

TASK_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
DEFAULT_LEASE_DIR = ".skill-atlas/leases"
SCHEMA_VERSION = 1


class LeaseError(ValueError):
    """An invalid or conflicting lease request."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def _parse(value: Any, field: str) -> datetime:
    if not isinstance(value, str):
        raise LeaseError(f"Lease field '{field}' is missing or invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise LeaseError(f"Lease field '{field}' is not ISO 8601") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=False
    )
    if result.returncode:
        raise LeaseError(f"Git command failed: {' '.join(args)}")
    return result.stdout.rstrip("\n")


def repo_root(project: str | Path) -> Path:
    location = Path(project).expanduser().resolve()
    if not location.is_dir():
        raise LeaseError("Project directory does not exist")
    return Path(_git(location, "rev-parse", "--show-toplevel")).resolve()


def _lease_dir(root: Path, override: str | None) -> Path:
    if override:
        candidate = Path(override).expanduser()
        return candidate if candidate.is_absolute() else (root / candidate)
    return root / DEFAULT_LEASE_DIR


def _task_path(root: Path, task: str, override: str | None) -> Path:
    if not TASK_ID.fullmatch(task):
        raise LeaseError("Task ID must use 1-80 letters, numbers, dots, dashes or underscores")
    return _lease_dir(root, override) / f"{task}.json"


def _read(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise LeaseError(f"Lease file is unreadable: {path}") from exc
    if not isinstance(data, dict) or data.get("task") != path.stem:
        raise LeaseError(f"Lease file has an invalid schema: {path}")
    return data


@contextmanager
def _locked(path: Path) -> Iterator[None]:
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.parent / ".lock"
    with lock_path.open("a+") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".lease-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _view(root: Path, data: dict[str, Any], now: datetime) -> dict[str, Any]:
    expires = _parse(data.get("expires_at"), "expires_at")
    acquired = _parse(data.get("acquired_at"), "acquired_at")
    return {
        **data,
        "project": str(root),
        "path": str(_lease_dir(root, data.get("lease_dir")).joinpath(f"{data['task']}.json")),
        "expires_at": _iso(expires),
        "acquired_at": _iso(acquired),
        "expired": expires <= now,
        "remaining_minutes": max(0, int((expires - now).total_seconds() // 60)),
    }


def acquire(project: str | Path, task: str, agent: str, ttl_minutes: float = 120,
            lease_dir: str | None = None) -> dict[str, Any]:
    if not agent.strip():
        raise LeaseError("Agent name must not be empty")
    ttl = float(ttl_minutes)
    if not 1 <= ttl <= 7 * 24 * 60:
        raise LeaseError("Lease TTL must be between 1 and 10080 minutes")
    root = repo_root(project)
    path = _task_path(root, task, lease_dir)
    now = _now()
    with _locked(path):
        existing = _read(path)
        renewed = False
        if existing:
            current = _view(root, existing, now)
            if not current["expired"] and existing.get("agent") != agent:
                raise LeaseError(
                    f"Task '{task}' is leased by {existing.get('agent')} until {current['expires_at']}; "
                    "wait for expiry or ask the owner to release it"
                )
            if not current["expired"] and existing.get("agent") == agent:
                renewed = True
            acquired_at = existing.get("acquired_at", _iso(now)) if existing.get("agent") == agent else _iso(now)
            acquired = _parse(acquired_at, "acquired_at")
        else:
            acquired = now
        branch = _git(root, "symbolic-ref", "--short", "HEAD")
        commit = _git(root, "rev-parse", "HEAD")
        data = {
            "schema_version": SCHEMA_VERSION,
            "task": task,
            "agent": agent.strip(),
            "branch": branch,
            "commit": commit,
            "acquired_at": _iso(acquired),
            "renewed_at": _iso(now),
            "expires_at": _iso(now + timedelta(minutes=ttl)),
            "ttl_minutes": ttl,
        }
        if lease_dir:
            data["lease_dir"] = lease_dir
        _write(path, data)
        result = _view(root, data, now)
        result["status"] = "renewed" if renewed else "acquired"
        return result


def status(project: str | Path, task: str, lease_dir: str | None = None) -> dict[str, Any]:
    root = repo_root(project)
    path = _task_path(root, task, lease_dir)
    now = _now()
    data = _read(path)
    if data is None:
        return {"status": "no-lease", "task": task, "project": str(root),
                "lease_file": str(path), "notes": "No lease is recorded for this task."}
    return {"status": "active" if not _view(root, data, now)["expired"] else "expired",
            "project": str(root), "lease_file": str(path), "lease": _view(root, data, now)}


def renew(project: str | Path, task: str, agent: str, ttl_minutes: float = 120,
          lease_dir: str | None = None) -> dict[str, Any]:
    return acquire(project, task, agent, ttl_minutes, lease_dir)


def release(project: str | Path, task: str, agent: str, lease_dir: str | None = None) -> dict[str, Any]:
    root = repo_root(project)
    path = _task_path(root, task, lease_dir)
    with _locked(path):
        data = _read(path)
    if data is None:
        return {"status": "no-lease", "task": task, "project": str(root), "lease_file": str(path)}
    if data.get("agent") != agent:
        raise LeaseError(f"Task is leased by {data.get('agent')}, not {agent}; only the owner can release it")
    path.unlink(missing_ok=True)
    return {"status": "released", "task": task, "project": str(root), "lease_file": str(path),
            "agent": agent}


def list_leases(project: str | Path, lease_dir: str | None = None) -> dict[str, Any]:
    root = repo_root(project)
    directory = _lease_dir(root, lease_dir)
    now = _now()
    leases = []
    if directory.is_dir():
        for path in sorted(directory.glob("*.json")):
            data = _read(path)
            if data is not None:
                leases.append(_view(root, data, now))
    return {"status": "ok", "project": str(root), "lease_dir": str(directory), "leases": leases}


def run(args: argparse.Namespace) -> dict[str, Any]:
    action = getattr(args, "lease_action", None)
    if action == "acquire":
        return acquire(args.project, args.task, args.agent, args.ttl_minutes, args.lease_dir)
    if action == "renew":
        return renew(args.project, args.task, args.agent, args.ttl_minutes, args.lease_dir)
    if action == "release":
        return release(args.project, args.task, args.agent, args.lease_dir)
    if action == "status":
        return status(args.project, args.task, args.lease_dir)
    if action == "list":
        return list_leases(args.project, args.lease_dir)
    raise LeaseError("Unknown lease action")


def emit_markdown(result: dict[str, Any]) -> None:
    print(f"# Task lease: {result.get('status')}")
    for key in ("task", "project", "lease_file", "agent", "branch", "commit", "expires_at", "remaining_minutes"):
        if key in result:
            print(f"- {key}: `{result[key]}`")
    lease = result.get("lease")
    if lease:
        print(f"- owner: `{lease.get('agent')}`")
        print(f"- branch: `{lease.get('branch')}`")
        print(f"- commit: `{lease.get('commit')}`")
        print(f"- expires: `{lease.get('expires_at')}`")
        print(f"- remaining: {lease.get('remaining_minutes')} minutes")
    leases = result.get("leases")
    if leases is not None:
        print()
        for item in leases:
            state = "expired" if item.get("expired") else "active"
            print(f"- `{item.get('task')}`: {item.get('agent')} ({state}, until {item.get('expires_at')})")


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project", default=".")
    parser.add_argument("--task", required=True)
    parser.add_argument("--agent", required=True)
    parser.add_argument("--ttl-minutes", type=float, default=120)
    parser.add_argument("--lease-dir", help=f"Override the lease directory (default: {DEFAULT_LEASE_DIR}).")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")


def add_list_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project", default=".")
    parser.add_argument("--lease-dir", help=f"Override the lease directory (default: {DEFAULT_LEASE_DIR}).")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")


def add_status_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project", default=".")
    parser.add_argument("--task", required=True)
    parser.add_argument("--lease-dir", help=f"Override the lease directory (default: {DEFAULT_LEASE_DIR}).")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")


def add_release_arguments(parser: argparse.ArgumentParser) -> None:
    add_arguments(parser)
    parser.set_defaults(ttl_minutes=120)
