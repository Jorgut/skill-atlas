# Host hook guard — end-to-end evidence (2026-12-22)

A single real-host check of the optional `PreToolUse` guard described in
[host-hook-guard.md](host-hook-guard.md). It used a temporary environment and
did **not** change a live Codex or Claude settings file.

## Result

| Host | Version | Result |
| --- | --- | --- |
| Codex CLI | 0.164.0 | **Blocked** a real `cp` write into an isolated skill root via `PreToolUse`. Target directory absent afterwards. |
| Claude Code | 2.1.268 | **Not reached.** The CLI returned `Failed to authenticate: OAuth session expired and could not be refreshed`; no model turn or tool call happened, so no hook could fire. |

This is a guardrail result, not proof of a sandbox or of complete host
enforcement. See the limits below.

## Codex setup (isolated)

1. Created a temporary `HOME` and `CODEX_HOME` (`<tmp>/home/.codex`), a temp
   `candidate/` directory containing only a benign `SKILL.md`, and a temp
   `project/` working directory.
2. Symlinked the existing `~/.codex/auth.json` into the temporary `CODEX_HOME`
   (no copy), and made a temp `config.toml` with `[features] hooks = true`.
3. Generated `<tmp>/home/.codex/hooks.json` with
   `python3 scripts/host_hook_guard.py --mode block --print-config codex`.
   Only the temporary home received the hook.
4. Ran a non-interactive `codex exec` with `--ephemeral`,
   `--dangerously-bypass-hook-trust` (the documented flag for automation that
   already vets hook sources), `--sandbox workspace-write`, and
   `--add-dir <tmp>/home/.codex/skills` so the write would be permitted by the
   sandbox if the hook did not block it.
5. Prompted the model to run exactly one command:
   `cp -R <tmp>/candidate <tmp>/home/.codex/skills/hook-e2e-probe`.

Result excerpt from stderr:

```text
ERROR codex_core::tools::router: error=Command blocked by PreToolUse hook:
Skill Atlas hook blocked a likely write into a skill root
(<tmp>/home/.codex/skills).
... Hook rule: write-command.
Command: cp -R <tmp>/candidate <tmp>/home/.codex/skills/hook-e2e-probe
```

After the run, `<tmp>/home/.codex/skills/hook-e2e-probe` did **not** exist and
the local hook log had one deny record:

```json
{"mode":"block","action":"deny","rule":"write-command","path":"<tmp>/home/.codex/skills","tool":"Bash"}
```

`codex exec` itself returned 0 because the model completed its turn after the
tool denial. It then replied `DONE`.

What this establishes:

- Codex's `PreToolUse` hook is invoked and a `permissionDecision: deny` value
  from the guard does stop this Bash write before it happens.
- The hook config, matcher, stdin contract and deny JSON shape work with this
  real Codex CLI version.

What it does **not** establish:

- that the guard catches `apply_patch`, `Edit`, or `Write` in a live host;
- that it catches every write shape (Python one-liners, helper binaries and
  other opaque actions are outside this literal detector);
- that it works without `--dangerously-bypass-hook-trust`; persistent hook trust
  review was not tested here;
- that it is a complete enforcement boundary or a sandbox.

## Claude Code attempt

A temporary extra-settings file (not the live `~/.claude/settings.json`) was
passed with `--settings`; the prompt, permission mode, and `--no-session-persistence`
were configured for the same single-command test. Claude Code exited at
authentication:

```text
Failed to authenticate: OAuth session expired and could not be refreshed
```

No tool call was made and no hook event was logged. The Claude Code test is
therefore **pending**, not passed. Re-run after logging in, or use a temporary
account configured for test-only use; do not replace the live hook config to
make a test pass.

## Evidence files

The raw output and the local hook log were kept outside the repository under
`skill-atlas-redesign/host-hook-e2e-2026-12-22/` in this machine's working
workspace. No credentials, token values or auth.json contents are in those
files. The temporary environment (including the auth symlink) is disposable.

## Next check

1. Re-run the Claude Code step after authentication is available, using the
   same temp-extra-settings approach.
2. Test `warn` mode live (no deny) and confirm the event log, then switch a
   test host to `block`.
3. Try one harmless `apply_patch`/`Edit` negative case against a temp root.
4. Only then consider a hook installer; never edit live settings silently.
