---
type: todo
created: 2026-10-15
source: Phase 229 (Finding & State Correctness) D-16 / Pitfall 7
priority: low
area: quirk/intelligence/trends.py (list_session_timestamps), quirk/cli/sensor_cmd.py
status: completed
resolves_phase: 270
owner: "999.135"
---

# Notifier treats a sensor push between two scans as the previous session

**Owner:** 999.135 (Notifications and ticketing)

Rows with a NULL `scan_run_id` (sensor pushes) remain millisecond legacy sessions in `list_session_timestamps`, and sensor `scanned_at` is whole-second per stage (`quirk/cli/sensor_cmd.py` around lines 364-370). A sensor push that lands between two scheduled scans therefore becomes the "previous" session for drift notifications. The `/api/trends` grouping behaves the same way.

- [ ] Decide whether sensor pushes should form their own session stream.

## Feasibility & Effort

- **LIKELY**. Effort **S-M**. Unknown: whether the Trends page should change in step. Spike: no.

## Resolution (Phase 270, 2026-12-24)

- [x] Fixed by 270-03 `ba8cbfaf`: the drift notifier pairs scan runs only (`list_session_timestamps(scan_runs_only=True)`); Trends is unchanged and no score input moved (SCORING_VERSION 4.1). Evidence: `tests/test_notify_session_identity.py`, `tests/test_trends_complete_sessions.py::test_trends_api_sensor_push_unchanged`. Trends pairing is ledger row `261224-trends-pairs-sensor-push-with-scan-run`. Phase 270 VERIFICATION and branch CI at the close sha (6175db83) are recorded in 270-VERIFICATION.md. Ledger rows stay OPEN with branch evidence until the v5.34 milestone PR merges to main.
