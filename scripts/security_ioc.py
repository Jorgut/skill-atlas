#!/usr/bin/env python3
"""Local IOC feed import and matching for skill self-checks.

The feed is a local JSON or CSV file. Importing merges indicators into a local
state file; matching is done locally against skill names, file basenames,
sha256 digests and network hostnames. No data is uploaded and no network
request is made.
"""

from __future__ import annotations

import csv
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

DEFAULT_STATE = Path.home() / ".local" / "share" / "skill-atlas" / "ioc-feed.json"
SCHEMA_VERSION = 1
TYPES = ("sha256", "domain", "filename", "skill_name", "url")
DOMAIN_RE = re.compile(r"^(?:\*\.)?(?:[a-z0-9-]+\.)+[a-z]{2,}$")
HEX64 = re.compile(r"^(?:sha256:)?([0-9a-fA-F]{64})$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _empty() -> dict:
    return {"schema_version": SCHEMA_VERSION, "updated_at": _now(),
            "sources": [], "indicators": []}


def load(path: str | Path | None = None) -> dict:
    target = Path(path).expanduser() if path else DEFAULT_STATE
    if not target.is_file():
        return _empty()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"IOC state is unreadable: {target}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("IOC state requires schema_version=1")
    data.setdefault("indicators", [])
    data.setdefault("sources", [])
    return data


def save(data: dict, path: str | Path | None = None) -> Path:
    target = Path(path).expanduser() if path else DEFAULT_STATE
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    handle, name = tempfile.mkstemp(prefix=".ioc-feed-", dir=target.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(payload)
        os.replace(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return target


def _normalize(kind: str, value: str) -> str:
    value = value.strip()
    if kind == "sha256":
        match = HEX64.match(value)
        return (match.group(1) if match else value).lower()
    if kind == "url":
        return value.lower()
    return value.lower()


def infer_type(value: str) -> str | None:
    value = value.strip()
    if not value:
        return None
    if HEX64.match(value):
        return "sha256"
    if value.lower().startswith(("http://", "https://")):
        return "url"
    if DOMAIN_RE.match(value.lower()):
        return "domain"
    return None


def _from_json(payload) -> list[dict]:
    if isinstance(payload, dict):
        if isinstance(payload.get("indicators"), list):
            return payload["indicators"]
        # mapping type -> list of values
        out = []
        for kind, values in payload.items():
            if kind not in TYPES:
                continue
            if isinstance(values, str):
                values = [values]
            for value in values or []:
                out.append({"type": kind, "value": value})
        return out
    if isinstance(payload, list):
        return payload
    raise ValueError("IOC JSON must be a list or an object with an indicators list")


def _from_csv(path: Path) -> list[dict]:
    rows = list(csv.reader(path.read_text(encoding="utf-8", errors="replace").splitlines()))
    rows = [row for row in rows if any(cell.strip() for cell in row)]
    if not rows:
        return []
    header = [cell.strip().lower() for cell in rows[0]]
    type_col = next((i for i, name in enumerate(header)
                     if name in ("type", "indicator_type", "kind", "indicator type")), None)
    value_col = next((i for i, name in enumerate(header)
                      if name in ("value", "indicator", "ioc", "ioc value")), None)
    if type_col is not None and value_col is not None:
        out = []
        for row in rows[1:]:
            if len(row) <= max(type_col, value_col):
                continue
            kind, value = row[type_col].strip().lower(), row[value_col].strip()
            if kind in TYPES and value:
                out.append({"type": kind, "value": value})
        return out
    # Type columns (sha256, domain, filename, skill_name, url) -> one row per value.
    found_columns = {i: name for i, name in enumerate(header) if name in TYPES}
    if found_columns:
        out = []
        for row in rows[1:]:
            for index, kind in found_columns.items():
                if index < len(row) and row[index].strip():
                    out.append({"type": kind, "value": row[index].strip()})
        return out
    # No usable header: infer a type from every cell.
    out = []
    for row in rows[1:] if len(rows) > 1 else rows:
        for cell in row:
            kind = infer_type(cell)
            if kind:
                out.append({"type": kind, "value": cell.strip()})
    return out


def read_indicators(path: str | Path) -> list[dict]:
    path = Path(path).expanduser()
    if not path.is_file():
        raise ValueError(f"IOC file not found: {path}")
    if path.suffix.lower() == ".json":
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"IOC JSON is unreadable: {path}") from exc
        raw_items = _from_json(raw)
    else:
        raw_items = _from_csv(path)
    normalized: list[dict] = []
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("type") or item.get("indicator_type") or item.get("kind") or "").strip().lower()
        value = str(item.get("value") or item.get("indicator") or item.get("ioc") or "").strip()
        if not kind:
            kind = infer_type(value) or ""
        if kind not in TYPES or not value:
            continue
        normalized.append({"type": kind, "value": _normalize(kind, value),
                           "source": str(item.get("source") or item.get("note") or "")})
    return normalized


def import_file(path: str | Path, state: str | Path | None = None,
                replace: bool = False, source: str | None = None) -> dict:
    target = Path(state).expanduser() if state else DEFAULT_STATE
    incoming = read_indicators(path)
    data = _empty() if replace else load(target)
    existing = {(item["type"], item["value"].lower()) for item in data["indicators"]}
    added = 0
    for item in incoming:
        key = (item["type"], item["value"].lower())
        if key not in existing:
            data["indicators"].append(item)
            existing.add(key)
            added += 1
    data["updated_at"] = _now()
    data["sources"].append({"file": str(Path(path).expanduser()),
                            "source": source or "",
                            "imported_at": _now(),
                            "incoming": len(incoming), "added": added})
    save(data, target)
    counts: dict[str, int] = {}
    for item in data["indicators"]:
        counts[item["type"]] = counts.get(item["type"], 0) + 1
    return {"status": "imported", "state": str(target), "incoming": len(incoming),
            "added": added, "total": len(data["indicators"]), "counts": counts,
            "notes": "Local IOC state only; no data was uploaded and no network was used"}


def list_feed(state: str | Path | None = None) -> dict:
    target = Path(state).expanduser() if state else DEFAULT_STATE
    data = load(target)
    counts: dict[str, int] = {}
    for item in data["indicators"]:
        counts[item["type"]] = counts.get(item["type"], 0) + 1
    return {"status": "ok", "state": str(target), "count": len(data["indicators"]),
            "counts": counts, "updated_at": data.get("updated_at"),
            "sources": data.get("sources", [])[-10:],
            "notes": "Read-only IOC feed listing"}


def build_index(state: str | Path | None = None) -> dict:
    data = load(state)
    index = {kind: {} for kind in TYPES}
    for item in data["indicators"]:
        index[item["type"]][item["value"].lower()] = item
    return {"index": index, "count": len(data["indicators"]),
            "states_file": str(Path(state).expanduser() if state else DEFAULT_STATE)}


def check(name: str, file_hashes: set[str], file_names: set[str],
          hosts: set[str], index: dict) -> list[dict]:
    matches: list[dict] = []
    name_lower = name.lower()
    for value in sorted(set(index.get("sha256", {})) & {item.lower() for item in file_hashes}):
        matches.append({"type": "sha256", "value": value})
    for value in sorted(index.get("skill_name", {})):
        if value == name_lower:
            matches.append({"type": "skill_name", "value": value})
    for value in sorted(index.get("filename", {})):
        if value in file_names:
            matches.append({"type": "filename", "value": value})
    domain_index = index.get("domain", {})
    url_index = index.get("url", {})
    for host in hosts:
        host = host.lower()
        if host in domain_index:
            matches.append({"type": "domain", "value": host})
        for value in domain_index:
            if value.startswith("*.") and host.endswith(value[1:]):
                matches.append({"type": "domain", "value": value})
        if host in url_index:
            matches.append({"type": "url", "value": host})
    # A url indicator is also a host indicator for domain matching.
    for value in url_index:
        try:
            host = (urlparse(value).hostname or "").lower()
        except ValueError:
            host = ""
        if host and host in hosts:
            matches.append({"type": "url", "value": value})
    # De-duplicate.
    seen = set()
    unique = []
    for item in matches:
        key = (item["type"], item["value"])
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique
