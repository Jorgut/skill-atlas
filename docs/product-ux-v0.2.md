# Product UX V0.2: Skill Library

Experimental, local-file-only extension to V0.1 Matrix. Existing CLI remains authoritative. The source contract was checked against scripts/skill_atlas.py handle_manage/manage_plan and scripts/audit_skills.py SkillRecord/emit_json. Inventory is an unversioned array of SkillRecord objects, not a schema_version object. An empty array is valid only in the explicitly selected inventory input. Scan/status are indistinguishable from shape alone. Report source filename is not proof of origin or freshness.

## Workflow

1. Run `python3 scripts/skill_atlas.py manage scan --format json > skills.json` locally, optionally passing explicit --root values.
2. Open prototypes/product-ux/skill-library.html from a local checkout and select skills.json.
3. Inspect counts, filter by name/path/description, root class, maintenance, update status, same-name entries or symlinks. Expand a record to see reported path, hashes, upstream and notes.
4. Optionally run `python3 scripts/skill_atlas.py manage dedupe --format json > dedupe.json` and import it into the separate plan input. This plan reports resolved physical targets independently. Never infer distinct physical copies from repeated names or hashes. Snapshots may come from different scopes; no implicit joining.
5. Clear evidence before sharing the screen. Keep real exports out of Git.

## Safety

No shell execution, network, storage, install, update, delete, link or automatic plan application. No upstream URL becomes a clickable navigation. Untrusted input is text-only. CLI --check-upstream may access upstream; the viewer does not request or perform that action. Raw paths may be sensitive. No product version bump, website change, desktop shell or engine integration.

## Acceptance

CLI-generated synthetic fixture inventory, repeated physical name and symlink, dedupe-plan contract, empty inventory, unsupported input retaining prior evidence, filters, details, clear and no remote requests at 390/1440px. Existing V0.1 tests remain unchanged and must pass. Browser CI required before any merge.
