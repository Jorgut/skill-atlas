# Sandbox trial — design note (not implemented)

P2 exploration only. Skill Atlas does not run skill code in a sandbox today, and
this slice adds no execution path. Running unknown code is dangerous; static
review and explicit review remain the gates.

## What a sandbox trial would be

For a suspicious candidate that already passed static review, start a disposable
environment and run the commands the skill asks for, then observe:

- files opened or written (credential stores, shell profiles, agent config);
- outbound network destinations and DNS lookups;
- child processes, privilege changes, persistence attempts;
- what the skill claims versus what it actually does.

A trial result is one more signal, never a pass certificate.

## Minimal safety requirements

1. Use a disposable container or VM, not the host. The Docker CLI is present on
   this machine, but no image or runner is part of this slice.
2. No network by default; if a trial needs network, use an isolated network with
   an explicit allow-list and a recording proxy.
3. A temporary home directory, an empty environment allow-list, no keychain,
   no access to the real `~/.ssh`, browser data, or agent configuration.
4. A read-only copy of the workspace; writes only to a throwaway directory.
5. A time limit and a full activity log; destroy the environment afterwards.
6. Only run when the user explicitly asks. Never run unreviewed candidates
   automatically on a host.

## Why it cannot be a gate

The 2026-12-21 skills.sh campaign checks for Windows or sandbox-like
environments before downloading its second stage. A sandbox that observes
nothing does not prove the skill is safe. A trial can only add evidence (or
raise suspicion); it must never be the sole basis for approval.

## Possible shape (future)

- `security sandbox plan --path DIR` — print the commands it would run and the
  isolation settings for a human to review.
- An external runner executes the plan and records JSON (file/network/process
  events) that Skill Atlas reads back as untrusted evidence.
- Not included in this slice: runner code, network interception, automatic
  execution, or a sandbox claim.

## Status

Documented only. The implementation would need a chosen backend and a separate
permission review; no such backend is shipped here.
