---
type: todo
created: 2026-10-13
source: Phase 224 GC3 sweep (ledger part 224-13, docs/configuration.md CLI Flag Reference (--db-path / --resume-scan-id))
priority: medium
area: run_scan.py (checkpoint writes)
status: pending
resolves_phase: null
owner: "999.136"
security_screening: not-sensitive
screened: 2026-12-09
screening_reason: Operator workflow gap with no untrusted actor; fixed.
---

# A CLI scan without `--db-path` writes no resume checkpoints, silently

Every `write_scan_checkpoint` call is gated on `if args.db_path:` (`run_scan.py:2488`, `:2673`, `:2718`).
`args.db_path` is not defaulted from `cfg.output.db_path`, so a scan run without `--db-path` writes 0
checkpoints (fork probe: 0 vs 8 with the flag) and `--resume-scan-id` later has nothing to resume. No warning
is printed. docs/configuration.md now says resume needs `--db-path`.

- [ ] Default `args.db_path` to `cfg.output.db_path` (or warn when resume is impossible).

## Feasibility & Effort

- **Feasibility: CONFIRMED.**
- **Effort: S.**
- **Unknowns:** the `--db-path` silent no-op trap on an uninitialised file (init_db only initialises cfg.output.db_path) must be handled together.
- **Spike:** no.

## Resolution

**Closed 2026-12-04** (v5.31 kickoff re-verification at main `48a504b2`). Already fixed by b745c49c
(Phase 237, `feat(237-02): checkpoints on every scan path and job run id stamped at start`), which is on
main: `run_scan.py:2774` resolves `_ckpt_db = args.db_path or cfg.output.db_path`, and the checkpoint
writes (e.g. `:3117`) use it, so a CLI scan without `--db-path` writes checkpoints to the configured DB.
The ledger row was never closed after 237.
