"""Opt-in, read-only continuation decision prototype. No host integration."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
STATUSES = {"pending", "running", "claimed", "verified", "blocked"}
MAX_TASKS = 200


def _result(action, reason, task=None):
    return {"action": action, "reason": reason, "task": task}


def decide(snapshot):
    """Return a recommendation, not authorization, execution or attestation."""
    if not isinstance(snapshot, dict):
        return _result("stop", "invalid-snapshot")
    # Explicit stop/authorization controls take precedence over task data.
    for key in ("cancelled", "paused", "authorized", "human_required"):
        if type(snapshot.get(key)) is not bool:
            return _result("stop", "invalid-control")
    if snapshot["cancelled"]:
        return _result("stop", "cancelled")
    if snapshot["paused"]:
        return _result("stop", "paused")
    if not snapshot["authorized"]:
        return _result("stop", "not-authorized")
    if snapshot["human_required"]:
        return _result("stop", "human-required")
    if snapshot.get("schema_version") != 1 or not isinstance(snapshot.get("goal"), str) or not snapshot["goal"].strip():
        return _result("stop", "invalid-goal")
    for key in ("iterations", "max_iterations", "no_progress", "max_no_progress"):
        if type(snapshot.get(key)) is not int or snapshot[key] < 0:
            return _result("stop", "invalid-budget")
    if not 1 <= snapshot["max_iterations"] <= 1000 or not 1 <= snapshot["max_no_progress"] <= 20:
        return _result("stop", "invalid-budget")
    if snapshot["iterations"] >= snapshot["max_iterations"]:
        return _result("stop", "budget-exhausted")
    if snapshot["no_progress"] >= snapshot["max_no_progress"]:
        return _result("stop", "no-progress")
    tasks = snapshot.get("tasks")
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= MAX_TASKS:
        return _result("stop", "invalid-tasks")
    by_id = {}
    for task in tasks:
        if not isinstance(task, dict):
            return _result("stop", "invalid-task")
        name = task.get("id")
        status = task.get("status")
        deps = task.get("depends_on")
        evidence = task.get("evidence_ids")
        if not isinstance(name, str) or not ID.fullmatch(name) or name in by_id:
            return _result("stop", "invalid-task-id")
        if not isinstance(status, str) or status not in STATUSES:
            return _result("stop", "invalid-status")
        if not isinstance(deps, list) or any(not isinstance(d, str) or not ID.fullmatch(d) for d in deps) or len(set(deps)) != len(deps):
            return _result("stop", "invalid-dependencies")
        if not isinstance(evidence, list) or any(not isinstance(e, str) or not ID.fullmatch(e) for e in evidence):
            return _result("stop", "invalid-evidence")
        if status == "verified" and not evidence:
            return _result("stop", "missing-evidence")
        by_id[name] = task
    if any(d not in by_id for t in tasks for d in t["depends_on"]):
        return _result("stop", "unknown-dependency")
    # Check the complete graph, including completed nodes, for cycles.
    visited = set()
    while len(visited) < len(tasks):
        ready = {t["id"] for t in tasks if t["id"] not in visited and set(t["depends_on"]) <= visited}
        if not ready:
            return _result("stop", "dependency-cycle")
        visited.update(ready)
    verified = {t["id"] for t in tasks if t["status"] == "verified"}
    if any(not set(t["depends_on"]) <= verified for t in tasks if t["id"] in verified):
        return _result("stop", "inconsistent-verification")
    if len(verified) == len(tasks):
        return _result("complete", "all-tasks-verified")
    # Verify claimed work first; never treat a claim as evidence.
    for status, action in (("claimed", "verify"), ("pending", "continue")):
        for task in tasks:
            if task["status"] == status and set(task["depends_on"]) <= verified:
                return _result(action, "ready-" + status, task["id"])
    return _result("stop", "no-ready-task")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path, help="Explicit experimental snapshot JSON")
    args = parser.parse_args()
    try:
        if args.snapshot.stat().st_size > 1024 * 1024:
            raise ValueError("snapshot too large")
        decision = decide(json.loads(args.snapshot.read_text(encoding="utf-8")))
    except (OSError, ValueError, RecursionError):
        decision = _result("stop", "invalid-snapshot")
    print(json.dumps(decision, sort_keys=True))


if __name__ == "__main__":
    main()
