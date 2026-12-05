---
phase: 249-dead-setting-truth
plan: 04
subsystem: dashboard-api
tags: [CFG-02, retry-retirement, jobs-api, uat]
requirements: [CFG-02]
key-files:
  modified:
    - quirk/dashboard/api/schemas.py
    - quirk/dashboard/api/routes/jobs.py
    - tests/test_advanced_fields_422_gate.py
    - tests/test_advanced_scan_fields_overlay.py
    - docs/UAT-SERIES.md
    - docs/uat-coverage-gaps.md
decisions:
  - "Bounds on the three retired retry fields are kept (an out-of-range value still 422s); only the base<=max validator was removed."
metrics:
  completed: 2026-12-04
---

# Phase 249 Plan 04: Job API accepts and ignores retired retry fields

AdvancedScanFields keeps `retry_count` / `retry_backoff_base_seconds` / `retry_backoff_max_seconds` (deprecated, `extra="forbid"` unchanged), the base<=max validator is gone, and `build_advanced_overlays` writes no `scan.retry` table, logging `'scan.retry.<key>' has no effect and will be removed` once per retry field present (key path only, never the value).

## Commits
- b7cc81f2 feat(249-04): job API accepts and ignores retired retry fields
- 455692ae docs(249-04): re-disposition UAT-198-03 to retired retry behaviour

## Changes
- `"retry"` removed from `_KNOWN_SCAN_OVERLAY_KEYS` and `_SCAN_OVERLAY_SUBTABLE_KEYS`; new `_RETIRED_RETRY_FIELDS` mapping in jobs.py.
- Tests: `test_old_retry_payload_accepted_without_422`, `test_old_retry_payload_overlay_writes_no_retry_and_warns`, `test_no_retry_fields_no_warning` added; backoff-order and retry-overlay tests rewritten; the `cfg.scan.retry.retry_count == 3` round-trip now uses a `timeouts.tls_seconds` overlay (scan.retry is removed from ScanCfg in 249-11, not here).
- UAT-198-03 re-dispositioned PASS with a Superseded (Phase 249, D-03) line and 3 cited nodes; `docs/uat-coverage-gaps.md` regenerated (1 line). `docs/uat-disposition-ledger.jsonl` untouched (A-07).

## Verification (real output)
- tests/test_advanced_fields_422_gate.py + test_advanced_scan_fields_overlay.py + test_build_job_config_connectors_overlay.py: 107 passed, exit=0
- test_jobs_api, test_jobs_connector_422_gate, test_config_effective_route, test_combined_overlays_regression, test_config_effective_connectors_overlay: 64 passed, 1 skipped, exit=0
- UAT gates (zero_undispositioned, disposition_integrity, coverage_gaps_freshness, worklist_reconciliation) + test_doc_claim_ledger_gate: 146 passed, 5 deselected, exit=0 (no broken doc-claim rows for 249-12)
- Sweep `-k "jobs or advanced or overlay or preview"`: 237 passed, 1 skipped, exit=0

## Deviations
None. quirk/config.py and config_preview.py untouched (249-11).

## Residuals
Dashboard panel retry controls remain until 249-05; ScanCfg.retry until 249-11. No tracking files modified.

## Self-Check: PASSED (both commits present in git log; files verified by test runs)
