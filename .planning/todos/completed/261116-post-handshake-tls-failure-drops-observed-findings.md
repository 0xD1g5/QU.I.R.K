---
type: todo
created: 2026-11-16
source: Phase 236-09 code review WR-02 (236-09-REVIEW.md)
priority: medium
area: quirk/scanner/tls_scanner.py, quirk/engine/findings_evaluator.py, quirk/dashboard/api/finding_derivation.py
status: completed
resolves_phase:
owner: "999.132"
---

# A TLS failure after a successful handshake drops real observations on both surfaces

`tls_scanner._scan_one_fallback` fills version and certificate columns from a successful handshake, then a later
capability-enumeration failure sets `scan_error`. Both surfaces now treat the row as a scan error, so true positives observed
in the handshake (legacy version, an expired certificate at CRITICAL) appear on neither surface, and the report's
replacement finding says the handshake was blocked when it succeeded. Parity holds (236-09), but it is parity on less
information.

## Feasibility & Effort

**Feasibility: MEDIUM.** Add one shared predicate, called by both surfaces, that separates post-handshake failures (keep the
observed-field findings) from pre-handshake failures (scan-error branch). **Effort: M.** Moves scores on both surfaces
together; needs new divergence families and a scanner-side marker or a reliable column-based test.

## Resolution

A TLS failure after a successful handshake (`is_post_handshake_failure`, quirk/util/tls_rows.py) keeps the findings already observed and adds a MEDIUM "TLS capability enumeration incomplete" on both surfaces. Score movement: tls_scan_error_with_fields 73 -> 60, tls_post_handshake_expired 71 -> 29 (256-SCORE-MOVEMENT.md). Merged via PR #127. Evidence: tests/test_post_handshake_failure_256.py. Cert-parse/blocker-reason decisions stay open as 261207-post-handshake-tls-scanner-decisions. Closed 2026-12-08 (merge commit 06b606c3).
