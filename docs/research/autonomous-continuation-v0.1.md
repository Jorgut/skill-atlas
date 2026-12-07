# Autonomous Execution & Continuation V0.1

Status: experimental, opt-in, advisory only. Research branch; not a released feature.

## Decision (ADR)
Reuse existing checkpoint/handoff (scripts/agent_handoff.py), task leases (scripts/task_lease.py), and Closeout evidence policy. Do not introduce a second durable project-state database. Start with a pure decision function over an explicit, bounded snapshot supplied by a trusted adapter. It never launches an agent, edits a project, changes permission, installs hooks, or executes commands. A snapshot is not proof of authority or evidence: a future adapter must bind it to the user's approved goal, current checkpoint/lease and independently observed test results. Do not use agent prose as authorization. Do not enable a blocking hook before its native contract and cancellation behavior are tested.

## Repository observations (2026-12-07)
Skill Atlas main contains schema-v2 Git-aware checkpoints, advisory leases, evidence tests, global/project rules, and integrated Closeout. Code Oracle main contains a traceable engineering protocol. Evolith main documents Stop-hook learning; actual loaded hook unverified. Contextis main contains strategic compaction, retrieval and evaluation skills; actual loaded hooks unverified. Closeout main distinguishes pending evidence from verified evidence. Atlas Engine returned empty repository. No claims of actual user-machine configuration. Existing Skill Atlas PRs #68 and #62 are unrelated to this branch and must be preserved.

## Host capability research
- Codex: [Goals](https://developers.openai.com/cookbook/examples/codex/using_goals_in_codex) documents goal lifecycle and stop conditions; prefer native goals when verified. [Hooks](https://developers.openai.com/codex/hooks) documents lifecycle controls. Test native Goal first, then optional Stop integration, never both as competing continuation loops.
- Claude Code: [Hooks reference](https://code.claude.com/docs/en/hooks) documents Stop event and decision control. Verify interrupt, re-entry and other installed hooks.
- OpenCode: [API](https://opencode.ai/docs/build/api) documents session events; idle is not necessarily completion or authorization to resume. Observe first, no autonomous dispatch until verified.
- Cursor: [long-running agents](https://cursor.com/blog/long-running-agents) describes native long-running execution. No claim of equivalent local hook support.
- WorkBuddy and other hosts: unknown until documented and tested. Advisory-only fallback.
All hosts: documentation verified, no native runtime tests performed here.

## Snapshot contract
An explicit opt-in active goal, task IDs, dependencies, task status (pending, running, claimed, verified, blocked), externally verified evidence IDs for verified tasks, iteration counters, human-intervention and cancellation flags. Snapshots are fixture data in V0.1; a trusted adapter must independently validate ownership, freshness, authorization and evidence. No secrets, session transcripts or private project data. Only the caller may update counters or persisted state; this evaluator is stateless. Never infer permission from status. Any malformed snapshot is a stop/review decision. Stop if cancelled, paused, budget exhausted, authority absent, human intervention required, or progress limit reached. Do not continue another agent's running task. A claimed task is not complete. A blocked task does not prevent work on an independent ready task. A verified task with no evidence is invalid. Completion means all in-scope tasks verified with evidence and valid dependency graph; this is not a release approval.

## Experiment protocol
Run identical disposable repositories and fixed task fixtures in four conditions: ordinary prompt, explicit completion contract, native Goal where available, and trusted opt-in controller where available. Randomize order, record host/version/model, budget, permissions, test fixture and independent oracle. At least 10 runs per condition and host for exploratory comparisons; larger samples needed for narrow rate claims. Include multi-step repair, blocked dependency with independent work, stale evidence, user cancel, permission denial, budget exhaustion, compaction, conflicting lease, malformed state and repeated no-progress stops. Track required manual continuation messages, premature termination (incomplete authorized ready work without legitimate stop), verified completion, invalid completion claims, cost, time and unauthorized actions. Separate legitimate pauses and blocks. Report raw denominators and uncertainty; do not count fixture tests as native-host results.

## Acceptance gates
1. Deterministic offline evaluator and regression tests; no dispatch.
2. Connect to existing checkpoint/evidence and lease adapter without new competing state; verify stale state and concurrent task safety.
3. Native host tests for opt-in and stop/cancel precedence. Test fail-safe behavior; no installation without explicit approval.
4. Run controlled experiments; compare measured intervention rates, quality and cost against baseline.
5. Independent review, then consider release. No main merge, global configuration or deployment in this research scope.

Current scope: gate 1 prototype only; gates 2–5 pending. Existing CI suite is required but passing CI is not proof of native behavior.

## V0.2-A: local evidence preflight

The advisory preflight now calls the existing checkpoint inspector and lease status reader. It never writes a lease, modifies checkpoint state, grants dispatch authority or treats a matching agent name as authentication. It rejects stale/missing checkpoints, mismatched receiver worktrees, unbound evidence and non-passing test records as review findings. Even a snapshot-bound passing record remains agent-reported and requires independent verification. A candidate action of complete is not a completion attestation. The adapter always returns dispatch_authorized=false. A trusted goal/authorization store, independent evidence ingestion, atomic lease acquisition and host-native cancellation/stop controls are still absent.

Run the advisory CLI against an explicit experimental snapshot:

```sh
python3 scripts/continuation_preflight.py --project . --agent Codex --snapshot /path/to/snapshot.json
````

No installation or hook registration is performed. The adapter tests use mocked checkpoint/lease calls; the existing full regression suite separately exercises the underlying local APIs. Two additional integration tests use disposable Git repositories to exercise real leases and checkpoint freshness; check CI for the latest commit before claiming they passed. These are not native Agent-host tests. Never interpret candidate-only as permission to dispatch. These changes advance gate 2 but do not satisfy it.
