# Skill and model outcomes

`outcome` records what a specific skill and model actually produced on a specific
task, with references to evidence. It answers questions about past work without
turning self-reported claims into a success rate.

## What it is and is not

It **is**:

- a local record per `(task, skill, agent, model, commit)`, stored in
  `.agent-state/outcomes.json` inside the project;
- idempotent: submitting the same combination again updates the record instead of
  creating a duplicate;
- evidence-linked: a `passed` outcome requires a passing automated test **and** at
  least one evidence reference;
- filterable by task type, skill, model, agent, result and time range;
- readable by `handoff advise` as observed quality, under the same 5-trial /
  90-day gate and never as a replacement for cost or safety evidence.

It **is not**:

- a benchmark: it records what happened here, not what a model can do in general;
- a success-rate dashboard: the summary reports counts per task type and never
  blends different task types into one number;
- a reader of logs, sessions or credentials: it stores only what you pass;
- an executor: `record` never runs a test.

## Commands

```bash
# Record a passing outcome; a second identical record updates the first.
python3 <skill-root>/scripts/skill_atlas.py outcome record --project . \
  --task-id issue-28 --task-type code --skill-id pdf --skill-version 1.4.0 \
  --agent Codex --model gpt-6.1-sol --automated-test passed \
  --human-review passed --status passed \
  --evidence-ref "tests/test_pdf.py:12" --confidence medium

# Query.
python3 <skill-root>/scripts/skill_atlas.py outcome list --project . --result passed
python3 <skill-root>/scripts/skill_atlas.py outcome list --project . --model gpt-6.1-sol
python3 <skill-root>/scripts/skill_atlas.py outcome show --project . --id oc_…
python3 <skill-root>/scripts/skill_atlas.py outcome summary --project .
python3 <skill-root>/scripts/skill_atlas.py outcome summary --project . --task-type code
```

All commands accept `--format markdown|json`.

## Record fields

| Field | Notes |
|---|---|
| `outcome_id` | Stable hash of task, skill, agent, model and commit |
| `task_id`, `task_type` | `code`, `visual-understanding`, `image-generation`, `writing`, `research`, `3d`, `other` |
| `skill_id`, `skill_version`, `skill_source` | Version and source are optional; unknown stays unknown |
| `agent`, `model_id`, `model_version` | A missing model version sets `model_version_known: false` |
| `git_commit` | Optional; must be 7–64 lowercase hex |
| `executed_at` | ISO 8601 with timezone; defaults to the record time |
| `automated_test_result` | `passed`, `failed`, `not-run`, `unknown` |
| `human_review_result` | `passed`, `failed`, `not-reviewed`, `unknown` |
| `outcome_status` | `passed`, `failed`, `partial`, `inconclusive`, `not-evaluated` |
| `evidence_refs` | Up to 20 short references; no content is copied |
| `evidence_confidence` | `none`, `low`, `medium`, `high` |

`automated_test_result` and `human_review_result` stay separate from
`outcome_status`, because a passing test is not the same claim as a successful
task.

## Refusal rules

- `passed` requires `--automated-test passed` and at least one `--evidence-ref`.
  Without both, the command refuses instead of storing a verified-looking pass.
- `failed` requires a failed test or a failed review; a bare `failed` status with
  no failure signal is refused.
- Unknown enum values, a commit that is not hex, a timezone-less timestamp, or
  more than 20 evidence refs are refused before anything is written.

`partial`, `inconclusive` and `not-evaluated` are always accepted. Failures and
unknowns are kept, not filtered out.

## Summary

`outcome summary` groups by `(task_type, skill_id, model_id)` and reports, per
group:

- `samples`, `first_executed_at`, `last_executed_at`;
- `status_counts`, `automated_test_counts`, `human_review_counts`;
- `evidence_backed` and `unknown_model_versions`.

It deliberately does not print a single success rate. A group with two samples is
not evidence of a model's ability, and mixing task types would hide that.

## Storage and privacy

- File: `<project>/.agent-state/outcomes.json`, same local state tree as
  checkpoints; not committed by Skill Atlas and not synced.
- The file contains only the fields above. Evidence references are pointers, not
  content.
- Nothing reads sessions, logs, credentials or private files.
- Deleting the file removes local outcomes; nothing else depends on it.
