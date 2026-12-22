#!/usr/bin/env python3
"""Anonymous local reputation signals: export, import and annotate.

An export contains no paths, skill names or hosts: only a content digest,
source type, source age, first-seen date, hash stability and static verdict.
Sharing is an explicit local file operation; nothing is uploaded and there is
no central ranking.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_STATE = Path.home() / ".local" / "share" / "skill-atlas" / "reputation.json"
SCHEMA_VERSION = 1


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _empty() -> dict:
    return {"schema_version": SCHEMA_VERSION, "updated_at": _now(),
            "imports": [], "records": {}}


def load(path: str | Path | None = None) -> dict:
    target = Path(path).expanduser() if path else DEFAULT_STATE
    if not target.is_file():
        return _empty()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Reputation state is unreadable: {target}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Reputation state requires schema_version=1")
    data.setdefault("imports", [])
    data.setdefault("records", {})
    return data


def save(data: dict, path: str | Path | None = None) -> Path:
    target = Path(path).expanduser() if path else DEFAULT_STATE
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    handle, name = tempfile.mkstemp(prefix=".reputation-", dir=target.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(payload)
        os.replace(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return target


def _day(stamp: str | None) -> str | None:
    if not stamp:
        return None
    return str(stamp)[:10]


def export_from_report(report: dict) -> dict:
    """Build an anonymous sharing file from a security audit report."""
    by_digest: dict[str, dict] = {}
    for entry in report.get("skills") or []:
        digest = entry.get("digest")
        if not digest:
            continue
        source = entry.get("source") or {}
        item = {
            "digest": digest,
            "file_count": entry.get("file_count"),
            "verdict": entry.get("verdict"),
            "source_types": source.get("types") or [],
            "repo_age_days": source.get("repo_age_days"),
            "first_seen": _day(source.get("first_seen")),
            "hash_stability": source.get("hash_stability"),
        }
        by_digest.setdefault(digest, item)
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "skill-atlas-reputation-export",
        "generated_at": _now(),
        "records": [by_digest[digest] for digest in sorted(by_digest)],
        "notes": ["No names, paths, hosts or command lines are included",
                  "Voluntary local file only; nothing is uploaded and there is no central ranking"],
    }


def import_file(path: str | Path, state: str | Path | None = None) -> dict:
    path = Path(path).expanduser()
    if not path.is_file():
        raise ValueError(f"Reputation file not found: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Reputation file is unreadable: {path}") from exc
    records = payload.get("records") if isinstance(payload, dict) else payload
    if not isinstance(records, list):
        raise ValueError("Reputation file needs a records list")
    data = load(state)
    added = updated = 0
    for item in records:
        if not isinstance(item, dict) or not item.get("digest"):
            continue
        digest = str(item["digest"])
        current = data["records"].get(digest)
        if current is None:
            current = {"digest": digest, "sightings": 0, "first_seen": None,
                       "source_types": [], "repo_age_days": None,
                       "hash_stability": None, "verdict": None}
            data["records"][digest] = current
            added += 1
        else:
            updated += 1
        current["sightings"] = int(current.get("sightings") or 0) + 1
        if item.get("first_seen"):
            prior = current.get("first_seen")
            current["first_seen"] = min(prior, str(item["first_seen"])) if prior else str(item["first_seen"])
        if item.get("source_types"):
            current["source_types"] = sorted(set(current.get("source_types") or [])
                                             | set(item["source_types"]))
        if item.get("repo_age_days") is not None:
            ages = [value for value in (current.get("repo_age_days"), item["repo_age_days"])
                    if value is not None]
            current["repo_age_days"] = min(ages)
        if item.get("hash_stability") == "changed":
            current["hash_stability"] = "changed"
        elif not current.get("hash_stability"):
            current["hash_stability"] = item.get("hash_stability")
        current["verdict"] = current.get("verdict") or item.get("verdict")
    data["updated_at"] = _now()
    data["imports"].append({"file": str(path), "imported_at": _now(),
                            "records": len(records)})
    save(data, state)
    return {"status": "imported", "state": str(Path(state).expanduser() if state else DEFAULT_STATE),
            "incoming": len(records), "added": added, "updated": updated,
            "total": len(data["records"]),
            "notes": "Local merge only; no upload and no ranking"}


def annotate(entries: list[dict], state: str | Path | None = None) -> dict:
    data = load(state)
    records = data["records"]
    matched = 0
    for entry in entries:
        record = records.get(entry.get("digest") or "")
        if record:
            matched += 1
            entry["reputation"] = {
                "status": "known",
                "sightings": record.get("sightings", 0),
                "first_seen": record.get("first_seen"),
                "repo_age_days": record.get("repo_age_days"),
                "hash_stability": record.get("hash_stability"),
                "source_types": record.get("source_types") or [],
            }
        else:
            entry["reputation"] = {"status": "unknown"}
    return {"records": len(records), "matched_entries": matched,
            "imports": len(data.get("imports") or [])}


def status(state: str | Path | None = None) -> dict:
    data = load(state)
    return {"status": "ok", "state": str(Path(state).expanduser() if state else DEFAULT_STATE),
            "records": len(data["records"]), "imports": data.get("imports", [])[-10:],
            "updated_at": data.get("updated_at"),
            "notes": "Local anonymous reputation signals; no central ranking"}
