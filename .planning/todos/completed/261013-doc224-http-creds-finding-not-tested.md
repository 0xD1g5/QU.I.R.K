---
type: todo
created: 2026-10-13
source: Phase 224 GC3 sweep (ledger parts 224-12/224-13, docs/configuration.md REST Fuzzing findings table)
priority: low
area: quirk/scanner/rest_fuzzer.py
status: pending
resolves_phase: 266
owner: "999.136"
security_screening: not-sensitive
screened: 2026-12-09
screening_reason: Finding-accuracy gap raised from spec text alone; this path sends no credential and no untrusted party gains data or bypasses a control.
---

# `http_creds` HIGH finding is raised without testing the endpoint

`quirk/scanner/rest_fuzzer.py:699` raises "HTTP-only credential transmission" (HIGH, feeds
`agility_fuzz_crypto_posture_ratio`) for any spec-declared `http://` URL whenever an `--auth-*` credential
exists. It never sends the credential to see whether the endpoint accepts it (the comment says "Open
Question 2 resolution"). docs/configuration.md's finding table now says what triggers it.

- [ ] Decide: keep the finding as a spec-level risk (and rename/describe it so), or test acceptance.

## Feasibility & Effort

- **Feasibility: LIKELY** (design gap, not a crash).
- **Effort: S-M**, since sending a credential over HTTP needs a safety decision.
- **Unknowns:** the scoring impact of re-labelling.
- **Spike:** no.

## Resolution

Fixed in Phase 266 API and Identity Detection Truth on stacked branch `v533-open` (see .planning/phases/266-api-and-identity-detection-truth/ SUMMARYs for the plan commits); phase closed beead921 at CI-green f7e8dde5 (Python CI 51128524257), verification human_needed 5/5. The LEDGER.md row stays OPEN until the v5.33 milestone PR merges to `main` (LEDGER rule 3); this todo moved at the phase close because its `resolves_phase: 266` pointer would otherwise dangle (tests/test_backlog_reconciliation_gate.py).
