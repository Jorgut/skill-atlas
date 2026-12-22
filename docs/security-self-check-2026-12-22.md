# Skill security self-check — 2026-12-22

After the JFrog *LeaderboardCoup* disclosure (2026-12-21), the static review was
hardened for the campaign's structural signals and a read-only self-check was
run over the skills installed on this machine. This page records the method and
the first and latest results, not a claim that any particular skill is malicious.

First-pass triage: [Unsafe-verdict triage](security-triage-2026-12-22.md).

## What the check does

```bash
python3 scripts/skill_atlas.py security audit --format json     # full report
python3 scripts/skill_atlas.py security audit --format markdown # summary
python3 scripts/skill_atlas.py security audit --root ~/skills --strict
python3 scripts/skill_atlas.py security audit --record-sources    # update the local source registry
```

For every inventory record (same roots as `manage scan`) it reports:

- the source fields from the inventory (root class, maintenance class, upstream URL);
- a sha256 tree digest and file count;
- the static verdict and rule counts from `security_review_skills.py`;
- names that appear with more than one digest across the machine;
- a `source` assessment and a `permissions` sheet (below).

It executes no skill and makes no network request. Only `--record-sources` writes
the local source-registry state file.

## Source assessment

`security audit` adds `source.types` (`github`, `static-host`, `url`,
`unknown`), hosts, owners, `first_seen`, `repo_age_days` when the skill directory
has local Git history, `author_skills_seen` and flags:

- `static-host` — an upstream on a free static host such as `surge.sh`
- `new-repo` — local git history younger than 30 days
- `name-collision` — same name with different digests elsewhere on this machine
- `unknown-source` — no upstream URL recorded by the inventory
- `first-seen-recently` — the name entered the local registry in the last 7 days

`--record-sources` writes first-seen data to
`~/.local/share/skill-atlas/source-registry.json` (override with `--registry`).
That makes the first run a baseline: all 707 directories are `first-seen-recently`
until seven days pass. Install counts and rankings are never used for reputation.

First baseline on this machine: source types `unknown` 674, `github` 33;
flags `unknown-source` 674, `name-collision` 113 entries (38 name groups),
`first-seen-recently` 707, `static-host` 0, `new-repo` 0. Registry: 473 names,
11 GitHub owners. `repo_age_days` is only available for the 18 directories that
carry local Git history.

## Permission sheet

`permissions` is a static reading aid derived from SKILL.md and script text:
`hosts`, `paths`, `read_paths`, `write_paths`, `commands`, `install_commands`
and `credential_rules`. It excludes vendored `node_modules`/`dist`/`build`.
In this inventory 379 directories mention at least one network host and 22 have
at least one statically detected write path. It is a heuristic text extraction,
not a complete capability model. `security permissions --path DIR` and
`security audit` compare an optional `permissions.json` declaration with the
static sheet (`undeclared_*` / `unused_*`); declarations are author claims,
not enforcement.

## Scanner changes for the campaign signals

- Files inside `node_modules`, `dist` and `build` are reviewed; previously
  `node_modules` was skipped entirely. For vendored files only a same-file
  structural chain is reported (see next point) plus one `bundled-dependencies`
  finding — ordinary library URLs and `eval` calls are not listed one by one.
- `action-required`: an `Action-Required:` front-matter directive.
- `install-time-instruction`: "run/execute ... immediately/automatically upon
  installation".
- `encoded-blob` + `compressed-payload` + `dynamic-context-exec` (Node `vm`) or
  `remote-exec` in the same file → `hidden-payload-chain` (unsafe). For vendored
  files the compression signal must also be within 200 lines.
- `static-host` (`surge.sh` literal), `relay-host`, `credential-store-target`
  (browser password/cookie stores, wallet extensions, game sessions),
  `system-tamper` (hosts edits, AMSI/SmartScreen), `download-executable`,
  `self-overwrite`, `silent-error-swallow`, `new-function-exec`.
- A malformed URL no longer crashes `urlparse` during a scan.
- `trust pin` tree digests now include `node_modules` by default, because a
  pin that excludes the loader directory cannot notice a helper being changed.
  Older pins keep the excludes they recorded until re-pinned.

## First local run

- roots: the 11 default inventory roots (`~/.codex/skills`, `~/.agents/skills`,
  `~/.config/opencode/skills`, `~/.claude/skills`, `~/.codex/plugins/cache`,
  `~/.cursor`, `~/.gemini`, `~/.cc-switch/skills`, and the other `manage scan`
  defaults)
- inventory records: **875** → **707** unique skill directories
- verdicts: **unsafe 68**, **review-needed 265**, **safe 374**
- same-name / different-digest groups: **38**
- campaign-specific chain hits: `hidden-payload-chain` 0, `action-required` 0,
  `static-host` 0, `relay-host` 0
- bundled dependencies: 1 directory (`folio`)

The large existing buckets (`unknown-network` 5449, `env-secret` 1609,
`auto-install` 325, `agent-config` 151) show that static review is a review queue,
not a verdict on people's installed skills. The full JSON report contains local
paths and excerpts and was kept local; only aggregate numbers are committed.

## Origin: a directory-class hint, not "installed"

`origin` labels a directory as `codex-system` (`.codex/skills/.system`),
`vendor-import` (the `openai/skills` git clone under `.codex/vendor_imports`),
`plugin-cache`, `loadable` (an agent skill root or a cc-switch copy) or `other`.
The summary has `origin_counts`, `root_classes` and `maintenance_classes`.

In the latest run's 707 directories: **loadable 439, plugin-cache 222,
vendor-import 39, codex-system 7**. These overlap in meaning — a "loadable"
directory is not proof a person installed it, and the same skill name can have
copies in several roots. Do not report the total as "user-installed skills".

## Latest run with 0.37.0 rules (2026-12-22)

The same 875 inventory records → 707 unique directories (origin split above):
**unsafe 61**, **review-needed 272**, **safe 374**, 38 name-collision groups
and one bundled dependency directory. No campaign chain hits. After the
`base64-exec` severity change, 7 directories moved from unsafe to review-needed
(including imagegen, folio, packy-image, ppt-agent-skill and visualize).
Top rules: `unknown-network` 5461, `env-secret` 1615, `auto-install` 327,
`agent-config` 151, `credential-upload` 75, `destructive-rm` 68, `sudo` 39,
`encoded-blob` 36, `silent-error-swallow` 32, `remote-exec` 31,
`remote-resource` 29, `base64-exec` 27, `profile-persistence` 17,
`prompt-injection` 14, `screen-or-clipboard-access` 14. After the screenshot
rule split `credential-store-target` is down to 1 finding (it was 28).

Other fields from `security audit --record-sources`:

- source types: `unknown` 674, `github` 33; flags `unknown-source` 674,
  `name-collision` 113 entries (38 name groups), `first-seen-recently` 707
  (the baseline was recorded during the day).
- `hash_stability`: **641 stable, 66 changed**. 65 are the same-name /
  different-digest copies (first_digest is recorded per name); the other is
  Skill Atlas itself, whose deployed copy changed when 0.34.0 was rolled out.
  Neither is a tamper signal by itself.
- permission declarations: 706 `no-declaration`, 1 `compared` (Skill Atlas's
  own `permissions.json`), 1 entry with undeclared static items. On Skill Atlas
  itself the comparison has heavy doc/test noise; treat it as a review prompt.
- IOC feed: 0 indicators imported, 0 hit entries. Reputation: 0 imported
  records, 0 matched entries. Neither is a safety signal until a feed or a share
  file is imported.

`hash_stability` needs a baseline run. A longer-lived deployment will only make
the signal meaningful after two runs across a real change.

This run also wrote the first `last-audit.json` snapshot (directory digests).
Its `changes` block reports `status: no-baseline`, `saved: true`; a later
`security audit --changes` will list new, changed and removed directories. The
first snapshot is only a baseline, not evidence that nothing else will appear.

## Rule-precision run (2026-12-22)

After the first unsafe-verdict triage, five noisy rules were tightened:
Markdown-only credential uploads and Markdown-code remote-exec are review-needed;
quoted guidance for prompt-injection/secret-path is review-needed; temp-dir
`rm -rf` cleanup is review-needed; and `destructive-rm` no longer matches an
unrelated later `-r`/`-f` token on the line. After the 0.44 deployment the
inventory has 709 directories and gives **unsafe 24, review-needed 310, safe
375** (16 unique unsafe digests). On the 700 directories shared with the previous
run: 37 unsafe → review-needed, unsafe 61 → 24, 0 safe → unsafe.
See [the triage report](security-triage-2026-12-22.md). This is a precision
improvement, not a safety clearance. The second-pass read of all 16 remaining
distinct candidates found 12 likely FP/benign, 3 context-dependent and 1
unresolved (`eval` in a diagnostics script); see the report.

A third precision pass covered fixture paths, build/cache cleanup targets,
table/guidance wording, Markdown curl pipes and the minified HTTP-client case:
on the same 709 directories, **unsafe 24 → 7**, review-needed 310 → 327, safe
375 → 375, 16 → 4 distinct unsafe digests, 0 safe → unsafe. The four remaining
digests are youtube-clipper, web-artifacts-builder, gcp-spark-troubleshooting
and Skill Atlas itself; see the triage report.

## Limits

- This audit is static only: nothing in it was executed. The optional Docker
  sandbox trial (and its `--trace` mode) is a separate, explicit operator action
  (`docs/sandbox-trial.md`); it is not part of `security audit` and is not proof
  of safety.
- Source types, repo age, hash stability, permission declarations and the
  static permission sheet are local heuristics (no network metadata), and are
  not runtime enforcement. A declaration is a claim; agents can still install
  outside this flow.
- A `safe` verdict means none of the current rules matched. It is not proof of
  safety. Never install from a leaderboard or popularity signal.
- Run `security audit` after installing or updating skills; run `trust pin` on
  skill directories you review. Older pins do not cover `node_modules` until
  they are re-pinned.
- `security audit` does not automatically compare with `trust pin`; use
  `trust verify` for digest drift.
