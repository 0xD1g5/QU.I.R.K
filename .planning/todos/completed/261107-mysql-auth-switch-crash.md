---
type: todo
created: 2026-11-08
title: MySQL 23306 scan fails with a client-library AttributeError
source: Phase 235.4 (5.28.2 release walkthrough and go/no-go)
priority: medium
area: quirk/scanner (MySQL path)
status: pending
resolves_phase: 241
owner: null
---

# MySQL 23306 scan fails with a client-library AttributeError

Kind: product

Ledger note: .planning/LEDGER.md is not on this branch. This item belongs in LEDGER.md (id `261107-mysql-auth-switch-crash`) when PR #70 lands.

## Observed

MySQL 23306 scan fails with `AttributeError: 'NoneType' object has no attribute 'is_auth_switch_request'` (client-library crash). The UI shows it honestly as a red Failed.

## Evidence

235.4-evidence/walkthrough/passA.md attempt 1 (Phase 235.4 evidence directory, untracked).

## Feasibility & Effort

Small to medium (1-3h): reproduce against the lab MySQL, catch the library crash and report a reasoned failure, or pin/upgrade the client.

## Resolution

**Closed 2026-12-01** (Phase 241, merged to main via PR #101, merge f747e8a4). Root cause: PyMySQL 1.2.1-1.2.3 dereference a missing `return` on the caching_sha2_password full-auth path (upstream PR #1271, fixed in #1275 / 1.2.4). Fixed in 2977bd64 (`PyMySQL>=1.2.4` floor in `[db]`) and ba02be7e (client-library errors recorded as unexpected_response, never unreachable). Plan 241-08 reproduced the crash 3/3 on the chaos-lab MySQL with 1.2.3 and showed 1.2.4 connecting and scanning cleanly (241-LAB-EVIDENCE.md, VERDICT reproduced-and-fixed).
