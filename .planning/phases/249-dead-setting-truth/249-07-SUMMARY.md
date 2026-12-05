---
phase: 249-dead-setting-truth
plan: 07
subsystem: config
tags: [CFG-04, yaml, CONFIG-005]
requires: [249-06]
provides: [run-time YAML loader inventory gate, strict loaders everywhere operator YAML is read]
key-files:
  created: [tests/test_yaml_strict_loader_inventory.py, tests/test_yaml_strict_cli_loaders.py, tests/test_yaml_strict_service_loaders.py]
  modified: [quirk/cli/token_cmd.py, quirk/cli/doctor_cmd.py, quirk/cli/schedule_cmd.py, quirk/cli/scheduler_cmd.py, quirk/cli/sensor_cmd.py, quirk/report_profiles.py, quirk/notify/config.py, quirk/siem/config.py, quirk/ticketing/config.py, quirk/util/server_config.py, quirk/util/target_trust.py, quirk/dashboard/api/routes/sensor.py, quirk/dashboard/api/routes/reports.py, quirk/dashboard/api/routes/exposure_map.py]
metrics:
  tasks: 3
  completed: 2026-12-04
---

# Phase 249 Plan 07: Strict loaders everywhere + inventory gate Summary

Every operator-YAML loader under quirk/ now uses `safe_load_strict`; every `load_config` caller surfaces CONFIG-005; an AST gate regenerates both site sets from source on each run.

## Commits
- 0fca1a53 test(249-07): run-time inventory gate for YAML loaders and load_config callers
- d17971e9 feat(249-07): strict YAML loading and CONFIG-005 handling in CLI loaders
- 4e9aebde feat(249-07): strict YAML loading in service loaders; catch-all callers warn on CONFIG-005

## RED (Task 1)
`test_every_yaml_load_is_strict_or_exempt` failed listing 16 sites: doctor_cmd (_check_config, _load_connectors), schedule_cmd._config_has_authenticated_mode, scheduler_cmd._materialize_scan_config, sensor_cmd (_cmd_enroll, _cmd_export_results, _cmd_push), token_cmd (_write_token_to_config, run_token), routes/sensor._load_auto_merge_config, notify load_notifications_config, report_profiles.load_profile, siem load_siem_config, ticketing load_ticketing_config, server_config._read_once, target_trust._kubeconfig_server_hosts. The behaviour tests in Tasks 2/3 were written after the code (not RED-first); the inventory gate was the RED step.

## Dispositions
- EXEMPT (exactly 2): source_scanner._bundled_rule_ids, openapi_scanner._parse_spec_dict.
- load_config callers (9): get_cors_origins warns (249-06); reports._output_directory and exposure_map._declared_crown_jewels warn (WARNING with CONFIG-005 + key path); scheduler_cmd.run_scheduler (preflight coded exit 1) and _dispatch_schedule (marks run failed, ERROR log); report_cmd._run_save coded exit; config_preview.resolve_effective_config machine-written; run_scan._resolve_db_path propagates; run_scan.main coded exit. `run_scheduler` was added by this plan (the gate caught it).
- schedule_cmd: `_config_has_authenticated_mode` re-raises DuplicateKeyError (coded CONFIG-005 exit 1 at `_cmd_add` and `run_scheduler`); all other parse errors still fail closed to SCHED-AUTH-001.
- Server config duplicate key: ServerConfigError text now names key path and lines, so dashboard job submission returns 503 DASHBOARD-014 (Pitfall 10; CHANGELOG note belongs to 249-13).

## Verification (real runs)
- Task 1: 6 tests, 4 failed (RED) before Tasks 2/3.
- Task 2 files (cli loaders, token, doctor, schedule, schedule_auth_reject, scheduler, report_profiles): 106 passed, exit=0.
- Task 3 files + inventory: 221 passed, 1 xfailed, then after recording run_scheduler caller: yaml_strict trio 19 passed, exit=0.
- compileall quirk: exit=0. `grep yaml.safe_load(` in quirk: only the two exempt scanner sites.
- Sweep `-k "notify or server_config or ..."`: 3102 passed, 1 failed, exit=1. The failure is `tests/test_check_in_scheduling.py::test_only_one_check_in_entry_point_exists`: it globs `**/*.py` and finds `run_scan.py` copies inside leftover untracked `.pytest-bt-248-full/` and `.pytest-bt-v531/` public-clone dirs in the repo root. Environmental, unrelated to this plan (cleanup of those dirs fixes it).

## Deviations
None to the plan. quirk/config.py untouched. No tracking-file writes.

## Self-Check: PASSED (commits and files present)
