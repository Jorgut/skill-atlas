# Iteration log

Last updated: 2026-12-22
Current release: **0.47.0-beta**
Source checkout: `/Users/aj/Jorgut-skills/skill-atlas`
Deployment copy: `~/.cc-switch/skills/skill-atlas`

This is a working log for humans and agents. Git/PRs remain the source of
truth; this page records why the recent slices happened and what is still
open.

## Recent timeline

| Version | PR | What changed | Evidence / lesson |
|---|---|---|---|
| 0.14.0 | #33, #34 | `start` first-run guide; GitHub/site intros refreshed | A skill cannot pop UI; an explicit tour is the honest equivalent |
| 0.15.0 | #36 | Optional macOS menu-bar helper | Requests were dominated by "notifications never appeared" |
| 0.15.1 | #37 | Helper shows file-access errors instead of silent clean | Python child process was the TCC-responsible process |
| 0.16.0 | #38 | `sync summary`, `--dirty-min-files`, helper dirty threshold 20 | End-of-block summary is lower noise than per-turn alerts |
| 0.16.1 | #40 | Helper rewritten to read Git directly in Swift | Removes Python/TCC dependency; Full Disk Access still needed |
| 0.16.2 | #41 | Floating badge + Dock fallback | Menu bar and Dock are hidden by full-screen apps |
| 0.16.3 | #42 | Clickable/legible floating badge | Non-activating HUD panel was washed out and unclickable |
| 0.16.4 | #43 | `Later` dismiss + no-upstream hint | Alert had only OK |
| 0.16.5 | #44 | Normal closable summary window | NSAlert did not dismiss reliably on this machine |
| 0.17.0 | #53 | User-defined Agent catalogs | A fixed tool list could not cover private or new agents |
| 0.18.0 | #54 | Portable handoff export and read-only agent routing advice | A handoff has to stay readable outside the CLI |
| 0.19.0 | #55 | Advisory task leases | Two agents could unknowingly start the same task |
| 0.20.0 | #56 | Manual web-agent handoff bundle | Web-only agents cannot read a local working tree |
| 0.20.1 | #57, #59 | Lease status reporting; exports excluded from checkpoint state | Generated exports polluted the next snapshot |
| 0.20.1 | #58 | Test evidence bound to a snapshot; valid / stale / unbound / not-run states | A "passed" claim outlived the code it described |
| 0.20.1 | #60 | Automated cross-agent relay workflow test | The relay path had no end-to-end test |
| 0.20.1 | #61 | Visual identity V1, localized brand portal, browser acceptance | Brand was still a draft |
| 0.20.1 | #64 | Cross-worktree `resume` | State is per worktree, so a receiver found nothing |
| 0.21.0 | #52, #58, #64, #65 | Checkpoint schema v2, test evidence binding, cross-worktree resume, log refresh | Version label finally matches the schema change |
| 0.22.0 | #71 | `trust pin/list/verify`: digest pins with a file map | Content identity can be rechecked without keeping content |
| 0.22.0 | #73 | Differential security review for pinned skills | A change is reviewed as a finding delta, not from scratch |
| 0.22.0 | #74 | Approval state, revoke and re-approve | A digest change needed somewhere to record "no longer trusted" |
| 0.22.0 | #75 | Publisher identity and runtime boundary research | A digest proves content, not who published it or whether it is safe |
| 0.23.0 | #77 | `outcome record/list/show/summary`: evidence-linked skill/model results | A passing test is not a successful task; the fields stay separate |
| 0.23.0 | #78 | Observed outcomes feed `handoff advise` under the same 5-trial / 90-day gate | Recorded results can inform a recommendation without becoming a leaderboard |
| 0.23.0 | #79 | `context budget/record/report`: handoff cost and rescan ratio | Measures declared cost; never reads sessions, never claims provider tokens |
| 0.23.0 | #81 | Compatibility matrix, five-minute onboarding, five disposable fixtures | A file existing is not loading; a verified handoff is not proof of loading |
| 0.24.0 | #88 | Author provenance for agent-written files | Agent-written records can carry who and what produced them |
| 0.24.0 | #89, #90 | Instruction loading probe; Codex and OpenCode 3/3 verified | A file existing is not loading; three runs are needed to claim it |
| 0.24.0 | #91 | Claude Code loading probe blocked by account access | No subscription, OAuth cannot refresh; stays not measured |
| 0.24.0 | #92 | Critical facts and recall probe | Cost is measured; retention needs a restatement, marked by an evaluator |
| 0.25.0 | #94 | `trust admit` / `trust withdraw`: record a person's admission of an approved digest | Admission is a record only; no install or execution |
| 0.26.0 | #96 | Campaign red-flag scanner (install-time directives, encoded/compressed exec chain, vendored loader), `security audit` self-check, pin covers `node_modules` | Structural signals only; no sandbox; `safe` is not proof of safety |
| 0.27.0 | #98 | Source ledger and static permission sheet in `security audit` | Local observations and heuristics; install counts are never used |
| 0.28.0 | #100 | `security diff`: file, finding and permission diff gate before applying an update | Read-only with confirmation required; never applies a silent update |
| 0.29.0 | #102 | `quarantine add/list/show/approve/reject`: stage a candidate before it enters a skill root | Requires explicit confirmation; no download; digest re-check on approve |
| 0.30.0 | #104 | Local IOC feed import (`security ioc import/list`) and matching in `security audit` | Local only; no upload; a hit is a review prompt, not proof |
| 0.31.0 | #106 | `trust pin/approve --commit --tag` provenance and offline Git `%G?` signature status in verify | Local git trust only; no fetch; signature is not safety |
| 0.32.0 | #108 | Declared `permissions.json` and static undeclared/unused comparison; permission-fence design note | Detection only; declarations are claims and are not enforced |
| 0.33.0 | #110 | Anonymous reputation export/import, reputation annotations, hash stability; Skill Atlas's own permissions.json | Local, voluntary files; no upload, no ranking; imports are unverified claims |
| 0.34.0 | #113 | Base64 decode alone is review-needed; unsafe only with the same-file decode + exec chain (imagegen false-positive review) | Still catches the campaign chain; single base64 is a review prompt |
| 0.35.0 | #115 | Origin classification (codex-system / vendor-import / plugin-cache / loadable / other) and refreshed 0.34 self-check | Directory-class hint, not proof of who installed |
| 0.36.0 | #117 | Split screen/clipboard access out of credential-store-target (screenshot skill review) | screen-or-clipboard-access is review-needed, not a credential store |
| 0.37.0 | #119 | Pre-install workflow at the top of SKILL.md and `security audit --changes` snapshot deltas | Pure-skill reminder, not host enforcement; --changes needs a saved baseline |
| 0.38.0 | #123 | Signal Desk homepage redesign: terminal security-audit hero, trust-ledger sections, dark blue/lime system; README hero no longer a city map | The Singapore Marina Bay map did not match a local skill trust ledger; the new hero is built from the product itself |
| 0.39.0 | #125 | Homepage Trust Gate animation embedded on the Signal Desk site in all three locales; 14.2 s interactive review → quarantine → confirm → pin → watch flow (iframe, ?lang, height postMessage) | Corrected v1 logic: documented quarantine flags, verdict stays review-needed, baseline before --changes, unsafe refused |
| 0.40.0 | #127 | Host hook guard proof of concept: optional Codex/Claude Code PreToolUse adapter that denies common writes into skill roots; warn/block modes; docs + 17 tests | Not installed by default; a guardrail, not a sandbox or complete enforcement boundary; synthetic contract tests only |
| 0.41.0 | #130 | Explicit Docker sandbox trial pilot: `security sandbox plan` / `run`, network none, read-only candidate, tmpfs work, limits, local stdout/stderr record; Codex E2E evidence doc #129 | First real harmless trial passed (exit 0; network and candidate write blocked); not a VM, no syscall tracing, not proof of safety |
| 0.42.0 | #132 | Optional `--trace` syscall observation in the sandbox trial: strace wrapper, separate trace channel + summary, observer Dockerfile; first trace run showed connect to 1.1.1.1:80 = ENETUNREACH | Partial evidence only: selected syscalls, no packet capture, strace detectable, not proof of safety |
| 0.43.0 | #134 | First-pass triage of the 61 unsafe verdicts (44 distinct digests); audit exposes `unsafe_rules`, `unique_digest_verdicts`, and sorts top-50 findings unsafe-first | 15 sampled candidates: 13 likely FP/benign context, 2 context-dependent; no malicious intent established; triage is not a prevalence estimate |
| 0.44.0 | #136 | Precision fixes for five unsafe rules (destructive-rm flag parser; Markdown context downgrades for credential-upload/remote-exec/prompt-injection/secret-path); sandbox demo no longer a counted skill | Re-audit on 700 shared dirs: unsafe 61→24, review-needed 272→310, safe 374→376, 0 safe→unsafe. Precision improvement, not a safety clearance |
| 0.45.0 | #139 | Third precision pass: fixture paths, build/cache rm targets, guidance/table wording, Markdown code curl/secret patterns, minified HTTP client | v8→v9: unsafe 24→7 (16→4 distinct digests), review-needed 310→327, safe 375→375, 0 safe→unsafe. Four manual-review candidates remain |
| 0.46.0 | #141 | Plain-language `security explain` verdict card (`--lang en/zh`, `--details`); maps rule findings to everyday consequences and a default decision | Non-technical user path; does not create a verdict, execute the skill, or claim a guarantee; executable details hidden by default |
| 0.47.0 | #144 | Remote reference pins: `security references pin/verify/list` hash named HTTPS URL content, detect byte changes, guarded public fetch and opt-in network | Example.com pin→verify unchanged (577 bytes); not proof of safety and no auto-discovery/background check |


## Version note (2026-12-07)

Several merged slices did not bump `skill.json`: the checkpoint schema v2
(#52), the test-evidence binding (#58), the cross-worktree resume (#64), the
relay test (#60) and the visual identity (#61) all landed while the label stayed
at `0.20.1-beta`. `0.21.0-beta` made the label honest. `0.22.0-beta` adds the first trust
commands (pin, differential review, approval/revocation) and the research note for
signatures and the runtime boundary.

Open work: EBH-07 (structured evidence diff), the TRUST series, and the real
Codex → OpenCode → Codex verification tracked by Issue #3.

## Runtime decision (2026-11-29)

The menu-bar helper was **uninstalled** from this machine:

- removed `~/Applications/Skill Atlas Notify.app`
- removed `~/Library/LaunchAgents/com.skill-atlas.notify-helper.plist`
- removed `~/Library/Application Support/Skill Atlas/helper.json`

The older **LaunchAgent notification** remains:

`~/Library/LaunchAgents/com.skill-atlas.sync-notify.plist`
→ `sync notify --registry ~/.config/skill-atlas/watch.json --channel macos ...`

Reason: the helper's menu bar/floating/TCC UX required many iterations and was
still not comfortable. The system notification now works and is preferred.
Helper source remains in the repository as an optional experiment; it is not
installed or launched by default.

## Evidence available

- Git history / merged PRs: the actual code and review context.
- `~/.cache/skill-atlas/sync-notify.log`: notification attempts and the exact
  actionable repos; currently shows repeated FlowCue worktree `no upstream`
  warnings (android/mvp, feat/device-tokens).
- `~/.cache/skill-atlas/sync-notify.json`: dedupe/persistence state.
- `~/Library/Logs/skill-atlas-sync-notify.log` and `.err`: LaunchAgent output.
- macOS TCC logs (`log show --predicate 'subsystem == "com.apple.TCC"'`) for
  file-access denials.
- `CONTEXT.md`, `PROJECT_INDEX.md`, and the dated handoff file for state.

Raw runtime logs are intentionally not committed (they contain local paths).

## Recurring lessons

1. Notification/helper work is UX-sensitive; do not assume a macOS notification
   is visible. Verify with a real test and check TCC/notification permissions.
2. Ad-hoc signed helper builds invalidate TCC grants; a distributable helper
   needs Developer ID signing/notarization.
3. Menu bar and Dock are invisible in full-screen apps; a floating fallback is
   required for "always visible".
4. Worktree-aware monitoring can be noisy: every temporary `fix/*` worktree and
   every unpushed worktree becomes an issue.
5. Default thresholds that worked: dirty ≥ 20 files; idle 30 min; forced digest
   after 4 hours; repeat no more than hourly.

## Open issues / next candidates

- **Noise control**: ignore rules for `.worktrees/` and `fix/*` branches, or a
  per-repo/per-branch snooze.
- **Notification semantics**: the LaunchAgent currently reports every registered
  worktree with no upstream; consider a digest-only mode or handoff-only mode.
- **Documentation drift**: site and README intros are at 0.14/0.16 while the
  current runtime is 0.16.5; a 0.16 presentation closeout is pending.
- **Helper distribution**: if revived, use a signed app and a stable install
  path; do not require manual Full Disk Access after each rebuild.
- **Logo**: user is iterating in Codex/Figma; repository only has draft
  directions under `branding/concepts/`, not a final mark.
- **Commercialization**: keep core free/open; FlowCue Pro is a separate surface;
  validate waitlist/pricing before building.
- **Duplicate skill entries**: Codex sees both `~/.agents/skills/skill-atlas` and
  `~/.codex/skills/skill-atlas`; both currently point to the deployment copy.
  Decide on a single root.

## How to use this log

- For a new conversation, read this file, then `README.md`, `SKILL.md`, and the
  relevant `docs/` page.
- For release work, update the timeline and open issues after each merged PR.
- Never copy raw logs or credentials into the repository.
