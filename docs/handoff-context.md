# Handoff context budget

`context` measures what a handoff costs and what a receiver says it read, without
reading agent sessions. It answers a narrower question than "how many tokens did
the model use": *did the receiver work from the record and a few pointers, or did
it re-read the project?*

## What it is and is not

It **is**:

- a deterministic measurement of the checkpoint artifact: bytes, estimated
  tokens, history size, pointer count, referenced bytes, and the cost of a full
  working-tree rescan;
- a place to record declared usage per task (source, bytes, tokens, evidence
  label);
- a report that combines both into a rescan ratio and a compensation-read count.

It **is not**:

- a provider measurement: Skill Atlas never reads session files, logs or
  credentials, so it cannot know a model's real token counter;
- a tokenizer: `artifact_tokens_estimate` is `bytes / 4`, an estimate;
- a probe of what the receiver understood: the recall probe described in the
  roadmap needs a critical-facts list that does not exist yet.

## Commands

```bash
# Deterministic budget from the saved record.
python3 <skill-root>/scripts/skill_atlas.py context budget --project . --task issue-28

# Declare what the receiver actually consumed.
python3 <skill-root>/scripts/skill_atlas.py context record --project . --task issue-28 \
  --agent OpenCode --phase pre-verification --source handoff --bytes 1500 \
  --evidence locally-observed

# Combine the two.
python3 <skill-root>/scripts/skill_atlas.py context report --project . --task issue-28
```

All commands accept `--format markdown|json`.

## Budget fields

| Field | Meaning |
|---|---|
| `artifact_bytes` | Size of the checkpoint JSON record |
| `artifact_tokens_estimate` | `artifact_bytes / 4`, explicitly an estimate |
| `history_records`, `history_bytes` | Immutable history files for the task |
| `pointer_count` | Changed paths listed in the record's snapshot |
| `referenced_bytes` | Current size of those pointer targets |
| `full_rescan_bytes` | Tracked working-tree files plus untracked bytes from the record |
| `rescan_ratio_against_pointers` | `referenced_bytes / full_rescan_bytes` |

A small ratio means the record points at a small part of the tree; it does not
mean the receiver read only that part.

## Usage sources and evidence

`--source` must be one of:

- `handoff` — the record itself;
- `pointer-target` — a file the record points at;
- `source-rescan` — re-reading project files beyond the pointers;
- `tool-output` — command output the receiver consumed.

`--evidence` must be `locally-observed` (measured by the caller) or
`agent-reported` (the agent's own claim). The report labels the mix:
`none`, `observed-only`, `mixed` or `agent-reported-only`, and counts unverified
records separately.

## Report metrics

- `recorded_bytes`, `handoff_bytes`, `rescan_bytes`;
- `rescan_ratio` = `rescan_bytes / full_rescan_bytes`;
- `pointer_reads` and `compensation_reads` (pointer-target plus rescan records);
- `unverified_records` and `observed_records`;
- `evidence_status` for the mix.

A `rescan_ratio` near 1 means the receiver mostly re-read the project. A high
`compensation_reads` count with a small handoff suggests the record did not point
at the right files.

## Limits

- Declared usage is self-reported unless the caller measured it; the label is the
  only distinction.
- The budget is computed from the record, not from the live tree, so it describes
  the handoff at record time.
- `bytes/4` is a rough token estimate; it is never presented as a provider count.
- `full_rescan_bytes` counts file bytes, not tool output or conversation history.
- No session file, log, credential or source content is read or stored.

## Future: the recall probe

The remaining half of the roadmap item needs a `critical_facts` list in the
checkpoint. With it, a receiver could restate the objective, decisions and next
action before reading code, and the report could show recall instead of only
cost. That is not implemented; this command deliberately stops at measurement.
