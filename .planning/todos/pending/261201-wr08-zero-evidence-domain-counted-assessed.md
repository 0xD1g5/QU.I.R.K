---
type: todo
created: 2026-12-01
source: "261104 WR-08, split by Phase 244 D-09"
priority: low
area: tests/test_source_error_rows_score.py, quirk/intelligence/scoring
status: pending
---
# WR-08: a zero-evidence domain is counted as assessed

Split from `261104-phase-2351-review-deferred-warnings-and-info.md` (item WR-08) by Phase 244 D-09 so that 261104 and
its cluster can close. This row has no cluster owner on purpose.

- **WR-08** `tests/test_source_error_rows_score.py`. The test pins a headline of 81 with 3 domains "assessed" for a scan
  whose only source output is a failed repo. That scoring behaviour predates 235.1, but the test now records it as
  expected. Decide whether a zero-evidence domain should count as assessed, then re-pin the test.

## Feasibility & Effort

Needs a scoring decision first: whether a domain with zero evidence counts as "assessed". The change itself changes no
code until that decision is made. Once decided, the scoring change (if any) is local to `quirk/intelligence/scoring`
and re-pinning `tests/test_source_error_rows_score.py` is small (well under a day). Any headline change must be checked
against the score-parity and golden-fixture tests.
