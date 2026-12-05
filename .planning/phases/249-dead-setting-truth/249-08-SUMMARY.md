---
phase: 249-dead-setting-truth
plan: 08
subsystem: scan/nmap-port-scope
tags: [CFG-06, CFG-05, custom-port-scope, exclude_ips]
requires: [249-03]
provides: [nmap_ports_for_scope, nmap_port_scope custom marker]
key-files:
  modified: [quirk/util/optional_extra.py, run_scan.py, quirk/dashboard/api/routes/jobs.py, quirk/intelligence/scope_signature.py, tests/test_nmap_ports_for_scope.py, tests/test_exclude_cidr.py, tests/test_job_config_scope.py, tests/test_scan_scope_signature.py]
decisions:
  - "custom scope sends exactly scan.ports_tls (+502 only with Modbus); non-custom scopes keep [22,80,8080,8000] extras"
  - "scope_signature treats 'custom' like unset, so digests are unchanged by the marker and differing custom port lists still differ"
metrics:
  tasks: 2
  completed: 2026-12-04
---

# Phase 249 Plan 08: Custom port scope and exclude matcher in run_scan Summary

`nmap_ports_for_scope` now builds the nmap port list in one tested place, the dashboard custom scope writes `scan.nmap_port_scope: "custom"`, and `run_scan._filter_excludes` uses the shared `build_exclude_matcher`.

## Commits
- ec2f6f1b feat(249-08): nmap_ports_for_scope helper; _filter_excludes on shared matcher
- 3010bc87 feat(249-08): custom port scope marker in job config; scope signature treats it as unset

## Verification (real runs)
- tests/test_nmap_ports_for_scope.py + test_exclude_cidr.py + test_optional_extra.py: 38 passed, exit=0 (before the call-boundary test was added); test_nmap_ports_for_scope.py alone with it: 7 passed, exit=0.
- test_job_config_scope + test_scan_scope_signature + test_nmap_ports_for_scope: 66 passed, exit=0.
- test_jobs_nmap_scope_cap, test_nmap_scope_args, test_nmap_provider, test_jobs_api, test_closure_verification: 95 passed, 1 skipped, exit=0.
- Sweep `tests -k "scope or jobs or closure or nmap"`: 468 passed, 1 skipped, 3 xfailed, exit=0.
- compileall on touched modules: exit 0.
- Call boundary: test_run_scan_custom_scope_passes_listed_ports_to_nmap drives real `run_scan.main()` (`--discovery nmap`, liveness mocked to RuntimeError) and asserts `run_nmap_discovery` got `ports=[443]`, `port_spec_override=None`.

## Deviations
- TDD RED-first was not observed: the helper/wiring were written before the tests, so the "failed before" criterion was not demonstrated by a run. Behavior is covered by the tests listed above.
- Reader grep for `nmap_port_scope`: no readers in `src/dashboard/src`; Python readers are run_scan.py (exact-string compares, so "custom" falls through to the helper), scope_signature.py (handled), config.py (comment owned by 249-10, not edited). `--discovery nmap` is required to reach the nmap path in main() (it overrides enable_nmap).
- nmap-missing fallback with a custom scope still uses `expand_targets` (builtin discovery), not the custom list; unchanged from before.

## Known Stubs
None. No tracking-file writes.

## Self-Check: PASSED (commits ec2f6f1b, 3010bc87 present)
