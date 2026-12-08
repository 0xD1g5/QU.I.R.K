---
type: todo
created: 2026-11-16
source: Phase 236 review WR-04 and WR-05 (236-REVIEW.md), filed by plan 236-09
priority: low
area: tests/test_severity_divergence_behaviour.py
status: completed
resolves_phase:
owner: "999.132"
---

# The divergence gate keys on severity not title, and one disposition absorbs every residual at its key

WR-04: `_disposition_key` matches any title at a residual's `(host, port, severity)` key and returns the first ledger match, so one
disposition can absorb several residuals in a family. WR-05: the diff keys on severity, not canonical title, which departs from
D-07's wording; a same-severity substitution on one host:port is invisible to the gate.

Fix: match each residual's own title and assert expected residual counts per entry; add a title-aware second pass for bridged titles.

## Feasibility & Effort

**Feasibility: HIGH.** Test-only. **Effort: M.** Needs care so the three existing dispositions keep matching.

## Resolution

The divergence gate keys on canonical finding titles with exact per-residual counts, has a population leg and a row-order-invariance leg, and is mutation-proven red with empty dispositions. At close all three disposition dicts (SEVERITY_DIVERGENCES, POPULATION_DIVERGENCES, UNBRIDGED_DASHBOARD_TITLES) are empty. Merged via PR #127. Evidence: tests/test_severity_divergence_behaviour.py::test_gate_is_red_with_empty_dispositions and ::test_title_substitution_is_red_on_new_gate_and_blind_on_old_key. Closed 2026-12-08 (merge commit 06b606c3).
