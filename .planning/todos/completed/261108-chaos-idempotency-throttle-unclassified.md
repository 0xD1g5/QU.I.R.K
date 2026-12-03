---
type: todo
created: 2026-11-08
title: Registry pull throttle misread as plain first-up failure in chaos idempotency test
source: Phase 235.4 (5.28.2 release walkthrough and go/no-go)
priority: medium
area: tests/test_chaos_lab_idempotency.py
status: completed
resolves_phase: 245
owner: null
---

# Registry pull throttle misread as plain first-up failure in chaos idempotency test

Kind: product-test

Ledger note: .planning/LEDGER.md is not on this branch. This item belongs in LEDGER.md (id `261108-chaos-idempotency-throttle-unclassified`) when PR #70 lands.

## Observed

`test_profile_re_up_is_idempotent[adcs]` and `[broker]` failed on main at M (Python CI 42502514911, Linux Full Suite) with `error from registry: retry-after: ...us, allowed: 44000/minute`, a registry pull throttle, yet the test reported `registry_refusal=None control_probe=(None, None)`, so a transient infra failure read as a plain "first up failed". The identical tree (031d9394) passed twice. Fix: classify `retry-after` / `allowed: N/minute` (and HTTP 429 / toomanyrequests) as a registry refusal. Not a 5.28.2 blocker.

## Evidence

235.4-evidence/ci/main-at-merge.json (Phase 235.4 evidence directory, untracked).

## Feasibility & Effort

Small (1-2h): extend the refusal classifier and add a unit case.

## Resolution

**Closed 2026-12-02** (Phase 245, merged to main via PR #110, merge 3598770c). Fixed in e6c2a882, 09e7248d, 17865ec1: tests/chaos_registry_probe.py classifies a first-`up` registry throttle (`retry-after` / `allowed: N/minute` / 429 / toomanyrequests), an apt-mirror outage (`W: Failed to fetch <url>  <network error>`) and a port bind; tests/test_chaos_lab_idempotency.py retries the first `up` once (one `down`, 25 s wait) and skips with a named reason only on a second skippable failure; a port bind is retried but never skipped, a misspelled package on a healthy mirror fails, and an AST guard keeps the second `up` a bare assertion (SUITE-04). Fixtures under tests/fixtures/chaos_infra/ are excerpts of the real PR #95, PR #97 (bionic, jammy) and PR #109 runs plus a local near miss. tests/test_chaos_registry_probe.py failed 26 nodes on the pre-fix code. The port-bind ephemeral-range hypothesis stays open as 261118-chaos-idempotency-port-bind-flake.
