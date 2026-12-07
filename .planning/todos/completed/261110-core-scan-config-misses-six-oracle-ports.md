---
type: todo
created: 2026-12-04
source: "Phase 248 plan 05 (LEDGER-02); originally found 2026-11-10 (NEW-10)"
priority: low
area: config-lab-core.yaml, docs/chaos-lab.md §3.1
status: completed
resolves_phase: 254
owner: "999.128"
---

# core scan config misses six oracle ports

**Filed:** 2026-12-04 (Phase 248 plan 05; first recorded 2026-11-10 as NEW-10)
**Priority:** P3
**Status:** open

## Evidence

- Description: config-lab-core.yaml / chaos-lab.md §3.1 omit 11443 12443 8444 8000 2222 5555, so the documented core scan finds 4 of 10 oracle services
- Evidence: lab-run/core-doc vs core-full

## What done looks like

- The documented core scan config covers all ten core oracle services' ports
- docs/chaos-lab.md §3.1 lists the same ports

Fixing the lab docs is Phase 254's work under 999.128.

## Resolution

`quantum-chaos-enterprise-lab/scan-configs/config-lab-core.yaml` now lists every core service's host port in `scan.ports_tls` (11443, 8444, 8000, 2222, 5555 and 12443 added to the 17-port default), and the `docs/chaos-lab.md` §3.1 example is byte-equal to the file. The port set is re-derived from docker-compose.yml at test time, not from this todo's list. A live core scan on a scratch config and DB on 2026-12-06 found all 10 oracle services (254-evidence/lab-live/RESULT.md). Merged via `PR #123` (`8541b5be`). Evidence: tests/test_chaos_lab_doc_drift.py::test_core_scan_config_covers_core_service_ports, ::test_chaos_lab_core_example_equals_config; UAT-254-02, UAT-254-04.
