# Permission fence — declaration and static comparison

This is the P2 runtime-permission-fence slice. It is a **design and detection**
step: Skill Atlas does not run skills and cannot enforce a fence by itself.

## What exists now

`security audit` and `security permissions` produce a static permission sheet
from SKILL.md and scripts: network hosts, read/write paths, commands, install
commands and credential rules.

A skill may also declare its intent in an optional `permissions.json` at the
skill root:

```json
{
  "schema_version": 1,
  "network": ["api.example.com", "*.example.org"],
  "read": ["~/.config/example"],
  "write": ["/tmp/example-out"],
  "exec": ["python3 scripts/run.py", "curl"],
  "install": []
}
```

`security permissions --path DIR` compares the declaration with the static
sheet:

- `undeclared_*`: what the text suggests but the declaration does not list;
- `unused_*`: what the declaration lists but the static sheet did not see.

`security audit` attaches `permission_declaration` to each entry and counts
`status_counts` (`compared`, `no-declaration`, `invalid`) and
`entries_with_undeclared` in the summary. `network` declarations accept an exact
host or a `*.example.org` suffix wildcard. Matching is exact text comparison for
the other fields.

## What it does not prove

- The sheet is a text heuristic, not a runtime capability model.
- A declaration is what an author says, not what the code does. A malicious
  skill can declare nothing or lie.
- Having no `permissions.json` is not a red flag by itself.
- No enforcement: Skill Atlas cannot deny a network call, block a file write or
  stop a skill script. That needs the host or an external sandbox.

## Proposed runtime fence (not implemented)

A host-integrated or wrapper-integrated fence would:

1. Run skill scripts with **no network by default**; allow only hosts declared
   in `permissions.json` (plus explicit approvals).
2. Give a **read-only workspace by default**; writes go to an isolated work
   directory and declared paths only.
3. Strip the real home and credential environment: use a temporary home, empty
   environment allow-list, no keychain access.
4. Ask the user to approve any expansion (new host, new path, new command) with
   the permission diff shown — the same diff shape as `security diff`.
5. Record every decision locally; never upload it.

Possible backends: a platform sandbox profile (macOS Seatbelt), a container or
VM with a read-only mount, or a host's native skill sandbox. The choice depends
on what the agent host supports.

## Safety notes

- A sandbox with no observed behaviour is not proof of safety: the 2026-12-21
  campaign checks for Windows and sandbox environments before acting.
- A verified declaration is not a signature and not evidence of intent.
- This slice records and compares; it does not enforce.

An optional host hook guard proof of concept now exists in
`docs/host-hook-guard.md` (`scripts/host_hook_guard.py`). It can deny common
PreToolUse writes into a skill root on Codex or Claude Code when a hook is
installed. It is not installed by default, is not a sandbox, and is not a
complete enforcement boundary.
