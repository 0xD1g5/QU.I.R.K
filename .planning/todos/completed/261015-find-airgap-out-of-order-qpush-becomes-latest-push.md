---
type: todo
created: 2026-10-15
source: Phase 229 (Finding & State Correctness) D-13 / Pitfall 8
priority: low
area: quirk/cli/console_cmd.py (_ingest_envelope, import-results)
status: pending
resolves_phase: 264
owner: "999.134"
---

# Importing an older .qpush after a newer one makes it the sensor's latest push

**Owner:** 999.134 (Trends, history, sensors and merge)

`SensorPush.received_at` is ingest time (`quirk/cli/console_cmd.py` around lines 521 and 537) and `import-results` skips the replay window, so importing an older air-gap `.qpush` after a newer one makes the older file the sensor latest push under the D-13 rule that merge uses.

- [ ] Order the latest push by the envelope capture time, or reject out-of-order imports.

## Feasibility & Effort

- **LIKELY**. Effort **S**. Unknown: whether envelopes carry a trustworthy capture time. Spike: no.

## Resolution

Fixed in Phase 264 Sensor History Truth (SENSOR-11, 046d8436 + c5669298 (+ review caps 0ca31e71, fd137e38)) on stacked branch `v533-open`; phase closed fe7a3189 at CI-green fd137e38 (Python CI 51009201969), verification human_needed 6/6. The LEDGER.md row stays OPEN until the v5.33 milestone PR merges to `main` (LEDGER rule 3: DONE needs evidence on main); this todo moved at the phase close because its `resolves_phase: 264` pointer would otherwise dangle (tests/test_backlog_reconciliation_gate.py).
