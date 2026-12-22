#!/usr/bin/env python3
"""Unified command-line entry point for Skill Atlas."""

from __future__ import annotations

import argparse
import subprocess
import json
import sys
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path
from typing import Any

import audit_skills
import agent_environments
import agent_handoff
import agent_messages
import author_provenance
import disk_scan
import sync_setup
import sync_helper
import start_guide
import task_lease
import trust_pins
import security_diff
import security_ioc
import security_permissions
import security_plain
import security_references
import security_reputation
import security_review_skills
import security_selfcheck
import sandbox_trial
import quarantine
import outcomes
import handoff_context
import handoff_advisor
import project_roots
import feedback_loop
import skill_creation
import component_libraries
import competitor_monitor
import discovery_brief
import external_search
import install_skill_atlas
import market_cache
import recommend_skills
import self_update


MANAGE_ACTIONS = {"scan", "status", "update", "dedupe", "sync", "self"}
DISCOVER_ACTIONS = {"similar", "competitors", "alternatives", "gaps"}
RECOMMEND_ACTIONS = {"product", "task", "model", "tool"}
ORCHESTRATE_ACTIONS = {"plan", "validate", "run"}
MONITOR_ACTIONS = {"add", "list", "status", "due", "run", "history", "remove"}
MARKET_ACTIONS = {"status", "refresh"}


def add_output(parser: argparse.ArgumentParser, choices: list[str]) -> None:
    parser.add_argument("--format", choices=choices, default="markdown")


def add_roots(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--root", action="append", default=[], help="Skill root to scan. May be repeated.")


def roots_for(args: argparse.Namespace) -> list[Path]:
    return [Path(value).expanduser() for value in args.root] if args.root else audit_skills.DEFAULT_ROOTS


def records_for(args: argparse.Namespace, check_upstream: bool = False) -> list[audit_skills.SkillRecord]:
    return audit_skills.build_records(roots_for(args), check_upstream)


def json_print(value: Any) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def default_state_dir() -> str:
    return str(Path.home() / ".local/share/skill-atlas")


def manage_plan(records: list[audit_skills.SkillRecord], action: str) -> dict[str, Any]:
    by_name: dict[str, list[audit_skills.SkillRecord]] = defaultdict(list)
    for record in records:
        by_name[record.name].append(record)

    if action == "update":
        candidates = [
            {
                "name": record.name,
                "path": record.path,
                "upstream": record.upstream_url,
                "status": record.update_status,
                "required_before_apply": ["backup", "diff review", "security review", "explicit confirmation"],
            }
            for record in records
            if record.update_status in {"differs", "fetch-failed"}
        ]
        return {"action": "update-plan", "read_only": True, "candidates": candidates}

    duplicates = []
    for name, items in sorted(by_name.items()):
        real_paths = {str(Path(item.path).resolve()) for item in items}
        if len(items) < 2 or len(real_paths) < 2:
            continue
        duplicates.append(
            {
                "name": name,
                "paths": [item.path for item in items],
                "physical_targets": len(real_paths),
                "maintenance_classes": sorted({item.maintenance_class for item in items}),
            }
        )
    if action == "dedupe":
        return {
            "action": "dedupe-plan",
            "read_only": True,
            "duplicates": duplicates,
            "rule": "Never replace user-authored skills or delete copies without explicit confirmation.",
        }
    return {
        "action": "sync-plan",
        "read_only": True,
        "candidates": duplicates,
        "rule": "Choose a user-controlled canonical directory, verify platform loading, back up copies, then request confirmation before creating symlinks.",
    }


def emit_plan_markdown(plan: dict[str, Any]) -> None:
    print(f"# Skill Atlas {plan['action'].replace('-', ' ').title()}")
    print()
    print("- mode: read-only planning")
    items = plan.get("candidates", plan.get("duplicates", []))
    print(f"- candidates: {len(items)}")
    print()
    for item in items:
        print(f"- {item['name']}")
        if item.get("status"):
            print(f"  - status: {item['status']}")
        if item.get("upstream"):
            print(f"  - upstream: {item['upstream']}")
        for path in item.get("paths", [item.get("path", "")]):
            if path:
                print(f"  - path: `{path}`")
    if plan.get("rule"):
        print()
        print(f"Safety: {plan['rule']}")
    print()
    print("No files, links, or installed skills were changed.")


def handle_manage(args: argparse.Namespace) -> None:
    if args.action in {"scan", "status"}:
        records = records_for(args, args.check_upstream)
        if args.format == "json":
            audit_skills.emit_json(records)
        elif args.format == "tsv":
            audit_skills.emit_tsv(records)
        else:
            audit_skills.emit_markdown(records)
        return
    plan = manage_plan(records_for(args, args.action == "update"), args.action)
    json_print(plan) if args.format == "json" else emit_plan_markdown(plan)


def handle_manage_self(args: argparse.Namespace) -> None:
    try:
        result = self_update.run(args)
    except (OSError, self_update.UpdateError) as exc:
        result = {"action": f"self-{args.action}", "status": "refused", "error": str(exc)}
        json_print(result) if args.format == "json" else self_update.emit_markdown(result)
        raise SystemExit(2) from None
    json_print(result) if args.format == "json" else self_update.emit_markdown(result)


def handle_install(args: argparse.Namespace) -> None:
    try:
        result = install_skill_atlas.run(args)
    except (OSError, install_skill_atlas.InstallError, self_update.UpdateError) as exc:
        result = {"action": "install", "status": "refused", "error": str(exc)}
        json_print(result) if args.format == "json" else print(f"Installation refused: {exc}")
        raise SystemExit(2) from None
    json_print(result) if args.format == "json" else install_skill_atlas.emit_markdown(result)


def discovery_records(args: argparse.Namespace) -> list[dict[str, Any]]:
    return [asdict(record) for record in records_for(args)]


def local_discovery_payload(args: argparse.Namespace) -> dict[str, Any]:
    if args.action == "gaps":
        result = recommend_skills.build_recommendation(
            args.query, discovery_records(args), min(args.limit, 5)
        )
        return {
            "mode": "capability-gaps",
            "request": args.query,
            "gaps": result["external_search_gaps"],
            "research_targets": result["external_research_targets"],
        }
    briefs = discovery_brief.skill_briefs(discovery_records(args), args.query)
    mode = {
        "similar": "similar-skills",
        "competitors": "competitor-reference-only",
        "alternatives": "replacement-or-complement",
    }[args.action]
    return {
        "mode": mode,
        "focus": args.query,
        "briefs": briefs[: args.limit],
        "rule": "Do not replace user-authored skills; competitor results are references only."
        if args.action == "competitors"
        else "Review source, license, maintenance, compatibility, and security before adoption.",
    }


def discovery_payload(args: argparse.Namespace) -> dict[str, Any]:
    scope = getattr(args, "search_mode", "local")
    if scope == "web":
        payload = {"mode": "external-discovery", "focus": args.query, "briefs": []}
    else:
        payload = local_discovery_payload(args)
    payload.update(search_mode=scope, network_attempted=False, local_inventory_scanned=scope != "web")
    if scope != "local":
        payload["external_search"] = external_search.from_args(args, args.query)
        payload["network_attempted"] = payload["external_search"]["network_attempted"]
    return payload


def emit_discovery_markdown(payload: dict[str, Any]) -> None:
    print("# Skill Atlas Discovery")
    print()
    print(f"- mode: {payload['mode']}; search scope: {payload['search_mode']}; network attempted: {payload['network_attempted']}")
    if payload.get("focus"):
        print(f"- focus: {payload['focus']}")
    print()
    if "briefs" in payload:
        for brief in payload["briefs"]:
            print(f"- {brief['name']}")
            for query in brief["discovery_queries"]:
                print(f"  - `{query}`")
    else:
        for gap in payload["gaps"]:
            print(f"- {gap['capability_label']}")
            for query in gap["queries"]:
                print(f"  - `{query}`")
        for target in payload["research_targets"]:
            print(f"- {target['subject']} ({target['type']})")
            for query in target["queries"]:
                print(f"  - `{query}`")
    if payload.get("rule"):
        print()
        print(f"Safety: {payload['rule']}")
    if payload.get("external_search"):
        external_search.emit_markdown(payload["external_search"])


def handle_discover(args: argparse.Namespace) -> None:
    payload = discovery_payload(args)
    json_print(payload) if args.format == "json" else emit_discovery_markdown(payload)


def monitor_store(args: argparse.Namespace) -> competitor_monitor.MonitorStore:
    return competitor_monitor.MonitorStore(Path(args.state_dir))


def monitor_status(store: competitor_monitor.MonitorStore, monitor: dict[str, Any]) -> dict[str, Any]:
    result = dict(monitor)
    result["due"] = competitor_monitor.parse_time(monitor["next_run_at"]) <= competitor_monitor.utc_now()
    result["history_count"] = len(store.history(monitor["id"]))
    return result


def emit_monitor_markdown(payload: dict[str, Any]) -> None:
    print(f"# Skill Atlas Monitor {payload['action'].title()}")
    print()
    if payload.get("message"):
        print(payload["message"])
        print()
    monitors = payload.get("monitors", [])
    for monitor in monitors:
        print(f"- {monitor['id']}: {monitor['query']}")
        if monitor.get("interval"):
            print(f"  - interval: {monitor['interval']}")
        if monitor.get("next_run_at"):
            print(f"  - next run: {monitor['next_run_at']}")
        if "due" in monitor:
            print(f"  - due: {str(monitor['due']).lower()}")
        if "history_count" in monitor:
            print(f"  - snapshots: {monitor['history_count']}")
    if payload.get("snapshot"):
        snapshot = payload["snapshot"]
        print(f"- monitor: {snapshot['monitor_id']}")
        print(f"- status: {snapshot['status']}")
        print(f"- snapshot: {payload['snapshot_path']}")
        if snapshot["status"] == "research-required":
            print("- next step: let an Agent perform the packet's web research, security review, and scoring, then rerun with --results")
        elif snapshot.get("changes"):
            print(f"- added: {len(snapshot['changes']['added'])}")
            print(f"- removed: {len(snapshot['changes']['removed'])}")
            print(f"- unchanged: {len(snapshot['changes']['unchanged'])}")
    if payload.get("history") is not None:
        for snapshot in payload["history"]:
            print(f"- {snapshot['run_at']}: {snapshot['status']} ({len(snapshot.get('candidates', []))} candidates)")


def handle_monitor(args: argparse.Namespace) -> None:
    store = monitor_store(args)
    try:
        if args.action == "add":
            monitor = store.add(args.name, args.query or args.name, args.interval)
            payload = {"action": "add", "monitors": [monitor], "message": "Monitor created and due immediately."}
        elif args.action == "list":
            payload = {"action": "list", "monitors": store.load()["monitors"]}
        elif args.action == "status":
            _, monitor = store.get(args.monitor_id)
            payload = {"action": "status", "monitors": [monitor_status(store, monitor)]}
        elif args.action == "due":
            payload = {"action": "due", "monitors": store.due()}
        elif args.action == "remove":
            if not args.confirm:
                raise competitor_monitor.MonitorError("Removing a monitor requires --confirm.")
            removed = store.remove(args.monitor_id)
            payload = {"action": "remove", "monitors": [removed], "message": "Monitor configuration removed; snapshots were retained."}
        elif args.action == "history":
            payload = {"action": "history", "history": store.history(args.monitor_id), "monitors": []}
        else:
            _, monitor = store.get(args.monitor_id)
            discovery_args = argparse.Namespace(
                action="competitors",
                query=monitor["query"],
                root=args.root,
                limit=args.limit,
            )
            packet = discovery_payload(discovery_args)
            results = competitor_monitor.validate_results(
                json.loads(Path(args.results).read_text(encoding="utf-8"))
            ) if args.results else None
            snapshot = store.record_run(args.monitor_id, packet, results)
            _, updated_monitor = store.get(args.monitor_id)
            payload = {
                "action": "run",
                "snapshot": snapshot,
                "snapshot_path": updated_monitor["last_snapshot"],
                "monitors": [],
            }
    except (OSError, json.JSONDecodeError, competitor_monitor.MonitorError) as exc:
        print(f"Monitor refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    json_print(payload) if args.format == "json" else emit_monitor_markdown(payload)


def market_research_packet(categories: list[str]) -> dict[str, Any]:
    subjects = categories or ["all skill categories"]
    return {
        "status": "research-required",
        "categories": subjects,
        "required_source_types": list(market_cache.REQUIRED_SOURCE_TYPES),
        "source_examples": {
            "marketplace": ["skills.sh", "SkillsMP", "SkillMD", "Playbooks", "ClawHub"],
            "official-or-github": ["official author repository", "GitHub repository with SKILL.md"],
            "community": ["awesome agent skills list", "maintained community directory"],
        },
        "queries": [
            f'{subject} agent skill marketplace GitHub "SKILL.md"'
            for subject in subjects
        ],
        "next_step": "Let an Agent perform current web research and strict review, then rerun market refresh with --results.",
    }


def emit_market_markdown(payload: dict[str, Any]) -> None:
    print(f"# Skill Atlas Market {payload['action'].title()}")
    print()
    print(f"- status: {payload['status']}")
    if payload.get("freshness"):
        freshness = payload["freshness"]
        print(f"- fresh: {str(freshness['fresh']).lower()}")
        print(f"- researched at: {freshness['researched_at'] or 'never'}")
        print(f"- age hours: {freshness['age_hours'] if freshness['age_hours'] is not None else 'unknown'}")
        print(f"- ttl hours: {freshness['ttl_hours']}")
        print(f"- candidates: {freshness['candidate_count']}")
    if payload.get("research_packet"):
        packet = payload["research_packet"]
        print(f"- required sources: {', '.join(packet['required_source_types'])}")
        for query in packet["queries"]:
            print(f"- query: `{query}`")
        print()
        print(packet["next_step"])
    for report in payload.get("searches", []):
        external_search.emit_markdown(report)


def handle_market(args: argparse.Namespace) -> None:
    cache = market_cache.MarketCache(Path(args.state_dir))
    try:
        if args.action == "status":
            freshness = cache.status(args.ttl_hours)
            payload = {"action": "status", "status": freshness["status"], "freshness": freshness}
        elif args.results:
            if getattr(args, "search_mode", "local") != "local":
                raise market_cache.MarketCacheError("Use --results for reviewed import OR --search-mode for discovery, not both.")
            results = json.loads(Path(args.results).read_text(encoding="utf-8"))
            cache.save(results)
            freshness = cache.status(args.ttl_hours)
            payload = {"action": "refresh", "status": "completed", "freshness": freshness}
        else:
            payload = {
                "action": "refresh",
                "status": "research-required",
                "freshness": cache.status(args.ttl_hours),
                "research_packet": market_research_packet(args.category),
            }
    except (OSError, json.JSONDecodeError, market_cache.MarketCacheError) as exc:
        print(f"Market refresh refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    scope = getattr(args, "search_mode", "local")
    payload.update(search_mode=scope, network_attempted=False)
    if args.action == "refresh" and not args.results and scope != "local":
        if len(args.category) > 3:
            print("Market search refused: at most three categories per invocation.", file=sys.stderr)
            raise SystemExit(2)
        # Preserve category boundaries: a multi-category AND query hides valid hits.
        payload["searches"] = [external_search.from_args(args, category) for category in (args.category or ["agent skills"])]
        payload["network_attempted"] = any(report["network_attempted"] for report in payload["searches"])
        if any(report["candidates"] for report in payload["searches"]):
            payload["status"] = "search-review-required"
        elif all(report["status"] == "failed" for report in payload["searches"]):
            payload["status"] = "search-failed"
        elif any(report["status"] in {"failed", "partial"} for report in payload["searches"]):
            payload["status"] = "search-incomplete"
        else:
            payload["status"] = "search-no-candidates"
        payload["reviewed_cache_updated"] = False
    json_print(payload) if args.format == "json" else emit_market_markdown(payload)


def recommendation_result(args: argparse.Namespace) -> dict[str, Any]:
    request = args.request
    if args.action == "model":
        request = f"Compare and select current AI models for: {request}"
    elif args.action == "tool":
        request = f"Find software integrations, APIs, plugins, MCP connectors, and skills for: {request}"
    scope = getattr(args, "search_mode", "local")
    records = discovery_records(args) if scope != "web" else []
    result = recommend_skills.build_recommendation(
        request,
        records,
        args.limit,
        getattr(args, "mode", "balanced"),
    )
    component_roots = [Path(value) for value in getattr(args, "component_root", [])]
    try:
        libraries = component_libraries.discover(component_roots) if scope != "web" else []
    except (OSError, json.JSONDecodeError, component_libraries.ComponentLibraryError) as exc:
        print(f"Component-library scan refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    result["local_component_libraries"] = component_libraries.match(
        libraries,
        [item["id"] for item in result["detected_capabilities"]],
    )
    result["artifact_orchestration"] = recommend_skills.build_local_artifact_orchestration(
        result["orchestration"], result["local_component_libraries"]
    )
    research_mode = result["research_mode"]
    ttl_hours = args.market_ttl_hours
    if ttl_hours is None:
        ttl_hours = market_cache.MODE_TTL_HOURS[research_mode]
    cache = market_cache.MarketCache(Path(args.market_state_dir))
    try:
        freshness = cache.status(ttl_hours)
    except (OSError, json.JSONDecodeError, market_cache.MarketCacheError) as exc:
        freshness = {
            "status": "invalid",
            "fresh": False,
            "ttl_hours": ttl_hours,
            "age_hours": None,
            "researched_at": None,
            "snapshot": None,
            "source_types": [],
            "candidate_count": 0,
            "error": str(exc),
        }
    result["market_freshness"] = freshness
    result["market_refresh_required"] = market_cache.refresh_required(
        research_mode,
        freshness,
        args.refresh,
        bool(result["external_search_gaps"]),
    )
    snapshot = None
    try:
        snapshot = cache.load() if scope != "web" else None
    except (OSError, json.JSONDecodeError, market_cache.MarketCacheError):
        pass
    market_matches = recommend_skills.match_market_candidates(
        request,
        [item["id"] for item in result["detected_capabilities"]],
        snapshot.get("candidates", []) if snapshot else [],
        {
            record.get("name", "")
            for record in records
            if record.get("root_class") in recommend_skills.LOADABLE_ROOTS
        },
        not result["market_refresh_required"],
    )
    result["reviewed_market_matches"] = market_matches
    result["reviewed_orchestration"] = recommend_skills.build_reviewed_orchestration(
        market_matches
    )
    result["market_policy"] = {
        "force_refresh": args.refresh,
        "required_source_types": list(market_cache.REQUIRED_SOURCE_TYPES),
        "refresh_command": "skill-atlas market refresh",
        "completion_requires_reviewed_results": True,
    }
    if args.action == "model" and not any(
        item["type"] == "model" for item in result["external_research_targets"]
    ):
        result["external_research_targets"].append(
            {
                "type": "model",
                "subject": f"current AI models for {args.request}",
                "reason": "Compare current quality, benchmarks, licensing, cost, latency, controllability, API availability, and deployment constraints.",
                "queries": [
                    f"best current AI models for {args.request} benchmark comparison",
                    f"{args.request} AI model leaderboard license API pricing",
                ],
            }
        )
    result.update(search_mode=scope, network_attempted=False, local_inventory_scanned=scope != "web")
    if scope != "local":
        # Send only the explicit user query, never the inventory or generated task prompt.
        result["external_search"] = external_search.from_args(args, args.request)
        result["network_attempted"] = result["external_search"]["network_attempted"]
        result["external_candidates_review_required"] = True
        if scope == "web":
            result["recommendation_status"] = "external-review-required" if result["external_search"]["candidates"] else "no-reviewed-external-candidates"
    return result


def filter_recommendation(result: dict[str, Any], action: str) -> dict[str, Any]:
    result = {
        key: value
        for key, value in result.items()
        if key not in {"orchestration", "reviewed_orchestration", "artifact_orchestration"}
    }
    result["recommendation_type"] = action
    if action == "model":
        result["external_research_targets"] = [
            item for item in result["external_research_targets"] if item["type"] == "model"
        ]
    elif action == "tool":
        result["external_research_targets"] = [
            item
            for item in result["external_research_targets"]
            if item["type"] in {"software-integration", "component-library"}
        ]
    return result


def handle_recommend(args: argparse.Namespace) -> None:
    result = filter_recommendation(recommendation_result(args), args.action)
    if args.format == "json":
        json_print(result)
    else:
        recommend_skills.emit_markdown(result, False)


def validate_orchestration(result: dict[str, Any]) -> dict[str, Any]:
    phases = result["orchestration"]
    skills = [item["skill"] for phase in phases for item in phase["skills"]]
    primary_count = sum(
        item["role"] == "primary" for phase in phases for item in phase["skills"]
    )
    issues = []
    if not phases:
        issues.append("No executable local skill chain was assembled.")
    if len(skills) != len(set(skills)):
        issues.append("The same skill appears more than once in the execution chain.")
    if not primary_count:
        issues.append("No primary design or production skill was selected.")
    if result["external_search_gaps"]:
        issues.append("One or more required capabilities still need external discovery.")
    return {
        "valid": not issues,
        "recommendation_status": result["recommendation_status"],
        "external_comparison_pending": bool(result["external_comparison_plan"]),
        "issues": issues,
        "phases": phases,
        "external_gaps": result["external_search_gaps"],
        "external_comparison_plan": result["external_comparison_plan"],
    }


def emit_validation_markdown(validation: dict[str, Any]) -> None:
    print("# Skill Atlas Orchestration Validation")
    print()
    print(f"- valid: {str(validation['valid']).lower()}")
    print(f"- recommendation status: {validation['recommendation_status']}")
    print(f"- external comparison pending: {str(validation['external_comparison_pending']).lower()}")
    print(f"- phases: {len(validation['phases'])}")
    print(f"- external gaps: {len(validation['external_gaps'])}")
    print()
    for issue in validation["issues"]:
        print(f"- {issue}")


def handle_orchestrate(args: argparse.Namespace) -> None:
    result = recommendation_result(args)
    if args.action == "validate":
        validation = validate_orchestration(result)
        validation["search_mode"] = result["search_mode"]
        if result.get("external_search"):
            validation["external_search"] = result["external_search"]
        json_print(validation) if args.format == "json" else emit_validation_markdown(validation)
        if args.format != "json" and result.get("external_search"):
            external_search.emit_markdown(result["external_search"])
        return
    if args.action == "run":
        result["execution"] = {
            "status": "awaiting-explicit-confirmation",
            "automatic_execution": False,
            "next_step": "Review the ordered plan, external gaps, permissions, and side effects before approving execution.",
        }
    if args.format == "json":
        json_print(result)
    else:
        recommend_skills.emit_markdown(result, True)
        if args.action == "run":
            print("## Execution Gate")
            print()
            print("- status: awaiting explicit confirmation")
            print("- no skill, model, tool, or external action has been executed")


def normalize_legacy_args(argv: list[str]) -> list[str]:
    if not argv:
        return argv
    if argv[:2] == ["handoff", "advise"]:
        return ["handoff-advise", *argv[2:]]
    command = argv[0]
    actions = {
        "manage": MANAGE_ACTIONS,
        "discover": DISCOVER_ACTIONS,
        "recommend": RECOMMEND_ACTIONS,
        "orchestrate": ORCHESTRATE_ACTIONS,
        "monitor": MONITOR_ACTIONS,
        "market": MARKET_ACTIONS,
    }.get(command)
    if not actions or len(argv) > 1 and argv[1] in actions | {"-h", "--help"}:
        return argv
    defaults = {"manage": "scan", "discover": "similar", "recommend": "task", "orchestrate": "plan", "monitor": "list", "market": "status"}
    return [command, defaults[command], *argv[1:]]


def handle_start(args: argparse.Namespace) -> None:
    result = start_guide.guide()
    if args.format == "json":
        json_print(result)
    else:
        start_guide.emit_markdown(result)


def add_start_command(subparsers: argparse._SubParsersAction) -> None:
    start = subparsers.add_parser(
        "start", help="Show the first-run tour and safest quickstart commands."
    )
    start_guide.add_arguments(start)
    start.set_defaults(handler=handle_start)


def add_manage_commands(subparsers: argparse._SubParsersAction) -> None:
    manage = subparsers.add_parser("manage", help="Inventory, update-plan, deduplicate, and sync skills.")
    actions = manage.add_subparsers(dest="action", required=True)
    for name, help_text in [
        ("scan", "Inventory all configured skill roots."),
        ("status", "Check sources and upstream freshness."),
        ("update", "Generate a reviewed update plan without applying it."),
        ("dedupe", "Generate a duplicate and consolidation plan."),
        ("sync", "Generate a cross-platform canonical-directory and symlink plan."),
    ]:
        action = actions.add_parser(name, help=help_text)
        add_roots(action)
        add_output(action, ["markdown", "json", "tsv"] if name in {"scan", "status"} else ["markdown", "json"])
        action.add_argument("--check-upstream", action="store_true")
        action.set_defaults(handler=handle_manage)
    self_parser = actions.add_parser("self", help="Check, update, or roll back Skill Atlas itself.")
    self_actions = self_parser.add_subparsers(dest="self_action", required=True)
    for name, help_text in [
        ("status", "Inspect the installed version or a reviewed release candidate."),
        ("update", "Plan an update, or apply it with explicit confirmation."),
        ("rollback", "List backups, or restore one with explicit confirmation."),
    ]:
        action = self_actions.add_parser(name, help=help_text)
        action.set_defaults(action=name, handler=handle_manage_self)
        action.add_argument(
            "--install-root",
            default=str(Path(__file__).resolve().parent.parent),
            help="Skill Atlas installation to inspect or update.",
        )
        action.add_argument("--source", help="Reviewed local release directory or archive.")
        action.add_argument("--checksum", help="Expected SHA-256; required for archives.")
        action.add_argument("--backup", help="Backup path or name to restore.")
        action.add_argument("--apply", action="store_true")
        action.add_argument("--confirm", action="store_true")
        add_output(action, ["markdown", "json"])


def add_discover_commands(subparsers: argparse._SubParsersAction) -> None:
    discover = subparsers.add_parser("discover", help="Find similar skills, competitors, alternatives, and gaps.")
    actions = discover.add_subparsers(dest="action", required=True)
    for name, help_text in [
        ("similar", "Find similar public skills."),
        ("competitors", "Find competitors for a user-authored skill without replacing it."),
        ("alternatives", "Find replacement or complementary candidates."),
        ("gaps", "Find missing capabilities for a task or product."),
    ]:
        action = actions.add_parser(name, help=help_text)
        action.add_argument("query", help="Skill name, category, product, or task.")
        add_roots(action)
        add_output(action, ["markdown", "json"])
        action.add_argument("--limit", type=int, default=20)
        external_search.add_arguments(action)
        action.set_defaults(handler=handle_discover)


def add_install_command(subparsers: argparse._SubParsersAction) -> None:
    install = subparsers.add_parser(
        "install", help="Install Skill Atlas and optional platform command adapters."
    )
    selection = install.add_mutually_exclusive_group(required=True)
    selection.add_argument("--all-platforms", action="store_true")
    selection.add_argument(
        "--platform", action="append", choices=install_skill_atlas.PLATFORMS, default=[]
    )
    install.add_argument("--commands", action="store_true", help="Register slash commands where supported.")
    install.add_argument("--with-closeout", action="store_true", help="Also link the bundled Closeout skill (conflicts are reported, never replaced).")
    install.add_argument("--source", help="Skill Atlas package root; defaults to this package.")
    install.add_argument("--home", default=str(Path.home()), help="Target user home directory.")
    install.add_argument("--apply", action="store_true")
    install.add_argument("--confirm", action="store_true")
    add_output(install, ["markdown", "json"])
    install.set_defaults(handler=handle_install)


def add_recommend_commands(subparsers: argparse._SubParsersAction) -> None:
    recommend = subparsers.add_parser("recommend", help="Recommend skills for products, tasks, models, or tools.")
    actions = recommend.add_subparsers(dest="action", required=True)
    for name, help_text in [
        ("product", "Recommend a skill stack for a product."),
        ("task", "Recommend a skill stack for a concrete task."),
        ("model", "Recommend evaluation skills and current model research."),
        ("tool", "Recommend skills and software integration research."),
    ]:
        action = actions.add_parser(name, help=help_text)
        action.add_argument("request")
        add_roots(action)
        add_output(action, ["markdown", "json"])
        action.add_argument("--limit", type=int, default=2)
        action.add_argument(
            "--mode",
            choices=recommend_skills.RESEARCH_MODES,
            default="balanced",
            help="Comparison planning depth; use --search-mode web/hybrid to execute external requests.",
        )
        action.add_argument("--refresh", action="store_true", help="Require current market research instead of accepting a fresh cache.")
        action.add_argument("--market-ttl-hours", type=int, help="Override the mode's market-cache TTL.")
        action.add_argument("--market-state-dir", default=default_state_dir())
        action.add_argument(
            "--component-root",
            action="append",
            default=[],
            help="Explicit repository root or component-library.json to scan. May be repeated.",
        )
        external_search.add_arguments(action)
        action.set_defaults(handler=handle_recommend)


def add_orchestrate_commands(subparsers: argparse._SubParsersAction) -> None:
    orchestrate = subparsers.add_parser("orchestrate", help="Plan, validate, or stage a multi-skill workflow.")
    actions = orchestrate.add_subparsers(dest="action", required=True)
    for name, help_text in [
        ("plan", "Build an ordered multi-skill workflow."),
        ("validate", "Check roles, duplication, and capability gaps."),
        ("run", "Stage a run plan and wait for explicit confirmation."),
    ]:
        action = actions.add_parser(name, help=help_text)
        action.add_argument("request")
        add_roots(action)
        add_output(action, ["markdown", "json"])
        action.add_argument("--limit", type=int, default=2)
        action.add_argument(
            "--mode",
            choices=recommend_skills.RESEARCH_MODES,
            default="balanced",
            help="Comparison planning depth; use --search-mode web/hybrid to execute external requests.",
        )
        action.add_argument("--refresh", action="store_true", help="Require current market research instead of accepting a fresh cache.")
        action.add_argument("--market-ttl-hours", type=int, help="Override the mode's market-cache TTL.")
        action.add_argument("--market-state-dir", default=default_state_dir())
        action.add_argument(
            "--component-root",
            action="append",
            default=[],
            help="Explicit repository root or component-library.json to scan. May be repeated.",
        )
        external_search.add_arguments(action)
        action.set_defaults(handler=handle_orchestrate)


def add_monitor_commands(subparsers: argparse._SubParsersAction) -> None:
    monitor = subparsers.add_parser("monitor", help="Schedule and track recurring competitor comparisons.")
    actions = monitor.add_subparsers(dest="action", required=True)
    default_state = default_state_dir()

    add = actions.add_parser("add", help="Create a recurring competitor monitor.")
    add.add_argument("name", help="Stable monitor name.")
    add.add_argument("query", nargs="?", help="Comparison focus; defaults to the monitor name.")
    add.add_argument("--interval", choices=competitor_monitor.INTERVALS, default="monthly")
    add.add_argument("--state-dir", default=default_state)
    add_output(add, ["markdown", "json"])
    add.set_defaults(handler=handle_monitor)

    for name, help_text in [
        ("list", "List configured monitors."),
        ("due", "List monitors whose next comparison is due."),
    ]:
        action = actions.add_parser(name, help=help_text)
        action.add_argument("--state-dir", default=default_state)
        add_output(action, ["markdown", "json"])
        action.set_defaults(handler=handle_monitor)

    for name, help_text in [
        ("status", "Show schedule and snapshot status for one monitor."),
        ("history", "Show saved comparison snapshots."),
        ("remove", "Remove a monitor configuration while retaining snapshots."),
    ]:
        action = actions.add_parser(name, help=help_text)
        action.add_argument("monitor_id")
        action.add_argument("--state-dir", default=default_state)
        if name == "remove":
            action.add_argument("--confirm", action="store_true")
        add_output(action, ["markdown", "json"])
        action.set_defaults(handler=handle_monitor)

    run = actions.add_parser("run", help="Create a research packet or record completed comparison results.")
    run.add_argument("monitor_id")
    run.add_argument("--results", help="Agent-produced JSON containing summary and candidates.")
    run.add_argument("--state-dir", default=default_state)
    add_roots(run)
    run.add_argument("--limit", type=int, default=20)
    add_output(run, ["markdown", "json"])
    run.set_defaults(handler=handle_monitor)


def add_market_commands(subparsers: argparse._SubParsersAction) -> None:
    market = subparsers.add_parser("market", help="Inspect or refresh the reviewed public skill-market cache.")
    actions = market.add_subparsers(dest="action", required=True)

    status = actions.add_parser("status", help="Report market snapshot freshness without network access.")
    status.add_argument("--ttl-hours", type=int, default=168)
    status.add_argument("--state-dir", default=default_state_dir())
    add_output(status, ["markdown", "json"])
    status.set_defaults(handler=handle_market)

    refresh = actions.add_parser("refresh", help="Create a market research packet or save reviewed results.")
    refresh.add_argument("--category", action="append", default=[])
    refresh.add_argument("--results", help="Reviewed market-results JSON to validate and save.")
    refresh.add_argument("--ttl-hours", type=int, default=168)
    refresh.add_argument("--state-dir", default=default_state_dir())
    add_output(refresh, ["markdown", "json"])
    external_search.add_arguments(refresh)
    refresh.set_defaults(handler=handle_market)


def handle_agent(args: argparse.Namespace) -> None:
    result = agent_handoff.run(args)
    if args.format == "json":
        json_print(result)
    else:
        agent_handoff.emit_markdown(result)


def handle_evidence_diff(args: argparse.Namespace) -> None:
    try:
        result = agent_handoff.evidence_diff(args.project, args.task)
    except agent_handoff.HandoffError as exc:
        print(f"Skill Atlas evidence diff refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        agent_handoff.emit_evidence_diff_markdown(result)


def add_evidence_commands(subparsers: argparse._SubParsersAction) -> None:
    evidence = subparsers.add_parser(
        "evidence", help="Compare a saved task record with the current workspace.")
    actions = evidence.add_subparsers(dest="action", required=True)
    diff = actions.add_parser(
        "diff", help="Show a structured field-by-field and class-by-class evidence diff.")
    agent_handoff.add_diff_arguments(diff)
    diff.set_defaults(handler=handle_evidence_diff)


def handle_handoff_advice(args: argparse.Namespace) -> None:
    try:
        result = handoff_advisor.advise(args)
    except (agent_handoff.HandoffError, handoff_advisor.AdviceError) as exc:
        print(f"Model-aware handoff refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        handoff_advisor.emit_markdown(result)


def add_handoff_advice_command(subparsers: argparse._SubParsersAction) -> None:
    adviser = subparsers.add_parser("handoff-advise",
        help="Read-only Model-Aware Handoff (also: handoff advise).")
    handoff_advisor.add_arguments(adviser)
    adviser.set_defaults(handler=handle_handoff_advice)


def add_agent_commands(subparsers: argparse._SubParsersAction) -> None:
    for name in ("checkpoint", "handoff", "resume"):
        action = subparsers.add_parser(name, help=f"{name.title()} an agent task using local Git evidence.")
        agent_handoff.add_arguments(action)
        if name != "resume":
            action.add_argument("--agent", required=True)
            action.add_argument("--summary", required=True)
            action.add_argument("--next-action", required=True)
            action.add_argument("--completed", action="append", default=[])
            action.add_argument("--remaining", action="append", default=[])
            action.add_argument("--test-command")
            action.add_argument("--test-result", choices=("not-run", "passed", "failed"), default="not-run")
            action.add_argument("--critical-fact", action="append", default=[],
                                help="A fact the receiver should restate (kind: text); repeatable.")
            action.add_argument("--test-exit-code", type=int)
            action.add_argument("--test-passed", type=int)
            action.add_argument("--test-failed", type=int)
            action.add_argument("--test-skipped", type=int)
            action.add_argument("--test-duration", type=float)
            action.add_argument("--test-executed-at",
                                help="ISO 8601 timestamp with a timezone; defaults to checkpoint time.")
            action.add_argument("--export", help="Also write a portable Markdown handoff for any agent or person.")
            action.add_argument("--web-export", help="Write a manual handoff bundle for web-only agents.")
            action.add_argument("--include-diff", action="store_true",
                                help="Include the local working-tree diff in the web handoff; review it for secrets first.")
        action.set_defaults(handler=handle_agent)


def handle_agents(args: argparse.Namespace) -> None:
    try:
        result = agent_environments.run(args)
    except agent_environments.AgentConfigError as exc:
        print(f"Skill Atlas agents scan refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        agent_environments.emit_markdown(result)


def handle_agents_route(args: argparse.Namespace) -> None:
    try:
        result = agent_environments.route_command(args)
    except agent_environments.RoutingConfigError as exc:
        print(f"Skill Atlas agents route refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        agent_environments.emit_routing_markdown(result)


def add_agents_commands(subparsers: argparse._SubParsersAction) -> None:
    agents = subparsers.add_parser(
        "agents", help="Inspect installed coding-agent environments without executing them."
    )
    actions = agents.add_subparsers(dest="action", required=True)
    scan = actions.add_parser(
        "scan", help="Read-only local scan of agent tools, rule roots and skill roots."
    )
    agent_environments.add_arguments(scan)
    scan.set_defaults(handler=handle_agents)
    route = actions.add_parser(
        "route", help="Suggest the next agent from a user-declared routing profile."
    )
    route.add_argument("--routing-file", help="JSON routing profile. Defaults to ~/.config/skill-atlas/routing.json when present.")
    route.add_argument("--capability", action="append", default=[],
                       help="Required capability; may be repeated. All supplied capabilities must match.")
    route.add_argument("--current", help="Current agent id, if any.")
    route.add_argument("--format", choices=("markdown", "json"), default="markdown")
    route.set_defaults(handler=handle_agents_route)


def handle_task(args: argparse.Namespace) -> None:
    try:
        result = task_lease.run(args)
    except task_lease.LeaseError as exc:
        print(f"Skill Atlas task lease refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        task_lease.emit_markdown(result)


def add_task_commands(subparsers: argparse._SubParsersAction) -> None:
    task = subparsers.add_parser(
        "task", help="Advisory task leases for multi-agent and multi-person work."
    )
    actions = task.add_subparsers(dest="task_action", required=True)
    lease = actions.add_parser("lease", help="Acquire, renew, release, inspect or list task leases.")
    lease_actions = lease.add_subparsers(dest="lease_action", required=True)
    acquire_parser = lease_actions.add_parser("acquire", help="Acquire or renew a task lease.")
    task_lease.add_arguments(acquire_parser)
    acquire_parser.set_defaults(handler=handle_task)
    renew_parser = lease_actions.add_parser("renew", help="Renew an unexpired lease owned by this agent.")
    task_lease.add_arguments(renew_parser)
    renew_parser.set_defaults(handler=handle_task)
    release_parser = lease_actions.add_parser("release", help="Release a lease owned by this agent.")
    task_lease.add_release_arguments(release_parser)
    release_parser.set_defaults(handler=handle_task)
    status_parser = lease_actions.add_parser("status", help="Inspect one task lease.")
    task_lease.add_status_arguments(status_parser)
    status_parser.set_defaults(handler=handle_task)
    list_parser = lease_actions.add_parser("list", help="List task leases.")
    task_lease.add_list_arguments(list_parser)
    list_parser.set_defaults(handler=handle_task)


def handle_projects(args: argparse.Namespace) -> None:
    result = project_roots.run(args)
    if args.format == "json":
        json_print(result)
    else:
        project_roots.emit_markdown(result)


def add_project_commands(subparsers: argparse._SubParsersAction) -> None:
    projects = subparsers.add_parser(
        "projects", help="Audit project roots and duplicated project docs without writing."
    )
    actions = projects.add_subparsers(dest="action", required=True)
    audit = actions.add_parser(
        "audit", help="Read-only audit of project roots, duplicate docs and nested copies."
    )
    project_roots.add_arguments(audit)
    audit.set_defaults(handler=handle_projects)


def handle_disk(args: argparse.Namespace) -> None:
    try:
        result = disk_scan.run(args)
    except disk_scan.DiskScanError as exc:
        print(f"Skill Atlas disk scan refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        disk_scan.emit_markdown(result)


def handle_context(args: argparse.Namespace) -> None:
    try:
        if args.action == "record":
            result = handoff_context.record(args.project, args.task, args.agent, args.phase,
                                            args.source, args.bytes, args.tokens,
                                            args.evidence, args.note)
        elif args.action == "report":
            result = handoff_context.report(args.project, args.task)
        elif args.action == "probe":
            result = handoff_context.probe(args.project, args.task, args.agent, args.result)
        else:
            result = handoff_context.budget(args.project, args.task)
    except (handoff_context.ContextError, agent_handoff.HandoffError) as exc:
        print(f"Skill Atlas context refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        handoff_context.emit_markdown(args.action, result)


def add_context_commands(subparsers: argparse._SubParsersAction) -> None:
    context = subparsers.add_parser(
        "context", help="Measure the context a handoff costs, without reading sessions.")
    actions = context.add_subparsers(dest="action", required=True)
    budget = actions.add_parser("budget", help="Estimate the record size and a full rescan cost.")
    handoff_context.add_common_arguments(budget)
    budget.set_defaults(handler=handle_context)
    record = actions.add_parser("record", help="Record declared context usage for a task.")
    handoff_context.add_record_arguments(record)
    record.set_defaults(handler=handle_context)
    report = actions.add_parser("report", help="Combine the budget with declared usage.")
    handoff_context.add_common_arguments(report)
    report.set_defaults(handler=handle_context)
    probe = actions.add_parser("probe", help="List critical facts or record a recall probe result.")
    handoff_context.add_probe_arguments(probe)
    probe.set_defaults(handler=handle_context)


def handle_outcome(args: argparse.Namespace) -> None:
    try:
        if args.action == "record":
            result = outcomes.record(args)
        elif args.action == "show":
            result = outcomes.show(args)
        elif args.action == "summary":
            result = outcomes.summary(args)
        else:
            result = outcomes.list_outcomes(args)
    except (outcomes.OutcomeError, agent_handoff.HandoffError) as exc:
        print(f"Skill Atlas outcome refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        outcomes.emit_markdown(args.action, result)


def add_outcome_commands(subparsers: argparse._SubParsersAction) -> None:
    outcome = subparsers.add_parser(
        "outcome", help="Record and query local skill/model task outcomes.")
    actions = outcome.add_subparsers(dest="action", required=True)
    record = actions.add_parser("record", help="Record one outcome; duplicate submissions update it.")
    outcomes.add_record_arguments(record)
    record.set_defaults(handler=handle_outcome)
    listing = actions.add_parser("list", help="List recorded outcomes with filters.")
    outcomes.add_list_arguments(listing)
    listing.set_defaults(handler=handle_outcome)
    show = actions.add_parser("show", help="Show one outcome by id.")
    outcomes.add_show_arguments(show)
    show.set_defaults(handler=handle_outcome)
    summary = actions.add_parser("summary", help="Count outcomes per task type, skill and model.")
    outcomes.add_summary_arguments(summary)
    summary.set_defaults(handler=handle_outcome)


def handle_trust(args: argparse.Namespace) -> None:
    try:
        if args.action == "pin":
            result = trust_pins.pin(args)
        elif args.action == "verify":
            result = trust_pins.verify(args)
        elif args.action == "revoke":
            result = trust_pins.revoke(args)
        elif args.action == "approve":
            result = trust_pins.approve(args)
        elif args.action == "admit":
            result = trust_pins.admit(args)
        elif args.action == "withdraw":
            result = trust_pins.withdraw(args)
        else:
            result = trust_pins.list_pins(args)
    except trust_pins.TrustError as exc:
        print(f"Skill Atlas trust refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        trust_pins.emit_markdown(args.action, result)


def add_trust_commands(subparsers: argparse._SubParsersAction) -> None:
    trust = subparsers.add_parser(
        "trust", help="Pin and verify reviewed skill resources by digest.")
    actions = trust.add_subparsers(dest="action", required=True)
    pin = actions.add_parser("pin", help="Record a digest pin for a skill directory.")
    trust_pins.add_pin_arguments(pin)
    pin.set_defaults(handler=handle_trust)
    listing = actions.add_parser("list", help="List recorded pins.")
    trust_pins.add_list_arguments(listing)
    listing.set_defaults(handler=handle_trust)
    verify = actions.add_parser("verify", help="Recompute a pin and report changes.")
    trust_pins.add_verify_arguments(verify)
    verify.set_defaults(handler=handle_trust)
    revoke = actions.add_parser("revoke", help="Mark a pin revoked until it is approved again.")
    trust_pins.add_revoke_arguments(revoke)
    revoke.set_defaults(handler=handle_trust)
    approve = actions.add_parser("approve", help="Re-approve a pin at the current content.")
    trust_pins.add_approve_arguments(approve)
    approve.set_defaults(handler=handle_trust)
    admit = actions.add_parser("admit", help="Record a person's admission of an approved pin.")
    trust_pins.add_admit_arguments(admit)
    admit.set_defaults(handler=handle_trust)
    withdraw = actions.add_parser("withdraw", help="Withdraw a recorded admission.")
    trust_pins.add_withdraw_arguments(withdraw)
    withdraw.set_defaults(handler=handle_trust)



def handle_security_ioc(args: argparse.Namespace) -> None:
    try:
        if args.ioc_action == "import":
            result = security_ioc.import_file(args.file, args.state, args.replace, args.source)
        else:
            result = security_ioc.list_feed(args.state)
    except ValueError as exc:
        print(f"Skill Atlas security ioc refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if getattr(args, "format", None) == "json":
        json_print(result)
        return
    if args.ioc_action == "import":
        print(f"# IOC import: {result['status']}")
        print(f"- added: {result['added']} of {result['incoming']} (total {result['total']})")
        print(f"- state: `{result['state']}`")
        print(f"- counts: {result['counts']}")
        print(f"- note: {result['notes']}")
    else:
        print("# IOC feed")
        print(f"- state: `{result['state']}`")
        print(f"- indicators: {result['count']} {result['counts']}")
        print(f"- updated: {result.get('updated_at')}")
        print(f"- note: {result['notes']}")


def handle_security_permissions(args: argparse.Namespace) -> None:
    try:
        findings = security_review_skills.review_target(Path(args.path))
        permissions = security_permissions.extract(args.path, findings)
        declaration = security_permissions.compare_with_declaration(
            permissions, security_permissions.read_declaration(args.path))
    except (ValueError, OSError) as exc:
        print(f"Skill Atlas security permissions refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    result = {"path": str(Path(args.path).resolve()), "permissions": permissions,
              "declaration": declaration}
    if args.format == "json":
        json_print(result)
    else:
        print(security_permissions.render_sheet(result))


def handle_security_reputation(args: argparse.Namespace) -> None:
    try:
        if args.reputation_action == "export":
            if args.report:
                report = json.loads(Path(args.report).read_text(encoding="utf-8"))
            else:
                report = security_selfcheck.audit(
                    args.root or None, strict=args.strict,
                    reputation_state=getattr(args, "state", None))
            exported = security_reputation.export_from_report(report)
            if args.output:
                Path(args.output).write_text(
                    json.dumps(exported, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                json_print({"status": "exported", "output": args.output,
                            "records": len(exported["records"]),
                            "notes": exported["notes"]})
            else:
                json_print(exported)
        elif args.reputation_action == "import":
            json_print(security_reputation.import_file(args.file, args.state))
        else:
            json_print(security_reputation.status(args.state))
    except (ValueError, OSError) as exc:
        print(f"Skill Atlas security reputation refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None


def handle_security_sandbox(args: argparse.Namespace) -> None:
    try:
        if args.sandbox_action == "plan":
            result = sandbox_trial.build_plan(args.path, args.command, image=args.image,
                                              timeout_seconds=args.timeout_seconds,
                                              trace=args.trace)
            if args.format == "json":
                json_print(result)
            else:
                print(sandbox_trial.render_plan(result))
            return
        plan = sandbox_trial.build_plan(args.path, args.command, image=args.image,
                                        timeout_seconds=args.timeout_seconds,
                                        trace=args.trace)
        result = sandbox_trial.run_trial(plan, confirm=args.confirm, by=args.by,
                                         state_dir=args.state_dir,
                                         timeout_seconds=args.timeout_seconds)
    except sandbox_trial.SandboxTrialError as exc:
        print(f"Skill Atlas sandbox refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        print(sandbox_trial.render_result(result))


def handle_security_references(args: argparse.Namespace) -> None:
    try:
        if args.references_action == "pin":
            result = security_references.pin(
                args.path, args.url, state_dir=args.state_dir,
                timeout=args.timeout_seconds, allow_private=args.allow_private)
        elif args.references_action == "verify":
            result = security_references.verify(
                args.path, state_dir=args.state_dir, timeout=args.timeout_seconds,
                allow_private=args.allow_private)
        else:
            result = security_references.list_references(
                getattr(args, "path", None), state_dir=args.state_dir)
    except (security_references.RemoteReferenceError, security_references.FetchError,
            OSError) as exc:
        print(f"Skill Atlas security references refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        print(security_references.render_markdown(result))


def handle_security(args: argparse.Namespace) -> None:
    if getattr(args, "action", None) == "sandbox":
        handle_security_sandbox(args)
        return
    if getattr(args, "action", None) == "references":
        handle_security_references(args)
        return
    if getattr(args, "action", None) == "reputation":
        handle_security_reputation(args)
        return
    if getattr(args, "action", None) == "permissions":
        handle_security_permissions(args)
        return
    if getattr(args, "action", None) == "ioc":
        handle_security_ioc(args)
        return
    if getattr(args, "action", None) == "diff":
        try:
            result = security_diff.compare(args.old, args.new, strict=args.strict)
        except (ValueError, trust_pins.TrustError) as exc:
            print(f"Skill Atlas security diff refused: {exc}", file=sys.stderr)
            raise SystemExit(2) from None
        if args.format == "json":
            json_print(result)
        else:
            print(security_diff.render_markdown(result))
        return
    if getattr(args, "action", None) == "explain":
        try:
            card = security_plain.explain(args.path, lang=args.lang)
        except (ValueError, OSError) as exc:
            print(f"Skill Atlas security explain refused: {exc}", file=sys.stderr)
            raise SystemExit(2) from None
        if args.format == "json":
            json_print(card)
        else:
            print(security_plain.render_markdown(card, details=args.details))
        return
    report = security_selfcheck.audit(args.root or None, strict=args.strict,
                                      registry=getattr(args, "registry", None),
                                      record_sources=getattr(args, "record_sources", False),
                                      ioc_state=getattr(args, "ioc_state", None),
                                      reputation_state=getattr(args, "reputation_state", None),
                                      snapshot_path=getattr(args, "snapshot", None),
                                      save_snapshot=getattr(args, "save_snapshot", False))
    if getattr(args, "changes", False):
        if args.format == "json":
            json_print(report["changes"])
        else:
            print(security_selfcheck.render_changes(report["changes"]))
        return
    if args.format == "json":
        json_print(report)
    else:
        print(security_selfcheck.render_markdown(report))


def add_security_commands(subparsers: argparse._SubParsersAction) -> None:
    security = subparsers.add_parser(
        "security", help="Static security review and local skill self-check.")
    actions = security.add_subparsers(dest="action", required=True)
    audit = actions.add_parser(
        "audit", help="Inventory local skills and run the static review over each.")
    audit.add_argument("--root", action="append", default=[],
                       help="Skill root to scan. May be repeated.")
    audit.add_argument("--strict", action="store_true")
    audit.add_argument("--registry", help="Source registry JSON path (default: ~/.local/share/skill-atlas/source-registry.json).")
    audit.add_argument("--record-sources", action="store_true",
                       help="Record first-seen data and the last-audit snapshot.")
    audit.add_argument("--snapshot", help="Last-audit snapshot path (default: ~/.local/share/skill-atlas/last-audit.json).")
    audit.add_argument("--save-snapshot", action="store_true",
                       help="Save the last-audit snapshot after this scan.")
    audit.add_argument("--changes", action="store_true",
                       help="Show only new/changed/removed directories since the last snapshot.")
    audit.add_argument("--ioc-state", help="IOC feed state path (default: ~/.local/share/skill-atlas/ioc-feed.json).")
    audit.add_argument("--reputation-state", help="Reputation state path (default: ~/.local/share/skill-atlas/reputation.json).")
    audit.add_argument("--format", choices=("markdown", "json"), default="markdown")
    audit.set_defaults(handler=handle_security)
    explain = actions.add_parser(
        "explain", help="Plain-language verdict card for one skill directory.")
    explain.add_argument("--path", required=True, help="Skill directory to explain.")
    explain.add_argument("--lang", choices=("en", "zh"), default="en")
    explain.add_argument("--details", action="store_true",
                         help="Include technical rule names and file:line details.")
    explain.add_argument("--format", choices=("markdown", "json"), default="markdown")
    explain.set_defaults(handler=handle_security)
    diff = actions.add_parser(
        "diff", help="Compare two local skill versions before applying an update.")
    diff.add_argument("--old", required=True, help="Directory of the currently installed version.")
    diff.add_argument("--new", required=True, help="Directory of the candidate version.")
    diff.add_argument("--strict", action="store_true")
    diff.add_argument("--format", choices=("markdown", "json"), default="markdown")
    diff.set_defaults(handler=handle_security)
    perm = actions.add_parser(
        "permissions", help="Show the static permission sheet and permissions.json comparison.")
    perm.add_argument("--path", required=True, help="Skill directory to inspect.")
    perm.add_argument("--format", choices=("markdown", "json"), default="markdown")
    perm.set_defaults(handler=handle_security)
    refs = actions.add_parser(
        "references", help="Pin and verify content hashes of remote reference URLs (network opt-in).")
    ref_actions = refs.add_subparsers(dest="references_action", required=True)
    ref_pin = ref_actions.add_parser("pin", help="Fetch named HTTPS URLs and record their content hashes.")
    ref_pin.add_argument("--path", required=True, help="Skill directory that uses these references.")
    ref_pin.add_argument("--url", action="append", required=True, help="Public HTTPS reference URL; may be repeated.")
    ref_pin.add_argument("--state-dir", help="State directory (default ~/.local/share/skill-atlas).")
    ref_pin.add_argument("--timeout-seconds", type=float, default=security_references.DEFAULT_TIMEOUT_SECONDS)
    ref_pin.add_argument("--allow-private", action="store_true",
                         help="Allow private/loopback DNS answers (for example a local fake-IP proxy); only for URLs you trust.")
    ref_pin.add_argument("--format", choices=("markdown", "json"), default="markdown")
    ref_pin.set_defaults(handler=handle_security)
    ref_verify = ref_actions.add_parser("verify", help="Re-fetch pinned references for a skill and compare hashes.")
    ref_verify.add_argument("--path", required=True, help="Skill directory whose references to verify.")
    ref_verify.add_argument("--state-dir", help="State directory (default ~/.local/share/skill-atlas).")
    ref_verify.add_argument("--timeout-seconds", type=float, default=security_references.DEFAULT_TIMEOUT_SECONDS)
    ref_verify.add_argument("--allow-private", action="store_true",
                            help="Allow private/loopback DNS answers; pass it again when the pin was made with it.")
    ref_verify.add_argument("--format", choices=("markdown", "json"), default="markdown")
    ref_verify.set_defaults(handler=handle_security)
    ref_list = ref_actions.add_parser("list", help="List stored remote reference pins without network access.")
    ref_list.add_argument("--path", help="Only references associated with this skill directory.")
    ref_list.add_argument("--state-dir", help="State directory (default ~/.local/share/skill-atlas).")
    ref_list.add_argument("--format", choices=("markdown", "json"), default="markdown")
    ref_list.set_defaults(handler=handle_security)
    rep = actions.add_parser("reputation", help="Export/import anonymous local reputation signals.")
    rep_actions = rep.add_subparsers(dest="reputation_action", required=True)
    rep_export = rep_actions.add_parser("export", help="Write an anonymous reputation export.")
    rep_export.add_argument("--root", action="append", default=[])
    rep_export.add_argument("--report", help="Existing security audit JSON report to export from.")
    rep_export.add_argument("--output", help="Write the export JSON to this path.")
    rep_export.add_argument("--strict", action="store_true")
    rep_export.add_argument("--state", help="Reputation state path used for annotation.")
    rep_export.set_defaults(handler=handle_security)
    rep_import = rep_actions.add_parser("import", help="Merge a reputation export file.")
    rep_import.add_argument("--file", required=True)
    rep_import.add_argument("--state")
    rep_import.set_defaults(handler=handle_security)
    rep_status = rep_actions.add_parser("status", help="Show local reputation signal records.")
    rep_status.add_argument("--state")
    rep_status.set_defaults(handler=handle_security)
    ioc = actions.add_parser("ioc", help="Import and list a local IOC feed.")
    ioc_actions = ioc.add_subparsers(dest="ioc_action", required=True)
    imp = ioc_actions.add_parser("import", help="Merge indicators from a local JSON or CSV file.")
    imp.add_argument("--file", required=True)
    imp.add_argument("--state", help="IOC feed state path.")
    imp.add_argument("--replace", action="store_true", help="Replace the feed instead of merging.")
    imp.add_argument("--source", help="Optional source label for this import.")
    imp.add_argument("--format", choices=("markdown", "json"), default="markdown")
    imp.set_defaults(handler=handle_security)
    listing = ioc_actions.add_parser("list", help="List the imported IOC feed.")
    listing.add_argument("--state")
    listing.add_argument("--format", choices=("markdown", "json"), default="markdown")
    listing.set_defaults(handler=handle_security)
    sandbox = actions.add_parser(
        "sandbox", help="Plan or explicitly run an isolated Docker trial of one command (pilot).")
    sandbox_actions = sandbox.add_subparsers(dest="sandbox_action", required=True)
    sandbox_plan = sandbox_actions.add_parser(
        "plan", help="Print the isolation plan and exact Docker command without running it.")
    sandbox_plan.add_argument("--path", required=True, help="Candidate skill directory (read-only mount).")
    sandbox_plan.add_argument("--command", required=True,
                              help="Explicit shell command to run in /work; never inferred from SKILL.md.")
    sandbox_plan.add_argument("--image", default=sandbox_trial.DEFAULT_IMAGE)
    sandbox_plan.add_argument("--timeout-seconds", type=int, default=sandbox_trial.DEFAULT_TIMEOUT_SECONDS)
    sandbox_plan.add_argument("--trace", action="store_true",
                              help="Enable strace observation with an image that includes strace.")
    sandbox_plan.add_argument("--format", choices=("markdown", "json"), default="markdown")
    sandbox_plan.set_defaults(handler=handle_security)
    sandbox_run = sandbox_actions.add_parser(
        "run", help="Run one explicit isolated trial. Needs --confirm and --by.")
    sandbox_run.add_argument("--path", required=True)
    sandbox_run.add_argument("--command", required=True)
    sandbox_run.add_argument("--image", default=sandbox_trial.DEFAULT_IMAGE)
    sandbox_run.add_argument("--timeout-seconds", type=int, default=sandbox_trial.DEFAULT_TIMEOUT_SECONDS)
    sandbox_run.add_argument("--trace", action="store_true",
                             help="Enable strace observation with an image that includes strace.")
    sandbox_run.add_argument("--confirm", action="store_true", help="Required explicit confirmation.")
    sandbox_run.add_argument("--by", help="Person who requested this trial (required with --confirm).")
    sandbox_run.add_argument("--state-dir", help="Where to write the trial JSON record.")
    sandbox_run.add_argument("--format", choices=("markdown", "json"), default="markdown")
    sandbox_run.set_defaults(handler=handle_security)

def handle_quarantine(args: argparse.Namespace) -> None:
    try:
        if args.action == "add":
            result = quarantine.add(args.source, args.name, args.root, args.uri)
        elif args.action == "list":
            result = quarantine.list_items(args.root)
        elif args.action == "show":
            result = quarantine.show(args.name, args.root)
        elif args.action == "approve":
            result = quarantine.approve(args.name, args.dest, args.by, args.confirm,
                                        args.root, args.accept_review)
        else:
            result = quarantine.reject(args.name, args.by, args.reason, args.root)
    except quarantine.QuarantineError as exc:
        print(f"Skill Atlas quarantine refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        quarantine.emit_markdown(args.action, result)


def add_quarantine_commands(subparsers: argparse._SubParsersAction) -> None:
    q = subparsers.add_parser(
        "quarantine", help="Stage candidate skills in quarantine before they enter a skill root.")
    actions = q.add_subparsers(dest="action", required=True)
    add = actions.add_parser("add", help="Copy a candidate skill into quarantine and review it.")
    add.add_argument("--source", required=True)
    add.add_argument("--name")
    add.add_argument("--uri")
    add.add_argument("--root", help="Quarantine directory (default: ~/.local/share/skill-atlas/quarantine).")
    add.add_argument("--format", choices=("markdown", "json"), default="markdown")
    add.set_defaults(handler=handle_quarantine)
    listing = actions.add_parser("list", help="List pending quarantine items.")
    listing.add_argument("--root")
    listing.add_argument("--format", choices=("markdown", "json"), default="markdown")
    listing.set_defaults(handler=handle_quarantine)
    show = actions.add_parser("show", help="Show a pending quarantine item and its findings.")
    show.add_argument("--name", required=True)
    show.add_argument("--root")
    show.add_argument("--format", choices=("markdown", "json"), default="markdown")
    show.set_defaults(handler=handle_quarantine)
    approve = actions.add_parser("approve", help="Move an approved quarantine item into a skill root.")
    approve.add_argument("--name", required=True)
    approve.add_argument("--dest", required=True, help="Existing destination skill root.")
    approve.add_argument("--by", required=True)
    approve.add_argument("--confirm", action="store_true", help="Required explicit confirmation.")
    approve.add_argument("--accept-review", action="store_true")
    approve.add_argument("--root")
    approve.add_argument("--format", choices=("markdown", "json"), default="markdown")
    approve.set_defaults(handler=handle_quarantine)
    reject = actions.add_parser("reject", help="Remove a quarantined item without installing it.")
    reject.add_argument("--name", required=True)
    reject.add_argument("--by")
    reject.add_argument("--reason")
    reject.add_argument("--root")
    reject.add_argument("--format", choices=("markdown", "json"), default="markdown")
    reject.set_defaults(handler=handle_quarantine)

def handle_sync_summary(args: argparse.Namespace) -> None:
    try:
        result = agent_handoff.sync_summary(args.project, dirty_threshold=args.dirty_min_files,
                                            mirror_remotes=tuple(args.mirror_remote))
    except agent_handoff.HandoffError as exc:
        print(f"Skill Atlas sync summary refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
        return
    print("# Project sync summary")
    print(f"- project: `{result['project']}`")
    print(f"- summary: {result['summary']}")
    print(f"- commit suggested: {result['commit_suggested']}")
    print(f"- checkpoint suggested: {result['checkpoint_suggested']}")
    mirror = result.get("mirror") or {}
    if mirror.get("state") not in (None, "not-configured", "not-applicable"):
        print(f"- mirror: {mirror.get('using') or 'none'} ({mirror['state']})")
    for action in result["actions"]:
        print(f"- action: {action}")
    print(f"- note: {result['notes'][0]}")


def add_sync_summary_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project", default=".")
    parser.add_argument("--dirty-min-files", type=int, default=20,
                        help="Suggest a commit at or above this many dirty files (default 20).")
    parser.add_argument("--mirror-remote", action="append", default=[],
                        help="Treat this remote as a backup mirror; may be repeated.")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")


def handle_sync(args: argparse.Namespace) -> None:
    if args.action == "notify":
        try:
            result = agent_handoff.sync_notify(args)
        except agent_handoff.HandoffError as exc:
            print(f"Skill Atlas sync notify refused: {exc}", file=sys.stderr)
            raise SystemExit(2) from None
        if args.channel == "json":
            json_print(result)
        return
    result = agent_handoff.sync_report(args)
    if args.format == "json":
        json_print(result)
        return
    git_state = result["git"]
    print("# Git sync status")
    print(f"- branch: `{git_state['branch']}`")
    print(f"- upstream: `{git_state['upstream']}`" if git_state["upstream"] else "- upstream: none")
    print(f"- ahead: {git_state['ahead']}; behind: {git_state['behind']}; dirty: {git_state['dirty']}")
    mirror = git_state.get("mirror") or {}
    if mirror.get("state") not in (None, "not-configured", "not-applicable"):
        print(f"- mirror: {mirror.get('using') or 'none'} ({mirror['state']})")
    for warning in result["warnings"]:
        print(f"- warning: {warning}")
    print(f"- note: {result['notes']}")


def handle_sync_setup(args: argparse.Namespace) -> None:
    try:
        result = sync_setup.setup(args)
    except sync_setup.SetupError as exc:
        print(f"Skill Atlas sync setup refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        sync_setup.emit_markdown(result)


def handle_sync_helper(args: argparse.Namespace) -> None:
    try:
        if args.action == "install":
            result = sync_helper.install(args)
        elif args.action == "uninstall":
            result = sync_helper.uninstall(args)
        else:
            result = sync_helper.status(args)
    except sync_helper.HelperError as exc:
        print(f"Skill Atlas sync helper refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        sync_helper.emit_markdown(result)


def add_sync_commands(subparsers: argparse._SubParsersAction) -> None:
    sync = subparsers.add_parser(
        "sync", help="Read-only local Git sync status for handoff and periodic checks."
    )
    actions = sync.add_subparsers(dest="action", required=True)
    status = actions.add_parser(
        "status", help="Report branch, upstream, ahead/behind, dirty state and warnings."
    )
    agent_handoff.add_sync_arguments(status)
    status.set_defaults(handler=handle_sync)
    summary = actions.add_parser(
        "summary", help="Print a compact project-state summary for end-of-block/commit reminders."
    )
    add_sync_summary_arguments(summary)
    summary.set_defaults(handler=handle_sync_summary)
    setup = actions.add_parser(
        "setup", help="Install the optional macOS notification LaunchAgent for chosen repositories."
    )
    sync_setup.add_arguments(setup)
    setup.set_defaults(handler=handle_sync_setup)
    notify = actions.add_parser(
        "notify", help="Notify only when registered projects have unpushed or local-only commits."
    )
    agent_handoff.add_notify_arguments(notify)
    notify.set_defaults(handler=handle_sync)
    helper = actions.add_parser(
        "helper", help="Install or remove the optional macOS menu-bar sync helper."
    )
    helper_actions = helper.add_subparsers(dest="action", required=True)
    helper_install = helper_actions.add_parser("install", help="Build/install the menu-bar helper and login item.")
    sync_helper.add_install_arguments(helper_install)
    helper_install.set_defaults(handler=handle_sync_helper)
    helper_uninstall = helper_actions.add_parser("uninstall", help="Remove the helper, config and login item.")
    sync_helper.add_confirm_arguments(helper_uninstall)
    helper_uninstall.set_defaults(handler=handle_sync_helper)
    helper_status = helper_actions.add_parser("status", help="Report whether the helper is installed.")
    sync_helper.add_status_arguments(helper_status)
    helper_status.set_defaults(handler=handle_sync_helper)


def add_disk_commands(subparsers: argparse._SubParsersAction) -> None:
    disk = subparsers.add_parser(
        "disk",
        help="Audit agent, cache and project disk usage without changing files.",
    )
    actions = disk.add_subparsers(dest="action", required=True)
    scan = actions.add_parser(
        "scan",
        help="Read-only disk audit of agent homes, caches, sessions and projects.",
    )
    disk_scan.add_arguments(scan)
    scan.set_defaults(handler=handle_disk)


def handle_message(args: argparse.Namespace) -> None:
    try:
        result = agent_messages.run(args)
    except (agent_messages.MessageError, agent_handoff.HandoffError) as exc:
        print(f"Skill Atlas message refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        agent_messages.emit_markdown(result)


def handle_provenance(args: argparse.Namespace) -> None:
    try:
        result = author_provenance.run(args)
    except author_provenance.ProvenanceError as exc:
        print(f"Skill Atlas provenance refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        author_provenance.emit_markdown(result)


def add_provenance_commands(subparsers: argparse._SubParsersAction) -> None:
    provenance = subparsers.add_parser(
        "provenance",
        help="Check which agent wrote handoff and agent-state files.",
    )
    actions = provenance.add_subparsers(dest="action", required=True)
    check = actions.add_parser(
        "check",
        help="Report agent-written files missing author provenance. Read-only unless --apply --confirm.",
    )
    author_provenance.add_arguments(check)
    check.set_defaults(handler=handle_provenance)


def add_message_commands(subparsers: argparse._SubParsersAction) -> None:
    message = subparsers.add_parser(
        "message",
        help="Queue, read and acknowledge local cross-agent handoff messages.",
    )
    agent_messages.add_arguments(message)
    for action in message._subparsers._group_actions[0].choices.values():
        action.set_defaults(handler=handle_message)


def handle_closeout(args: argparse.Namespace) -> None:
    scripts = Path(__file__).resolve().parent.parent / "closeout" / "scripts"
    if args.action == "audit":
        command = [sys.executable, str(scripts / "audit_inventory.py"),
                   "--project", args.project, "--format", args.format]
    else:
        command = [sys.executable, str(scripts / "run_evals.py"), "validate"]
    subprocess.run(command, check=True)


def add_closeout_commands(subparsers: argparse._SubParsersAction) -> None:
    closeout = subparsers.add_parser("closeout", help="Run bundled evidence-driven Closeout checks.")
    actions = closeout.add_subparsers(dest="action", required=True)
    audit = actions.add_parser("audit", help="Read-only six-plane project inventory.")
    audit.add_argument("--project", default=".")
    add_output(audit, ["markdown", "json"])
    audit.set_defaults(handler=handle_closeout)
    evals = actions.add_parser("evals", help="Validate bundled Closeout evaluation suite.")
    evals.set_defaults(handler=handle_closeout)


def handle_create(args: argparse.Namespace) -> None:
    result = skill_creation.run(args)
    if args.format == "json":
        json_print(result)
    else:
        skill_creation.emit_markdown(result)


def add_create_commands(subparsers: argparse._SubParsersAction) -> None:
    create = subparsers.add_parser("create", help="Plan Skill Development Kit creation without running it.")
    actions = create.add_subparsers(dest="action", required=True)
    plan = actions.add_parser("plan", help="Select a skill-creation method and verify a local kit source.")
    skill_creation.add_arguments(plan)
    plan.set_defaults(handler=handle_create)


def handle_feedback(args: argparse.Namespace) -> None:
    try:
        result = feedback_loop.run(args)
    except (feedback_loop.FeedbackError, agent_handoff.HandoffError) as exc:
        print(f"Skill Atlas feedback refused: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
    if args.format == "json":
        json_print(result)
    else:
        print(f"# Skill Atlas feedback\n\n- status: {result['status']}")
        if result.get("report"):
            print(f"- title: {result['report']['title']}")
        if result.get("issue_url"):
            print(f"- issue: {result['issue_url']}")


def add_feedback_commands(subparsers: argparse._SubParsersAction) -> None:
    feedback = subparsers.add_parser("feedback", help="Detect and report issues with permission gates.")
    feedback_loop.add_arguments(feedback)
    for action in feedback._subparsers._group_actions[0].choices.values():
        action.set_defaults(handler=handle_feedback)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Manage, discover, recommend, orchestrate, refresh markets, and monitor agent skills.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    add_start_command(subparsers)
    add_manage_commands(subparsers)
    add_install_command(subparsers)
    add_discover_commands(subparsers)
    add_recommend_commands(subparsers)
    add_orchestrate_commands(subparsers)
    add_monitor_commands(subparsers)
    add_market_commands(subparsers)
    add_agent_commands(subparsers)
    add_evidence_commands(subparsers)
    add_trust_commands(subparsers)
    add_security_commands(subparsers)
    add_quarantine_commands(subparsers)
    add_outcome_commands(subparsers)
    add_context_commands(subparsers)
    add_sync_commands(subparsers)
    add_agents_commands(subparsers)
    add_disk_commands(subparsers)
    add_project_commands(subparsers)
    add_task_commands(subparsers)
    add_message_commands(subparsers)
    add_provenance_commands(subparsers)
    add_handoff_advice_command(subparsers)
    add_feedback_commands(subparsers)
    add_closeout_commands(subparsers)
    add_create_commands(subparsers)
    return parser.parse_args(normalize_legacy_args(list(sys.argv[1:] if argv is None else argv)))


def main() -> None:
    args = parse_args()
    args.handler(args)


if __name__ == "__main__":
    main()
