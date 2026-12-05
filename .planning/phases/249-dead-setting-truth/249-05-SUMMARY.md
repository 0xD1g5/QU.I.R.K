---
phase: 249-dead-setting-truth
plan: 05
requirements: [CFG-02]
key-files:
  modified:
    - src/dashboard/src/components/AdvancedPanel.tsx
    - src/dashboard/src/types/api.ts
    - src/dashboard/src/components/__tests__/AdvancedPanel.test.tsx
    - quirk/dashboard/static/
completed: 2026-12-04
---

# Phase 249 Plan 05: Retry controls removed from the Advanced panel

Removed the Retry count, Backoff base and Backoff max inputs; the group is now labelled "Timeouts"; retry fields dropped from `AdvancedScanFields`; bundle rebuilt.

## Commits
- 3c6df187 feat(249-05): remove retired retry controls from the Advanced panel

## Verification (real output)
- `npx vitest run src/components/__tests__/AdvancedPanel.test.tsx`: 15 passed, exit=0
- `npm run lint`: exit=0; `npm run build`: exit=0
- `scripts/check-bundle-freshness.sh` after commit: exit=0, "Bundle is fresh" (it exits 1 on the uncommitted rebuild, as designed)
- `grep -l "Retry count" quirk/dashboard/static/assets/*.js`: no match

## Deviations
- The vitest "clearing a previously set numeric field..." keeps its title and now uses timeout_ssh_seconds. The "backoff pair" test was replaced by the no-retry-controls test. No other src/dashboard code read the retry fields (grep). Title not cited in UAT-SERIES.md.
- RED-first was not run separately: the removal and test edit were made in one step; the new assertions would fail on the old panel by construction.
- Task 2: vault note drafted at /Users/digs/vaults/Digs/20_Dev-Work/QUIRK/Phases/Phase-249-Dead-Setting-Truth.md (status: active); outside the repo, nothing to commit.

## Known Stubs
None.

## Self-Check: PASSED (commit 3c6df187 exists; vault note and bundle verified above)
