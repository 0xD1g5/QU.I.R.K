# Decision: `.planning/` stays partly public as a curated, tracked set (A0527:PUBREPO-PLANNING-EXCL)

**Date:** 2026-12-06
**Decided by:** the operator, at the v5.32 milestone kickoff ("Keep curated set public").
**Closes:** ledger row `A0527:PUBREPO-PLANNING-EXCL` (P2), raised by the 2026-05-27 posture review
(`.planning/audit-2026-05-27/POSTURE-REVIEW.md` § "`.planning/` distribution decision"), which asked that the
choice be deliberate rather than accidental.

## Decision

The repository is public, and `.planning/` is **not** fully excluded. `.gitignore` keeps `.planning/` ignored
(so nothing new is published by accident), and a curated set is force-added (`git add -f`) and stays tracked:

- `.planning/LEDGER.md`, `.planning/DOC-REGISTRY.md`, `.planning/PROJECT.md`, `.planning/ROADMAP.md`,
  `.planning/REQUIREMENTS.md`, `.planning/STATE.md`, `.planning/MILESTONES.md`, `.planning/RETROSPECTIVE.md`
- `.planning/milestones/*-ROADMAP.md` and `*-REQUIREMENTS.md` archives
- `.planning/todos/` (pending and completed)
- `.planning/decisions/` (decision records such as this one)
- other files already tracked under the grandfathered force-add convention

These stay **untracked** (never published):

- phase artifacts (`.planning/phases/*`, `.planning/milestones/*-phases/`): CONTEXT, RESEARCH, PLAN, SUMMARY,
  REVIEW, VERIFICATION, VALIDATION, HUMAN-UAT, evidence
- milestone audits and research (`*-MILESTONE-AUDIT.md`, `.planning/research/`)
- `.planning/audit-2026-05-27/`
- anything embargoed or security-sensitive, which goes only in
  `.planning/security-embargo/LEDGER-PRIVATE.md`; public ledger text for such items stays generic

## Why

- The tracked set is the project's public audit trail (what is open, what shipped, why), which the posture review
  named as the argument for keeping it, and is a differentiator for a consulting-grade tool.
- CI depends on it: the ledger completeness, backlog reconciliation and UAT gates read the tracked files in the
  `Linux Full Suite` job. Full exclusion would require reworking those gates.
- The risk the review raised — publishing a roadmap to live vulnerabilities — is handled by the embargo rule and
  by phase artifacts staying untracked, not by hiding the ledger.

## Consequences

- No file changes are needed to adopt this decision; it records the convention already in force since Phase 120.
- Any new file that should be public must be force-added deliberately; the default remains "not published".
- Revisit if a security finding ever needs to reference planning detail publicly, or if the project stops being
  public.
