#!/usr/bin/env python3
"""Local digest pins for reviewed skill resources.

A pin records what a skill directory looked like when a person reviewed it:
a tree digest, the file map behind that digest, and optional provenance
(uri, version). Verification recomputes the digest and reports what changed.

Nothing here executes a skill, opens a network connection, or blocks loading.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import security_review_skills
import trust_signature

SCHEMA_VERSION = 1
ALGORITHM = "sha256-tree-v1"
PIN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
DEFAULT_EXCLUDES = (".git", "__pycache__", ".venv", ".DS_Store")
DEFAULT_STATE = Path.home() / ".local" / "share" / "skill-atlas" / "trust-pins.json"


class TrustError(ValueError):
    """Unsafe or unsupported pin request."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _state_file(state_dir: str | None) -> Path:
    if state_dir:
        return Path(state_dir).expanduser().resolve() / "trust-pins.json"
    return DEFAULT_STATE


def _provenance_from_args(args: argparse.Namespace) -> tuple[str | None, str | None]:
    try:
        return (trust_signature.normalize_commit(getattr(args, "commit", None)),
                trust_signature.normalize_tag(getattr(args, "tag", None)))
    except ValueError as exc:
        raise TrustError(str(exc)) from exc


def _load(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"schema_version": SCHEMA_VERSION, "pins": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise TrustError(f"Pin file is unreadable: {path}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise TrustError("Pin file requires schema_version=1")
    if not isinstance(data.get("pins"), dict):
        raise TrustError("Pin file requires a 'pins' object")
    return data


def _save(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    handle, name = tempfile.mkstemp(prefix=".trust-pins-", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(payload)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _excluded(relative: Path, excludes: tuple[str, ...]) -> bool:
    return any(part in excludes for part in relative.parts)


def _file_entry(path: Path, relative: str) -> dict[str, Any]:
    details = path.lstat()
    if stat.S_ISLNK(details.st_mode):
        target = os.readlink(path)
        return {"kind": "symlink", "size": 0,
                "sha256": hashlib.sha256(target.encode("utf-8", "surrogateescape")).hexdigest()}
    if not stat.S_ISREG(details.st_mode):
        return {"kind": "skipped", "size": 0, "sha256": None}
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return {"kind": "file", "size": details.st_size, "sha256": digest.hexdigest()}


def tree_snapshot(root: Path, excludes: tuple[str, ...] = DEFAULT_EXCLUDES) -> dict[str, Any]:
    """Hash a skill directory: sorted relative paths plus content digests."""
    root = Path(root).expanduser().resolve()
    if not root.is_dir():
        raise TrustError("Skill path is not a directory")
    files: dict[str, dict[str, Any]] = {}
    total = 0
    for current, directories, names in os.walk(root, followlinks=False):
        base = Path(current)
        directories[:] = sorted(d for d in directories
                                if not _excluded((base / d).relative_to(root), excludes))
        for name in sorted(names):
            path = base / name
            relative = path.relative_to(root).as_posix()
            if _excluded(Path(relative), excludes):
                continue
            try:
                entry = _file_entry(path, relative)
            except OSError as exc:
                raise TrustError(f"Cannot read {relative}: {exc.strerror}") from exc
            files[relative] = entry
            total += entry["size"]
    material = "\n".join(
        f"{name}\0{entry['kind']}\0{entry['size']}\0{entry['sha256']}"
        for name, entry in sorted(files.items())
    ).encode("utf-8")
    return {
        "algorithm": ALGORITHM,
        "digest": "sha256:" + hashlib.sha256(material).hexdigest(),
        "file_count": len(files),
        "bytes": total,
        "files": files,
    }


MAX_REVIEW_FINDINGS = 200


def _review_item(root: Path, finding: Any) -> dict[str, Any] | None:
    try:
        relative = Path(finding.file).resolve().relative_to(root).as_posix()
    except (OSError, ValueError):
        return None
    return {"rule": finding.rule_id, "path": relative, "line": finding.line,
            "severity": finding.severity, "confidence": finding.confidence}


def review_summary(root: Path, excludes: tuple[str, ...] = DEFAULT_EXCLUDES) -> dict[str, Any]:
    """Run the static scanner and keep a path/rule summary, never source text."""
    findings = security_review_skills.review_target(root)
    kept: list[tuple[dict[str, Any], Any]] = []
    for finding in findings:
        item = _review_item(root, finding)
        if item is None or _excluded(Path(item["path"]), excludes):
            continue
        kept.append((item, finding))
    items = sorted((item for item, _ in kept),
                   key=lambda entry: (entry["path"], entry["line"], entry["rule"]))
    return {
        "verdict": security_review_skills.verdict([finding for _, finding in kept]),
        "count": len(items),
        "findings": items[:MAX_REVIEW_FINDINGS],
        "truncated": len(items) > MAX_REVIEW_FINDINGS,
    }


def _finding_key(item: dict[str, Any]) -> tuple[str, str, int]:
    return (item.get("rule", ""), item.get("path", ""), int(item.get("line", 0)))


def _review_diff(recorded: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    before = {_finding_key(item) for item in recorded.get("findings") or []}
    after = {_finding_key(item): item for item in current.get("findings") or []}
    new_keys = sorted(set(after) - before)
    resolved_keys = sorted(before - set(after))
    unchanged = len(before & set(after))
    return {
        "status": "recorded",
        "recorded_verdict": recorded.get("verdict"),
        "current_verdict": current.get("verdict"),
        "counts": {"new": len(new_keys), "resolved": len(resolved_keys), "unchanged": unchanged},
        "new": [after[key] for key in new_keys[:20]],
        "resolved": [{"rule": rule, "path": path, "line": line}
                     for rule, path, line in resolved_keys[:20]],
        "truncated": len(new_keys) > 20 or len(resolved_keys) > 20,
    }


def _detected_version(root: Path) -> str | None:
    manifest = root / "skill.json"
    if not manifest.is_file():
        return None
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    version = data.get("version")
    return version if isinstance(version, str) and version.strip() else None


def approval_view(entry: dict[str, Any], digest_same: bool,
                  review: dict[str, Any]) -> dict[str, Any]:
    """Derive the approval view without changing the stored state."""
    state = entry.get("state") or "approved"
    new_findings = (review.get("counts") or {}).get("new", 0) if review.get("status") == "recorded" else 0
    if state == "revoked":
        status = "revoked"
    elif not digest_same or new_findings:
        status = "review-required"
    else:
        status = "trusted"
    return {
        "state": state,
        "status": status,
        "approved_at": entry.get("approved_at") or entry.get("pinned_at"),
        "revoked_at": entry.get("revoked_at"),
        "reason": entry.get("revoked_reason"),
        "new_findings": new_findings,
        "notes": "Derived view; verification never changes the stored approval state",
    }


def pin(args: argparse.Namespace) -> dict[str, Any]:
    root = Path(args.path).expanduser().resolve()
    if not root.is_dir():
        raise TrustError("--path must be an existing directory")
    identifier = (getattr(args, "id", None) or root.name).strip()
    if not PIN_ID.fullmatch(identifier):
        raise TrustError("Pin id must use 1-64 letters, numbers, dots, dashes or underscores")
    snapshot = tree_snapshot(root, DEFAULT_EXCLUDES)
    commit, tag = _provenance_from_args(args)
    target = _state_file(getattr(args, "state_dir", None))
    data = _load(target)
    previous = data["pins"].get(identifier)
    entry = {
        "id": identifier,
        "path": str(root),
        "uri": getattr(args, "uri", None),
        "version": getattr(args, "version", None) or _detected_version(root),
        "pinned_at": _now(),
        "state": "approved",
        "approved_at": _now(),
        "revoked_at": None,
        "revoked_reason": None,
        "excludes": list(DEFAULT_EXCLUDES),
        "review": review_summary(root, DEFAULT_EXCLUDES),
        **snapshot,
    }
    if commit or tag:
        entry["provenance"] = {"commit": commit, "tag": tag}
    data["pins"][identifier] = entry
    _save(target, data)
    return {
        "status": "pinned",
        "id": identifier,
        "pin_file": str(target),
        "digest": entry["digest"],
        "file_count": entry["file_count"],
        "bytes": entry["bytes"],
        "version": entry["version"],
        "review_verdict": entry["review"]["verdict"],
        "review_findings": entry["review"]["count"],
        "replaced_path": previous.get("path") if previous and previous.get("path") != str(root) else None,
        "notes": "Local pin only; the skill was not executed and no network call was made",
    }


def _resolve_pin(data: dict[str, Any], args: argparse.Namespace) -> tuple[str, dict[str, Any]]:
    pins = data["pins"]
    identifier = getattr(args, "id", None)
    path = getattr(args, "path", None)
    if identifier:
        entry = pins.get(identifier)
        if entry is None:
            raise TrustError(f"Not pinned: {identifier}")
        return identifier, entry
    if not path:
        raise TrustError("Provide --id or --path")
    resolved = str(Path(path).expanduser().resolve())
    for name, entry in pins.items():
        if entry.get("path") == resolved:
            return name, entry
    raise TrustError(f"No pin for path: {resolved}")


ADMISSION_SCOPES = ("install", "enable", "use")


def admission_view(entry: dict[str, Any], current_digest: str | None,
                   approval_status: str | None) -> dict[str, Any]:
    """Derive an admission view from the stored admission and the current state.

    Admission is a local record that a person allowed a specific digest to move
    toward a later install/use step. It never installs, enables or executes
    anything.
    """
    admission = entry.get("admission")
    base = {
        "status": "not-admitted",
        "scope": None,
        "by": None,
        "at": None,
        "digest": None,
        "digest_matches": False,
        "notes": "Admission is a local record only; Skill Atlas never installs or executes the skill",
    }
    if approval_status == "revoked":
        return {**base, "status": "blocked", "reason": "the pin is revoked"}
    if not isinstance(admission, dict):
        return base
    base.update({
        "scope": admission.get("scope"),
        "by": admission.get("by"),
        "at": admission.get("at"),
        "digest": admission.get("digest"),
        "digest_matches": admission.get("digest") == current_digest,
    })
    if admission.get("state") == "withdrawn":
        return {**base, "status": "withdrawn", "reason": admission.get("reason")}
    if admission.get("digest") != current_digest:
        return {**base, "status": "stale",
                "reason": "the content changed since admission; review and admit again"}
    if approval_status != "trusted":
        return {**base, "status": "blocked",
                "reason": f"approval is {approval_status or 'unknown'}"}
    return {**base, "status": "admitted"}


def verify(args: argparse.Namespace) -> dict[str, Any]:
    target = _state_file(getattr(args, "state_dir", None))
    data = _load(target)
    identifier, entry = _resolve_pin(data, args)
    root = Path(entry["path"])
    base = {
        "id": identifier,
        "path": str(root),
        "pin_file": str(target),
        "pinned_at": entry.get("pinned_at"),
        "recorded_digest": entry.get("digest"),
        "recorded_version": entry.get("version"),
        "notes": "Read-only comparison; the skill was not executed and nothing was modified",
    }
    if not root.is_dir():
        return {**base, "status": "missing-path"}
    current = tree_snapshot(root, tuple(entry.get("excludes") or DEFAULT_EXCLUDES))
    pinned_files = entry.get("files") or {}
    current_files = current["files"]
    added = sorted(set(current_files) - set(pinned_files))
    removed = sorted(set(pinned_files) - set(current_files))
    modified = sorted(
        name for name in set(pinned_files) & set(current_files)
        if pinned_files[name].get("sha256") != current_files[name].get("sha256")
        or pinned_files[name].get("kind") != current_files[name].get("kind")
    )
    same = entry.get("digest") == current["digest"]
    review = {"status": "unrecorded", "reason": "This pin predates the review summary"}
    if isinstance(entry.get("review"), dict):
        review = _review_diff(entry["review"], review_summary(root, tuple(entry.get("excludes") or DEFAULT_EXCLUDES)))
    approval = approval_view(entry, same, review)
    stored = entry.get("provenance") if isinstance(entry.get("provenance"), dict) else {}
    try:
        provenance = trust_signature.inspect(root, stored.get("commit"), stored.get("tag"))
    except ValueError:
        provenance = {"recorded_commit": stored.get("commit"), "recorded_tag": stored.get("tag"),
                      "signature": {"status": "unknown", "signer": None,
                                    "notes": "Recorded provenance value is invalid"}}
    return {
        **base,
        "status": "intact" if same else "changed",
        "review": review,
        "approval": approval,
        "admission": admission_view(entry, current["digest"], approval["status"]),
        "provenance": provenance,
        "current_digest": current["digest"],
        "current_version": _detected_version(root),
        "counts": {"added": len(added), "removed": len(removed), "modified": len(modified)},
        "added": added[:20],
        "removed": removed[:20],
        "modified": modified[:20],
    }


def revoke(args: argparse.Namespace) -> dict[str, Any]:
    target = _state_file(getattr(args, "state_dir", None))
    data = _load(target)
    identifier, entry = _resolve_pin(data, args)
    if not getattr(args, "id", None):
        raise TrustError("Provide --id to revoke a pin")
    entry["state"] = "revoked"
    entry["revoked_at"] = _now()
    entry["revoked_reason"] = getattr(args, "reason", None) or "revoked after review"
    data["pins"][identifier] = entry
    _save(target, data)
    return {"status": "revoked", "id": identifier, "pin_file": str(target),
            "revoked_at": entry["revoked_at"], "reason": entry["revoked_reason"],
            "notes": "Local state only; the skill was not modified or blocked"}


def approve(args: argparse.Namespace) -> dict[str, Any]:
    target = _state_file(getattr(args, "state_dir", None))
    data = _load(target)
    identifier, entry = _resolve_pin(data, args)
    if not getattr(args, "id", None):
        raise TrustError("Provide --id to approve a pin")
    root = Path(entry["path"])
    if not root.is_dir():
        raise TrustError("The pinned directory no longer exists; re-pin it instead")
    snapshot = tree_snapshot(root, tuple(entry.get("excludes") or DEFAULT_EXCLUDES))
    entry.update(snapshot)
    entry["review"] = review_summary(root, tuple(entry.get("excludes") or DEFAULT_EXCLUDES))
    entry["version"] = _detected_version(root) or entry.get("version")
    entry["pinned_at"] = _now()
    entry["state"] = "approved"
    entry["approved_at"] = _now()
    entry["revoked_at"] = None
    entry["revoked_reason"] = None
    commit, tag = _provenance_from_args(args)
    if commit or tag:
        entry["provenance"] = {"commit": commit, "tag": tag}
    data["pins"][identifier] = entry
    _save(target, data)
    return {"status": "approved", "id": identifier, "pin_file": str(target),
            "digest": entry["digest"], "file_count": entry["file_count"],
            "review_verdict": entry["review"]["verdict"],
            "notes": "Re-approved at the current content; nothing was executed"}


def admit(args: argparse.Namespace) -> dict[str, Any]:
    target = _state_file(getattr(args, "state_dir", None))
    data = _load(target)
    identifier, entry = _resolve_pin(data, args)
    by = (getattr(args, "by", None) or "").strip()
    if not by:
        raise TrustError("--by is required: admission records a person's decision")
    root = Path(entry["path"])
    if not root.is_dir():
        raise TrustError("The pinned directory no longer exists; re-pin it instead")
    snapshot = tree_snapshot(root, tuple(entry.get("excludes") or DEFAULT_EXCLUDES))
    if snapshot["digest"] != entry.get("digest"):
        raise TrustError("The pinned content changed; approve the pin before admitting it")
    review = (entry.get("review") or {})
    approval = approval_view(entry, True, {"counts": {"new": 0}})
    if approval["state"] == "revoked":
        raise TrustError("The pin is revoked; re-approve it before admitting it")
    if review.get("verdict") == "unsafe":
        raise TrustError("The review verdict is unsafe; re-review before admitting")
    entry["admission"] = {
        "state": "admitted",
        "scope": getattr(args, "scope", "install") or "install",
        "by": by,
        "at": _now(),
        "digest": entry["digest"],
        "version": entry.get("version"),
        "note": getattr(args, "note", None),
    }
    data["pins"][identifier] = entry
    _save(target, data)
    return {"status": "admitted", "id": identifier, "pin_file": str(target),
            "digest": entry["digest"], "scope": entry["admission"]["scope"],
            "by": by, "admitted_at": entry["admission"]["at"],
            "notes": "Local admission record only; no install or execution was performed"}


def withdraw(args: argparse.Namespace) -> dict[str, Any]:
    target = _state_file(getattr(args, "state_dir", None))
    data = _load(target)
    identifier, entry = _resolve_pin(data, args)
    admission = entry.get("admission")
    if not isinstance(admission, dict):
        raise TrustError("This pin has no admission to withdraw")
    admission["state"] = "withdrawn"
    admission["withdrawn_at"] = _now()
    admission["withdrawn_by"] = (getattr(args, "by", None) or "").strip() or None
    admission["reason"] = getattr(args, "reason", None) or "withdrawn by reviewer"
    entry["admission"] = admission
    data["pins"][identifier] = entry
    _save(target, data)
    return {"status": "withdrawn", "id": identifier, "pin_file": str(target),
            "reason": admission["reason"], "withdrawn_at": admission["withdrawn_at"],
            "notes": "Local admission record only; no install or execution was performed"}


def list_pins(args: argparse.Namespace) -> dict[str, Any]:
    target = _state_file(getattr(args, "state_dir", None))
    data = _load(target)
    entries = [
        {**{key: entry.get(key) for key in
            ("id", "path", "uri", "version", "digest", "file_count", "bytes", "pinned_at")},
         "verdict": (entry.get("review") or {}).get("verdict"),
         "state": entry.get("state") or "approved",
         "admission": admission_view(entry, entry.get("digest"),
                                     "revoked" if (entry.get("state") == "revoked") else "trusted")["status"]}
        for _, entry in sorted(data["pins"].items())
    ]
    return {"status": "ok", "pin_file": str(target), "count": len(entries), "pins": entries,
            "notes": "Read-only list; nothing was verified"}


def emit_markdown(action: str, result: dict[str, Any]) -> None:
    if action in ("admit", "withdraw"):
        print(f"# Trust {action}: {result['status']}")
        print(f"- id: {result['id']}")
        if result.get("digest"):
            print(f"- digest: {result['digest']}")
        if result.get("scope"):
            print(f"- scope: {result['scope']}")
        if result.get("by"):
            print(f"- by: {result['by']}")
        if result.get("reason"):
            print(f"- reason: {result['reason']}")
        print(f"- pin file: `{result['pin_file']}`")
        print(f"- note: {result['notes']}")
        return
    if action in ("revoke", "approve"):
        print(f"# Trust {action}: {result['status']}")
        print(f"- id: {result['id']}")
        if result.get("digest"):
            print(f"- digest: {result['digest']}")
        if result.get("reason"):
            print(f"- reason: {result['reason']}")
        print(f"- pin file: `{result['pin_file']}`")
        print(f"- note: {result['notes']}")
        return
    if action == "list":
        print("# Trust pins")
        print(f"- pin file: `{result['pin_file']}`")
        print(f"- pins: {result['count']}")
        for item in result["pins"]:
            print(f"- {item['id']}: {item['digest'][:19]}… files={item['file_count']} "
                  f"version={item['version'] or 'unknown'} review={item.get('verdict') or 'none'} "
                  f"state={item.get('state') or 'approved'} admission={item.get('admission')}")
            print(f"  - path: {item['path']}")
        print(f"- note: {result['notes']}")
        return
    if action == "pin":
        print(f"# Trust pin: {result['status']}")
        print(f"- id: {result['id']}")
        print(f"- digest: {result['digest']}")
        print(f"- files: {result['file_count']} ({result['bytes']} bytes)")
        print(f"- version: {result['version'] or 'unknown'}")
        print(f"- review: {result['review_verdict']} ({result['review_findings']} findings)")
        if result.get("replaced_path"):
            print(f"- replaced path: {result['replaced_path']}")
        print(f"- pin file: `{result['pin_file']}`")
        print(f"- note: {result['notes']}")
        return
    print(f"# Trust verify: {result['status']}")
    print(f"- id: {result['id']}")
    print(f"- path: {result['path']}")
    if result["status"] == "missing-path":
        print("- note: the pinned path no longer exists")
        return
    print(f"- recorded: {result['recorded_digest']}")
    print(f"- current:  {result['current_digest']}")
    counts = result["counts"]
    print(f"- changed files: +{counts['added']} -{counts['removed']} ~{counts['modified']}")
    for name in result["added"]:
        print(f"  - added: {name}")
    for name in result["modified"]:
        print(f"  - modified: {name}")
    for name in result["removed"]:
        print(f"  - removed: {name}")
    approval = result.get("approval") or {}
    if approval:
        line = f"- approval: {approval['status']} (state {approval['state']})"
        if approval.get("reason"):
            line += f" — {approval['reason']}"
        print(line)
    provenance = result.get("provenance") or {}
    signature = provenance.get("signature") or {}
    if provenance:
        print(f"- provenance: commit={provenance.get('recorded_commit')} "
              f"tag={provenance.get('recorded_tag')} "
              f"head={provenance.get('local_head')} "
              f"commit_matches_head={provenance.get('commit_matches_head')}")
        print(f"- signature: {signature.get('status')} signer={signature.get('signer')}")
    admission = result.get("admission") or {}
    if admission:
        line = f"- admission: {admission['status']}"
        if admission.get("scope"):
            line += f" (scope {admission['scope']}, by {admission.get('by')})"
        if admission.get("reason"):
            line += f" — {admission['reason']}"
        print(line)
    review = result.get("review") or {}
    if review.get("status") == "recorded":
        counts = review["counts"]
        print(f"- review: {review['recorded_verdict']} -> {review['current_verdict']} "
              f"(+{counts['new']} new, -{counts['resolved']} resolved)")
        for item in review["new"]:
            print(f"  - new: {item['rule']} {item['path']}:{item['line']} ({item['severity']})")
        for item in review["resolved"]:
            print(f"  - resolved: {item['rule']} {item['path']}:{item['line']}")
    else:
        print(f"- review: {review.get('status')} ({review.get('reason')})")
    if result.get("recorded_version") != result.get("current_version"):
        print(f"- version: {result['recorded_version']} -> {result['current_version']}")
    print(f"- note: {result['notes']}")


def add_state_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--state-dir",
                        help="Directory for trust-pins.json (default: ~/.local/share/skill-atlas).")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")


def add_pin_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--path", required=True, help="Skill directory to pin.")
    parser.add_argument("--id", help="Pin id (default: directory name).")
    parser.add_argument("--uri", help="Optional source URI recorded with the pin.")
    parser.add_argument("--version", help="Optional version (default: skill.json version).")
    parser.add_argument("--commit", help="Optional reviewed Git commit (7-40 hex).")
    parser.add_argument("--tag", help="Optional reviewed Git tag.")
    add_state_arguments(parser)


def add_verify_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--id")
    parser.add_argument("--path")
    add_state_arguments(parser)


def add_list_arguments(parser: argparse.ArgumentParser) -> None:
    add_state_arguments(parser)


def add_revoke_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--id", required=True)
    parser.add_argument("--reason", help="Why the pin is revoked.")
    add_state_arguments(parser)


def add_approve_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--id", required=True)
    parser.add_argument("--commit", help="Optional reviewed Git commit (7-40 hex).")
    parser.add_argument("--tag", help="Optional reviewed Git tag.")
    add_state_arguments(parser)


def add_admit_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--id", required=True)
    parser.add_argument("--by", required=True, help="Person making the admission decision.")
    parser.add_argument("--scope", choices=ADMISSION_SCOPES, default="install")
    parser.add_argument("--note")
    add_state_arguments(parser)


def add_withdraw_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--id", required=True)
    parser.add_argument("--by", help="Person withdrawing the admission.")
    parser.add_argument("--reason")
    add_state_arguments(parser)
