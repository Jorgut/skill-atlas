# Remote reference pins

`security references` records a content hash for an HTTPS URL that a skill tells
a reader or agent to fetch, then later detects when that URL's bytes change.
It closes a gap the local `trust pin` cannot: a skill directory can stay
unchanged while the remote page it points to changes.

This is an **opt-in network feature**. It does not fetch URLs during a normal
`security audit`. It records only a SHA-256 hash and response metadata; it
never stores the response body and never executes the content.

## Commands

```bash
# Fetch one or more URLs and record what you reviewed for this skill.
python3 <skill-root>/scripts/skill_atlas.py security references pin \
  --path ~/.agents/skills/example \
  --url https://example.com/instructions.md \
  --url https://example.com/schema.json

# Later: re-fetch those named URLs and compare their bytes.
python3 <skill-root>/scripts/skill_atlas.py security references verify \
  --path ~/.agents/skills/example

# Offline: list stored reference pins (optional --path filter).
python3 <skill-root>/scripts/skill_atlas.py security references list
```

All three accept `--state-dir DIR` (default `~/.local/share/skill-atlas`,
file `remote-references.json`) and `--format markdown|json`.
`pin` and `verify` accept `--timeout-seconds N` (default 10 seconds).

## States

| Status | Meaning |
| --- | --- |
| `unchanged` | the fetched bytes have the same SHA-256 as the pin |
| `changed` | the URL is still reachable but its bytes differ |
| `blocked` | policy blocked it (non-public DNS answer, unsafe redirect, oversized body, bad URL) |
| `unreachable` | timeout, DNS/network error or HTTP error |
| `check-incomplete` | at least one URL was changed/unreachable/blocked and none changed |
| `no-references` | no pin is recorded for this skill path |

`verify` returns the expected and observed digest/size for a changed URL and
never overwrites the pin. A changed result needs a new review and an explicit
`pin` again. A matching digest only means **the bytes match the pin**; it is not
proof that the content is safe.

The JSON result has `summary` counts (`unchanged`, `changed`, `unreachable`,
`blocked`), per-URL `references`, `checked_at` and boundary notes. The stored
record looks like:

```json
{
  "url": "https://example.com/instructions.md",
  "final_url": "https://example.com/instructions.md",
  "digest": "sha256:…",
  "bytes": 1234,
  "content_type": "text/markdown",
  "etag": "…",
  "last_modified": "…",
  "pinned_at": "2026-12-22T18:00:00Z",
  "skills": ["/Users/you/.agents/skills/example"]
}
```

The same URL can be associated with several skill paths. `pin` adds the current
path and refreshes the hash; `list --path` filters by that association.

## Safety limits

- **Named URLs only.** It does not discover or crawl every URL in a skill. The
  operator chooses the exact reference URLs to pin.
- **Public HTTPS only by default.** HTTP, URLs with embedded credentials, and
  credential-like query parameters (`token`, `api_key`, `signature`, …) are
  refused. DNS answers must be globally routable; localhost, private, link-local
  and reserved addresses are blocked. Redirects are checked at every hop.
- **Explicit private-network opt-in.** Some local fake-IP DNS proxies (for
  example `198.18.0.0/15`) look private. `--allow-private` is the deliberate
  override; repeat it on `verify`. Only use it for URLs you trust.
- **Bounded fetch.** GET only, no cookies or authorization headers, 10-second
  timeout, 4 MiB body cap, no content execution. The body is hashed and discarded.
- **No background checking.** `verify` runs only when called. A URL can change
  after the check.
- **Not proof of safety.** A pinned URL may contain harmful instructions from the
  start. This records *what bytes you reviewed* and gets you a prompt to review
  changes, not a safety guarantee.
- **No full coverage.** This does not lock dynamic content selected by cookies,
  geolocation, time, or links inside the fetched page.

## Relation to local trust pins

`trust pin` hashes one reviewed local skill directory and remains offline. It
cannot see a referenced URL changing. Use both: `trust pin` for local files and
`security references pin` for the named remote content a skill depends on.
Neither one can prove safety or enforce runtime loading.
