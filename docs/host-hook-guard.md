# Host hook guard — PreToolUse proof of concept

**Status: proof of concept, optional, not installed automatically.** It is not
a sandbox and not a complete enforcement boundary. Read this page and the
script before enabling it.

## The gap this tests

The recommended pre-install workflow in `SKILL.md` is advisory: a host can
still load, copy or edit a skill without asking Skill Atlas. This slice tests
whether a host hook can turn the most important write paths into a real gate.

The guard is a small `PreToolUse` command hook for Codex and Claude Code. It
reads the host's JSON payload on stdin, checks whether the tool call would
write into a known agent skill root, and can return the host's deny decision.

## What it does

- Uses the same `agent_environments.scan` discovery as `agents scan` to find
  the local skill roots (`~/.codex/skills`, `~/.claude/skills`,
  `~/.agents/skills`, and the other configured roots).
- **Bash**: looks for a skill-root path plus a likely write shape — `cp`, `mv`,
  `ln`, `rm`, `mkdir`, an `in-place edit`, a shell redirection, a `git` write,
  or an implicit `npx skills add` command.
- **apply_patch / Edit / Write**: checks whether the file-write payload targets
  a skill root.
- **Allows** an explicit Skill Atlas quarantine approval:
  `skill_atlas.py quarantine approve --name ... --dest ... --by ... --confirm`.
  Missing required flags are denied.
- Does not inspect or execute the candidate. It only evaluates the host's
  proposed tool call.
- Appends a local record to
  `~/.local/share/skill-atlas/host-hook-events.jsonl` (no command text, only a
  SHA-256 hash). Logging failures never block a tool call.

This guard is deliberately narrow. It has not been installed into the user's
live Codex or Claude settings. A real Codex CLI 0.164.0 `PreToolUse` test blocked
a temporary skill-root copy (see [the E2E evidence](host-hook-guard-e2e-2026-12-22.md));
the Claude Code 2.1.268 attempt stopped at an expired OAuth session, so the
Claude path is still pending.

## Modes

| Mode | Behaviour |
| --- | --- |
| `warn` (default) | No deny. Returns a `systemMessage` for a would-block case and logs it. Run this first. |
| `block` | Returns `hookSpecificOutput.permissionDecision = "deny"` with a reason. A malformed payload is also denied to fail closed. |

## Try the contract locally

```bash
printf '%s' '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":"ls ~/.codex/skills"}}' \
  | python3 scripts/host_hook_guard.py --mode warn

printf '%s' '{"hook_event_name":"PreToolUse","tool_name":"Bash","tool_input":{"command":"cp -R /tmp/candidate ~/.codex/skills/new-skill"}}' \
  | python3 scripts/host_hook_guard.py --mode block
```

The first returns no deny. The second prints a PreToolUse deny JSON object.

## Hook configuration

`--print-config` prints a JSON snippet with this checkout's absolute script
path. Add it to a **temporary profile or test settings** first — do not put an
unreviewed hook into a live settings file.

```bash
python3 scripts/host_hook_guard.py --mode warn --print-config codex
python3 scripts/host_hook_guard.py --mode warn --print-config claude
```

The same `hooks.PreToolUse` block is valid in a Codex `hooks.json` or Claude Code
settings file:

```json
{
  "hooks": {
    "PreToolUse": [
      {
        "matcher": "Bash|apply_patch|Edit|Write",
        "hooks": [
          {
            "type": "command",
            "command": "python3 \"/absolute/path/to/skill-atlas/scripts/host_hook_guard.py\" --mode warn",
            "timeout": 30,
            "statusMessage": "Skill Atlas hook: checking a skill-root write"
          }
        ]
      }
    ]
  }
}
```

Codex requires non-managed hooks to be reviewed and trusted (use `/hooks`);
a changed hook is marked for review again. Claude Code hooks live in settings,
plugins or managed policy settings. Start with `warn`, inspect
`host-hook-events.jsonl`, prove the signal on your machine, then change to
`block`.

## What the host docs say (checked 2026-12-22)

- **Codex** has `PreToolUse` and `PermissionRequest`; a hook can return
  `permissionDecision: "deny"` for Bash, `apply_patch`, MCP calls and other
  local function tools. The docs explicitly call tool hooks **"a useful
  guardrail, not a complete enforcement boundary"**: hosted tools such as
  WebSearch are not on that hook path, and `permissionDecision: "ask"` is not
  supported yet. Hooks must be trusted, and `features.hooks` can be disabled.
  Reference: <https://learn.chatgpt.com/docs/hooks>
- **Claude Code** has `PreToolUse` deny in every permission mode, including
  `bypassPermissions`. Its `PreSkillShellCommand` event can block a shell
  command injected by a skill while it loads — **the skill still loads**, only
  that command is blocked. Reference:
  <https://code.claude.com/docs/en/hooks>
- Both hosts document that a failed or timed-out hook may let the action
  continue unless the hook has explicit failure handling. Check your host
  version and set failure handling accordingly before relying on `block`.

## Boundary and known false positives

- **Not a sandbox.** An arbitrary program can still write through a helper, a
  Python one-liner, an interpreter or an opaque tool shape this literal
  detector does not recognise. It also cannot inspect what a skill will do
  after loading. Use the isolation design in `docs/sandbox-trial.md` for that.
- The detector is **coarse**. For example, a `cp ~/.codex/skills/foo /backup`
  read/copy is treated as a write because a skill root is mentioned and `cp`
  is a write verb. Run in `warn` mode first and report false positives.
- It does not stop a host from *reading* or loading a skill; it only blocks
  common write surfaces before they run.
- Hook coverage differs per host and can change; it is not a portable security
  boundary. The official docs above are the source of truth.
- A hook is code with user privileges. Review the guard script and keep the
  hook definition trusted; an unreviewed hook is a new supply-chain surface.

## Possible next steps after the POC

1. Claude Code end-to-end check after sign-in; Codex passed on 2026-12-22 (see
   [the E2E evidence](host-hook-guard-e2e-2026-12-22.md)).
2. Log review: measure false positives (`warn` mode) on 20 normal skill writes.
3. If the signal is clean, add a thin installer for the hook with explicit
   review rather than editing settings silently.
4. Only after that consider a sandbox trial backend; a hook cannot replace it.
