# Component CLI Reference

The unified command tree is documented in [SKILL.md](../SKILL.md). Use these lower-level helpers for automation, custom output formats, or debugging. They preserve the same permission and review requirements.

## First-run tour

`start` prints the explicit first-run tour: a title, the invoked copy's version,
a summary, five safe quickstart commands, links to the workflow guides, the
safety rules, and a suggested order. It is a static, one-shot command; it does
not scan the machine, open a network connection, or change anything.

```bash
python3 <skill-root>/scripts/skill_atlas.py start
python3 <skill-root>/scripts/skill_atlas.py start --format json
```

JSON returns `{version, title, summary, quickstart, workflows, safety,
next_steps}`, where `quickstart` is `[{command, purpose}]` and `workflows` is
`[{name, doc}]` with absolute GitHub documentation URLs. The version comes from
the invoked copy's `skill.json`. See [First-Run Tour](start.md) for the full
walkthrough and limitations.

For executed public discovery use the unified CLI, not the offline component helpers:

```bash
python3 <skill-root>/scripts/skill_atlas.py discover similar pdf --search-mode web --format json
python3 <skill-root>/scripts/skill_atlas.py recommend tool blender --search-mode hybrid
python3 <skill-root>/scripts/skill_atlas.py market refresh --category pdf --search-mode web
```

See [external search](external-search.md) for provider/authentication options,
status contracts, bounded requests, and the review boundary. Existing
`--mode quick|balanced|benchmark` remains research depth; `--search-mode`
controls local/network scope. Lower-level discovery/recommendation helpers
below remain offline unless their existing command explicitly checks upstream.

Markdown summary:

```bash
python3 <skill-root>/scripts/audit_skills.py --format markdown
```

Machine-readable JSON:

```bash
python3 <skill-root>/scripts/audit_skills.py --format json
```

Recommend skills for a product:

```bash
python3 <skill-root>/scripts/recommend_skills.py --request "A concise task or product description" --format markdown
python3 <skill-root>/scripts/recommend_skills.py --request "A concise task or product description" --format json
python3 <skill-root>/scripts/recommend_skills.py --request "A concise task or product description" --root /custom/skills
```

`--product` remains a compatibility alias for older callers.

Full TSV inventory:

```bash
python3 <skill-root>/scripts/audit_skills.py --format tsv
```

Check recorded upstream URLs. This requires network permission in sandboxed environments:

```bash
python3 <skill-root>/scripts/audit_skills.py --check-upstream --format markdown
```

Scan a custom root:

```bash
python3 <skill-root>/scripts/audit_skills.py --root /path/to/search --format markdown
```

Generate external discovery briefs:

```bash
python3 <skill-root>/scripts/discovery_brief.py --format markdown
python3 <skill-root>/scripts/discovery_brief.py --focus ux --limit 20
python3 <skill-root>/scripts/discovery_brief.py --format json
```

Generate full external discovery batches:

```bash
python3 <skill-root>/scripts/make_discovery_batches.py --format markdown --batch-size 25
python3 <skill-root>/scripts/make_discovery_batches.py --format json --batch-size 25
```

Run static security review:

```bash
python3 <skill-root>/scripts/security_review_skills.py --path /path/to/skill --format markdown
python3 <skill-root>/scripts/security_review_skills.py --path /path/to/skill --format json
python3 <skill-root>/scripts/security_review_skills.py --path /path/to/skill --strict --format markdown
```

Review default local user skill roots:

```bash
python3 <skill-root>/scripts/security_review_skills.py --format markdown
```

Run the self-check over every local skill directory (source assessment, tree
digest including `node_modules`, findings, permission sheet, name collisions):

```bash
python3 <skill-root>/scripts/skill_atlas.py security audit --format json
python3 <skill-root>/scripts/skill_atlas.py security audit --format markdown
python3 <skill-root>/scripts/skill_atlas.py security audit --root ~/skills --strict
python3 <skill-root>/scripts/skill_atlas.py security audit --record-sources
```

Each entry includes `source` (`types`, `hosts`, `owners`, `first_seen`,
`repo_age_days`, `author_skills_seen`, `flags`) and `permissions` (`hosts`,
`paths`, `read_paths`, `write_paths`, `commands`, `install_commands`,
`credential_rules`). Both are local static heuristics; install counts and
rankings are never used. `--record-sources` writes first-seen data to
`~/.local/share/skill-atlas/source-registry.json` (or `--registry PATH`); the
command is otherwise read-only and never executes a skill or uses the network.

Each entry also has `origin` (`codex-system`, `vendor-import`, `plugin-cache`, `loadable`, `other`); the summary has `origin_counts`, `root_classes` and `maintenance_classes`. It is a directory-class hint, not proof of who installed a skill.

Each entry now also has `unsafe_rules` (rule counts that actually made the verdict `unsafe`); the exported top-50 findings are sorted unsafe-first, and `summary.unique_digest_verdicts` counts distinct content digests rather than directory records. See [the first-pass triage](security-triage-2026-12-22.md).

Change detection uses a local snapshot (`~/.local/share/skill-atlas/last-audit.json`,
override with `--snapshot PATH`):

```bash
python3 <skill-root>/scripts/skill_atlas.py security audit --record-sources   # also saves the baseline snapshot
python3 <skill-root>/scripts/skill_atlas.py security audit --changes --format json
```

`--changes` prints only `new`, `changed`, `removed` directories since the last
saved snapshot (`status: no-baseline` until one exists). `--save-snapshot` saves
without the source registry update. It does not auto-run: the host has to load
the skill for any of this to happen.

The scanner includes `node_modules` in the pin digest and review traversal. For
vendored files it reports only a same-file encoded/compressed + execution chain
(`hidden-payload-chain`) and a single `bundled-dependencies` finding.

## Plain-language card for non-technical users

```bash
python3 <skill-root>/scripts/skill_atlas.py security explain \
  --path /path/to/skill --lang zh --format json
```

`security explain` runs the same static review for one directory and turns it
into a short everyday-language card: a `decision` (`do-not-install`,
`ask-someone` or `no-obvious-problem`), plain `what_it_may_do` bullets, next
steps, and a not-proof limit. `--details` adds raw rule names/line numbers to
the text; the JSON always has `details` for an agent or expert. It does not
create a new verdict or execute the skill. See
[Security explain](security-explain.md).

Compare two local skill versions before applying an update:

```bash
python3 <skill-root>/scripts/skill_atlas.py security diff \
  --old /path/to/installed --new /path/to/candidate --format json
```

`security diff` reports `files` (added/removed/modified, `binary_changed`),
`new_findings` / `resolved_findings`, and `permissions` diffs (`new_hosts`,
`new_write_paths`, `new_read_paths`, `new_commands`, `new_install_commands`,
`new_credential_rules`). Its `verdict` is `blocked` for a new unsafe finding,
`review-required` for new findings, permission expansion or binary changes,
otherwise `clean`. It never applies anything: `confirmation_required` is always
true and `applied` false.  Show the diff and get explicit human confirmation
before replacing any installed skill.

## Sandbox trial (pilot)

```bash
python3 <skill-root>/scripts/skill_atlas.py security sandbox plan \
  --path /path/to/candidate --command "python3 /candidate/probe.py" --format json
python3 <skill-root>/scripts/skill_atlas.py security sandbox run \
  --path /path/to/candidate --command "python3 /candidate/probe.py" \
  --confirm --by "Your Name" --state-dir ~/.local/share/skill-atlas/sandbox-trials
```

`plan` prints the isolation flags and the exact Docker command without running
anything. `run` requires `--confirm` and `--by`; it re-hashes the candidate,
runs one **operator-supplied** command in a `--network none`, read-only-root
container with a read-only `/candidate` mount, tmpfs `/work`/`/tmp`, uid
65534, all capabilities dropped, no-new-privileges, and CPU/memory/PID limits.
It records stdout/stderr (capped, hashed) and the exit code to a local JSON
record. It is a first pilot, not a VM and not proof of safety. Optional
`--trace` adds a `strace` summary (execve/connect and unlink/rename) and needs
an image with `strace`; there is no packet capture. See
[Sandbox trial](sandbox-trial.md).

## Remote reference pins

```bash
python3 <skill-root>/scripts/skill_atlas.py security references pin \
  --path /path/to/skill --url https://example.com/instructions.md
python3 <skill-root>/scripts/skill_atlas.py security references verify --path /path/to/skill
python3 <skill-root>/scripts/skill_atlas.py security references list
```

`security references` is an opt-in network check for URLs a skill tells you to
fetch. `pin` hashes the HTTPS response (SHA-256 + size, body discarded) and
associates it with the skill path; `verify` re-fetches and reports `unchanged`,
`changed`, `blocked`, `unreachable` or `check-incomplete`. It only checks named
URLs, not every URL in the skill. Public HTTPS is required by default; private
DNS answers need the explicit `--allow-private` flag (also on `verify`), and
redirects are checked at every hop. A matching digest is not proof of safety.
See [Remote reference pins](security-references.md).

## Permission declaration

```bash
python3 <skill-root>/scripts/skill_atlas.py security permissions --path /path/to/skill --format json
```

`security permissions` prints the static permission sheet (hosts, read/write
paths, commands, install commands, credential rules) and, when the skill has an
optional `permissions.json` (`schema_version: 1`; keys `network`, `read`,
`write`, `exec`, `install`), compares declared vs statically observed values
as `undeclared_*` / `unused_*`. `security audit` adds
`permission_declaration` and summary counts. Network declarations accept exact
hosts or `*.example.org`. The comparison is a text heuristic; declarations are
not enforced and a no-declaration result is not a red flag. See
[Permission fence](permission-fence.md).

## Reputation sharing

```bash
python3 <skill-root>/scripts/skill_atlas.py security reputation export --output share.json
python3 <skill-root>/scripts/skill_atlas.py security reputation import --file share.json
python3 <skill-root>/scripts/skill_atlas.py security reputation status
```

A share file is anonymous: per content digest it has `source_types`,
`repo_age_days`, `first_seen` (date), `hash_stability` and the static `verdict`;
no names, paths or hosts. `--report report.json` exports from an existing audit
report. Import merges into `~/.local/share/skill-atlas/reputation.json`
(`--state` overrides), counts `sightings` and keeps the earliest `first_seen`.
`security audit` adds `reputation` per entry and summary counts. Imports are
unverified claims; there is no upload and no ranking. See
[Anonymous reputation sharing](reputation-sharing.md). See also the
[Docker sandbox trial pilot](sandbox-trial.md).

## Quarantine

Stage a candidate skill in a local quarantine directory and move it into a
destination skill root only after explicit confirmation:

```bash
python3 <skill-root>/scripts/skill_atlas.py quarantine add --source /path/to/candidate
python3 <skill-root>/scripts/skill_atlas.py quarantine list
python3 <skill-root>/scripts/skill_atlas.py quarantine show --name NAME
python3 <skill-root>/scripts/skill_atlas.py quarantine approve --name NAME \
  --dest ~/.agents/skills --by "Your Name" --confirm
python3 <skill-root>/scripts/skill_atlas.py quarantine reject --name NAME --reason "..."
```

`add` copies the candidate into `~/.local/share/skill-atlas/quarantine/<name>/`
(override with `--root`), stores its tree digest and runs the static review. It
does not download anything and does not touch a skill root. `approve` re-checks
the digest and refuses changed content, an `unsafe` verdict, a missing
`--confirm` or `--by`, and an existing destination; `review-needed` needs
`--accept-review`. `reject` removes the pending copy. The manifest is
`quarantine.json` inside the quarantine root.


## IOC feed

```bash
python3 <skill-root>/scripts/skill_atlas.py security ioc import --file /path/to/ioc.csv
python3 <skill-root>/scripts/skill_atlas.py security ioc import --file ioc.json --replace
python3 <skill-root>/scripts/skill_atlas.py security ioc list
python3 <skill-root>/scripts/skill_atlas.py security audit --format json --ioc-state PATH
```

Indicator types: `sha256` (file hash), `domain` (exact or `*.example`),
`filename` (basename), `skill_name`, `url`. CSV needs `type,value` columns (or
type-named columns); JSON accepts an `indicators` list or a type-to-list object.
The default state is `~/.local/share/skill-atlas/ioc-feed.json`. `security audit`
adds `ioc.status` / `ioc.matches` to each entry and `summary.ioc`; it performs no
network request and uploads nothing. A hit is a review prompt, not proof.
## Local project root audit

The unified CLI includes a read-only `projects audit` command for duplicated
project copies and divergent project documents:

```bash
python3 <skill-root>/scripts/skill_atlas.py projects audit \
  --project . --project /path/to/other-copy
python3 <skill-root>/scripts/skill_atlas.py projects audit \
  --root ~/Projects --depth 2 --format json
```

`--root` searches descendants only; the root itself is not reported (use
`--project` for it). `--depth` limits discovery: direct children are depth 1,
and the default is 2. The audit groups copies as confirmed (normalized git
remote, compared case-insensitively) or probable (case-folded directory name),
hashes the listed agent-facing project documents up to 256 KiB without printing
their contents, and flags divergent documents and nested project roots. It never
runs git (`.git/config` and `.git/HEAD` are parsed by hand), writes nothing, and
makes no network calls. Recommendations are plans requiring user confirmation.
See [Project Root and Duplicate Documentation Audit](project-root-audit.md) for
identity rules, the hash cap, output contract, and limitations.

## Local agent environment scan

The unified CLI includes a read-only `agents scan` command that reports which
cataloged coding-agent tools leave local evidence, their rule and skill roots,
shared physical skill roots, and local Skill Atlas copy versions:

```bash
python3 <skill-root>/scripts/skill_atlas.py agents scan
python3 <skill-root>/scripts/skill_atlas.py agents scan --project . --format json
python3 <skill-root>/scripts/skill_atlas.py agents scan --home /path/to/home

# Suggest an available agent from a user-maintained routing profile.
python3 <skill-root>/scripts/skill_atlas.py agents route --capability code

# Add any tool to the scan through a custom catalog.
python3 <skill-root>/scripts/skill_atlas.py agents scan --agents-file ./agents.json
```

It reads filesystem metadata and local `skill.json` manifests only: it never
executes a tool, opens no network connection, reads no credentials or session
data, and writes nothing. Levels are file-evidence levels only (`not-detected`,
`detected`, `configured`) and never prove runtime loading. Candidate paths and
home overrides remain unverified hints. See
[Local Agent Environment Scan](agent-environments.md) for the tool catalog, JSON
contract, limitations, and verification guidance.

## Local disk usage audit

The unified CLI includes a read-only `disk scan` command for agent homes,
caches, sessions, plugins, project media, build artifacts, and Git objects:

```bash
python3 <skill-root>/scripts/skill_atlas.py disk scan
python3 <skill-root>/scripts/skill_atlas.py disk scan \
  --root ~/Documents/ChatGPT --root ~/Documents/Codex --min-file-mb 100
python3 <skill-root>/scripts/skill_atlas.py disk scan --project . --format json
```

Flags: `--home PATH` (known-root base, default user home), repeated
`--root PATH`, `--project PATH`, `--top N` (default 15, bounded to 0–100),
`--min-file-mb N` (default 200; files whose allocated size is at or above),
`--max-entries N` (default 400000, per-root safety limit), `--apply` (move step;
requires `--to-trash` and `--confirm`), `--to-trash`, `--confirm`, repeated
`--risk low|medium` (cleanup risks; default `low`), `--trash-dir PATH` (default
`~/.Trash`; must exist), and `--format markdown|json`. Sizes are reported as
allocated bytes (`st_blocks × 512`, the real disk usage) with apparent bytes
(`st_size`) in parentheses when they differ; the largest-files threshold,
ordering, and risk totals use allocated bytes. The scan reads metadata only,
never follows symlinks while walking, and by default never deletes, moves,
compresses, or archives anything. With `--apply --to-trash --confirm` it moves
selected low/medium risk direct-child candidates into the trash directory
(unique names, never `rm -rf`, high-risk entries and symlinks never moved) and
space is freed only after the Trash is emptied. Categories, risk levels, and
suggested actions are name-based heuristics and plans, not cleanup. See
[Disk Usage Audit](disk-scan.md) for known roots, categories, the JSON contract,
the `apply` result, and limitations.

## Handoff context budget

`context` measures the record artifact and declares what a receiver consumed; it
never reads agent sessions. See [Handoff context budget](handoff-context.md).

```bash
python3 <skill-root>/scripts/skill_atlas.py context budget --project . --task issue-28
python3 <skill-root>/scripts/skill_atlas.py context record --project . --task issue-28 \
  --agent OpenCode --source handoff --bytes 1500 --evidence locally-observed
python3 <skill-root>/scripts/skill_atlas.py context report --project . --task issue-28
```

`budget` reports artifact bytes, an explicit `bytes/4` token estimate, history
size, pointer count, referenced bytes and full rescan bytes. `record` stores a
declared usage entry (`handoff`, `pointer-target`, `source-rescan`, `tool-output`)
with an evidence label. `report` adds the rescan ratio, compensation reads and an
evidence mix. Token counts are estimates, never provider measurements.

`checkpoint` and `handoff` accept repeated `--critical-fact "kind: text"` (kinds
`invariant`, `decision`, `rejected-alternative`, `trap`, `verification`).
`context probe` lists them; with `--agent` and repeated
`--result ID=correct|partial|missing` it records an evaluator's marking, with
`recall = (correct + 0.5 * partial) / total` and unanswered facts counted as
missing. `context report` shows the latest `probe_recall`. The marking is a
judgement, not an automatic comprehension score.

## Skill and model outcomes

`outcome` records what a skill and model produced on a task, with evidence
references. See [Skill and model outcomes](outcomes.md) for the fields and rules.

```bash
python3 <skill-root>/scripts/skill_atlas.py outcome record --project . \
  --task-id issue-28 --task-type code --skill-id pdf --agent Codex \
  --model gpt-6.1-sol --automated-test passed --status passed --evidence-ref "tests/x.py:1"
python3 <skill-root>/scripts/skill_atlas.py outcome list --project . --result passed
python3 <skill-root>/scripts/skill_atlas.py outcome summary --project .
```

A `passed` outcome requires a passing automated test and at least one evidence
reference; the store is `.agent-state/outcomes.json`. Duplicate submissions update
the same `outcome_id`. The summary reports counts per task type, skill and model
and never blends task types into a single success rate. Nothing is executed and no
log or session is read.

## Skill trust pins

`trust` records and re-checks a reviewed skill directory by digest. See
[Skill trust pins](trust-pins.md) for the manifest format and limits.

```bash
python3 <skill-root>/scripts/skill_atlas.py trust pin --path ~/.agents/skills/pdf
python3 <skill-root>/scripts/skill_atlas.py trust list
python3 <skill-root>/scripts/skill_atlas.py trust verify --id pdf
python3 <skill-root>/scripts/skill_atlas.py trust verify --path ~/.agents/skills/pdf
```

`pin` writes `{id, path, uri, version, pinned_at, algorithm, digest, file_count,
bytes, excludes, files}` to `trust-pins.json` under `--state-dir` (default
`~/.local/share/skill-atlas`). `verify` returns `intact`, `changed` or
`missing-path`, with added/removed/modified counts and up to 20 paths per class.
`pin` also stores a static review summary (verdict and finding keys only, never
source text), and `verify` reports new, resolved and unchanged findings, so a
change can be reviewed as a delta rather than from scratch. `trust revoke --id`
marks a pin revoked; `trust approve --id` re-reads the directory and restores
approval. `verify` derives an `approval` view (`trusted`, `review-required` or
`revoked`) without writing state. `trust admit --id --by [--scope install|enable|use]`
records a person's admission of an approved, unchanged digest; `trust withdraw`
withdraws it. `verify` derives an `admission` view (`admitted`, `stale`,
`blocked`, `withdrawn` or `not-admitted`). Admission never installs or executes.
`trust pin`/`approve --commit [--tag]` record optional Git provenance; `verify`
adds a `provenance` block with the local HEAD comparison and Git's offline
`%G?` signature status (`verified`, `unsigned`, `signed-unknown-key`,
`cannot-verify`, ...), using your local Git trust configuration. It never
fetches, never writes key material, never executes the skill and makes no
network call. A signature is signer identity, not proof of safety; see
[Publisher identity and runtime trust](trust-research.md) for the boundary.

## Checkpoints, handoff, and Git sync status

`checkpoint` and `handoff` save task evidence locally under `.agent-state/`; `--export HANDOFF.md` additionally writes a credential-free Markdown handoff for any agent or person. `--web-export DIR` writes a manual bundle for web-only agents (HANDOFF.md, WEB_AGENT_PROMPT.md, PROJECT_TREE.txt, and optional CHANGES.diff with --include-diff). `resume` reads the local state back
without changing anything. Since `0.11.0-beta` their JSON results include a read-only
`git.sync` block and a top-level `warnings` array so unpushed work is visible in the handoff
evidence:

```bash
python3 <skill-root>/scripts/skill_atlas.py sync status --project .
python3 <skill-root>/scripts/skill_atlas.py sync status --project . --format json
```

`sync status` reports:

- `branch`, `upstream`, `has_upstream`, `ahead`, `behind`, `dirty`, `detached`, `last_commit`, `commit`;
- `warnings` for no upstream, unpushed commits (`ahead`), a remote-tracking branch ahead
  (`behind`), uncommitted changes (`dirty`), and detached HEAD;
- `tracking_refs_may_be_stale` and a note that no fetch or network call was made;
- `mirror` when `--mirror-remote NAME` is given: `state` (`in-sync`, `mirror-behind`,
  `mirror-ahead`, `diverged`, `missing`, `not-mirrored`, `not-configured`), the
  `using` remote, `local_only_commits`, `mirror_only_commits`, and
  `based_on_last_fetch`. The flag may be repeated; the first mirror that has the
  branch wins. A branch in sync with a mirror produces no `no upstream` warning.

Markdown prints `# Git sync status`, the branch, upstream (or `none`), ahead/behind/dirty counts,
each warning, and the read-only note. JSON returns
`{status: "ok", project, git: {...}, warnings, notes}`; the `git` object also carries
`commit` (the current HEAD) for callers that deduplicate state.

Since checkpoint schema version 2, the record also carries a `snapshot` block:

- `snapshot_id` — content address over commit, tree, index patch, worktree patch and untracked content;
- `changes` — `tracked_staged`, `tracked_unstaged`, `untracked` (path, bytes, SHA-256), and `counts`;
- `digests` — `index`, `worktree`, `untracked`, `status`;
- `worktree`, `git_common_dir`, `linked_worktree`;
- `coverage` — included and excluded classes (ignored files, submodule contents, `.agent-state`,
  oversized untracked files, timestamps), the untracked hash limit, and any path that was not hashed.

### `evidence diff`

`evidence diff` turns the resume comparison into a standalone, structured report:

```bash
python3 <skill-root>/scripts/skill_atlas.py evidence diff --project . --task issue-28
python3 <skill-root>/scripts/skill_atlas.py evidence diff --project . --task issue-28 --format json
```

JSON returns `{status, task, state_file, resolved_from, schema_version, record,
current, same_snapshot, fields, classes, test_evidence, summary, notes}`:

- `fields` — recorded and current values for branch, commit, change count, status
  digest, content digest, and (schema 2) head tree and snapshot id, each with a
  `changed` flag;
- `classes` — added, removed and modified paths per tracked-staged,
  tracked-unstaged and untracked class, with counts;
- `test_evidence` — `valid`, `stale`, `unbound` or `not-run`, with a reason and the
  changed classes when stale;
- `summary` — short human-readable lines; `same_snapshot` is `null` for schema 1.

A missing record returns `status: no-checkpoint` with `searched_worktrees`. The
command never writes; use `resume` when the receiver also needs the checkpoint
body and warnings.

### Cross-worktree resume

`resume` checks the current worktree first, then every linked worktree of the
same repository. A record found elsewhere is verified against its **origin**
worktree and reported with `resolved_from`; the receiver block carries the
current branch, commit, snapshot id and a relation (`identical`, `same-commit`,
`same-branch-different-commit`, `different-branch`). With no record, the result
lists `searched_worktrees`. Other repositories are never scanned, and a local
record always wins.

`resume` accepts schema 1 and 2. For schema 2 it recomputes the snapshot, compares ids, reports
per-class added/removed/modified paths in `snapshot_diff`, and appends `snapshot` to `changed_fields`
when the id differs. Schema 1 records keep the previous five-field comparison and never produce a
`snapshot` block. A `snapshot_id` is not a Git tree hash: it covers the working tree, not only the
committed tree.

### Test evidence

`checkpoint` and `handoff` accept optional test details: `--test-exit-code`,
`--test-passed`, `--test-failed`, `--test-skipped`, `--test-duration`, and
`--test-executed-at` (ISO 8601 with a timezone; omitted values default to the
checkpoint time and are labelled `checkpoint-time`). The stored `tests` block
keeps `command`, `result` and the literal `agent-reported` label, and adds
`snapshot_id`, `status`, `executed_at`, `executed_at_source`, `exit_code`,
`counts` and `duration_seconds`. Skill Atlas never runs tests itself.

`resume` reports `test_evidence`:

- `valid` — the bound snapshot equals the current snapshot;
- `stale` — the workspace changed after the record; the report lists the changed
  classes, and ignored build output does not trigger it;
- `unbound` — an older record without a snapshot id;
- `not-run` — no test result was recorded.

Contradictory input is refused: a passed result with a non-zero exit code, a
passed result that reports failed tests, test details without a result, or an
`--test-executed-at` value without a timezone.

`checkpoint`/`handoff` results carry `checkpoint.git.sync` with the same fields plus the top-level
`warnings`; `resume` returns `current_git.sync` and current warnings. The saved checkpoint under
`.agent-state/tasks/<task>.json` embeds `git.sync` in its `git` object. No command fetches, pushes,
commits, rebases, switches branches, opens a network connection, or starts an agent. Because no fetch
is performed, `ahead`/`behind` reflect local tracking refs and may be stale.

### `sync summary`

`sync summary` prints a compact, read-only end-of-block/handoff summary for one
project: branch, dirty/ahead/behind/upstream state, `commit_suggested`,
`checkpoint_suggested`, and next actions. It never commits, pushes, or fetches.

```bash
python3 <skill-root>/scripts/skill_atlas.py sync summary --project .
python3 <skill-root>/scripts/skill_atlas.py sync summary --project . --dirty-min-files 20
python3 <skill-root>/scripts/skill_atlas.py sync summary --project . --format json
```

Flags: `--project PATH` (default `.`); `--dirty-min-files N` (default 20; values
below 1 are raised to 1); repeated `--mirror-remote NAME`; `--format
markdown|json`. A branch that matches a configured mirror is not reported as
no-upstream, and the result gains a `mirror` block. `commit_suggested` is true
when `dirty >= dirty_min_files`; `checkpoint_suggested` is true for any dirty,
ahead, behind, detached, mirror-mismatch, or unmatched no-upstream state. JSON returns `{status, project,
summary, branch, upstream, has_upstream, ahead, behind, dirty, detached,
last_commit, commit, dirty_threshold, commit_suggested, checkpoint_suggested,
actions, notes}`. The dirty count is Git status entries (untracked included,
`.agent-state/` excluded). See [Project Sync Summary](sync-summary.md) for the
threshold guidance and limitations.

### `sync notify`

`sync notify` is the opt-in batch notifier for one or more repositories and their
worktrees. It is silent when clean, deduplicates identical state, and never
pushes, commits, or merges.

```bash
python3 <skill-root>/scripts/skill_atlas.py sync notify --project .
python3 <skill-root>/scripts/skill_atlas.py sync notify \
  --registry ~/.config/skill-atlas/projects.json --channel stderr
python3 <skill-root>/scripts/skill_atlas.py sync notify \
  --project ~/repos/one --project ~/repos/two --channel json
python3 <skill-root>/scripts/skill_atlas.py sync notify --test-notification
```

Flags: repeated `--project PATH`; `--registry PATH` (JSON list or an object with a
`projects` list and an optional `mirror_remotes` list); repeated `--mirror-remote
NAME` (overrides the registry list); `--channel macos|stderr|json` (default `macos`); `--min-interval
MINUTES` (default 60); `--state PATH` (default
`~/.cache/skill-atlas/sync-notify.json`); `--fetch` (off by default; only updates
remote-tracking refs); `--fetch-timeout SECONDS` (default 10); `--include-dirty`
(off by default); `--dirty-min-files N` (default 1; with `--include-dirty`, only
include dirty warnings at or above this file count); `--idle-minutes MINUTES`
(default 0 = off; suppress while the worktree had file/commit activity within the
window); `--force-after-minutes
MINUTES` (default 0 = off; send a digest of the same state after it persists this
long while active; respects `--min-interval`); `--sound NAME` (macOS
notification sound, default `Glass`; empty string disables); `--log PATH` (append
a JSON-lines delivery log; default `~/.cache/skill-atlas/sync-notify.log`);
`--test-notification` (send one test notification and exit, no repositories
checked). Actionable conditions are no upstream, unpushed commits, behind
remote, and detached HEAD; dirty state is actionable only with
`--include-dirty`. At least one target is required unless
`--test-notification` is used.

`--channel json` returns `{status, channel, checked, notified, suppressed,
skipped, fetch_errors, state_file, log_file, idle_minutes, force_after_minutes,
dirty_min_files, fetch, notes}`.
`status` is `notified` when at least one worktree was newly actionable, otherwise
`clean` (including when all actionable states were suppressed); a
`--test-notification` run returns `status: "test-notification"` with empty lists,
`state_file`, `log_file`, `fetch: false`, and no `checked`/`idle_minutes`/
`force_after_minutes`. Each
`notified`/`suppressed` entry has `project`, `path`, `branch`, `has_upstream`,
`ahead`, `behind`, `dirty`, `detached`, `commit`, and `warnings`;
idle-suppressed entries add `reason: "recent activity"`. `skipped` entries add
`reason` and `fetch_errors` entries add `error`. See
[Sync Notifications](sync-notify.md) for idle suppression, sound, the delivery
log, test notification, deduplication, optional fetch, macOS caveats, and wiring
examples.

### `sync setup`

`sync setup` previews or installs a macOS LaunchAgent that periodically runs
`sync notify` for a list of Git repositories. It is preview-first, never pushes,
fetches, commits, or changes a repository, and `--confirm` is required for any
write.

```bash
python3 <skill-root>/scripts/skill_atlas.py sync setup
python3 <skill-root>/scripts/skill_atlas.py sync setup \
  --project ~/repos/one --project ~/repos/two --confirm
python3 <skill-root>/scripts/skill_atlas.py sync setup --confirm --no-test
```

Flags: repeated `--project PATH` (defaults to the Git repository of the current
directory); `--interval MINUTES` (default 15; plist `StartInterval` is at least
60 seconds); `--idle-minutes MINUTES` (default 30); `--min-interval MINUTES`
(default 60); `--force-after-minutes MINUTES` (default 240; digest a long-lived
active state); `--confirm` (write files, install the LaunchAgent, run a test
notification); `--no-test`; `--format markdown|json`.

Without `--confirm` the result is a read-only preview with `status: "preview"`,
`registry`, `plist`, `projects`, `interval_minutes`, `idle_minutes`,
`min_interval`, `force_after_minutes`, `plist_document`, and `notes`. With `--confirm` it writes
`~/.config/skill-atlas/watch.json` (merging project paths and preserving existing
keys) and `~/Library/LaunchAgents/com.skill-atlas.sync-notify.plist`, backs up
existing files as `*.bak-<timestamp>`, bootstraps the LaunchAgent, and optionally
sends a test notification. The installed result adds `backups`,
`launchctl_loaded`, `launchctl_output`, `test_notification`, `test_error`, and
`notes`; `status` is `installed` when `launchctl bootstrap` succeeds, otherwise
`error` (files are still written). Invalid repositories, an invalid existing
registry, or a non-macOS `--confirm` are refused with exit status 2. See
[Sync Notification Setup](sync-setup.md) for files, uninstall, and macOS
notification permissions.

### `sync helper`

`sync helper` installs or removes the optional macOS menu-bar sync helper. It is
preview-first, explicit, macOS-only for install/uninstall, and never pushes,
fetches, commits, or changes a repository. Since `0.16.1-beta` the installed app
reads Git directly with `/usr/bin/git`; it no longer spawns the Python CLI, and
its config has no Python/CLI paths.

```bash
python3 <skill-root>/scripts/skill_atlas.py sync helper install
python3 <skill-root>/scripts/skill_atlas.py sync helper install --confirm
python3 <skill-root>/scripts/skill_atlas.py sync helper status
python3 <skill-root>/scripts/skill_atlas.py sync helper uninstall
python3 <skill-root>/scripts/skill_atlas.py sync helper uninstall --confirm
```

`install` flags: `--confirm` (build with `swiftc`, copy to
`~/Applications/Skill Atlas Notify.app`, write
`~/Library/Application Support/Skill Atlas/helper.json` with registry/interval/
dirty-threshold settings and the login LaunchAgent
`com.skill-atlas.notify-helper.plist`, load it, and open the app);
`--interval SECONDS` (default 900; minimum 60); `--dirty-min-files FILES`
(default 20; show dirty worktrees in the menu at/above this count); `--no-open`
(do not launch after install); `--format markdown|json`. `uninstall` takes `--confirm` and `--format`.
`status` takes `--format`.

Preview output has `status: "preview"`, `app`, `config`, `plist`,
`interval_seconds`, `dirty_min_files`, and `notes`. Installed output adds `launchctl_loaded` and
`launchctl_output`; `status` is `installed` when bootstrap succeeds, otherwise
`error` (files are already written). `status` reports `installed` or
`not-installed` from the app path; uninstall preview returns app/plist/config
paths and confirmed removal returns `removed`. Installation needs Xcode
command-line tools/`swiftc`, creates no backups, and expects the shared
`~/.config/skill-atlas/watch.json` registry (created by `sync setup`); the
runtime app needs `/usr/bin/git` plus file access, not Python. The helper menu
includes **Grant file access…**, and unsigned/background installs may need the
manual System Settings → Privacy & Security → Full Disk Access (or Files and
Folders) route because the macOS prompt may not appear. See
[Menu-Bar Sync Helper](sync-helper.md) for requirements, menu behavior, file
access troubleshooting, uninstall, and limitations.

See [Installation and Development Layout](development-layout.md#push-before-you-hand-off-and-during-long-work)
for recommended cadence, optional shell/scheduler/hook wiring, and the rule to never auto-push.

## Author provenance

`provenance check` reports agent-written files that do not record who wrote them.
It is read-only unless `--apply` and `--confirm` are both set. See
[Author provenance](author-provenance.md) for the header and filename convention.

```bash
python3 <skill-root>/scripts/skill_atlas.py provenance check --project .
python3 <skill-root>/scripts/skill_atlas.py provenance check --project . --path notes --format json
python3 <skill-root>/scripts/skill_atlas.py provenance check --project . \
  --agent Codex --task issue-28 --provenance-project skill-atlas \
  --apply --confirm
```

Default scope is `.agent-state/`, `.handoff/`, `.skill-atlas/`, and `HANDOFF.md`
when those paths exist. Repeated `--path` adds a file or directory inside the
Git root. Symlinks and paths outside the root are refused. JSON records that
already store an agent, a time, and a task are recognized and never rewritten.
`--apply --confirm` inserts a header only into Markdown or text files that have
no provenance. Markdown prints `# Author provenance`, the counts, and one
section per missing, partial, invalid, or conflicting file. JSON returns
`{schema_version, status, project, scope, checked, counts, files, stamped,
stamp_preview, notes}`. `status` is `clean` or `review`. A missing mark does
not change the exit code; a refused path or a stamp without both flags exits 2.

## Local agent messages

The unified CLI includes an optional `message` group for compact cross-agent
handoff notes. All actions accept `--project` and `--task`; Markdown is the
default output and `--format json` returns the full result object.

```bash
python3 <skill-root>/scripts/skill_atlas.py message send --project . --task issue-28 \
  --from Codex --to "Claude Code" --summary "Review the camera diff" \
  --conclusion "Camera works; selection remains" --evidence src/camera.ts \
  --requires-approval --request-id review-28-1

python3 <skill-root>/scripts/skill_atlas.py message inbox --project . --task issue-28 \
  --agent "Claude Code"
python3 <skill-root>/scripts/skill_atlas.py message show --project . --task issue-28 \
  --id <message-id>
python3 <skill-root>/scripts/skill_atlas.py message ack --project . --task issue-28 \
  --id <message-id> --agent "Claude Code" --status taken --note "reviewing"
python3 <skill-root>/scripts/skill_atlas.py message approve --project . --task issue-28 \
  --id <message-id> --by "AJ" --note "review approved"
```

This is local file transport under `.agent-state/messages/<task>/`. It sends
nothing over the network, does not notify or start the recipient, and refuses
to record `completed` for a `--requires-approval` message until a person
approves it. Keep `.agent-state/messages/` uncommitted and never place
secrets in a payload. See [Agent Handoff Messages](agent-messaging.md) for states, data
layout, limits, and a worked example.
