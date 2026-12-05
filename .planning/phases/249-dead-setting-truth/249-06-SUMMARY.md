---
phase: 249-dead-setting-truth
plan: 06
subsystem: config
tags: [CFG-04, CFG-06, yaml, CONFIG-005]
requires: [249-01, 249-03]
provides: [safe_load_strict, DuplicateKeyError, CONFIG-005, AppConfig.source_path]
key-files:
  created: [quirk/util/yaml_strict.py, tests/test_yaml_duplicate_keys.py]
  modified: [quirk/config.py, quirk/errors.py, run_scan.py, docs/error-codes.md]
metrics:
  tasks: 2
  completed: 2026-12-04
---

# Phase 249 Plan 06: Duplicate YAML key refusal Summary

`load_config` now refuses duplicate mapping keys with `QRK-CONFIG-005` naming the key path and both line numbers (never values); `load_config` also stamps `cfg.source_path` as a plain, non-field attribute.

## Commits
- ba7d541f feat(249-06): strict YAML loader refusing duplicate mapping keys
- (task 2) feat(249-06): refuse duplicate config keys with QRK-CONFIG-005

## Verification (real runs)
- Task 1 loader tests: 10 passed, exit=0.
- yaml dup + closure_verification + error_codes_freshness + operator_hint_resolver + config_unknown_key_warning + doc_claim_ledger_gate: 155 passed, exit=0.
- test_config, security_config, timeouts_config, cli_db_resolution, chaos_lab_config_example_loads, api_auth: 86 passed, exit=0.
- compileall quirk run_scan.py: exit=0.
- Sweep `-k "config or vertical or cors"`: 994 passed, exit=0.
- `grep yaml.safe_load( quirk/config.py`: none; `safe_load_strict(` count 2.

## Notes
- get_vertical warns on duplicate; get_cors_origins warns with CONFIG-005 then uses default origins.
- `_resolve_db_path` callers surface the coded message on one line via `_db_resolution_error`.
- run_scan.py `--config` handler catches ValueError/OSError/YAMLError -> stderr, exit 1.
- Source-path test uses repo `config.yaml` (no config.example.yaml exists).

## Deviations
None. No tracking-file writes.

## Self-Check: PASSED (commits and files present)
