# Publisher identity and runtime trust: research notes

> **Update (2026-12-22):** the offline Git provenance/signature slice is now
> implemented: `trust pin --commit/--tag` plus a `verify` provenance block using
> Git's `%G?`. Key management (TRUST-006) remains deferred. See
> [docs/trust-pins.md](trust-pins.md).


TRUST-005 and the TRUST-002 boundary, from the Phase 0 audit.

This is a research note, not an implementation claim. Everything about current
behaviour cites the code; everything about future mechanisms is a proposal that
still needs review and, in most cases, a dependency Skill Atlas does not control.

## Three properties that are often confused

| Property | Question | What Skill Atlas can answer today |
|---|---|---|
| Content integrity | Is this the same bytes that were reviewed? | Yes, locally: `trust pin` and `trust verify` hash the directory |
| Publisher identity | Who produced this, and can they prove it? | No. Nothing verifies a signature or a key |
| Content safety | Is it safe to run? | Only partially: a static scanner, and a person's review |

A digest proves the first and says nothing about the other two. A valid signature
proves the second and still says nothing about the third.

## What exists in the code today

- `scripts/trust_pins.py` — `sha256-tree-v1` digest, per-file map, static review
  summary, approval state. Local only, no network, no execution.
- `scripts/audit_skills.py` — compares a recorded upstream `SKILL.md` hash with
  the local copy; reports `up-to-date`, `differs`, `no-upstream`, `fetch-failed`.
- `scripts/self_update.py` — `tree_sha256` and `--checksum` verification for a
  Skill Atlas release archive or directory. Scoped to Skill Atlas itself.
- No signature verification, no key store, no trust root, no transparency log.

## Threat model

| Threat | Digest pin | Signature | Static review |
|---|---|---|---|
| Local file replaced after review | Detects | Detects if the signer changed or signature invalid | Detects changing findings only |
| Publisher account or repo compromised | Not addressed | Only if the key was not compromised | Not addressed |
| Same content re-published under a trusted name | Not addressed (content is the identity) | Addresses identity | Not addressed |
| Malicious content never seen before | Not addressed | Not addressed | Maybe, if a rule matches |
| Dependency pulls in new code at run time | Not addressed | Not addressed | Partial (install/network rules) |

No local mechanism covers the third and fifth rows fully. That is a property of
the problem, not a gap that one more flag would close.

## Options, and what each needs

| Mechanism | What it proves | Local feasibility | Verdict for this project |
|---|---|---|---|
| Git commit/tag signature (SSH or GPG) | The commit was signed by a key the verifier trusts | `git verify-commit` / `git verify-tag` work offline if the key is in the local allowed-signers or keyring | **Best fit** for a follow-up: record `signed: verified/unsigned/unknown` when the skill is a git checkout and the user configured a trust root |
| Signed manifest (detached signature over the pin file) | A specific digest list was approved by a key holder | Needs a key store and a policy for rotation | Possible, but only useful once a trust root exists |
| Sigstore/cosign keyless | Publisher identity bound to an OIDC identity and a transparency log | Requires network and a log; violates the local-first default | Out of core; could be an explicit opt-in integration later |
| in-toto / TUF metadata | Build provenance and update rules | Needs a publisher-side workflow | Research only |
| GitHub artifact attestations | Build provenance from a hosted CI | Network + GitHub account | Optional integration, never a default |

## Recommendation

1. **Keep the pin as the integrity layer.** It already answers "same bytes?" and
   is the only property that works fully offline.
2. **Add provenance metadata, not trust claims.** Record an optional `commit`,
   `tag` and `uri` with the pin. A recorded commit is evidence of *what was
   reviewed*, not of who reviewed it.
3. **Verify signatures only where Git already can.** If the pinned directory is a
   git checkout, `git verify-commit <sha>` or `git verify-tag <tag>` can run
   offline against the user's own allowed-signers or keyring. The report should
   be `verified`, `unsigned`, or `unknown (no trust root)`, and never `safe`.
4. **Do not build key management in core.** Rotation, revocation and trust roots
   are TRUST-006 and stay deferred until a signature path exists.
5. **Do not claim runtime enforcement.** See the next section.

## The TRUST-002 boundary: runtime verification

Skill Atlas does not control the host that loads a skill. It never starts an
agent, installs a skill into a runtime, or intercepts a load. Therefore:

- **Check-only is possible** when the host exposes the path or digest it loaded.
  Skill Atlas can compare that value with the pin and report `matches`,
  `differs`, or `cannot verify`.
- **Blocking is not possible.** Any wording that suggests Skill Atlas prevents a
  load would be false.
- **Today no host exposes that value to Skill Atlas**, so the honest status is
  `cannot verify` and the capability is documented rather than claimed.

A future adapter could read a host's own evidence (for example a session manifest
that names loaded skill paths) and report the comparison. That is a host-specific
integration, not a core feature, and needs its own permission review.

## Non-goals for this phase

- No signing keys generated, stored or distributed.
- No transparency-log upload or network call.
- No claim that a verified digest, or a verified signature, means the skill is
  safe.
- No runtime blocking, quarantine, or automatic deletion.

## Acceptance for a future signature slice

If this becomes code, it should satisfy:

- `trust verify` reports a `signature` block with `verified`, `unsigned` or
  `unknown`, and the key or allowed-signers source used;
- a missing trust root produces `unknown`, never `verified`;
- no network call and no key material written by Skill Atlas;
- tests cover a signed commit with a known key, an unsigned commit, a signature by
  an unknown key, and a checkout without git metadata.
