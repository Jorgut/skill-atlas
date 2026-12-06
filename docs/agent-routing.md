# Agent routing

Agent routing is a **read-only suggestion** from a user-maintained profile. It
does not log in to another provider, switch accounts, verify a quota, or start an
agent.

Create `~/.config/skill-atlas/routing.json`:

```json
{
  "agents": [
    {
      "id": "codex",
      "name": "Codex",
      "mode": "paid",
      "capabilities": ["code", "review"],
      "priority": 1,
      "quota": {"state": "exhausted", "reset_at": "2026-12-07T09:00:00+05:00"}
    },
    {
      "id": "opencode",
      "name": "OpenCode",
      "mode": "free",
      "capabilities": ["code"],
      "priority": 2,
      "quota": {"state": "available"}
    },
    {
      "id": "claude-code",
      "name": "Claude Code",
      "mode": "paid",
      "capabilities": ["code", "review"],
      "priority": 3,
      "quota": {"state": "available"}
    }
  ]
}
```

Fields:

| Field | Meaning |
|---|---|
| `id` | Stable lowercase agent id |
| `name` | Display name |
| `mode` | `paid`, `free`, or `unknown`; a user label, not a quality claim |
| `capabilities` | Free-form labels such as `code`, `review`, `design`, `research` |
| `priority` | Lower is preferred when availability is equal |
| `quota.state` | `available`, `exhausted`, or `unknown` |
| `quota.reset_at` | Optional ISO 8601 time; an exhausted agent becomes available after it |

## Commands

```bash
# Suggest an available agent for a coding task
python3 scripts/skill_atlas.py agents route --capability code

# Mark the current agent and see what to switch to
python3 scripts/skill_atlas.py agents route --capability code --current codex

# Use a specific routing file
python3 scripts/skill_atlas.py agents route --routing-file ./routing.json --capability code
```

The output contains:

- `suggested`: the highest-ranked available profile;
- `ranked`: all available profiles;
- `exhausted`: profiles excluded by quota state;
- `missing_capability`: profiles that do not declare a required capability;
- `notes`: explicit limitations.

## What routing does not do

- It does not fetch provider quota or billing data.
- It does not store API keys, cookies, or account credentials.
- It does not launch or authenticate an agent.
- `free` is a user label; it does not imply unlimited use, quality, or
  permission to bypass provider limits.
- A routing suggestion is not a test result or a guarantee that the next agent
  loaded the project rules.
