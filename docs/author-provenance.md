<!-- skill-atlas:provenance
agent: Grok
written_at: 2026-12-10T06:40:00+00:00
task: author-provenance
project: skill-atlas
-->

# Author provenance

Author provenance (作者标记) records which agent wrote a file, when, and for which
task and project. It lets a person see who produced a handoff or note, trace a
mistake to its source, and notice when one agent would overwrite another's
work. The mark is a claim the file carries. It is not a signature, not a trust
decision, and not proof that the named agent ran tests or loaded the file.
The comment at the top of this file is that mark for the document itself.

Skill Atlas already stored this for checkpoints (`agent`, `recorded_at`,
`task`, `project`) and for messages (`from`, `created_at`, `task`, plus
acknowledgements). This convention makes the same facts readable on Markdown
notes and gives `provenance check` one way to recognize all of them.

## Header

Put this block first in a Markdown or text file, before the title. If the file
already starts with front matter, put the block immediately after that front
matter. A mention of the marker later in a document is an example, not a mark.

```text
<!-- skill-atlas:provenance
agent: Codex
written_at: 2026-12-10T06:40:00+00:00
task: issue-28
project: skill-atlas
-->
```

| Field | Required | Meaning |
| --- | --- | --- |
| `agent` | yes | Who wrote the file. 1–64 characters: letters, digits, spaces, `.`, `_`, `:`, `-`. Same shape as `message --from`. `Claude Code` is valid. |
| `written_at` | yes | When it was written. Preferred form is ISO 8601 with a timezone. `YYYY-MM-DD` is accepted. `recorded_at` is an alias. |
| `task` | yes | Task id, 1–80 letters, digits, `.`, `_`, or `-`. Same shape as a checkpoint task id. `task_id` is an alias. |
| `project` | yes | Project name or path, 1–1024 characters, no control characters. A name such as `skill-atlas` is preferred for new notes. Checkpoints keep the absolute project path they already store. |

The same fields may live in YAML front matter under `skill-atlas-provenance`:

```yaml
---
skill-atlas-provenance:
  agent: Claude Code
  written_at: 2026-12-10T06:40:00+00:00
  task: issue-28
  project: skill-atlas
---
```

`checkpoint` and `handoff` write the HTML comment at the top of `HANDOFF.md`
and `WEB_AGENT_PROMPT.md`, and they store a `provenance` object on the
checkpoint JSON next to the existing fields. Older handoffs that only have the
bullet list (`agent`, `recorded_at`, `project`, and the task in the title)
still count. Resume behavior is unchanged.

## Filename

A short note can carry a lighter mark in its name:

```text
<Agent>_<YYYY-MM-DD>_<name>.md
```

Examples: `Codex_2026-12-10_handoff.md`, `Claude_2026-12-10_协作规则.md`,
`Claude-Code_2026-12-10_creator-notes.md`.

The agent token is letters, digits, and hyphens, and it must start with a
letter. Spaces become hyphens, so `Claude Code` is `Claude-Code`. The date
must be a real calendar date. Extensions: `.md`, `.markdown`, `.txt`, `.json`,
`.jsonl`.

This form records the agent and the date only. It does not record the task or
the project. `provenance check` accepts it and labels the coverage
`lightweight`. If the filename and a header disagree on the agent or the
calendar date, the file is a conflict and is not treated as clean.

`Claude_协作规则.md` without a date is not this form. Use the dated name or a
header.

## Records that already qualify

These existing files are recognized. They are reported when a required fact is
absent, and they are never rewritten:

| File | Where the author and time come from |
| --- | --- |
| `.agent-state/tasks/<task>.json` and its history | `agent` or `provenance.agent`, `recorded_at` or `written_at`, `task`, `project` |
| `.agent-state/messages/<task>/envelopes/*.json` | `from`, `created_at`, `task`. The project is the repository being scanned. |
| Message status, receipts, approvals | `updated_by` / `approver` / `agent` and `updated_at` / `approved_at` / `at`. The task is the directory name. |
| `.agent-state/context/<task>.json` | Each `usage` entry's `agent` and `recorded_at`, with the file's task. |
| `.agent-state/outcomes.json` | Each outcome's `agent`, `task_id`, and `created_at` or `executed_at`. |
| `.skill-atlas/leases/<task>.json` | `agent`, `acquired_at`, `task`. |

Message idempotency indexes under `requests/` point at an envelope and are not
checked. `PROJECT_TREE.txt`, `CHANGES.diff`, and `.lock` files are not checked.
A JSON value that has an agent, a time, and a task but no `project` field takes
the scanned repository's directory name. A new Markdown header must name the
project itself; the checker does not invent one for Markdown.

## Check

```bash
python3 <skill-root>/scripts/skill_atlas.py provenance check --project .
python3 <skill-root>/scripts/skill_atlas.py provenance check --project . --path notes
python3 <skill-root>/scripts/skill_atlas.py provenance check --project . --format json
```

Default scope, when the path exists:

- `.agent-state/`
- `.handoff/`
- `.skill-atlas/`
- `HANDOFF.md` at the project root

Repeated `--path` adds a file or directory. The path must stay inside the
project Git root. Symlinks are refused, not followed. The check reads `.md`,
`.markdown`, `.txt`, `.json`, and `.jsonl` only. JSON larger than 256 KiB is
skipped. The walk stops at 5000 files.

The command exits 0 whether or not files are missing. A missing project, a path
outside the root, a symlink, or a stamp that was not confirmed exits 2.
Nothing is written unless both `--apply` and `--confirm` are present.

Example:

```text
# Author provenance

- status: review
- project: /path/to/project
- checked: 4
- ok: 2
- missing: 1
- partial: 1
- invalid: 0
- conflict: 0
- skipped: 0

## Missing

- .agent-state/notes/draft.md — no provenance header or filename prefix

## Partial

- .agent-state/notes/partial.md — header — agent Codex — 2026-12-10 — provenance header is missing task, project

## OK

- .agent-state/notes/Claude_2026-12-10_协作规则.md — filename, lightweight — agent Claude — 2026-12-10 — agent and date only
- .agent-state/tasks/issue-28.json — record, full — agent Codex — 2026-12-10T06:40:00+00:00 — task issue-28 — project skill-atlas

- note: Provenance records who a file claims wrote it. It is not a signature and does not prove the named agent wrote the file.
- note: The filename form records the agent and the date only; the header also records the task and the project.
- note: Existing JSON records are recognized from their own fields and are never rewritten.
- note: A header is written only when both --apply and --confirm are set, and only into Markdown or text files that have no provenance.
```

`status` is `clean` when nothing is missing, partial, invalid, or in conflict.
JSON returns `schema_version`, `status`, `project`, `project_name`, `scope`,
`checked`, `counts`, `files`, `stamped`, `stamp_preview`, `apply`, and `notes`.
Each file entry has `path`, `status`, `form` (`header`, `front-matter`,
`filename`, `record`, or `legacy-handoff`), `coverage` (`full`, `lightweight`,
or `per-entry`), the recognized fields, and `reason`.

## Stamp

Preview the header without writing:

```bash
python3 <skill-root>/scripts/skill_atlas.py provenance check --project . \
  --agent Codex --task issue-28 --provenance-project skill-atlas
```

Write it only into Markdown and text files that have no provenance at all:

```bash
python3 <skill-root>/scripts/skill_atlas.py provenance check --project . \
  --agent Codex --task issue-28 --provenance-project skill-atlas \
  --written-at 2026-12-10T06:40:00+00:00 \
  --apply --confirm
```

`--written-at` defaults to the current UTC time. `--provenance-project`
defaults to the repository directory name. Partial, invalid, and conflicting
files are left untouched so a broken header is not papered over. JSON is never
rewritten. A second run does not add a second header.

`--apply` without `--confirm` writes nothing and exits 2.

## What this does not do

- It does not scan the whole working tree. Source files outside the default
  scope are ignored unless you pass `--path`.
- It does not prove authorship, review a diff, or block an overwrite. It only
  reports the mark, or its absence.
- It does not change checkpoint schema acceptance. Schema 1 and 2 resume as
  before. The `provenance` object is an extra field readers may ignore.
- It does not delete files, rename files into the prefix form, or edit another
  agent's header.
