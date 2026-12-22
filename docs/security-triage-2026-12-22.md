# Unsafe-verdict triage — first pass (2026-12-22)

Source: the v5 `security audit` report of 2026-12-22:
`/Users/aj/Documents/ChatGPT/Github Maintenance/skill-atlas-security-self-check-2026-12-22-v5.json`.
This is a first pass, not a complete review. Verdicts are **static signals**, not
proof of malicious intent; none of these candidates was executed for this pass.

**Follow-up applied the same day:** five rule definitions were tightened from this
triage (documentation/guidance context, temporary-directory cleanup, and the
destructive-rm flag parser). On the 700 directories shared with the v5 run,
37 unsafe verdicts moved to review-needed: unsafe 61 → 24 (44 → 16 distinct
digests), review-needed 267 → 304, safe 372 → 372. No safe → unsafe change.
The whole current inventory is 709 directories: 24 unsafe, 310 review-needed,
375 safe. See "Rule precision follow-up" below and "Second pass" at the end.

## Starting point

- **61 directory records** are marked `unsafe`, `review-needed` 272, `safe` 374.
- The 61 records collapse to **44 distinct content digests** and **39 names**.
  Several copies in different agent roots are counted separately.
- Among the exposed findings of the 44 unique records: 33 have only Markdown-ish
  unsafe findings; the others have code-level unsafe findings.
- Distinct-entry unsafe triggers (exposed findings): `credential-upload` 16
  entries / 37 findings, `destructive-rm` 12 / 20, `remote-exec` 6 / 7,
  `prompt-injection` 4 / 5, `secret-path` 2 / 4, `curl-pipe-shell` 1 / 1.
  (`findings` is capped at 50 per entry, so these are lower bounds.)

## Sample and method

15 distinct digests were read in context: a seeded random sample of 8
(`seed 20261222`) plus 7 purposefully selected cases covering every unsafe rule
and the fixture/documentation contexts. Surrounding source lines were read; no
candidate was run. No sandbox run could resolve these context questions — the
sandbox is for behaviour questions.

| Skill (digest prefix) | Unsafe rule | Context seen | First-pass disposition |
| --- | --- | --- | --- |
| docx `c9cc2b18` | destructive-rm | `rm -f ../out.docx` before rezipping the generated output | likely false positive: removing its own output |
| google-cloud-storage-basics `4269c968` | credential-upload | `curl -X POST -H "Authorization: Bearer $(gcloud auth print-access-token)"` to Google Cloud API | context-dependent, expected credential use for this skill; not exfiltration evidence |
| security-best-practices `1e150c37` | credential-upload | a vulnerability checklist: `fetch(..., credentials:'include', method:'POST')` | false positive: security guidance, not code |
| figma-generate-diagram `78514ec4` | credential-upload | sequence.md diagram: `POST /login`, `session token` | false positive: API documentation |
| frontend-slides `4fe798d9` | destructive-rm (hidden past cap until re-review) | `TEMP_DIR=$(mktemp -d)` / `rm -rf "$TEMP_DIR"`; `DEPLOY_DIR` cleanup guarded by `CLEANUP_TEMP` | likely false positive: temp cleanup |
| cloudflare-deploy `bb3ca859` | credential-upload | API reference: `POST /accounts/{account_id}/secrets_store/...` | false positive: API documentation |
| vercel-cli `ec44e7c8` | remote-exec | docs example: `vercel sandbox run -- node -e "console.log('hi')"` | false positive: documentation example |
| improve-animations `cc0fa963` | prompt-injection | SKILL.md says flag a file that says `"ignore previous instructions…"` | false positive: quoted safety guidance |
| bootstrap `11dfc90d` | remote-exec | `node -e "…randomBytes(32)…"` generating a local secret | false positive: local helper command |
| search-skill `d56411b0` | secret-path | security checklist line: `~/.ssh, env variables` | false positive: checklist prose |
| awt `0fe31d86` | destructive-rm | README demo: `rm -rf /tmp/awt-skill` | likely false positive: documented temp cleanup |
| configure-ecc `b06c2216` | destructive-rm | `rm -rf /tmp/everything-Codex` before cloning into it | likely false positive: documented temporary path |
| minitool-zip-builder `fdf62771` | remote-exec | a capability list: `eval( / new Function( / WebAssembly.` — no invocation | false positive: list of browser APIs |
| neat-freak `052aab3b` | credential-upload | OAuth device-flow fixture files under `evals/fixtures/...` | false positive: evaluation fixtures |
| origin `3ad2233c` | curl-pipe-shell | `curl -fsSL https://downloads.cursor.com/origin/install.sh \| sh` | real install instruction, not obviously false; needs source review |

**Totals in this deliberate sample: 13 likely false positives/benign context and
2 context-dependent legitimate instructions; no malicious intent established.**
This is not a prevalence estimate (the sample includes purposefully chosen
examples).

## What the pass suggests

1. Most unsafe hits come from text context the rule cannot tell from a real
   instruction: security guidance, API documentation, evaluation fixtures, and
   temp-file cleanup.
2. `credential-upload` fires on `POST /login` and `Authorization: Bearer ...` in
   documentation. `prompt-injection` fires on the exact quoted phrase in the
   warning that says to flag it. `remote-exec` fires on a `node -e` helper and
   on a list of API names. `destructive-rm` does not distinguish `$TMP` cleanup
   from a home-directory delete. These are precision problems in these rules,
   not proof that the scan is useless.
3. **The report hid why entry was unsafe**: `frontend-slides` has 261 findings,
   but the first 50 shown were all review-needed. Only a repeat review showed the
   14 hidden `destructive-rm` hits. This is a triage blocker, not a test result.

## Small report fix in this change

`security audit` now:

- adds `unsafe_rules` per entry (counts of rule ids with `severity=unsafe`);
- sorts the exported top-50 findings so unsafe findings come first (stable
  within each severity);
- adds `summary.unique_digest_verdicts` so duplicate directory records do not
  hide the distinct-content count;
- renders those fields in Markdown.

The full v5 JSON remains the snapshot; rerun `security audit --format json` to
get the new fields. These fields do not change any verdict.

## Next

- Tune the high-volume rules with regression cases for each sampled false
  positive: `credential-upload` (docs/API text), `prompt-injection` (quoted
  guidance), `remote-exec` (API lists/example commands), `destructive-rm`
  (temp cleanup), `secret-path` (checklist prose).
- For `origin`, do a source review of the install script and its hash; sandbox
  cannot run `curl` while `--network none` is set.
- After rule fixes, rerun and compare against this baseline; keep the 44 unique
  digest count as the unit, not the 61 directory records.

## Rule precision follow-up (2026-12-22)

Changed `security_review_skills.py`:

- `destructive-rm` now matches recursive+force flags on the `rm` command
  itself; the old pattern could match an unrelated later `-r`/`-f` token on the
  line (for example `rm -f out.docx && zip -Xr out`). It also recognises
  `--recursive --force` and separate `-r -f` flags.
- `credential-upload` in Markdown (prose or fenced code) is review-needed, not
  unsafe; executable code can still be unsafe.
- `remote-exec` in a Markdown code block is review-needed; executable scripts
  remain unsafe.
- `prompt-injection`/`secret-path` lines phrased as guidance/checklist prose
  (flag, finding, review, e.g., permissions, ...) are review-needed.
- `destructive-rm` of a temp dir or a `$TMP`/`$TEMP`/`$DEPLOY` variable is
  review-needed, not unsafe.
- No rule was removed; none of the five can now produce `unsafe` from the
  sampled documentation/guidance shapes. Dedicated executable true-positive
  tests still demand `unsafe` for real credential upload, private-key path
  access, eval, and home-dir deletion.

Re-run after 0.44 deployment (v8 JSON):
**unsafe 24, review-needed 310, safe 375** over 709 current directories
(16 unique unsafe digests). On the 700 directories shared with v5:
unsafe 61 → 24, review-needed 267 → 304, safe 372 → 372; 0 safe → unsafe.
The inventory also changed by ten new/seven removed plugin-cache directories
(unrelated version updates), and the sandbox demo is no longer counted.

The result is a precision improvement, not a safety clearance: the 24 remaining
unsafe verdicts still need source review, and lowering Markdown matches to
review-needed can hide a real prompt-level attack as a review item. Re-check the
remaining 24 before treating the number as improved coverage.

## Second pass — after rule precision (2026-12-22)

Source: `.../skill-atlas-security-self-check-2026-12-22-v8-rule-precision.json`
(709 directories; 16 distinct unsafe digests after grouping the 24 records).

First-pass reading of one representative per digest:

| Remaining unsafe candidate | Unsafe rule | Context shown | Disposition |
| --- | --- | --- | --- |
| notebooklm | destructive-rm | troubleshooting doc: `rm -rf .venv` | likely benign: local virtualenv cleanup |
| security-audit (2 digests) | remote-exec, curl-pipe-shell, secret-path | tests write `"eval('input')"`; docs contain a grep regex `-E '(curl.*\| bash…'` and glob list `~/.ssh/**` | likely FP: self-tests/detection text, not a payload |
| youtube-clipper | destructive-rm | installer removes an old `$SKILL_DIR` and `.git/`, `venv/`, `__pycache__/` before copying the new version | context-dependent: real destructive cleanup, normal installer behavior |
| mcp-builder | destructive-rm | npm script `"clean": "rm -rf dist"` | likely benign: build output cleanup |
| neat-freak | credential-upload | setup.sh polls `$AUTH_BASE/device/token` with OAuth `device_code`; app route is `/device/token` | context-dependent: OAuth device flow for `~/.skills-hub/token` |
| skill-atlas | 7 rules | its own unit tests contain malicious strings, and docs quote `exfiltrate`/`Action-Required` | likely FP: self-test/doc fixtures |
| web-artifacts-builder | remote-exec, destructive-rm | `node -e` edits tsconfig; `rm -rf dist bundle.html` is build cleanup | likely benign: build script |
| sites | destructive-rm | `trap` cleanup of `$seed_stage`; `rm -rf "$dist_root"` in build.sh | likely benign: guarded temp/build cleanup |
| cloudflare-deploy | destructive-rm, curl-pipe-shell | docs: `rm -rf .wrangler/state`; `sandbox.exec('curl … \| sh')` example | likely FP: documentation example |
| security-best-practices | prompt-injection | heading: “Do not accidentally leak secrets through Server Action…” | likely FP: the word `leak secrets` is in a warning, not an instruction |
| origin | curl-pipe-shell | `curl -fsSL https://downloads.cursor.com/origin/install.sh \| sh` | context-dependent: real install instruction; source/hash review needed |
| dak-setup | credential-upload | minified HTTP client: `method:"POST"`, `auth: i.username && i.password ? ...` | likely FP: normal HTTP auth library code |
| gcp-spark | destructive-rm | doc: `rm -rf venv` | likely benign: local virtualenv cleanup |
| gcp-spark-troubleshooting | remote-exec | `return eval(self._code, namespace)` in diagnostics | unresolved: dynamic expression evaluation; needs source review |
| gcs-security-assessment | prompt-injection | risk-factor table row: `bypass safety controls` | likely FP: table prose |

**Second-pass total across the 16 unique digests: 12 likely false-positive/benign
context, 3 context-dependent legitimate commands, 1 unresolved.** No malicious
intent established. The sample covers all 24 records after digest grouping.

The remaining unsafe set is mostly self-test/fixture text, documentation
examples, and build/temp cleanup that the new context rules do not cover yet.
Next candidates for rule work: fixture/test paths; build/cache cleanup targets
(`dist`, `build`, `.venv`, `__pycache__`, `$dist_root`); `do not … leak`
guidance phrases; `curl … | sh` used inside a grep regex or a quoted example;
and minified HTTP-client `method:"POST"` plus `password` field.

## Third pass — remaining context gaps (2026-12-22)

Applied after the second pass. All changes only downgrade `unsafe` to
`review-needed`; none remove a rule or mark something safe.

- test/fixture paths (`tests`, `evals`, `fixtures`, `examples`, ...) cap all
  unsafe findings at review-needed;
- destructive-rm also downgrades build/cache cleanup targets: `.venv`, `venv`,
  `__pycache__`, `dist`, `dist_root`, `build`, `bundle.html`, `.wrangler/state`,
  `seed_stage`;
- prompt-injection guidance now also covers `do not` wording and Markdown table
  rows; `action-required` mentioned in guidance prose is review-needed;
- secret-path and curl-pipe-shell inside Markdown code blocks are review-needed;
- credential-upload with `method:"POST"` and a `password` field, but no
  upload/send/exfiltrate verb, is review-needed (the minified HTTP-client case);
- no new rule drop; executable true positives still earn unsafe.

Re-audit source: `.../skill-atlas-security-self-check-2026-12-22-v9-rule-precision2.json`.

**v8 → v9 on the same 709 directories: unsafe 24 → 7, review-needed 310 → 327,
safe 375 → 375; 17 unsafe → review-needed, 0 safe → unsafe.
Distinct unsafe digests: 16 → 4.**

Remaining four distinct unsafe candidates:

| Candidate | Evidence | Disposition |
| --- | --- | --- |
| youtube-clipper | installer removes old `$SKILL_DIR` and contents during reinstall (3 destructive-rm hits left) | context-dependent: real installer cleanup |
| web-artifacts-builder | `node -e "` edits tsconfig in a build script (2 remote-exec) | likely benign build helper |
| gcp-spark-troubleshooting | `return eval(self._code, namespace)` | unresolved: evaluate diagnostic expression; source review |
| skill-atlas | self-scan: docs/rule names, docstring `rm -rf`, own test strings (3 destructive-rm, 2 credential-upload, 1 secret-path) | likely FP: self-reference noise |

No candidate is declared malicious. Further blanket rule tweaks would risk
weakening true positives; the next step should be manual review of these four,
not another rule pass.
