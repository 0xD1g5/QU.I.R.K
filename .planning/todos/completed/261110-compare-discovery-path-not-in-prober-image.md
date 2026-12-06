---
type: todo
created: 2026-12-04
source: "Phase 248 plan 05 (LEDGER-02); originally found 2026-11-10 (NEW-23)"
priority: low
area: quantum-chaos-enterprise-lab segmented-network docs, .dockerignore
status: completed
resolves_phase: 254
owner: "999.128"
---

# Documented in-image path for compare_discovery.py is excluded by .dockerignore:19

**Filed:** 2026-12-04 (Phase 248 plan 05; first recorded 2026-11-10 as NEW-23)
**Priority:** P3
**Status:** open

## Evidence

- Description: Documented in-image path for compare_discovery.py is excluded by .dockerignore:19
- Evidence: segnet-compare.log first attempt

## What done looks like

- The documented path for compare_discovery.py exists in the prober image, or the docs name a path that does

Fixing the lab docs is Phase 254's work under 999.128.

## Resolution

The docs no longer cite an in-image path that `.dockerignore` excludes. `compare_discovery.py` (its docstring) and `expected_results_segmented_network.md` now copy the script into `segnet-prober:/tmp` with `docker compose -p chaoslab --profile segmented-network cp`, run it there and copy `runs/` back. The sequence ran verbatim on 2026-12-06 with exit 0 (report compare-20261206-193634.json). Merged via `PR #123` (`8541b5be`). Evidence: tests/test_chaos_lab_doc_drift.py::test_no_doc_cites_dockerignored_in_image_path; UAT-254-05.
