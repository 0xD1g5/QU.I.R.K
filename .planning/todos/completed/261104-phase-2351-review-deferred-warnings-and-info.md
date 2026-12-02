---
type: todo
created: 2026-11-04
source: "Phase 235.1 code review (235.1-REVIEW.md), items deferred by the orchestrator"
priority: low
area: scripts/release_smoke_inner.sh, scripts/score_attribution.py, quirk/cli/doctor_cmd.py, quirk/__init__.py, tests/
status: completed
completed: 2026-12-01
owner: "999.127"
target_release: "5.29"
---
# Phase 235.1 review: deferred warnings and info items

**Filed:** 2026-11-04. The orchestrator fixed the WR-01..06, IN-01, IN-02 and IN-07 review findings before plan 14 pushed,
because they contradicted claims in the [5.28.1] CHANGELOG. The items below cannot produce a false PASS or a false clean
result, so they were deferred. The full text and proposed fixes are in
`.planning/phases/235.1-install-source-scan-truth-fixes-inserted/235.1-REVIEW.md` (untracked; this summary is the durable copy).

- **WR-07** `scripts/release_smoke_inner.sh:94-118, 264-271`. README commands containing `cd`/`source`/`export` run
  in-shell with no watchdog, so a `cd … && pip install …` line can hang the leg. On the macOS/contributor legs the
  fallback watchdog kills only the wrapper shell, and orphaned pip/scan children can pollute later checks. It does not
  produce a false PASS: the leg hangs or FAILs.
- **WR-08** `tests/test_source_error_rows_score.py`. The test pins a headline of 81 with 3 domains "assessed" for a scan
  whose only source output is a failed repo. That scoring behaviour predates 235.1, but the test now records it as
  expected. Decide whether a zero-evidence domain should count as assessed, then re-pin the test.
- **WR-02 residual** (from fix 9a3cf374). A single source target that exits 0 with only semgrep error entries still
  records the phase `ran`, with one in-band error row. That row counts as a scan error and, since cb0b993c, is surfaced in
  `partial_failures`, so the result is not clean, but the phase status still reads `ran`. Plan 03 pins this shape as
  returning a row rather than raising. Decide whether an error-only result should record `failed`.
- **IN-03** `timeout -k 5` expiry can return 137, which skips the "timed out" diagnostic. The leg still FAILs.
- **IN-04** `score_attribution.evaluate` crashes instead of printing a FAIL line when the HTML score is missing. It still
  fails closed through a non-zero exit.
- **IN-05** Host-leg copies of the wheel and divergence set are not recorded in `COPY_FAILED`.
- **IN-06** Doctor reads `./config.yaml` without `encoding=`, a Windows cp1252 risk.
- **IN-08** Two tests use a row shape that differs from the one production emits.
- **IN-09** The `quirk/__init__.py` version fallback leaves helper names in the package namespace.

Found during verification (2026-11-05). These are INFO items, none of which can produce a PASS:
- `quirk --version`, `quirk doctor`, the fallback `quirk init` and the chromium launch probe in
  `release_smoke_inner.sh` still run without the watchdog. None of them installs or scans.
- `release_smoke.sh` never passes `Q_CMD_TIMEOUT` into the container or the `env -i` host leg, so the limit is always 900s
  and an operator cannot change it.
- `test_python315_leg_pip_calls_are_bounded` checks the script's source text. A behavioural test that hangs a fake pip
  on the 3.15 leg was run by hand during verification but is not committed.
- `run_readme_cmd` labels only rc 124 as "timed out" (137 still FAILs). Same class as IN-03.

## Feasibility & Effort

All are small and local: about one day in total. WR-08 needs a scoring decision first (it changes no code by itself).
WR-07's portable fix is a process-group kill (`setsid`, or `kill -- -$pgid`) on the fallback watchdog. Test it with the
existing stub-docker harness in `tests/test_release_smoke_harness.py`.

## Phase 242 update (2026-12-01)

Phase 242 fixed only the WR-02 residual (e56c04b2, on main via PR #103, merge 3411bf1f). WR-07, WR-08 and IN-03..IN-09 remain open and unscheduled, so the `resolves_phase: 242` pointer was removed at the Phase 242 close; the todo stays owned by the open cluster row 999.127.

## Resolution

**Closed 2026-12-01** (Phase 244, merged to main via PR #107, merge 9aa793c7). Item by item. **WR-07:** fixed in 41c86151. In-shell README commands run bounded in a child that hands back cwd and exports, and the no-`timeout` fallback kills the whole process group. **WR-08:** not fixed here; moved to its own unowned row 261201-wr08-zero-evidence-domain-counted-assessed (needs a scoring decision). **WR-02 residual:** fixed in Phase 242 at e56c04b2 (PR #103, merge 3411bf1f). **IN-03:** 41c86151, a 137 from `timeout -k` is labelled timed out (`timeout_note`). **IN-04:** ebecd4e4, a missing report score prints `SCORE-PARITY: FAIL report score missing`. **IN-05:** 41c86151, the host-leg wheel and divergence-set copies are recorded in COPY_FAILED. **IN-06:** ebecd4e4, doctor reads config.yaml as UTF-8. **IN-08(a):** stale premise, no code change. run_scan.py `_stamp_scan_session` (added in fb23b0de) backfills scanned_at for every endpoint, error/advisory rows included, so the test's row shape is the persisted one. **IN-08(b):** ebecd4e4, the fake `which` does a real lookup unless a name is declared missing or present (test-only). **IN-09:** ebecd4e4, the version fallback leaves the package namespace as packaged mode does, and its regex accepts a trailing comment. **Verification-time items:** (1) `quirk --version`, `quirk doctor`, the fallback `quirk init` and the chromium probe now run under `run_bounded` (41c86151). (2) release_smoke.sh passes Q_CMD_TIMEOUT into the container and the `env -i` host leg (41c86151). (3) The hand-run "fake pip hangs on the 3.15 leg" behaviour is now covered by committed behavioural nodes for `run_bounded`: test_fallback_watchdog_kills_grandchild, test_bounded_inshell_hang_is_killed and the mutation self-checks. (4) `run_readme_cmd` labels 137 as timed out (41c86151, test_run_readme_cmd_labels_137_timed_out). Pinned by tests/test_release_smoke_harness.py, tests/test_score_attribution.py, tests/test_doctor_cmd.py, tests/test_quirk_init_version_fallback.py and tests/test_missing_binary_skip.py (PKG-06).
