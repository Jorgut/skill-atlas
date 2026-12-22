# Sandbox trial — Docker pilot

**Status: explicit pilot, implemented 2026-12-22.** It is not a safety proof and
is never run during audit. It does not automatically infer commands from a
skill. The operator supplies the command; the trial adds one evidence point.

## What it does

`security sandbox plan` builds a reviewable isolation plan; `security sandbox
run --confirm --by NAME` starts a disposable Docker container, executes one
operator-supplied command in `/work`, and records stdout/stderr and the exit
code. The candidate directory is mounted **read-only** at `/candidate`.

```bash
python3 scripts/skill_atlas.py security sandbox plan \
  --path examples/sandbox-trial-demo \
  --command "python3 /candidate/probe.py" --format json

python3 scripts/skill_atlas.py security sandbox run \
  --path examples/sandbox-trial-demo \
  --command "python3 /candidate/probe.py" \
  --confirm --by "Your Name" \
  --state-dir ~/.local/share/skill-atlas/sandbox-trials
```

The run requires both `--confirm` and `--by`. It also re-hashes the candidate
and refuses if the directory changed after the plan. A malformed/unsafe command
or a missing Docker binary/daemon is not silently ignored.

## Isolation flags (review them with `plan`)

- `--network none`
- read-only root filesystem; read-only `/candidate` bind mount
- tmpfs `/work` and `/tmp`, mode 1777, 64 MB each; working directory `/work`
- uid/gid `65534:65534`, all capabilities dropped,
  `no-new-privileges`, `nofile=256:256`
- 64 PIDs, 256 MB memory, 0.5 CPU, timeout 30 s (1–300 configurable)
- no host home, credentials or Docker socket mounted
- `--pull never`; the image must already be local (default
  `python:3.12-slim`)
- `--rm` and a unique name per run; on timeout, `docker kill` is requested

`docker_command` in the plan is the exact argv (shown quoted) and can be
reviewed before execution. The plan is not consent; `run` needs its own
confirm.

## What is recorded

The JSON result contains: candidate path/digest/file count/bytes, image,
command, requested-by, start/end/duration, exit code, timed-out flag, the full
isolation object, stdout/stderr (capped at 64 KB each, with byte count, SHA-256
and truncated flag), and the `not_proof` boundary notes. With `--state-dir`, a
local JSON record is written; nothing is uploaded.

## First real run — 2026-12-22

Command: `security sandbox run --path examples/sandbox-trial-demo --command
"python3 /candidate/probe.py" --confirm --by "Skill Atlas sandbox pilot"
--state-dir <temp>`.

Result: `status: completed`, exit code `0`, about 0.7 s. Key observations from
the harmless probe:

- `uid 65534 gid 65534`; `home /work`; `cwd /work`; Python 3.12.16
- candidate read worked; `/work` write worked
- write to `/candidate/probe-write.txt` → `blocked: OSError`
- outbound socket to 1.1.1.1:80 → `blocked: OSError`
- `host_auth_file_present False` (a real host path was absent in the container)

The exact JSON record is kept in the local workspace evidence folder. This demo
shows the documented isolation for one benign command; it does not show what a
malicious skill would do or that a clean run is safe.

## Not provided / not proven

- No syscall, file-write, process-tree or packet-level tracing. The pilot
  records only stdout/stderr/exit status and relies on Docker's flags.
- It does not run a model, follow SKILL.md, or pick a command for you. You must
  choose and review the command.
- It does not prove safety; a clean or silent trial can mean the skill detected
  the sandbox or is waiting for a trigger.
- The container shares the host kernel; it is not a VM. Docker itself is not
  audited here; the image tag is not pinned by default (review the image and
  consider a digest pin).
- It is not enabled automatically and does not replace static review, quarantine,
  trust pinning, a host hook, or human approval.
- No network allowlist; the default is no network. An allowlist/recording proxy
  is future work.

See [host hook guard](host-hook-guard.md) for the other, incomplete host-level
POC. Neither layer alone is an enforcement boundary.
