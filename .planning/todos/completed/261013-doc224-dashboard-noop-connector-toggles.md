---
type: todo
created: 2026-10-13
source: Phase 224 GC3 sweep (ledger part 224-12, docs/configuration.md Per-surface connector coverage)
priority: medium
area: src/dashboard/src/components/ConnectorsPanel.tsx, quirk/dashboard/api/routes/jobs.py, run_scan.py
status: pending
resolves_phase: 250
owner: "999.137"
---

# Connectors panel offers toggles that do nothing on a dashboard scan

- `enable_nmap`: every dashboard job runs `run_scan --config ...` (`quirk/dashboard/api/routes/jobs.py:924-941`),
  and with `--config` `run_scan.py:2004-2005` overwrites `connectors.enable_nmap` from `--discovery`. Only the
  nmap checkbox matters.
- `enable_codesign`: nothing reads it; code signing runs only with `--inventory-code-signing`
  (`run_scan.py:1729`, `:3761`), which the job argv never adds.
- `enable_recurring_otics` matters only to the scheduler.

`validate_connectors_overlay` accepts all of them. docs/configuration.md now says the first two have no
effect on a dashboard scan.

- [ ] Hide or disable these toggles, or map `enable_nmap` to the nmap checkbox and `enable_codesign` to the flag.

## Feasibility & Effort

- **Feasibility: CONFIRMED** (source; fork probe of the overlay validator).
- **Effort: S.**
- **Unknowns:** whether CLI YAML users also expect `enable_nmap: true` to work (it is ignored there too).
- **Spike:** no.

## Resolution

Closed 2026-12-05 by Phase 250 (Dashboard Settings Parity). The no-op toggles (enable_nmap panel switch, enable_recurring_otics, enable_authenticated_mode) are no longer offered and old payloads are accepted and ignored with a warning; the Code Signing switch adds `--inventory-code-signing`; YAML `enable_nmap` / `enable_codesign` now take effect unless an explicit flag is given. Evidence: tests/test_dashboard_toggles_reach_scan.py, tests/test_advanced_fields_reach_scan.py, tests/test_codesign_yaml_and_argv.py. Merged via PR #119 (merge 5b37db3c).
