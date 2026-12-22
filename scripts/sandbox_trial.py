#!/usr/bin/env python3
"""Isolated container trial — a deliberately small first sandbox slice.

This is not a proof of safety. It offers an explicit, opt-in way to execute one
operator-supplied command against a read-only candidate in a disposable Docker
container. The plan describes every isolation flag before anything runs.

The first slice records stdout/stderr and the exit status only. It does not
trace syscalls, file writes or network attempts; `--network none` removes
network access but there is no packet-level evidence. A clean trial is evidence,
not an approval; a silent trial does not prove safety.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import trust_pins

SCHEMA_VERSION = 1
DEFAULT_IMAGE = "python:3.12-slim"
DEFAULT_TIMEOUT_SECONDS = 30
MAX_CAPTURE_BYTES = 65536


class SandboxTrialError(ValueError):
    """The trial plan or run was refused."""


def _candidate(path: str | Path) -> dict[str, Any]:
    root = Path(path).expanduser().resolve(strict=False)
    if not root.is_dir():
        raise SandboxTrialError(f"candidate is not a directory: {root}")
    try:
        snapshot = trust_pins.tree_snapshot(root)
    except trust_pins.TrustError as exc:
        raise SandboxTrialError(str(exc)) from None
    return {
        "path": str(root),
        "digest": snapshot["digest"],
        "file_count": snapshot["file_count"],
        "bytes": snapshot["bytes"],
    }


def _validate_timeout(value: int) -> int:
    try:
        seconds = int(value)
    except (TypeError, ValueError):
        raise SandboxTrialError("timeout must be an integer number of seconds") from None
    if seconds < 1 or seconds > 300:
        raise SandboxTrialError("timeout must be between 1 and 300 seconds")
    return seconds


def _validate_command(command: str) -> str:
    if not isinstance(command, str) or not command.strip():
        raise SandboxTrialError("--command is required: the trial never infers commands from SKILL.md")
    return command.strip()


def build_plan(path: str | Path, command: str, image: str = DEFAULT_IMAGE,
               timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS, trace: bool = False) -> dict[str, Any]:
    """Build a reviewable plan without starting a container."""
    candidate = _candidate(path)
    command = _validate_command(command)
    timeout = _validate_timeout(timeout_seconds)
    image = (image or DEFAULT_IMAGE).strip()
    if not image:
        raise SandboxTrialError("image must not be empty")
    isolation = {
        "backend": "docker",
        "network": "none",
        "root_filesystem": "read-only",
        "candidate_mount": {"target": "/candidate", "read_only": True},
        "workdir": "/work",
        "tmpdir": "/tmp",
        "workdir_tmpfs": "rw,nosuid,nodev,size=64m,mode=1777",
        "tmpdir_tmpfs": "rw,nosuid,nodev,size=64m,mode=1777",
        "user": "65534:65534",
        "capabilities": "all dropped",
        "no_new_privileges": True,
        "pids_limit": 64,
        "memory": "256m",
        "cpus": "0.5",
        "nofile": "256:256",
        "host_home_mounted": False,
        "host_docker_socket_mounted": False,
        "timeout_seconds": timeout,
    }
    plan = {
        "trace": bool(trace),
        "schema_version": SCHEMA_VERSION,
        "status": "plan",
        "candidate": candidate,
        "command": command,
        "image": image,
        "isolation": isolation,
        "confirmation_required": True,
        "applied": False,
        "notes": [
            "The candidate is mounted read-only at /candidate; the container root filesystem is read-only.",
            "There is no host home, no credential mount and no Docker socket in the container.",
            "The command is operator-supplied. The trial does not infer commands from SKILL.md.",
            "The first slice records stdout/stderr and the exit status only; it is not syscall tracing.",
        ],
        "not_proof": [
            "A clean trial is evidence, not a safety approval.",
            "The sandbox shares the host kernel; it is not a VM.",
            "A silent trial does not prove safety (hostile content can detect containers or wait).",
            "Static review and explicit human review remain the gates; this does not approve a skill.",
        ],
    }
    if trace:
        isolation["trace"] = "strace: execve, socket, connect, unlink, unlinkat, rename, renameat"
        plan["notes"].append("Trace is enabled with strace; it needs an image that includes strace (for example the observer Dockerfile). The trace is captured separately and summarized.")
    plan["docker_command"] = docker_argv(plan, "skill-atlas-trial-<run>")
    return plan


def docker_argv(plan: dict[str, Any], container_name: str) -> list[str]:
    """Build the exact Docker argv for a plan. Returned as a list, never a shell string."""
    iso = plan["isolation"]
    candidate_path = plan["candidate"]["path"]
    if "," in candidate_path:
        # Docker's --mount syntax is comma-delimited; refuse an ambiguous path
        # rather than passing a value that means something else.
        raise SandboxTrialError("candidate path cannot contain a comma for this Docker --mount form")
    inner = plan["command"]
    if plan.get("trace"):
        trace_syscalls = "execve,socket,connect,unlink,unlinkat,rename,renameat"
        inner = ("strace -f -qq -e trace=" + trace_syscalls
                 + " -o /tmp/trace.log -- /bin/sh -lc " + shlex.quote(plan["command"])
                 + "; rc=$?; printf '\\n__SKILL_ATLAS_TRACE__\\n' >&2; cat /tmp/trace.log >&2; exit $rc")
    argv = [
        "docker", "run", "--rm", "--name", container_name,
        "--pull", "never",
        "--network", iso["network"],
        "--read-only",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--pids-limit", str(iso["pids_limit"]),
        "--memory", iso["memory"],
        "--cpus", iso["cpus"],
        "--user", iso["user"],
        "--ulimit", "nofile=" + iso["nofile"],
        "--tmpfs", "/work:" + iso["workdir_tmpfs"],
        "--tmpfs", "/tmp:" + iso["tmpdir_tmpfs"],
        "--mount", "type=bind,source=" + candidate_path + ",target=/candidate,readonly",
        "--workdir", "/work",
        "--env", "HOME=/work",
        "--env", "PYTHONDONTWRITEBYTECODE=1",
        "--stop-timeout", "2",
        plan["image"], "/bin/sh", "-lc", inner,
    ]
    return argv


def _captured(text: str) -> dict[str, Any]:
    data = text.encode("utf-8", errors="replace")
    return {
        "text": text[:MAX_CAPTURE_BYTES],
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "truncated": len(data) > MAX_CAPTURE_BYTES,
    }


def _summarize_trace(text: str) -> dict[str, Any]:
    """Parse the strace excerpt into small, human-readable evidence fields."""
    counts: dict[str, int] = {}
    execs: list[str] = []
    connects: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^\d+\s+(\w+)\(", line)
        if match:
            name = match.group(1)
            counts[name] = counts.get(name, 0) + 1
        if 'execve("' in line:
            path = re.search(r'execve\("([^"]+)"', line)
            if path:
                execs.append(path.group(1))
        if "connect(" in line:
            connects.append(line.strip()[:300])
    return {"counts": counts, "execve_paths": execs, "connect_attempts": connects}


def run_trial(plan: dict[str, Any], confirm: bool = False, by: str | None = None,
              state_dir: str | Path | None = None,
              timeout_seconds: int | None = None) -> dict[str, Any]:
    """Run one explicit trial. Requires confirm and a person; never inferred."""
    if not confirm:
        raise SandboxTrialError("sandbox run needs explicit --confirm")
    if not isinstance(by, str) or not by.strip():
        raise SandboxTrialError("sandbox run needs --by \"Your Name\" to record who requested it")
    # The plan can be old: re-hash the candidate before executing it.
    current = _candidate(plan["candidate"]["path"])
    if current["digest"] != plan["candidate"]["digest"]:
        raise SandboxTrialError("candidate changed after the plan was built; rebuild the plan")
    if not shutil.which("docker"):
        raise SandboxTrialError("docker CLI not found; the trial was not run")
    timeout = _validate_timeout(timeout_seconds if timeout_seconds is not None
                                else plan["isolation"]["timeout_seconds"])
    name = "skill-atlas-trial-" + uuid.uuid4().hex[:12]
    argv = docker_argv(plan, name)
    started = datetime.now(timezone.utc)
    proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    timed_out = False
    try:
        stdout, stderr = proc.communicate(timeout=timeout + 5)
    except subprocess.TimeoutExpired:
        timed_out = True
        subprocess.run(["docker", "kill", name], capture_output=True, text=True, timeout=15)
        try:
            stdout, stderr = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            stdout, stderr = proc.communicate()
    finally:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, text=True)
    ended = datetime.now(timezone.utc)
    result: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "status": "timed-out" if timed_out else "completed",
        "candidate": current,
        "command": plan["command"],
        "image": plan["image"],
        "isolation": plan["isolation"],
        "container_name": name,
        "requested_by": by.strip(),
        "started_at": started.isoformat(),
        "ended_at": ended.isoformat(),
        "duration_ms": int((ended - started).total_seconds() * 1000),
        "exit_code": proc.returncode,
        "timed_out": timed_out,
        "stdout": _captured(stdout),
        "stderr": _captured(stderr),
        "confirmation_required": True,
        "applied": False,
        "notes": list(plan["notes"]),
        "not_proof": list(plan["not_proof"]),
    }
    if plan.get("trace"):
        marker = "\n__SKILL_ATLAS_TRACE__\n"
        head, sep, tail = stderr.rpartition(marker)
        if sep:
            stderr = head
            trace_text = tail
            result["stderr"] = _captured(stderr)
            result["trace"] = {"enabled": True, "format": "strace",
                               "summary": _summarize_trace(trace_text),
                               "raw": _captured(trace_text)}
        else:
            result["trace"] = {"enabled": True, "format": "strace",
                               "error": "trace marker not found; stderr includes all output"}
    if timed_out:
        result["notes"].append("The outer timeout fired; docker kill was requested for the container.")
    if state_dir is not None and str(state_dir).strip():
        root = Path(state_dir).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        record = root / ("sandbox-trial-" + started.strftime("%Y%m%dT%H%M%SZ") + "-"
                         + current["digest"].split(":", 1)[-1][:8] + ".json")
        record.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result["record_path"] = str(record)
    return result


def _cmd(parts: list[str]) -> str:
    return shlex.join(parts)


def render_plan(plan: dict[str, Any]) -> str:
    lines = [
        "# Sandbox trial plan",
        "",
        f"- candidate: `{plan['candidate']['path']}`",
        f"- digest: `{plan['candidate']['digest']}`",
        f"- image: `{plan['image']}`",
        f"- command: `{plan['command']}`",
        f"- network: `{plan['isolation']['network']}`; root filesystem: read-only",
        f"- user: `{plan['isolation']['user']}`; caps: none; pids: {plan['isolation']['pids_limit']}; memory: {plan['isolation']['memory']}; cpus: {plan['isolation']['cpus']}",
        f"- timeout: {plan['isolation']['timeout_seconds']}s",
        f"- trace: {'strace (needs an image with strace)' if plan.get('trace') else 'off'}",
        "",
        "## Docker command (review before running)",
        "",
        "```bash",
        _cmd(plan["docker_command"]),
        "```",
        "",
        "## Not proof",
        "",
    ]
    lines.extend("- " + item for item in plan["not_proof"])
    return "\n".join(lines)


def render_result(result: dict[str, Any]) -> str:
    status = result["status"]
    lines = [
        "# Sandbox trial result",
        "",
        f"- status: `{status}`; exit_code: `{result['exit_code']}`; duration: {result['duration_ms']} ms",
        f"- candidate: `{result['candidate']['path']}` ({result['candidate']['digest']})",
        f"- command: `{result['command']}`",
        f"- requested by: `{result['requested_by']}`",
        f"- container: `{result['container_name']}`",
        "",
    ]
    if result.get("record_path"):
        lines.append(f"- record: `{result['record_path']}`")
        lines.append("")
    if result.get("trace", {}).get("enabled"):
        trace = result["trace"]
        if trace.get("error"):
            lines.append(f"- trace: {trace['error']}")
        else:
            lines.append("- trace counts: " + ", ".join(f"{k}={v}" for k, v in (trace.get("summary") or {}).get("counts", {}).items()))
            lines.append("- trace execve: " + ", ".join((trace.get("summary") or {}).get("execve_paths", [])))
            attempts = (trace.get("summary") or {}).get("connect_attempts", [])
            lines.append("- trace connect attempts: " + (" ; ".join(attempts) if attempts else "none"))
        lines.append("")
    for stream in ("stdout", "stderr"):
        cap = result[stream]
        lines.append(f"## {stream} ({cap['bytes']} bytes, sha256 {cap['sha256'][:16]}…"
                     + ("; truncated)" if cap["truncated"] else ")"))
        lines.append("")
        lines.append("```text")
        lines.append(cap["text"] or "(empty)")
        lines.append("```")
        lines.append("")
    lines.extend("- " + item for item in result.get("not_proof", []))
    return "\n".join(lines)
