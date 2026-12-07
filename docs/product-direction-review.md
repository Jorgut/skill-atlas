# Product direction review — 2026-12-07

Decision: preserve the independent open-source Skill/CLI; validate an optional AI Agent Workspace Manager. Suspend further page expansion until a direct local data path and user demand are validated. Product UX V0.1–V0.4 draft PRs #68/#80/#84/#85 passed their recorded CI; none is merged. Do not change the MIT license, brand masters, or product version.

## Competitive evidence (public README review, not runtime comparison)

- CC Switch (https://github.com/farion1231/cc-switch): provider switching and centralized MCP, prompts and skill management, including install/update/sync.
- Skill Deck (https://github.com/Hccake/skill-deck): discovery, installation and global/project skill associations.
- Skills Manager Desktop (https://github.com/SCwy0207/skills-manager-desktop): local skill inventory, duplicate names, broken links and session search.
- Orchestrator (https://github.com/OrchestratorInc/agent-orchestrator): task/agent/worktree workspace and execution supervision.

Generic skill inventory, synchronization, GUI and orchestration are not unique. Hypothesis: differentiate by actionable evidence of environment integrity, project document divergence, copy identity, Git readiness and receipt-based handoff. Validate against competitors' actual runtime before claiming exclusivity. No market size or willingness-to-pay claim.

## Technical decision: local bridge first

Reuse the real Python CLI rather than reimplementing audit logic in a browser. This experiment binds only to 127.0.0.1 on an ephemeral port. User selects home/project at startup, opens a session-specific fragment URL, and explicitly clicks Collect. Fixed command allowlist: agents scan, projects audit, sync summary. No agent dispatch, credential reads by the bridge, write commands, network fetch of remote repos, background monitor, persistence, or telemetry. CLI inherits host environment; --home is not a sandbox and CLI may honor documented home overrides and PATH. Project audit scope is one explicit project in this slice. The browser renders output as text, not HTML. Authorization uses random session token, exact Host and Origin checks, zero-body POST, no CORS, CSP, no-store, no framing. Token stays in memory after removal of fragment. Stop the process after use. This is not hardened production IPC: same-user malicious processes, compromised browsers, sensitive stdout, output capture before size check, sequential blocking scans, timeouts and stale observations remain limitations.

Run from a trusted checkout:
```sh
python3 prototypes/product-ux/local_bridge.py --home "$HOME" --project /absolute/project/path
```
Open the printed URL. Click Collect local evidence. Ctrl+C stops service. No browser launch or scan is automatic. Results are real CLI JSON, not hand-authored demo data.

## Validation and product gates

1. Real CLI synthetic isolated fixture: successful three reports, explicit collection, invalid token/Host/Origin, disallowed method/path/body, no data in initial HTML, clear, no remote browser requests. Retain all UX tests.
2. Real-device trial with user-selected project and home. Measure time to identify a copy conflict, document divergence and handoff-ready state against CLI and existing tools. Record errors/false positives and whether manual JSON export is eliminated.
3. Interview 5–8 multi-agent developers; observe actual recent incidents rather than solicit feature wishlist. Prototype task success target >=80% (proposed target, not measured), median time reduction >=30% vs baseline, no false runtime claims or unauthorized writes. Seek at least 3 repeat users over two weeks before native app investment. Test willingness to pay separately; no invented revenue.
4. Choose local Web vs Tauri vs native macOS only after bridge/device evidence. Tauri/native IPC must retain explicit scope and fixed operations. No paid release or migration yet.
5. Atlas Engine remains separate prospective execution boundary; its main README was unavailable (empty repo returned by connector). Do not invent integration contracts. Handoff and automated execution require separate permission gates.

The bridge is an independent experimental page, not yet connected to the four existing UX pages. Next integrate validated reports into reusable UI with explicit per-report scope/freshness; no new dashboard sections before gate 1.
