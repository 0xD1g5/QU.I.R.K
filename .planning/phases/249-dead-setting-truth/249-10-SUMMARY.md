---
phase: 249-dead-setting-truth
plan: 10
subsystem: config/profiles
tags: [CFG-03, D-09, A-02, A-06]
requires: [249-06]
provides: [ScanCfg._user_set_fields, _PROFILE_SCAN_PRESETS]
key-files:
  modified: [quirk/config.py, quirk/engine/profiles.py, tests/test_profiles.py]
  created: [tests/test_profile_explicit_precedence.py]
metrics:
  tasks: 2
  completed: 2026-12-04
---

# Phase 249 Plan 10: Profiles stop overwriting explicit values Summary

`config_from_dict` stamps `ScanCfg._user_set_fields` (scan keys written plus `timeouts.<k>`, applied legacy keys included), and `apply_profile` applies a small preset table only to fields not in that set, with unset values identical to before.

## Commits
- f7b31295 feat(249-10): stamp ScanCfg._user_set_fields at config load
- 7afb76f6 feat(249-10): profiles fill only unset scan fields

## Verification (real runs)
- RED: tests/test_profile_explicit_precedence.py before any change: 24 failed, 16 passed, exit=1 (stamping, quick/deep explicit survival, ssh 200 under none/standard/deep clobbered, legacy key, overlay, DeprecationWarning).
- Task 1 set (precedence stamping tests + closure_verification + timeouts_config + config_unknown_key_warning): 61 passed, exit=0.
- Task 2 consumer set (precedence, profiles, effective_route, advanced_scan_fields_overlay, broker_config_and_profile, email_findings, job_config_scope, build_job_config_connectors_overlay): 154 passed, exit=0; second set (effective_connectors_overlay, combined_overlays_regression, scheduler_dispatch_profile): 25 passed, exit=0.
- Final: precedence + profiles + closure_verification + effective_route: 116 passed, exit=0.
- Plan sweep `tests -k "profile or preview or effective"`: 231 passed, 1 xfailed, 3 xpassed, exit=0.
- compileall quirk: exit=0. grep for `_set_if_default|base_*_default` in profiles.py: none.

## Deviations
- tests/test_profiles.py: `test_profiles_standard_branch_no_op_calls_removed` asserted exactly one `_set_if_default` call (ssh_concurrency 150 overwrite). Replaced by a test that the helper and baseline constants are gone (D-09). The standard preset table is empty, so ssh_concurrency stays 100 (A-02).
- Task 1 commit includes the whole precedence test file; its profile-matrix tests were RED until Task 2.
- Removed the dead baseline `_set_if_unset` block (fields are never None on a real ScanCfg) along with the helper.
- Safe-mode block untouched; it still writes through the deprecated `*_timeout_seconds` setters (emits DeprecationWarning only with safe_mode=True).

## Known Stubs
None. No tracking-file writes.

## Self-Check: PASSED (commits f7b31295, 7afb76f6 present)
