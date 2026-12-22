#!/usr/bin/env python3
"""Read-only security self-check for locally installed skills.

For every skill found by the inventory it reports the source record, a tree
digest, and the static review verdict of the skill directory (including
bundled node_modules). It never executes or modifies a skill, and it makes no
network request.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import audit_skills
import security_ioc
import security_permissions
import security_reputation
import security_review_skills as review
import security_sources
import trust_pins


DEFAULT_SNAPSHOT = Path.home() / ".local" / "share" / "skill-atlas" / "last-audit.json"
SNAPSHOT_VERSION = 1


def _load_snapshot(path: str | Path | None = None) -> tuple[dict | None, Path]:
    target = Path(path).expanduser() if path else DEFAULT_SNAPSHOT
    if not target.is_file():
        return None, target
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, target
    if not isinstance(data, dict) or data.get("schema_version") != SNAPSHOT_VERSION:
        return None, target
    if not isinstance(data.get("directories"), dict):
        return None, target
    return data, target


def _write_snapshot(target: Path, entries: list[dict]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {"schema_version": SNAPSHOT_VERSION,
               "generated_at": datetime.now(timezone.utc).isoformat(),
               "directories": {entry["directory"]: {
                   "name": entry["name"], "digest": entry["digest"],
                   "verdict": entry["verdict"]} for entry in entries}}
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(target)


def _brief(entry: dict) -> dict:
    return {"name": entry.get("name"), "directory": entry.get("directory"),
            "digest": entry.get("digest"), "verdict": entry.get("verdict"),
            "finding_count": entry.get("finding_count")}


def _change_report(entries: list[dict], previous: dict | None, target: Path) -> dict:
    if previous is None:
        return {"status": "no-baseline", "snapshot": str(target),
                "new": [], "changed": [], "removed": [],
                "counts": {"new": 0, "changed": 0, "removed": 0},
                "notes": "No previous snapshot; run security audit --record-sources to start a baseline"}
    old = previous.get("directories") or {}
    current = {entry["directory"]: entry for entry in entries}
    new = [_brief(entry) for directory, entry in current.items() if directory not in old]
    changed = []
    for directory, entry in current.items():
        before = old.get(directory)
        if before and before.get("digest") != entry.get("digest"):
            item = _brief(entry)
            item["previous_digest"] = before.get("digest")
            item["previous_verdict"] = before.get("verdict")
            changed.append(item)
    removed = [{"directory": directory, "name": (old.get(directory) or {}).get("name")}
               for directory in old if directory not in current]
    return {"status": "compared", "snapshot": str(target), "new": new, "changed": changed,
            "removed": removed,
            "counts": {"new": len(new), "changed": len(changed), "removed": len(removed)},
            "notes": "Changes since the last saved audit snapshot; digests are directory digests"}


def render_changes(changes: dict, limit: int = 50) -> str:
    lines = ["# Skill security changes", f"- status: {changes.get('status')}",
             f"- snapshot: `{changes.get('snapshot')}`"]
    if changes.get("status") == "no-baseline":
        lines.append(f"- note: {changes.get('notes')}")
        return "\n".join(lines)
    counts = changes.get("counts") or {}
    lines.append(f"- new: {counts.get('new', 0)}, changed: {counts.get('changed', 0)}, "
                 f"removed: {counts.get('removed', 0)}")
    for label in ("new", "changed"):
        for item in changes.get(label, [])[:limit]:
            lines.append(f"- {label}: {item.get('name')} — `{item.get('directory')}` "
                         f"[{item.get('verdict')}] {item.get('digest')}")
    for item in changes.get("removed", [])[:limit]:
        lines.append(f"- removed: {item.get('name')} — `{item.get('directory')}`")
    return "\n".join(lines)


def _source_kind(url: str) -> str:
    if not url:
        return "unknown"
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        host = ""
    if host in ("github.com", "raw.githubusercontent.com"):
        return "github"
    if host == "surge.sh" or host.endswith(".surge.sh"):
        return "free-static"
    return "url"


_LOADABLE_CLASSES = {"agents-loadable", "claude-loadable", "codex-loadable",
                     "opencode-loadable", "kimi-loadable", "cc-switch", "cursor",
                     "gemini", "codebuddy"}


def _origin(directory: str, root_classes: list[str]) -> str:
    """A directory-shape hint: system bundled, vendor import, plugin cache, loadable, other."""
    normalized = str(directory).replace("\\", "/") + "/"
    classes = set(root_classes or [])
    if "/.codex/skills/.system/" in normalized:
        return "codex-system"
    if "codex-vendor-import" in classes:
        return "vendor-import"
    if "codex-plugin-cache" in classes:
        return "plugin-cache"
    if classes & _LOADABLE_CLASSES:
        return "loadable"
    return "other"


def _group(records: list[audit_skills.SkillRecord]) -> dict[str, list[audit_skills.SkillRecord]]:
    groups: dict[str, list[audit_skills.SkillRecord]] = defaultdict(list)
    for record in records:
        directory = Path(record.path).parent
        try:
            key = str(directory.resolve())
        except OSError:
            key = str(directory)
        groups[key].append(record)
    return groups


def audit(roots: list[str] | None = None, strict: bool = False,
          registry: str | Path | None = None, record_sources: bool = False,
          ioc_state: str | Path | None = None,
          reputation_state: str | Path | None = None,
          snapshot_path: str | Path | None = None,
          save_snapshot: bool = False) -> dict:
    """Scan the inventory and return a JSON-serialisable report."""
    root_paths = [Path(value).expanduser() for value in roots] if roots else list(audit_skills.DEFAULT_ROOTS)
    records = audit_skills.build_records(root_paths, False)
    groups = _group(records)
    entries: list[dict] = []
    rule_counts: Counter[str] = Counter()
    verdicts: Counter[str] = Counter()
    ioc_feed = security_ioc.build_index(ioc_state)
    ioc_index = ioc_feed["index"]
    ioc_hits: list[str] = []
    for directory, instances in sorted(groups.items()):
        path = Path(directory)
        findings = review.review_target(path, strict=strict)
        snapshot = trust_pins.tree_snapshot(path, trust_pins.DEFAULT_EXCLUDES)
        counts = Counter(finding.rule_id for finding in findings)
        unsafe_counts = Counter(finding.rule_id for finding in findings
                                 if finding.severity == "unsafe")
        rule_counts.update(counts)
        verdict = review.verdict(findings)
        verdicts[verdict] += 1
        urls = sorted({record.upstream_url for record in instances if record.upstream_url})
        permissions = security_permissions.extract(path, findings)
        try:
            declaration = security_permissions.compare_with_declaration(
                permissions, security_permissions.read_declaration(path))
        except ValueError as exc:
            declaration = {"status": "invalid", "declared": None, "mismatches": {},
                           "notes": [str(exc)]}
        file_hashes = {info["sha256"] for info in snapshot["files"].values()
                       if info.get("sha256")}
        file_names = {Path(name).name.lower() for name in snapshot["files"]}
        ioc_matches = security_ioc.check(instances[0].name, file_hashes, file_names,
                                         set(permissions["hosts"]), ioc_index)
        if ioc_matches:
            ioc_hits.append(instances[0].name)
        root_classes = sorted({record.root_class for record in instances})
        entries.append({
            "origin": _origin(directory, root_classes),
            "permissions": permissions,
            "permission_declaration": declaration,
            "ioc": {"status": "hit" if ioc_matches else "clean",
                    "matches": ioc_matches},
            "name": instances[0].name,
            "directory": directory,
            "records": [record.path for record in instances],
            "root_classes": root_classes,
            "maintenance_classes": sorted({record.maintenance_class for record in instances}),
            "upstream_urls": urls,
            "source_kind": sorted({_source_kind(url) for url in urls}) or ["unknown"],
            "digest": snapshot["digest"],
            "file_count": snapshot["file_count"],
            "verdict": verdict,
            "finding_count": len(findings),
            "rules": dict(counts.most_common()),
            "unsafe_rules": dict(unsafe_counts.most_common()),
            "findings": [finding.__dict__ for finding in sorted(
                findings, key=lambda item: {"unsafe": 0, "review-needed": 1, "safe": 2}.get(item.severity, 3))[:50]],
            "truncated_findings": max(0, len(findings) - 50),
        })
    by_name: dict[str, list[dict]] = defaultdict(list)
    for entry in entries:
        by_name[entry["name"]].append(entry)
    collisions = [
        {"name": name, "digests": sorted({item["digest"] for item in items}),
         "directories": [item["directory"] for item in items]}
        for name, items in sorted(by_name.items())
        if len({item["digest"] for item in items}) > 1
    ]
    if record_sources:
        registry_data = security_sources.record(entries, registry)
    else:
        registry_data = security_sources.load(registry)
    source_summary = security_sources.annotate(entries, registry_data, collisions)
    reputation_summary = security_reputation.annotate(entries, reputation_state)
    origin_counts = Counter(entry["origin"] for entry in entries)
    root_class_counts = Counter(cls for entry in entries for cls in entry["root_classes"])
    maintenance_counts = Counter(cls for entry in entries for cls in entry["maintenance_classes"])
    flag_counts = Counter(flag for entry in entries for flag in entry["source"]["flags"])
    declaration_counts = Counter(entry.get("permission_declaration", {}).get("status", "missing")
                                 for entry in entries)
    undeclared_entries = sum(
        1 for entry in entries
        if any(values for key, values in
               (entry.get("permission_declaration", {}).get("mismatches") or {}).items()
               if key.startswith("undeclared_")))
    type_counts = Counter(kind for entry in entries for kind in entry["source"]["types"])
    unique_digest_verdicts = {}
    for entry in entries:
        unique_digest_verdicts.setdefault(entry["digest"], entry["verdict"])
    digest_verdict_counts = Counter(unique_digest_verdicts.values())
    previous_snapshot, snapshot_target = _load_snapshot(snapshot_path)
    changes = _change_report(entries, previous_snapshot, snapshot_target)
    if record_sources or save_snapshot:
        _write_snapshot(snapshot_target, entries)
        changes["saved"] = True
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "format_version": 2,
        "roots": [str(path) for path in root_paths],
        "records": len(records),
        "unique_skill_directories": len(entries),
        "summary": {
            "verdicts": {key: verdicts.get(key, 0) for key in ("unsafe", "review-needed", "safe")},
            "unique_digest_verdicts": {key: digest_verdict_counts.get(key, 0)
                                       for key in ("unsafe", "review-needed", "safe")},
            "top_rules": [[key, value] for key, value in rule_counts.most_common(20)],
            "name_collisions": collisions,
            "source_flags": dict(flag_counts.most_common()),
            "origin_counts": dict(origin_counts.most_common()),
            "root_classes": dict(root_class_counts.most_common()),
            "maintenance_classes": dict(maintenance_counts.most_common()),
            "source_types": dict(type_counts.most_common()),
            "source_registry": source_summary,
            "permission_declarations": {"status_counts": dict(declaration_counts),
                                         "entries_with_undeclared": undeclared_entries},
            "ioc": {"indicator_count": ioc_feed["count"], "hit_entries": len(ioc_hits),
                    "hit_names": sorted(set(ioc_hits))[:50]},
            "reputation": reputation_summary,
        },
        "skills": entries,
        "changes": changes,
        "notes": [
            "Verdicts are static signals, not proof of safety or malice",
            "No skill was executed and no network request was made",
            "Source reputation and permissions are local heuristics; install counts and rankings are not used",
            "origin is a directory-class hint (codex-system, vendor-import, plugin-cache, loadable, other); it does not prove who installed a skill",
        ],
    }


def render_markdown(report: dict, limit: int = 15) -> str:
    summary = report["summary"]
    lines = ["# Skill security self-check", "",
             f"- generated: {report['generated_at']}",
             f"- inventory records: {report['records']} "
             f"({report['unique_skill_directories']} unique directories)",
             f"- verdicts: {summary['verdicts']}"]
    unique = summary.get("unique_digest_verdicts")
    if unique:
        lines.append(f"- unique digest verdicts: {unique}")
    origins = summary.get("origin_counts") or {}
    if origins:
        lines.append("- origins: " + ", ".join(f"{key} {value}" for key, value in origins.items()))
    ioc_summary = summary.get("ioc") or {}
    if ioc_summary.get("indicator_count"):
        lines.append(f"- IOC feed: {ioc_summary['indicator_count']} indicators, "
                     f"{ioc_summary.get('hit_entries', 0)} hit entries")
    if summary["top_rules"]:
        top = ", ".join(f"{name} x{count}" for name, count in summary["top_rules"][:10])
        lines.append(f"- top rules: {top}")
    flags = summary.get("source_flags") or {}
    if flags:
        lines.append("- source flags: " +
                     ", ".join(f"{key} x{value}" for key, value in list(flags.items())[:8]))
    collisions = summary["name_collisions"]
    lines.append(f"- name collisions (same name, different digest): {len(collisions)}")
    for item in collisions[:5]:
        lines.append(f"  - {item['name']}: {len(item['digests'])} digests")
    for verdict in ("unsafe", "review-needed"):
        flagged = [entry for entry in report["skills"] if entry["verdict"] == verdict]
        if not flagged:
            continue
        lines.extend(["", f"## {verdict} ({len(flagged)})", ""])
        for entry in flagged[:limit]:
            rules = ", ".join(f"{name} x{count}" for name, count in list(entry["rules"].items())[:4])
            lines.append(f"- {entry['name']} — `{entry['directory']}`")
            lines.append(f"  - {entry['verdict']} ({entry['finding_count']} findings): {rules}")
            unsafe = entry.get("unsafe_rules") or {}
            if unsafe:
                lines.append("  - unsafe rules: " + ", ".join(
                    f"{name} x{count}" for name, count in list(unsafe.items())[:4]))
        extra = len(flagged) - limit
        if extra > 0:
            lines.append(f"- ... {extra} more")
    lines.extend(["", f"- note: {report['notes'][0]}"])
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", action="append", default=[])
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    args = parser.parse_args()
    report = audit(args.root or None, strict=args.strict)
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(render_markdown(report))


if __name__ == "__main__":
    main()
