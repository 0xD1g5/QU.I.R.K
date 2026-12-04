---
type: todo
created: 2026-12-04
source: "Phase 248 plan 05 (LEDGER-02); originally found 2026-11-10 (NEW-10)"
priority: low
area: config-lab-core.yaml, docs/chaos-lab.md §3.1
status: pending
resolves_phase: null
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
