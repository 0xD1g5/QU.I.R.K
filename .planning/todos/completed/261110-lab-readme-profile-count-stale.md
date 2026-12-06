---
type: todo
created: 2026-12-04
source: "Phase 248 plan 05 (LEDGER-02); originally found 2026-11-10 (NEW-12)"
priority: low
area: quantum-chaos-enterprise-lab/README.md
status: completed
resolves_phase: 254
owner: "999.128"
---

# README says 18/19 named profiles

**Filed:** 2026-12-04 (Phase 248 plan 05; first recorded 2026-11-10 as NEW-12)
**Priority:** P3
**Status:** open

## Evidence

- Description: README says 18/19 named profiles; 30 exist
- Evidence: quantum-chaos-enterprise-lab/README.md:3,38

## What done looks like

- README profile count matches `docker compose config --profiles | wc -l`

Fixing the lab docs is Phase 254's work under 999.128.

## Resolution

The lab README says "Thirty named profiles" (line 3) and "30 named profiles + core" (line 47). The gate counts profiles from docker-compose.yml at run time, so a future profile change without a README edit fails it. Merged via `PR #123` (`8541b5be`). Evidence: tests/test_chaos_lab_doc_drift.py::test_lab_readme_profile_count_matches_compose; UAT-254-01.
