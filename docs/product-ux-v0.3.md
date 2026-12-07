# Product UX V0.3: Agent Environment Map

Experimental offline prototype, stacked on V0.2 Skill Library. No product version change. The CLI remains authoritative. Source: scripts/agent_environments.py, docs/agent-environments.md.

## Design system

Shared product.css: graphite #17191C, off-white #F1F0EB, Atlas blue #5686F5, dark surface #202328, border #353A42, muted #AFB6C2. 8px spacing base, 12px panel radius, system type, focus-visible outline, responsive wrapping navigation. Existing Matrix/Atlas/Orchestration marks are untouched. Existing page-specific CSS is retained for compatibility; this is an initial shared foundation rather than a full component library.

## Interaction

Workspace / Skills / Agents navigation, local JSON import, clear, source scope and generated timestamp, four reported summary values, search, evidence-level filter, relationship-type filter, scrollable SVG graph, keyboard-selectable nodes and equivalent button list, evidence details, separately listed installation copies and source limitations. No invented topology.

## Evidence mapping

Tool nodes are catalog records, including not-detected entries. Only reported existing roots, instruction entries, skill roots and project rules become path nodes. Edges retain the original source array and associated record. Candidate instructions and project rules use dashed edges; shared physical root membership comes only from shared_skill_roots and uses dashed edges. Existing path evidence never establishes runtime loading. Nonexistent paths do not become graph edges. Shared membership is not a tool-specific detection signal. Skill Atlas copies remain separate because the report does not prove runtime resolution for a particular tool.

A graph is a bounded view: at most 180 displayed nodes per column and 500 in the accessible list; narrow the filters for additional records. Summary values are reported, not independently verified. Imported snapshots are not authenticated or joined with other reports. Files may include sensitive paths. No network, persistence, shell execution or writes. CSP blocks connections; all imported strings are rendered as text.

## Validation

Real CLI scan from an isolated temporary synthetic home, two different versions of Skill Atlas, documented and candidate rules, project-scoped rule, shared root and missing paths. Test filters, keyboard selection, copy versions, rejected input, clear, responsive overflow, and network absence at 390 and 1440 px. Retain prior V0.1 and V0.2 tests. No native application, live agent monitoring or automatic orchestration.
