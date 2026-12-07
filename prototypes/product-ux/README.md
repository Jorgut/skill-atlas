# Evidence Workspace V0.1

Open index.html directly in a browser from a local checkout. The prototype requires no server or network. The default state has no evidence.

To generate isolated demonstration data from the actual repository CLI:

```sh
python3 prototypes/product-ux/generate_fixture.py /tmp/skill-atlas-ux-fixture
```

Select the generated agents.json, projects.json, sync.json and inbox.json with the file chooser. The generated reports describe a temporary synthetic test environment, not your machine.

For personal use, export individual read-only CLI results to local files (do not commit them):

```sh
python3 scripts/skill_atlas.py agents scan --project . --format json > agents.json
python3 scripts/skill_atlas.py projects audit --project . --format json > projects.json
python3 scripts/skill_atlas.py sync summary --project . --format json > sync.json
python3 scripts/skill_atlas.py message inbox --project . --task issue-28 --agent Codex --format json > inbox.json
```

Replace the task and agent names for your actual inbox. No file is uploaded; clear the viewer before sharing the screen. The source filename is not a proof of origin. See docs/product-ux-v0.1.md.
