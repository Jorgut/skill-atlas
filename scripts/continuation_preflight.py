"""Read-only continuation preflight. Never dispatches or grants authority."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import agent_handoff
import task_lease
from continuation_policy import decide


def preflight(project, agent, snapshot, *, lease_dir=None):
    """Inspect real local checkpoints and leases; report advisory findings only.

    Snapshot flags and evidence IDs are caller claims, not authentication.
    Even a consistent checkpoint is agent-reported, not independent proof.
    """
    candidate = decide(snapshot)
    result = {"candidate": candidate, "status": "stopped", "findings": [],
              "dispatch_authorized": False}
    if candidate["action"] == "stop":
        return result
    if not isinstance(agent, str) or not agent.strip():
        result["findings"].append({"reason": "missing-agent"})
        return result
    try:
        root = agent_handoff.repo_root(project)
        for task in snapshot["tasks"]:
            if task["status"] != "verified":
                continue
            task_id = task["id"]
            check = agent_handoff.inspect_checkpoint(argparse.Namespace(project=root, task=task_id))
            if check.get("status") != "checkpoint-consistent":
                reason = "checkpoint-missing-or-changed"
            elif check.get("receiver", {}).get("relation", "identical") != "identical":
                reason = "receiver-worktree-differs"
            elif check.get("test_evidence", {}).get("status") != "valid":
                reason = "test-evidence-not-current"
            elif check.get("checkpoint", {}).get("tests", {}).get("result") != "passed":
                reason = "no-passing-test-record"
            else:
                reason = "independent-verification-required"
            result["findings"].append({"task": task_id, "reason": reason})
        if candidate["task"]:
            lease = task_lease.status(root, candidate["task"], lease_dir)
            if lease.get("status") == "active":
                owner = lease.get("lease", {}).get("agent")
                result["findings"].append({"task": candidate["task"], "reason":
                    "active-lease-other-agent" if owner != agent else "active-lease-same-label-not-authenticated"})
            elif lease.get("status") not in {"no-lease", "expired"}:
                result["findings"].append({"task": candidate["task"], "reason": "unknown-lease-status"})
    except (agent_handoff.HandoffError, task_lease.LeaseError, OSError, ValueError,
            AttributeError, TypeError, KeyError, RecursionError):
        result["findings"].append({"reason": "local-evidence-unavailable"})
    result["status"] = "review-required" if result["findings"] else "candidate-only"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--agent", required=True)
    parser.add_argument("--snapshot", required=True, type=Path)
    parser.add_argument("--lease-dir")
    args = parser.parse_args()
    try:
        if args.snapshot.stat().st_size > 1024 * 1024:
            raise ValueError("snapshot too large")
        snapshot = json.loads(args.snapshot.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        snapshot = None
    print(json.dumps(preflight(args.project, args.agent, snapshot, lease_dir=args.lease_dir), sort_keys=True))


if __name__ == "__main__":
    main()
