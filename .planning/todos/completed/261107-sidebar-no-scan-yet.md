---
type: todo
created: 2026-11-08
title: Sidebar footer reads 'No scan yet' after completed scans
source: Phase 235.4 (5.28.2 release walkthrough and go/no-go)
priority: low
area: src/dashboard sidebar
status: completed
resolves_phase: 269
owner: null
---

# Sidebar footer reads 'No scan yet' after completed scans

Kind: product

Ledger note: .planning/LEDGER.md is not on this branch. This item belongs in LEDGER.md (id `261107-sidebar-no-scan-yet`) when PR #70 lands.

## Observed

Sidebar footer reads "No scan yet" after completed scans.

## Evidence

passA.md and screenshots (Phase 235.4 evidence directory, untracked).

## Feasibility & Effort

Small (1-2h): find the footer's data source and why it ignores completed jobs.

## Resolution (Phase 269, 2026-12-24)

- [x] Fixed by 269-03 `08f83319` and review `6261b6ee`: the sidebar badge says "No scan yet" only when the scan list loaded and is empty; a fetch error has its own message and keeps any retained date. Evidence: ScanDateBadge vitest. Phase 269 VERIFICATION and branch CI at the close sha are recorded in 269-VERIFICATION.md. Ledger rows stay OPEN with branch evidence until the v5.34 milestone PR merges to main.
