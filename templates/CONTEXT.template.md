# <Project name> — Current State and Handoff

Template only. Replace placeholders with verified project facts. Reuse an existing project-state file if one already serves this purpose. Review real content before sharing; local updates are not automatically synchronized across tools or machines.

## Current objective

- Outcome: <current task or milestone>.
- Done when: <observable acceptance criteria>.
- Phase: <planning / implementation / verification / release / other>.

## Confirmed facts, assumptions, and constraints

- Verified facts: <fact and source>.
- Unverified assumptions: <assumption and how to check it>.
- Constraints: <scope, permissions, dependencies, or preservation requirements>.

## Decisions

| Date | Decision and rationale | Evidence/source |
| --- | --- | --- |
| <YYYY-MM-DD> | <confirmed decision; distinguish proposals> | <relative path or approved reference> |

## Latest progress

Newest meaningful entries first. Keep history useful and concise; do not delete unique records based on age alone.

- <YYYY-MM-DD, timezone>: <completed work; evidence; unresolved items>.

## Active collaboration

Use when agents overlap; omit for a single-agent task. Verify assignments remain current before editing.

| Agent | Task / checkout / branch | File scope | Status / last confirmed |
| --- | --- | --- | --- |
| <agent> | <task ID and verified checkout> | <agreed files> | <state and timestamp> |

## Verification

| Check | Result | Evidence and source |
| --- | --- | --- |
| <command or manual check> | <passed / failed / not run> | <who ran it, when, and result location> |

Distinguish agent-reported tests from independently executed checks. For integrations, track configured / loaded / handoff-verified separately. For releases, distinguish PR / merged / deployed / live-verified when applicable.

## Open issues and next action

- Blockers and decisions needed: <specific unresolved issue>.
- Next safe action: <one concrete step and prerequisite>.
- Recovery pointers: <relevant commit, PR, checkpoint, or local backup; mark absent evidence explicitly>.

## Author provenance

When an agent fills or updates this file, put a provenance header at the top, before this title, or immediately after any front matter the tool requires. Replace the placeholders with the agent that wrote the update, an ISO 8601 timestamp with a timezone, the task id, and the project name:

```text
<!-- skill-atlas:provenance
agent: <agent name>
written_at: <YYYY-MM-DDTHH:MM:SS+00:00>
task: <task id>
project: <project name>
-->
```

A new standalone note may instead use the filename `<Agent>_<YYYY-MM-DD>_<name>.md`. That form records the agent and the date only. Do not delete a previous agent's header to claim the file; add an entry here or start a new file. Checkpoint JSON and message envelopes already store the author, time, and task; do not invent a second copy of those records.
