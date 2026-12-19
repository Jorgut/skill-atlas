#!/usr/bin/env python3
"""Measure the context a handoff costs, without reading agent sessions."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import agent_handoff

PHASES = ("pre-verification", "during-work", "post-verification")
SOURCES = ("handoff", "pointer-target", "source-rescan", "tool-output")
EVIDENCE = ("locally-observed", "agent-reported")
MAX_RECORDS = 500


class ContextError(ValueError):
    """Unsafe or unsupported context measurement."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _store(root: Path, task: str) -> Path:
    if not agent_handoff.TASK_ID.fullmatch(task):
        raise ContextError("Task ID must use letters, numbers, dots, dashes or underscores")
    return root / agent_handoff.STATE_DIR / "context" / f"{task}.json"


def _load(path: Path, task: str) -> dict[str, Any]:
    if not path.is_file():
        return {"schema_version": 1, "task": task, "usage": [], "probes": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ContextError("Context store is unreadable") from exc
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise ContextError("Context store requires schema_version=1")
    if not isinstance(data.get("usage"), list):
        raise ContextError("Context store requires a 'usage' list")
    if not isinstance(data.get("probes", []), list):
        raise ContextError("Context store 'probes' must be a list")
    return data


def _save(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    handle, name = tempfile.mkstemp(prefix=".context-", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(payload)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _working_tree_bytes(root: Path) -> int:
    """Bytes of tracked files as they exist now, so a rescan reflects the current tree."""
    try:
        raw = agent_handoff.git_bytes(root, "ls-files", "-z")
    except agent_handoff.HandoffError:
        return 0
    total = 0
    for name in raw.split(b"\0"):
        if not name:
            continue
        path = root / name.decode("utf-8", "surrogateescape")
        try:
            total += path.lstat().st_size
        except OSError:
            continue
    return total


def _history(path: Path, task: str) -> tuple[int, int]:
    directory = path.parents[1] / "history" / task
    if not directory.is_dir():
        return 0, 0
    count = 0
    total = 0
    for item in directory.glob("*.json"):
        try:
            total += item.stat().st_size
            count += 1
        except OSError:
            continue
    return count, total


def budget(project: str | Path, task: str) -> dict[str, Any]:
    root = agent_handoff.repo_root(project)
    target, source = agent_handoff.resolve_checkpoint(root, task)
    if source is None:
        return {"status": "no-checkpoint", "task": task, "state_file": str(target),
                "notes": "No record was found; record a checkpoint first"}
    try:
        checkpoint = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ContextError("Checkpoint file is invalid or unreadable") from exc
    snapshot = checkpoint.get("snapshot") if isinstance(checkpoint.get("snapshot"), dict) else {}
    changes = (snapshot.get("changes") or {})
    pointers: list[str] = []
    for klass in ("tracked_staged", "tracked_unstaged", "untracked"):
        pointers.extend(item.get("path", "") for item in changes.get(klass) or [])
    pointers = [path for path in pointers if path]
    referenced = 0
    for relative in set(pointers):
        try:
            referenced += (source / relative).lstat().st_size
        except OSError:
            continue
    untracked_bytes = sum(item.get("bytes") or 0 for item in changes.get("untracked") or [])
    artifact_bytes = target.stat().st_size
    history_count, history_bytes = _history(target, task)
    full_rescan = _working_tree_bytes(source) + untracked_bytes
    return {
        "status": "ok",
        "task": task,
        "state_file": str(target),
        "resolved_from": str(source) if source != root else None,
        "snapshot_id": snapshot.get("snapshot_id"),
        "budget": {
            "artifact_bytes": artifact_bytes,
            "artifact_tokens_estimate": max(1, artifact_bytes // 4),
            "history_records": history_count,
            "history_bytes": history_bytes,
            "pointer_count": len(pointers),
            "referenced_bytes": referenced,
            "full_rescan_bytes": full_rescan,
            "rescan_ratio_against_pointers": (
                round(referenced / full_rescan, 3) if full_rescan else None),
        },
        "notes": [
            "Token counts are estimates from bytes/4, not provider measurements",
            "full_rescan_bytes covers tracked working-tree files plus untracked bytes",
        ],
    }


def record(project: str | Path, task: str, agent: str, phase: str, source: str,
           size_bytes: int, tokens: int | None = None, evidence: str = "agent-reported",
           note: str | None = None) -> dict[str, Any]:
    if phase not in PHASES:
        raise ContextError(f"phase must be one of: {', '.join(PHASES)}")
    if source not in SOURCES:
        raise ContextError(f"source must be one of: {', '.join(SOURCES)}")
    if evidence not in EVIDENCE:
        raise ContextError(f"evidence must be one of: {', '.join(EVIDENCE)}")
    if isinstance(size_bytes, bool) or not isinstance(size_bytes, int) or size_bytes < 0:
        raise ContextError("bytes must be a non-negative integer")
    if tokens is not None and (isinstance(tokens, bool) or not isinstance(tokens, int) or tokens < 0):
        raise ContextError("tokens must be a non-negative integer")
    root = agent_handoff.repo_root(project)
    path = _store(root, task)
    data = _load(path, task)
    if len(data["usage"]) >= MAX_RECORDS:
        raise ContextError(f"At most {MAX_RECORDS} context records are kept per task")
    entry = {
        "agent": agent, "phase": phase, "source": source, "bytes": size_bytes,
        "tokens": tokens, "evidence": evidence, "note": note, "recorded_at": _now(),
    }
    data["usage"].append(entry)
    _save(path, data)
    return {"status": "recorded", "task": task, "store_file": str(path),
            "record": entry,
            "notes": "Local declaration only; no session, log or source file was read"}


PROBE_RESULTS = ("correct", "partial", "missing")


def _facts(root: Path, task: str) -> tuple[list[dict[str, Any]] | None, Path, Path | None]:
    target, source = agent_handoff.resolve_checkpoint(root, task)
    if source is None:
        return None, target, None
    try:
        checkpoint = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ContextError("Checkpoint file is invalid or unreadable") from exc
    facts = checkpoint.get("critical_facts")
    return (facts if isinstance(facts, list) else []), target, source


def probe(project: str | Path, task: str, agent: str | None = None,
          results: list[str] | None = None) -> dict[str, Any]:
    """List critical facts for a recall probe, or record the receiver's answers.

    The facts are the ground truth; the receiver restates them before reading
    code and an evaluator marks each fact correct, partial or missing.
    """
    root = agent_handoff.repo_root(project)
    facts, target, source = _facts(root, task)
    if source is None:
        return {"status": "no-checkpoint", "task": task, "state_file": str(target),
                "notes": "No record was found; record a checkpoint with critical facts first"}
    if not facts:
        return {"status": "no-critical-facts", "task": task, "state_file": str(target),
                "notes": "The checkpoint has no critical_facts; add --critical-fact when recording it"}
    if not results:
        return {"status": "ok", "task": task, "state_file": str(target),
                "resolved_from": str(source) if source != root else None,
                "facts": facts,
                "instructions": "Ask the receiver to restate these facts before reading code; "
                                "record answers with --result ID=correct|partial|missing.",
                "notes": "Read-only listing; no source file or session was read"}
    if not agent:
        raise ContextError("--agent is required when recording probe results")
    known = {item["id"] for item in facts}
    parsed: dict[str, str] = {}
    for raw in results:
        if "=" not in raw:
            raise ContextError("--result must be <fact-id>=correct|partial|missing")
        fact_id, value = raw.split("=", 1)
        if fact_id not in known:
            raise ContextError(f"Unknown fact id: {fact_id}")
        if value not in PROBE_RESULTS:
            raise ContextError("--result value must be correct, partial or missing")
        parsed[fact_id] = value
    counts = {name: 0 for name in PROBE_RESULTS}
    for fact in facts:
        counts[parsed.get(fact["id"], "missing")] += 1
    recall = round((counts["correct"] + 0.5 * counts["partial"]) / len(facts), 3)
    label = "full-recall" if recall == 1 else ("partial-recall" if recall > 0 else "no-recall")
    path = _store(root, task)
    data = _load(path, task)
    probes = data.setdefault("probes", [])
    if len(probes) >= MAX_RECORDS:
        raise ContextError(f"At most {MAX_RECORDS} probe records are kept per task")
    entry = {"agent": agent, "recorded_at": _now(), "results": parsed,
             "counts": counts, "recall": recall, "probe_status": label}
    probes.append(entry)
    _save(path, data)
    missing = [item for item in facts if parsed.get(item["id"], "missing") == "missing"]
    return {"status": "recorded", "task": task, "state_file": str(target),
            "store_file": str(path), "probe": entry, "missing": missing,
            "notes": "Evaluator marks only; no source file or session was read"}


def report(project: str | Path, task: str) -> dict[str, Any]:
    measured = budget(project, task)
    if measured["status"] == "no-checkpoint":
        return measured
    root = agent_handoff.repo_root(project)
    path = _store(root, task)
    data = _load(path, task)
    usage = data["usage"]
    recorded = sum(item.get("bytes", 0) for item in usage)
    handoff_bytes = sum(item.get("bytes", 0) for item in usage if item.get("source") == "handoff")
    rescan_bytes = sum(item.get("bytes", 0) for item in usage if item.get("source") == "source-rescan")
    pointer_reads = sum(1 for item in usage if item.get("source") == "pointer-target")
    unverified = sum(1 for item in usage if item.get("evidence") == "agent-reported")
    observed = sum(1 for item in usage if item.get("evidence") == "locally-observed")
    full = measured["budget"]["full_rescan_bytes"]
    if not usage:
        evidence_status = "none"
    elif observed and unverified:
        evidence_status = "mixed"
    elif observed:
        evidence_status = "observed-only"
    else:
        evidence_status = "agent-reported-only"
    return {
        **measured,
        "store_file": str(path),
        "usage_records": len(usage),
        "usage": usage,
        "metrics": {
            "recorded_bytes": recorded,
            "handoff_bytes": handoff_bytes,
            "rescan_bytes": rescan_bytes,
            "rescan_ratio": round(rescan_bytes / full, 3) if full else None,
            "pointer_reads": pointer_reads,
            "compensation_reads": sum(1 for item in usage
                                      if item.get("source") in ("pointer-target", "source-rescan")),
            "unverified_records": unverified,
            "observed_records": observed,
            "evidence_status": evidence_status,
            "probe_recall": ((data.get("probes") or [{}])[-1].get("recall")
                             if data.get("probes") else None),
        },
        "probe": (data.get("probes") or [None])[-1],
        "notes": [
            "Ratios use declared usage, not provider token counts",
            "A rescan_ratio near 1 means the receiver mostly re-read the project",
        ],
    }


def emit_markdown(action: str, result: dict[str, Any]) -> None:
    if result["status"] == "no-checkpoint":
        print(f"# Context {action}: no-checkpoint")
        print(f"- task: {result['task']}")
        print(f"- note: {result['notes']}")
        return
    if action == "probe":
        if result["status"] == "no-critical-facts":
            print(f"# Context probe: no-critical-facts")
            print(f"- task: {result['task']}")
            print(f"- note: {result['notes']}")
            return
        if result["status"] == "recorded":
            probe = result["probe"]
            print("# Context probe: recorded")
            print(f"- task: {result['task']}")
            print(f"- agent: {probe['agent']} · recall {probe['recall']} ({probe['probe_status']})")
            print(f"- counts: {probe['counts']}")
            for item in result.get("missing") or []:
                print(f"- missing: {item['id']} ({item['kind']}): {item['text']}")
            print(f"- note: {result['notes']}")
            return
        print(f"# Context probe: {result['task']}")
        for item in result["facts"]:
            print(f"- {item['id']} [{item['kind']}]: {item['text']}")
        print(f"- note: {result['instructions']}")
        return
    if action == "record":
        item = result["record"]
        print("# Context record: recorded")
        print(f"- task: {result['task']}")
        print(f"- agent: {item['agent']} · {item['phase']} · {item['source']}")
        print(f"- bytes: {item['bytes']} (tokens {item['tokens']})")
        print(f"- evidence: {item['evidence']}")
        print(f"- store: `{result['store_file']}`")
        print(f"- note: {result['notes']}")
        return
    print(f"# Context {action}: {result['task']}")
    items = result["budget"]
    print(f"- record: `{result['state_file']}`")
    print(f"- artifact: {items['artifact_bytes']} bytes (~{items['artifact_tokens_estimate']} tokens)")
    print(f"- history: {items['history_records']} record(s), {items['history_bytes']} bytes")
    print(f"- pointers: {items['pointer_count']} ({items['referenced_bytes']} bytes)")
    print(f"- full rescan: {items['full_rescan_bytes']} bytes")
    if action == "report":
        metrics = result["metrics"]
        if metrics.get("probe_recall") is not None:
            print(f"- probe recall: {metrics['probe_recall']}")
        print(f"- usage records: {result['usage_records']} ({metrics['evidence_status']})")
        print(f"- recorded bytes: {metrics['recorded_bytes']} "
              f"(handoff {metrics['handoff_bytes']}, rescan {metrics['rescan_bytes']})")
        print(f"- rescan ratio: {metrics['rescan_ratio']}")
        print(f"- compensation reads: {metrics['compensation_reads']}; "
              f"unverified records: {metrics['unverified_records']}")
    for note in result.get("notes") or []:
        print(f"- note: {note}")


def add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project", default=".")
    parser.add_argument("--task", required=True)
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")


def add_record_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--agent", required=True)
    parser.add_argument("--phase", choices=PHASES, default="pre-verification")
    parser.add_argument("--source", choices=SOURCES, required=True)
    parser.add_argument("--bytes", type=int, required=True)
    parser.add_argument("--tokens", type=int)
    parser.add_argument("--evidence", choices=EVIDENCE, default="agent-reported")
    parser.add_argument("--note")
    add_common_arguments(parser)


def add_probe_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--agent", help="Receiver name; required when recording results.")
    parser.add_argument("--result", action="append", default=[],
                        help="Evaluator marking: FACT_ID=correct|partial|missing; repeatable.")
    add_common_arguments(parser)
