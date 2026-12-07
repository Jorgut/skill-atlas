#!/usr/bin/env python3
"""Local, evidence-linked records of skill and model task outcomes."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import agent_handoff

SCHEMA_VERSION = 1
TASK_TYPES = ("code", "visual-understanding", "image-generation", "writing", "research", "3d", "other")
STATUSES = ("passed", "failed", "partial", "inconclusive", "not-evaluated")
TEST_RESULTS = ("passed", "failed", "not-run", "unknown")
HUMAN_RESULTS = ("passed", "failed", "not-reviewed", "unknown")
CONFIDENCE = ("none", "low", "medium", "high")
TASK_ID = agent_handoff.TASK_ID
COMMIT = re.compile(r"^[0-9a-f]{7,64}$")
MAX_EVIDENCE = 20
MAX_EVIDENCE_LENGTH = 300


class OutcomeError(ValueError):
    """Unsafe or unsupported outcome request."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _store(project: str | Path) -> Path:
    root = agent_handoff.repo_root(project)
    return root / agent_handoff.STATE_DIR / "outcomes.json"


def _load(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {"schema_version": SCHEMA_VERSION, "outcomes": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise OutcomeError(f"Outcome store is unreadable: {path}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise OutcomeError("Outcome store requires schema_version=1")
    if not isinstance(data.get("outcomes"), dict):
        raise OutcomeError("Outcome store requires an 'outcomes' object")
    return data


def _save(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    handle, name = tempfile.mkstemp(prefix=".outcomes-", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(payload)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _text(value: Any, field: str, limit: int = 120, required: bool = False) -> str:
    if value is None:
        if required:
            raise OutcomeError(f"--{field} is required")
        return ""
    if not isinstance(value, str):
        raise OutcomeError(f"--{field} must be text")
    cleaned = value.strip()
    if any(ord(char) < 32 and char not in "\n\t" for char in cleaned):
        raise OutcomeError(f"--{field} contains control characters")
    if len(cleaned) > limit:
        raise OutcomeError(f"--{field} must be at most {limit} characters")
    if required and not cleaned:
        raise OutcomeError(f"--{field} is required")
    return cleaned


def _iso(value: str, field: str) -> str:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise OutcomeError(f"--{field} must be an ISO 8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise OutcomeError(f"--{field} must include a timezone")
    return parsed.astimezone(timezone.utc).isoformat()


def _evidence(values: list[str] | None) -> list[str]:
    items: list[str] = []
    for value in values or []:
        cleaned = _text(value, "evidence-ref", MAX_EVIDENCE_LENGTH)
        if not cleaned:
            raise OutcomeError("--evidence-ref cannot be empty")
        if cleaned not in items:
            items.append(cleaned)
    if len(items) > MAX_EVIDENCE:
        raise OutcomeError(f"At most {MAX_EVIDENCE} evidence refs are allowed")
    return items


def _choice(value: str, field: str, choices: tuple[str, ...]) -> str:
    if value not in choices:
        raise OutcomeError(f"--{field} must be one of: {', '.join(choices)}")
    return value


def outcome_id(record: dict[str, Any]) -> str:
    parts = [
        record["task_id"], record["skill_id"], record.get("skill_version") or "",
        record["agent"], record["model_id"], record.get("model_version") or "",
        record.get("git_commit") or "",
    ]
    return "oc_" + hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()[:16]


def record(args: argparse.Namespace) -> dict[str, Any]:
    task_id = _text(args.task_id, "task-id", required=True)
    if not TASK_ID.fullmatch(task_id):
        raise OutcomeError("--task-id must use 1-80 letters, numbers, dots, dashes or underscores")
    task_type = _choice(args.task_type, "task-type", TASK_TYPES)
    skill_id = _text(args.skill_id, "skill-id", required=True)
    skill_version = _text(args.skill_version, "skill-version") or None
    skill_source = _text(args.skill_source, "skill-source", 300) or None
    agent = _text(args.agent, "agent", required=True)
    model_id = _text(args.model, "model", required=True)
    model_version = _text(args.model_version, "model-version") or None
    git_commit = (_text(args.git_commit, "git-commit") or "").lower() or None
    if git_commit and not COMMIT.fullmatch(git_commit):
        raise OutcomeError("--git-commit must be 7-64 lowercase hex characters")
    executed_at = _iso(args.executed_at, "executed-at") if args.executed_at else _now()
    test_result = _choice(args.automated_test, "automated-test", TEST_RESULTS)
    human_result = _choice(args.human_review, "human-review", HUMAN_RESULTS)
    status = _choice(args.status, "status", STATUSES)
    evidence = _evidence(args.evidence_ref)
    confidence = _choice(args.confidence, "confidence", CONFIDENCE)
    if status == "passed":
        if test_result != "passed":
            raise OutcomeError("A passed outcome requires --automated-test passed")
        if not evidence:
            raise OutcomeError("A passed outcome requires at least one --evidence-ref")
    if status == "failed" and test_result != "failed" and human_result != "failed":
        raise OutcomeError("A failed outcome requires a failed test or a failed review")
    record_data: dict[str, Any] = {
        "outcome_id": "",
        "task_id": task_id,
        "task_type": task_type,
        "skill_id": skill_id,
        "skill_version": skill_version,
        "skill_source": skill_source,
        "agent": agent,
        "model_id": model_id,
        "model_version": model_version,
        "model_version_known": model_version is not None,
        "git_commit": git_commit,
        "executed_at": executed_at,
        "automated_test_result": test_result,
        "human_review_result": human_result,
        "outcome_status": status,
        "evidence_refs": evidence,
        "evidence_confidence": confidence,
    }
    record_data["outcome_id"] = outcome_id(record_data)
    path = _store(args.project)
    data = _load(path)
    existing = data["outcomes"].get(record_data["outcome_id"])
    now = _now()
    if existing:
        record_data["created_at"] = existing.get("created_at", now)
        record_data["updated_at"] = now
    else:
        record_data["created_at"] = now
        record_data["updated_at"] = None
    data["outcomes"][record_data["outcome_id"]] = record_data
    _save(path, data)
    return {
        "status": "recorded",
        "deduplicated": existing is not None,
        "outcome_id": record_data["outcome_id"],
        "store_file": str(path),
        "outcome": record_data,
        "notes": "Local outcome only; no test was executed and no session data was read",
    }


def _filtered(data: dict[str, Any], args: argparse.Namespace) -> list[dict[str, Any]]:
    items = list(data["outcomes"].values())
    filters = {
        "task_type": getattr(args, "task_type", None),
        "skill_id": getattr(args, "skill", None),
        "model_id": getattr(args, "model", None),
        "agent": getattr(args, "agent", None),
        "outcome_status": getattr(args, "result", None),
    }
    for field, value in filters.items():
        if value:
            items = [item for item in items if item.get(field) == value]
    since = getattr(args, "since", None)
    until = getattr(args, "until", None)
    if since:
        cutoff = _iso(since, "since")
        items = [item for item in items if item.get("executed_at", "") >= cutoff]
    if until:
        cutoff = _iso(until, "until")
        items = [item for item in items if item.get("executed_at", "") <= cutoff]
    items.sort(key=lambda item: (item.get("executed_at", ""), item["outcome_id"]), reverse=True)
    return items


def list_outcomes(args: argparse.Namespace) -> dict[str, Any]:
    path = _store(args.project)
    data = _load(path)
    items = _filtered(data, args)
    limit = max(1, int(getattr(args, "limit", 50)))
    return {"status": "ok", "store_file": str(path), "total": len(items),
            "returned": len(items[:limit]), "outcomes": items[:limit],
            "notes": "Read-only list; no test was executed and no session data was read"}


def show(args: argparse.Namespace) -> dict[str, Any]:
    path = _store(args.project)
    data = _load(path)
    item = data["outcomes"].get(args.id)
    if item is None:
        raise OutcomeError(f"Unknown outcome: {args.id}")
    return {"status": "ok", "store_file": str(path), "outcome": item}


def summary(args: argparse.Namespace) -> dict[str, Any]:
    path = _store(args.project)
    data = _load(path)
    items = list(data["outcomes"].values())
    task_type = getattr(args, "task_type", None)
    if task_type:
        items = [item for item in items if item.get("task_type") == task_type]
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for item in items:
        key = (item.get("task_type", "other"), item.get("skill_id", ""), item.get("model_id", ""))
        groups.setdefault(key, []).append(item)
    rows = []
    for (group_type, skill_id, model_id), group in sorted(groups.items()):
        statuses = {status: 0 for status in STATUSES}
        tests = {result: 0 for result in TEST_RESULTS}
        human = {result: 0 for result in HUMAN_RESULTS}
        for item in group:
            statuses[item.get("outcome_status", "not-evaluated")] += 1
            tests[item.get("automated_test_result", "unknown")] += 1
            human[item.get("human_review_result", "unknown")] += 1
        dates = sorted(item.get("executed_at", "") for item in group)
        rows.append({
            "task_type": group_type,
            "skill_id": skill_id,
            "model_id": model_id,
            "samples": len(group),
            "first_executed_at": dates[0] if dates else None,
            "last_executed_at": dates[-1] if dates else None,
            "status_counts": statuses,
            "automated_test_counts": tests,
            "human_review_counts": human,
            "evidence_backed": sum(1 for item in group if item.get("evidence_refs")),
            "unknown_model_versions": sum(1 for item in group if not item.get("model_version_known")),
        })
    return {"status": "ok", "store_file": str(path), "groups": rows,
            "notes": "Counts only; task types are never merged into one success rate"}


def emit_markdown(action: str, result: dict[str, Any]) -> None:
    if action == "record":
        item = result["outcome"]
        print(f"# Outcome: {result['status']}")
        print(f"- id: {result['outcome_id']}" + (" (updated)" if result["deduplicated"] else ""))
        print(f"- task: {item['task_id']} ({item['task_type']})")
        print(f"- skill: {item['skill_id']} {item['skill_version'] or ''}".rstrip())
        print(f"- agent/model: {item['agent']} + {item['model_id']} "
              f"{item['model_version'] or '(version unknown)'}")
        print(f"- status: {item['outcome_status']}")
        print(f"- tests: {item['automated_test_result']}; review: {item['human_review_result']}")
        print(f"- evidence: {len(item['evidence_refs'])} ref(s), confidence {item['evidence_confidence']}")
        print(f"- store: `{result['store_file']}`")
        print(f"- note: {result['notes']}")
        return
    if action == "show":
        item = result["outcome"]
        print(f"# Outcome {item['outcome_id']}")
        for key in ("task_id", "task_type", "skill_id", "skill_version", "agent",
                    "model_id", "model_version", "git_commit", "executed_at",
                    "automated_test_result", "human_review_result", "outcome_status",
                    "evidence_confidence"):
            print(f"- {key}: {item.get(key)}")
        for ref in item.get("evidence_refs") or []:
            print(f"- evidence: {ref}")
        return
    if action == "list":
        print("# Outcomes")
        print(f"- store: `{result['store_file']}`")
        print(f"- total: {result['total']}; returned: {result['returned']}")
        for item in result["outcomes"]:
            print(f"- {item['outcome_id']}: {item['task_type']} {item['skill_id']} "
                  f"+ {item['model_id']} -> {item['outcome_status']} ({item['executed_at'][:10]})")
        print(f"- note: {result['notes']}")
        return
    print("# Outcome summary")
    print(f"- store: `{result['store_file']}`")
    for row in result["groups"]:
        print(f"- {row['task_type']} · {row['skill_id']} · {row['model_id']}: "
              f"{row['samples']} sample(s), {row['first_executed_at'][:10]}..{row['last_executed_at'][:10]}")
        print(f"  - status: {row['status_counts']}")
        print(f"  - tests: {row['automated_test_counts']}")
        print(f"  - review: {row['human_review_counts']}")
        print(f"  - evidence-backed: {row['evidence_backed']}; unknown model version: {row['unknown_model_versions']}")
    print(f"- note: {result['notes']}")


def add_store_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project", default=".")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")


def add_record_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--task-type", required=True, choices=TASK_TYPES)
    parser.add_argument("--skill-id", required=True)
    parser.add_argument("--skill-version")
    parser.add_argument("--skill-source")
    parser.add_argument("--agent", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--model-version")
    parser.add_argument("--git-commit")
    parser.add_argument("--executed-at")
    parser.add_argument("--automated-test", choices=TEST_RESULTS, default="unknown")
    parser.add_argument("--human-review", choices=HUMAN_RESULTS, default="not-reviewed")
    parser.add_argument("--status", choices=STATUSES, default="not-evaluated")
    parser.add_argument("--evidence-ref", action="append", default=[])
    parser.add_argument("--confidence", choices=CONFIDENCE, default="none")
    add_store_arguments(parser)


def add_list_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--task-type", choices=TASK_TYPES)
    parser.add_argument("--skill")
    parser.add_argument("--model")
    parser.add_argument("--agent")
    parser.add_argument("--result", choices=STATUSES)
    parser.add_argument("--since", help="ISO 8601 lower bound on executed_at.")
    parser.add_argument("--until", help="ISO 8601 upper bound on executed_at.")
    parser.add_argument("--limit", type=int, default=50)
    add_store_arguments(parser)


def add_show_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--id", required=True)
    add_store_arguments(parser)


def add_summary_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--task-type", choices=TASK_TYPES)
    add_store_arguments(parser)
