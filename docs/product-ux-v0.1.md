# Skill Atlas Product UX V0.1 — Evidence Workspace

Status: experimental design and prototype; not a product release. Baseline: main, skill.json 0.21.0-beta. The frozen visual identity remains unchanged.

## Product decision

Build a local, read-only evidence viewer before any desktop application or live orchestration. The existing CLI remains the source of evidence. A portable offline HTML prototype accepts explicitly selected CLI JSON files, does not execute commands, does not contact the network, and does not persist imported data. This is a first slice, not a replacement for the CLI.

| Navigation mode | Existing evidence | UI semantics |
|---|---|---|
| Matrix (B06.01) | agents scan --format json | tool-specific evidence, skill roots, version mismatch |
| Atlas (B06.05) | projects audit --format json | project groups and document hash divergence; recommendations are proposals |
| Orchestration (B06.06) | sync summary and message inbox --format json | handoff readiness and local receipts, not live execution |

The three marks describe navigation domains only. No animation indicates scanning, dispatch, completion, agent loading or health. Unknown, missing, invalid and empty results are distinct. A scan reports file evidence, not runtime behavior; a queued message is not delivered; hashes are not authority; cached Git refs may be stale.

## User journeys

1. Export a report from the CLI and open the viewer locally.
2. Choose files explicitly. Verify their type, source filename and scope; inspect reported counts and details.
3. Filter evidence, review limitations, and copy command examples manually.
4. Inspect sync and inbox snapshots separately. Never execute a suggested action in this prototype.
5. Clear all imported evidence when done.

## Data contract and privacy

Use documented v1 scan/audit shapes and the current sync summary/inbox result signatures. Reject unsupported or ambiguous reports. No guessed counts or synthetic live status. Render all imported strings as text, never HTML. No remote fonts, libraries, fetch, analytics, localStorage, uploads or automated write actions. Files may contain sensitive paths, remotes and handoff summaries: do not commit real exports. The viewer only shows selected fields and is intended for the user's own trusted browser. This prototype does not authenticate the provenance or freshness of imported JSON.

## Technical boundary

CLI: existing read-only collection; separate explicit permission-gated changes remain in CLI.
Offline web: file import, navigation, filtering and evidence display.
Desktop: future option only after real UX validation; no privileged bridge yet.
Atlas Engine: separate prospective integration boundary. Its remote README could not be fetched (empty repository reported); do not assert an implemented API, task queue or provider adapter. Skill Atlas stage-2 automatic orchestration remains unimplemented per the multi-agent-development guide.

## Acceptance

- Real CLI-produced fixture exports from an isolated temporary home and Git checkout, never user machine data.
- Three views, empty/invalid report behavior, source identification, filter and clear.
- No network calls or automatic writes in viewer.
- CLI fixture generator and browser validation script; validate at 390 and 1440 px.
- Next: evidence detail drill-down, accessibility audit, multi-report scope conflicts, schema evolution, real user tests, then choose desktop shell or local server. No product version bump or deployment from this prototype.
