---
type: todo
created: 2026-12-04
source: "Phase 248 plan 05 (LEDGER-02); originally found 2026-11-10 (NEW-25)"
priority: low
area: quantum-chaos-enterprise-lab distributed and segmented oracles
status: completed
resolves_phase: 254
owner: "999.128"
---

# quirk-distributed vs quirk-dist

**Filed:** 2026-12-04 (Phase 248 plan 05; first recorded 2026-11-10 as NEW-25)
**Priority:** P3
**Status:** open

## Evidence

- Description: quirk-distributed vs quirk-dist; segmented oracle exec commands lack -p chaoslab
- Evidence: session transcript

## What done looks like

- Oracle project names match docker-compose.distributed.yml
- Segmented oracle exec commands carry -p chaoslab

Fixing the lab docs is Phase 254's work under 999.128.

## Resolution

The distributed oracle names `quirk-dist`, the project `lab.sh` and `scripts/distributed-e2e.sh` actually use, and every segmented-network exec command in the oracle, the lab README, `docs/chaos-lab.md` §3.24 and UAT-152-01 carries `-p chaoslab --profile segmented-network`. The documented segmented commands ran verbatim on 2026-12-06 with exit 0. Merged via `PR #123` (`8541b5be`). Evidence: tests/test_chaos_lab_doc_drift.py::test_distributed_oracle_names_real_project, ::test_segmented_exec_commands_carry_project; UAT-254-05.
