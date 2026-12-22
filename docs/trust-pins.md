# Skill trust pins

`trust` records what a reviewed skill directory looked like, then reports what
changed. It is the first slice of the trust work: **pin and verify**, not
enforcement.

## What it is and is not

It **is**:

- a local manifest binding a skill directory to a tree digest, a file map, an
  optional source URI and an optional version;
- a read-only verification that recomputes the digest and names added, removed
  and modified files;
- a static review summary recorded with the pin, so verification can report which
  security findings are new, resolved or unchanged;
- an explicit approval state, so a pin can be revoked and re-approved without
  deleting its history;
- offline: no network call, no execution, no credential access.

It **is not**:

- runtime enforcement: the host still decides what to load, and a different copy
  elsewhere is outside this check;
- complete signature or publisher verification: it can report Git's offline
  `%G?` status for a Git checkout root, but non-Git content, missing trust
  roots and whether the content is safe remain outside this check;
- malware detection: a clean verification means "unchanged since the pin".

## Commands

```bash
# Record a pin after reviewing a skill directory.
python3 <skill-root>/scripts/skill_atlas.py trust pin --path ~/.agents/skills/pdf

# Include provenance when it is known.
python3 <skill-root>/scripts/skill_atlas.py trust pin \
  --path ~/.agents/skills/pdf --uri https://github.com/example/skills --version 1.4.0 \
  --commit <7-40 hex> --tag v1.4.0

# List pins.
python3 <skill-root>/scripts/skill_atlas.py trust list

# Compare a pin with the current directory.
python3 <skill-root>/scripts/skill_atlas.py trust verify --id pdf
python3 <skill-root>/scripts/skill_atlas.py trust verify --path ~/.agents/skills/pdf

# Revoke a pin, then re-approve it after review.
python3 <skill-root>/scripts/skill_atlas.py trust revoke --id pdf --reason "vendor changed"
python3 <skill-root>/scripts/skill_atlas.py trust approve --id pdf

# Record a person's admission of the approved digest, or withdraw it.
python3 <skill-root>/scripts/skill_atlas.py trust admit --id pdf --by "Your Name" --scope install
python3 <skill-root>/scripts/skill_atlas.py trust withdraw --id pdf --by "Your Name" --reason "vendor changed"
```

All commands accept `--state-dir DIR` (default `~/.local/share/skill-atlas`,
file `trust-pins.json`) and `--format markdown|json`.

## Manifest format

```json
{
  "schema_version": 1,
  "pins": {
    "pdf": {
      "id": "pdf",
      "path": "/Users/you/.agents/skills/pdf",
      "uri": "https://github.com/example/skills",
      "version": "1.4.0",
      "pinned_at": "2026-12-07T08:00:00+00:00",
      "algorithm": "sha256-tree-v1",
      "digest": "sha256:…",
      "file_count": 12,
      "bytes": 48213,
      "excludes": [".git", "__pycache__", ".venv", ".DS_Store"],
      "review": {
        "verdict": "review-needed",
        "count": 1,
        "findings": [
          {"rule": "env-secret", "path": "SKILL.md", "line": 12,
           "severity": "review-needed", "confidence": "medium"}
        ],
        "truncated": false
      },
      "files": {
        "SKILL.md": {"kind": "file", "size": 4211, "sha256": "…"}
      }
    }
  }
}
```

The file map is stored so a later verification can report *which* files changed
without keeping a copy of the content. It contains paths, sizes and digests only.

## Digest algorithm (`sha256-tree-v1`)

1. Walk the directory without following symlinks.
2. Skip excluded names anywhere in the path (defaults above).
3. For each remaining entry record `kind`, `size`, and a SHA-256: file content for
   regular files, target text for symlinks.
4. Sort by relative path and hash `path\0kind\0size\0sha256` lines.

A re-pin of the same id replaces the previous entry; `replaced_path` is reported
when the path changed.

## Differential review

`pin` runs the local static scanner (`security_review_skills`) and stores the
verdict plus one entry per finding: rule id, relative path, line, severity and
confidence. It never stores the matched text.

`verify` runs the same scan and compares finding keys `(rule, path, line)`:

- **new** — a finding that was not in the pin; the entry includes rule, path, line
  and severity;
- **resolved** — a finding that is gone;
- **unchanged** — present before and now.

A moved line counts as one resolved and one new finding, because the key includes
the line number. Pins created before this feature report `review: unrecorded`
instead of pretending the scan was compared.

The scanner is a static gate, not proof of safety. A clean differential means
"no new findings from the current rules", not "the change is safe".

## Approval and revocation

Every pin carries a `state`:

- **approved** — set by `pin` and by `approve`;
- **revoked** — set by `revoke --id` with an optional reason.

`verify` never writes state. It derives an `approval` view:

| View | Condition |
|---|---|
| `trusted` | approved, digest unchanged, no new findings |
| `review-required` | approved, but the digest changed or the finding delta has new items |
| `revoked` | explicitly revoked; this wins even when the content still matches |

`approve --id` re-reads the directory, updates digest, file map, version and
review, and sets the state back to approved. That is the "recheck, then restore
trust" path. `revoke` only records the decision; it does not delete the pin, block
loading, or touch the skill directory.

Pins written before this feature have no `state` field and are treated as
approved, because pinning was the approval action at the time.

## Admission

Admission is a local record that a person allowed a specific approved digest to
move toward a later install or use step. It does **not** install, enable or
execute anything, and Skill Atlas never performs those steps.

```
trust.admission = {
  state: admitted | withdrawn,
  scope: install | enable | use,
  by, at, digest, version, note
}
```

`trust admit --id --by --scope` requires the pin to be approved and its current
digest to match the pin; it refuses a changed or revoked pin and an `unsafe`
review verdict. It records the digest, the scope and the person who made the
decision. `trust withdraw --id --by --reason` marks the admission withdrawn
without deleting the pin. A new pin or approve replaces any earlier admission.

`trust verify` derives an `admission` view without writing state:

| View | Condition |
|---|---|
| `admitted` | admitted, digest matches, approval is trusted |
| `stale` | the content changed since admission |
| `blocked` | the pin is revoked, or approval is not trusted |
| `withdrawn` | explicitly withdrawn |
| `not-admitted` | no admission recorded |

The admission is a record, not authorization from Skill Atlas: without a host
that consults it and is itself permitted to install, nothing is enforced.

## Provenance and signature status

`trust pin` and `trust approve` accept `--commit <7-40 hex>` and `--tag`. They
record what the reviewer says was reviewed: a commit is evidence of *what* was
reviewed, not of who reviewed it. `trust verify` adds a `provenance` block:

- `recorded_commit`, `recorded_tag`, `local_head`, `commit_found`,
  `commit_matches_head`;
- `signature.status` from Git's offline `%G?` using your local Git configuration:
  `verified` (G), `signed-unknown-key` (U), `invalid` (B), `unsigned` (N),
  `cannot-verify` (E), `expired`, `expired-key`, `revoked-key`, or `not-git`.
  `signer` is filled when Git reports it.

It only checks when the skill directory itself is a Git checkout root. It never
fetches a commit, writes key material or makes a network call. A verified
signature proves who signed the commit under your local trust configuration; it
does not prove the content is safe. A missing trust root or unknown key never
becomes `verified` (it is `cannot-verify` or `signed-unknown-key`).

## Verification statuses

| Status | Meaning |
|---|---|
| `intact` | Digest matches the pin |
| `changed` | Digest differs; counts and up to 20 paths per class are reported |
| `missing-path` | The pinned directory no longer exists |
| refused | Unknown id or path, or a corrupt pin file (exit status 2) |

Verification never blocks anything and always exits 0 when the comparison ran.

## Limits

- **No runtime control.** Skill Atlas cannot prove the host loaded the pinned
  copy; it can only report that the path still matches.
- **No signatures.** Content identity is not publisher identity, and neither is
  proof of safety.
- **Name-based excludes.** `.git`, `__pycache__`, `.venv` and `.DS_Store` are
  skipped anywhere; `node_modules` is included by default because bundled helpers
  can carry executable code. A pin records the excludes it used, so an older pin
  keeps its earlier (node_modules-excluding) coverage until re-pinned.
- **File-map size.** Very large skill directories produce a large manifest;
  content is never copied, only digests.
- **Not a diff of two versions.** The file map reports change against one pin;
  reviewing an old and a new version side by side is a later slice.

A local pin does not cover a URL the skill tells you to fetch: that page can change
while this directory stays unchanged. Use [remote reference pins](security-references.md)
for named URL content (opt-in network; hash only).

## Research: identity and runtime

A digest proves content identity, not publisher identity and not safety. The
reasoning, the threat model, the options (Git signatures, Sigstore, TUF) and the
runtime boundary are recorded in
[Publisher identity and runtime trust](trust-research.md). That note is research;
no signature or runtime enforcement is implemented.
