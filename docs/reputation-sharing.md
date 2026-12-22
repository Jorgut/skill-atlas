# Anonymous reputation sharing

A local, voluntary way to share reputation signals without a leaderboard: two
people can exchange a small JSON file. Nothing is uploaded and there is no
central ranking.

## What is shared

A reputation export contains only derived signals per content digest:

- `digest` — the skill tree digest (a pseudonymous content key)
- `file_count`
- `verdict` — the static review verdict
- `source_types` — `github`, `static-host`, `url`, `unknown`
- `repo_age_days` — from local Git history when available
- `first_seen` — a date (YYYY-MM-DD), local source-registry first observation
- `hash_stability` — `stable` (same digest as first recorded), `changed`
  (the name is now another digest), or `null` (not recorded yet)

**Not included:** skill names, paths, hosts, command lines, finding excerpts or
any source content.

## Commands

```bash
python3 <skill-root>/scripts/skill_atlas.py security reputation export --output share.json
python3 <skill-root>/scripts/skill_atlas.py security reputation import --file share.json
python3 <skill-root>/scripts/skill_atlas.py security reputation status
```

`export` runs the audit (or takes an existing report with `--report report.json`).
`import` merges exports into `~/.local/share/skill-atlas/reputation.json`
(`--state` overrides it). The state counts how many imports mentioned a digest
as `sightings` and keeps the earliest `first_seen`. `security audit` adds
`reputation: {status: known|unknown, sightings, ...}` to each entry and summary
counts.

`hash_stability` comes from the source registry: the first digest recorded for a
name and the current digest are compared. This needs `security audit
--record-sources` to have run before.

## Limits

- Imports are **unverified claims**. A file can be fabricated; `sightings` counts
  imports, not independent confirmations.
- No network, no upload, no ranking, no reputation score, no auto-blocking.
- Sharing a digest may let someone identify that content; share only when you
  choose to.
- A `known` digest is not safe; a shared signal is only a hint.
- Source age and hash stability are evidence about history, not identity.
