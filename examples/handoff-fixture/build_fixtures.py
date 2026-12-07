#!/usr/bin/env python3
"""Build disposable repositories for the five handoff onboarding scenarios.

Each directory contains a real git repository with a recorded state, plus a
SCENARIO.txt explaining what to run and what to expect. Nothing here touches a
user project; everything is created under --target.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import agent_handoff  # noqa: E402
import handoff_advisor  # noqa: E402


def git(directory: Path, *argv: str) -> None:
    subprocess.run(["git", "-C", str(directory), *argv], check=True,
                   capture_output=True, text=True)


def options(project: Path, task: str, **overrides):
    params = dict(project=str(project), task=task, command="handoff",
                  agent="Codex", summary="fixture", completed=[], remaining=[],
                  next_action="continue", test_command=None, test_result="not-run")
    params.update(overrides)
    return type("Options", (), params)()


def make_repo(path: Path, with_agent: bool = False) -> None:
    path.mkdir(parents=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.email", "fixture@example.invalid")
    git(path, "config", "user.name", "Fixture")
    (path / "app.py").write_text("print(1)\n")
    (path / ".gitignore").write_text(".agent-state/\nSCENARIO.txt\nADVISE.json\n")
    git(path, "add", "-A")
    git(path, "commit", "-qm", "initial")
    if with_agent:
        (path / ".skill-atlas").mkdir()
        (path / ".skill-atlas/model-agent-profiles.json").write_text(json.dumps({
            "schema_version": 1,
            "models": [{"id": "m1", "capabilities": ["code"],
                        "capability_evidence": "fixture", "access_status": "configured"}],
            "agents": [{"id": "a1", "supported_models": ["m1"], "tools": ["filesystem"],
                        "access_status": "configured"}],
        }))


def write_note(path: Path, text: str) -> None:
    (path / "SCENARIO.txt").write_text(text.strip() + "\n")


def build(target: Path) -> dict:
    target.mkdir(parents=True, exist_ok=True)
    scenarios = {}

    clean = target / "success-clean"
    make_repo(clean)
    agent_handoff.write_checkpoint(options(clean, "task-1", test_command="python3 -m unittest",
                                           test_result="passed", test_exit_code=0))
    write_note(clean, """
Success: a clean handoff.
  python3 <skill-root>/scripts/skill_atlas.py resume --project . --task task-1
Expected: checkpoint-consistent, test evidence valid.
""")
    scenarios["success-clean"] = str(clean)

    mismatch = target / "mismatch-after-edit"
    make_repo(mismatch)
    agent_handoff.write_checkpoint(options(mismatch, "task-1"))
    (mismatch / "app.py").write_text("print(2)\n")
    write_note(mismatch, """
Mismatch: the workspace changed after the record.
  python3 <skill-root>/scripts/skill_atlas.py resume --project . --task task-1
Expected: review-required, with tracked_unstaged added.
""")
    scenarios["mismatch-after-edit"] = str(mismatch)

    failed = target / "test-failure"
    make_repo(failed)
    agent_handoff.write_checkpoint(options(failed, "task-1", agent="Codex",
                                           test_command="python3 -m unittest",
                                           test_result="failed", test_exit_code=1,
                                           test_failed=1))
    write_note(failed, """
Test failure: a handoff whose recorded test failed.
  python3 <skill-root>/scripts/skill_atlas.py evidence diff --project . --task task-1
Expected: status ok, test evidence from a failed run, no "passed" claim.
""")
    scenarios["test-failure"] = str(failed)

    insufficient = target / "insufficient-evidence"
    make_repo(insufficient)
    agent_handoff.write_checkpoint(options(insufficient, "task-1"))
    write_note(insufficient, """
Insufficient evidence: no test was recorded.
  python3 <skill-root>/scripts/skill_atlas.py resume --project . --task task-1
Expected: test evidence not-run, not a verified pass.
  python3 <skill-root>/scripts/skill_atlas.py outcome record --project . \\
    --task-id t --task-type code --skill-id demo --agent Codex --model m1 \\
    --status passed --automated-test passed
Expected: refused, a passed outcome needs an evidence reference.
""")
    scenarios["insufficient-evidence"] = str(insufficient)

    unsupported = target / "unsupported-agent"
    make_repo(unsupported, with_agent=True)
    # The only agent lacks the tools the code task needs.
    (unsupported / ".skill-atlas/model-agent-profiles.json").write_text(json.dumps({
        "schema_version": 1,
        "models": [{"id": "m1", "capabilities": ["code"],
                    "capability_evidence": "fixture", "access_status": "configured"}],
        "agents": [{"id": "a1", "supported_models": ["m1"], "tools": [],
                    "access_status": "configured"}],
    }))
    result = handoff_advisor.advise(type("Options", (), {
        "project": str(unsupported), "task": "task-1",
        "description": "Fix the code", "task_type": "code",
        "required_tool": [], "profiles": None, "outcomes": None,
        "no_outcomes": True, "format": "json",
    })())
    (unsupported / "ADVISE.json").write_text(json.dumps(result, indent=2))
    write_note(unsupported, """
Unsupported agent: no eligible model/agent pair.
  python3 <skill-root>/scripts/skill_atlas.py handoff advise --project . --task task-1 \\
    --description "Fix the code" --task-type code
Expected: no-eligible-candidates, with the missing-tools reason.
ADVISE.json holds the result produced when this fixture was built.
""")
    scenarios["unsupported-agent"] = str(unsupported)

    return {"target": str(target), "scenarios": scenarios}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", default="/tmp/skill-atlas-handoff-fixtures")
    args = parser.parse_args()
    result = build(Path(args.target).expanduser().resolve())
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
