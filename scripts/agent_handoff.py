#!/usr/bin/env python3
"""Portable, local-only Git checkpoints and verified agent handoffs."""

from __future__ import annotations

import argparse
import fcntl
import fnmatch
import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import author_provenance

TASK_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
REMOTE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
STATE_DIR = ".agent-state"
CHECKPOINT_SCHEMA_VERSION = 2
UNTRACKED_HASH_LIMIT = 8 * 1024 * 1024
MAX_SNAPSHOT_LIST = 500


class HandoffError(ValueError):
    """Unsafe or unsupported handoff request."""


def git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=False
    )
    if result.returncode:
        raise HandoffError(f"Git command failed: {' '.join(args)}")
    return result.stdout.rstrip("\n")


def repo_root(project: str | Path) -> Path:
    location = Path(project).expanduser().resolve()
    if not location.is_dir():
        raise HandoffError("Project directory does not exist")
    return Path(git(location, "rev-parse", "--show-toplevel")).resolve()


def state_path(root: Path, task: str) -> Path:
    if not TASK_ID.fullmatch(task):
        raise HandoffError("Task ID must use 1-80 letters, numbers, dots, dashes or underscores")
    return root / STATE_DIR / "tasks" / f"{task}.json"


def _exclude_relatives(root: Path, paths: tuple[str, ...] = ()) -> tuple[str, ...]:
    relatives: list[str] = []
    for raw in paths:
        if not raw:
            continue
        path = Path(raw).expanduser()
        try:
            relative = path.resolve().relative_to(root.resolve())
        except (OSError, ValueError):
            continue
        relatives.append(relative.as_posix())
    return tuple(sorted(set(item.strip("/") for item in relatives if item.strip("/"))))


def _is_excluded(relative: str, excludes: tuple[str, ...]) -> bool:
    return any(relative == item or relative.startswith(item.rstrip("/") + "/") for item in excludes)


def fingerprint(root: Path, exclude: tuple[str, ...] = ()) -> dict[str, Any]:
    raw = git(root, "status", "--porcelain=v1", "--untracked-files=all")
    excludes = _exclude_relatives(root, exclude)
    # Exclude generated state and explicit handoff exports; never discard other user changes.
    entries = [line for line in raw.splitlines() if line and
               not line[3:].startswith(f"{STATE_DIR}/") and not _is_excluded(line[3:], excludes)]
    normalized = "\n".join(sorted(entries))
    # Status alone misses content changes when file names and M flags are unchanged.
    # Hash Git's tracked patch locally without writing source or secrets to the state file.
    diff_args = ["diff", "--binary", "HEAD", "--", ".", ":(exclude).agent-state"]
    diff_args.extend(f":(exclude){item}" for item in excludes)
    patch = git(root, *diff_args)
    unstaged_untracked = []
    for line in entries:
        if line.startswith("?? "):
            relative = line[3:]
            candidate = root / relative
            try:
                details = candidate.lstat()
                unstaged_untracked.append([relative, details.st_size, details.st_mtime_ns])
            except OSError:
                unstaged_untracked.append([relative, "missing"])
    content_digest = hashlib.sha256(
        (patch + "\n" + json.dumps(unstaged_untracked, sort_keys=True)).encode("utf-8")
    ).hexdigest()
    try:
        branch = git(root, "symbolic-ref", "--short", "HEAD")
    except HandoffError:
        branch = "DETACHED"
    return {
        "branch": branch,
        "commit": git(root, "rev-parse", "HEAD"),
        "working_tree_changes": len(entries),
        "working_tree_digest": hashlib.sha256(normalized.encode("utf-8")).hexdigest(),
        "content_digest": content_digest,
    }


def mirror_status(root: Path, branch: str, remotes: list[str]) -> dict[str, Any]:
    """Compare a local branch with same-named branches on configured mirror remotes.

    Read-only: only local remote-tracking refs are inspected. A result therefore
    describes the last fetch, not the live remote.
    """
    checks: list[dict[str, Any]] = []
    for remote in remotes:
        reference = f"{remote}/{branch}"
        try:
            tip = git(root, "rev-parse", "--verify", "--quiet", f"refs/remotes/{reference}")
        except HandoffError:
            tip = None
        if not tip:
            checks.append({"remote": remote, "ref": reference, "state": "missing",
                           "mirror_commit": None, "local_ahead": 0, "mirror_ahead": 0})
            continue
        counts = git(root, "rev-list", "--left-right", "--count", f"{reference}...HEAD").split()
        mirror_ahead, local_ahead = (int(counts[0]), int(counts[1])) if len(counts) == 2 else (0, 0)
        if local_ahead and mirror_ahead:
            state = "diverged"
        elif local_ahead:
            state = "mirror-behind"
        elif mirror_ahead:
            state = "mirror-ahead"
        else:
            state = "in-sync"
        checks.append({"remote": remote, "ref": reference, "state": state,
                       "mirror_commit": tip, "local_ahead": local_ahead,
                       "mirror_ahead": mirror_ahead})
    using = next((check for check in checks if check["state"] != "missing"), None)
    if not remotes:
        state = "not-configured"
    elif using is None:
        state = "not-mirrored"
    else:
        state = using["state"]
    return {
        "configured": list(remotes),
        "checks": checks,
        "using": using["remote"] if using else None,
        "state": state,
        "local_only_commits": using["local_ahead"] if using else None,
        "mirror_only_commits": using["mirror_ahead"] if using else None,
        "based_on_last_fetch": using is not None,
    }


def _empty_mirror(configured: list[str], state: str) -> dict[str, Any]:
    return {"configured": list(configured), "checks": [], "using": None, "state": state,
            "local_only_commits": None, "mirror_only_commits": None,
            "based_on_last_fetch": False}


def _mirror_warning(mirror: dict[str, Any]) -> str | None:
    """One human-readable warning for a mirror state, or None when nothing is wrong."""
    remote = mirror.get("using")
    state = mirror["state"]
    if state == "mirror-behind" and remote:
        return (f"{mirror['local_only_commits']} local commit(s) are not on the backup "
                f"remote '{remote}' (as of last fetch); push or mirror them")
    if state == "mirror-ahead" and remote:
        return (f"Backup remote '{remote}' has {mirror['mirror_only_commits']} commit(s) "
                f"not on this branch (as of last fetch); review before continuing")
    if state == "diverged" and remote:
        return (f"Branch and backup remote '{remote}' have diverged "
                f"({mirror['local_only_commits']} local-only, "
                f"{mirror['mirror_only_commits']} backup-only, as of last fetch); "
                f"review before continuing")
    return None


def git_bytes(root: Path, *args: str) -> bytes:
    """Run one Git command and return raw bytes, for binary-safe patches."""
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)
    if result.returncode:
        raise HandoffError(f"Git command failed: {' '.join(args)}")
    return result.stdout


def status_entries(root: Path, exclude: tuple[str, ...] = ()) -> list[tuple[str, str]]:
    """Return ``(XY, path)`` for every change Git reports, minus local state and explicit exports."""
    excludes = _exclude_relatives(root, exclude)
    raw = git_bytes(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    entries: list[tuple[str, str]] = []
    fields = raw.split(b"\0")
    index = 0
    while index < len(fields):
        item = fields[index]
        index += 1
        if len(item) < 4:
            continue
        status = item[:2].decode("ascii", "replace")
        path = item[3:].decode("utf-8", "surrogateescape")
        if status[0] in "RC":
            index += 1  # original path of a rename or copy
        if path.startswith(f"{STATE_DIR}/") or _is_excluded(path, excludes):
            continue
        entries.append((status, path))
    return entries


def _path_digest(path: Path, limit: int) -> tuple[str | None, str]:
    """Hash one untracked path without following symlinks or reading huge files."""
    try:
        details = path.lstat()
    except OSError:
        return None, "missing"
    if stat.S_ISLNK(details.st_mode):
        try:
            target = os.readlink(path)
        except OSError:
            return None, "unreadable"
        return hashlib.sha256(target.encode("utf-8", "surrogateescape")).hexdigest(), "symlink-target"
    if not stat.S_ISREG(details.st_mode):
        return None, "not-a-regular-file"
    if details.st_size > limit:
        return None, "over-limit"
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except OSError:
        return None, "unreadable"
    return digest.hexdigest(), "hashed"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def snapshot_state(root: Path, exclude: tuple[str, ...] = ()) -> dict[str, Any]:
    """Build a versioned, verifiable fingerprint of the working tree.

    A Git tree hash describes committed content only. This snapshot records the
    branch, commit, staged and unstaged patches, and the content of untracked
    files. The coverage block states what is and is not included.
    """
    entries = status_entries(root, exclude)
    staged = [{"path": path, "status": status[0]} for status, path in entries
              if status[0] in "MADRC"]
    unstaged = [{"path": path, "status": status[1]} for status, path in entries
                if status[1] in "MD"]
    untracked: list[dict[str, Any]] = []
    not_hashed: list[str] = []
    for status, path in entries:
        if status != "??":
            continue
        digest, kind = _path_digest(root / path, UNTRACKED_HASH_LIMIT)
        try:
            size = (root / path).lstat().st_size
        except OSError:
            size = None
        untracked.append({"path": path, "bytes": size, "sha256": digest, "state": kind})
        if digest is None:
            not_hashed.append(path)
    excludes = _exclude_relatives(root, exclude)
    patch_args = [f":(exclude){item}" for item in excludes]
    index_patch = git_bytes(root, "diff", "--binary", "--cached", "HEAD", "--", ".", *patch_args)
    worktree_patch = git_bytes(root, "diff", "--binary", "--", ".", *patch_args)
    untracked_material = json.dumps(
        sorted([item["path"], item["bytes"], item["sha256"]] for item in untracked),
        ensure_ascii=False,
    ).encode("utf-8")
    digests = {
        "index": _sha256(index_patch),
        "worktree": _sha256(worktree_patch),
        "untracked": _sha256(untracked_material),
        "status": _sha256("\n".join(sorted(f"{status} {path}" for status, path in entries)).encode("utf-8")),
    }
    try:
        branch = git(root, "symbolic-ref", "--short", "HEAD")
    except HandoffError:
        branch = "DETACHED"
    commit = git(root, "rev-parse", "HEAD")
    head_tree = git(root, "rev-parse", "HEAD^{tree}")
    common = Path(git(root, "rev-parse", "--git-common-dir"))
    common_path = (common if common.is_absolute() else root / common).resolve()
    linked = common_path != (root / ".git").resolve()
    identity = "\0".join([commit, head_tree, digests["index"], digests["worktree"], digests["untracked"]])
    return {
        "schema_version": CHECKPOINT_SCHEMA_VERSION,
        "snapshot_id": _sha256(identity.encode("utf-8")),
        "branch": branch,
        "commit": commit,
        "head_tree": head_tree,
        "worktree": str(root),
        "git_common_dir": str(common_path),
        "linked_worktree": linked,
        "changes": {
            "tracked_staged": staged[:MAX_SNAPSHOT_LIST],
            "tracked_unstaged": unstaged[:MAX_SNAPSHOT_LIST],
            "untracked": untracked[:MAX_SNAPSHOT_LIST],
            "counts": {
                "staged": len(staged),
                "unstaged": len(unstaged),
                "untracked": len(untracked),
                "total": len(entries),
            },
            "truncated": any(len(items) > MAX_SNAPSHOT_LIST
                             for items in (staged, unstaged, untracked)),
        },
        "digests": digests,
        "coverage": {
            "includes": [
                "committed tree (commit and tree hash)",
                "staged content (index vs HEAD patch)",
                "unstaged content (worktree vs index patch)",
                f"untracked file content up to {UNTRACKED_HASH_LIMIT} bytes",
            ],
            "excludes": [
                "ignored files (.gitignore)",
                "submodule worktree contents",
                STATE_DIR,
                "untracked files above the size limit",
                "file modes, timestamps and ownership",
            ],
            "untracked_hash_limit_bytes": UNTRACKED_HASH_LIMIT,
            "untracked_not_hashed": not_hashed[:MAX_SNAPSHOT_LIST],
            "notes": [
                "A Git tree hash is not a working-tree fingerprint",
                "Symlinks are hashed by target text, never followed",
            ],
        },
    }


def snapshot_diff(previous: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    """Compare two snapshots by path, reporting per-class additions and removals."""
    def by_path(items: list[dict[str, Any]] | None) -> dict[str, dict[str, Any]]:
        return {item["path"]: item for item in items or []}

    changes: dict[str, Any] = {}
    for klass in ("tracked_staged", "tracked_unstaged", "untracked"):
        before = by_path((previous.get("changes") or {}).get(klass))
        after = by_path((current.get("changes") or {}).get(klass))
        added = sorted(set(after) - set(before))
        removed = sorted(set(before) - set(after))
        modified = sorted(
            path for path in set(before) & set(after)
            if before[path].get("sha256") != after[path].get("sha256")
            or before[path].get("status") != after[path].get("status")
        )
        changes[klass] = {
            "counts": {"added": len(added), "removed": len(removed), "modified": len(modified)},
            "added": added[:20],
            "removed": removed[:20],
            "modified": modified[:20],
        }
    return {
        "consistent": previous.get("snapshot_id") == current.get("snapshot_id"),
        "previous_snapshot_id": previous.get("snapshot_id"),
        "current_snapshot_id": current.get("snapshot_id"),
        "changes": changes,
    }


def sync_status(root: Path, mirror_remotes: tuple[str, ...] = ()) -> dict[str, Any]:
    """Read-only local Git sync status; never fetches, pushes or mutates refs."""
    mirrors = [name for name in mirror_remotes if name]
    try:
        branch = git(root, "symbolic-ref", "--short", "HEAD")
    except HandoffError:
        branch = "DETACHED"
    detached = branch == "DETACHED"
    upstream: str | None = None
    try:
        upstream = git(root, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}")
    except HandoffError:
        upstream = None
    ahead = 0
    behind = 0
    if upstream:
        counts = git(root, "rev-list", "--left-right", "--count", f"{upstream}...HEAD").split()
        if len(counts) == 2:
            behind, ahead = int(counts[0]), int(counts[1])
    if detached or upstream is not None:
        mirror = _empty_mirror(mirrors, "not-applicable")
    elif not mirrors:
        mirror = _empty_mirror([], "not-configured")
    else:
        mirror = mirror_status(root, branch, mirrors)
    raw = git(root, "status", "--porcelain=v1", "--untracked-files=all")
    dirty = len([line for line in raw.splitlines() if line and
                 not line[3:].startswith(f"{STATE_DIR}/")])
    try:
        last_commit = git(root, "log", "-1", "--format=%cI")
    except HandoffError:
        last_commit = None
    try:
        commit = git(root, "rev-parse", "HEAD")
    except HandoffError:
        commit = None
    warnings: list[str] = []
    if detached:
        warnings.append("Detached HEAD: commits are not on a branch and are easy to lose; create a branch before continuing")
    elif not upstream:
        warning = _mirror_warning(mirror)
        if warning:
            warnings.append(warning)
        elif mirror["state"] != "in-sync":
            warnings.append("Current branch has no upstream: commits are local-only; push when the work is reviewed")
    if ahead > 0:
        warnings.append(f"{ahead} local commit(s) are not on the remote; push when the work is reviewed")
    if behind > 0:
        warnings.append(f"Remote-tracking branch is {behind} commit(s) ahead; fetch/rebase or merge before handoff")
    if dirty > 0:
        warnings.append(f"{dirty} uncommitted change(s); commit or record them before handoff")
    notes = ["Tracking refs may be stale: no fetch or network call was made"]
    if mirror["based_on_last_fetch"]:
        notes.append("Mirror comparison uses the last fetch of the configured mirror remote")
    return {
        "branch": branch,
        "upstream": upstream,
        "has_upstream": upstream is not None,
        "ahead": ahead,
        "behind": behind,
        "dirty": dirty,
        "detached": detached,
        "last_commit": last_commit,
        "commit": commit,
        "mirror": mirror,
        "warnings": warnings,
        "tracking_refs_may_be_stale": upstream is not None or mirror["based_on_last_fetch"],
        "notes": notes,
    }


def _mirror_summary_action(mirror: dict[str, Any]) -> str | None:
    remote = mirror.get("using")
    state = mirror["state"]
    if state == "mirror-behind" and remote:
        return (f"Push {mirror['local_only_commits']} local commit(s) to the backup remote "
                f"'{remote}', or run the mirror.")
    if state == "mirror-ahead" and remote:
        return (f"Backup remote '{remote}' has {mirror['mirror_only_commits']} commit(s) not on "
                f"this branch; review before continuing.")
    if state == "diverged" and remote:
        return f"Branch and backup remote '{remote}' have diverged; review before continuing."
    return None


def sync_summary(project: str | Path, *, dirty_threshold: int = 20,
                 mirror_remotes: tuple[str, ...] = ()) -> dict[str, Any]:
    """Compact project-state summary for end-of-block/handoff reminders."""
    root = repo_root(Path(project))
    status = sync_status(root, mirror_remotes=mirror_remotes)
    mirror = status["mirror"]
    dirty_threshold = max(1, int(dirty_threshold))
    actions: list[str] = []
    if status["detached"]:
        actions.append("Create or switch back to a branch before continuing.")
    if not status["has_upstream"]:
        mirror_action = _mirror_summary_action(mirror)
        if mirror_action:
            actions.append(mirror_action)
        elif mirror["state"] != "in-sync":
            actions.append("This branch has no upstream; push it after review or create one.")
    if status["ahead"]:
        actions.append(f"Push {status['ahead']} local commit(s) after review.")
    if status["behind"]:
        actions.append(f"Fetch/rebase or merge; the remote-tracking branch is {status['behind']} commit(s) ahead.")
    if status["dirty"]:
        actions.append(f"Review and commit/checkpoint {status['dirty']} uncommitted change(s).")
    commit_suggested = status["dirty"] >= dirty_threshold
    mirror_risk = mirror["state"] in ("mirror-behind", "mirror-ahead", "diverged")
    untracked_risk = not status["has_upstream"] and mirror["state"] != "in-sync"
    checkpoint_suggested = bool(status["dirty"] or status["ahead"] or status["behind"]
                                or status["detached"] or mirror_risk or untracked_risk)
    if not actions:
        actions.append("Working tree and branch are clean.")
    summary = (
        f"{root.name} \u00b7 {status['branch']}: "
        f"{status['dirty']} dirty, {status['ahead']} ahead, {status['behind']} behind, "
        f"upstream={'yes' if status['has_upstream'] else 'no'}"
    )
    if mirror["state"] not in ("not-configured", "not-applicable"):
        summary += f", mirror={mirror['using'] or 'none'} {mirror['state']}"
    return {
        "status": "ok",
        "project": str(root),
        "summary": summary,
        "branch": status["branch"],
        "upstream": status["upstream"],
        "has_upstream": status["has_upstream"],
        "ahead": status["ahead"],
        "behind": status["behind"],
        "dirty": status["dirty"],
        "detached": status["detached"],
        "last_commit": status["last_commit"],
        "commit": status["commit"],
        "mirror": mirror,
        "dirty_threshold": dirty_threshold,
        "commit_suggested": commit_suggested,
        "checkpoint_suggested": checkpoint_suggested,
        "actions": actions,
        "notes": ["Read-only summary; no commit, push, fetch or branch change was made."],
    }


def sync_report(args: argparse.Namespace) -> dict[str, Any]:
    root = repo_root(args.project)
    status = sync_status(root, mirror_remotes=tuple(getattr(args, "mirror_remote", []) or []))
    return {
        "status": "ok",
        "project": str(root),
        "git": status,
        "warnings": status["warnings"],
        "notes": "Read-only local Git status; no fetch, push or repository mutation executed",
    }


def worktree_paths(root: Path) -> list[Path]:
    """Return the main and linked worktrees for a repository."""
    raw = git(root, "worktree", "list", "--porcelain")
    paths = []
    for line in raw.splitlines():
        if line.startswith("worktree "):
            paths.append(Path(line[len("worktree "):]).resolve())
    if not paths:
        paths = [root]
    unique = []
    seen = set()
    for path in paths:
        if path not in seen:
            seen.add(path)
            unique.append(path)
    return unique


def load_registry_data(path: Path) -> tuple[list[Path], list[dict[str, str]], list[str]]:
    """Load projects, ignore rules, and mirror remotes from a registry.

    Accepts the original bare list or an object with ``projects``, an optional
    ``ignore`` list of match rules, and an optional ``mirror_remotes`` list of
    remote names. Unknown top-level keys are ignored by older readers, including
    the Swift menu-bar helper.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HandoffError(f"Registry is unreadable: {path}") from exc
    ignore: list[dict[str, str]] = []
    mirrors: list[str] = []
    if isinstance(data, dict):
        ignore = data.get("ignore", [])
        raw_mirrors = data.get("mirror_remotes", [])
        projects = data.get("projects")
        if not isinstance(raw_mirrors, list) or any(
            not isinstance(item, str) or not item.strip() for item in raw_mirrors
        ):
            raise HandoffError("Registry 'mirror_remotes' must be a list of remote names")
        for name in (item.strip() for item in raw_mirrors):
            if not REMOTE_NAME.fullmatch(name):
                raise HandoffError(f"Invalid mirror remote name: {name}")
            mirrors.append(name)
    else:
        projects = data
    if not isinstance(projects, list) or not all(isinstance(item, str) for item in projects):
        raise HandoffError("Registry must be a JSON list or an object with a 'projects' list")
    if not isinstance(ignore, list) or not all(isinstance(item, dict) for item in ignore):
        raise HandoffError("Registry 'ignore' must be a list of objects")
    rules: list[dict[str, str]] = []
    for item in ignore:
        rule = {key: str(value) for key, value in item.items() if key in ("path", "project", "branch", "reason")}
        if not any(rule.get(key) for key in ("path", "project", "branch")):
            raise HandoffError("Each ignore rule needs a path, project or branch")
        rules.append(rule)
    return [Path(item) for item in projects], rules, mirrors


def load_registry(path: Path) -> list[Path]:
    """Backward-compatible project-only loader."""
    return load_registry_data(path)[0]


def _ignored_by(item: dict[str, Any], rules: list[dict[str, str]]) -> dict[str, str] | None:
    """Return the first ignore rule matching a worktree item, if any."""
    if not rules:
        return None
    path = str(Path(item["path"]).expanduser().resolve())
    project = str(Path(item["project"]).expanduser().resolve())
    branch = item.get("branch", "")
    for rule in rules:
        rule_path = rule.get("path")
        rule_project = rule.get("project")
        rule_branch = rule.get("branch")
        if rule_path and path != str(Path(rule_path).expanduser().resolve()):
            continue
        if rule_project and project != str(Path(rule_project).expanduser().resolve()):
            continue
        if rule_branch and not fnmatch.fnmatchcase(branch, rule_branch):
            continue
        return rule
    return None


def fetch_remotes(root: Path, timeout: float) -> str | None:
    """Fetch one repository's remotes; return an error note instead of raising."""
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "fetch", "--quiet", "--prune"],
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    if result.returncode != 0:
        return result.stderr.decode("utf-8", "replace").strip() or f"git fetch exited {result.returncode}"
    return None


MAX_NOTIFICATION_BODY = 120
MAX_NOTIFICATION_PART = 44
MAX_NOTIFICATION_PROJECT = 16


def _notification_part(item: dict[str, Any], show_project: bool) -> str:
    detail = (item.get("warnings") or ["needs review"])[0]
    label = ""
    if show_project:
        name = Path(item.get("project") or item["path"]).name
        label = name if len(name) <= MAX_NOTIFICATION_PROJECT else name[:MAX_NOTIFICATION_PROJECT - 1] + "…"
    part = f"{label} {item['branch']}: {detail}" if label else f"{item['branch']}: {detail}"
    if len(part) > MAX_NOTIFICATION_PART:
        part = part[:MAX_NOTIFICATION_PART - 1] + "…"
    return part


def _compact_notification(items: list[dict[str, Any]]) -> tuple[str, str, str]:
    """Build a notification body that survives macOS truncation.

    macOS cuts long bodies after roughly two lines, so the body keeps at most two
    worktree entries, never repeats a directory name that the branch already
    starts with, and collapses the rest into a "+N more" suffix.
    """
    title = "Skill Atlas"
    projects = {item.get("project") or item["path"] for item in items}
    show_project = len(projects) > 1
    suffix = "s" if len(items) != 1 else ""
    subtitle = f"{len(items)} repository issue{suffix}"
    parts = [_notification_part(item, show_project) for item in items[:2]]
    if len(items) > 2:
        parts.append(f"+{len(items) - 2} more")
    body = " · ".join(parts)
    if len(body) > MAX_NOTIFICATION_BODY:
        body = parts[0] + f" · +{len(items) - 1} more"
    return title, subtitle, body


def _send_macos_notification(title: str, subtitle: str, body: str, sound: str | None = "Glass") -> None:
    def quote(value: str) -> str:
        return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'
    suffix = f" sound name {quote(sound)}" if sound else ""
    script = f"display notification {quote(body)} with title {quote(title)} subtitle {quote(subtitle)}{suffix}"
    try:
        subprocess.run(["osascript", "-e", script], capture_output=True, timeout=15, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return


def _append_notification_log(log_path: Path, entries: list[dict[str, Any]], channel: str) -> None:
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps({
                "at": datetime.now(timezone.utc).isoformat(),
                "channel": channel,
                "items": [
                    {
                        "path": item["path"],
                        "branch": item["branch"],
                        "warnings": item["warnings"],
                    }
                    for item in entries
                ],
            }, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _recent_activity(root: Path) -> float | None:
    """Latest mtime of a dirty path or the last commit, used for idle suppression."""
    latest: float | None = None
    try:
        raw = git(root, "status", "--porcelain=v1", "-z", "--untracked-files=all")
    except HandoffError:
        raw = ""
    for record in raw.split("\0"):
        if not record:
            continue
        relative = record[3:]
        if relative.startswith(f"{STATE_DIR}/"):
            continue
        try:
            latest = max(latest or 0, (root / relative).lstat().st_mtime)
        except OSError:
            continue
    try:
        latest = max(latest or 0, float(git(root, "log", "-1", "--format=%ct")))
    except (HandoffError, ValueError):
        pass
    return latest


def sync_notify(args: argparse.Namespace) -> dict[str, Any]:
    """Check registered projects and notify only when a push-related warning appears."""
    projects: list[Path] = [Path(item) for item in getattr(args, "project", [])]
    registry = getattr(args, "registry", None)
    ignore_rules: list[dict[str, str]] = []
    registry_mirrors: list[str] = []
    if registry:
        registry_projects, ignore_rules, registry_mirrors = load_registry_data(Path(registry))
        projects.extend(registry_projects)
    cli_mirrors = [name for name in (getattr(args, "mirror_remote", None) or []) if name]
    mirror_remotes = tuple(cli_mirrors or registry_mirrors)
    channel = getattr(args, "channel", "macos")
    min_interval = max(0.0, float(getattr(args, "min_interval", 60)))
    include_dirty = bool(getattr(args, "include_dirty", False))
    dirty_min_files = max(1, int(getattr(args, "dirty_min_files", 1)))
    do_fetch = bool(getattr(args, "fetch", False))
    idle_minutes = max(0.0, float(getattr(args, "idle_minutes", 0)))
    force_after_minutes = max(0.0, float(getattr(args, "force_after_minutes", 0)))
    sound = getattr(args, "sound", "Glass")
    state_path = Path(getattr(args, "state", None) or (Path.home() / ".cache" / "skill-atlas" / "sync-notify.json"))
    log_path = Path(getattr(args, "log", None) or (Path.home() / ".cache" / "skill-atlas" / "sync-notify.log"))
    fetch_timeout = max(1.0, float(getattr(args, "fetch_timeout", 10)))
    if getattr(args, "test_notification", False):
        title, subtitle, body = "Skill Atlas test notification", "Notification delivery test", "If you see this, macOS notifications work."
        if channel == "macos":
            _send_macos_notification(title, subtitle, body, sound)
        elif channel == "stderr":
            print(f"{title} · {subtitle}: {body}")
        elif channel != "json":
            raise HandoffError("channel must be macos, stderr or json")
        _append_notification_log(log_path, [{
            "path": "test", "branch": "-", "warnings": ["test notification"]
        }], channel)
        return {
            "status": "test-notification",
            "channel": channel,
            "notified": [],
            "suppressed": [],
            "skipped": [],
            "fetch_errors": [],
            "state_file": str(state_path),
            "log_file": str(log_path),
            "fetch": False,
            "notes": "Test notification sent; no repository was checked",
        }
    if not projects:
        raise HandoffError("Provide at least one --project or a --registry file")
    try:
        state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {}
    except (OSError, ValueError):
        state = {}
    if not isinstance(state, dict):
        state = {}
    now = time.time()
    actionable: list[dict[str, Any]] = []
    ignored: list[dict[str, Any]] = []
    suppressed: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    fetch_errors: list[dict[str, str]] = []
    for project in projects:
        try:
            root = repo_root(project)
        except HandoffError as exc:
            skipped.append({"project": str(project), "reason": str(exc)})
            continue
        if do_fetch:
            error = fetch_remotes(root, fetch_timeout)
            if error:
                fetch_errors.append({"project": str(root), "error": error})
        for path in worktree_paths(root):
            key_path = str(path)
            if key_path in seen_paths:
                continue
            seen_paths.add(key_path)
            try:
                status = sync_status(path, mirror_remotes=mirror_remotes)
            except HandoffError as exc:
                skipped.append({"project": key_path, "reason": str(exc)})
                continue
            warnings = []
            if status["detached"]:
                warnings.append("detached HEAD")
            if not status["has_upstream"]:
                mirror = status["mirror"]
                if mirror["state"] == "mirror-behind":
                    warnings.append(f"{mirror['local_only_commits']} not in backup")
                elif mirror["state"] == "mirror-ahead":
                    warnings.append(f"backup ahead by {mirror['mirror_only_commits']}")
                elif mirror["state"] == "diverged":
                    warnings.append("diverged from backup")
                elif mirror["state"] != "in-sync":
                    warnings.append("no upstream")
            if status["ahead"]:
                warnings.append(f"{status['ahead']} unpushed commit(s)")
            if status["behind"]:
                warnings.append(f"behind remote by {status['behind']} commit(s)")
            if include_dirty and status["dirty"] >= dirty_min_files:
                warnings.append(f"{status['dirty']} uncommitted change(s)")
            if not warnings:
                state.pop(key_path, None)
                continue
            item = {
                "project": str(root),
                "path": key_path,
                "branch": status["branch"],
                "has_upstream": status["has_upstream"],
                "ahead": status["ahead"],
                "behind": status["behind"],
                "dirty": status["dirty"],
                "detached": status["detached"],
                "commit": status["commit"],
                "mirror": status["mirror"]["state"],
                "mirror_remote": status["mirror"]["using"],
                "warnings": warnings,
            }
            rule = _ignored_by(item, ignore_rules)
            if rule is not None:
                state.pop(key_path, None)
                ignored.append({**item, "reason": rule.get("reason", "ignored by registry")})
                continue
            # The dedupe key stays on Git fields so state written by 0.16.5 still
            # matches after upgrade. A mirror change that matters also empties the
            # warning list, which removes the entry instead of rewriting the key.
            key = "|".join(str(item[field]) for field in
                           ("path", "branch", "commit", "ahead", "behind", "has_upstream", "detached"))
            previous = state.get(key_path) or {}
            same_key = previous.get("key") == key
            first_seen = float(previous.get("first_seen_at", now)) if same_key else now
            notified_at = float(previous.get("notified_at", 0))
            interval_ok = (not same_key) or (now - notified_at) >= min_interval * 60
            recent_activity = False
            if idle_minutes > 0:
                last_activity = _recent_activity(path)
                recent_activity = last_activity is not None and (now - last_activity) < idle_minutes * 60
            force_due = (
                force_after_minutes > 0
                and same_key
                and (now - first_seen) >= force_after_minutes * 60
                and interval_ok
            )
            if recent_activity and not force_due:
                suppressed.append({**item, "reason": "recent activity"})
                state[key_path] = {"key": key, "first_seen_at": first_seen, "notified_at": notified_at}
                continue
            if not interval_ok and not force_due:
                suppressed.append(item)
                state[key_path] = {"key": key, "first_seen_at": first_seen, "notified_at": notified_at}
                continue
            actionable.append(item)
            state[key_path] = {"key": key, "first_seen_at": now, "notified_at": now}
    if actionable:
        title, subtitle, body = _compact_notification(actionable)
        if channel == "macos":
            _send_macos_notification(title, subtitle, body, sound)
        elif channel == "stderr":
            print(f"{title} · {subtitle}: {body}")
        elif channel == "json":
            pass
        else:
            raise HandoffError("channel must be macos, stderr or json")
        _append_notification_log(log_path, actionable, channel)
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError:
        pass
    result = {
        "status": "notified" if actionable else "clean",
        "channel": channel,
        "checked": len(seen_paths),
        "notified": actionable,
        "ignored": ignored,
        "suppressed": suppressed,
        "skipped": skipped,
        "fetch_errors": fetch_errors,
        "state_file": str(state_path),
        "log_file": str(log_path),
        "idle_minutes": idle_minutes,
        "force_after_minutes": force_after_minutes,
        "dirty_min_files": dirty_min_files,
        "fetch": do_fetch,
        "notes": "Read-only Git checks; notifications only, never push/commit/fetch unless --fetch was supplied",
    }
    return result


def render_portable_handoff(state: dict[str, Any]) -> str:
    """Render a credential-free Markdown handoff that any agent or person can read."""
    git_state = state.get("git") or {}
    sync = git_state.get("sync") or {}
    lines = [
        f"# Agent handoff — {state.get('task', 'task')}",
        "",
        f"- project: `{state.get('project', '')}`",
        f"- task: `{state.get('task', '')}`",
        f"- kind: `{state.get('kind', 'handoff')}`",
        f"- agent: `{state.get('agent', '')}`",
        f"- recorded_at: `{state.get('recorded_at', '')}`",
        f"- branch: `{git_state.get('branch', 'unknown')}`",
        f"- commit: `{git_state.get('commit', 'unknown')}`",
        f"- working tree changes: {git_state.get('working_tree_changes', 0)}",
        f"- upstream: `{sync.get('upstream') or 'none'}`",
        f"- ahead: {sync.get('ahead', 0)}",
        f"- behind: {sync.get('behind', 0)}",
        f"- dirty: {sync.get('dirty', 0)}",
        "",
        "## Summary",
        "",
        str(state.get("summary", "")).strip() or "_Not provided._",
        "",
        "## Completed",
        "",
    ]
    completed = state.get("completed") or []
    lines.extend([f"- {item}" for item in completed] or ["- _None recorded._"])
    lines.extend(["", "## Remaining", ""])
    remaining = state.get("remaining") or []
    lines.extend([f"- {item}" for item in remaining] or ["- _None recorded._"])
    lines.extend(["", "## Next action", "", str(state.get("next_action", "")).strip() or "_Not provided._", ""])
    tests = state.get("tests") or {}
    lines.extend([
        "## Tests",
        "",
        f"- command: `{tests.get('command') or 'not recorded'}`",
        f"- result: `{tests.get('result', 'not-run')}`",
        f"- evidence: `{tests.get('evidence', 'agent-reported')}`",
        "",
        "## Warnings",
        "",
    ])
    warnings = sync.get("warnings") or git_state.get("warnings") or []
    lines.extend([f"- {item}" for item in warnings] or ["- _None recorded._"])
    lines.extend([
        "",
        "## Notes",
        "",
        "- This file is a compact, structured handoff; it is not proof that tests ran or that the next agent loaded it.",
        "- Do not add API keys, cookies, tokens, credentials, or private conversation dumps.",
        "- Verify Git state and run the project tests before continuing.",
        "",
    ])
    body = "\n".join(lines)
    prefix = author_provenance.header_prefix(state)
    return prefix + body if prefix else body


def _web_prompt(state: dict[str, Any], tree: str, diff: str | None) -> str:
    git_state = state.get("git") or {}
    sync = git_state.get("sync") or {}
    tests = state.get("tests") or {}
    project = Path(state.get("project") or ".").name
    lines = [
        f"# Web Agent Handoff — {state.get('task', 'task')}",
        "",
        "You are taking over a local software task from another agent. You cannot access",
        "the repository directly, so the human will copy this bundle and bring your",
        "answer back. Work only from the evidence below; do not pretend you ran tests,",
        "opened files, or saw the runtime.",
        "",
        "## Project",
        "",
        f"- name: `{project}`",
        f"- agent: `{state.get('agent', '')}`",
        f"- task: `{state.get('task', '')}`",
        f"- recorded_at: `{state.get('recorded_at', '')}`",
        f"- branch: `{git_state.get('branch', 'unknown')}`",
        f"- commit: `{git_state.get('commit', 'unknown')}`",
        f"- upstream: `{sync.get('upstream') or 'none'}`",
        f"- ahead/behind: {sync.get('ahead', 0)} / {sync.get('behind', 0)}",
        f"- dirty files: {sync.get('dirty', 0)}",
        "",
        "## Your task",
        "",
        str(state.get("summary", "")).strip() or "_Not provided._",
        "",
        "## Completed by the previous agent",
        "",
    ]
    completed = state.get("completed") or []
    lines.extend([f"- {item}" for item in completed] or ["- _None recorded._"])
    lines.extend(["", "## Remaining", ""])
    remaining = state.get("remaining") or []
    lines.extend([f"- {item}" for item in remaining] or ["- _None recorded._"])
    lines.extend(["", "## Next action", "", str(state.get("next_action", "")).strip() or "_Not provided._", ""])
    lines.extend([
        "## Tests",
        "",
        f"- command: `{tests.get('command') or 'not recorded'}`",
        f"- previous result: `{tests.get('result', 'not-run')}` (agent-reported, not independently verified)",
        "",
        "## What to return",
        "",
        "1. A short plan and assumptions.",
        "2. A unified diff or exact file-by-file replacement instructions; do not claim you applied them.",
        "3. Any tests/checks the human should run.",
        "4. Remaining risks or unknowns.",
        "",
        "## Project tree (bounded)",
        "",
        "```text",
        tree,
        "```",
        "",
    ])
    if diff is not None:
        lines.extend([
            "## Working tree diff",
            "",
            "The human explicitly included the local diff. Review it for secrets or private",
            "data before sharing; it is not proof that the diff was applied.",
            "",
            "```diff",
            diff if diff.strip() else "(no tracked working-tree changes)",
            "```",
            "",
        ])
    lines.extend([
        "## Boundaries",
        "",
        "- Do not ask for or use API keys, cookies, credentials or session data.",
        "- Do not assume your patch applies cleanly; the human will review and test it.",
        "- Do not claim you edited the local repository.",
        "- The provenance header names who prepared this bundle. It is not a signature and it is not proof that tests ran.",
        "",
    ])
    body = "\n".join(lines)
    prefix = author_provenance.header_prefix(state)
    return prefix + body if prefix else body


def _bounded_tree(root: Path, limit: int = 80) -> str:
    skip = {".git", "node_modules", "__pycache__", ".venv", ".agent-state", ".skill-atlas"}
    rows: list[str] = []
    try:
        entries = sorted(root.iterdir(), key=lambda item: (not item.is_dir(), item.name))
    except OSError:
        return "(tree unavailable)"
    for entry in entries:
        if entry.name in skip or entry.name.startswith(".DS_Store"):
            continue
        suffix = "/" if entry.is_dir() else ""
        rows.append(f"{entry.name}{suffix}")
        if len(rows) >= limit:
            rows.append("…")
            break
    return "\n".join(rows) or "(empty)"


def write_web_handoff(state: dict[str, Any], directory: str | Path, *, include_diff: bool = False) -> dict[str, Any]:
    root = Path(state.get("project") or ".").expanduser()
    target = Path(directory).expanduser()
    target.mkdir(parents=True, exist_ok=True)
    tree = _bounded_tree(root)
    diff_text = None
    warnings: list[str] = []
    if include_diff:
        try:
            diff_text = git(root, "diff", "--no-ext-diff", "--", ".")
        except HandoffError as exc:
            warnings.append(f"working-tree diff unavailable: {exc}")
            diff_text = None
        if diff_text and len(diff_text) > 200_000:
            diff_text = diff_text[:200_000] + "\n… diff truncated at 200 KB"
            warnings.append("working-tree diff truncated at 200 KB")
        warnings.append("working-tree diff included; review it for secrets before sharing")
    files: dict[str, str] = {}
    handoff = target / "HANDOFF.md"
    handoff.write_text(render_portable_handoff(state), encoding="utf-8")
    files["handoff"] = str(handoff)
    prompt = target / "WEB_AGENT_PROMPT.md"
    prompt.write_text(_web_prompt(state, tree, diff_text), encoding="utf-8")
    files["prompt"] = str(prompt)
    tree_path = target / "PROJECT_TREE.txt"
    tree_path.write_text(tree + "\n", encoding="utf-8")
    files["tree"] = str(tree_path)
    if include_diff:
        diff_path = target / "CHANGES.diff"
        diff_path.write_text((diff_text or "") + ("\n" if diff_text else ""), encoding="utf-8")
        files["diff"] = str(diff_path)
    return {
        "directory": str(target),
        "files": files,
        "include_diff": include_diff,
        "warnings": warnings,
        "notes": "Manual web-agent bundle only; nothing was uploaded or sent to a provider.",
    }


def write_portable_handoff(state: dict[str, Any], path: str | Path) -> Path:
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_portable_handoff(state), encoding="utf-8")
    return target


def _optional_count(value: Any, flag: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise HandoffError(f"--{flag} must be a non-negative integer")
    return value


def build_test_record(args: argparse.Namespace, recorded_at: str,
                      snapshot_id: str | None) -> dict[str, Any]:
    """Build the test block. Skill Atlas never runs tests, so evidence stays agent-reported."""
    result = getattr(args, "test_result", "not-run")
    command = (getattr(args, "test_command", None) or "").strip() or None
    exit_code = getattr(args, "test_exit_code", None)
    passed = _optional_count(getattr(args, "test_passed", None), "test-passed")
    failed = _optional_count(getattr(args, "test_failed", None), "test-failed")
    skipped = _optional_count(getattr(args, "test_skipped", None), "test-skipped")
    duration = getattr(args, "test_duration", None)
    executed_at = getattr(args, "test_executed_at", None)
    if exit_code is not None:
        if isinstance(exit_code, bool) or not isinstance(exit_code, int) or exit_code < 0:
            raise HandoffError("--test-exit-code must be a non-negative integer")
    if result == "not-run":
        if command or any(value is not None for value in
                          (exit_code, passed, failed, skipped, duration, executed_at)):
            raise HandoffError("Test details require --test-result passed or failed")
        return {"command": None, "result": "not-run", "evidence": "not-run", "status": "not-run",
                "snapshot_id": None, "executed_at": None, "executed_at_source": None,
                "exit_code": None, "counts": None, "duration_seconds": None}
    if not command:
        raise HandoffError("A passed or failed test result requires --test-command")
    if result == "passed" and exit_code not in (None, 0):
        raise HandoffError("A passed result cannot have a non-zero --test-exit-code")
    if result == "passed" and failed not in (None, 0):
        raise HandoffError("A passed result cannot report failed tests")
    if result == "failed" and failed == 0 and passed is not None:
        raise HandoffError("A failed result with counts must report at least one failed test")
    counts = None
    if any(value is not None for value in (passed, failed, skipped)):
        counts = {"passed": passed or 0, "failed": failed or 0, "skipped": skipped or 0}
    if duration is not None:
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or duration < 0:
            raise HandoffError("--test-duration must be a non-negative number")
        duration = float(duration)
    source = "checkpoint-time"
    if executed_at is None:
        executed_at = recorded_at
    else:
        try:
            parsed = datetime.fromisoformat(str(executed_at).replace("Z", "+00:00"))
        except ValueError as exc:
            raise HandoffError("--test-executed-at must be an ISO 8601 timestamp") from exc
        if parsed.tzinfo is None:
            raise HandoffError("--test-executed-at must include a timezone")
        source = "reported"
    return {
        "command": command,
        "result": result,
        "evidence": "agent-reported",
        "status": "bound" if snapshot_id else "unbound",
        "snapshot_id": snapshot_id,
        "executed_at": executed_at,
        "executed_at_source": source,
        "exit_code": exit_code,
        "counts": counts,
        "duration_seconds": duration,
    }


def test_evidence_status(tests: dict[str, Any] | None, current_snapshot_id: str | None,
                         snapshot_diff: dict[str, Any] | None = None) -> dict[str, Any]:
    """Describe whether a stored test claim still applies to the current workspace."""
    tests = tests or {}
    if tests.get("result", "not-run") == "not-run":
        return {"status": "not-run", "reason": "No test result recorded"}
    bound = tests.get("snapshot_id")
    if not bound:
        return {"status": "unbound",
                "reason": "Record has no bound snapshot; validity cannot be checked"}
    if bound == current_snapshot_id:
        return {"status": "valid", "snapshot_id": bound}
    changes: dict[str, Any] = {}
    for klass, detail in ((snapshot_diff or {}).get("changes") or {}).items():
        counts = detail.get("counts") or {}
        if any(counts.values()):
            changes[klass] = counts
    return {"status": "stale", "snapshot_id": bound,
            "current_snapshot_id": current_snapshot_id,
            "reason": "The workspace changed after the test evidence was bound",
            "changes": changes}


FACT_KINDS = ("invariant", "decision", "rejected-alternative", "trap", "verification")
MAX_CRITICAL_FACTS = 50


def build_critical_facts(values: list[str] | None) -> list[dict[str, Any]]:
    """Turn --critical-fact strings into ided records; kind prefix is optional."""
    facts: list[dict[str, Any]] = []
    for raw in values or []:
        text = (raw or "").strip()
        if not text:
            raise HandoffError("--critical-fact cannot be empty")
        kind = "fact"
        lowered = text.lower()
        for candidate in FACT_KINDS:
            prefix = candidate + ":"
            if lowered.startswith(prefix):
                kind = candidate
                text = text[len(prefix):].strip()
                break
        if not text:
            raise HandoffError("--critical-fact needs a description after its kind")
        if len(text) > 300:
            raise HandoffError("--critical-fact must be at most 300 characters")
        if not text.isprintable() and "\n" not in text:
            raise HandoffError("--critical-fact contains control characters")
        digest = hashlib.sha256(f"{kind}:{text}".encode("utf-8")).hexdigest()[:10]
        facts.append({"id": "cf_" + digest, "kind": kind, "text": text})
    if len(facts) > MAX_CRITICAL_FACTS:
        raise HandoffError(f"At most {MAX_CRITICAL_FACTS} critical facts are allowed")
    return facts


def write_checkpoint(args: argparse.Namespace) -> dict[str, Any]:
    root = repo_root(args.project)
    target = state_path(root, args.task)
    export_excludes = tuple(
        str(item) for item in (getattr(args, "export", None), getattr(args, "web_export", None)) if item
    )
    git_state = fingerprint(root, export_excludes)
    git_state["sync"] = sync_status(root)
    snapshot = snapshot_state(root, export_excludes)
    recorded_at = datetime.now(timezone.utc).isoformat()
    tests = build_test_record(args, recorded_at, snapshot["snapshot_id"])
    facts = build_critical_facts(getattr(args, "critical_fact", None))
    provenance = author_provenance.record_from_values(args.agent, recorded_at, args.task, str(root))
    state = {
        "schema_version": CHECKPOINT_SCHEMA_VERSION,
        "project": str(root),
        "task": args.task,
        "kind": args.command,
        "recorded_at": recorded_at,
        "agent": args.agent,
        "summary": args.summary,
        "completed": args.completed or [],
        "remaining": args.remaining or [],
        "next_action": args.next_action,
        "git": git_state,
        "snapshot": snapshot,
        "exports": list(export_excludes),
        "tests": tests,
    }
    if facts:
        state["critical_facts"] = facts
    if provenance is not None:
        state["provenance"] = provenance
    base = root / STATE_DIR
    target.parent.mkdir(parents=True, exist_ok=True)
    history = base / "history" / args.task
    history.mkdir(parents=True, exist_ok=True)
    # Serialize concurrent writers. Both current and immutable history are persisted.
    with (base / ".lock").open("a+") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        data = json.dumps(state, ensure_ascii=False, indent=2) + "\n"
        archive = history / f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')}-{uuid.uuid4().hex[:8]}.json"
        archive.write_text(data, encoding="utf-8")
        fd, name = tempfile.mkstemp(prefix=".checkpoint-", dir=target.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(data)
            os.replace(name, target)
        finally:
            if os.path.exists(name):
                os.unlink(name)
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
    portable = None
    export = getattr(args, "export", None)
    if export:
        portable = write_portable_handoff(state, export)
    web = None
    web_export = getattr(args, "web_export", None)
    if web_export:
        web = write_web_handoff(state, web_export, include_diff=bool(getattr(args, "include_diff", False)))
    result = {"status": "recorded", "state_file": str(target), "history_file": str(archive),
              "checkpoint": state, "warnings": git_state["sync"]["warnings"],
              "notes": "Local state only; no Git commit, push, tests or agent dispatch executed"}
    if portable is not None:
        result["portable_handoff"] = str(portable)
    if web is not None:
        result["web_handoff"] = web
    return result


def resolve_checkpoint(root: Path, task: str) -> tuple[Path, Path | None]:
    """Locate a task record locally or in a sibling worktree of the same repository."""
    local = state_path(root, task)
    if local.is_file():
        return local, root
    for sibling in worktree_paths(root):
        if sibling == root:
            continue
        candidate = state_path(sibling, task)
        if candidate.is_file():
            return candidate, sibling
    return local, None


def _receiver_relation(record: dict[str, Any], receiver: dict[str, Any]) -> str:
    if record.get("snapshot_id") and record.get("snapshot_id") == receiver.get("snapshot_id"):
        return "identical"
    if record.get("commit") and record.get("commit") == receiver.get("commit"):
        return "same-commit"
    if record.get("branch") and record.get("branch") == receiver.get("branch"):
        return "same-branch-different-commit"
    return "different-branch"


def inspect_checkpoint(args: argparse.Namespace) -> dict[str, Any]:
    root = repo_root(args.project)
    requested = state_path(root, args.task)
    target, source = resolve_checkpoint(root, args.task)
    if source is None:
        return {"status": "no-checkpoint", "state_file": str(requested),
                "searched_worktrees": [str(item) for item in worktree_paths(root)],
                "next_action": "Inspect repository and current issue before editing"}
    try:
        checkpoint = json.loads(target.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise HandoffError("Checkpoint file is invalid or unreadable") from exc
    version = checkpoint.get("schema_version")
    if version not in (1, 2) or checkpoint.get("task") != args.task:
        raise HandoffError("Checkpoint schema or task does not match")
    exports = tuple(checkpoint.get("exports") or ())
    current = fingerprint(source, exports)
    current["sync"] = sync_status(root)
    previous = checkpoint.get("git") or {}
    changed = [field for field in ("branch", "commit", "working_tree_changes", "working_tree_digest", "content_digest")
               if current.get(field) != previous.get(field)]
    result = {"status": "review-required" if changed else "checkpoint-consistent",
              "state_file": str(target), "changed_fields": changed,
              "checkpoint": checkpoint, "current_git": current,
              "warnings": current["sync"]["warnings"],
              "notes": "Read-only inspection. Recheck files, issue and tests; no agent execution started"}
    if source != root:
        result["resolved_from"] = str(source)
        receiver_snapshot = snapshot_state(root)
        record_snapshot = checkpoint.get("snapshot") or {}
        result["receiver"] = {
            "worktree": str(root),
            "branch": receiver_snapshot["branch"],
            "commit": receiver_snapshot["commit"],
            "snapshot_id": receiver_snapshot["snapshot_id"],
            "relation": _receiver_relation(record_snapshot, receiver_snapshot),
        }
    evidence = test_evidence_status(checkpoint.get("tests"), None)
    if version == 2 and isinstance(checkpoint.get("snapshot"), dict):
        snapshot = snapshot_state(source, exports)
        diff = snapshot_diff(checkpoint["snapshot"], snapshot)
        result["snapshot"] = snapshot
        result["snapshot_diff"] = diff
        if not diff["consistent"]:
            result["changed_fields"] = changed + ["snapshot"]
            result["status"] = "review-required"
        evidence = test_evidence_status(checkpoint.get("tests"), snapshot["snapshot_id"], diff)
    result["test_evidence"] = evidence
    if evidence["status"] == "stale":
        result["changed_fields"] = list(dict.fromkeys(result["changed_fields"] + ["test_evidence"]))
        result["status"] = "review-required"
    return result


def run(args: argparse.Namespace) -> dict[str, Any]:
    return inspect_checkpoint(args) if args.command == "resume" else write_checkpoint(args)


def _evidence_fields(record_git: dict[str, Any], current_git: dict[str, Any],
                     record_snapshot: dict[str, Any] | None,
                     current_snapshot: dict[str, Any] | None) -> list[dict[str, Any]]:
    fields = []
    for name in ("branch", "commit", "working_tree_changes", "working_tree_digest", "content_digest"):
        recorded = record_git.get(name)
        current = current_git.get(name)
        fields.append({"field": name, "recorded": recorded, "current": current,
                       "changed": recorded != current})
    if record_snapshot is not None:
        for name in ("head_tree", "snapshot_id"):
            recorded = (record_snapshot or {}).get(name)
            current = (current_snapshot or {}).get(name)
            fields.append({"field": name, "recorded": recorded, "current": current,
                           "changed": recorded != current})
    return fields


def _evidence_summary(fields: list[dict[str, Any]], diff: dict[str, Any] | None,
                      evidence: dict[str, Any]) -> list[str]:
    summary: list[str] = []
    changed = [item["field"] for item in fields if item["changed"]]
    if changed:
        summary.append("Changed fields: " + ", ".join(changed))
    for klass, detail in ((diff or {}).get("changes") or {}).items():
        counts = detail.get("counts") or {}
        if any(counts.values()):
            summary.append(f"{klass}: +{counts.get('added', 0)} "
                           f"-{counts.get('removed', 0)} ~{counts.get('modified', 0)}")
    if evidence.get("status") == "stale":
        summary.append("Test evidence is stale: " + str(evidence.get("reason")))
    if not summary:
        summary.append("No recorded evidence differs from the current workspace")
    return summary


def evidence_diff(project: str | Path, task: str) -> dict[str, Any]:
    """Explain, field by field and class by class, how a record differs now."""
    state = inspect_checkpoint(argparse.Namespace(project=str(project), task=task))
    if state.get("status") == "no-checkpoint":
        return {"status": "no-checkpoint", "task": task,
                "state_file": state.get("state_file"),
                "searched_worktrees": state.get("searched_worktrees", []),
                "notes": "No record was found; nothing to compare"}
    checkpoint = state["checkpoint"]
    current_git = state["current_git"]
    record_git = checkpoint.get("git") or {}
    record_snapshot = checkpoint.get("snapshot") if isinstance(checkpoint.get("snapshot"), dict) else None
    current_snapshot = state.get("snapshot") if isinstance(state.get("snapshot"), dict) else None
    fields = _evidence_fields(record_git, current_git, record_snapshot, current_snapshot)
    diff = state.get("snapshot_diff")
    evidence = state.get("test_evidence") or {"status": "not-run"}
    result = {
        "status": "ok",
        "task": task,
        "state_file": state.get("state_file"),
        "resolved_from": state.get("resolved_from"),
        "schema_version": checkpoint.get("schema_version"),
        "record": {
            "recorded_at": checkpoint.get("recorded_at"),
            "agent": checkpoint.get("agent"),
            "branch": (record_snapshot or {}).get("branch", record_git.get("branch")),
            "commit": (record_snapshot or {}).get("commit", record_git.get("commit")),
            "worktree": (record_snapshot or {}).get("worktree"),
            "snapshot_id": (record_snapshot or {}).get("snapshot_id"),
        },
        "current": {
            "branch": (current_snapshot or {}).get("branch", current_git.get("branch")),
            "commit": (current_snapshot or {}).get("commit", current_git.get("commit")),
            "snapshot_id": (current_snapshot or {}).get("snapshot_id"),
        },
        "same_snapshot": diff.get("consistent") if diff else None,
        "fields": fields,
        "classes": (diff or {}).get("changes") or {},
        "test_evidence": evidence,
        "summary": _evidence_summary(fields, diff, evidence),
        "notes": "Read-only comparison; no file, commit or state was changed",
    }
    if state.get("receiver"):
        result["receiver"] = state["receiver"]
    return result


def emit_evidence_diff_markdown(result: dict[str, Any]) -> None:
    print(f"# Evidence diff: {result['task']}")
    if result["status"] == "no-checkpoint":
        print("- status: no-checkpoint")
        for path in result.get("searched_worktrees") or []:
            print(f"- searched: {path}")
        print(f"- note: {result['notes']}")
        return
    print(f"- status: {result['status']}")
    print(f"- record: {result['record']['recorded_at']} by {result['record']['agent']}")
    if result.get("resolved_from"):
        print(f"- resolved from worktree: {result['resolved_from']}")
    same = result.get("same_snapshot")
    print(f"- snapshot: {'unchanged' if same else 'changed' if same is False else 'unavailable'}")
    for item in result["fields"]:
        if item["changed"]:
            print(f"- {item['field']}: {item['recorded']} -> {item['current']}")
    for klass, detail in result["classes"].items():
        counts = detail.get("counts") or {}
        if any(counts.values()):
            print(f"- {klass}: +{counts['added']} -{counts['removed']} ~{counts['modified']}")
            for path in detail.get("added") or []:
                print(f"  - added: {path}")
            for path in detail.get("modified") or []:
                print(f"  - modified: {path}")
            for path in detail.get("removed") or []:
                print(f"  - removed: {path}")
    evidence = result["test_evidence"]
    line = f"- test evidence: {evidence['status']}"
    if evidence.get("reason"):
        line += f" ({evidence['reason']})"
    print(line)
    for line in result["summary"]:
        print(f"- summary: {line}")
    print(f"- note: {result['notes']}")


def emit_markdown(result: dict[str, Any]) -> None:
    print(f"# Agent handoff: {result['status']}")
    print(f"- state: \x60{result['state_file']}\x60")
    if result.get("resolved_from"):
        print(f"- record: resolved from worktree {result['resolved_from']}")
    receiver = result.get("receiver")
    if receiver:
        print(f"- receiver: {receiver['branch']} ({receiver['relation']})")
    checkpoint = result.get("checkpoint")
    if checkpoint:
        print(f"- task: {checkpoint['task']}")
        print(f"- agent: {checkpoint['agent']}")
        print(f"- branch: {checkpoint['git']['branch']}")
        print(f"- commit: {checkpoint['git']['commit']}")
        snapshot = result.get("snapshot") or checkpoint.get("snapshot") or {}
        if snapshot.get("snapshot_id"):
            counts = (snapshot.get("changes") or {}).get("counts") or {}
            label = "current snapshot" if "snapshot_diff" in result else "snapshot"
            print(f"- {label}: {snapshot['snapshot_id'][:12]} "
                  f"(staged {counts.get('staged', 0)}, unstaged {counts.get('unstaged', 0)}, "
                  f"untracked {counts.get('untracked', 0)})")
        print(f"- next: {checkpoint['next_action']}")
    for warning in result.get("warnings") or []:
        print(f"- warning: {warning}")
    evidence = result.get("test_evidence")
    if evidence:
        line = f"- test evidence: {evidence['status']}"
        if evidence.get("reason"):
            line += f" ({evidence['reason']})"
        if evidence.get("changes"):
            parts = [f"{name} +{detail.get('added', 0)} "
                     f"-{detail.get('removed', 0)} ~{detail.get('modified', 0)}"
                     for name, detail in evidence["changes"].items()]
            line += " — " + ", ".join(parts)
        print(line)
    diff = result.get("snapshot_diff")
    if diff and not diff["consistent"]:
        for klass, detail in diff["changes"].items():
            counts = detail["counts"]
            if any(counts.values()):
                print(f"- {klass}: +{counts['added']} -{counts['removed']} ~{counts['modified']}")
    if result.get("changed_fields"):
        print(f"- mismatches: {', '.join(result['changed_fields'])}")
    if result.get("notes"):
        print(f"- note: {result['notes']}")


def add_sync_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project", default=".")
    parser.add_argument("--mirror-remote", action="append", default=[],
                        help="Treat this remote as a backup mirror; may be repeated.")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")


def add_notify_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project", action="append", default=[],
                        help="Repository to check; may be repeated.")
    parser.add_argument("--registry",
                        help="JSON file with a list (or a 'projects' list) of repository paths; "
                             "an optional top-level 'mirror_remotes' list names backup remotes.")
    parser.add_argument("--mirror-remote", action="append", default=[],
                        help="Treat this remote as a backup mirror; overrides the registry list.")
    parser.add_argument("--channel", choices=("macos", "stderr", "json"), default="macos",
                        help="Where to send actionable warnings (default: macos notification).")
    parser.add_argument("--min-interval", type=float, default=60,
                        help="Do not repeat the same state for this many minutes (default 60).")
    parser.add_argument("--state", help="Deduplication state file (default: ~/.cache/skill-atlas/sync-notify.json).")
    parser.add_argument("--fetch", action="store_true",
                        help="Run git fetch before checking; off by default and never pushes.")
    parser.add_argument("--fetch-timeout", type=float, default=10,
                        help="Seconds allowed per repository fetch (default 10).")
    parser.add_argument("--include-dirty", action="store_true",
                        help="Also notify for uncommitted changes; off by default.")
    parser.add_argument("--dirty-min-files", type=int, default=1,
                        help="Only include dirty warnings at or above this file count (default 1).")
    parser.add_argument("--idle-minutes", type=float, default=0,
                        help="Suppress notifications while the worktree changed within this many minutes (default 0 = off).")
    parser.add_argument("--force-after-minutes", type=float, default=0,
                        help="Send a periodic digest even while active once the same state has persisted this long (default 0 = off).")
    parser.add_argument("--sound", default="Glass",
                        help="macOS notification sound name (default Glass); empty string disables the sound.")
    parser.add_argument("--log", help="Append notification log (default: ~/.cache/skill-atlas/sync-notify.log).")
    parser.add_argument("--test-notification", action="store_true",
                        help="Send one test notification and exit; useful to verify delivery.")


def add_diff_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project", default=".")
    parser.add_argument("--task", required=True)
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project", default=".")
    parser.add_argument("--task", required=True, help="Stable task ID, e.g. issue-28")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="command", required=True)
    for name in ("checkpoint", "handoff", "resume"):
        action = actions.add_parser(name)
        add_arguments(action)
        if name != "resume":
            action.add_argument("--agent", required=True)
            action.add_argument("--summary", required=True)
            action.add_argument("--next-action", required=True)
            action.add_argument("--completed", action="append", default=[])
            action.add_argument("--remaining", action="append", default=[])
            action.add_argument("--test-command")
            action.add_argument("--test-result", choices=("not-run", "passed", "failed"), default="not-run")
            action.add_argument("--critical-fact", action="append", default=[])
            action.add_argument("--test-exit-code", type=int)
            action.add_argument("--test-passed", type=int)
            action.add_argument("--test-failed", type=int)
            action.add_argument("--test-skipped", type=int)
            action.add_argument("--test-duration", type=float)
            action.add_argument("--test-executed-at")
            action.add_argument("--export", help="Also write a portable Markdown handoff for any agent or person.")
            action.add_argument("--web-export", help="Write a manual handoff bundle for web-only agents (HANDOFF.md, prompt, tree, optional diff).")
            action.add_argument("--include-diff", action="store_true",
                                help="Include the local working-tree diff in the web handoff; review it for secrets first.")
    args = parser.parse_args()
    try:
        result = run(args)
    except HandoffError as exc:
        parser.error(str(exc))
    if args.format == "json":
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        emit_markdown(result)


if __name__ == "__main__":
    main()
