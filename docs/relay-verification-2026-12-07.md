# Real cross-agent relay verification (2026-12-07)

Evidence for the handoff part of [Issue #3](https://github.com/Jorgut/skill-atlas/issues/3):
a real Codex → OpenCode → Codex relay on a disposable repository.

- Skill Atlas: `0.21.0-beta`, `main` = `d18741a`
- Codex CLI `0.164.0`, model `gpt-6.1-sol` (ChatGPT login)
- OpenCode `1.19.5`, model `opencode/deepseek-v4.1-flash-free`
- Repository: a fresh `/private/tmp` git repository, two commits, no remote
- No credentials, session content or private project files were recorded

## Setup

A small Python project with a deliberately failing test:

```text
textutil.py          # empty module
test_textutil.py     # three slugify tests, failing on import
git commit           # "test: failing slugify tests"
```

Prompts asked each agent to implement its part, run `python3 -m unittest -q`,
and then run the exact Skill Atlas commands. The prompts also asked the agents
not to modify the tests and not to commit (see finding 4).

## What happened

### 1. Codex: implement, record a handoff

- Implemented `slugify`, three tests pass (`OK`).
- `git commit` failed inside the Codex sandbox (`.git/index.lock` denied), so the
  handoff was recorded with a **dirty** working tree: 1 unstaged file.
- `handoff --agent Codex --test-result passed --test-exit-code 0`
  → `# Agent handoff: recorded`, snapshot `66e838277c4f`,
  `test evidence: valid`, warning for the uncommitted change.
- `resume` → `checkpoint-consistent`, `test evidence: valid`.

This is the dirty-working-tree case from the issue, produced by a real tool
limitation rather than by a simulation.

### 2. OpenCode: resume, continue, hand back

- `resume` → `# Agent handoff: review-required`,
  `test evidence: stale (The workspace changed after the test evidence was bound)
  — untracked +2 ~0`.
- The cause was OpenCode's own state directory: `.omo/run-continuation/*.json`
  appeared before the resume and was counted as untracked. Nothing in the source
  had changed.
- Implemented `truncate`, four tests pass (`OK`).
- `handoff --agent OpenCode` → recorded, snapshot `bd10ed871e6a`,
  `staged 0, unstaged 2, untracked 2`.

### 3. Codex: final verification

- `resume` → `review-required`,
  `test evidence: stale — untracked +1 ~0` (another `.omo` session file).
- `python3 -m unittest -q` → 4 tests, `OK`.
- No files changed and no commit was made.

The chain works: two different agents, real edits, real test runs, and a record
each receiver could open and verify.

## Findings

1. **The relay works end to end.** A receiver finds the record, reads the next
   action, continues the work, and hands back; the original agent can reopen it.
2. **An agent's own state directory causes a false `stale`.** `.omo/` was not
   ignored, so its session files counted as untracked changes. The receiver was
   told the evidence was stale even though the source was untouched. This is the
   kind of noise EBH-04 was meant to avoid, and the current exemption only covers
   paths excluded by `.gitignore`.
3. **Project-level exclusion fixes it.** Adding `.agent-state/` and `.omo/` to
   `.gitignore` and recording a fresh checkpoint (`relay-02`) produced:
   new `.omo` file → `resume` stays `checkpoint-consistent`, `test evidence:
   valid`. The declared coverage does what it says.
4. **Commit drift is detected.** Committing the recorded changes moved
   `commit 001483c → 921f04a`, `working_tree_changes 3 → 0`, and `head_tree`;
   `resume` returned `review-required` and `test evidence: stale`, and
   `evidence diff` named every changed field.
5. **Reported counts are unverified.** The Codex command said
   `--test-passed 1` while three tests ran. Skill Atlas stored the claim as
   `agent-reported` without contradiction, which is correct: it never runs tests.
   A receiver cannot detect a wrong count from the record alone.
6. **Sandbox limits are a real handoff condition.** The blocked `git commit`
   produced a dirty handoff, which is the environment's normal state rather than
   an edge case.

## Not covered

- No remote push, so `sync` warnings were exercised only locally.
- No per-platform loading check; this run verifies the handoff chain, not whether
  each tool loaded its instruction files.
- No quota-exhaustion or interrupted-agent scenario.
- `message`, `handoff advise` and task leases were not part of the chain.
- Issue #3 also asks for milestone checkpoint automation; that remains open.

## Reproduction

```bash
# disposable repository
git init -q -b main && printf 'print(1)\n' > textutil.py
# failing tests, then:
codex exec -m gpt-6.1-sol -s workspace-write "<implement slugify, run tests, handoff>"
opencode run -m opencode/deepseek-v4.1-flash-free "<resume, implement truncate, handoff>"
codex exec -m gpt-6.1-sol -s workspace-write "<resume, run tests, change nothing>"
```

The prompts used the CLI directly:
`python3 scripts/skill_atlas.py handoff --project . --task relay-01 ...` and
`resume --project . --task relay-01`. Both agents executed the commands
themselves.
