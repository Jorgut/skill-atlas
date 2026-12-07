# Product UX V0.4 — Project Workspace

Experimental offline prototype stacked on V0.3. Existing product version and CLI unchanged. Reuses product.css, navigation, original Atlas mark, and copyright footer.

## Data and interactions

- Import projects audit --format json schema v1, including project records, duplicate groups, nested pairs, recommendations, scope, warnings and limitations.
- Import multiple sync summary --format json snapshots separately. Association requires exact equality of reported project paths, never basename or remote matching. Latest imported report replaces that exact path; no freshness or same-machine claim.
- Search by project name/path; filter duplicate candidates, divergent groups, and projects with exact-path summary. Expand project and group details. Display full document hashes when provided and group-level prefixes as prefixes.
- Matching remote and matching directory name are distinct heuristics. Hash divergence proves difference only, not authority. Canonical candidates are advisory and require explicit confirmation. No file contents, merge, deletion, checkout, commit, push, fetch, or automated actions.
- Empty, invalid and unimported states are distinct. Imported strings are text only. No network, persistence or shell execution; CSP blocks connections. Reports can contain sensitive paths and remote URLs, and must not be committed or publicly shared.

## Acceptance

Real CLI fixtures from isolated temporary Git checkouts. Verify stronger and weaker grouping, divergent/identical document evidence, exact-path sync matching, unmatched summaries, filtering, keyboard disclosure, clear, rejected reports, mobile and desktop overflow, absence of network requests. Preserve V0.1–V0.3 regression. No runtime authority or product release claimed.
