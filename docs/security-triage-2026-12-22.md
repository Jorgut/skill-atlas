# Unsafe-verdict triage — first pass (2026-12-22)

Source: the v5 `security audit` report of 2026-12-22:
`/Users/aj/Documents/ChatGPT/Github Maintenance/skill-atlas-security-self-check-2026-12-22-v5.json`.
This is a first pass, not a complete review. Verdicts are **static signals**, not
proof of malicious intent; none of these candidates was executed for this pass.

**Follow-up applied the same day:** five rule definitions were tightened from this
triage (documentation/guidance context, temporary-directory cleanup, and the
destructive-rm flag parser). Re-running the audit over the same 700 shared
directories moved 37 unsafe verdicts to review-needed: unsafe 61 → 24
(44 → 16 distinct digests), review-needed 272 → 310, safe 374 → 376. No
safe → unsafe change. See "Rule precision follow-up" at the end of this page.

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
| origin `3ad2233c` | curl-pipe-shell | `curl -fsSL https://downloads.cursor.com/origin/install.sh | sh` | real install instruction, not obviously false; needs source review |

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

Re-run (v7 JSON):
**unsafe 24, review-needed 310, safe 376** over 710 current directories
(16 unique unsafe digests). On the 700 directories shared with v5:
37 unsafe → review-needed, 24 unsafe → unsafe, 0 safe → unsafe. The
inventory also changed by ten new/seven removed plugin-cache directories;
these are unrelated version updates and were not part of the rule comparison.

The result is a precision improvement, not a safety clearance: the 24 remaining
unsafe verdicts still need source review, and lowering Markdown matches to
review-needed can hide a real prompt-level attack as a review item. Re-check the
remaining 24 before treating the number as improved coverage.
