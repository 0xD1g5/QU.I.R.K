---
type: todo
created: 2026-12-04
source: "Phase 248 plan 05 (LEDGER-02); originally found 2026-11-10 (NEW-11)"
priority: low
area: quantum-chaos-enterprise-lab oracles, README.md, docker-compose.yml comments, docs/UAT-SERIES.md
status: completed
resolves_phase: 254
owner: "999.128"
---

# lab docs cite nonexistent cli flags

**Filed:** 2026-12-04 (Phase 248 plan 05; first recorded 2026-11-10 as NEW-11)
**Priority:** P3
**Status:** open

## Evidence

- Description: --snmp-community, run_scan.py --target/--ports, bare quirk --targets-file (drops into the wizard) in oracles, README, compose comment and UAT-SERIES
- Evidence: quirk: error: unrecognized arguments: --snmp-community

## What done looks like

- Every CLI invocation in the lab docs parses against the real argparse surface

Fixing the lab docs is Phase 254's work under 999.128.

## Resolution

Every retired CLI form (`--snmp-community`, `run_scan.py --target/--ports/--host`, `--output`/`--output-dir` on commands that lack it, and a bare `quirk --targets-file` used to drive the lab) is replaced with the real config-driven command in the lab oracles, lab README, compose comments, `labs/` READMEs and oracles, `docs/chaos-lab.md` and the steps of seven UAT cases (Result lines unchanged). The drift gate scans all of them, including every UAT Prerequisites/Steps block, and its matcher ignores negative statements ("takes no `--output-dir`"). Merged via `PR #123` (`8541b5be`). Evidence: tests/test_chaos_lab_doc_drift.py::test_no_retired_cli_forms_in_lab_tree, ::test_no_retired_cli_forms_in_labs, ::test_no_retired_cli_forms_in_chaos_lab_guide, ::test_no_retired_cli_forms_in_uat_steps; UAT-254-03. Follow-ups not covered by this fix are their own OPEN rows: 261206-uat-67-bare-targets-file-expects-unattended-scan and 261206-uat-lab-sh-up-positional-profile-is-a-service-name.
