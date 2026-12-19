# Agent compatibility matrix

What Skill Atlas can say about each tool, and what it cannot. Every level below
is a separate claim; a tool that reaches one level does not automatically reach
the next.

## Levels

| Level | Meaning | Evidence required |
|---|---|---|
| `candidate` | A plausible config path is known | A documented convention only; never a support claim |
| `detected` | The tool or its root exists on this machine | Filesystem metadata |
| `configured` | A documented instruction entry exists | The entry file, from `agents scan` |
| `loaded` | A running session actually read its instruction entry | A runtime observation, not a file |
| `handoff-verified` | A real handoff through Skill Atlas completed end to end | Record written, receiver resumed, state verified |

`agents scan` reports file evidence only and stops at `configured`. A
`configured` result means the file is there, not that the tool read it.

## Matrix on this machine, 2026-12-07

Versions and scan output were taken from the local checkout. "Loading" is only
filled in where a session was actually observed.

| Tool | Scan | Loading | Handoff | Notes |
|---|---|---|---|---|
| Codex CLI `0.164.0` | `configured` | **verified for `AGENTS.md`** (3 runs) | **verified** | Real relay: implemented, tested and recorded a handoff; probe 3/3 |
| OpenCode `1.19.5` | `configured` | **verified for `AGENTS.md`** (3 runs) | **verified** | Real relay: resumed, continued and handed back; probe 3/3 across 2026-12-07 and 2026-12-19 |
| DeepSeek Harness | `configured` | observed in one session | not run | This audit session loaded the skill through the harness catalog |
| Claude Code `2.1.268` | `detected` | not measured (no active subscription; OAuth cannot refresh) | not run | Installed, but no documented entry found by the scan |
| WorkBuddy | `configured` | not measured | not run | Adapter paths documented; loading unverified |
| Kimi Code CLI | `not-detected` | not measured | not run | Not installed on this machine |

A `not-detected` result is machine-local. It says nothing about the tool on
another machine.

The loading results come from
[the instruction loading probe](load-probe-2026-12-07.md). Codex passed three
consistent runs on 2026-12-08 and OpenCode on 2026-12-07/2026-12-19. Claude Code
still has no loading result because there is no active subscription and its OAuth
session cannot be refreshed.

## What "handoff-verified" means here

Both verified rows come from
[the relay verification](relay-verification-2026-12-07.md): two different agents
edited a disposable repository, ran tests, wrote records with Skill Atlas, and
each receiver opened the record and continued. That verifies the **handoff
protocol** with those tools.

It does **not** verify that the tools loaded this repository's `SKILL.md`
instructions on their own. Neither run depended on the skill being installed in
the agent's skill root; the agents called the CLI directly.

## How to verify a level

```bash
# File evidence: candidate/detected/configured per tool.
python3 scripts/skill_atlas.py agents scan --format json

# Loading: build the probe and run one tool in a fresh session.
python3 examples/load-probe/build_probe.py --target /tmp/sa-load-probe
# Record the token and any tool calls; a file existing is not loading evidence.
# See docs/load-probe-2026-12-07.md for the tokens and classification.

# Handoff: use a disposable repository and a real receiver.
python3 examples/handoff-fixture/build_fixtures.py --target /tmp/sa-fixtures
```

The fixture builder creates the scenarios used in the onboarding guide, including
a clean handoff, a dirty one, a failed test, an unsupported agent, and a refused
"passed" claim with no evidence.

## Non-claims

- The matrix is not a support guarantee, and it is not a ranking.
- A tool can be `configured` and still ignore the entry at runtime.
- A verified handoff does not mean every later handoff with that tool will work.
- No row implies that Skill Atlas blocks, starts or controls the tool.
