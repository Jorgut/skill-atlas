# Web-agent handoff

Some agents — Grok Bot, Muse, Perplexity, Doubao web, and similar — cannot read a
local repository or install a Skill. They can still take a focused task through
a **manual handoff bundle**.

```bash
python3 scripts/skill_atlas.py checkpoint \
  --project . --task issue-28 --agent Codex \
  --summary "Completed the login flow" \
  --next-action "Review and implement the remaining validation" \
  --web-export .handoff/web \
  --include-diff
```

The bundle contains:

```text
.handoff/web/
  HANDOFF.md             # structured state, credential-free
  WEB_AGENT_PROMPT.md    # paste this into the web agent
  PROJECT_TREE.txt       # bounded top-level tree
  CHANGES.diff           # only with --include-diff
```

## Workflow

1. Start with a clean or explicitly recorded working tree.
2. Run `checkpoint` or `handoff` with `--web-export DIR`.
3. Open `WEB_AGENT_PROMPT.md` and copy it, plus the relevant diff or file
   excerpts, into the web agent.
4. Ask the web agent for a plan, a unified diff or exact file edits, and tests.
5. Bring the result back to a local agent or person.
6. Review the patch, apply it manually, run tests, then checkpoint again.

## Security

- `HANDOFF.md` never includes credentials.
- `--include-diff` is opt-in; review `CHANGES.diff` for secrets, private paths,
  tokens, or customer data before pasting it anywhere.
- The bundle does not include `.git`, `.agent-state`, caches, or unreviewed
  binary files.
- The prompt tells the web agent not to claim it edited or tested the local
  repository.
- Skill Atlas does not upload the bundle or call a web provider.

## Limits

Web-only agents remain manual. They cannot see live files, run the project,
verify their patch, or guarantee compatibility. A web handoff is a collaboration
aid, not runtime synchronization.
