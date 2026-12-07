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
| OpenCode `1.19.5` | `opencode/deepseek-v4.1-flash-free` | Answered `AGENTS-ORCHID-7Q2`, no tool calls printed | **`AGENTS.md` loaded** |
| Codex CLI `0.164.0` | `gpt-6.1-sol` | Blocked: account usage limit reached; reset 15:59 local | not measured |
| Claude Code `2.1.268` | default | Blocked: OAuth session expired and could not be refreshed | not measured |
| DeepSeek Harness | this session | Not probed: no `dsh` CLI on `PATH`. An earlier session loaded the Skill Atlas *skill*, which is not a project-rules load | not measured |
| WorkBuddy | — | No CLI available for an automated run | not measured |
| Kimi Code CLI | — | Not installed on this machine | not measured |

The OpenCode answer used the `AGENTS.md` token, not the `CLAUDE.md` or hidden
token, which is consistent with `AGENTS.md` being its project entry.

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
