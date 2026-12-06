# Task leases

A task lease is a small, advisory JSON record that says who is working on a
task, on which branch and commit, and until when. It prevents two agents or two
people from unknowingly starting the same task at the same time.

Leases live under:

```text
.skill-atlas/leases/<task>.json
```

They contain no credentials and are safe to commit when a team wants the lease
visible to collaborators. A lease is **not a file lock** and does not prevent
anyone from editing; it is a coordination signal that agents and people check
before starting work.

## Commands

```bash
# Acquire (or renew your own) lease for a task
python3 scripts/skill_atlas.py task lease acquire \
  --project . --task issue-28 --agent Codex --ttl-minutes 120

# Check the current owner and expiry
python3 scripts/skill_atlas.py task lease status \
  --project . --task issue-28

# List all leases
python3 scripts/skill_atlas.py task lease list --project .

# Renew your lease
python3 scripts/skill_atlas.py task lease renew \
  --project . --task issue-28 --agent Codex --ttl-minutes 120

# Release when done or handing off
python3 scripts/skill_atlas.py task lease release \
  --project . --task issue-28 --agent Codex
```

## Rules

- The task ID follows the same safe ID format as checkpoints.
- An active lease owned by another agent is refused; wait for expiry or ask the
  owner to release it.
- The same owner can renew.
- An expired lease can be acquired by someone else.
- Only the recorded owner can release it.
- `--lease-dir` can point at a shared filesystem directory; otherwise the lease
  is relative to the project root.
- TTL is 1 minute to 7 days.

## Multi-person workflow

For a shared repository, commit and push the lease file when the team agrees:

```bash
python3 scripts/skill_atlas.py task lease acquire \
  --project . --task issue-28 --agent Codex --ttl-minutes 120
git add .skill-atlas/leases/issue-28.json
git commit -m "chore: lease issue-28 for Codex"
git push
```

Before starting work, pull and check `status`. When finished, release the lease
and push the removal, then create a `HANDOFF.md` with `checkpoint --export` or
`handoff --export` for the next person.

This is still advisory: Git permissions, branch protection and human review are
the real controls.

## What leases do not do

- They do not lock files or branches.
- They do not detect stale leases from a different machine automatically.
- They do not authenticate an agent.
- They do not replace commits, tests, pull requests or code review.
- They do not store API keys, cookies or account credentials.
