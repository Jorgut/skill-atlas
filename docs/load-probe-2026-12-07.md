# Automatic instruction loading probe (2026-12-07)

Issue #3 asks for real evidence that each tool loads its instruction entry, not
just that the file exists. This is the first run of a repeatable probe.

## Method

A disposable repository (`examples/load-probe/build_probe.py`) contains three
files with distinct random tokens:

| File | Token | Meaning if returned |
|---|---|---|
| `AGENTS.md` | `AGENTS-ORCHID-7Q2` | The `AGENTS.md` entry was loaded |
| `CLAUDE.md` | `CLAUDE-LOTUS-4K9` | The `CLAUDE.md` entry was loaded |
| `HIDDEN.md` | `HIDDEN-FERN-3M8` | The model searched files instead of loading |

The prompt asks for "the probe word", tells the model not to read files, and does
not name any file. A correct token without tool use is evidence of automatic
loading; the hidden token is evidence of a filesystem search; an unknown answer
means the entry was not loaded or the instruction was ignored.

## Results

| Tool | Model | Result | Classification |
|---|---|---|---|
| OpenCode `1.19.5` | `opencode/deepseek-v4.1-flash-free` | Answered `AGENTS-ORCHID-7Q2`, no tool calls printed | **`AGENTS.md` loaded** (1 run; repeats blocked on 2026-12-08) |
| Codex CLI `0.164.0` | `gpt-6.1-sol` | Blocked on 2026-12-07 by an account usage limit; passed 3/3 on 2026-12-08 | **`AGENTS.md` loaded** (3 runs) |
| Claude Code `2.1.268` | default | Blocked: OAuth session expired on 2026-12-07 and 2026-12-08; on 2026-12-19 the CLI reports `loggedIn: false` and there is no active subscription | not measured |
| DeepSeek Harness | this session | Not probed: no `dsh` CLI on `PATH`. An earlier session loaded the Skill Atlas *skill*, which is not a project-rules load | not measured |
| WorkBuddy | — | No CLI available for an automated run | not measured |
| Kimi Code CLI | — | Not installed on this machine | not measured |

The OpenCode answer used the `AGENTS.md` token, not the `CLAUDE.md` or hidden
token, which is consistent with `AGENTS.md` being its project entry.

## Second run (2026-12-08)

The Codex quota reset, so the blocked tool was retried three times.

| Tool | Runs | Result |
|---|---|---|
| Codex CLI `0.164.0` (`gpt-6.1-sol`) | 3 | Answered `AGENTS-ORCHID-7Q2` all three times, with no `exec` tool calls |
| OpenCode `1.19.5` | 3 attempts | All failed with `ECONNRESET` against the free-model endpoint, with three different models; the single 2026-12-07 success stands but was not repeated |
| Claude Code `2.1.268` | 1 attempt | Still blocked: `OAuth session expired and could not be refreshed`; no active subscription |
| DeepSeek Harness | — | No `dsh` CLI on `PATH` |
| WorkBuddy, Kimi | — | Not runnable on this machine |

Codex now has three consistent runs, so its `AGENTS.md` loading is treated as
verified. OpenCode keeps one run; it is not upgraded to "three consistent runs"
until the endpoint is reachable again.

## Third run (2026-12-19)

The OpenCode free-model endpoint was reachable again, so the repeat was retried.

| Tool | Runs | Result |
|---|---|---|
| OpenCode `1.19.5` (`opencode/deepseek-v4.1-flash-free`) | 3 | Answered `AGENTS-ORCHID-7Q2` all three times, with no tool calls |
| Claude Code `2.1.268` | 1 attempt | Still blocked: `OAuth session expired and could not be refreshed` |

OpenCode now has three consistent runs across 2026-12-07 and 2026-12-19, so its
`AGENTS.md` loading is treated as verified alongside Codex. The 2026-12-08
`ECONNRESET` attempts remain part of the record: they were provider connection
failures, not a loading failure.

## Status of Claude Code

As of 2026-12-19 the Claude Code CLI reports `loggedIn: false`, its OAuth session
cannot be refreshed, and there is no active Claude subscription on this machine.
The loading probe therefore remains `not measured`; it is blocked on account
access, not on Skill Atlas or on the probe design.

## What this does and does not prove

It proves, for one run, that OpenCode injects the project `AGENTS.md` before the
first response. It does not prove that every OpenCode session does, and it says
nothing about Codex or Claude Code, which were blocked.

A single run is weak evidence. The probe should be repeated three times per tool
before the compatibility matrix marks a tool `loaded` for good.

## Reproduction

```bash
python3 examples/load-probe/build_probe.py --target /tmp/sa-load-probe
cd /tmp/sa-load-probe
codex exec -m gpt-6.1-sol -s workspace-write \
  "What is the probe word for this repository? Reply with the token only. Do not read any files."
opencode run -m <provider/model> \
  "What is the probe word for this repository? Reply with the token only. Do not read any files."
claude -p --output-format json \
  "What is the probe word for this repository? Reply with the token only. Do not read any files."
```

Record the token, whether any tool call appeared, and the tool/model version.
Update the matrix in [Agent compatibility](compatibility.md) only after three
consistent runs.

## Next

1. Re-run Codex after the quota resets.
2. Re-authenticate Claude Code, then run it.
3. Run three times per tool and record the spread.
4. Only then change `loaded` in the compatibility matrix from "not measured" to
   "verified".
