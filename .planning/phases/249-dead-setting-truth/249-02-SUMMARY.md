---
phase: 249-dead-setting-truth
plan: 02
subsystem: remediation-closure
tags: [aliases, closure, CFG-02]
requires: []
provides:
  - quirk.util.identity_aliases.validate_alias_map / alias_host (one hop)
  - compute_closure(db_path, scan_run_id, *, aliases=None)
affects: [249-11 (config wiring), 249-12 (docs), 249-13 (LEDGER row)]
key-files:
  created:
    - quirk/util/identity_aliases.py
    - tests/test_identity_aliases.py
    - tests/test_remediation_aliases_closure.py
  modified:
    - quirk/intelligence/closure.py
    - tests/test_closure_verification.py
decisions:
  - "Hostname lookup is case-insensitive; the mapped value keeps operator spelling. IP literals canonicalised."
  - "Module lives in quirk/util/ (stdlib only) to avoid an import cycle with quirk/config.py (249-11)."
metrics:
  tasks: 2
  files: 5
  completed: 2026-12-04
---

# Phase 249 Plan 02: Remediation aliases in closure Summary

One-hop alias normaliser plus a keyword-only `aliases` parameter on `compute_closure`, so a finding whose host moved inside an unchanged scan scope reads as the same finding instead of carried-plus-new.

## Commits
- e3a1116b feat(249-02): add one-hop remediation alias normaliser
- 1d6653af feat(249-02): closure matches prior hosts through remediation aliases

## What was built
- `validate_alias_map(raw) -> (map, warnings)`: drops self-maps, cycles, chains (one warning each, never raises); `alias_host(host, map)`: exactly one hop.
- closure.py validates `aliases` at entry, then re-keys only PRIOR-side hosts: `prior_protocols_at`, `prior_live_families`, clause (e) (fingerprint recomputed with `TicketingChannel.compute_fingerprint` when the host is aliased), clause (c) endpoint key. `_detection_*`, `_live_families_at` and `_carry_forward` keep raw hosts; stored rows are never rewritten.
- Signature pin updated: positional `(db_path, scan_run_id)`, only extra parameter is KEYWORD_ONLY `aliases`.
- Fixture (A-05): unaliased move gives `refused_absent_endpoint == 1`, `closed == 0`, burndown total 2; `{OLD: NEW}` gives `unchanged >= 1`, `closed == 0`, `refused_absent_endpoint == 0`, burndown 1. A differing-digest control returns `refused_scope_mismatch == 1` for both, so the fixture is not vacuous. Note: comparability is gated on the signature `digest` (not `target_set_digest`), so the control varies the digest.

## Findings recorded for downstream plans
- **A2 (host storage):** `remediation_persist.py:283` stores `finding.get("host")` verbatim (no case/IP normalisation), and `compute_fingerprint` hashes `str(host)` raw. So the current scan's stored host must byte-match the alias VALUE; hence values keep operator spelling.
- **A-01 evidence for 249-13 LEDGER row / 249-12 docs:** `trends.py` joins findings across scans via `finding_key` (`quirk/intelligence/trends.py:314-334`); its callers (`quirk/dashboard/api/routes/trends.py`, `quirk/notify/dispatcher.py`) have no scan config in scope, so aliases do not reach trend deltas this phase. `burndown.py:143-191` is a single-scan read and follows closure's persisted rows (the aliased scenario shows burndown 1 vs 2).

## Verification (real output)
- RED: with pre-change closure.py, `tests/test_remediation_aliases_closure.py` -> 2 failed (aliased, scope-control), 2 passed, exit=1.
- Task 1: `tests/test_identity_aliases.py` 9 passed, exit=0.
- Task 2 named files (aliases_closure, closure_verification, closure_burndown, identity_aliases): 70 passed, exit=0.
- Adjacent (closure_events, closure_state_model_e2e, burndown_writer_load, burndown_render_sections, dashboard_closure_burndown): 126 passed, exit=0.
- Sweep `-k "closure or burndown or resurfac"`: 223 passed, 2 xfailed, 12769 deselected, exit=0.
- `python -m compileall` on both modules: exit 0.

## Deviations from Plan
- Task 1 tests and module were written together, so no separate RED run for the util module (RED was recorded for the closure behaviour only).
- The scope-mismatch control varies the signature `digest` rather than `target_set_digest` (the comparability gate keys on `digest`).

## Residuals
- Config wiring (load-time warnings, run_scan passing `cfg.remediation_aliases`) is plan 249-11; until then nothing in production passes `aliases`.
- No docs touched; no tracking files written.

## Self-Check: PASSED
Files exist, commits e3a1116b and 1d6653af present in `git log`.
