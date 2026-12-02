---
type: todo
created: 2026-10-13
source: Phase 224 GC3-R3 (part 05, docs/report-interpretation.md §27 scanner build)
priority: low
area: quirk/build_stamp.py
status: completed
completed: 2026-12-01
resolves_phase: 244
owner: "999.129"
---

# Scanner build stamp reports the commit of an unrelated parent git checkout

`scanner_build_stamp()` walks every parent of the installed package looking for `.git`
(`quirk/build_stamp.py:54` `for parent in [start, *start.parents]:`). A wheel installed into a venv inside any git
checkout reports that checkout's HEAD as the "Scanner build", recreating the misattribution the stamp exists to
prevent. Probe `gc3-r3-f7-build-stamp-parent-git-probe.py`.

When fixed, update docs/report-interpretation.md §27 (the `.git` lookup paragraph).

## Feasibility & Effort

- **Verdict: CONFIRMED, effort S.** `build_stamp.py:54`.
- Fix: stop the walk at site-packages/dist-packages, or accept `.git` only when the same directory holds a pyproject.toml with `name = "quirk-scanner"` (`pyproject.toml:6`); extend `tests/test_build_stamp.py`.

## Resolution

**Closed 2026-12-01** (Phase 244, merged to main via PR #107, merge 9aa793c7). Fixed in 0a8f0aab: quirk/build_stamp.py reads only its own repository, so an installed copy inside a foreign checkout reports `unknown`. report-interpretation was updated in 0a8f0aab and the build-stamp docs in 06f52f85. Pinned by tests/test_build_stamp.py (PKG-06).
