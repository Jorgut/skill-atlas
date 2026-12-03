# Phase 0 Audit: Evidence-Based Handoff v2 and Skill Provenance

- Date: 2026-12-03
- Baseline: `main` = `e508893` (`Merge pull request #49 from Jorgut/feat/notify-ignore`), `0.16.5-beta`
- Method: commands run against the checkout; every status below cites a file and line,
  a test, or an issue/PR. README claims were not treated as evidence.
- Scope: 13 candidate tasks (EBH-01..07, TRUST-001..006) from two external technical
  discussions. This document records requirements; it does not claim that any of them
  is implemented because it appears in this list.

## 1. Baseline verified before the audit

| Fact | Value |
|---|---|
| `main` | `e508893`, `0.16.5-beta` (`skill.json`), clean tree, in sync with `origin/main` |
| Regression suite | `283 tests`, OK (274 on `main` plus 9 artifact-baseline cases) |
| Open issues | #3 (Stage 1 follow-up), #4 (Stage 2 proposal) |
| Open pull requests | [#39](https://github.com/Jorgut/skill-atlas/pull/39) (0.16 roadmap, docs), [#47](https://github.com/Jorgut/skill-atlas/pull/47) (sync mirror remotes) |
| Merged since the roadmap draft | #45 (iteration log), #46 (README hero), #48 (city hero), #49 (`ignore` rules for notifications) |
| Installed copies | `~/.cc-switch/skills/skill-atlas` and `~/.agents/skills/skill-atlas` follow the source checkout |
| Agent CLIs on this machine | `codex` 0.164.0, `opencode` 1.19.5, `claude` 2.1.268, `cursor-agent` 2026.05.24 |

Commands used for the baseline:

```bash
git -C /Users/aj/Jorgut-skills/skill-atlas log --oneline -3 origin/main
python3 -m unittest discover -s tests
gh issue list --state open
gh pr list --state open
```

## 2. What the current code actually does

### 2.1 Checkpoint and handoff record (schema v1)

`scripts/agent_handoff.py:535-558` writes one JSON record per task:

```text
schema_version: 1
task, kind, recorded_at, agent, summary, completed[], remaining[], next_action
git: branch, commit, working_tree_changes, working_tree_digest, content_digest, sync
tests: command, result, evidence
```

- `git.commit` is `git rev-parse HEAD` captured at write time
  (`scripts/agent_handoff.py:79`).
- `working_tree_changes` is a count; `working_tree_digest` hashes the sorted
  porcelain status lines; `content_digest` hashes `git diff --binary HEAD` plus a
  list of `(untracked path, size, mtime_ns)` entries (`scripts/agent_handoff.py:59-82`).
- `tests` has no timestamp, exit code, pass/fail/skip counts, or commit binding.
  Its only provenance is the literal string `agent-reported`
  (`scripts/agent_handoff.py:553-557`).

### 2.2 Resume

`inspect_checkpoint` (`scripts/agent_handoff.py:583-605`) re-reads the record and
compares exactly five fields:

```python
("branch", "commit", "working_tree_changes", "working_tree_digest", "content_digest")
```

Any difference returns `review-required`; otherwise `checkpoint-consistent`. It
does not revalidate test evidence, check that referenced files still exist, or
explain *what* changed beyond the field names.

### 2.3 State location

State is written under `git rev-parse --show-toplevel`:
`root / ".agent-state" / "tasks" / "<task>.json"`
(`scripts/agent_handoff.py:45-48`). Linked worktrees therefore have separate
state directories. Reproduced on this baseline with a disposable repository:

```text
$ checkpoint --project A --task t1 ...
$ resume --project B --task t1        # B is a linked worktree of A
# Agent handoff: no-checkpoint
```

`worktree_paths()` (`scripts/agent_handoff.py:201`) exists, but only
`sync notify` uses it; checkpoint, handoff, and resume never look across
worktrees.

### 2.4 Skill provenance and trust

- `scripts/self_update.py:54-71` computes whole-tree and per-file SHA-256 for a
  Skill Atlas release candidate; `:136-141` verifies a `--checksum` before staging.
  This covers **Skill Atlas's own update path only**.
- `scripts/audit_skills.py:321-357` compares a recorded upstream hash with the
  local one and reports `up-to-date` / `differs` / `no-upstream` /
  `fetch-failed`. That is content-change detection for an installed Skill with a
  recorded upstream URL, not an approval record.
- `scripts/security_review_skills.py` statically scans a directory; there is no
  version-to-version comparison and no stored verdict tied to a digest.
- There is no trust store, no approval state, no manifest, and no signature
  handling. `grep -rn "gpg\|signature\|sigstore"` across `scripts/` and `docs/`
  returns nothing relevant.

## 3. Implementation matrix

Convention: **Status** describes the code, not the plan. `Duplicate` is used only
where a task adds no requirement beyond an existing task; overlap is analysed in
section 4 instead of being hidden in the status column.

| Task | Status | Code evidence | Missing for acceptance |
|---|---|---|---|
| EBH-01 Commit SHA binding | **Partial** | `git.commit` stored (`agent_handoff.py:79`), compared on resume (`:598`) | No explicit snapshot identity tying commit + tree + worktree together; a dirty record carries a SHA that does not describe its content |
| EBH-02 Test evidence binding | **Partial** | `tests.command/result/evidence` (`:553-557`) | No executed-at timestamp, exit code, counts, command hash, or binding to the snapshot it ran against |
| EBH-03 Uncommitted change detection | **Partial** | Porcelain count/digest and `git diff HEAD` patch digest (`:63-82`) | No staged/unstaged/untracked/ignored/generated classification; untracked files are hashed by size and mtime, not content (section 11) |
| EBH-04 Stale evidence detection | **Partial** | Resume returns `review-required` on five Git fields (`:598-600`) | No per-evidence validity; a "tests passed" claim is never invalidated, and there is no expiry or reason code (section 11) |
| EBH-05 Cross-worktree verification | **Missing** | State is per-worktree (`:45-48`); probe returns `no-checkpoint` | No shared location, no transfer step, no worktree identity in the record |
| EBH-06 Worktree fingerprinting | **Partial** | `content_digest` (`:63-82`) | Ignored files excluded, untracked content not hashed, submodule worktrees not covered, no declared coverage or limitation contract (section 11) |
| EBH-07 Evidence diff visualization | **Partial** | `changed_fields` list (`:600`); full checkpoint and current state in JSON | No structured per-field diff with values, no file-level explanation, no human-readable reason; artifact classes cannot be shown either (section 11) |
| TRUST-001 Resource digest pinning | **Partial** | Release-only tree/file SHA-256 and `--checksum` (`self_update.py:54-71,136-141`) | No per-Skill manifest, no URI+digest+version binding, no approval record |
| TRUST-002 Runtime integrity verification | **Missing** (blocked for enforcement) | Skill Atlas does not control host loading; `agents scan` reports file evidence only | A check-only comparison is possible; runtime blocking is not, and must be stated as such |
| TRUST-003 Automatic trust revocation | **Missing** | No trust state exists | Depends on TRUST-001; revocation must be a state change, not a blocking action |
| TRUST-004 Differential security review | **Partial** | `audit_skills.py:321-357` detects content drift; `security_review_skills.py` scans one tree | No approved-vs-current diff, no finding-level delta, no re-approval flow |
| TRUST-005 Publisher identity verification | **Missing** | No signatures, no commit signing, no publisher identity | Research task; must distinguish integrity, identity, and safety |
| TRUST-006 Key rotation and revocation | **Deferred** | Nothing exists | Depends on a signature mechanism; explicitly out of the base phase |

Distribution: 9 Partial, 3 Missing, 1 Deferred (runtime enforcement is the blocked
half of TRUST-002). No item is fully implemented today.

## 4. Duplicate and overlap analysis

No item is a pure duplicate: each of the 13 adds acceptance detail that the
existing plans do not cover. The overlaps are still large enough that creating
13 new issues would fragment the work.

| Candidate | Existing target | Relation | Action |
|---|---|---|---|
| EBH-01, EBH-02, EBH-03, EBH-06 | Roadmap TASK 01 (§1.1, §1.2), PR #39 | Same fields; the 13-item split is finer | Fold into TASK 01 sub-items; do not open new issues |
| EBH-04, EBH-07 | Roadmap TASK 01 (§1.3, §1.4) | Verification states and receiver checks | Fold; add the invalidation matrix from this audit |
| EBH-05 | Roadmap TASK 01 (§1.1 worktree identity, §2.2 probe) | The cross-worktree gap recorded in PR #39 | Fold; it is the first dependency because the state location must be decided |
| EBH-05 acceptance | Issue #3 | Real cross-agent verification on disposable branches | Reuse #3 for the real-tool evidence, do not duplicate |
| TRUST-001, TRUST-004, TRUST-005 | Roadmap TASK 05 (verification records, admission deferred), PR #39 | TASK 05 was scoped to verification records + threat tests | Extend TASK 05; TRUST-005 stays research-only |
| TRUST-002, TRUST-003 | Roadmap TASK 05 + Issue #4 (Stage 2) | Require host control or a trust store that does not exist | Keep as check/state only; enforcement is blocked by the same boundary as #4 |
| TRUST-006 | None | Depends on TRUST-005 | Deferred by definition |

Open PR interaction:

- **#47 (`fix/sync-mirror-remotes`)** touches `agent_handoff.py`, `sync_notify`, and
  the registry loader. **#49** already merged a different loader
  (`load_registry_data` + `ignore`). Both change the same block; one of them must
  be reconciled before any EBH work touches that file.

## 5. Architecture impact and shared primitives

The instruction is to share only when semantics match. Verdicts:

| Primitive | Consumers | Verdict |
|---|---|---|
| Digest / hash | EBH-06, TRUST-001, TRUST-004 | **Share the helper, not the policy.** A 20-line `sha256` helper is fine; a "digest engine" is not. Note `self_update.tree_sha256` hashes a whole directory, while the worktree digest hashes a patch plus untracked metadata: different objects, so do not unify them now |
| Snapshot identity | EBH-01, EBH-03, EBH-06 | **Add one field** `snapshot_id` = hash of the manifest (commit + digests + worktree identity). Do not introduce a new storage layer |
| Evidence manifest | EBH-01, EBH-02, EBH-04, EBH-07, TRUST-004 | **Needed, but as a checkpoint v2 field.** The trust manifest is a different object (Skill resources, not repository state) |
| State comparison | EBH-04, EBH-07, TRUST-003 | **Keep separate.** Repository drift and approval drift have different inputs and different legal transitions |
| Freshness | EBH-04, TRUST-003 | **Keep separate.** One is about Git state changing; the other about a digest or approval being superseded |
| Invalidation | EBH-04, TRUST-003 | **Keep separate**, for the same reason. Sharing a generic invalidation engine would couple two unrelated lifecycles |
| Structured verification result | EBH-07, TRUST-002/003 | **Share the shape**: status, reason codes, evidence references, and an explicit evidence label. Two producers, one vocabulary |
| Audit trail | EBH-04, TRUST-003 | Reuse the append-only checkpoint history for evidence; the trust log needs its own store because it outlives a worktree |

What must not be built:

- a generic "verification framework" spanning repository state and skill trust;
- a trust store inside `.agent-state/` (that directory is per-worktree and
  uncommitted);
- a worktree fingerprint that depends on skill digests or vice versa;
- runtime blocking that Skill Atlas cannot enforce.

## 6. Acceptance scenario mapping

Handoff scenarios (section 7 of the request):

| Scenario | Task | Current behaviour |
|---|---|---|
| Commit changes after tests ran | EBH-02, EBH-04 | Resume reports `review-required`; the test claim is untouched |
| HEAD unchanged, files changed | EBH-03, EBH-04 | `content_digest` differs, so `review-required`; test validity unchanged |
| Index or untracked changes | EBH-03, EBH-06 | Porcelain digest catches status; untracked content is not hashed |
| Rebase invalidates evidence | EBH-01, EBH-04 | Commit comparison catches it; no evidence-level invalidation |
| Same record from another worktree | EBH-05 | `no-checkpoint` (reproduced) |
| Receiver cannot locate state | EBH-05 | `no-checkpoint` with a generic next action, no hint |
| Test fails, times out, or is missing | EBH-02 | `--test-result failed` exists; no exit code, timeout, or duration |
| Nothing changed | — | `checkpoint-consistent` (reproduced) |

Skill trust scenarios:

| Scenario | Task | Current behaviour |
|---|---|---|
| Approved digest unchanged | TRUST-001, TRUST-002 | No approval record exists |
| Approved content changed | TRUST-001, TRUST-003 | `audit_skills` can report `differs`; nothing is revoked |
| New unapproved resource URI | TRUST-001, TRUST-003 | No manifest to compare |
| Manifest or source change | TRUST-004 | No differential review |
| Digest or signature failure | TRUST-005 | No signature handling |
| Re-approval restores trust | TRUST-003 | No trust state |
| Host runtime cannot be controlled | TRUST-002 | Must be reported as check-only; no claim exists today |
| Key rotation or revocation | TRUST-006 | Deferred; no mechanism |

## 7. Staged plan

Phase 1 is split so each PR is reviewable alone. Every PR must keep the 274-test
baseline green and add its own tests.

| Stage | Branch | Scope | Depends on |
|---|---|---|---|
| 1.0 | `chore/registry-loader-reconcile` | Merge the two registry loaders (#47 mirror + #49 ignore) into one function returning projects, ignore rules, and mirrors; keep `load_registry` as a compatibility wrapper | #47 merged or rebased |
| 1.1 | `feat/evidence-snapshot-v2` | EBH-01, EBH-03, EBH-06: checkpoint v2 with `snapshot_id`, commit, branch, worktree identity, index/worktree/untracked digests, declared coverage | 1.0 |
| 1.2 | `feat/test-evidence-binding` | EBH-02, EBH-04: test record with executed_at, exit code, counts, command hash, bound `snapshot_id`; validity rules and reason codes | 1.1 |
| 1.3 | `feat/cross-worktree-evidence` | EBH-05: locate a task across worktrees (shared state under the git common dir or an explicit transfer), verify identity before reuse | 1.1 |
| 1.4 | `feat/evidence-diff` | EBH-07: structured CLI diff with reason codes and Markdown summary | 1.2 |
| 2 | `refactor/verification-result` | Extract the shared result shape and the hash helper **only if** 1.x shows two identical producers | 1.4 |
| 3.1 | `feat/skill-pin-manifest` | TRUST-001: manifest of URI + digest + version for a reviewed Skill; no execution | — |
| 3.2 | `feat/trust-revocation-state` | TRUST-003: state transitions when a digest or manifest changes; report only, no blocking | 3.1 |
| 3.3 | `feat/differential-review` | TRUST-004: approved-vs-current diff and re-approval flow | 3.1 |
| 4.1 | `docs/publisher-identity-research` | TRUST-005: signatures, commit signing, trust frameworks; recommendation only | 3.1 |
| 4.2 | `feat/check-only-integrity` | TRUST-002: compare what the host actually loaded with the approved digest, where the host exposes it; otherwise report "cannot verify" | 3.1 |
| 4.3 | — | TRUST-006: key rotation; deferred until a signature mechanism exists | 4.1 |
| 5 | release | Integration scenarios, docs, `0.17.0-beta`, changelog, external feedback follow-up | all |

Version recommendation: EBH schema v2 is a breaking data change, so the release
that ships 1.1 should be `0.17.0-beta`. The current `0.16.5-beta` label already
lags the merged 0.16.x slices (PR #49 has no version bump); that is a release
hygiene issue to fix in the same release PR, not in a code PR.

## 8. GitHub workflow for this phase

- **No 13 new issues.** The roadmap in PR #39 already owns TASK 01 and TASK 05.
  Phase 1 items are recorded as a checklist on that roadmap or as four PRs, not
  as 13 parallel issues.
- **#3** stays the home for real cross-agent verification evidence (EBH-05
  acceptance and the Codex → OpenCode → Codex run).
- **#4** stays deferred; TRUST-002/003 enforcement needs the same host-control
  boundary that #4 records.
- **#47** must be merged or closed before 1.0, because it and #49 both rewrite the
  registry loader.
- PR #39 and this audit overlap. If #39 merges first, this document supersedes
  its TASK 01/05 detail and should be linked from it; if not, both can merge as
  sequential docs without conflict.

## 9. Risks

| Risk | Consequence | Mitigation |
|---|---|---|
| Schema v2 with no migration | Old checkpoints become unreadable | Dual reader, `schema_version` dispatch, a real v1 fixture kept in tests |
| State under the git common dir | Changes where existing state lives | Read both locations, write to one, document the transition |
| Fingerprint over-claim | "Verified" implies more than it proves | Declare coverage and exclusions in the record and in `--format json` |
| Runtime trust over-claim | Users assume Skill Atlas blocks a bad Skill | Only claim check-and-report; state the host boundary in every output |
| Concurrent edits on `agent_handoff.py` | Merge conflicts between #47 and Phase 1 | Land 1.0 first; one owner per file at a time |
| Scope creep into Stage 2 | Automatic dispatch sneaks in through "trust enforcement" | Keep revocation as state; no execution authority in this phase |

## 10. External feedback sources (recorded, not verified as endorsement)

- Reddit r/AI_Agents, user `Independent-Sir3234`: resource digest pinning,
  runtime verification, trust revocation, publisher signatures.
- Reddit r/codex, user `Massive_Ad7887` (Omnitrix developer,
  https://github.com/MdHashim1011/omnitrix): binding test results to Git state,
  working-tree changes, stale test evidence.

These are requirement sources. This audit does not claim a partnership, and the
Omnitrix repository was not treated as an implementation reference for any code
in this repository. No claim here depends on either thread being correct.


## 11. Build artifacts and generated files (feedback 002)

Source: the Omnitrix developer's public reply of 2026-12-03 (r/codex), which
reports commit binding, branch comparison, tracked-file change detection, and
stale-evidence hints, and asks how build artifacts are classified. This section
folds the follow-up into EBH-03, EBH-04, EBH-06, and EBH-07. No new Epic and no
new task are created.

### 11.1 What v1 actually does

Every row was produced with the current code; the cases are committed as
`tests/test_artifact_evidence_baseline.py` (9 tests, all green).

| Probe | Observed result |
|---|---|
| Ignored `build/out.bin` changed after a checkpoint | `checkpoint-consistent`, `changed_fields: []` |
| Ignored files in the dirty count | not counted (`working_tree_changes: 0`) |
| New untracked `dist.bin` | `review-required`, `content_digest` changed |
| Tracked source file changed | `review-required`; count, status digest, content digest changed |
| Staged-only change | `review-required`, `working_tree_digest` changed |
| Untracked file rewritten with the same size and restored mtime | `checkpoint-consistent` (content is never read) |
| Test result recorded, then source changed | resume says `review-required`, but `tests.result` is still `passed` with `evidence: agent-reported` |
| File-level negation inside an ignored directory | stays invisible: Git cannot re-include inside `build/` when the directory itself is ignored |

### 11.2 Classification matrix for v1

| Class | Detected | Content hashed | Can invalidate evidence |
|---|---|---|---|
| Tracked | yes, `git status` | yes, patch digest | yes |
| Staged | yes, index flag | yes (`diff HEAD` covers the index) | yes |
| Unstaged | yes | yes | yes |
| Untracked | yes, as `??` | **no**, only size and mtime | yes, any new file counts |
| Ignored | **no** | no | **no** |
| Generated | no such concept | no | no |

The practical consequence is a double edge: ordinary build output never causes
a false alarm, because it is invisible; but the same invisibility means a
generated file that a test depends on cannot be detected either.

### 11.3 The nine research items

| Item | Status | Finding |
|---|---|---|
| 1. Distinguish tracked / staged / unstaged / untracked / ignored / generated | Missing | Only the first four exist, and only implicitly through porcelain lines; ignored and generated are absent |
| 2. Current handling of build artifacts | Partial (by omission) | Ignored artifacts are excluded from the fingerprint entirely; untracked ones are recorded by size and mtime; tracked artifacts count as normal files |
| 3. Default exclusion by Git ignore rules and project overrides | Partial | Exclusion follows `.gitignore` through `git status`; Atlas adds no policy and no override. Directory-level ignores cannot be negated per file (Git semantics, tested) |
| 4. Uncommitted source files vs test evidence validity | Missing | No link exists; evidence survives a source change (tested) |
| 5. Avoid unnecessary invalidation from ordinary artifacts | Partial | Achieved by invisibility, not by classification |
| 6. Detect generated or ignored files that affect test results | Missing | Ignored files are not read at all |
| 7. Declare fingerprint coverage, exclusions, limits | Missing | The record has no coverage field; only a note about stale tracking refs |
| 8. Compare workspace before and after a test run | Missing | The checkpoint never observes a test run, so inputs and outputs cannot be separated |
| 9. Reproducible cases | Implemented | `tests/test_artifact_evidence_baseline.py`, 9 characterization tests |

### 11.4 Planned v2 behaviour (EBH-03/04/06/07)

- `changes` block with `tracked_staged[]`, `tracked_unstaged[]`, `untracked[]`
  (content SHA-256), `ignored` (count and pattern sample), and
  `generated_suspects[]`.
- Default policy: ignored and generated-suspect paths are reported but do **not**
  invalidate evidence. Ordinary `build/`, `dist/`, `node_modules/`, `target/`,
  `__pycache__/`, `*.pyc`, `.next/` output stops being either invisible or noisy.
- Opt-in inclusion: project-level rules (for example `include_ignored:
  ["build/schema.json"]`) hash declared generated inputs, because some generated
  files are test inputs. A file included this way can invalidate evidence.
- `coverage` block: included and excluded classes, the ignore source, submodule
  policy, size limits, and the statement that content hashing is per-file SHA-256.
- `snapshot_id` binds the classes; test evidence references the id, so a claim is
  valid only for the snapshot it ran against.
- Test-run bracketing: `pre-test` and `post-test` snapshots (or a dedicated
  `evidence snapshot` command) classify files changed during the run as outputs
  and files changed before it as inputs. This is the only reliable way to
  separate test inputs from test-generated output without executing tests.

Open decisions: whether generated-suspect detection starts from a built-in
pattern list or from ignore metadata alone; whether hashing ignored files is
opt-in only; and which command owns the pre/post bracket.

## Appendix A: How Skill Atlas handles build artifacts in its checkpoints

Short answer for the Omnitrix developer. Every statement below is verifiable
with `tests/test_artifact_evidence_baseline.py` on `main` @ `e508893`.

Skill Atlas v0.16.5 does not classify build artifacts. A checkpoint records the
branch, HEAD commit, a count of dirty entries, a digest of the porcelain status
lines, and a content digest built from `git diff --binary HEAD` plus untracked
entries described by size and mtime.

Verified consequences:

- **Ignored artifacts are invisible.** Changing a file excluded by `.gitignore`
  produces no drift and never invalidates evidence. This avoids noise, but it
  also means a generated file that a test depends on cannot be detected.
- **Untracked artifacts are visible but not hashed.** A same-size content change
  with a preserved mtime is missed.
- **Tracked and staged changes are detected** through the status and patch
  digests.
- **Test evidence is not linked to the workspace.** A checkpoint stores the
  command, the result, and the literal label `agent-reported`. When the
  workspace later changes, `resume` reports `review-required` for the Git drift,
  but the stored test result remains `passed`; no invalidation exists.

Planned for checkpoint schema v2: classify tracked, staged, unstaged, untracked,
ignored, and generated-suspect paths; hash untracked content; declare fingerprint
coverage and exclusions; exempt generated outputs from invalidation by default;
allow project-level include rules for generated test inputs; and bind test
evidence to a snapshot id. None of that is implemented today.
