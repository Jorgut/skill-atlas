#!/usr/bin/env python3
"""Read-only discovery of locally installed coding-agent environments.

The scan answers a narrow question: which coding-agent tools leave evidence on
this machine, which rule and skill roots does each tool's documentation or
convention point at, and do the local Skill Atlas copies agree on a version?

It only reads filesystem metadata and, for a local Skill Atlas copy, that
copy's ``skill.json`` manifest. It never launches or executes an agent tool,
opens a network connection, reads credentials or session data, and never
writes, links or deletes anything. Evidence stops at ``configured``: file
presence is not runtime loading, and candidate paths are never upgraded to
documented evidence.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
DOCUMENTED = "documented"
CANDIDATE = "candidate"
SKILL_ATLAS = "skill-atlas"

LEVEL_NOT_DETECTED = "not-detected"
LEVEL_DETECTED = "detected"
LEVEL_CONFIGURED = "configured"


@dataclass(frozen=True)
class PathSpec:
    """One discoverable path, its evidence level and an optional home override.

    ``relative`` is resolved against the scanned home directory. When
    ``env_var`` is set and non-empty in the supplied environment, the variable
    replaces the home-relative prefix and ``env_suffix`` is appended instead.
    """

    relative: str
    evidence: str = CANDIDATE
    env_var: str | None = None
    env_suffix: str = ""


@dataclass(frozen=True)
class ToolSpec:
    """Static, reviewable description of one coding-agent tool."""

    id: str
    name: str
    executables: tuple[str, ...]
    home_env_vars: tuple[str, ...]
    roots: tuple[PathSpec, ...]
    instruction_entries: tuple[PathSpec, ...]
    project_rules: tuple[PathSpec, ...]
    skill_roots: tuple[PathSpec, ...]


def _documented(relative: str, env_var: str | None = None, env_suffix: str = "") -> PathSpec:
    return PathSpec(relative, DOCUMENTED, env_var, env_suffix)


def _candidate(relative: str, env_var: str | None = None, env_suffix: str = "") -> PathSpec:
    return PathSpec(relative, CANDIDATE, env_var, env_suffix)


DEFAULT_AGENTS_FILE = ".config/skill-atlas/agents.json"
DEFAULT_ROUTING_FILE = ".config/skill-atlas/routing.json"


class AgentConfigError(ValueError):
    """A user-supplied agent catalog is malformed."""


def _custom_path_spec(value: Any, field: str) -> PathSpec:
    if isinstance(value, str):
        return PathSpec(value, CANDIDATE)
    if not isinstance(value, dict):
        raise AgentConfigError(f"{field} entries must be strings or objects")
    relative = value.get("relative")
    if not isinstance(relative, str) or not relative.strip():
        raise AgentConfigError(f"{field} entries need a non-empty 'relative' path")
    evidence = value.get("evidence", CANDIDATE)
    if evidence not in (DOCUMENTED, CANDIDATE):
        raise AgentConfigError(f"{field} evidence must be 'documented' or 'candidate'")
    env_var = value.get("env_var")
    if env_var is not None and not isinstance(env_var, str):
        raise AgentConfigError(f"{field} env_var must be a string")
    env_suffix = value.get("env_suffix", "")
    if not isinstance(env_suffix, str):
        raise AgentConfigError(f"{field} env_suffix must be a string")
    return PathSpec(relative, evidence, env_var, env_suffix)


def _custom_path_list(value: Any, field: str) -> tuple[PathSpec, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise AgentConfigError(f"{field} must be a list")
    return tuple(_custom_path_spec(item, field) for item in value)


def _custom_tool_spec(raw: Any, index: int) -> ToolSpec:
    if not isinstance(raw, dict):
        raise AgentConfigError(f"agents[{index}] must be an object")
    tool_id = raw.get("id")
    name = raw.get("name")
    if not isinstance(tool_id, str) or not tool_id.strip():
        raise AgentConfigError(f"agents[{index}] needs a non-empty string id")
    if not isinstance(name, str) or not name.strip():
        raise AgentConfigError(f"agents[{index}] needs a non-empty string name")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", tool_id.strip()):
        raise AgentConfigError(f"agents[{index}] id must use letters, numbers, dots, dashes or underscores")
    executables = raw.get("executables", [])
    home_env_vars = raw.get("home_env_vars", [])
    for field, values in (("executables", executables), ("home_env_vars", home_env_vars)):
        if not isinstance(values, list) or not all(isinstance(v, str) and v for v in values):
            raise AgentConfigError(f"agents[{index}] {field} must be a list of non-empty strings")
    return ToolSpec(
        id=tool_id.strip(),
        name=name.strip(),
        executables=tuple(executables),
        home_env_vars=tuple(home_env_vars),
        roots=_custom_path_list(raw.get("roots"), "roots"),
        instruction_entries=_custom_path_list(raw.get("instruction_entries"), "instruction_entries"),
        project_rules=_custom_path_list(raw.get("project_rules"), "project_rules"),
        skill_roots=_custom_path_list(raw.get("skill_roots"), "skill_roots"),
    )


def load_agents_file(path: Path) -> tuple[ToolSpec, ...]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise AgentConfigError(f"Agent catalog is unreadable: {path}") from exc
    if isinstance(data, dict):
        data = data.get("agents")
    if not isinstance(data, list):
        raise AgentConfigError("Agent catalog must be a JSON list or an object with an 'agents' list")
    return tuple(_custom_tool_spec(item, index) for index, item in enumerate(data))


class RoutingConfigError(ValueError):
    """A user-supplied routing profile file is malformed."""


def _parse_routing_time(value: Any, field: str) -> datetime | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise RoutingConfigError(f"{field} must be an ISO 8601 string or null")
    text = value.strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise RoutingConfigError(f"{field} is not valid ISO 8601: {value}") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def load_routing_file(path: Path) -> list[dict[str, Any]]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RoutingConfigError(f"Routing profile is unreadable: {path}") from exc
    if isinstance(data, dict):
        data = data.get("agents")
    if not isinstance(data, list):
        raise RoutingConfigError("Routing profile must be a JSON list or an object with an 'agents' list")
    profiles: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, raw in enumerate(data):
        if not isinstance(raw, dict):
            raise RoutingConfigError(f"agents[{index}] must be an object")
        profile_id = raw.get("id")
        name = raw.get("name")
        if not isinstance(profile_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", profile_id.strip()):
            raise RoutingConfigError(f"agents[{index}] needs a valid string id")
        profile_id = profile_id.strip()
        if profile_id in seen:
            raise RoutingConfigError(f"duplicate routing profile id: {profile_id}")
        seen.add(profile_id)
        if not isinstance(name, str) or not name.strip():
            raise RoutingConfigError(f"agents[{index}] needs a non-empty string name")
        mode = raw.get("mode", "unknown")
        if mode not in ("paid", "free", "unknown"):
            raise RoutingConfigError(f"agents[{index}] mode must be paid, free or unknown")
        capabilities = raw.get("capabilities", [])
        if not isinstance(capabilities, list) or not all(isinstance(item, str) and item for item in capabilities):
            raise RoutingConfigError(f"agents[{index}] capabilities must be a list of strings")
        priority = raw.get("priority", 100)
        if not isinstance(priority, (int, float)) or isinstance(priority, bool):
            raise RoutingConfigError(f"agents[{index}] priority must be a number")
        quota = raw.get("quota", {})
        if not isinstance(quota, dict):
            raise RoutingConfigError(f"agents[{index}] quota must be an object")
        quota_state = quota.get("state", "unknown")
        if quota_state not in ("available", "exhausted", "unknown"):
            raise RoutingConfigError(f"agents[{index}] quota.state must be available, exhausted or unknown")
        reset_at = _parse_routing_time(quota.get("reset_at"), f"agents[{index}].quota.reset_at")
        profiles.append({
            "id": profile_id,
            "name": name.strip(),
            "mode": mode,
            "capabilities": capabilities,
            "priority": float(priority),
            "quota_state": quota_state,
            "reset_at": reset_at.isoformat() if reset_at else None,
        })
    return profiles


def route_profiles(
    profiles: list[dict[str, Any]],
    capabilities: tuple[str, ...] = (),
    current: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    needed = tuple(item for item in capabilities if item)
    ranked: list[dict[str, Any]] = []
    exhausted: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    for profile in profiles:
        if needed and not all(item in profile["capabilities"] for item in needed):
            missing.append({"id": profile["id"], "name": profile["name"],
                            "reason": f"missing capability: {', '.join(item for item in needed if item not in profile['capabilities'])}"})
            continue
        reset_at = profile.get("reset_at")
        available = profile["quota_state"] != "exhausted"
        if profile["quota_state"] == "exhausted" and reset_at:
            try:
                available = datetime.fromisoformat(reset_at) <= now
            except ValueError:
                available = False
        item = {**profile, "available": available}
        if available:
            ranked.append(item)
        else:
            exhausted.append(item)
    ranked.sort(key=lambda item: (item["priority"], {"free": 0, "unknown": 1, "paid": 2}[item["mode"]], item["id"]))
    suggested = ranked[0] if ranked else None
    current_profile = next((item for item in profiles if item["id"] == current), None)
    return {
        "status": "ok",
        "needed_capabilities": list(needed),
        "current": current_profile,
        "suggested": suggested,
        "ranked": ranked,
        "exhausted": exhausted,
        "missing_capability": missing,
        "notes": [
            "Routing is a suggestion only; Skill Atlas does not log in, switch accounts or verify provider quota.",
            "Quota state and reset times are user-declared, not fetched from providers.",
            "Free/paid labels are user-declared and do not imply quality or availability.",
        ],
    }


def route_command(args: argparse.Namespace) -> dict[str, Any]:
    explicit = getattr(args, "routing_file", None)
    default = Path.home() / DEFAULT_ROUTING_FILE
    path = Path(explicit).expanduser() if explicit else (default if default.is_file() else None)
    if path is None:
        raise RoutingConfigError(
            f"No routing profile found; create {default} or pass --routing-file"
        )
    profiles = load_routing_file(path)
    result = route_profiles(profiles, tuple(getattr(args, "capability", []) or []), getattr(args, "current", None))
    result["routing_file"] = str(path)
    return result


def emit_routing_markdown(result: dict[str, Any]) -> None:
    print("# Skill Atlas Agent Routing")
    print()
    print(f"- routing file: `{result.get('routing_file', '')}`")
    print(f"- needed: `{', '.join(result['needed_capabilities']) or 'any'}`")
    current = result.get("current")
    print(f"- current: `{current['name'] if current else 'not set'}`")
    suggested = result.get("suggested")
    print()
    print("## Suggested")
    print()
    if suggested:
        print(f"- **{suggested['name']}** (`{suggested['id']}`) · {suggested['mode']} · priority {suggested['priority']:g}")
    else:
        print("- none available")
    print()
    print("## Ranked")
    print()
    if result["ranked"]:
        for item in result["ranked"]:
            print(f"- {item['name']} (`{item['id']}`) · {item['mode']} · quota {item['quota_state']} · priority {item['priority']:g}")
    else:
        print("- none")
    print()
    print("## Exhausted")
    print()
    if result["exhausted"]:
        for item in result["exhausted"]:
            reset = f" · reset {item['reset_at']}" if item.get("reset_at") else ""
            print(f"- {item['name']} (`{item['id']}`){reset}")
    else:
        print("- none")
    print()
    print("## Missing capability")
    print()
    if result["missing_capability"]:
        for item in result["missing_capability"]:
            print(f"- {item['name']} (`{item['id']}`): {item['reason']}")
    else:
        print("- none")
    print()
    print("## Notes")
    print()
    for note in result["notes"]:
        print(f"- {note}")


def merged_catalog(custom: tuple[ToolSpec, ...] = ()) -> tuple[ToolSpec, ...]:
    """Append custom tools, letting a custom entry replace a built-in id."""
    replace = {spec.id: spec for spec in custom}
    merged = [replace.get(spec.id, spec) for spec in CATALOG]
    merged.extend(spec for spec in custom if spec.id not in {item.id for item in CATALOG})
    return tuple(merged)


# Only entries explicitly described in this repository's docs are marked
# ``documented``: docs/cross-agent-collaboration.md (Codex, Claude Code,
# OpenCode, DeepSeek Harness, WorkBuddy, Kimi Code), docs/kimi-code.md (Kimi
# Code) and docs/external-search.md (no local tool paths). Everything else,
# including paths that merely look conventional, stays ``candidate``.
CATALOG: tuple[ToolSpec, ...] = (
    ToolSpec(
        id="codex",
        name="Codex",
        executables=("codex",),
        home_env_vars=("CODEX_HOME",),
        roots=(_candidate(".codex", "CODEX_HOME"),),
        instruction_entries=(_documented(".codex/AGENTS.md", "CODEX_HOME", "AGENTS.md"),),
        project_rules=(_documented("AGENTS.md"),),
        skill_roots=(
            _candidate(".codex/skills", "CODEX_HOME", "skills"),
            _candidate(".agents/skills"),
        ),
    ),
    ToolSpec(
        id="claude-code",
        name="Claude Code",
        executables=("claude",),
        home_env_vars=("CLAUDE_CONFIG_DIR",),
        roots=(_candidate(".claude", "CLAUDE_CONFIG_DIR"),),
        instruction_entries=(_documented(".claude/CLAUDE.md", "CLAUDE_CONFIG_DIR", "CLAUDE.md"),),
        project_rules=(_documented("CLAUDE.md"), _candidate(".claude/CLAUDE.md")),
        skill_roots=(_candidate(".claude/skills", "CLAUDE_CONFIG_DIR", "skills"),),
    ),
    ToolSpec(
        id="opencode",
        name="OpenCode",
        executables=("opencode",),
        home_env_vars=("OPENCODE_CONFIG_DIR",),
        roots=(_candidate(".config/opencode", "OPENCODE_CONFIG_DIR"),),
        instruction_entries=(
            _documented(".config/opencode/AGENTS.md", "OPENCODE_CONFIG_DIR", "AGENTS.md"),
        ),
        project_rules=(_documented("AGENTS.md"),),
        skill_roots=(
            _candidate(".config/opencode/skills", "OPENCODE_CONFIG_DIR", "skills"),
        ),
    ),
    ToolSpec(
        id="deepseek-harness",
        name="DeepSeek Harness",
        executables=("dsh",),
        home_env_vars=("DSH_HOME",),
        roots=(_candidate(".dsh", "DSH_HOME"),),
        instruction_entries=(_documented(".dsh/AGENTS.md", "DSH_HOME", "AGENTS.md"),),
        project_rules=(_documented("AGENTS.md"),),
        skill_roots=(_candidate(".dsh/skills", "DSH_HOME", "skills"), _candidate(".agents/skills")),
    ),
    ToolSpec(
        id="workbuddy",
        name="WorkBuddy",
        executables=("workbuddy",),
        home_env_vars=("WORKBUDDY_HOME",),
        roots=(_candidate(".workbuddy", "WORKBUDDY_HOME"),),
        instruction_entries=(_documented(".workbuddy/rules", "WORKBUDDY_HOME", "rules"),),
        project_rules=(
            _documented("CODEBUDDY.md"),
            _documented(".codebuddy/CODEBUDDY.md"),
            _documented("AGENTS.md"),
        ),
        skill_roots=(_candidate(".workbuddy/skills", "WORKBUDDY_HOME", "skills"),),
    ),
    ToolSpec(
        id="kimi-code",
        name="Kimi Code CLI",
        executables=("kimi", "kimi-code"),
        home_env_vars=("KIMI_CODE_HOME",),
        roots=(_candidate(".kimi-code", "KIMI_CODE_HOME"),),
        instruction_entries=(
            _documented(".kimi-code/AGENTS.md", "KIMI_CODE_HOME", "AGENTS.md"),
            _documented(".agents/AGENTS.md"),
        ),
        project_rules=(_documented("AGENTS.md"), _documented(".kimi-code/AGENTS.md")),
        skill_roots=(
            _documented(".agents/skills"),
            _documented(".kimi-code/skills", "KIMI_CODE_HOME", "skills"),
        ),
    ),
    ToolSpec(
        id="cursor",
        name="Cursor",
        executables=("cursor",),
        home_env_vars=(),
        roots=(_candidate(".cursor"),),
        instruction_entries=(_candidate(".cursor/rules"),),
        project_rules=(_candidate(".cursor/rules"), _candidate(".cursorrules")),
        skill_roots=(_candidate(".cursor/skills"),),
    ),
    ToolSpec(
        id="trae",
        name="Trae",
        executables=("trae",),
        home_env_vars=(),
        roots=(_candidate(".trae"),),
        instruction_entries=(_candidate(".trae/rules"),),
        project_rules=(_candidate(".trae/rules"), _candidate("AGENTS.md")),
        skill_roots=(_candidate(".trae/skills"),),
    ),
    ToolSpec(
        id="qoder",
        name="Qoder",
        executables=("qoder",),
        home_env_vars=(),
        roots=(_candidate(".qoder"),),
        instruction_entries=(_candidate(".qoder/AGENTS.md"),),
        project_rules=(_candidate(".qoder/rules"), _candidate("AGENTS.md")),
        skill_roots=(_candidate(".qoder/skills"),),
    ),
    ToolSpec(
        id="gemini-cli",
        name="Gemini CLI",
        executables=("gemini",),
        home_env_vars=(),
        roots=(_candidate(".gemini"),),
        instruction_entries=(_candidate(".gemini/GEMINI.md"),),
        project_rules=(_candidate("GEMINI.md"),),
        skill_roots=(_candidate(".gemini/skills"),),
    ),
    ToolSpec(
        id="copilot-cli",
        name="Copilot CLI",
        executables=("copilot",),
        home_env_vars=(),
        roots=(_candidate(".copilot"),),
        instruction_entries=(_candidate(".copilot/copilot-instructions.md"),),
        project_rules=(_candidate(".github/copilot-instructions.md"),),
        skill_roots=(_candidate(".copilot/skills"),),
    ),
    ToolSpec(
        id="codebuddy",
        name="CodeBuddy",
        executables=("codebuddy",),
        home_env_vars=(),
        roots=(_candidate(".codebuddy"),),
        instruction_entries=(_candidate(".codebuddy/CODEBUDDY.md"),),
        project_rules=(_candidate("CODEBUDDY.md"), _candidate(".codebuddy/CODEBUDDY.md")),
        skill_roots=(_candidate(".codebuddy/skills"),),
    ),
    ToolSpec(
        id="antigravity",
        name="Antigravity",
        executables=("antigravity",),
        home_env_vars=(),
        roots=(_candidate(".antigravity"),),
        instruction_entries=(_candidate(".antigravity/rules"),),
        project_rules=(_candidate(".agent/rules"),),
        skill_roots=(_candidate(".antigravity/skills"),),
    ),
    ToolSpec(
        id="cline",
        name="Cline",
        executables=("cline",),
        home_env_vars=(),
        roots=(_candidate(".cline"),),
        instruction_entries=(_candidate(".cline/rules"),),
        project_rules=(_candidate(".clinerules"),),
        skill_roots=(_candidate(".cline/skills"),),
    ),
)

LIMITATIONS = (
    "Runtime loading was not verified: existing files and directories do not prove any tool loaded them.",
    "Agent tool versions were not read and no agent tool was executed; a PATH hit only proves an executable file exists.",
    "Candidate paths and home environment-variable overrides are unverified discovery hints and may be version-specific or outdated.",
    "No network connection was opened, no credentials or session data were read, and no files or links were created or modified.",
    "Configured means documented configuration evidence exists; loaded and handoff-verified claims remain out of scope.",
    "Project rule candidates are project-scoped hints; their presence does not prove a tool is installed or active.",
)


def _normalize(path: Path) -> Path:
    try:
        return path.expanduser().resolve(strict=False)
    except OSError:
        return path.expanduser()


def _posix(path: Path) -> str:
    return path.as_posix()


def _safe_exists(path: Path) -> bool:
    try:
        return path.exists()
    except OSError:
        return False


def _safe_is_symlink(path: Path) -> bool:
    try:
        return path.is_symlink()
    except OSError:
        return False


def _safe_is_dir(path: Path) -> bool:
    try:
        return path.is_dir()
    except OSError:
        return False


def _expand(spec: PathSpec, home: Path, environ: dict[str, str]) -> Path:
    env_value = environ.get(spec.env_var, "") if spec.env_var else ""
    if env_value:
        base = _normalize(Path(env_value))
        return base / spec.env_suffix if spec.env_suffix else base
    relative = Path(spec.relative).expanduser()
    if relative.is_absolute():
        return _normalize(relative)
    return home / relative


def _readable(path: Path) -> bool:
    try:
        if _safe_is_dir(path):
            return os.access(path, os.R_OK | os.X_OK)
        return os.access(path, os.R_OK)
    except OSError:
        return False


def _root_entry(path: Path) -> dict[str, Any]:
    exists = _safe_exists(path)
    is_symlink = _safe_is_symlink(path)
    return {
        "path": _posix(path),
        "exists": exists,
        "is_symlink": is_symlink,
        "broken": bool(is_symlink and not exists),
        "readable": bool(exists and _readable(path)),
    }


def _skill_count(path: Path) -> int | None:
    """Count visible child directories, which is how skill roots are laid out."""
    if not _safe_is_dir(path):
        return None
    try:
        entries = list(os.scandir(path))
    except OSError:
        return None
    count = 0
    for entry in entries:
        if entry.name.startswith("."):
            continue
        try:
            if entry.is_dir(follow_symlinks=True):
                count += 1
        except OSError:
            continue
    return count


def _skill_entry(path: Path) -> dict[str, Any]:
    exists = _safe_exists(path)
    return {
        "path": _posix(path),
        "exists": exists,
        "is_symlink": _safe_is_symlink(path),
        "skill_count": _skill_count(path) if exists else None,
    }


def _instruction_entry(path: Path, evidence: str) -> dict[str, Any]:
    return {"path": _posix(path), "exists": _safe_exists(path), "evidence": evidence}


def _project_entry(project: Path, spec: PathSpec) -> dict[str, Any]:
    path = project / spec.relative
    return {"path": _posix(path), "exists": _safe_exists(path)}


def _executables(spec: ToolSpec, environ: dict[str, str]) -> list[dict[str, Any]]:
    # Never fall back to the real process PATH: callers must supply discovery scope.
    search_path = environ.get("PATH", "")
    entries: list[dict[str, Any]] = []
    for name in spec.executables:
        found = shutil.which(name, path=search_path) if search_path else None
        entries.append({"name": name, "path": found, "found": bool(found)})
    return entries


def _documented_evidence_present(
    instruction_entries: list[dict[str, Any]],
    skill_entries: list[dict[str, Any]],
    skill_specs: tuple[PathSpec, ...],
    detected: bool,
) -> bool:
    """Configured requires documented, tool-specific evidence.

    A documented instruction entry is enough. A documented skill root only
    counts when the tool itself is otherwise detected, so a shared
    ``~/.agents/skills`` does not make every tool that lists it configured.
    """
    if any(item["exists"] and item["evidence"] == DOCUMENTED for item in instruction_entries):
        return True
    if not detected:
        return False
    return any(
        item["exists"]
        and (item["skill_count"] or 0) > 0
        and spec.evidence == DOCUMENTED
        for item, spec in zip(skill_entries, skill_specs)
    )


def _tool_notes(
    root_entries: list[dict[str, Any]],
    skill_entries: list[dict[str, Any]],
    instruction_entries: list[dict[str, Any]],
    executables: list[dict[str, Any]],
    level: str,
) -> list[str]:
    notes: list[str] = []
    for executable in executables:
        if executable["found"]:
            notes.append(
                f"executable '{executable['name']}' found at {executable['path']}; it was not executed"
            )
    for root in root_entries:
        if root["broken"]:
            notes.append(f"broken symlink: {root['path']}")
        elif root["exists"] and not root["readable"]:
            notes.append(f"unreadable directory: {root['path']}")
    for skill in skill_entries:
        if skill["is_symlink"] and not skill["exists"]:
            notes.append(f"broken symlink: {skill['path']}")
        elif skill["exists"] and skill["skill_count"] is None:
            notes.append(f"skill root could not be listed: {skill['path']}")
    if level == LEVEL_CONFIGURED:
        notes.append("documented configuration evidence present; runtime loading was not verified")
    elif level == LEVEL_DETECTED:
        notes.append("local evidence only; candidate paths and runtime loading are unverified")
    if any(
        item["exists"] and item["evidence"] == CANDIDATE for item in instruction_entries
    ):
        notes.append("candidate rule paths are unverified discovery hints")
    if not any(item["exists"] for item in root_entries) and any(
        item["exists"] for item in skill_entries
    ):
        notes.append("only shared or tool-specific skill roots were found; no tool root evidence")
    return sorted(set(notes))


def _scan_tool(
    spec: ToolSpec,
    home: Path,
    environ: dict[str, str],
    project: Path | None,
    shared_paths: set[str] | None = None,
) -> dict[str, Any]:
    shared_paths = shared_paths or set()
    roots = [_root_entry(_expand(item, home, environ)) for item in spec.roots]
    instruction_entries = [
        _instruction_entry(_expand(item, home, environ), item.evidence)
        for item in spec.instruction_entries
    ]
    skill_roots = [_skill_entry(_expand(item, home, environ)) for item in spec.skill_roots]
    project_rules = (
        [_project_entry(project, item) for item in spec.project_rules] if project else []
    )
    executables = _executables(spec, environ)

    tool_specific = any(item["exists"] for item in roots) or any(
        item["found"] for item in executables
    )
    specific_skills = [
        item
        for item in skill_roots
        if item["exists"]
        and _posix(_normalize(Path(item["path"]))) not in shared_paths
    ]
    detected = bool(tool_specific or specific_skills or any(item["exists"] for item in instruction_entries))
    evidence_paths = sorted(
        {
            item["path"]
            for item in roots + instruction_entries + specific_skills
            if item["exists"]
        }
    )
    configured = _documented_evidence_present(
        instruction_entries, skill_roots, spec.skill_roots, detected
    )
    level = LEVEL_CONFIGURED if configured else LEVEL_DETECTED if detected else LEVEL_NOT_DETECTED

    return {
        "id": spec.id,
        "name": spec.name,
        "evidence_paths": evidence_paths,
        "detected": detected,
        "executables": executables,
        "roots": roots,
        "instruction_entries": instruction_entries,
        "project_rules": project_rules,
        "skill_roots": skill_roots,
        "level": level,
        "notes": _tool_notes(roots, skill_roots, instruction_entries, executables, level),
    }


def _shared_skill_roots(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, set[str]] = {}
    for tool in tools:
        for skill in tool["skill_roots"]:
            if not skill["exists"]:
                continue
            try:
                real = Path(skill["path"]).resolve(strict=False)
            except OSError:
                continue
            groups.setdefault(_posix(real), set()).add(tool["id"])
    return [
        {"path": path, "tools": sorted(ids)}
        for path, ids in sorted(groups.items())
        if len(ids) > 1
    ]


def _read_manifest(copy_dir: Path) -> tuple[str | None, bool]:
    """Return (version, readable) from a readable ``skill.json`` only."""
    manifest = copy_dir / "skill.json"
    try:
        raw = manifest.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None, False
    try:
        payload = json.loads(raw)
    except ValueError:
        return None, True
    version = payload.get("version") if isinstance(payload, dict) else None
    if not isinstance(version, str) or not version.strip():
        return None, True
    return version.strip(), True


# Skill roots that are not owned by one tool but commonly hold the installed
# Skill Atlas copy (CC Switch manages several agent skill roots).
EXTRA_COPY_ROOTS = (_candidate(".cc-switch/skills"),)


def _copy_roots(agents: tuple[ToolSpec, ...] = CATALOG) -> tuple[PathSpec, ...]:
    roots: list[PathSpec] = list(EXTRA_COPY_ROOTS)
    for spec in agents:
        roots.extend(spec.skill_roots)
    return tuple(roots)


def _skill_atlas_copies(home: Path, environ: dict[str, str], agents: tuple[ToolSpec, ...] = CATALOG) -> list[dict[str, Any]]:
    groups: dict[str, dict[str, Any]] = {}
    for path_spec in _copy_roots(agents):
        root = _expand(path_spec, home, environ)
        copy_dir = root / SKILL_ATLAS
        if not (_safe_exists(copy_dir) or _safe_is_symlink(copy_dir)):
            continue
        physical = _posix(_normalize(copy_dir))
        group = groups.setdefault(
            physical, {"path": _posix(copy_dir), "aliases": set(), "is_symlink": False}
        )
        group["aliases"].add(_posix(copy_dir))
        group["is_symlink"] = group["is_symlink"] or _safe_is_symlink(copy_dir)
    copies: list[dict[str, Any]] = []
    for physical in sorted(groups):
        group = groups[physical]
        version, readable = _read_manifest(Path(physical))
        copies.append(
            {
                "path": group["path"],
                "aliases": sorted(group["aliases"]),
                "is_symlink": group["is_symlink"],
                "target": physical if group["is_symlink"] else None,
                "version": version,
                "readable": readable,
            }
        )
    return copies


def scan(home: Path, environ: dict[str, str], project: Path | None = None, agents: tuple[ToolSpec, ...] | None = None) -> dict[str, Any]:
    """Return a read-only snapshot of local coding-agent tool evidence.

    ``home`` and ``project`` are normalized with ``resolve(strict=False)``.
    ``environ`` is the only source of ``PATH`` and home-override variables, so
    tests and callers control discovery scope explicitly.
    """
    home = _normalize(Path(home))
    project = _normalize(Path(project)) if project is not None else None
    catalog = agents if agents is not None else CATALOG
    preliminary = [_scan_tool(spec, home, environ, project) for spec in catalog]
    shared = _shared_skill_roots(preliminary)
    shared_paths = {
        _posix(_normalize(Path(item["path"]))) for item in shared
    }
    tools = [
        _scan_tool(spec, home, environ, project, shared_paths) for spec in catalog
    ]
    copies = _skill_atlas_copies(home, environ, catalog)
    versions = sorted({copy["version"] for copy in copies if copy["version"]})
    return {
        "schema_version": SCHEMA_VERSION,
        "scan": {
            "home": _posix(home),
            "project": _posix(project) if project is not None else None,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        },
        "tools": tools,
        "shared_skill_roots": shared,
        "skill_atlas_copies": copies,
        "summary": {
            "tools_detected": sum(item["detected"] for item in tools),
            "tools_configured": sum(item["level"] == LEVEL_CONFIGURED for item in tools),
            "skill_atlas_copies": len(copies),
            "version_mismatch": len(versions) > 1,
        },
        "limitations": list(LIMITATIONS),
    }


def run(args: argparse.Namespace) -> dict[str, Any]:
    project_value = getattr(args, "project", None)
    home = Path(args.home)
    explicit = getattr(args, "agents_file", None)
    default_file = home / DEFAULT_AGENTS_FILE
    agents_path = Path(explicit).expanduser() if explicit else (default_file if default_file.is_file() else None)
    custom = load_agents_file(agents_path) if agents_path else ()
    result = scan(
        home,
        dict(os.environ),
        Path(project_value) if project_value else None,
        merged_catalog(custom),
    )
    result["scan"]["agents_file"] = str(agents_path) if agents_path else None
    result["scan"]["custom_agents"] = [spec.id for spec in custom]
    return result


def _emit_evidence_markdown(tool: dict[str, Any]) -> None:
    printed = False
    for executable in tool["executables"]:
        if executable["found"]:
            print(f"- executable: `{executable['name']}` at `{executable['path']}` (not executed)")
            printed = True
    for root in tool["roots"]:
        if root["exists"]:
            state = "unreadable" if not root["readable"] else "readable"
            print(f"- home root: `{root['path']}` ({state})")
            printed = True
        elif root["broken"]:
            print(f"- home root: `{root['path']}` (broken symlink)")
            printed = True
    for entry in tool["instruction_entries"]:
        if entry["exists"]:
            print(f"- rule entry ({entry['evidence']}): `{entry['path']}`")
            printed = True
    for skill in tool["skill_roots"]:
        if skill["exists"]:
            label = "symlink" if skill["is_symlink"] else "root"
            print(f"- skill root ({label}): `{skill['path']}` ({skill['skill_count']} skills)")
            printed = True
    for rule in tool["project_rules"]:
        if rule["exists"]:
            print(f"- project rule: `{rule['path']}`")
            printed = True
    for note in tool["notes"]:
        print(f"- note: {note}")
    if not printed and not tool["notes"]:
        print("- no local evidence found")


def emit_markdown(result: dict[str, Any]) -> None:
    scan_info = result["scan"]
    summary = result["summary"]
    print("# Skill Atlas Agent Environment Scan")
    print()
    print(f"- home: `{scan_info['home']}`")
    if scan_info["project"]:
        print(f"- project: `{scan_info['project']}`")
    else:
        print("- project: not scanned")
    print(f"- generated: {scan_info['generated_at']}")
    print()
    print("## Summary")
    print()
    print(f"- tools detected: {summary['tools_detected']}")
    print(f"- tools configured: {summary['tools_configured']}")
    print(f"- skill atlas copies: {summary['skill_atlas_copies']}")
    print(f"- version mismatch: {str(summary['version_mismatch']).lower()}")
    print()
    print("## Tools")
    for tool in result["tools"]:
        print()
        print(f"### {tool['name']} (`{tool['id']}`): {tool['level']}")
        _emit_evidence_markdown(tool)
    print()
    print("## Shared skill roots")
    print()
    if result["shared_skill_roots"]:
        for shared in result["shared_skill_roots"]:
            print(f"- `{shared['path']}`: {', '.join(shared['tools'])}")
    else:
        print("- none")
    print()
    print("## Skill Atlas copies")
    print()
    if result["skill_atlas_copies"]:
        for copy in result["skill_atlas_copies"]:
            version = copy["version"] if copy["version"] is not None else "unknown"
            print(f"- `{copy['path']}`: {version}")
            aliases = [alias for alias in copy.get("aliases", []) if alias != copy["path"]]
            if aliases:
                print(f"  - also reachable at: {', '.join(f'`{alias}`' for alias in aliases)}")
            if copy.get("target"):
                print(f"  - resolves to: `{copy['target']}`")
    else:
        print("- none")
    print()
    print("## Limitations")
    print()
    for limitation in result["limitations"]:
        print(f"- {limitation}")


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--home", default=str(Path.home()), help="User home directory to scan.")
    parser.add_argument("--project", help="Optional project directory whose rule files are reported.")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument("--agents-file", help="Optional JSON catalog of additional agent tools. Defaults to ~/.config/skill-atlas/agents.json when present.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    add_arguments(parser)
    args = parser.parse_args()
    try:
        result = run(args)
    except AgentConfigError as exc:
        parser.error(str(exc))
    if args.format == "json":
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        emit_markdown(result)


if __name__ == "__main__":
    main()
