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
- an automatic judge of what the receiver understood: the recall probe requires
  an evaluator to mark each critical fact; Skill Atlas only stores the marks.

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

## Recall probe

A checkpoint can carry `critical_facts`: each fact has an id, a kind
(`invariant`, `decision`, `rejected-alternative`, `trap`, `verification`, or
the generic `fact`) and one sentence.

```bash
# Record the facts with the checkpoint/handoff.
python3 <skill-root>/scripts/skill_atlas.py checkpoint --project . --task issue-28 \
  --agent Codex --summary "..." --next-action "..." \
  --critical-fact "decision: keep the cache key unchanged" \
  --critical-fact "invariant: output is sorted"

# List them for the probe.
python3 <skill-root>/scripts/skill_atlas.py context probe --project . --task issue-28

# Record an evaluator's marking after the receiver restates each fact.
python3 <skill-root>/scripts/skill_atlas.py context probe --project . --task issue-28 \
  --agent OpenCode --result cf_abc123=correct --result cf_def456=partial
```

`context probe` without `--agent` is read-only and lists the facts with an
instruction to have the receiver restate them **before reading code**. With
`--agent` and one or more `--result ID=correct|partial|missing` it stores a probe
record in `.agent-state/context/<task>.json`: `recall = (correct + 0.5 * partial)
/ total`, an unanswered fact counts as missing, and the result includes the
missing facts. `context report` shows the latest `probe_recall`.

The marking is an evaluator's judgement, not an automatic comprehension score;
Skill Atlas reads no session and does not compare the receiver's text. A probe
with no record or no facts returns `no-checkpoint` or `no-critical-facts`.

The probe is implemented as described above; the only limit is that the
marking depends on an evaluator and the attempt is not enforced.
