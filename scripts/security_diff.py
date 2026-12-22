#!/usr/bin/env python3
"""Compare two local skill versions before applying an update.

Reports per-file changes, newly introduced static findings, and permission
changes. It is a reading aid: it does not apply the update, replace a pin, or
decide for the user. Every update still needs an explicit confirmation.
"""

from __future__ import annotations

from pathlib import Path

import security_permissions
import security_review_skills as review
import trust_pins

MAX_LIST = 100
PERMISSION_KEYS = ("hosts", "paths", "read_paths", "write_paths",
                   "commands", "install_commands")


def _relative(path: str, root: Path) -> str:
    try:
        return Path(path).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path


def _findings(root: Path, strict: bool) -> tuple[list[dict], set[tuple]]:
    output: list[dict] = []
    keys: set[tuple] = set()
    for finding in review.review_target(root, strict=strict):
        relative = _relative(finding.file, root)
        item = {
            "rule_id": finding.rule_id,
            "severity": finding.severity,
            "path": relative,
            "line": finding.line,
            "reason": finding.reason,
            "context": finding.context,
            "confidence": finding.confidence,
            "excerpt": finding.excerpt[:240],
        }
        output.append(item)
        keys.add((finding.rule_id, relative, finding.line))
    return output, keys


def _permission_diff(old_root: Path, new_root: Path,
                     old_findings, new_findings) -> dict:
    old = security_permissions.extract(old_root, old_findings)
    new = security_permissions.extract(new_root, new_findings)
    diff: dict = {}
    for key in PERMISSION_KEYS:
        old_values, new_values = set(old.get(key, [])), set(new.get(key, []))
        diff["new_" + key] = sorted(new_values - old_values)
        diff["removed_" + key] = sorted(old_values - new_values)
    old_rules, new_rules = old.get("credential_rules", {}), new.get("credential_rules", {})
    diff["new_credential_rules"] = sorted(
        key for key, count in new_rules.items() if count > old_rules.get(key, 0))
    diff["removed_credential_rules"] = sorted(
        key for key, count in old_rules.items() if count > new_rules.get(key, 0))
    return diff


def compare(old: str | Path, new: str | Path, strict: bool = False) -> dict:
    old_root = Path(old).expanduser().resolve()
    new_root = Path(new).expanduser().resolve()
    for root in (old_root, new_root):
        if not root.is_dir():
            raise ValueError(f"Not a skill directory: {root}")
    old_snapshot = trust_pins.tree_snapshot(old_root, trust_pins.DEFAULT_EXCLUDES)
    new_snapshot = trust_pins.tree_snapshot(new_root, trust_pins.DEFAULT_EXCLUDES)
    old_files = old_snapshot["files"]
    new_files = new_snapshot["files"]
    added = sorted(set(new_files) - set(old_files))
    removed = sorted(set(old_files) - set(new_files))
    modified = sorted(
        name for name in set(old_files) & set(new_files)
        if old_files[name].get("sha256") != new_files[name].get("sha256")
        or old_files[name].get("kind") != new_files[name].get("kind"))
    binary_changed = sorted(
        name for name in added + modified
        if Path(name).suffix.lower() not in review.TEXT_EXTENSIONS)

    old_findings, old_keys = _findings(old_root, strict)
    new_findings, new_keys = _findings(new_root, strict)
    added_findings = [item for item in new_findings
                      if (item["rule_id"], item["path"], item["line"]) not in old_keys]
    resolved_findings = [item for item in old_findings
                         if (item["rule_id"], item["path"], item["line"]) not in new_keys]
    permissions = _permission_diff(old_root, new_root, old_findings, new_findings)
    permission_expansion = any(
        permissions[key] for key in permissions
        if key.startswith("new_") and key != "new_credential_rules") or bool(
        permissions["new_credential_rules"])

    if any(item["severity"] == "unsafe" for item in added_findings):
        verdict = "blocked"
    elif added_findings or permission_expansion or binary_changed:
        verdict = "review-required"
    else:
        verdict = "clean"

    return {
        "old": str(old_root),
        "new": str(new_root),
        "old_digest": old_snapshot["digest"],
        "new_digest": new_snapshot["digest"],
        "same": old_snapshot["digest"] == new_snapshot["digest"],
        "files": {
            "added": added[:MAX_LIST],
            "removed": removed[:MAX_LIST],
            "modified": modified[:MAX_LIST],
            "counts": {"added": len(added), "removed": len(removed),
                       "modified": len(modified)},
            "binary_changed": binary_changed[:MAX_LIST],
        },
        "new_findings": added_findings[:MAX_LIST],
        "new_finding_count": len(added_findings),
        "resolved_findings": resolved_findings[:MAX_LIST],
        "resolved_finding_count": len(resolved_findings),
        "permissions": permissions,
        "verdict": verdict,
        "confirmation_required": True,
        "applied": False,
        "notes": [
            "Read-only comparison; nothing was applied, replaced or pinned",
            "Any update needs explicit human confirmation; a silent update is refused",
            "A clean verdict only means no new rule matched; it is not proof of safety",
        ],
    }


def render_markdown(result: dict, limit: int = 25) -> str:
    counts = result["files"]["counts"]
    lines = ["# Skill update diff", "",
             f"- old: `{result['old']}`",
             f"- new: `{result['new']}`",
             f"- verdict: {result['verdict']}",
             f"- files: +{counts['added']} -{counts['removed']} ~{counts['modified']}"]
    for key, title in (("added", "added"), ("removed", "removed"), ("modified", "modified")):
        names = result["files"][key]
        if names:
            lines.append(f"- {title}: " + ", ".join(f"`{name}`" for name in names[:limit]))
    if result["files"]["binary_changed"]:
        lines.append("- binary/data changes: " +
                     ", ".join(result["files"]["binary_changed"][:limit]))
    lines.append(f"- new findings: {result['new_finding_count']} "
                 f"(resolved: {result['resolved_finding_count']})")
    for item in result["new_findings"][:limit]:
        lines.append(f"  - {item['severity']} `{item['rule_id']}` {item['path']}:{item['line']}")
        lines.append(f"    - {item['reason']}")
    permissions = result["permissions"]
    for key in ("new_hosts", "new_write_paths", "new_commands", "new_install_commands",
                "new_paths", "new_read_paths"):
        values = permissions.get(key) or []
        if values:
            lines.append(f"- {key}: " + ", ".join(f"`{value}`" for value in values[:limit]))
    if permissions.get("new_credential_rules"):
        lines.append("- new credential rules: " + ", ".join(permissions["new_credential_rules"]))
    lines.extend(["", f"- confirmation required: {result['confirmation_required']}",
                  "- applied: false",
                  f"- note: {result['notes'][0]}"])
    return "\n".join(lines)
