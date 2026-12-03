# Sync Notifications

`sync notify` is an optional, lightweight notification command added in
`0.12.0-beta`; `0.12.1-beta` adds idle-aware suppression, a notification sound, a
JSON-lines delivery log, and a test notification; `0.13.1-beta` adds a periodic
digest for long-lived active work. It checks one or more Git
repositories (and their worktrees) and notifies you only when there is something
that needs attention — an unpushed commit, a branch with no upstream, a
remote-tracking branch that is ahead, or a detached HEAD. It is silent when
everything is clean.

![Target macOS notification: Skill Atlas banner with repository, branch, and unpushed count](assets/sync-notification-mockup.en.png)

*UI target for the [FlowCue Pro](https://github.com/Jorgut/flowcue) surface. The current lightweight `osascript` notification may show Script Editor as the app name and has no custom buttons.*

It exists so that the same warnings already recorded by `checkpoint` and
`handoff` can also reach you from a hook, a scheduler, or a shell alias without
turning Skill Atlas into a background service. `sync notify` never pushes,
commits, merges, or starts an agent; it only reports. A person still decides what
to do.

## What it is and is not

It **is**:

- a one-shot, local check of explicitly listed projects and a registry file;
- worktree-aware: each repository expands to its Git worktrees;
- deduplicated through a local state file and a minimum interval;
- idle-aware: `--idle-minutes` defers reminders until a worktree has been quiet;
- digest-capable: `--force-after-minutes` can resend the same state as a periodic
  digest while you stay active;
- quiet when clean, compact when not;
- usable from macOS notifications, stderr, or JSON output;
- testable (`--test-notification`) and optionally logged (`--log`).

It **is not**:

- a background daemon, menu-bar app, or timer — nothing runs unless you invoke it
  (or wire it into your own hook/scheduler);
- a sync tool: it does not push, commit, merge, rebase, or change branches;
- a fetch service — fetching is opt-in with `--fetch` and only updates
  remote-tracking refs;
- a delivery guarantee: operating-system notification settings can mute or hide
  the notification.

## Quickstart

```bash
# Check the current repository; macOS notification is the default channel.
python3 <skill-root>/scripts/skill_atlas.py sync notify --project .

# Check several explicit repositories and print one compact line to stderr.
python3 <skill-root>/scripts/skill_atlas.py sync notify \
  --project ~/repos/one --project ~/repos/two --channel stderr

# Use a registry file and print the full JSON result.
python3 <skill-root>/scripts/skill_atlas.py sync notify \
  --registry ~/.config/skill-atlas/projects.json --channel json

# Optionally fetch first so "behind" is fresh; never pushes.
python3 <skill-root>/scripts/skill_atlas.py sync notify --project . --fetch --channel stderr

# Also include uncommitted changes as actionable.
python3 <skill-root>/scripts/skill_atlas.py sync notify --project . --include-dirty --channel stderr

# Stay quiet while actively editing; notify only after 15 idle minutes.
python3 <skill-root>/scripts/skill_atlas.py sync notify --project . --idle-minutes 15 --channel stderr

# Keep the idle behavior, but get a digest after the same state persists 4 hours.
python3 <skill-root>/scripts/skill_atlas.py sync notify --project . \
  --idle-minutes 30 --force-after-minutes 240 --channel stderr

# Verify notification delivery once, then exit (no repositories checked).
python3 <skill-root>/scripts/skill_atlas.py sync notify --test-notification

# Append delivered notifications to a JSON-lines log.
python3 <skill-root>/scripts/skill_atlas.py sync notify --project . --log ~/.cache/skill-atlas/sync-notify.log
```

| Flag | Meaning |
|---|---|
| `--project PATH` | Repository to check. May be repeated. |
| `--registry PATH` | JSON file containing a list of repository paths, or an object with a `projects` list. |
| `--channel macos\|stderr\|json` | Where actionable warnings go (default: `macos`). |
| `--min-interval MINUTES` | Suppress the same state per worktree for this many minutes (default 60). |
| `--state PATH` | Deduplication state file (default `~/.cache/skill-atlas/sync-notify.json`). |
| `--fetch` | Run `git fetch --quiet --prune` before checking. Off by default; never pushes. |
| `--fetch-timeout SECONDS` | Time limit per repository fetch (default 10). |
| `--include-dirty` | Treat uncommitted changes as actionable too. Off by default. |
| `--idle-minutes MINUTES` | Suppress notifications while the worktree had file or commit activity within this window (default 0 = off). |
| `--force-after-minutes MINUTES` | Send a digest of the same state once it has persisted this long, even while active (default 0 = off). Respects `--min-interval`. |
| `--sound NAME` | macOS notification sound name (default `Glass`); pass an empty string to disable the sound. |
| `--log PATH` | Append a JSON-lines notification log (default `~/.cache/skill-atlas/sync-notify.log`). |
| `--test-notification` | Send one test notification and exit; no repositories are checked. |

At least one `--project` or a `--registry` file is required; otherwise the command
is refused with exit status 2. Non-Git paths and unreadable worktrees are
reported in `skipped` rather than aborting the whole run.

## Registry file

The registry is intentionally simple — a JSON list:

```json
[
  "/Users/you/repos/project-a",
  "/Users/you/repos/project-b"
]
```

or an object with a `projects` list:

```json
{
  "projects": [
    "/Users/you/repos/project-a",
    "/Users/you/repos/project-b"
  ]
}
```

Add an optional `mirror_remotes` list to name remotes that hold a mirror of the
repository:

```json
{
  "projects": ["/Users/you/repos/project-a"],
  "mirror_remotes": ["backup"]
}
```

Relative paths resolve from the current working directory; absolute paths are
clearer for launchd/cron entries. An unreadable or invalid registry is refused
with exit status 2. Unknown top-level keys are ignored by older readers, so the
same file still works with previous versions and with the menu-bar helper.

### Ignoring selected worktrees

Long-lived local-only worktrees can be excluded from notifications without
removing the repository from the registry. Add an `ignore` list to the object
form:

```json
{
  "projects": [
    "/Users/you/repos/project-a"
  ],
  "ignore": [
    {
      "path": "/Users/you/repos/project-a/.worktrees/android",
      "branch": "android/mvp",
      "reason": "local-only Android worktree"
    },
    {
      "branch": "feat/*"
    }
  ]
}
```

A rule can match `path` (the exact worktree path), `project` (the main
repository root), and/or `branch` (a shell glob). All supplied fields must
match; an omitted field is unconstrained. Ignored entries appear in the
`ignored` result list and never become notifications. `sync summary` still
reports the repository, so this affects reminders only.

## Worktrees

For each repository, `sync notify` runs `git worktree list --porcelain` and checks
the main worktree plus every linked worktree it reports. A linked worktree with
its own branch can need a push even when the main checkout is clean, so each path
is checked and tracked separately. Duplicate paths are checked once; `checked` in
the result counts the worktree paths examined.

## What counts as actionable

A worktree produces a notification when any of these is true:

| Condition | Meaning |
|---|---|
| **no upstream** | The current branch has no upstream, and no configured mirror matches it; commits are local-only. |
| **unpushed commits** | `ahead > 0`: local commits are not on the remote. |
| **behind remote** | The remote-tracking branch is ahead; fetch and then rebase or merge deliberately. |
| **detached HEAD** | Commits are not on a branch and are easy to lose. |
| **uncommitted changes** | Only when `--include-dirty` is passed; otherwise dirty state is ignored. |

Warnings are summarized, not blocking: a notification says *what* looks
actionable, and you decide whether to push, commit, branch, or ignore it. Nothing
is changed and no remote is contacted unless you add `--fetch`.

## Backup mirror remotes

A branch can be fully backed up without an upstream: pushing to a mirror remote
(`git push backup main:main`) does not create a tracking branch. Treating that as
"local-only" warns every hour about work that is already safe.

Name the mirror in the registry, or pass `--mirror-remote`:

```bash
python3 <skill-root>/scripts/skill_atlas.py sync notify \
  --registry ~/.config/skill-atlas/projects.json --mirror-remote backup
```

For a branch with no upstream, Skill Atlas compares it with `<mirror>/<branch>`:

| State | Meaning | Notification detail |
|---|---|---|
| `in-sync` | The local tip equals the mirror tip | none; the worktree is not actionable |
| `mirror-behind` | N local commits are not in the mirror | `N not in backup` |
| `mirror-ahead` | The mirror has N commits the branch does not | `backup ahead by N` |
| `diverged` | Both sides moved | `diverged from backup` |
| `missing` | The mirror has no branch with that name | falls back to `no upstream` |

The comparison reads local remote-tracking refs, so it describes the **last
fetch** of that mirror. Skill Atlas does not fetch unless you pass `--fetch`; run
`git fetch <mirror>` before trusting a `mirror-behind` count. `upstream` stays
empty: the mirror is evidence, not Git tracking configuration, and no branch
configuration is written. When several mirrors are configured, the first one that
has the branch wins.

## Idle-aware suppression

`--idle-minutes N` (default 0, off) is for "do not interrupt active iteration".
For each actionable worktree, the command looks at the latest modification time
of its dirty or untracked files (`.agent-state/` excluded) and its last commit
time. If that activity is within N minutes, the worktree is added to `suppressed`
with `reason: "recent activity"` and no notification is sent.

- A commit counts as activity: an unpushed commit is not announced until the
  worktree has been quiet for the idle window.
- Idle suppression preserves the persistence timer but does not count as a
  notification; the reminder can still be delivered later, or forced as a
  digest, subject to `--min-interval`.
- The recommended launchd setup checks every 15 minutes with
  `--min-interval 60 --idle-minutes 30 --force-after-minutes 240`: while you
  edit it normally stays silent; after 30 minutes without activity it sends a
  reminder; and if the same state persists while you remain active, it sends a
  digest after 4 hours (see below).
- This is a local file-mtime/commit-time heuristic, not detection of user
  presence or activity in other applications.

## Periodic digest for long-lived active work

`--force-after-minutes N` (default 0, off) is for long-running active iteration
where idle suppression would otherwise defer a reminder indefinitely. Once the
same actionable state has persisted for N minutes, the command sends a digest of
that state even though the worktree is still active.

- The persistence timer starts when a state is first observed. It resets after a
  normal notification, after a digest, and when the state changes.
- `--min-interval` still applies: a digest is not sent sooner than the minimum
  interval since the last notification. Repeated digests for an unchanged state
  are spaced by `max(--force-after-minutes, --min-interval)`.
- If the worktree goes idle first, the normal reminder can fire before the
  digest; the digest is a backstop, not a replacement for the idle reminder.
- When a worktree becomes clean, its state entry is cleared and the timer starts
  fresh on the next actionable state.

## Sound

`--sound NAME` sets the macOS notification sound (default `Glass`); an empty
string (`--sound ""`) disables it. The sound is only used by the `macos`
channel; `stderr` and `json` ignore it. macOS may ignore unknown sound names.

## Channels

- **`macos`** (default) — sends a notification with
  `osascript -e 'display notification ...'`, optionally with `--sound` (default
  `Glass`). The macOS notification system may display **Script Editor** as the
  app name because `osascript` is the sending process, and there are no custom
  buttons or click actions. Branded or clickable notifications would require a
  signed helper application or a Pro/helper-app path, which is not part of this
  release. Delivery also depends on the user's Notification Center and Focus
  settings.
- **`stderr`** — prints one compact line such as
  `Skill Atlas · 1 project needs a push: project · master: 1 unpushed`.
  This is the easiest channel for hooks and logs; it stays silent when clean.
- **`json`** — prints the full result object (including `notified`, `suppressed`,
  `skipped`, and `fetch_errors`) to stdout. Useful for scripts; it prints even
  when the status is `clean`.

The command exits 0 for a normal check, whether clean or notified. It exits 2 only
when the request is refused (no targets, invalid registry, or an unsupported
channel).

## Deduplication and interval

The state file (default `~/.cache/skill-atlas/sync-notify.json`, override with
`--state`) records the state per worktree path: the branch/commit/ahead/behind/
upstream/detached key plus `first_seen_at` and `notified_at` timestamps. When the
same state is seen again inside `--min-interval` minutes (default 60), the entry
is added to `suppressed` instead of `notified`; `macos` and `stderr` stay silent,
and `json` reports `status: clean` with a non-empty `suppressed` list.

- Delete the state file to re-arm notifications.
- A changed commit, branch, ahead/behind count, upstream presence, or detached
  state produces a new state and notification.
- Uncommitted-only changes are not part of the dedupe key. With
  `--include-dirty`, a worktree whose only change is dirty state may stay
  suppressed until the interval elapses; use `--min-interval 0` if you genuinely
  want every dirty check reported.
- `--force-after-minutes` uses the same timestamps: it can turn a long-persisting
  idle-suppressed state into a digest once the persistence and minimum-interval
  conditions are met.
- A worktree that becomes clean has its state entry removed, so a future warning
  starts a fresh persistence timer.

Idle-suppressed worktrees appear in `suppressed` with
`reason: "recent activity"` and keep their persistence timer; they do not count
as a notification, so a later reminder or digest remains possible. Interval/state
suppression entries have no reason. State is local; nothing is uploaded and no
remote service is used to deduplicate.

## Notification log

Delivered notifications append one JSON line to `--log PATH` (default
`~/.cache/skill-atlas/sync-notify.log`). Each line contains `at`, `channel`, and
`items: [{path, branch, warnings}]`. Only delivered notifications (and the test
notification) are logged; clean or suppressed runs write nothing. The log write
is best-effort: an unwritable path does not fail the command. The log contains
local paths and branch names, so treat it as local project data.

## Testing delivery

`--test-notification` sends one test notification and exits without checking any
repository. With the default `macos` channel it exercises the same notification
path as a real reminder; `--channel stderr` prints the test line instead, and
`--channel json` prints the test result object. The test does not update the
dedupe state, but it does append a log entry (with `path: "test"`).

## Optional fetch

By default, `sync notify` reads local Git state only. That means `behind` is based
on the last known remote-tracking refs and can be stale. `--fetch` runs
`git fetch --quiet --prune` for each repository root before checking, with a
per-fetch timeout (`--fetch-timeout`, default 10 seconds).

Fetch only updates remote-tracking refs. It does **not** merge, rebase, push,
commit, or change the working tree. Fetch failures (offline, missing credentials,
timeouts) are collected in `fetch_errors` and the check continues with local
state. If you do not want any network access, leave `--fetch` off.

## Example output

`--channel stderr` prints one line:

```text
Skill Atlas · 1 project needs a push: project · master: 1 unpushed
```

The macOS channel uses the same summary as title/subtitle/body: title
`Skill Atlas`, subtitle `1 project needs a push`, body
`project · master: 1 unpushed`. For compactness, the body lists at most three
worktrees as `<worktree name> · <branch>: <detail>`, followed by `+N more` when
needed. Notifications are intentionally short: they are a prompt to go look, not
a report.

## JSON result

`sync notify --channel json` returns:

| Key | Contents |
|---|---|
| `status` | `notified` when at least one worktree was newly actionable, otherwise `clean` (including when everything was suppressed) |
| `channel` | `macos`, `stderr`, or `json` |
| `checked` | Number of unique worktree paths examined |
| `notified` | Actionable worktrees that were reported this run |
| `suppressed` | Actionable worktrees suppressed by the interval/state dedupe or by idle-aware suppression; idle entries carry `reason: "recent activity"` |
| `skipped` | Projects/worktrees that could not be checked, with a `reason` |
| `fetch_errors` | Repositories whose optional fetch failed, with an `error` |
| `state_file` | Deduplication state file path |
| `log_file` | Delivery log path (whether or not it was written) |
| `idle_minutes` | Idle window used for suppression (`0` means off) |
| `force_after_minutes` | Digest persistence window (`0` means off) |
| `fetch` | Whether `--fetch` was requested |
| `notes` | A reminder that checks are read-only and nothing is pushed |

Each entry in `notified` and `suppressed` has `project` (repository root), `path`
(worktree path), `branch`, `has_upstream`, `ahead`, `behind`, `dirty`,
`detached`, `commit`, and `warnings`. `skipped` entries have `project` and
`reason`; `fetch_errors` entries have `project` and `error`.

`--test-notification --channel json` prints a test result instead:
`status: "test-notification"`, `channel`, empty `notified`/`suppressed`/
`skipped`/`fetch_errors`, `state_file`, `log_file`, `fetch: false`, and `notes`.
It does not include `checked`, `idle_minutes`, or `force_after_minutes` because
no repositories were checked.

## Optional wiring

Nothing invokes `sync notify` for you. The examples below are optional,
platform-specific starting points; verify the current configuration format for
your client or operating system. All of them are notification-only: never add an
auto-push step, and keep `--fetch` off unless you deliberately want the network
check.

### Shell alias

```bash
alias sync-notify='python3 /path/to/skill-atlas/scripts/skill_atlas.py sync notify --project /path/to/repo --channel stderr'
```

Run it after a work block or before switching agents.

### Claude Code Stop hook

If your Claude Code version supports command hooks, a `Stop` hook can call the
same command:

```json
{
  "hooks": {
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "python3 /path/to/skill-atlas/scripts/skill_atlas.py sync notify --project /path/to/repo --channel stderr"
          }
        ]
      }
    ]
  }
}
```

Hook configuration locations and schemas differ by client and version; confirm
the current format in your client's documentation before relying on this. Use
`stderr` and keep the output compact. A per-turn hook can add context tokens
because its output may be fed back to the model; `sync notify` is silent when
clean, which keeps that cost near zero. The notification itself does not consume
model tokens.

### Codex notify wrapper

Codex's `notify` setting can pass its JSON event to a command. A small wrapper
can ignore that JSON and call `sync notify`:

```sh
#!/bin/sh
# Save as ~/.local/bin/skill-atlas-sync-notify and register it as Codex's notify command.
python3 /path/to/skill-atlas/scripts/skill_atlas.py sync notify \
  --project /path/to/repo --channel stderr
```

The wrapper does not need to parse the event payload. Register the wrapper with
the current Codex `notify` setting; validate the configuration format for your
Codex version.

### launchd (macOS), every 15 minutes

A user LaunchAgent can run an explicit project list or registry periodically.
This example checks every 15 minutes with `--min-interval 60 --idle-minutes 30
--force-after-minutes 240`, so it normally stays silent while you are editing,
sends a reminder after 30 minutes of inactivity, and still sends a 4-hour digest
for a long-lived active state. Save as
`~/Library/LaunchAgents/local.skill-atlas.sync-notify.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>local.skill-atlas.sync-notify</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/env</string>
    <string>python3</string>
    <string>/path/to/skill-atlas/scripts/skill_atlas.py</string>
    <string>sync</string>
    <string>notify</string>
    <string>--registry</string>
    <string>/Users/you/.config/skill-atlas/projects.json</string>
    <string>--channel</string>
    <string>macos</string>
    <string>--min-interval</string>
    <string>60</string>
    <string>--idle-minutes</string>
    <string>30</string>
    <string>--force-after-minutes</string>
    <string>240</string>
  </array>
  <key>StartInterval</key>
  <integer>900</integer>
  <key>RunAtLoad</key>
  <false/>
</dict>
</plist>
```

Then load it with
`launchctl load -w ~/Library/LaunchAgents/local.skill-atlas.sync-notify.plist`
(after checking the Python path and registry path for your machine). launchd runs
with a limited environment and can differ from your shell; verify that the job
actually runs. This is a scheduler, not a Skill Atlas daemon — it invokes one
check per interval and then exits. Reduce `StartInterval` only if you want
finer-grained idle detection; `--idle-minutes` controls how long the worktree
must be quiet, `--force-after-minutes` sets the digest backstop for continuous
activity, and `--min-interval 60` prevents repeated reminders for the same
state.

### Token and cost notes

- A notification sent through macOS or stderr does not consume model tokens.
- A hook whose output is passed back to a model can add context tokens on every
  turn. Prefer an end-of-block/Stop hook over a per-tool-call hook, and use
  `--channel stderr` with the compact line.
- `sync notify` is silent when clean, which is what makes frequent invocation
  inexpensive.
- JSON output is for scripts and is not meant to be fed into a model conversation
  repeatedly.

## Troubleshooting: no notification

1. **Verify delivery first.** Run
   `python3 <skill-root>/scripts/skill_atlas.py sync notify --test-notification`.
   If no banner appears, check macOS notification permission for **Script
   Editor** (the `osascript` sender) under System Settings → Notifications, then
   check the alert style (banners auto-dismiss; alerts stay) and Focus/Do Not
   Disturb. An app name or permission entry may differ by macOS version.
2. **Check the channel.** `--channel stderr` or `--channel json` proves the check
   ran even when the OS blocks notifications.
3. **Check suppression.** `--idle-minutes` defers while files or commits are
   recent; `--min-interval`/the state file suppress identical state; a digest is
   only expected after `--force-after-minutes` of the same state. For a clean
   test, use `--min-interval 0` and a temporary `--state`/`--log` path, and inspect
   `suppressed` (including any `recent activity` reason).
4. **Check that there is actionable state.** A clean, pushed worktree stays
   silent. Uncommitted changes count only with `--include-dirty`; `behind` may be
   stale without `--fetch`.
5. **Check the log.** `--log` records delivered notifications; a missing entry
   means the notification was suppressed or the check found nothing actionable.
6. **Scheduled environments differ.** launchd/cron run with a limited `PATH` and
   notification context; verify the job manually and use absolute paths.

## Relationship to `sync status` and checkpoints

- `sync status --project .` checks one repository on demand and prints a readable
  Git status; it is the best command to run manually or before a handoff.
- `checkpoint`/`handoff` record `git.sync` warnings in the task evidence; `resume`
  reports current warnings when inspecting a checkpoint.
- `sync notify` is the batch, worktree-aware, deduplicated variant intended for
  hooks and schedulers. It is still one-shot: if nothing invokes it, nothing
  happens.

All three are read-only unless `--fetch` is passed, and none of them pushes,
commits, merges, or starts an agent. See
[Installation and Development Layout](development-layout.md#push-before-you-hand-off-and-during-long-work)
for the wider handoff convention.

## Limitations

- **No delivery guarantee.** macOS notification settings, Focus modes, or the
  way `osascript` is registered can hide or mute the notification; the command
  still exits successfully.
- **macOS shows `Script Editor` as the app.** `osascript` is the sending process,
  so the notification may not be branded and cannot have custom buttons. A
  branded, clickable helper is future work, not part of `0.12.1-beta`.
- **Idle suppression is a heuristic.** It uses local file mtimes and the last
  commit time, not actual user presence; files changed by another process can
  keep a reminder deferred. A commit itself counts as activity.
- **Sound and log are best-effort.** macOS may ignore the requested sound, and an
  unwritable log path is skipped silently. A test notification proves the local
  send path ran, not that the OS displayed a visible banner.
- **Platform-specific wiring is not bundled.** Hooks, launchd, cron, and shell
  aliases vary by client, OS version, and permissions; validate the exact
  configuration before relying on it.
- **`behind` may be stale without `--fetch`.** Fetch only updates remote-tracking
  refs; failures are reported but do not block the check.
- **Deduplication is local and approximate.** The state file is per user; dirty
  changes are not part of the dedupe key; changing only dirty state with
  `--include-dirty` may be suppressed until the interval ends.
- **Digests are backstops, not guaranteed reminders.** `--force-after-minutes`
  sends a digest only when the same state persists, the persistence window has
  elapsed, and `--min-interval` allows it. A state change, cleanup, or a normal
  notification resets the persistence timer.
- **Non-Git paths are skipped.** At least one valid project is required; invalid
  registries and missing targets are refused.
- **No cleanup.** The command does not delete or truncate worktrees, branches, or
  state unexpectedly; the state file only records notification keys. It never
  pushes, commits, merges, or fetches unless `--fetch` is explicitly supplied.

## Privacy

Everything is local. The command reads local Git metadata only (no file contents,
credentials, or session text), and opens no network connection unless `--fetch`
is supplied. The state file stores only worktree paths and deduplication keys
(branch, commit, ahead/behind, upstream presence, detached state) plus a
timestamp. The optional delivery log appends local paths, branch names, and
warning summaries. Notification titles and bodies contain worktree names, branch
names, and warning counts; treat screenshots, notifications, and logs as you
would any local project path.
