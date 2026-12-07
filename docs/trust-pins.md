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
- offline: no network call, no execution, no credential access.

It **is not**:

- runtime enforcement: the host still decides what to load, and a different copy
  elsewhere is outside this check;
- signature or publisher verification: a digest proves content identity, not who
  published it or whether it is safe;
- malware detection: a clean verification means "unchanged since the pin".

## Commands

```bash
# Record a pin after reviewing a skill directory.
python3 <skill-root>/scripts/skill_atlas.py trust pin --path ~/.agents/skills/pdf

# Include provenance when it is known.
python3 <skill-root>/scripts/skill_atlas.py trust pin \
  --path ~/.agents/skills/pdf --uri https://github.com/example/skills --version 1.4.0

# List pins.
python3 <skill-root>/scripts/skill_atlas.py trust list

# Compare a pin with the current directory.
python3 <skill-root>/scripts/skill_atlas.py trust verify --id pdf
python3 <skill-root>/scripts/skill_atlas.py trust verify --path ~/.agents/skills/pdf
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
      "excludes": [".git", "node_modules", "__pycache__", ".venv", ".DS_Store"],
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
- **Name-based excludes.** A directory named `.git` anywhere is skipped; unusual
  layouts may need the default list adjusted.
- **File-map size.** Very large skill directories produce a large manifest;
  content is never copied, only digests.
- **Not a diff of two versions.** The file map reports change against one pin;
  reviewing an old and a new version side by side is a later slice.
