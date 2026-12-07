# Handoff fixtures

Five disposable repositories that demonstrate what Skill Atlas can and cannot
verify. Each fixture is a real git repository with a recorded state and a
`SCENARIO.txt` describing the command to run and the expected result.

Nothing here uses private data, network access or real agent sessions.

## Build

```bash
python3 examples/handoff-fixture/build_fixtures.py --target /tmp/sa-fixtures
```

The builder prints the five paths. Re-running it into the same target overwrites
the repositories; use a fresh directory to keep two sets.

## Scenarios

| Fixture | What it shows |
|---|---|
| `success-clean` | A clean handoff verifies as `checkpoint-consistent` |
| `mismatch-after-edit` | Editing after the record returns `review-required` |
| `test-failure` | A failed test is recorded as failed, never as a pass |
| `insufficient-evidence` | No test result means `not-run`; a `passed` outcome without evidence is refused |
| `unsupported-agent` | A profile without the required tools yields `no-eligible-candidates` |

## Try one

```bash
cd /tmp/sa-fixtures/success-clean
python3 <skill-root>/scripts/skill_atlas.py resume --project . --task task-1
```

The fixtures are intended for onboarding and for comparing behaviour across
Skill Atlas versions. They are not a test suite for third-party agents; the real
relay evidence is in
[docs/relay-verification-2026-12-07.md](../../docs/relay-verification-2026-12-07.md).
