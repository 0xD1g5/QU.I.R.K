---
phase: 249-dead-setting-truth
plan: 03
subsystem: scanner/target_expander
tags: [CFG-05, exclude_ips, cidr]
requires: []
provides: [build_exclude_matcher]
affects: [quirk/scanner/target_expander.py, quirk/errors.py, docs/error-codes.md]
key-files:
  modified: [quirk/scanner/target_expander.py, quirk/errors.py, docs/error-codes.md, tests/test_operator_hint_resolver.py]
  created: [tests/test_exclude_cidr.py]
decisions:
  - "One shared build_exclude_matcher (addresses, CIDR strict=False, case-insensitive hostnames); invalid '/' entries warn once and are ignored"
metrics:
  tasks: 2
  completed: 2026-12-04
---

# Phase 249 Plan 03: CIDR/hostname exclude_ips Summary

`targets.exclude_ips` now accepts IPv4/IPv6 addresses, CIDR ranges and exact hostnames through one shared `build_exclude_matcher`, used by `expand_targets` (which now also filters fqdns) and `_expand_and_dedup_hosts`.

## Commits
- 1cf5c0cb feat(249-03): shared exclude matcher handles CIDR ranges and hostnames
- f7d147ed fix(249-03): TLS-002/SSH-002 hints say exclude_ips accepts CIDR and hostnames

## Verification (real runs)
- RED: tests/test_exclude_cidr.py failed at collection (ImportError build_exclude_matcher), exit=2.
- tests/test_exclude_cidr.py + test_extras_concurrency_expander.py: 34 passed, exit=0.
- Target parser/consumer/jobs files: 705 passed, exit=0.
- test_operator_hint_resolver.py + test_error_codes_freshness.py + test_doc_claim_ledger_gate.py: 88 passed, exit=0 (no ledger rows broken).
- Sweep `-k "expand or exclude or target"`: 3025 passed, 5 xfailed, exit=0.
- `grep exclude_set` in target_expander.py: none; `build_exclude_matcher(` count 3.

## Deviations
None. run_scan.py::_filter_excludes untouched (plan 249-08). No tracking-file writes.

## Self-Check: PASSED (commits 1cf5c0cb, f7d147ed present; files exist)
