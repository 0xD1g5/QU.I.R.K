---
type: todo
created: 2026-12-04
source: "Phase 248 plan 05 (LEDGER-02); originally found 2026-11-10 (NEW-11)"
priority: low
area: quantum-chaos-enterprise-lab oracles, README.md, docker-compose.yml comments, docs/UAT-SERIES.md
status: pending
resolves_phase: null
owner: "999.128"
---

# lab docs cite nonexistent cli flags

**Filed:** 2026-12-04 (Phase 248 plan 05; first recorded 2026-11-10 as NEW-11)
**Priority:** P3
**Status:** open

## Evidence

- Description: --snmp-community, run_scan.py --target/--ports, bare quirk --targets-file (drops into the wizard) in oracles, README, compose comment and UAT-SERIES
- Evidence: quirk: error: unrecognized arguments: --snmp-community

## What done looks like

- Every CLI invocation in the lab docs parses against the real argparse surface

Fixing the lab docs is Phase 254's work under 999.128.
