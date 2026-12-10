#!/usr/bin/env python3
"""Author provenance for agent-written files and handoff records.

Two forms count as provenance:

* a header, either an HTML comment or a ``skill-atlas-provenance`` front-matter
  block, naming the agent, the time, the task, and the project;
* a lightweight filename ``<Agent>_<YYYY-MM-DD>_<name>.md`` that names the
  agent and the date only.

Existing checkpoint JSON already stores ``agent``, ``recorded_at``, ``task``
and ``project``. Message envelopes store ``from``, ``created_at`` and ``task``.
Those records are recognized and never rewritten. The check is read-only unless
``--apply`` and ``--confirm`` are both set, and even then it only inserts a
header into Markdown or text files that have no provenance at all.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
STATE_DIR = ".agent-state"
HEADER_WINDOW = 4096
MAX_JSON_BYTES = 256 * 1024
MAX_FILES = 5000
MAX_PROJECT_LENGTH = 1024

# Aligned with agent_messages.AGENT and agent_handoff.TASK_ID.
AGENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._:-]{0,63}$")
TASK_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
FILENAME = re.compile(
    r"^(?P<agent>[A-Za-z][A-Za-z0-9-]{0,63})"
    r"_(?P<date>\d{4}-\d{2}-\d{2})"
    r"_(?P<name>.+)"
    r"\.(?P<ext>md|markdown|txt|json|jsonl)$",
    re.IGNORECASE,
)
FIELD_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
FRONT_MATTER = re.compile(
    r"\A---[ \t]*\r?\n(?P<body>.*?)\r?\n---[ \t]*\r?\n",
    re.DOTALL,
)
COMMENT = re.compile(
    r"\A[ \t\r\n]*<!--[ \t]*skill-atlas:provenance[ \t]*\r?\n"
    r"(?P<body>.*?)\r?\n-->",
    re.DOTALL,
)
LEGACY_TITLE = re.compile(r"^# Agent handoff —[ \t]+(?P<task>\S+)[ \t]*$", re.MULTILINE)
LEGACY_AGENT = re.compile(r"^- agent:[ \t]+`([^`]+)`[ \t]*$", re.MULTILINE)
LEGACY_TIME = re.compile(r"^- recorded_at:[ \t]+`([^`]+)`[ \t]*$", re.MULTILINE)
LEGACY_PROJECT = re.compile(r"^- project:[ \t]+`([^`]+)`[ \t]*$", re.MULTILINE)
LEGACY_TASK = re.compile(r"^- task:[ \t]+`([^`]+)`[ \t]*$", re.MULTILINE)

DEFAULT_DIRS = (".agent-state", ".handoff", ".skill-atlas")
DEFAULT_FILES = ("HANDOFF.md",)
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
EXEMPT_NAMES = {"PROJECT_TREE.txt", "CHANGES.diff", ".lock"}
SUPPORTED_SUFFIXES = {".md", ".markdown", ".txt", ".json", ".jsonl"}
STAMP_SUFFIXES = {".md", ".markdown", ".txt"}

AGENT_KEYS = ("agent", "from", "updated_by", "approver")
TIME_KEYS = (
    "written_at",
    "recorded_at",
    "created_at",
    "executed_at",
    "acquired_at",
    "approved_at",
    "updated_at",
    "at",
)
TASK_KEYS = ("task", "task_id")

NOTES = (
    "Provenance records who a file claims wrote it. It is not a signature and does not prove the named agent wrote the file.",
    "The filename form records the agent and the date only; the header also records the task and the project.",
    "Existing JSON records are recognized from their own fields and are never rewritten.",
    "A header is written only when both --apply and --confirm are set, and only into Markdown or text files that have no provenance.",
)


class ProvenanceError(ValueError):
    """Unsafe or unsupported provenance request."""


def repo_root(project: str | Path) -> Path:
    location = Path(project).expanduser()
    if not location.is_dir():
        raise ProvenanceError("Project directory does not exist")
    result = subprocess.run(
        ["git", "-C", str(location), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise ProvenanceError("Project directory is not a Git repository")
    return Path(result.stdout.strip()).resolve()


def clean_agent(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not AGENT.fullmatch(cleaned):
        return None
    return cleaned


def clean_task(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not TASK_ID.fullmatch(cleaned):
        return None
    return cleaned


def clean_project(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip().strip('"').strip("'")
    if not cleaned or len(cleaned) > MAX_PROJECT_LENGTH:
        return None
    if any(ord(char) < 32 for char in cleaned) or "-->" in cleaned or "<!--" in cleaned:
        return None
    return cleaned


def clean_time(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip().strip('"').strip("'")
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
        try:
            datetime.strptime(cleaned, "%Y-%m-%d")
        except ValueError:
            return None
        return cleaned
    try:
        parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return cleaned


def require_agent(value: Any) -> str:
    cleaned = clean_agent(value)
    if cleaned is None:
        raise ProvenanceError(
            "Agent must start with a letter or digit and use at most 64 letters, "
            "digits, spaces, dots, dashes, underscores or colons"
        )
    return cleaned


def require_task(value: Any) -> str:
    cleaned = clean_task(value)
    if cleaned is None:
        raise ProvenanceError(
            "Task ID must use 1-80 letters, numbers, dots, dashes or underscores"
        )
    return cleaned


def require_project(value: Any) -> str:
    cleaned = clean_project(value)
    if cleaned is None:
        raise ProvenanceError("Project label must be 1-1024 characters without control characters")
    return cleaned


def require_time(value: Any) -> str:
    cleaned = clean_time(value)
    if cleaned is None:
        raise ProvenanceError("written_at must be YYYY-MM-DD or an ISO 8601 timestamp with a timezone")
    return cleaned


def render_comment(agent: str, written_at: str, task: str, project: str) -> str:
    """Return the canonical header, including its trailing newline."""
    agent = require_agent(agent)
    written_at = require_time(written_at)
    task = require_task(task)
    project = require_project(project)
    return (
        "<!-- skill-atlas:provenance\n"
        f"agent: {agent}\n"
        f"written_at: {written_at}\n"
        f"task: {task}\n"
        f"project: {project}\n"
        "-->\n"
    )


def record_from_values(agent: Any, written_at: Any, task: Any, project: Any) -> dict[str, str] | None:
    """Build a provenance object, or None when the values are not safe to record."""
    try:
        return {
            "agent": require_agent(agent),
            "written_at": require_time(written_at),
            "task": require_task(task),
            "project": require_project(project),
        }
    except ProvenanceError:
        return None


def header_prefix(state: dict[str, Any]) -> str:
    """Header for a checkpoint/handoff state, or an empty string when it cannot be rendered."""
    record = record_from_values(
        state.get("agent"),
        state.get("recorded_at") or state.get("written_at"),
        state.get("task"),
        state.get("project"),
    )
    if record is None:
        return ""
    return render_comment(record["agent"], record["written_at"], record["task"], record["project"]) + "\n"


def parse_filename(name: str) -> dict[str, str] | None:
    match = FILENAME.fullmatch(name)
    if match is None:
        return None
    agent = match.group("agent")
    date = match.group("date")
    label = match.group("name").strip()
    if clean_agent(agent) is None or clean_time(date) is None or not label:
        return None
    if "/" in label or "\\" in label:
        return None
    return {"agent": agent, "written_at": date, "name": label}


def _strip_quotes(value: str) -> str:
    cleaned = value.strip()
    if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in {'"', "'"}:
        return cleaned[1:-1].strip()
    return cleaned


def _parse_field_lines(body: str) -> tuple[dict[str, str] | None, str | None]:
    fields: dict[str, str] = {}
    for raw in body.splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        if ":" not in raw:
            return None, f"provenance line is not a field: {raw.strip()}"
        key, value = raw.split(":", 1)
        key = key.strip()
        if not FIELD_NAME.fullmatch(key):
            return None, f"invalid provenance field name: {key}"
        if key in fields:
            return None, f"duplicate provenance field: {key}"
        fields[key] = _strip_quotes(value)
    return fields, None


def _front_matter_fields(body: str) -> tuple[dict[str, str] | None, str | None, bool]:
    """Return (fields, error, present). present is False when the key is absent."""
    lines = body.splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.startswith(" ") or line.startswith("\t"):
            continue
        if line.strip() in {"skill-atlas-provenance:", "skill-atlas-provenance: "}:
            start = index + 1
            break
        if line.startswith("skill-atlas-provenance:"):
            return None, "skill-atlas-provenance must be a nested block", True
    if start is None:
        return None, None, False
    fields: dict[str, str] = {}
    for line in lines[start:]:
        if not line.strip():
            continue
        if not line[0].isspace():
            break
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if ":" not in stripped:
            return None, f"provenance line is not a field: {stripped}", True
        key, value = stripped.split(":", 1)
        key = key.strip()
        if not FIELD_NAME.fullmatch(key):
            return None, f"invalid provenance field name: {key}", True
        if key in fields:
            return None, f"duplicate provenance field: {key}", True
        fields[key] = _strip_quotes(value)
    return fields, None, True


def _time_prefix(value: str) -> str:
    return value[:10]


def _times_match(left: str, right: str) -> bool:
    """Filename dates match the calendar date written in the header, not a converted zone."""
    return _time_prefix(left) == _time_prefix(right)


def _same_instant(left: str, right: str) -> bool:
    if left == right:
        return True
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", left) or re.fullmatch(r"\d{4}-\d{2}-\d{2}", right):
        return _time_prefix(left) == _time_prefix(right)
    try:
        a = datetime.fromisoformat(left.replace("Z", "+00:00")).astimezone(timezone.utc)
        b = datetime.fromisoformat(right.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return False
    return a == b


def _validated_header(fields: dict[str, str], form: str) -> dict[str, Any]:
    errors: list[str] = []
    agent_raw = fields.get("agent")
    time_raw = fields.get("written_at", fields.get("recorded_at"))
    task_raw = fields.get("task", fields.get("task_id"))
    project_raw = fields.get("project")
    agent = clean_agent(agent_raw) if agent_raw else None
    written = clean_time(time_raw) if time_raw else None
    task = clean_task(task_raw) if task_raw else None
    project = clean_project(project_raw) if project_raw else None
    if agent_raw and agent is None:
        errors.append("agent is not a valid agent name")
    if time_raw and written is None:
        errors.append("written_at must be YYYY-MM-DD or an ISO 8601 timestamp with a timezone")
    if task_raw and task is None:
        errors.append("task is not a valid task id")
    if project_raw and project is None:
        errors.append("project is empty or contains control characters")
    missing = [
        name
        for name, value in (
            ("agent", agent),
            ("written_at", written),
            ("task", task),
            ("project", project),
        )
        if not value
    ]
    if errors:
        status = "invalid"
        reason = "; ".join(errors)
    elif missing:
        status = "partial"
        reason = "provenance header is missing " + ", ".join(missing)
    else:
        status = "ok"
        reason = ""
    return _result(
        status=status,
        form=form,
        coverage="full" if status == "ok" else None,
        agent=agent,
        written_at=written,
        task=task,
        project=project,
        project_source="field" if project else None,
        missing_fields=missing,
        reason=reason,
        agents=[agent] if agent else [],
    )


def _legacy_header(text: str) -> dict[str, Any] | None:
    title = LEGACY_TITLE.search(text)
    agent_match = LEGACY_AGENT.search(text)
    time_match = LEGACY_TIME.search(text)
    project_match = LEGACY_PROJECT.search(text)
    if not (title and agent_match and time_match and project_match):
        return None
    task_match = LEGACY_TASK.search(text)
    fields = {
        "agent": agent_match.group(1),
        "recorded_at": time_match.group(1),
        "project": project_match.group(1),
        "task": task_match.group(1) if task_match else title.group("task"),
    }
    if task_match and task_match.group(1) != title.group("task"):
        parsed = _validated_header(fields, "legacy-handoff")
        parsed["status"] = "conflict"
        parsed["coverage"] = None
        parsed["reason"] = "legacy handoff title task does not match the task field"
        return parsed
    return _validated_header(fields, "legacy-handoff")


def parse_text(text: str, *, filename: str | None = None) -> dict[str, Any]:
    """Parse provenance from file text and an optional filename.

    The header must be the first content, or must follow a leading front-matter
    block. A marker mentioned later in a document is not treated as provenance.
    """
    filename_info = parse_filename(Path(filename).name) if filename else None
    body = text.lstrip("\ufeff")
    header: dict[str, Any] | None = None
    front = FRONT_MATTER.match(body)
    if front:
        fields, error, present = _front_matter_fields(front.group("body"))
        if present and error:
            header = _result(
                status="invalid",
                form="front-matter",
                reason=error,
            )
        elif present and fields is not None:
            header = _validated_header(fields, "front-matter")
        else:
            rest = body[front.end():]
            comment = COMMENT.match(rest)
            if comment:
                parsed, comment_error = _parse_field_lines(comment.group("body"))
                if comment_error or parsed is None:
                    header = _result(
                        status="invalid",
                        form="header",
                        reason=comment_error or "provenance header is empty",
                    )
                else:
                    header = _validated_header(parsed, "header")
    else:
        comment = COMMENT.match(body)
        if comment:
            parsed, comment_error = _parse_field_lines(comment.group("body"))
            if comment_error or parsed is None:
                header = _result(
                    status="invalid",
                    form="header",
                    reason=comment_error or "provenance header is empty",
                )
            else:
                header = _validated_header(parsed, "header")
    if header is None:
        window = body[:HEADER_WINDOW]
        header = _legacy_header(window)
    if header is None and filename_info is not None:
        return _result(
            status="ok",
            form="filename",
            coverage="lightweight",
            agent=filename_info["agent"],
            written_at=filename_info["written_at"],
            filename=filename_info,
            agents=[filename_info["agent"]],
            reason="Filename records the agent and the date only.",
        )
    if header is None:
        return _result(status="missing", reason="no provenance header or filename prefix")
    header["filename"] = filename_info
    if filename_info and header["status"] in {"ok", "partial", "invalid", "conflict"}:
        mismatches: list[str] = []
        if header.get("agent") and header["agent"] != filename_info["agent"]:
            mismatches.append(
                f"filename agent {filename_info['agent']} does not match {header['agent']}"
            )
        if header.get("written_at") and not _times_match(header["written_at"], filename_info["written_at"]):
            mismatches.append(
                f"filename date {filename_info['written_at']} does not match {header['written_at']}"
            )
        if mismatches and header["status"] == "ok":
            header["status"] = "conflict"
            header["coverage"] = None
            header["reason"] = "; ".join(mismatches)
        elif mismatches:
            header["reason"] = (header.get("reason") or "") + "; " + "; ".join(mismatches)
            header["reason"] = header["reason"].strip("; ")
    return header


def _result(**kwargs: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "status": "missing",
        "form": None,
        "coverage": None,
        "agent": None,
        "written_at": None,
        "task": None,
        "project": None,
        "project_source": None,
        "agents": [],
        "missing_fields": [],
        "reason": "",
        "filename": None,
        "entries": None,
    }
    base.update(kwargs)
    return base


def _pick(data: dict[str, Any], keys: tuple[str, ...], cleaner: Any) -> tuple[Any, str | None]:
    for key in keys:
        if key not in data or data[key] in (None, ""):
            continue
        cleaned = cleaner(data[key])
        if cleaned is None:
            return None, key
        return cleaned, None
    return None, None


def _layer(data: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    agent, agent_bad = _pick(data, AGENT_KEYS, clean_agent)
    written, time_bad = _pick(data, TIME_KEYS, clean_time)
    task, task_bad = _pick(data, TASK_KEYS, clean_task)
    project, project_bad = _pick(data, ("project",), clean_project)
    bad = agent_bad or time_bad or task_bad or project_bad
    if bad:
        return {}, bad
    return {"agent": agent, "written_at": written, "task": task, "project": project}, None


def _merge_layers(top: dict[str, Any], block: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    merged: dict[str, Any] = {}
    for key in ("agent", "written_at", "task", "project"):
        left = top.get(key)
        right = block.get(key)
        if left and right and key == "written_at" and not _same_instant(left, right):
            return {}, "provenance time does not match the record time"
        if left and right and key != "written_at" and left != right:
            return {}, f"provenance {key} does not match the record {key}"
        merged[key] = left or right
    return merged, None


def task_from_relative(relative: str) -> str | None:
    parts = Path(relative).parts
    if len(parts) >= 3 and parts[0] == ".agent-state" and parts[1] == "messages":
        return parts[2] if TASK_ID.fullmatch(parts[2]) else None
    if len(parts) >= 3 and parts[0] == ".agent-state" and parts[1] == "history":
        return parts[2] if TASK_ID.fullmatch(parts[2]) else None
    if (
        len(parts) == 3
        and parts[0] == ".agent-state"
        and parts[1] in {"tasks", "context"}
        and parts[2].endswith(".json")
    ):
        stem = parts[2][:-5]
        return stem if TASK_ID.fullmatch(stem) else None
    if len(parts) == 3 and parts[0] == ".skill-atlas" and parts[1] == "leases" and parts[2].endswith(".json"):
        stem = parts[2][:-5]
        return stem if TASK_ID.fullmatch(stem) else None
    return None


def _complete(identity: dict[str, Any], project_name: str) -> dict[str, Any]:
    project = identity.get("project")
    source = "field" if project else None
    if not project and identity.get("agent") and identity.get("written_at") and identity.get("task"):
        project = project_name
        source = "scan-root"
    missing = [
        name
        for name, value in (
            ("agent", identity.get("agent")),
            ("written_at", identity.get("written_at")),
            ("task", identity.get("task")),
            ("project", project),
        )
        if not value
    ]
    if missing and any(identity.get(key) for key in ("agent", "written_at", "task", "project")):
        status = "partial"
        reason = "record is missing " + ", ".join(missing)
    elif missing:
        status = "missing"
        reason = "no provenance fields"
    else:
        status = "ok"
        reason = ""
        if source == "scan-root":
            reason = "Project is the scanned repository; the file does not store it."
    return _result(
        status=status,
        form="record" if status == "ok" else None,
        coverage="full" if status == "ok" else None,
        agent=identity.get("agent"),
        written_at=identity.get("written_at"),
        task=identity.get("task"),
        project=project,
        project_source=source,
        agents=[identity["agent"]] if identity.get("agent") else [],
        missing_fields=missing,
        reason=reason,
    )


def _entry_identity(entry: dict[str, Any], inherited_task: str | None) -> tuple[dict[str, Any] | None, str | None]:
    layer, bad = _layer(entry)
    if bad:
        return None, bad
    block = entry.get("provenance") if isinstance(entry.get("provenance"), dict) else {}
    block_layer, block_bad = _layer(block) if block else ({}, None)
    if block_bad:
        return None, block_bad
    merged, conflict = _merge_layers(layer, block_layer)
    if conflict:
        return None, conflict
    if not merged.get("task"):
        merged["task"] = inherited_task
    return merged, None


def _parse_entries(
    entries: list[Any],
    inherited_task: str | None,
    inherited_project: str | None,
    project_name: str,
) -> dict[str, Any]:
    if not entries:
        return _result(status="missing", reason="no authored entries")
    agents: list[str] = []
    tasks: list[str] = []
    projects: list[str] = []
    project_sources: list[str] = []
    problems: list[str] = []
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            return _result(status="invalid", form="record", reason=f"entry {index} is not an object")
        if inherited_project and "project" not in entry:
            entry = {**entry, "project": inherited_project}
        identity, error = _entry_identity(entry, inherited_task)
        if error:
            return _result(status="invalid", form="record", reason=f"entry {index} has invalid {error}")
        assert identity is not None
        filled = _complete(identity, project_name)
        if filled["status"] != "ok":
            label = entry.get("outcome_id") or entry.get("id") or index
            problems.append(f"{label}: {filled['reason']}")
            if len(problems) >= 20:
                break
            continue
        if filled["agent"] not in agents:
            agents.append(filled["agent"])
        if filled.get("task") and filled["task"] not in tasks:
            tasks.append(filled["task"])
        if filled.get("project") and filled["project"] not in projects:
            projects.append(filled["project"])
        if filled.get("project_source") and filled["project_source"] not in project_sources:
            project_sources.append(filled["project_source"])
    if problems:
        return _result(
            status="partial",
            form="record",
            reason="some entries are missing provenance; " + "; ".join(problems),
            agents=agents,
            entries=len(entries),
        )
    return _result(
        status="ok",
        form="record",
        coverage="per-entry",
        agents=agents,
        agent=agents[0] if len(agents) == 1 else None,
        task=tasks[0] if len(tasks) == 1 else None,
        project=projects[0] if len(projects) == 1 else None,
        project_source=project_sources[0] if len(project_sources) == 1 else None,
        entries=len(entries),
        reason="Each entry records its own author.",
    )


def parse_json_value(data: Any, *, relative: str, project_name: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        return _result(status="missing", reason="JSON value is not an object")
    top, bad = _layer(data)
    if bad:
        return _result(status="invalid", form="record", reason=f"invalid {bad}")
    block = data.get("provenance") if isinstance(data.get("provenance"), dict) else {}
    block_layer, block_bad = _layer(block) if block else ({}, None)
    if block_bad:
        return _result(status="invalid", form="record", reason=f"invalid provenance {block_bad}")
    merged, conflict = _merge_layers(top, block_layer)
    if conflict:
        return _result(status="conflict", form="record", reason=conflict)
    if not merged.get("task"):
        merged["task"] = task_from_relative(relative)
    identity = _complete(merged, project_name)
    if identity["status"] == "ok":
        return identity
    inherited_task = merged.get("task")
    inherited_project = merged.get("project")
    if isinstance(data.get("usage"), list):
        parsed = _parse_entries(data["usage"], inherited_task, inherited_project, project_name)
        if parsed["status"] != "missing" or data["usage"]:
            return parsed
    outcomes = data.get("outcomes")
    if isinstance(outcomes, dict):
        return _parse_entries(list(outcomes.values()), inherited_task, inherited_project, project_name)
    return identity


def parse_jsonl(text: str, *, relative: str, project_name: str) -> dict[str, Any]:
    entries: list[Any] = []
    for index, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            return _result(status="invalid", form="record", reason=f"line {index} is not JSON")
        entries.append(item)
    parsed = _parse_entries(entries, task_from_relative(relative), None, project_name)
    return parsed


def _is_request_index(relative: str) -> bool:
    """Message request indexes point at an envelope that already names the author."""
    parts = Path(relative).parts
    return (
        len(parts) >= 5
        and parts[0] == ".agent-state"
        and parts[1] == "messages"
        and parts[3] == "requests"
    )


def _decode_text(raw: bytes) -> str | None:
    """Decode UTF-8. A short window may split the last character; trim that only."""
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        if exc.start < max(0, len(raw) - 3):
            return None
        try:
            return raw[: exc.start].decode("utf-8")
        except UnicodeDecodeError:
            return None


def _read_sample(path: Path, limit: int) -> tuple[bytes | None, str | None]:
    try:
        with path.open("rb") as stream:
            raw = stream.read(limit + 1)
    except OSError:
        return None, "unreadable"
    if b"\0" in raw:
        return None, "binary"
    return raw, None


def inspect_path(path: Path, *, root: Path, project_name: str) -> dict[str, Any]:
    relative = path.relative_to(root).as_posix()
    suffix = path.suffix.lower()
    try:
        size = path.lstat().st_size
    except OSError:
        result = _result(status="skipped", reason="unreadable")
        result["path"] = relative
        return result
    if suffix in {".json", ".jsonl"} and size > MAX_JSON_BYTES:
        result = _result(status="skipped", reason="too-large")
        result["path"] = relative
        return result
    limit = MAX_JSON_BYTES if suffix in {".json", ".jsonl"} else HEADER_WINDOW
    raw, skip = _read_sample(path, limit)
    if skip:
        result = _result(status="skipped", reason=skip)
        result["path"] = relative
        return result
    assert raw is not None
    text = _decode_text(raw[:limit])
    if text is None:
        result = _result(status="skipped", reason="binary")
        result["path"] = relative
        return result
    if suffix == ".jsonl":
        parsed = parse_jsonl(text, relative=relative, project_name=project_name)
    elif suffix == ".json":
        try:
            data = json.loads(text.lstrip("\ufeff"))
        except json.JSONDecodeError:
            parsed = _result(status="invalid", reason="file is not JSON")
        else:
            parsed = parse_json_value(data, relative=relative, project_name=project_name)
        filename_info = parse_filename(path.name)
        if filename_info and parsed["status"] == "missing":
            parsed = _result(
                status="ok",
                form="filename",
                coverage="lightweight",
                agent=filename_info["agent"],
                written_at=filename_info["written_at"],
                filename=filename_info,
                agents=[filename_info["agent"]],
                reason="Filename records the agent and the date only.",
            )
        elif filename_info and parsed.get("agent") and parsed["agent"] != filename_info["agent"] and parsed["status"] == "ok":
            parsed["status"] = "conflict"
            parsed["coverage"] = None
            parsed["reason"] = f"filename agent {filename_info['agent']} does not match {parsed['agent']}"
            parsed["filename"] = filename_info
        elif filename_info:
            parsed["filename"] = filename_info
    else:
        parsed = parse_text(text, filename=path.name)
    parsed["path"] = relative
    return parsed


def _inside_project(root: Path, raw: str) -> Path:
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = root / candidate
    # normpath does not follow symlinks; it only removes "." and "..".
    normalized = Path(os.path.normpath(candidate))
    try:
        normalized.relative_to(root)
    except ValueError as exc:
        raise ProvenanceError(f"Path escapes the project Git root: {raw}") from exc
    if _has_symlink_component(normalized, root):
        raise ProvenanceError(f"Refusing to follow a symlink: {raw}")
    if not normalized.exists():
        raise ProvenanceError(f"Path does not exist: {raw}")
    return normalized


def _has_symlink_component(path: Path, root: Path) -> bool:
    """True when any path component from root to path is a symlink.

    The walk does not resolve links, so a link whose target sits inside the
    project is still refused.
    """
    try:
        relative = path.relative_to(root)
    except ValueError:
        return True
    current = root
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            return True
    return False


def _collect(root: Path, extras: list[str]) -> tuple[list[Path], list[str], list[str]]:
    notes: list[str] = []
    scope: list[str] = []
    files: dict[str, Path] = {}

    def add_tree(path: Path, label: str) -> None:
        scope.append(label)
        if path.is_file():
            if path.name in EXEMPT_NAMES or path.name.endswith(".diff") or path.suffix.lower() not in SUPPORTED_SUFFIXES:
                return
            relative = path.relative_to(root).as_posix()
            if not _is_request_index(relative):
                files[relative] = path
            return
        for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
            current = Path(dirpath)
            dirnames[:] = sorted(
                name for name in dirnames if name not in SKIP_DIRS and not (current / name).is_symlink()
            )
            for name in sorted(filenames):
                file_path = current / name
                if file_path.is_symlink() or name in EXEMPT_NAMES or name.endswith(".diff"):
                    continue
                if file_path.suffix.lower() not in SUPPORTED_SUFFIXES:
                    continue
                relative = file_path.relative_to(root).as_posix()
                if _is_request_index(relative):
                    continue
                files[relative] = file_path

    for relative in (*DEFAULT_DIRS, *DEFAULT_FILES):
        path = root / relative
        if path.is_symlink():
            notes.append(f"Skipped symlinked scope path: {relative}")
            continue
        if not path.exists():
            continue
        add_tree(path, relative)
    for raw in extras:
        path = _inside_project(root, raw)
        label = path.relative_to(root).as_posix()
        add_tree(path, label)
    ordered = [files[key] for key in sorted(files)]
    if len(ordered) > MAX_FILES:
        notes.append(f"Stopped after {MAX_FILES} files")
        ordered = ordered[:MAX_FILES]
    return ordered, scope, notes


def _counts(files: list[dict[str, Any]]) -> dict[str, int]:
    counts = {name: 0 for name in ("ok", "missing", "partial", "invalid", "conflict", "skipped")}
    for item in files:
        status = item.get("status")
        if status in counts:
            counts[status] += 1
    return counts


def _stampable(item: dict[str, Any]) -> bool:
    if item.get("status") != "missing":
        return False
    suffix = Path(str(item.get("path", ""))).suffix.lower()
    return suffix in STAMP_SUFFIXES


def _insert_header(text: str, header: str) -> str:
    bom = ""
    body = text
    if body.startswith("\ufeff"):
        bom, body = "\ufeff", body[1:]
    front = FRONT_MATTER.match(body)
    if front:
        updated = body[: front.end()] + header + "\n" + body[front.end() :]
    else:
        updated = header + "\n" + body
    if updated and not updated.endswith("\n"):
        updated += "\n"
    return bom + updated


def _stamp_file(path: Path, header: str, root: Path) -> None:
    if path.is_symlink() or _has_symlink_component(path, root):
        raise ProvenanceError(f"Refusing to write through a symlink: {path}")
    try:
        original = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ProvenanceError(f"Cannot stamp unreadable file: {path}") from exc
    updated = _insert_header(original, header)
    mode = path.stat().st_mode
    descriptor, temporary = tempfile.mkstemp(prefix=".provenance-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(updated)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def check(root: Path, extras: list[str] | None = None, *, stamp: dict[str, str] | None = None) -> dict[str, Any]:
    project_name = root.name
    paths, scope, notes = _collect(root, list(extras or []))
    files = [inspect_path(path, root=root, project_name=project_name) for path in paths]
    stamped: list[str] = []
    if stamp is not None:
        header = render_comment(stamp["agent"], stamp["written_at"], stamp["task"], stamp["project"])
        for item in files:
            if not _stampable(item):
                continue
            target = root / str(item["path"])
            if target.is_symlink() or _has_symlink_component(target, root):
                item["status"] = "skipped"
                item["reason"] = "symlink"
                continue
            _stamp_file(target, header, root)
            stamped.append(str(item["path"]))
            refreshed = inspect_path(target, root=root, project_name=project_name)
            item.update(refreshed)
    counts = _counts(files)
    preview_paths = [str(item["path"]) for item in files if _stampable(item)]
    review = any(counts[name] for name in ("missing", "partial", "invalid", "conflict"))
    report_notes = list(notes)
    if not scope:
        report_notes.append(
            "No agent-state or handoff files were in scope. "
            "Default scope is .agent-state/, .handoff/, .skill-atlas/, and HANDOFF.md."
        )
    report_notes.extend(NOTES)
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "review" if review else "clean",
        "project": str(root),
        "project_name": project_name,
        "scope": scope,
        "checked": len(files),
        "counts": counts,
        "files": files,
        "stamped": stamped,
        "stamp_preview": {
            "files": preview_paths,
        },
        "apply": stamp is not None,
        "notes": report_notes,
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    root = repo_root(args.project)
    if args.apply and not args.confirm:
        raise ProvenanceError(
            "Stamping provenance requires both --apply and --confirm. "
            "Run provenance check without --apply to preview."
        )
    written_at = args.written_at or datetime.now(timezone.utc).isoformat()
    if args.written_at:
        written_at = require_time(args.written_at)
    stamp: dict[str, str] | None = None
    preview: dict[str, str] | None = None
    if args.agent or args.task or args.provenance_project or args.apply:
        if not args.agent or not args.task:
            raise ProvenanceError("A provenance stamp requires both --agent and --task")
        preview = {
            "agent": require_agent(args.agent),
            "written_at": require_time(written_at),
            "task": require_task(args.task),
            "project": require_project(args.provenance_project or root.name),
        }
        if args.apply:
            stamp = preview
    report = check(root, list(args.path or []), stamp=stamp)
    if preview is not None:
        report["stamp_preview"] = {**preview, "files": report["stamp_preview"]["files"]}
    else:
        report["stamp_preview"] = None
    if args.confirm and not args.apply:
        report["notes"] = ["--confirm does nothing without --apply.", *report["notes"]]
    return report


def _fmt_file(item: dict[str, Any]) -> str:
    parts = [str(item.get("path"))]
    form = item.get("form")
    coverage = item.get("coverage")
    if form:
        label = form if not coverage else f"{form}, {coverage}"
        parts.append(label)
    if item.get("agents") and len(item["agents"]) > 1:
        parts.append("agents " + ", ".join(item["agents"]))
    elif item.get("agent"):
        parts.append(f"agent {item['agent']}")
    if item.get("written_at"):
        parts.append(str(item["written_at"]))
    if item.get("task"):
        parts.append(f"task {item['task']}")
    if item.get("project"):
        source = " (scan root)" if item.get("project_source") == "scan-root" else ""
        parts.append(f"project {item['project']}{source}")
    if item.get("reason") and item.get("status") != "ok":
        parts.append(str(item["reason"]))
    elif item.get("coverage") == "lightweight":
        parts.append("agent and date only")
    return "- " + " — ".join(parts)


def emit_markdown(result: dict[str, Any]) -> None:
    counts = result["counts"]
    print("# Author provenance")
    print()
    print(f"- status: {result['status']}")
    print(f"- project: {result['project']}")
    print(f"- checked: {result['checked']}")
    for name in ("ok", "missing", "partial", "invalid", "conflict", "skipped"):
        print(f"- {name}: {counts[name]}")
    if result.get("stamped"):
        print(f"- stamped: {len(result['stamped'])}")
    print()
    groups = (
        ("missing", "Missing"),
        ("partial", "Partial"),
        ("invalid", "Invalid"),
        ("conflict", "Conflict"),
        ("skipped", "Skipped"),
    )
    for status, title in groups:
        rows = [item for item in result["files"] if item.get("status") == status]
        if not rows:
            continue
        print(f"## {title}")
        print()
        for item in rows:
            print(_fmt_file(item))
        print()
    if result.get("stamped"):
        print("## Stamped")
        print()
        for path in result["stamped"]:
            print(f"- {path}")
        print()
    preview = result.get("stamp_preview")
    if preview and preview.get("files"):
        print("## Stamp preview")
        print()
        print(f"- agent: {preview['agent']}")
        print(f"- written_at: {preview['written_at']}")
        print(f"- task: {preview['task']}")
        print(f"- project: {preview['project']}")
        for path in preview["files"]:
            print(f"- {path}")
        print()
        print("Not written. Re-run with --apply --confirm to stamp these Markdown and text files.")
        print()
    ok_rows = [item for item in result["files"] if item.get("status") == "ok"]
    if ok_rows:
        print("## OK")
        print()
        for item in ok_rows[:20]:
            print(_fmt_file(item))
        remaining = len(ok_rows) - 20
        if remaining > 0:
            print(f"- {remaining} more files with provenance")
        print()
    if result["status"] == "clean" and result["checked"]:
        print("No agent-written file in scope is missing provenance.")
        print()
    for note in result.get("notes") or []:
        print(f"- note: {note}")


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project", default=".")
    parser.add_argument(
        "--path",
        action="append",
        default=[],
        help="Extra file or directory inside the project. May be repeated. Refuses paths outside the Git root and symlinks.",
    )
    parser.add_argument("--agent", help="Agent name recorded when stamping missing Markdown or text.")
    parser.add_argument("--task", help="Task id recorded when stamping missing Markdown or text.")
    parser.add_argument(
        "--provenance-project",
        help="Project label recorded in a stamped header. Defaults to the repository directory name.",
    )
    parser.add_argument(
        "--written-at",
        help="ISO 8601 timestamp with a timezone, or YYYY-MM-DD, for a stamped header. Defaults to the current UTC time.",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Insert a provenance header into missing Markdown and text files. Requires --confirm, --agent and --task.",
    )
    parser.add_argument("--confirm", action="store_true", help="Confirm --apply. Does not write without --apply.")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    check_parser = actions.add_parser("check", help="Report agent-written files missing author provenance.")
    add_arguments(check_parser)
    args = parser.parse_args()
    try:
        result = run(args)
    except ProvenanceError as exc:
        raise SystemExit(f"Skill Atlas provenance refused: {exc}") from None
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        emit_markdown(result)


if __name__ == "__main__":
    main()
