---
phase: 249-dead-setting-truth
plan: 09
subsystem: notify
tags: [CFG-06, D-13, A-04]
requires: [249-06]
provides: [lifecycle notifications follow the scan's own config]
key-files:
  created: [tests/test_lifecycle_notify_scan_config.py]
  modified: [quirk/scanner/hardware_drift.py, quirk/notify/dispatcher.py]
metrics:
  tasks: 2
  completed: 2026-12-04
---

# Phase 249 Plan 09: Lifecycle notifications follow the scan config Summary

persist_and_reconcile now passes `cfg.source_path` to the dispatcher; the scan config's `notifications:` block wins when present, otherwise QUIRK_CONFIG_PATH. Scheduler path unchanged.

## Commits
- 933226ab feat(249-09): lifecycle notifications follow the scan's own config

## RED
Before the change: 3 failed, 3 passed (test_scan_config_only, test_scan_false_beats_env_true, test_fork_b3_probe_shape failed; env-fallback, cfg=None and scheduler-unchanged cases passed as expected).

## Verification (real runs)
- tests/test_lifecycle_notify_scan_config.py + test_hardware_lifecycle_notify_hook.py + test_notify_hardware_lifecycle.py + test_notify_config.py: 51 passed, exit=0.
- compileall of the two modules: exit=0.
- `grep` finds `config_path=getattr(cfg, "source_path", None) if cfg is not None else None` at hardware_drift.py:445.
- Scheduler test asserts `dispatch_notifications` calls `load_notifications_config()` with no args.

## Fork B3 probe (Task 2)
Command: `env -u QUIRK_CONFIG_PATH .venv/bin/python .planning/milestones/v5.27-phases/224-doc-claim-ledger-verification/work/probes/gc2-b3-lifecycle-notify-config-probe.py`
Output: `QUIRK_CONFIG_PATH unset: rows = 0`; `QUIRK_CONFIG_PATH=<config>: rows = 1 [('webhook','failed',...)]` (SSRF guard blocked the TEST-NET URL, so nothing left the host).
This is identical to the pre-fix verdict in the todo (0 vs 1) because the probe calls `dispatch_hardware_lifecycle_notifications` directly and never passes a config path, so it cannot exercise the fix. Per plan, the probe was left unedited and `test_fork_b3_probe_shape` reproduces its steps in-process through `persist_and_reconcile` with the config loaded by `load_config` and the env var unset: 1 row after the fix, 0 before. Evidence line for the 249-14 ledger close.

## Deviations
None to the plan scope. Test fixture note: the webhook channel needs `url_env` (not `url`), and a "worsened" crossing is Tier 2 -> Tier 1.
No tracking-file writes.

## Self-Check: PASSED (commit and files present)
