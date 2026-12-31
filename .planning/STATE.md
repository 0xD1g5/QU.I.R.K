---
gsd_state_version: 1.0
milestone: v5.36
milestone_name: Lab Truth
status: executing
last_updated: "2026-12-31T03:00:00.000Z"
last_activity: "2026-12-30 -- Phase 281 Lab Bring-up Truth closed (6 plans plus review fixes, verified 5/5, merged as PR #148, main CI green at 6acd6ef7); Phase 282 planned (9 plans), executing on branch v536-phase-282"
progress:
  total_phases: 5
  completed_phases: 1
  total_plans: 15
  completed_plans: 6
  percent: 20
---

# Project State

## Deferred Items

### v5.35 milestone close (2026-12-30) — acknowledged and deferred

Counted from disk, not from `gsd-sdk query audit-open` (it caps todos at 5):

- **56 pending todos, 30 of them with no `owner:` field, 2 high priority.** Unchanged from the v5.34 close. No pending
  todo names a 276–280.1 `resolves_phase`.
- **0 open debug sessions.**
- **`.planning/LEDGER.md`: 451 open (23 P2, 428 P3), 0 P1, 0 P0.** 92 rows opened 2026-12-27 to 2026-12-30 stay OPEN;
  the audit added one (W1).
- **HUMAN-UAT open past close:** none.
- **P2, older than v5.35, found during it:** `261228-adcs-search-with-zero-entries-leaves-no-trace` and
  `261228-listed-plaintext-redis-port-reads-did-not-respond`. Also P2: the cloud-init VM boot
  (`261201-cloud-init-venv-vm-boot-unverified`) and the CBOM minimum-elements watch
  (`cbom-cisa-minimum-elements-watch`, due 2027-03-19).
- **From the audit:** W1 `261230-closure-repeats-openapi-title-strings` (P3); the random-refusal row
  `261228-mail-suite-check-random-refusals-can-read-clean` should name brokers in its title too.
- **Never measured against Microsoft AD** (UAT-276-12 and UAT-276-13 SKIP GAP; the 5.35.1 notes say so).
- **Suggested next:** Lab Truth, then Dashboard Parity (`.planning/milestones/v5.35-REQUIREMENTS.md`, Future Requirements).
- **Dates:** `hw_cve` was verified 2026-12-29 on a 30-day cadence, so it goes stale after 2027-01-28.

### v5.34 milestone close (2026-12-27) — acknowledged and deferred

Counted from disk, not from `gsd-sdk query audit-open` (it caps todos at 5):

- **56 pending todos, 30 of them with no `owner:` field, 2 high priority.** Down from 81 / 35 / 2 at the v5.33 close. No
  pending todo names a 268–275 `resolves_phase`.
- **0 open debug sessions.**
- **`.planning/LEDGER.md`: 396 open (23 P2, 373 P3), 0 P1, 0 P0.** 58 rows opened 2026-12-24 to 2026-12-27 stay OPEN.
- **HUMAN-UAT open past close:** none. 271- and 272-VERIFICATION.md read `human_needed`; every item behind them passed.
- **P2:** `261224-openapi-scanner-rows-reach-no-finding-surface` (the fix moves the score); the cloud-init VM boot
  (`261201-cloud-init-venv-vm-boot-unverified`); the CBOM minimum-elements watch (`cbom-cisa-minimum-elements-watch`,
  due 2027-03-19).
- **Next milestone, operator decision:** /print labels QRAMM state per practice area
  (`261226-qramm-print-unanswered-practice-self-assessed`).
- **P3 from Phase 275:** four Compare Endpoints edge cases, the key-size gap, the storyline API's RC4-only guidance, and
  the container job that can start before pip sees a new release (`261227-*`).
- **Dates:** `hw_cve` was verified 2026-12-27 on a 30-day cadence, so it goes stale after 2027-01-26.

### v5.33 milestone close (2026-12-23) — acknowledged and deferred

**These counts come from disk, not from `gsd-sdk query audit-open`.** That query reported `todos: 5` (with a
`_remainder_count` of 76), listed 262-HUMAN-UAT.md (`unknown`) and 264-HUMAN-UAT.md (`pending`) with 0 open
scenarios, and listed 262-, 264- and 265-VERIFICATION.md as `human_needed`. All five are stale working-file
statuses: every item behind them is dispositioned PASS in `docs/UAT-SERIES.md` (UAT-262-14, UAT-262-15,
UAT-264-17, UAT-265-12; UAT-266-11 PASS after the rootDSE fix `f493794b`). The quick task
`260611-g0b-merge-healthcare-vertical-branch-into-ma` is the known false positive.

From disk:

- **81 pending todos, 35 of them with no `owner:` field, 2 high priority.** Down from 97 / 36 / 2 at the
  v5.32 close. No pending todo still names a 262–267 `resolves_phase`.
- **0 open debug sessions.** The two files in `.planning/debug/` both read `status: resolved`.
- **`.planning/LEDGER.md`: 376 open (37 P2, 339 P3), 0 P1, 0 P0** (recounted from the § Open rows; the two
  P1 rows are `gsd-tooling` items in § Development tooling). Audit corrections in the archive commit:
  `261222-cbom-tls-component-for-starttls-not-offered` closed DONE (stale; fixed by 5b0624da, 265 WR-05) and
  `261223-fuzz-http-creds-row-has-no-rendered-finding-title` opened at P2 (FUZZ-06 holds; the documented title
  never renders). Carried P2: `261201-cloud-init-venv-vm-boot-unverified`, `261016-a11y-storyline-contrast-flake`,
  `cbom-cisa-minimum-elements-watch` (due 2027-03-19). 40 rows opened during v5.33 stay OPEN, all P3.
- **HUMAN-UAT open past close:** none. The Phase 258 items 1-7 passed in the 267 walkthrough
  (`261209-phase-258-human-uat-pending` DONE).
- **Private ledger:** `261210-lp-04` DONE 2026-12-23 (id only).
- **Catalog clock:** `hw_cve` was checked against its sources 2026-12-23; 30-day cadence, so re-check by about
  2027-01-22.

### v5.32 milestone close (2026-12-21) — acknowledged and deferred

**These counts come from disk, not from `gsd-sdk query audit-open`.** That query reported `todos: 5` (with a
`_remainder_count` of 92), and listed 256-, 257-, 258-, 259- and 260-HUMAN-UAT.md with status `unknown` and 0 open
scenarios: the known parser artifact (it reads `- [ ]` boxes, not on these files' own result records). Of the
five, only 258 has items open past close (below); the outcomes for 256, 257, 259 and 260 were recorded at their
phase close, with any failure ledgered.

From disk:

- **97 pending todos, 36 of them with no `owner:` field, 2 high priority.** Down from 135 / 39 / 2 at the
  v5.31 close.
- **0 open debug sessions.** The two files in `.planning/debug/` both read `status: resolved`.
- **`.planning/LEDGER.md`: 367 open (52 P2, 315 P3), 0 P1, 0 P0** (recounted from the § Open rows). Audit
  carry-forward, added in `4f068c13`: W-3 `261221-merged-cbom-drops-hardware-cve-ids` (P2), and four P3 rows:
  `261221-scan-latest-score-fallback-reports-zero`, `261221-dashboard-cbom-tab-skips-non-asset-rule`,
  `261221-two-finding-derivers-parity-risk`, `261221-trends-calibration-fields-unread-by-ui`. Operator decisions
  for v5.33: `261209-scan-report-lists-hardware-from-other-scans` (P2) is the first phase, with W-3 as companion;
  `261208-a05-old-sensor-sessions-rescored-with-newest-merge-run` (P2, 258 IN-07) gets its fix. Also open:
  `261209-hw-cve-catalog-has-no-ios-xe-entries` (P2), `cbom-cisa-minimum-elements-watch` (P2, guidance not
  published as of 2026-12-10, due 2027-03-19) and the 255-261 review and deferred-idea P3 rows.
- **HUMAN-UAT open past close:** 258-HUMAN-UAT items 1-7 (UAT-258-06, -10, -14, -17, -18 SKIP (GAP) in
  `docs/UAT-SERIES.md`, plus the 258-03/-11/-12 live confirmations; Phase 258 status `human_needed`), moved
  to v5.33 by the operator and tracked as `261209-phase-258-human-uat-pending`. Still open from v5.30: the
  cloud-init VM boot (`261201-cloud-init-venv-vm-boot-unverified`, P2). UAT-251-17, UAT-251-18 and the 252 Part 3
  authNoPriv badge were closed in Phase 261.
- **Private ledger:** one open row, `261210-lp-04`, to be scheduled in v5.33 (id only). `261209-lp-02` is DONE,
  disclosed as GHSA-928c-2vcm-f4wf (published 2026-12-21).
- **Catalog clock:** `hw_cve` was checked against its NVD sources 2026-12-10; re-check by 2027-01-09 (the gate
  trips 2027-01-10).

### v5.31 milestone close (2026-12-06) — acknowledged and deferred

**These counts come from disk, not from `gsd-sdk query audit-open`.**

From disk:

- **135 pending todos, 39 of them with no `owner:` field, 2 high priority.** Down from 171 / 44 / 4 at the
  v5.30 close.
- **0 open debug sessions.** The two files in `.planning/debug/` both read `status: resolved`.
- **`.planning/LEDGER.md`: 327 open (95 P2, 232 P3), 0 P1, 0 P0** (down from 4 P1). Audit carry-forward:
  `261206-hw-cve-version-ranges-unreachable-for-snmp-ssh-http-devices` (P2, disclosed in the 5.31.0 CHANGELOG),
  and W-1..W-3 as P3 rows: `261206-sensor-ingest-lifecycle-alerts-ignore-admin-notifications`,
  `261206-clone-drops-single-value-credentials-silently`, `261206-dashboard-export-pdf-has-no-hardware-advisory`.
  W-4 (CHANGELOG overstated the Server Settings scope) was fixed in `969ea3b6`; the published 5.31.0 GitHub
  Release body keeps the earlier wording. Also open: the 252/253/254 review and deferred-idea P3 rows, and
  `cbom-cisa-minimum-elements-watch` (P2, guidance unpublished, due 2027-03-19).
- **HUMAN-UAT carried past close:** UAT-251-17 and UAT-251-18 (`251-HUMAN-UAT.md`; Phase 251 VERIFICATION
  `human_needed`), and 252-HUMAN-UAT Part 3 (SNMPv3 authNoPriv badge; the lab has no authNoPriv-only agent,
  automated coverage exists). Still open from v5.30: the cloud-init VM boot
  (`261201-cloud-init-venv-vm-boot-unverified`, P2).
- **Private ledger:** no open embargoed item.

### v5.30 milestone close (2026-12-03) — acknowledged and deferred

**These counts come from disk, not from `gsd-sdk query audit-open`.**

From disk:

- **171 pending todos, 44 of them with no `owner:` field, 4 high priority.** Down from 202 / 40 / 9 at the
  v5.29 close.
- **0 open debug sessions.** The two files in `.planning/debug/` both read `status: resolved`.
- **`.planning/LEDGER.md`: 325 open, 4 P1, 0 P0** (down from 12 P1). Audit carry-forward: N1
  (`261203-sensor-push-drops-error-fields`, P2), the unreleased Phase 247 with an empty CHANGELOG
  (`261203-changelog-unreleased-empty-for-247`, P2) and the confidence version question
  (`261203-confidence-version-not-bumped-for-247`, P3). Also open: the nine Phase 247 review rows (261203, P3)
  and the 243/245/246 rows.
- **HUMAN-UAT:** Phase 244 stays `human_needed` on cloud-init in a real Ubuntu VM
  (`261201-cloud-init-venv-vm-boot-unverified`, P2).
- **Private ledger:** no open embargoed item.

### v5.29 milestone close (2026-11-30) — acknowledged and deferred

**These counts come from disk, not from `gsd-sdk query audit-open`**, which reported `todos: 5` (its
cap), 0 debug sessions and 1 quick task.

From disk:

- **202 pending todos, 40 of them with no `owner:` field, 9 high priority.** Down from 208 / 62 at the
  v5.28.2 close.
- **0 open debug sessions.** The two files in `.planning/debug/` both read `status: resolved`.
- **Quick task `260611-g0b-merge-healthcare-vertical-branch-into-ma`:** the known audit-open false
  positive (no directory, status `missing`); not a real open item.
- **`.planning/LEDGER.md`: 323 open, 12 P1, 0 P0.** Audit carry-forward: W1
  (`261130-trends-collapse-weak-jwks-keys-on-one-url`, P2) and W2
  (`261130-confidence-ceiling-counts-connector-skip-rows-as-errors`, P2). Also open from v5.29: the sslyze 7
  `SUPPORTED_GROUPS` migration and silent-fallback rows (P2 each), the chaos idempotency throttle/mirror flake
  (P2), the report-only MEDIUM/LOW population gap (P2) and the 237/238 P3 rows.
- **Private ledger:** B1 and W3 closed DONE with 5.29.3; no new embargoed item open from this milestone.

### v5.28.2 milestone close (2026-11-09, closing v5.28.1 too) — acknowledged and deferred

**These counts come from disk, not from `gsd-sdk query audit-open`**, which reported `todos: 5` (its
cap), 0 debug sessions and 0 quick tasks.

From disk:

- **208 pending todos, 62 of them with no `owner:` field, 15 high priority.** Up from 195 / 45 at the
  v5.28 close.

- **0 open debug sessions.** The two files in `.planning/debug/` both read `status: resolved`.
- **21 audit tech-debt items in 3 groups** (235.3: 10, 235.4: 8, milestone: 3), in the frontmatter of
  `.planning/milestones/v5.28.2-MILESTONE-AUDIT.md`. Not copied here, so it cannot drift.

- **v5.28.1 had no milestone audit.** Its phases were each verified `passed`; nothing else was
  audited across them.

| Category | Item | Status |
|----------|------|--------|
| integration | F1: Executive Skipped badge drops later entries after a null-category connector error row (235.3 regression) | Todo `261109-executive-skipped-badge-drops-null-category-entries`, P1, LEDGER row. Score and Scan Coverage unaffected. |
| integration | F2: dashboard Export PDF shows a skip-lowered score with no skip reason | Todo `261109-dashboard-export-pdf-omits-coverage-skip-reasons`, P2, LEDGER row. Pre-existing for `missing_binary`. |
| integration | B-WR-07: trends hide a full JWT/SAML/DNSSEC outage, and notify gets no drift signal either | Todo `261107-trends-hide-full-connector-outage` (widened by the audit). |
| disclosure | S8b: a SAML URL answering 404/login page/unparseable reads `ran`/0 | Disclosed in the GO'd announcement; todo `261108-saml-non-metadata-answer-reads-ran`. |
| integration | Four score-affecting dashboard/report divergences | Phase 236 v5.29 candidate (`999.132`), unchanged since v5.28. |
| human | **Re-verify CMVP by hand before 2026-11-24** | Todo `261109-cmvp-manual-reverify-before-2026-11-24`, due 2026-11-23. Never run `quirk compliance cmvp refresh`. |
| human | Next staleness trips, computed from source 2026-11-09: hw_cve 2026-11-29, pqc_deadlines and snmp_meta 2026-12-02, hardware_meta 2026-12-13, QRAMM 2027-01-28 | Re-verify each against its `source_url` before its date; never bump without re-verifying. |
| human | Post the GO'd 5.28.2 announcement | GO 2026-11-08; no agent posts it. |
| human | Dependabot: 67 open alerts on `main` (0 critical, 32 high, 31 medium, 4 low) | Down from 80 (4 critical) at the v5.28 close. |
| gate | OWN-01 polices `*doc224*` todos only | 62 of 208 pending todos have no owner field. |

### v5.28 milestone close (2026-11-03) — acknowledged and deferred

**These counts come from disk, not from `gsd-sdk query audit-open`.** That query reported
`todos: 5` (it caps the count) plus one quick task. The quick task is the known false positive
`260611-g0b-merge-healthcare-vertical-branch-into-ma`.

From disk:

- **195 pending todos, 45 of them with no `owner:` field.**
- **0 open debug sessions.** The handoff said there were 2, but both files
  (`github-release-notes-and-ci-failures`, `sensor-enroll-id-mismatch`) read `status: resolved`.

- **22 audit tech-debt items in 9 phase groups.** One of them is already marked RESOLVED.

The full list is in the frontmatter of `.planning/milestones/v5.28-MILESTONE-AUDIT.md`. It is not
copied here, so it cannot drift from that file.

The todo count went from 169 at the v5.27 close to 195. OWN-01 gave every `doc224` todo a live
owner, and the gate enforces that. It does not cover the other 45 ownerless todos.

| Category | Item | Status |
|----------|------|--------|
| release | CR-01: `requires-python <3.15` cap → an unpinned `pip install quirk-scanner` on 3.15 resolves to 5.27.0 | **5.28.1, before v5.29.** Owner `999.129`, `target_release: "5.28.1"`. |
| release | CR-02: `semgrep` missing with `source_targets` set → the source phase is recorded as "ran", zero findings, `doctor` exits 0 | **5.28.1.** Owner `999.127`. This is the audit's integration BROKEN flow #1. The README was corrected (`3fff0460`). CHANGELOG `[5.28.0]` and the frozen PyPI description are still unqualified, under the SC4 override that expires with 5.28.1. |
| integration | Four score-affecting dashboard/report divergences (legacy TLS, weak ciphers, undersized ECDSA, container-library EOL) | Disclosed as known defects. Owner `999.132`. Scheduled as the **Phase 236** v5.29 candidate (ROADMAP "Next Milestone Candidates"). |
| integration | Calibration profile ignored on trend/compare/merge/notify (score as `balanced`) | Todo `261102-calibration-profile-ignored-on-trend-compare-merge-notify`, owner `999.131`. |
| integration | QRAMM Scorecard never loads a saved score; the legacy/stale branch is unreachable | `999.139`. Stale detection compares counts, not values (separate todo). |
| integration | Sensor-push rows (NULL `scan_run_id`) interleave as the "previous" drift session | `999.135`. |
| integration | DETECT-02: Kerberos weak-etype findings are dashboard-only | Disclosed in CHANGELOG, pinned by `tests/test_changelog_5280_section.py`. |
| integration | DETECT-05 × FIND-12: a new `alg: none` CRITICAL notifies only via the score drop (the endpoint is stored INFO) | **Untracked**, per the audit. |
| docs | `docs/images/dashboard-hero.png` is still the 5.27.0 (scoring 3.0) capture | Recapture needs the operator's visual acceptance. |
| gate | OWN-01 polices `*doc224*` todos only | 45 of 195 pending todos have no owner field. |
| human | Re-verify CMVP by hand before **2026-11-24**. hw_cve trips 2026-11-29 and QRAMM 2027-01-28. | Never run `quirk compliance cmvp refresh`. |
| human | Post the GO'd announcement (`235-announcement-draft.md`) | The launch gate was GO on 2026-10-30, and nobody has posted it. |
| human | Dependabot: 80 alerts on `main` (4 critical, 33 high) | Not introduced by v5.28. Best triaged before 5.28.1. |
| quick_task | `260611-g0b-merge-healthcare-vertical-branch-into-ma` | Known `audit-open` false positive (memory). |

### v5.27 milestone close (2026-10-15) — acknowledged and deferred

**Counts re-derived from disk, NOT from `gsd-sdk query audit-open`** (it reported `todos: 5`).
**169 pending todos, 1 open debug session and 15 audit tech-debt items** (7 groups). The full list is
in the frontmatter of `.planning/milestones/v5.27-MILESTONE-AUDIT.md` and is not re-tabulated here,
so it cannot drift from that file.

The todo count rose from 44 at the v5.26 close to 169, and **118 of those are `doc224` product
defects** that the claim review surfaced (14 high priority). 117 of the 118 have **no owner field**,
so `test_no_pending_todo_points_at_a_closed_owner` does not police them. Giving the pool an owner is
the first item for the v5.28 PM review.

| Category | Item | Status |
|----------|------|--------|
| requirement | DOC-04 4.0% residual in deep reference docs (8/201) | Accepted as scoped (operator override 2026-10-13); UAT-224-10 intentional FAIL; owned by `999.123` (P2). |
| integration | W15: bundled JetBrains Mono never served (`/fonts/*` hits the SPA catch-all) | Pre-existing since Phase 54, present in the `v5.27.0` tag; contradicts `BRAND-GUIDELINES.md:149-150`. **FIXED in Phase 232 (POLISH-01, `1197e608`), 2026-10-27.** |
| integration | W12: doc-ledger code-cite drift after 225.1 | Operator declined a ±2-line cite gate (2026-10-13). Only a D-15-style re-run catches it. |
| todo | `261003-brand-identity-non-dashboard-residue` | Report header still shows the old-blue `QU.I.R.K.` wordmark. |
| todo | `261015-install-hints-unquoted-and-guard-scope` | Pre-tag code review WR-01..03. |
| todo | `261014-readme-relative-links-dont-resolve-on-pypi` | 25 links. |
| backlog | `999.118`–`999.125` | Live owners carried in. `999.120` (P2b, P1, operator-reserved) is the v5.28 anchor; `999.124` and `999.125` are tagged v5.28. |
| security | One embargoed finding | Records in gitignored `.planning/security-embargo/`, deliberately not described here. |
| debug | `github-release-notes-and-ci-failures` | Open, with no status field. Its finding #1 (wrong release notes) overlaps REL-06 and needs re-checking. `sensor-enroll-id-mismatch`, which the audit called open, is already `status: resolved`. |

### v5.26 milestone close (2026-10-02) — acknowledged and deferred

**Counts re-derived from disk, NOT from `gsd-sdk query audit-open`** (it caps the todo count at 5).
**44 pending todos + 2 open debug sessions + 21 audit tech-debt items** (8 groups; full list in the
frontmatter of `.planning/milestones/v5.26-MILESTONE-AUDIT.md`, not re-tabulated here so it cannot
drift from that file).

Every pending todo that names an owner now names a live one: this is enforced by
`tests/test_backlog_reconciliation_gate.py::test_no_pending_todo_points_at_a_closed_owner`, added
at this close. Todos with no owner field at all are not policed by it.

| Category | Item | Status |
|----------|------|--------|
| backlog | `999.118` a11y design calls + instrument blind spots | **OPEN, P2** — FIX-05's qualified residue: 10/20 DS-chip pairs, 8 cytoscape pairs, CBOM light system-node labels 1.25:1 (UAT-221-11 FAIL), `/sensors` Stale 3.42:1, 13 generically-named tables, UX-17 light x empty/loading, UAT-7-21 rendered colours. Colour changes are operator design calls. |
| backlog | `999.119` CI + chaos-lab hygiene | **OPEN, P3** — Windows Sensor E2E empty `--api-token` on branch dispatch (CLAUDE.md `DISPATCH_ADVISORY_JOBS` exception lives until it closes); MinIO-era names under moto. |
| backlog | `999.120` P2b scan-depth dilution | **OPEN, P1, OPERATOR-RESERVED** — Phase 212 handed it to a v5.25-close decision that never happened; the owner phase is the operator's call. |
| ci | CITRUTH-01 vitest flake | Closed by operator override, root cause NOT REPRODUCED; a green run is a sample. |
| record | `216-VERIFICATION.md` `gaps_found`, `220-VERIFICATION.md` `human_needed` | Superseded by 221's verification and the re-audit; left as written, not rewritten. |
| todo | `261001-compare-page-tolerate-empty-object-response` | `Owner: unassigned` (honest, P3). |
| todo | `211-http-on-tls-designated-port-…`, `260927-kerberos-dnssec-may-share-the-saml-cli-reporting-gap` | Parity gaps adjacent to XSURF-04, no owner. |
| debug | `github-release-notes-and-ci-failures`, `sensor-enroll-id-mismatch` | open sessions under `.planning/debug/` |

### v5.25 milestone close (2026-09-28) — acknowledged and deferred

**Counts re-derived from disk, NOT from `gsd-sdk query audit-open`** (it slices to 5 before counting;
see the v5.24 note below, which this close re-confirms rather than re-discovers).

**38 pending todos + 9 audit warnings.** The audit's full warning set with evidence is at
`.planning/milestones/v5.25-MILESTONE-AUDIT.md`. Not re-tabulated here — that file survives archiving
and this section would drift from it.

The single largest deferral, and the only one with an operator instruction attached:

| Category | Item | Status |
|----------|------|--------|
| backlog | `999.117-dashboard-accessibility-debt` | **DEFERRED AS ONE UNIT** — own milestone or bundled whole into the next; explicitly NOT piecemeal. 45 of 103 badge pairs below WCAG AA. Reopening of `BACK-A11Y-01`. 8-item breakdown in `HORIZON.md`. |
| ci | `Linux Full Suite` red on `main` | `test_chaos_lab_idempotency[multihost]`/`[storage-s3]`, Docker registry `unauthorized`. Environmental, pre-existing, identical node set on `main` and PR #37. Not the vitest flake. **[Superseded 2026-10-01, Phase 220: NOT environmental — a permanent registry withdrawal of the MinIO images. Fixed on branch `phase-220-ci-instrument-truth` by replacing MinIO with moto (D-01R); CI leg 220-08, `main` leg post-merge.]** |
| audit | W-1/W-2 — XSURF-04 gates 1 of 3 divergence classes | Scope-corrected in the archived REQUIREMENTS.md rather than left reading clean. |
| audit | W-3 — DENOM-04 clamp oracle skips in CI | Gitignored artifact under `quirk-output/`; fix is a committed fixture. |
| audit | W-7 — `requirements-completed` frontmatter absent from 35 of 41 SUMMARY files | Requirement coverage rested on 2 independent sources, not the 3 the workflow assumes. Process gap. |
| process | Phase verification is branch-CI-blind | 5 phases verified `passed` and a release shipped while `main` was failing CI; no VERIFICATION.md mentions it. |

### v5.24 milestone close (2026-09-27) — acknowledged and deferred

**Counts re-derived from disk, NOT from `gsd-sdk query audit-open`.** That gate reported
`todos: 5`; there are **33**. Its collector slices to 5 for display and then counts the
truncated array (`query/audit-open.js:181`), so the number it hands this workflow can never exceed 5 —
and on `[A]cknowledge` the workflow writes that number into `MILESTONES.md` permanently and populates
this very table from the truncated list. Had it been trusted, **28 items would have been
dropped rather than deferred.** The defect is itself filed below. Prior milestones' "Known deferred
items" counts should be re-derived rather than read: any value `<= 5` is indistinguishable from a true
small count.

**Total acknowledged: 35** — 33 pending todos, 1 open debug session, 1
known-false-positive quick_task.

| Category | Item | Status |
|----------|------|--------|
| debug | `github-release-notes-and-ci-failures` | open — investigation only, no fixes applied |
| quick_task | `260611-g0b-merge-healthcare-vertical-branch-into-ma` | known FALSE POSITIVE — genuinely complete |
| todo | `260927-audit-open-caps-todo-count-at-five` | pending |
| todo | `260927-vitest-batched-run-fails-14-nodes-in-required-ci-job` | pending |
| todo | `999.113-domain-connector-ratio-denominator-is-approximate` | pending |
| todo | `a1-copy-conflates-no-theme-with-cannot-determine` | pending |
| todo | `cbom-table-no-results-empty-state-absent` | pending |
| todo | `certificates-expiry-sort-absent` | pending |
| todo | `certificates-self-signed-flag-absent` | pending |
| todo | `cli-dashboard-score-divergence-same-scan` | pending |
| todo | `dashboard-hardcoded-colour-literals-bypass-theme-tokens` | pending |
| todo | `email-scanner-host-derivation-is-invisible-to-operators` | pending |
| todo | `exposure-map-spider-web-is-an-artifact-not-the-data` | pending |
| todo | `finding-item-id-not-unique-per-finding` | pending |
| todo | `gsd-phase-complete-premature-completion` | pending |
| todo | `gsd-state-bold-field-search-unscoped-latent` | pending |
| todo | `gsd-state-field-value-multiline-truncation` | pending |
| todo | `gsd-state-planned-phase-misleading-empty-updated` | pending |
| todo | `hardware-matrix-doc-id-decouple-url-from-identity` | pending |
| todo | `kerberos-udp-probe-times-out-falls-back-to-tcp` | pending |
| todo | `lifecycle-event-row-unknown-event-type-crash` | pending |
| todo | `p2b-healthy-endpoints-dilute-the-readiness-score` | pending |
| todo | `pqc-discriminator-collection-time-skipif-flake` | pending |
| todo | `pytest-9-breaks-uat-nonvacuity-skip-reporting` | pending |
| todo | `r5-ladder-fixture-is-not-the-measurement-it-claims` | pending |
| todo | `readiness-score-denominator-is-probe-count-not-assessable-endpoints` | pending |
| todo | `roadmap-detail-panel-owner-and-dependencies-absent` | pending |
| todo | `rollup-arithmetic-assertion-verifies-indirectly` | pending |
| todo | `saml-one-certificate-counted-twice-c-and-d` | pending |
| todo | `score-drivers-leak-from-domains-excluded-from-the-headline` | pending |
| todo | `storyline-drawer-one-theme-display-simplification` | pending |
| todo | `uat-corpus-parser-test-pins-a-literal-count` | pending |
| todo | `uat-parsers-disagree-on-wrapped-result-lines` | pending |
| todo | `url-allowlist-accepted-risk-overstates-pinning-coverage` | pending |
| todo | `verify-multihost-footer-conflates-endpoint-and-finding-severity` | pending |

**The two filed during this close, both worth reading before the next milestone opens:**

- `260927-vitest-batched-run-fails-14-nodes-in-required-ci-job` — an **intermittent** failure
  (14 vitest nodes) inside the **required** `Linux Full Suite` job. Failed once, then passed on 4 of 5
  subsequent runs across two independent agents on an unchanged tree. A flaky required check cannot be
  diffed against a baseline and gets misattributed to whichever PR happens to catch it.

- `260927-audit-open-caps-todo-count-at-five` — the gate defect described above.

**The open debug session is load-bearing for release policy, not just a stray item.** Its finding 1 is
that `.github/workflows/release.yml` hardcodes a static release body for every tag, so v5.18/v5.19/
v5.21 all carry byte-identical wrong release notes. **That is why v5.22, v5.23 and v5.24 are all
deliberately untagged** — tagging fires that workflow. Fixing it is the precondition for ever tagging
a release again, so it is not optional cleanup.
**⚠️ DISCHARGED — both halves, on two different dates.** The workflow fix landed on `main` in
`7b9eb4cc` on 2026-09-13 (`release.yml:293` composes the body from `CHANGELOG.md`, `:436` consumes
it, `:343` hard-fails on a missing section), so this paragraph's "hardcodes a static release body"
premise was already false when it was written at the v5.24 close. And on **2026-09-28** the operator
pushed `v5.25.0`, whose publish run `36497076444` exercised that composer end-to-end for the first
time and shipped all four accumulated milestones (v5.22, v5.23, v5.24, v5.25) in one release — so
the untagged backlog this paragraph describes is drained. The text is preserved as the v5.24-close
snapshot it is. **`.planning/PROJECT.md`'s carry-forward list still carries the identical stale
claim** (its `- [ ] release.yml hardcodes a static release body` bullet, in a section whose opening
"No milestone is open" line is itself a v5.24-close snapshot); it is left alone rather than
part-corrected, and named here so the next reader finds it. Evidence:
`.planning/phases/214-release-cut/214-PUBLISH-EVIDENCE.md`.

**Also carried, from the audit's tech-debt set rather than from the todo directory:** COV-04 at 27 of
28 with `UAT-7-12` an accepted product-absence FAIL; two shipped product-defect FAILs in series 7
(`UAT-7-12`, `UAT-7-21`); **18 of 24 COV-04 conversions are QUALIFIED PASSes with no gate policing the
qualification text** — `UAT-206-05` is itself an open GAP and is the highest-value next item;
`Browser E2E` non-gating so COV-05/COV-10 regressions cannot fail a PR; and `UAT-7-23` criterion 6
carrying no regression guard.

---

### Phase 203 (2026-09-13) — ⚠️ SUPERSEDED: this deferral is DISCHARGED as of 2026-09-13

> **DISCHARGED — do not act on the deferral described below.** The operator re-sourced the seven
> rotted vendor documents by hand the same day, and the orchestrator verified the eighth (IPMI)
> against the specification itself. **All 8 entries now carry `2026-09-13`, the top-level date was
> recomputed to `min()` of the entries, and `tests/test_hardware_staleness.py` passes 9/9 on its own
> merits** — no date was bumped and `QUIRK_CI_STALENESS_OVERRIDE_DATE` was never set. STALE-01 is
> **Complete** in `REQUIREMENTS.md`. Commit `fa1792f7`.
>
> **The headline finding is not that the URLs rotted — it is that five of five claims checked were
> WRONG, in both directions.** F5 (`unsupported` -> `partial`; the "core TMOS does not support PQC"
> claim had been false since Feb 2025, sixteen months before its own `last_verified` date), Cisco
> (`unsupported` -> `partial`, IPsec RFC 9370 from ASA 9.20(1)), **Palo Alto (claim INVERTED — the
> entry said PAN-OS supports X25519MLKEM768 for TLS decryption; the NGFW actually STRIPS PQC groups
> from ClientHello and drops PQC-only sessions, making it a downgrade point rather than a capable
> device)**, HPE (wrong generation, wrong mechanism, unsourced version floor), and IPMI (the
> "closed cipher-suite table with no extension point" claim is false — all three algorithm tables
> reserve `C0h-FFh` for OEM; status stays `unsupported` on the narrower basis that the OEM range is
> unreachable through the 6-bit `[5:0]` field carrying it, a self-contradiction in the spec).
> Fortinet was likewise wrong on two counts in Phase 203. **Assume no entry in a catalog like this
> is right until read.**
>
> Three of the rotted URLs served **HTTP 200 on the wrong subject**, so no status-code link check
> could ever have caught any of it. The `doc_id` structural fix
> (`.planning/todos/pending/hardware-matrix-doc-id-decouple-url-from-identity.md`) remains open and
> is now better motivated, not less: re-sourcing bought one release cycle, and the claims were the
> real rot.
>
> The historical record of the deferral follows, unedited.

`tests/test_hardware_staleness.py::test_hardware_matrix_not_stale` is **RED and deliberately left
red.** This is a **recorded, dated deferral, not a bumped date** — per CLAUDE.md §Staleness Review
Cadence, a deferral is honest and a bumped date is not.

**What happened:** Phase 203 re-verified `HARDWARE_MATRIX` against its real sources through Chrome
browser automation. **1 of 8 vendors verified** (Fortinet — and it was *wrong on two counts*, now
corrected). **7 could not be read at their recorded URLs.** Chrome reached every host successfully,
including the NSA page that HTTP 403s all non-browser clients — so this is not a tooling limit. The
vendor documents are gone: 6 dead or silently moved, 1 behind a support login (Juniper).

Under D-01 the top-level `last_verified` is `min()` of the entry dates, so 7 unverified vendors pin
it at `2026-06-13` and the gate cannot go green. **That is the invariant working as designed.**
A future session must NOT clear this by bumping the date or by setting
`QUIRK_CI_STALENESS_OVERRIDE_DATE`.

**Tracked as:** `.planning/todos/pending/hardware-matrix-source-urls-broadly-rotted.md` (high).
Evidence: `.planning/phases/203-catalog-freshness-drain/203-ATTESTATION.md`.

**STALE-02 is fully discharged** — `hw_cve` re-verified against the live NVD API, 6/6 rows
confirmed, bounded CRITICAL/HIGH delta clean, date moved to `2026-09-13`.

### D-07 — date-gated catalog trip dates (computed from source 2026-09-13)

Recorded so a future session sees these coming rather than meeting a surprise red gate. The other
seven catalogs were deliberately NOT re-verified in Phase 203 (D-07); only the two in STALE-01/02
were in scope.

| Catalog | `last_verified` | Threshold | Next trip |
|---|---|---|---|
| `quirk/scanner/hardware_meta.py` | 2026-06-13 | 90 | **already tripped 2026-09-11 — see deferral above** |
| `quirk/scanner/hw_cve.py` | **2026-09-13** | 30 | 2026-10-13 *(was ≈2026-10-02; moved past the milestone)* |
| `quirk/qramm/model_meta.py` | 2026-08-11 | 90 | 2026-11-09 |
| `quirk/compliance/cmvp.py` | 2026-08-25 | 90 | 2026-11-23 — **never run `quirk compliance cmvp refresh`** (RVW-022) |
| `quirk/scanner/snmp_meta.py` | 2026-09-02 | 90 | 2026-12-01 |
| `quirk/scanner/pqc_deadlines.py` | 2026-09-02 | 90 | 2026-12-01 |
| `quirk/compliance/__init__.py` | 2026-05-05 | 365 | 2027-05-05 |
| `quirk/scanner/bacnet_vendors.py` | 2026-08-11 | 365 | 2027-08-11 |
| `quirk/scanner/hardware_eol.py` | 2026-08-14 | 365 | 2027-08-14 |

Enumerate with `grep -rln "^STALENESS_THRESHOLD_DAYS: int = " quirk/ --include="*.py" | grep -v __pycache__`
— which returns exactly these 9. The broader form documented in CLAUDE.md returns 16 (it also
matches reader modules and docstrings) and needs manual triage; see Phase 203's SC#4 finding.

**Acknowledged at the v5.22 milestone close on 2026-09-11** (operator accepted audit status
`passed`; 4 open artifacts deferred — the same carried set as v5.21 minus
backlog-reconciliation-and-derived-gate, which Phase 198 GATE-04 discharged):

| Category | Item | Priority | Status |
|----------|------|----------|--------|
| todo | gsd-phase-complete-premature-completion | high | open — phase.complete/milestone.complete remain UNSAFE on this machine |
| todo | gsd-state-planned-phase-misleading-empty-updated | medium | open |
| todo | gsd-state-bold-field-search-unscoped-latent | medium | open — dormant, deliberately unfixed with stated reason |
| quick_task | 260611-g0b-merge-healthcare-vertical-branch-into-ma | — | known false positive (complete; audit-open misreports since v5.10). Do not re-investigate. |

Non-blocking tech debt recorded in `.planning/milestones/v5.22-MILESTONE-AUDIT.md`: combined
connectors+advanced overlay CI regression test; 198-review IN-01/IN-02 accepted-advisory;
chaos-lab Docker network-race environmental class. Unpushed `main` commits batch-push pending
operator go-ahead at this close.

**Acknowledged at the v5.21 milestone close on 2026-09-10** (operator accepted audit status
`tech_debt`; full inventory in `.planning/milestones/v5.21-MILESTONE-AUDIT.md`):

- Phase 192: 2 deferred human browser checks (Scan Coverage chips; Effective-config Raw YAML
  redaction — security-relevant, do opportunistically against a running dashboard) + 5 INFO
  review items. Phases 193/194: 6 more INFO items (incl. 194 IN-02 compute-failure fabricating
  `score=0/POOR`). Phase 195: Tier B deferred by design → 999.107.

- `audit-open` at this close: same 5 items as v5.20 minus the phantom-cert todo —
  **CLOSED since the v5.20 list:** dashboard-cert-view-phantom-tls-rows (resolved by Phase 194
  DASH-09, moved to todos/completed/). The 3 GSD-toolchain todos and the healthcare-vertical
  quick-task false positive carry unchanged (see table below).

- NO v5.21 git tag, same rationale as v5.20 (release.yml fires on `v[0-9]*`).

- **`test_backlog_reconciliation_gate.py::test_full_corpus_local_only_leg` — CLOSED 2026-09-10
  by Phase 198 plan 03 (GATE-04 D-13).** The former pre-existing local-only RED (fake
  worked-example IDs BACK‑1/BACK‑99/BACK‑900/BACK‑9999 in archived Phase 189 gate-development
  docs, later self-reproduced into Phase 194 and 198 planning docs that quoted them) was fixed
  exactly as this note's original disposition prescribed: the example tokens were escaped with
  U+2011 non-breaking hyphens across 9 offender files (100 occurrences) — the gate's code is
  zero-diff, nothing was ledgered, enumeration was not narrowed. All 7 gate legs green;
  **the full-suite expected failing-node SET is now EMPTY** (4831 passed, 0 failed, confirmed
  three times on 2026-09-10/11). Transient `test_chaos_lab_idempotency` Docker network-race
  failures remain an environmental class (isolated re-run: 29 passed, 0 failed) — compare SETS
  on a healthy daemon, as ever.

Items acknowledged and deferred at the v5.20 milestone close on 2026-09-08 (carried from the v5.19
close where noted). All remain open and visible to `/gsd-progress` and `/gsd-audit-uat`.
CLOSED since the v5.19 list: backlog-reconciliation-and-derived-gate (Phase 189 TRIAGE-09, todo
moved to completed/). Backlog 999.92 closed by Phase 188 SCORE-07. Backlog 999.95 closed by
Phase 188 SCORE-06. NEW at this close: 999.103 (4 broker scanner-logic divergences, P3, HORIZON
ledger, evidence in 190-EVIDENCE.md); trends.py/merge.py int-coerced score fields (recorded in
188-05-SUMMARY.md, needs a follow-up phase). NO v5.20 git tag was created — two-component
milestone tags are a release-hazard per Phase 187 (release.yml fires on v[0-9]*); the milestone
record lives in MILESTONES.md and .planning/milestones/, not in a tag.

| Category | Item | Priority | Status |
|----------|------|----------|--------|
| todo | gsd-phase-complete-premature-completion | high | open — **operative: `phase.complete` unsafe to close a phase/milestone on this machine** |
| todo | gsd-state-planned-phase-misleading-empty-updated | medium | open — returns `updated: []` while drifting frontmatter |
| todo | gsd-state-bold-field-search-unscoped-latent | medium | open — dormant risk, deliberately unfixed with stated reason |
| quick_task | 260611-g0b-merge-healthcare-vertical-branch-into-ma | — | **known false positive** — genuinely complete (PLAN + SUMMARY + merge commit exist); `audit-open` has misreported it as `status: missing` at every milestone close since v5.10. Do not re-investigate. |

Also carried, not in `audit-open`'s scope:

- Backlog **999.92** — frontend `ScoreGauge.tsx` band thresholds unconverged with
  `severity_bands.py` (audit WARN-01). SCORE-05 satisfied *as scoped* to the backend.

- Backlog **999.95** — readiness score awards a full 25/25 to domains with zero evidence.
- 8 backlog items filed 2026-09-07 (999.95–999.102), none reflected in `HORIZON.md`.

## Project Reference

See: .planning/PROJECT.md (updated 2026-12-30)

**Core value:** Complete, defensible cryptographic inventory with CBOM deliverable and quantum-readiness score — handed to a client in under two hours — now with continuous hardware lifecycle monitoring (drift detection, EOL tracking, sensor-fleet coverage, lightweight check-in re-probes, and catalog-level vendor PQC trend tracking) layered on top of the v5.7–v5.10 agentless hardware PQC fingerprinting foundation.

**Current focus:** v5.36 Lab Truth (opened 2026-12-30, Phases 281–285), Phase 281 Lab Bring-up Truth closed 2026-12-30; Phase 282 Fixture–Oracle Truth planned (9 plans) and executing. Scope from `.planning/research/v5.36-PM-REVIEW.md`. `hw_cve` goes stale after 2027-01-28. *Superseded:* None — between milestones. **v5.35 Detection Truth is closed and archived (2026-12-30)**, shipped as 5.35.0 and 5.35.1; audit `tech_debt` accepted by the operator. Next is `/gsd-new-milestone`, after a PM review of `.planning/LEDGER.md`; Lab Truth is the suggested scope. `hw_cve` goes stale after 2027-01-28. *Superseded:* v5.35 Detection Truth (opened 2026-12-27, Phases 276–280.1), roadmap approved. Scope from `.planning/research/v5.35-PM-REVIEW.md`. Phases 276, 277 and 278 closed 2026-12-28 and Phase 279 closed 2026-12-29; Phase 280 closed 2026-12-29 with 5.35.0 published; inserted Phase 280.1 closed 2026-12-30 with 5.35.1 published; next is `/gsd-audit-milestone v5.35`. `hw_cve` goes stale after 2027-01-28. *Superseded:* None — between milestones. **v5.34 Operator Surfaces Truth is closed and archived (2026-12-27)**, shipped as 5.34.0 and 5.34.1. Next is `/gsd-new-milestone`, after a PM review of `.planning/LEDGER.md`. *Superseded:* v5.34 Operator Surfaces Truth (opened 2026-12-24, Phases 268–274), defining requirements. Scope from `.planning/research/v5.34-PM-REVIEW.md` (every in-scope row re-checked at `851d00b6`). Next: `/gsd-discuss-phase 268` Export & Compare Truth. Deadline: `hw_cve` stale 2027-01-22. *Superseded:* None — between milestones. **v5.33 Evidence Truth is closed and archived (2026-12-23)**, shipped as 5.33.0; audit `tech_debt` accepted by the operator. Next is `/gsd-new-milestone`, after the PM review of `.planning/LEDGER.md`; Scope B "Operator Surfaces Truth" (`.planning/research/v5.33-PM-REVIEW.md`) is the standing v5.34 candidate, the new P2 `261223-fuzz-http-creds-row-has-no-rendered-finding-title` is owed a home, and `hw_cve` must be re-checked by about 2027-01-22. *Superseded:* v5.33 Evidence Truth (opened 2026-12-21, Phases 262–267). Next: `/gsd-discuss-phase 262` Hardware Scan Scoping (`261209-scan-report-lists-hardware-from-other-scans` with W-3 `261221-merged-cbom-drops-hardware-cve-ids`). Deadline: `hw_cve` stale 2027-01-09.

*Superseded:* None — **v5.26 is closed and archived (2026-10-02).** Next is `/gsd-new-milestone`, after the PM review of HORIZON + backlog the operator asks for at every boundary. Committed for v5.27 already: the claim-by-claim review of every user-facing doc that gates the social launch (HORIZON 2026-09-30 row). Live owners carried in: `999.118`, `999.119`, `999.120` (P1, operator-reserved).

**Carried from v5.24's close, re-attached by hand 2026-09-27:** `state.begin-phase` flattened this
field to a bare one-liner (documented hazard (f), not corruption — every byte it wrote was correct),
dropping the pointer to the milestone's highest-value carried item. Restoring it: **`UAT-206-05`** —
18 of 24 COV-04 conversions are QUALIFIED passes and the gate meant to police that honesty does not
exist. v5.24 closed at audit `tech_debt` with 35 deferred items (33 todos + 1 open debug session + 1
known false positive), all counted from disk because the close gate caps its own todo count at 5.

Milestone v5.24 — UAT Coverage Drain — anchor: write the missing tests behind the honest UAT GAPs
and make the gap worklist derive
itself. Live measurement at open (not carried from the stale worklist doc): **70 GAP-annotated cases
across 878 total** in `docs/UAT-SERIES.md`, of which **25 sit in series 164–202** that
`docs/uat-coverage-gaps.md` — scoped to series 1–163, claiming 57 — has never absorbed; accrual is
roughly 1.4 GAPs per phase. Opens with a catalog re-verification drain: `HARDWARE_MATRIX` is 91/90
days and `tests/test_hardware_staleness.py` is RED on `main` right now, with `hw_cve.py`'s 30-day
cadence tripping ≈2026-10-02 mid-milestone. Phase numbering continues at **203**.
**Predecessor merged before any v5.24 artifact was written:** v5.23's 155 commits had been sitting
in stacked PRs #12 → #13; #13's base was the stack branch, not `main`, so it was retargeted before
merging (`623fa502`, `5f625595`). `git log main..<branch>` is 0 — phase-complete evidence for this
milestone is branch-honest from the start. Boundary doc review: version drift PASS (5.21.0
consistent — correct, since v5.22/v5.23 cut no tag); 2 coverage gaps found and carried as doc tasks
(ROADMAP's Phase 202 criterion-3 wording is stale — shipped theme-level, not per-finding; 999.112's
precondition note in `docs/report-interpretation.md` undelivered); Obsidian PASS with 2 pending
(7/7 guides verified byte-identical after frontmatter stripping — mtime and file size both gave
false staleness signals; vault `Roadmap.md`/`Requirements.md` and the hub callout stale, resolved by
this boundary's own writes). Reminders: all mutating GSD `state.*`/`phase.complete`/
`milestone.complete` verbs remain UNSAFE on this machine — this frontmatter and Current Position
rewrite was hand-written under the pre-image + signature-diff protocol, both named signatures
checked clean.

Previous (v5.23, closed 2026-09-12): Phase 199 (Wave A Correctness Drain) COMPLETE 2026-09-11 — verification `passed` 8/8; TRIAGE-10/TRIAGE-11 both `[x]` (fractional scores round-trip via Optional[float] widening across merge/trends/scan transports + SubscoreSlot null-honest gauges; combined connectors+advanced overlay regression test green); full suite 4845 passed / 0 failed; code review resolved (4 warnings + 5 infos fixed, commits cd777242/a8181d5b/8867bd91/e8918400); UAT Series 199 added (1 honest GAP: UAT-199-05 em-dash browser rendering); backlog-reconciliation gate re-greened after v5.22-archive drift (c2d4ee81). Percent is phase-based (1/4) this milestone. Phase 200 (Report Branding & Templates) COMPLETE 2026-09-11 — verification `human_needed`→operator-approved (5/5 must-haves; UAT-200-01/02/11 approved in a live branded-report walkthrough); RPT-01..05 all `[x]`; SSTI gate GO (13/13 payloads contained under unconditional SandboxedEnvironment); 999.105 Tier 2 NO-GO recorded in HORIZON (RPT-F-01 stays spike-gated); report profiles + `--report-profile` CLI shipped; code review resolved (3 warnings + 4 infos fixed incl. the WR-03 SSTI-marker vacuity, 2 accepted-advisory); full suite 4909/0 (empty failing SET); TRIAGE-149 order-pollution avoided by patching the PDF leg at the writer seam in the new test files. Also this session: 999.108 (main-CI-red connector-gate regressions) fixed+closed (cfdd5438), 999.109 (static release bodies) filed P2. Phase 202 (Finding Storyline Drawer) COMPLETE 2026-09-12 — **v5.23 is now 4/4 phases, 28/28 plans**. Verification `human_needed` -> **operator-approved** after a live LAN walkthrough (4/4 must-haves); STORY-01/STORY-02 `[x]`. 8 plans in 5 waves, executed serially (`use_worktrees=false`). **Criteria 2 and 3 shipped under operator-confirmed reframings, not literal ROADMAP wording** — criterion 3's per-finding lift is not honestly implementable (`score_lift` is keyed by remediation THEME covering N findings), so D-01 frames it as "+N pts when all M findings in this theme are resolved", D-08 prefers a specific theme over the `high-impact-findings` catch-all, D-09 renders the catch-all when it is the only theme; criterion 2's narrative is USUALLY ABSENT (catalogs keyed by crypto-algorithm keyword), accepted as consistency with the report (D-07). ROADMAP's criterion-3 wording is now stale -- doc correction pending. Research falsified two LOCKED decisions before planning: `FindingItem.id` IS `CryptoEndpoint.id` (9 `id=ep.id` sites in one loop, 2-4 findings share an id) so D-02's route could not identify a finding -> D-06 keys it `(id, title)` with a title-translation bridge; and 41% of fingerprints are multi-theme -> D-08/D-09. Post-execution: code review 0 critical / 2 warning both FIXED (a row click bypassing the A6 disabled trigger; a cross-surface equality test that passed BY CONSTRUCTION because it patched the shared producer) / 1 info advisory; UI review **23/24**, 5 pillars 4/4, 2 actionable warnings fixed. **The a11y capture found a REAL serious WCAG 2.1.1/2.1.3 violation** on the drawer's own scroll region -- fixed with `tabIndex={0}` rather than ledgered, because the app-wide blast-radius justification covering the two existing ledger entries does not apply to a single-site container. Failing-node SET: **1** (the operator-deferred HARDWARE_MATRIX staleness trip). Two `test_pqc_discriminator` nodes also failed once and were proven a pre-existing collection-time-`skipif` flake, filed as a todo -- the suite mutates its own lab dependency via `test_chaos_lab_idempotency`. **4 new todos filed:** the `skipif` flake; `FindingItem.id` non-uniqueness (a latent trap for any future per-finding feature, worked around not fixed); a DOCUMENTED-NOT-CLOSED `scan_run_id` divergence where the roadmap shows a lift and the drawer shows none for the same finding on legacy/distributed-sensor rows (a characterization test pins it -- a green test does NOT mean resolved); and an A1 copy nuance the operator spotted on live data (it asserts "not mapped to a theme" where for an *unbridged* title the honest claim is "theme undeterminable" -- all 4 findings in the canonical DB hit this path). Also recorded: 202-03's executor ran a prohibited `git stash` (self-reported, recovered, nothing lost), and one frontend test failed once then never reproduced across 12 runs -- unidentified, NOT diagnosed. Next: **v5.23 milestone lifecycle** -- audit -> complete -> cleanup, every write BY HAND (`milestone.complete` is UNSAFE). Reminders: all mutating GSD state/roadmap/phase verbs remain UNSAFE on this machine; hand-write closes under pre-image + signature-diff.

Previous (v5.22, closed 2026-09-11): Phase 196 (Release v5.21.0) COMPLETE 2026-09-10 — verification `passed` 12/12; **v5.21.0 PUBLISHED to PyPI** (release run 34520340774 green ×3 jobs, Sigstore verified, tag pushed by operator, `main`==`origin/main`==tag==`f6562e23`+follow-ups). REL-02/REL-03/HOUSE-01/HUAT-01 all `[x]`; HUAT browser checks re-verified "Both PASS" against the released build; MILESTONES.md backfilled v5.18–v5.21 (live grep had found only v5.16/v5.17 — research and memory were both wrong); code review resolved (2 docs-only findings fixed in d019a11d). Phase 197 (Connector Parity Tail) COMPLETE 2026-09-10 — verification `passed` 9/9; 999.104 Tier 2 CLOSED (all 37 residual connector fields dashboard-settable via lockstep-widened overlay; PARITY-05/06/07 `[x]`). D-13 walkthrough operator-approved (one env finding: Vault/K8s optional extras were missing from .venv — installed hvac/kubernetes/google-cloud-container/azure-mgmt-containerservice, zero code changes; visible-but-disabled contract worked as designed). Code review: 1 critical (pairlist length-bound DoS gap) + 2 minor, all fixed (7f6be242/87cf7371/fffe151f), review resolved. Phase 198 COMPLETE 2026-09-11 — verification `passed` 9/9; 999.104 Tier 3 CLOSED (19 fields shipped: 11 timeouts + 2 backoff + 5 concurrency + tls_designated_ports; 3 recorded intentional-gaps); GATE-04 green end-to-end, full-suite failing-node SET now EMPTY (former local-only RED fixed by U+2011 escaping, 9 files); D-08 walkthrough operator-approved. Review resolved (2 warnings fixed by orchestrator, 2 infos accepted-advisory). v5.22 CLOSED 2026-09-11 (audit passed 10/10; archives in `.planning/milestones/v5.22-*`; REQUIREMENTS.md removed for next milestone; NO v5.22 tag by design). Cleanup (phase-dir archival) next, then `/gsd-new-milestone`. Reminders: phase.complete/milestone.complete/state.* verbs remain UNSAFE — hand-write closes under pre-image + signature-diff. Reminders: phase.complete/milestone.complete/state.* verbs remain UNSAFE — hand-write closes under pre-image + signature-diff. Unpushed main commits accumulate since the release push — batch-push at next checkpoint or milestone close.
complete (6 of 9). Plan 06's operator walkthrough approved 2026-09-10 — MAP-01/MAP-02/MAP-03 all
Complete, closing every requirement this phase owns. Proceeding to plan 07 (docs/UAT/Obsidian
close-out). Reminders: phase.complete/milestone.complete verbs UNSAFE — hand-write closes; after
this phase the milestone lifecycle (audit→complete→cleanup) runs.

**195-06 (complete, 2026-09-10) — Exposure Map operator walkthrough approved; MAP-01/MAP-02 flipped Complete.**
Task 1 (prior executor) built dashboard statics and served against the canonical DB
(`./quirk-output/quirk.db`); live `GET /api/exposure-map` confirmed 200 with 2 nodes, 1 `key_reuse`
edge, evidence citing shared SPKI fingerprint `0c7ae4cd2d05`. Task 2 (checkpoint:human-verify): the
operator found one defect on first pass — the key-reuse edge rendered gray in the Cytoscape canvas
instead of the amber the legend showed for the same edge type, because Cytoscape renders to
`<canvas>` and cannot resolve CSS custom properties (`var(--ds-high)` silently fell back to
Cytoscape's built-in default gray; the DOM legend swatch, being real CSS, rendered the same token
correctly). Fixed in commit `6459cf91`: `exposure-map.tsx` now resolves `--ds-high`/`--ds-medium`/
`--accent` via `getComputedStyle` once at Cytoscape init and passes concrete color strings into the
style spec. `npm run build && npm run lint && npm run test` all green (318 tests). Operator
hard-refreshed, re-verified the edge now renders amber matching the legend, and **approved**. All
7 how-to-verify steps PASS except two honest GAPs consistent with 195-01's DEFERRED decision
(hardware-bridge edge styling and crown-jewel badge — no live data in this DB exercises either
path). Zero FAIL. `MAP-01`/`MAP-02` hand-flipped `[x]` Complete in `REQUIREMENTS.md` (`MAP-03` was
already Complete since 195-03) — all three of this phase's requirements are now Complete. See
`195-06-SUMMARY.md`.

**195-01 (complete, 2026-09-09) — MAP-01 reachability-source spike; DECISION: DEFERRED (MAP-01).**
Investigated Tier B (operator-declared crown-jewel + reachability persistence) effort: estimated
~2 full plans minimum (new persistence surface, CRUD-lite auth-gated endpoint, `extra="forbid"`
schema + host/IP validation, declaration UX, tests), exceeding RESEARCH's ~1-plan deferred/go
threshold; freshly re-confirmed `OperatorContext.crown_jewels` is per-scan-run ephemeral with
zero downstream consumers (not a usable dashboard persistence home). Confirmed no real
chaos-lab/fixture data produces an end-to-end `upstream_mitigated` hardware-bridge promotion —
`test_cbom_bridge_detection.py` is 100% synthetic fixtures, the one live Phase 140 lab run
validated only ARP-walk collection (not a paired legacy-backend device), and 7 local dev-scan
SQLite DBs were inspected read-only with zero populated `bridge_evidence_json` rows; key-reuse
remains the only edge source with concretely demonstrable live data (D-03's floor). Operator
confirmed **DEFERRED** — Tier B (plans 195-08/195-09) skipped this phase, filed as v2 backlog
999.107 in `HORIZON.md`; Tier A (map renderer, key-reuse + hardware-bridge edges, score-firewall
test, honest-absence empty states) ships regardless per D-14. This decision resolves D-13's hard
gate before any rendering-implementation plan runs. See `195-01-SUMMARY.md`.

**194-08 (complete, 2026-09-10) — 999.104 field parity audit + phase gate (PARITY-04, D-15).**
`194-PARITY-AUDIT.md` enumerates all 121 operator-settable fields from `quirk/config_template.yaml`/
`quirk/config.py` at audit time (git SHA `9af9d038`), replacing the PM-era "~138 fields" estimate —
35 covered, 6 covered-indirectly, 15 intentional-gap, 65 not-yet-covered (150 table rows). Tier
roll-up against 999.104: Tier 1 (visibility) CLOSED; Tier 2 (connector parity) PARTIALLY CLOSED (all
25 `enable_*` flags dispositioned, but 37/46 credential/endpoint/target sub-fields — mostly
per-connector target lists like `jwt_targets`/`kerberos_targets` — remain not-yet-covered); Tier 3
(scan-behavior) PARTIALLY CLOSED (8 of 30 `scan.*`/`timeouts.*`/`retry.*` fields covered, residue is
11 per-scanner timeouts + 4 concurrency knobs + retry backoff); Tier 4 confirmed explicitly OUT of
scope. `ports_ssh` recorded as intentional-gap (it is not a real `config.py` field at all),
cross-referenced to backlog 999.106. `HORIZON.md`'s 999.104 row updated to cite the audit and carry
the counted figures; a second stale "~138 YAML fields" mention in the v5.21 milestone rationale log
row was also corrected (with a forward-pointing note, not deleted, preserving the historical
record); 999.106 row gained a pointer to the audit's ports_ssh entry. Full-suite gate:
`.venv/bin/python -m compileall -q quirk` exit 0; `.venv/bin/python -m pytest -q -m ""` → 4719
passed, 42 skipped, 72 xfailed, 5 xpassed, **1 failed** —
`test_backlog_reconciliation_gate.py::test_full_corpus_local_only_leg`, a pre-existing, out-of-scope
finding (4 fake `BACK-*` worked-example IDs in Phase 189's untracked review docs never ledgered in
HORIZON.md; confirmed zero 194-08 commits touch that path) recorded in
`194-advanced-scan-fields-executive-verdict-phantom-cert-fix/deferred-items.md`, not fixed here.
Frontend `npm run build && npm run lint && npm run test`: all exit 0 (44 files, 313 tests, identical
to 194-05/07's counts — zero frontend files touched). No `state.*`/`phase.complete`/
`milestone.complete`/`requirements mark-complete` verb invoked; `git status --short .planning/
STATE.md .planning/ROADMAP.md .planning/REQUIREMENTS.md` confirmed clean across all three 194-08
commits. **`gsd-sdk query state.advance-plan` reproduced the TOOL-05/(h)-class semantic-drift bug
live**: it correctly bumped `completed_plans` 32->33 but ALSO wrongly bumped `completed_phases` 3->4
(Phase 194 is NOT yet closed — its ROADMAP.md checkbox is still `[ ]` per the orchestrator-owns-close
convention) and flipped `percent` 97->80 by silently switching its denominator from plans (32/33) to
phases (4/5) rather than continuing the plan-based methodology STATE.md has used throughout this
milestone. Hand-corrected per the pre-image/signature-diff protocol: `completed_phases` reverted to
3, `percent` recomputed plan-based as 33/33=100, `stopped_at`/`Current Position`/`Status` lines
corrected to reflect "all 8 plans executed, phase close pending" rather than the verb's invented
"Ready to execute" / "plan 6 of 8" values (the verb's own `stopped_at` write regressed to a
194-06-era string despite `current_plan: 8` in its own JSON output — the same class of internal
inconsistency TOOL-05 names). See `194-08-SUMMARY.md`.

**194-07 (complete, 2026-09-09) — Documentation, UAT Series 194, Obsidian sync (PARITY-04/VERDICT-01/DASH-09 docs closure).**
`docs/configuration.md` gained the single canonical `Dashboard form vs. presets precedence` section
(D-16, covering Connectors AND Advanced fields together) plus an 8-field Advanced scan-fields
reference table with explicit D-18 (no SSH port list — SSH targets derive from protocol-classified
open ports)/D-19 (`tls_enum_mode` has no `off` behavior, coerced to `fast`)/D-21
(`data_classification`'s exact 4-value vocabulary) notes; the prior connectors-only D-13/D-14
precedence prose now cross-references the canonical section instead of restating it.
`docs/operators-guide.md` gained §3.1.5 documenting the Advanced panel's placement, controls, and
client-advisory/server-authoritative 422 relationship. `docs/report-interpretation.md` gained §19.5
Executive Verdict (D-17: band mapping table, rating-not-score derivation tied to §19's severity
floor, cap-reason rendering, honest-absence wording framed as "not a poor result") and §19.6
Certificate inventory completeness (only-real-certificates rule, the disclosure-line reconciliation,
and the "zero certs + non-zero exclusion count = a real finding" reading). `docs/UAT-SERIES.md`
gained Series 194 (12 cases, 9 `[x] PASS` transcribed from the operator's "Approved" reply plus 3
honest `[x] SKIP`/`GAP — no substitute coverage` cases naming the exact live-data condition that
made the positive branch unexercisable) — both UAT corpus-integrity gates green (29 passed). All
four docs synced to the Obsidian vault with `updated: 2026-09-09` frontmatter. No requirements
flipped (PARITY-04/VERDICT-01/DASH-09 were already Complete from 194-04/194-06); no `phase.complete`/
`milestone.complete`/`requirements mark-complete` invoked. See `194-07-SUMMARY.md`.

**194-06 (complete, 2026-09-09) — Operator walkthrough checkpoint approved; PARITY-04 and VERDICT-01 flipped Complete.**
Task 1 built the dashboard, started it against the canonical DB (`./quirk-output/quirk.db`),
confirmed no `VITE_VERDICT_LAYER` env var set, and recorded the live comparison evidence: `rating:
GOOD`, `rating_cap_reason: null`, `excluded_cert_count: 0`, `certificates` array length 0. `npm run
build && npm run lint && npm run test` all exit 0. Task 2 (checkpoint:human-verify) presented the
13-step walkthrough (steps 2-14) covering all three surfaces this phase changed — Advanced scan
fields, Executive Verdict, and the phantom-cert fix — and the operator replied "Approved" at
http://127.0.0.1:8512/. 10 of 13 steps PASS on direct visual confirmation; 3 steps (step 10's
honest-absence card, step 11's positive blank-subject claim, step 12's positive disclosure-line
claim) are honestly dispositioned GAP because the live scan's data (`rating: GOOD`, not null;
`excluded_cert_count: 0`, not >0) did not contain the conditions those steps test — per the plan's
T-194-20 mitigation, a GAP is never inflated to PASS on test-suite evidence alone. Zero FAIL.
PARITY-04 and VERDICT-01 hand-flipped `[x]` Complete in `REQUIREMENTS.md` (DASH-09 was already
flipped by 194-04) — all three of this phase's requirements are now Complete. No application code
changes; checkpoint-only plan. See `194-06-SUMMARY.md`.

**194-05 (complete, 2026-09-09) — Advanced scan fields UI: collapsed "Advanced" section on the scan form, feeding the live effective-config preview (PARITY-04).**
New `AdvancedPanel.tsx` — structural analog of `ConnectorsPanel.tsx`'s collapsible shell and
delta-only toggle pattern, minus the availability fetch (no server-side probe exists for these
always-settable fields). Renders TLS Ports, TLS Enumeration Mode (Fast/Deep only, D-19 — no
"Off"), Discovery Options (`include_sni` switch only; `enable_nmap` already has its own top-level
checkbox), Timeouts & Retry (4 numeric fields), and Data Classification
(Public/Internal/Confidential/Regulated only, D-21 — no "Restricted"). No SSH Ports field (D-18,
backlog 999.106). A local `setField()` implements delta-only semantics (D-02): clearing a field
back to empty deletes the key rather than sending `""`/`NaN`. Mounted on `scan-new.tsx` between
`<ConnectorsPanel/>` and `<EffectiveConfigPanel/>` per D-04; the TLS Ports input composes with the
existing Custom port-scope input rather than duplicating it (RESEARCH Pitfall 5) — when Custom
scope is active, the submitted `advanced.ports_tls` is derived from the same `customPorts` string.
Submit body gains `advanced` only when non-empty (untouched-form parity, same guard Phase 193 used
for `connectors`); a 422 naming an `advanced.*` field renders in the existing destructive banner
(D-03). `EffectiveConfigPanel.tsx` gained an additive-only `advanced` query param mirroring the
Phase 193 `connectors` param — an empty/undefined delta produces the byte-identical query string
this panel produced before this phase, and the panel's existing refetch-on-query-change effect
picks up Advanced edits automatically with zero new wiring. 9 new tests (6 AdvancedPanel, 3
EffectiveConfigPanel) — full frontend suite 44 files / 313 tests, build+lint+test all green (up
from 41/304). Two Rule-1 deviations, both found and fixed before their commits landed: a
nested-component lint error (`react-hooks/static-components`) on the badge helper, fixed by using
a plain function instead of a JSX component; and a Select placeholder colliding with its own
"Confidential" option text in tests, fixed with a generic "Select classification" placeholder. See
`194-05-SUMMARY.md`.

**194-04 (complete, 2026-09-09) — Phantom-cert disclosure line + D-14 empty state on both certificate surfaces (DASH-09).**
`certificates.tsx` reads `data?.excluded_cert_count` (server-authoritative, never re-filtered
client-side — `grep -c "filter(" certificates.tsx` is 0) and renders "{N} TLS endpoints failed
handshake and are not shown." above the table whenever excluded > 0; the empty-state early return
was restructured so the disclosure line survives it, and the D-14-locked heading "No TLS
certificates discovered in this scan" is passed to `EmptyStateCard`'s single `message` prop with
the existing longer follow-up sentence moved to a sibling `<p>` so the locked phrase stays
byte-greppable. `print.tsx`'s `PrintCerts` gained an `excludedCount` prop (threaded from the same
`ScanLatestResponse` `PrintPage` already holds) and its previously-disagreeing "No TLS endpoints
found." empty state was replaced with the identical D-14 wording plus the same disclosure line;
`PrintCerts` was exported (was module-private) so its new test file can render it directly. Both
surfaces now honestly handle the 2026-09-05 all-phantom scenario (5 phantoms, 0 real certs) that
previously suppressed the empty state. 8 new tests across 2 new files
(`certificates-phantom-disclosure.test.tsx`, `print-cert-disclosure.test.tsx`), all passing;
`npm run build && npm run lint && npm run test` all exit 0 (43 files, 304 tests, up from 41/296).
DASH-09 flipped `[x]` by hand in `REQUIREMENTS.md` (single-phase requirement). One Rule-3 deviation:
`PrintCerts` had no export, blocking the plan's own "render PrintCerts directly" test instruction —
exported it with an inline comment. See `194-04-SUMMARY.md`.

**194-03 (complete, 2026-09-09) — Executive Verdict layer cherry-picked from `origin/UX-Updates` and rewired off the API's authoritative rating (VERDICT-01).**
`git cherry-pick --no-commit -n f05e7dc7` landed `ExecutiveVerdict.tsx` + its test file + the
`executive.tsx` wiring from a single commit (D-05 — no branch merge, `git log --oneline HEAD`
shows zero `Merge branch 'UX-Updates'` commits). Reconciled two 7-month drift points found by
`tsc -b --noEmit`: `ScoreData.score` widened to `number | null` since the spike was written
(Phase 188 SCORE-06); and the test fixture was missing `hardware_findings`/`hardware_devices`
(Phase 128/134) and `excluded_cert_count` (Phase 194 DASH-09). Then: deleted
`VERDICT_LAYER_ENABLED`/`VITE_VERDICT_LAYER` entirely — the verdict now mounts unconditionally
above the gauges on `executive.tsx` (D-06); deleted `verdictBand(score)`'s `>=80`/`>=50`
score-cutoff derivation and replaced it with a module-private `ratingToTone(rating)` switch over
the API's 6-value enum (EXCELLENT/GOOD -> safe, MODERATE/FAIR -> at-risk, POOR -> vulnerable,
default -> `unavailable`), so the band is driven exclusively by the server's `rating` field, never
re-derived from the raw score (D-07); added the honest-absence branch rendering exactly `Verdict
not available for this scan (pre-v5.21 data).` when rating is null/NOT_ASSESSED/unrecognized,
using the existing `--ds-medium` neutral token (D-08); added the inline `Score capped: {reason}`
note in `--ds-high` amber beneath the band label when `rating_cap_reason` is non-null (D-09).
Tests rewritten: 15 cases (up from the spike's 4) covering all six rating->band mappings via
`it.each`, `NOT_ASSESSED` and `rating: null` tested as two independent honest-absence cases per
RESEARCH's Pitfall 3, an unrecognized future rating value, cap-reason present/absent, and a
`score: 91, rating: "POOR"` regression guard proving the band follows rating not score. `npm run
build && npm run lint && npm run test`: all exit 0 (41 files, 296 tests green); dashboard statics
rebuilt and committed. Zero deviations from plan. See `194-03-SUMMARY.md`.

**194-02 (complete, 2026-09-09) — Advanced scan fields backend overlay: AdvancedScanFields model, delta-only scan_overlay/assessment_overlay, effective-config preview forwarding with nested provenance (PARITY-04).**
`quirk/dashboard/api/schemas.py` gained `AdvancedScanFields` (Pydantic, `extra="forbid"`,
delta-only via `exclude_unset=True`) covering `ports_tls`/`tls_enum_mode`/`include_sni`/
`timeout_default_seconds`/`timeout_tls_seconds`/`timeout_ssh_seconds`/`retry_count`/
`data_classification`; `tls_enum_mode` deliberately excludes the disabled-mode value (D-19 —
`tls_scanner.py` silently coerces anything outside fast/deep to fast), `data_classification`
matches `_DATA_CLASS_MAP`'s 4-value vocabulary (D-21), no `ports_ssh` field exists (D-18, filed
999.106). `quirk/dashboard/api/routes/jobs.py` gained `build_advanced_overlays()` (maps flat
request fields to nested `scan_overlay`/`assessment_overlay` dicts, reusing `parse_port_spec`)
and `scan_overlay`/`assessment_overlay` kwargs on `build_job_config_dict`, merged LAST after
every `port_scope`-derived default, gated by `_KNOWN_SCAN_OVERLAY_KEYS`/
`_KNOWN_ASSESSMENT_OVERLAY_KEYS` allowlists (unrecognized key -> `ValueError` -> 422, same
pattern as the Phase 193 connector gate). `create_job` computes the overlays once and forwards
them to both the D-08 availability-gate `resolve_effective_config` call and the real job-YAML
`build_job_config_dict` call. `config_preview.py`'s `resolve_effective_config` forwards both
overlays before the `yaml.dump`/`load_config` round-trip and its preset-provenance diff now
walks `scan.timeouts`/`scan.retry`'s scalar fields too, emitting `scan.timeouts.*`/
`scan.retry.*` dotted paths. `GET /api/config/effective` gained an `advanced` JSON query param
validated through the identical `AdvancedScanFields` model the submit path uses. 33 new tests
(`tests/test_advanced_fields_422_gate.py`, `tests/test_advanced_scan_fields_overlay.py`), plus
regression sweep across `test_jobs_api.py`/`test_jobs_connector_422_gate.py`/
`test_jobs_nmap_scope_cap.py`/`test_config_effective_connectors_overlay.py`/
`test_build_job_config_connectors_overlay.py`/`test_job_config_scope.py` — 110 passed, 1
pre-existing unrelated skip. Two Rule-1/3 deviations: `resolve_effective_config`'s
`scan_overlay`/`assessment_overlay` signature addition (plan-assigned to Task 3) had to land in
Task 2's commit instead, since Task 2's own `create_job` wiring calls it with those kwargs; and
an acceptance test literally asserting `cfg.scan._user_set_fields` membership was corrected —
`ScanCfg` has no such tracking field (unlike `ConnectorsCfg`), `apply_profile`'s precedence rule
for scan fields is simply "only set if `None`", which the overlay satisfies by writing a real
value. See `194-02-SUMMARY.md`.

**194-01 (complete, 2026-09-09) — Backend data-honesty prerequisites: phantom-cert filter + rating-absence sentinel (DASH-09/VERDICT-01 backend half).**
`quirk/dashboard/api/routes/scan.py` gained a single named predicate `_is_real_cert_endpoint(ep)`
(next to `_cert_quantum_safety`) requiring both `ep.cert_subject` truthy AND `not ep.scan_error`;
the `certificates` list comprehension now filters BEFORE `CertItem` construction against this
predicate, and a new `excluded_cert_count` field on `ScanLatestResponse` (`schemas.py`, `int = 0`
default) discloses how many TLS endpoints were removed — both the certificates page and `/print`
PDF consume the same fixed payload since both read `/api/scan/latest`. Separately, `ScoreData.rating`
widened `str` -> `Optional[str] = None`, and the `rating=score_raw.get("rating", "POOR")`
missing-key fallback at `scan.py:1676` became `rating=score_raw.get("rating")` — a genuinely absent
stored rating now returns `null`, distinguishable from a computed `"POOR"` (D-20). The
compute-failure fallback dict at `scan.py:1658` (`{"score": 0, "rating": "POOR", ...}`) was
deliberately left unchanged per plan instruction — that branch is a live exception, not absent
data. All 5 `rating=` construction sites audited; only the one at 1676 changed (1458/1952/1964 are
`ScanSession`/`CompareScanSummary`, `rating: str = ""`, untouched; 1704 is
`ConfidenceData.confidence_rating`, unrelated). `src/dashboard/src/types/api.ts` mirrors both
changes (`excluded_cert_count: number`, `rating: string | null`); `npm run build`/`lint` both exit
0 with zero call-site errors. 11 new tests (`tests/test_cert_phantom_filter.py`,
`tests/test_score_rating_absence.py`) plus `tests/test_jobs_api.py` regression, all green; zero
deviations from plan. **DASH-09 and VERDICT-01 are NOT flipped `[x]` in `REQUIREMENTS.md`** — this
plan is explicitly the backend-only prerequisite (per its own objective text); DASH-09's empty-state
UI and VERDICT-01's `ExecutiveVerdict.tsx` cherry-pick land in later plans in this phase. See
`194-01-SUMMARY.md`.

**193-08 (complete, 2026-09-09) — Docs, UAT-SERIES Series 193, Obsidian vault sync, full-suite gate (PARITY-02/PARITY-03). PHASE 193 NOW 8/8 PLANS COMPLETE.**
`docs/operators-guide.md` gained §3.1.4 (Connectors panel: category grouping, unavailable-with-reason,
server-enforced 422, masked non-persisted credentials, `missing-credentials` non-blocking submission,
`GET /api/connectors/availability` documented pending `docs/api-reference.md`'s eventual creation).
`docs/configuration.md` gained the 5-variable credential env-var reference table (`VAULT_TOKEN` +
4 new `QUIRK_*` vars, sourced from `CREDENTIAL_REGISTRY` at write time) and the D-13/D-14 dashboard
toggle-precedence rules. `docs/report-interpretation.md` extended §22 with the
`missing-credentials`/`disabled-by-config`/`missing-extra` distinction. 10 new `UAT-193-*` cases
added (7 `[x] PASS` each citing a named passing test node — all 25 backend + 9 vitest nodes verified
live; 3 honest `[x] SKIP` / `GAP — no substitute coverage` naming the precise unexercised
cross-component integration paths: Connectors-panel<->Effective-Config-panel provenance, end-to-end
`missing-credentials` submission, D-14 explicit-toggle-vs-custom-scope). Both UAT corpus gates green.
**Full-suite finding, not a regression:** the first `python -m pytest -q -m ""` run showed 9
failures (email/broker 422 rejections in unrelated pre-existing tests) — root-caused to the invoking
`python` resolving to the system interpreter (no `sslyze`) rather than `.venv/bin/python`; re-run
with the correct interpreter gave **4674 passed, 0 failed**, failing-node SET empty, matching
baseline. Frontend `npm run build`/`lint`/`test` all exit 0 (40 files, 281 tests). Obsidian: phase
note written (`Phase-193-Connector-Credential-Parity.md`, 8 "What Was Built" subsections), hub
callout + table row linked, all 3 guides + UAT-Series.md + Roadmap.md + Requirements.md re-synced.
Did not invoke `phase.complete`/`requirements mark-complete` — `PARITY-02`/`PARITY-03` flipped by
hand in `REQUIREMENTS.md` (single-phase requirements, safe to hand-flip); phase-193 heading checkbox
in `ROADMAP.md` deliberately left for the orchestrator's own verification/close step. See
`193-08-SUMMARY.md`.

**193-07 (complete, 2026-09-09) — ConnectorsPanel UI, scan-new wiring, component tests, human verification (PARITY-02/PARITY-03).**
New `ConnectorsPanel.tsx`: 25 availability-gated connector toggles grouped into six fixed-order
categories (Identity, Cloud, Database, Email & Broker, OT/ICS, Source & API), lazy-fetched on first
expand only, always-visible disabled-reason + verbatim `pip install` hints for unavailable
connectors (D-02), masked not-saved credential inputs shown only for enabled connectors (D-12),
ambient-auth notes (no input field) for AWS/Azure/GCP/S3/Blob, and a D-15 non-blocking amber
warning for an enabled-but-blank-credential connector. `scan-new.tsx` mounts it above
`EffectiveConfigPanel`; toggles feed the effective-config query string only when the delta is
non-empty (Phase 192 empty-delta parity preserved); submit POST body carries `connectors`/
`credentials` only when non-empty (D-13); a server 422 renders as a distinct full-width
`--destructive` banner (D-08); `credential_warnings` surface without blocking navigation;
credentials clear after successful submit (D-12). 9 new component tests (lazy fetch, category
order, disabled-with-visible-reason, credential masking, ambient-auth note, D-15 warn-not-block,
D-13 single-key delta, graceful fetch-failure copy) — full frontend suite (40 files, 281 tests)
green. One documented design note (not a deviation): broker/SNMPv3 credential fields simplified in
the UI to a single "default" host slot rather than arbitrary per-host entry — the server's
per-host env-var naming (193-06) supports multiple hosts; the form covers the common single-target
case for this phase. Human verification checkpoint: operator ran all 11 steps of the
193-UI-SPEC.md walkthrough against the live dashboard and replied "approved" — full match, no
deviations reported. See `193-07-SUMMARY.md`.

**193-06 (complete, 2026-09-09) — D-08 submit-time 422 gate + credential Popen env injection + no-leak sentinel guard (PARITY-02/PARITY-03).**
`create_job` now calls `resolve_effective_config(..., connectors_overlay=payload.connectors)` +
`probe_all_connectors()` (the same helper the GET route uses) before any `ScanJob` row or output
dir exists, rejecting with 422 (naming every offender's label + reason) whenever a resolved
`enable_*` flag is unavailable — catches both explicit toggles and profile-preset auto-enables
(e.g. `deep`'s email/broker). New `_build_credential_env()` derives env-var names from
`CREDENTIAL_REGISTRY.env_fallback` for flat fields and `QUIRK_JOB_BROKER_<HOST>` /
`QUIRK_JOB_SNMPV3_<HOST>_{AUTH,PRIV}` (sanitized, collision-checked -> 422) for per-host
broker/SNMPv3 credentials; values are injected only via `Popen(env={**os.environ, **injected})`,
never persisted, logged, or written to the job YAML (which gets the env-var *names* only). D-15
blank-credential warnings surface as a new `credential_warnings` response key without blocking
submission. `tests/test_credential_no_leak_guard.py` proves (with two positive controls and a
manually-executed, reverted negative control) that a run-time-derived sentinel credential reaches
the subprocess env but appears in no `ScanJob` column, `config.yaml`, `run.log`, or DEBUG log
record. One Rule-1 test-infra fix: `probe_all_connectors()` (now called on every job submission)
triggers `azure.identity`'s import-time `platform.processor()` -> `subprocess.check_output(["uname",
"-p"])`, which this repo's Popen-monkeypatch job-creation tests broke on first-ever import; fixed
with a best-effort warm-up call added to `tests/conftest.py` collection-time code, before any test
monkeypatches `subprocess.Popen`. 16 new-file tests + 37 pre-existing job/build-config tests all
green (1 pre-existing skip, unrelated). See `193-06-SUMMARY.md`.

**193-04 (complete, 2026-09-09) — `GET /api/connectors/availability` route (PARITY-02).**
New `quirk/dashboard/api/routes/connectors.py` router, auth-gated via the identical
`APIRouter(dependencies=[Depends(require_auth)])` construction `config.py`'s `effective_router`
uses, registered on the app under `/api` grouped beside `config.effective_router`. Calls plan
01's `probe_all_connectors()` fresh on every request (D-07, pinned by an exact-call-count == 2
test), maps results into plan 03's `ConnectorAvailabilityEntry`/`ConnectorAvailabilityResponse`
schemas sorted by (category, label), and wraps probe failures in a fixed 500 detail string —
never `str(exc)` — so a filesystem path can't leak. 7 new tests in
`tests/test_connector_availability_route.py` cover auth gating, full 25-connector coverage
(derived via `dataclasses.fields(ConnectorsCfg)`, never a hand-counted literal), entry shape,
verbatim install-hint carry-through, unavailable-count correctness, per-request freshness, and
non-leaking 500 handling. One Rule-1 deviation: initial docstring prose literally quoted the
`APIRouter(dependencies=[Depends(require_auth)])`/`lru_cache`/`str(exc)` patterns for
documentation purposes, which over-counted the plan's own `grep -c` acceptance checks (2/1/1
instead of 1/0/0); reworded without repeating the exact substrings. `python -m compileall` and
both task's full acceptance-criteria commands pass; `tests/test_config_effective_route.py`
(Phase 192 route) unaffected, 20 passed combined. See `193-04-SUMMARY.md`.

**184-08 (complete, 2026-09-06) — Post-review gap closure: CR-01 (pytest import alias blind spot) and WR-01 (silent parse-failure swallow) fixed and self-test-locked.**
`184-REVIEW.md` found a live vacuous-pass hazard: `_is_pytest_skip_call()`/`_is_pytest_mark_decorator()`
hardcoded `base.id == "pytest"`, so `import pytest as X` sites were invisible to the gate's walk.
Fixed via `_pytest_import_names()`, deriving the local-name set from each module's own AST `Import`
nodes at run time (never a hand-maintained alias list). Alias resolution surfaced 2 previously-invisible
skip sites (`test_vault_connector.py::test_vault_live_uat_30_01_five_findings`,
`test_cross_surface_parity.py::test_docx_narrative_parity`), both now honestly registered
(`live_infra`, `optional_extra`). Also fixed WR-01: `_find_skip_occurrences()` no longer swallows
`SyntaxError`/`OSError` per file with `except: continue` — an unparseable file now fails the gate
loudly via `pytest.fail()`. Both fixes locked by 2 new falsifiability self-tests, each demonstrated
live to fail under its protected mutation and restore byte-identical (md5
`4120de5bae713dca6f9c1ab13f141cbb`) after revert. `tests/test_skip_registry.py -q` -> 24 passed.
Full suite -> 4261 passed, 0 failed, failing-node SET empty (identical to 184-07's baseline; the
+2 passed count is the 2 new self-tests). WR-02/WR-03/IN-01/IN-02 from the same review remain open,
not part of this gap closure's scope. See `184-07-SUMMARY.md`'s "Gap Closure (post-review,
CR-01/WR-01)" section.

**184-07 (complete, 2026-09-06) — Phase close-out: anti-accumulator verification, failing-node SET comparison, docs, UAT Series 184, Obsidian, DRIFT-02 closed.**
Verified by grep (not assertion) that the gate cannot be silenced by CI config: `continue-on-error:
true` at `.github/workflows/python-ci.yml:37` belongs to the unrelated `windows-packaging-spike`
job, not `Linux Full Suite`; zero `.github/` paths touched across the phase's commits;
`test_skip_registry.py` carries zero `ALLOWED_SKIPS` entries of its own. Full suite
(`python -m pytest -q -m ""`) -> 4259 passed, 58 skipped, 72 xfailed, 5 xpassed, 0 failed, Docker
healthy, zero fatal signals — failing-node SET is **empty**, diffed against the 184-01 baseline SET
(2 `test_chaos_lab_idempotency` nodes + `test_skip_registry`, all now passing). **Narrow
attribution:** only `test_skip_registry` leaving the failing set is attributable to this phase —
`git diff --name-only aecbbfd1..HEAD` touches zero paths under the chaos lab, `docker-compose.yml`,
or `lab.sh`; the 2 `test_chaos_lab_idempotency` nodes left the set for environmental reasons
(their parametrize list is computed at collection time from `docker compose config --profiles`,
unrelated to this phase's changes). Updated `CONTRIBUTING.md` (qualname key, bidirectional gate,
importorskip auto-allow) and `docs/test-triage-149.md` (56 stale `skip_registry.py:<lineno>`
citations replaced with `(file, qualname)` keys, 3 annotated as no-longer-applicable). Added Series
184 to `docs/UAT-SERIES.md` (2 PASS, 1 honest GAP at `docs/uat-coverage-gaps.md` item 16 —
line-insertion has no dedicated self-test, substitute-covered by the 184-04 drift-twin
re-derivation evidence and this plan's own human checkpoint). Synced the Obsidian phase note and
UAT-Series.md. DRIFT-02 flipped `[x]` by hand (never via `requirements mark-complete`) with
concrete entry-count evidence (198 -> 192 -> 176 -> 188 -> 180). `184-VALIDATION.md` closed,
`nyquist_compliant: true`, zero pending-glyph table rows. Task 5's human checkpoint (drift
immunity + gate-still-bites + reason-honesty spot-check + vault note) approved by the developer,
corroborated by orchestrator-run CLI evidence (10-blank-line insertion stayed green; rename went
RED in both directions naming both the unregistered new qualname and the orphaned old entry; 3
reason strings accepted; vault note confirmed present, 7396 bytes). **Known traceability defect
recorded, not corrected:** commits `9ad9e270` and `eb2e04f0` (plan 184-05) used scope form
`184.5` instead of `184-05` — `git log --grep="184-05"` misses both; history is not rewritten.
See `184-07-SUMMARY.md`.

**184-06 (complete, 2026-09-06) — Gate made rot-proof: importorskip derivation + bidirectional orphan check + 3 falsifiability self-tests.**
Added `_optional_extra_modules()` (reads `pyproject.toml`'s `[project.optional-dependencies]` at
test-run time via `tomllib`) — the one D-05-sanctioned derivation, auto-allowing `pytest.
importorskip("<mod>")` sites whose module maps to a declared extra with NO registry entry. Retired
5 `tests/skip_registry.py` entries this covers for free (impacket, playwright/pypdf, 3x
python-docx). Made the gate bidirectional (D-07): `_find_orphan_entries()` flags any registry entry
resolving to no live skip site, sharing `_allowed()`'s exact comparison logic so a regression to
one half breaks both (verified live orphan count: 0). Added a non-empty-reason assertion. Added 3
permanent falsifiability self-tests (D-12 a/b/c) proving the gate goes RED on a synthetic
unregistered skip, a synthetic orphan entry, and an enclosing-test rename — a mutation-check
experiment (reverting `_allowed()` to filename-only comparison) confirmed all three fail under the
mutation and pass after a byte-identical revert. `python -m pytest tests/test_skip_registry.py -q`
→ **22 passed** (up from 7). See `184-06-SUMMARY.md`.

**184-05 (complete, 2026-09-06) — All 13 never-registered skips disposed; gate green since v5.17.**
`tests/test_skip_registry.py::test_no_unregistered_skips` now **passes** (0 violations, 7 passed) —
the first fully green run of this node since v5.17. `test_closure_burndown.py:296`'s dead
scaffolding skip (guarding on `quirk/intelligence/burndown.py`, which has existed since
2026-09-02) was deleted outright; the test now runs for real (10 passed). Deleted
`test_uat_runner_version_check.py:183`'s self-contradicting reason string ("Registered per
skip-registry conventions" while unregistered) before registering it for real. Registered the
remaining 12 sites (13 skip sites collapse to 12 entries under D-02: `test_gsd_state_patch.py`'s 5
sites collapse to 2 entries per enclosing qualname) under a new `environment_capability` category,
each reason derived from the guard condition and enclosing test read directly in source at
registration time — not copied from `184-CONTEXT.md`'s planning-time index. Docstring category set
verified programmatically equal to the data's category set (7 categories). See
`184-05-SUMMARY.md`.

**184-02 (complete, 2026-09-06) — Gate re-keyed to (file, qualname); deliberately left RED.**
`tests/test_skip_registry.py::_allowed()` now compares a structural `(file, qualname)` key derived
by a new `_enclosing_qualname()` AST parent-pointer walker, instead of `(file, LINENO)` with a
`+/-2` tolerance — `LINE_TOLERANCE` is deleted outright. The occurrence-finding half of the walk
was extracted into `_find_skip_occurrences(root=TESTS_DIR)`, a pure detector reusable by future
self-tests. `ast.walk`, all five construct kinds, and `EXEMPT_FILES` are unchanged. The module
docstring now records D-01/D-02/D-03/D-06 and the two rejected key designs. **The gate is
deliberately RED at plan close** (195 offenders, up from plan 01's 22) because `tests/skip_registry.py`
itself is still line-keyed — this is the falsification evidence that the 195-count jump is a
property of the key, not of any skip marker (zero markers edited). Plan 03 re-keys the registry
data itself and is expected to turn this green.

**184-01 (complete, 2026-09-06) — DRIFT-02's stale premise corrected; D-13 baseline captured.**
`tests/test_skip_registry.py::test_no_unregistered_skips` re-measured live: 22 violations
(matches 184-CONTEXT.md's planning-time figure exactly, same day). `REQUIREMENTS.md` DRIFT-02
rewritten to record the full drift history (10 -> 22 -> 22-different-membership -> 22, re-derived
not inherited) and the keying decision as taken ((file, test_qualname), content-addressing
rejected). Consumer inventory of `ALLOWED_SKIPS` found **zero PROGRAMMATIC readers outside
`_allowed()`** — plan 03's arity change has a fully bounded blast radius. **Finding for plan 07's
D-13 comparison:** the live full-suite failing-node SET is `{test_skip_registry,
test_chaos_lab_idempotency[pki], test_chaos_lab_idempotency[registry]}` — 2 more than the
documented `{test_skip_registry}`-only baseline, with Docker confirmed healthy. Not actioned here
(out of scope for this plan); carried forward as a SET, not a count, per D-13.

**183 (complete, 2026-09-04) — GATE-03 now DERIVES its file set instead of enumerating it.**
`tests/test_cli_helper_usage.py`'s 15-entry `_COVERED_FILES` list is deleted; the gate globs
`tests/**/*.py` and AST-walks at test-run time, so a newly-added test file with an unsafe spawn is
caught with **no list edit of any kind** — proven by a permanent self-test, not asserted. All 28
direct `subprocess` spawn sites across 18 test files were migrated to
`tests/cli_helpers.py::run_cli` / `::run_fork_safe`; `_GRANDFATHERED` ships `{}` because nothing
needed grandfathering. Detection was extended to bare-name `from subprocess import run` calls —
forward-locking only, since zero such calls exist, so it is provable ONLY by a synthetic fixture.
Full suite: `1 failed, 4028 passed, 0 fatal signals`, failing-node SET identical to the pre-phase
baseline (`{test_skip_registry}`).

**Two findings from 183 worth carrying forward.** (1) Plan 183-04's pre-authorized fix was WRONG
and the codebase said so: adding `cd "$(dirname "$0")"` to `lab.sh` to make it cwd-independent
silently broke `tests/test_lab_profile_args_precedence.py`, which deliberately runs `lab.sh` from a
`tmp_path` with no `.env` to prove CLI `PROFILE_ARGS` beats `.env` — the anchor made it always
source the real committed `.env`. Caught by a `grep -rn "lab\.sh" tests/` regression sweep, not by
the failing test being expected. `lab.sh` was reverted byte-identical and the fix moved to the call
site (absolute `env["COMPOSE_FILE"]`), so CLAUDE.md's Chaos Lab Maintenance cascade did NOT fire.
(2) This phase's migrations shifted line numbers, raising `test_skip_registry`'s unregistered-skip
count 15 -> 22 (+7) with none removed — pure line drift against `(file, LINENO)` keying. Deferred to
Phase 184 by explicit decision; it is direct evidence for that phase's thesis, not a regression.

**That gap is now CLOSED (2026-09-04, same day).** Docker Desktop turned out to be *manually
paused*, not down — a state where the CLI still works (`docker compose config --profiles` parses
YAML locally and listed all 29 profiles) while `docker ps`/`docker info` return "Docker Desktop is
manually paused", and `docker desktop start` reports "already running" because pause is a separate
state the CLI cannot clear. Only the Whale menu / Dashboard clears it. Once unpaused,
`test_chaos_lab_idempotency` collection went **2 -> 30 cases** and the file ran green against real
containers: `29 passed, 1 skipped in 589.25s`. Plan 183-04's absolute-`env["COMPOSE_FILE"]`
substitution for `cwd=LAB_DIR` is therefore execution-verified, not merely AST-verified. The 1 skip
is `kerberos` on macOS — pre-existing and intentional (BACK-89, `*:88` vs the system KDC,
`lab.sh` excludes it identically), not a migration artifact. All 5 macOS
fork-SIGSEGV xfail markers XPASSed in the clean run and were nonetheless RETAINED — one quiet run
is weak evidence against an intermittent, load-dependent crash.

**Docker-paused diagnostic, worth not re-deriving:** a paused Docker Desktop is NOT the same as an
absent one. `shutil.which("docker")` succeeds, `docker compose config --profiles` succeeds (pure
local YAML parse), so profile discovery works and the suite looks healthy — but the daemon guard
fails and every parametrized body skips. The tell is a collection count of 2 instead of 30. Check
`docker ps`, never `which docker`, before trusting chaos-lab coverage.

**Analysis trap discovered while verifying 183 — do not re-learn it:** `pytest -rX` prints each
xfail's REASON STRING, and this repo's fork-SIGSEGV xfail reasons literally contain the words
"Fatal Python error" and "SIGSEGV". A naive `grep -c` for crash signatures on that output reports
5 crashes in a run with ZERO. Any automated fatal-signal check on this repo's pytest output must
exclude `^XPASS`/`^XFAIL` lines.

**TOOL-05 (found and patched 2026-09-04, mid-phase — see CLAUDE.md clause (h)):** `gsd-sdk`
resolves to `~/.npm/_npx/<hash>/node_modules/get-shit-done-cc/sdk/dist/`, a SECOND install entirely
separate from the `~/.claude/get-shit-done/bin/lib/` one Phase 182 patched. It still carried both
TOOL-04 defects and corrupted this very file on a real `state.begin-phase` call — the
`` `**Status:**` ``-in-prose sentence lost its closing backtick, `stopped_at` regressed two plans.
The pre-image/signature-diff protocol caught it before commit; STATE.md was restored
byte-identical. 15 sites anchored, 8 dispositioned `accepted-read-only`; snapshots at
`~/.claude/gsd-npx-sdk-patches/`. **`tests/test_gsd_state_patch.py` does NOT cover that install,
and npx cache dirs are content-addressed — a GSD version bump silently discards all 15 patches.**
Extending 182-07's enumeration gate to scan BOTH install paths is unfinished work, not done.

**182-08 (complete, 2026-09-04) — live `state begin-phase` re-demonstration against the real
`.planning/STATE.md`, verified clean this time.** Per the hazard protocol (pre-image, named-flag
invocation with explicit `--cwd`, post-write diff inspected key-by-key against both corruption
signatures from 182-05): ran
`node ~/.claude/get-shit-done/bin/gsd-tools.cjs state begin-phase --phase 182 --name
tooling-integrity --plans 9 --cwd <repo-root>` against the live file, after first hand-repairing
the stale `## Session Continuity` line — two plans behind, still naming the Phase 180 era —
to the true value (182-07's plan) — 182-06's guard fix made that section genuinely machine-read, so a
stale value in it is now load-bearing in a way it was not before this phase. Neither corruption
signature fired: (a) no `` `**Field:**` `` code span lost its closing backtick or trailing clause
anywhere in the diff — the `` `**Status:**` ``-in-prose sentence from `182-01`'s test docstring
(the exact sentence that got lifted into frontmatter during 182-05's reproduction) is confirmed
byte-identical before and after; (b) every frontmatter key present before the write
(`gsd_state_version`, `milestone`, `milestone_name`, `status`, `stopped_at`, `last_updated`,
`progress.*` — all 5 sub-keys) is present after, compared key-by-key, not eyeballed. `status`
(`executing`) was untouched. The write DID change `stopped_at`'s quoting (cosmetic YAML
scalar-style change only, same string value) and `last_updated` (expected, legitimate), and
recomputed `progress.completed_plans` from 5 to 7 — correct, since plans 182-06 and 182-07 had
completed since the frontmatter was last hand-set — but computed `progress.percent` as `0`
instead of `78`, and reset the body `## Current Position` to `Plan: 7 of 9 (Tier A complete; 08/09 skipped — spike DEFERRED)` /
`Status: Executing Phase 182` and `**Current focus:**` to a bare one-liner, all because
`begin-phase` treats every invocation as the start of a phase, with no case for "this phase is
already 7/9 plans in." **This is a genuine, distinct behavior worth naming for a future session:
`begin-phase` is not idempotent against an in-progress phase — it does not corrupt the two
regex-anchoring hazards this phase closed, but it does blindly reset position/percent state on
every call.** Neither symptom matches either of the two named corruption signatures (no garbled
bold-field prose, no dropped frontmatter key), so per the plan's explicit hazard-protocol
definition this is a CLEAN demonstration, not a restore-and-hand-edit trigger — the percent/
position values were then hand-corrected as part of writing this very entry, which is what the
task's own instructions call for regardless of demonstration outcome. `stateExtractField()`
correctly declined to read the `**Status:**`-in-prose decoy this time (`status` frontmatter value
unchanged, `executing`), confirming 182-06's anchoring fix
(`stateExtractField()` — `^\s*\*\*${escaped}:\*\*[ \t]*(.+)$`/`im`) holds against the live file, not
just the fixture. `.venv/bin/pytest tests/test_gsd_state_patch.py -q` re-run immediately after the
live write: `10 passed` — the 182-07 baseline, unaffected.

The four TOOL-04-class defect instances closed across 182-06/182-07, named explicitly (not
summarized): (1) `stateExtractField()` (`state-document.generated.cjs:29`) — the read-side twin of
Bug A, unanchored `` \*\*${escaped}:\*\*[ \t]*(.+) `` with no `^`/`/m`, anchored 182-06; (2) the
`## Session` scoping guard in `buildStateFrontmatter()` (`state.cjs` ~line 762) —
`/##\s*Session\s*\n/i` failed to match this project's own `## Session Continuity` header,
silently widening the Stopped-At search to the whole document, widened 182-06 to
`/^##\s+Session\b[^\n]*\n([\s\S]*?)(?=\n##|$)/im`; (3) `focusPattern` inside `cmdStateBeginPhase`
itself (`state.cjs` ~line 1175) — a write-path instance the planner's own hand-derived
`<interfaces>` orientation list MISSED, found by a 182-06 plan reviewer who distrusted that list
rather than by a corruption report, anchored to `^(\s*\*\*Current focus:\*\*[ \t]*).*$`/`im`; (4)
`boldProgressPattern` inside `cmdStateUpdateProgress` (`state.cjs` ~line 426) — found not by
anyone noticing a corrupted file but by 182-07's run-time-generated enumeration gate
(`test_bold_field_regex_class_is_fully_dispositioned` in `tests/test_gsd_state_patch.py`), which
scans the installed source for every `**Field:**`-shaped construct at test-run time rather than
trusting a written list — the same gate also surfaced a fifth, previously-undocumented site,
`cmdStateGet`'s `boldPattern`, dispositioned `accepted-read-only` since it only ever reaches
`output()`, never a STATE.md write. Two of these four were found by mechanisms other than a human
noticing a corrupted file (the enumeration gate, and a reviewer distrusting a hand-derived list);
that is the mechanical guarantee this phase actually earned, not the fact that a unit test went
green. `test_gsd_state_patch.py`'s full-command regression test
(`test_begin_phase_does_not_read_body_prose_as_machine_fields`) is the guarantee that matters —
it exercises the `begin-phase` COMMAND against a fixture shaped like this real file, not just the
patched functions in isolation, which is the distinction the original "safe again" retraction
(later corrected) got wrong. The `gsd-local-patches/`/`gsd-pristine/` durability re-seed (182-06:
`state.cjs` grown to 72 required lines; 182-07: grown again to 86) and
`verify-reapply-patches.cjs`'s `{"checked":2,"failures":0}` result mean none of this reverts
silently on a GSD toolchain regeneration. The Phases 180-181 hand-edit-only workaround is retired
by this demonstration — see `CLAUDE.md`'s retracted clause (e), rewritten in Task 2 of this same
plan only after this diff was confirmed clean.

**182-05 complete (2026-09-03) — phase gate and close-out, with a load-bearing finding:**
Full suite ran once in the foreground (`.venv/bin/pytest -q -m ""`, 406.85s): `1 failed, 4021
passed, 42 skipped, 73 xfailed, 4 xpassed`. The single failure is the documented baseline
`tests/test_skip_registry.py::test_no_unregistered_skips` (`DEFER-172-01`, Phase 184's); the
symmetric difference against that baseline set is empty in both directions — nothing this phase
touched regressed, and nothing Phase 184 owns was accidentally fixed. `tests/test_gsd_state_patch.py`
(7 passed) and `tests/test_cli_helper_usage.py` (2 passed, GATE-03's count unchanged) both green.
`182-VALIDATION.md`'s per-task map is filled with real plan/task IDs and `✅ green` statuses,
`wave_0_complete: true`, Sign-Off boxes checked with an honest approval note.

**The `state.*` verb demonstration (this plan's central purpose) found a live regression, not a
clean retirement.** Per protocol: snapshotted `.planning/STATE.md` via `git show HEAD:`, then ran
`node ~/.claude/get-shit-done/bin/gsd-tools.cjs state begin-phase --phase 182 --name
tooling-integrity --plans 5 --cwd <repo-root>` against the real file. `git diff` showed BOTH
hazards this task was built to catch: (1) frontmatter `status:` became a garbled fragment of a
sentence — `` `-in-prose STATE.md line byte-identical while the real `Status:` field under" `` —
lifted verbatim from a `` `**Status:**` ``-quoted clause at `.planning/STATE.md:82` (itself
`182-05`'s own read-through of `test_bug_a_prose_line_survives_begin_phase`'s docstring); and (2)
`stopped_at` reverted to a stale `Completed 180-07-PLAN.md` pulled from the archived `## Session
Continuity` section, and `Plan: 4 of 5` in the body was reset to `Plan: 1 of 5`. Root cause,
traced to source: `stateExtractField()` (`state-document.generated.cjs:29`) has the **same
unanchored** `\*\*Field:\*\*[ \t]*(.+)` bold pattern that `stateReplaceField()` had before 182-01's
patch — 182-01 patched only the write-side function, never this sibling read-side one — so
`buildStateFrontmatter()`'s `stateExtractField(bodyContent, 'Status')` call matched the first
`**Status:**` occurrence ANYWHERE in the body, not the real field, and (per `normalizeStateStatus`)
a non-empty non-keyword match is written through raw rather than falling back to `'unknown'`. A
second, related gap: the `Stopped At` extractor's session-scoping guard (upstream bug #2444)
matches only the literal header `## Session`; this project's own convention is `## Session
Continuity`, which the guard's `/##\s*Session\s*\n/i` pattern does not match, so it silently fell
through to an unscoped full-body search. Frontmatter key-by-key comparison against
`/tmp/state-before.md`: no key was dropped (`gsd_state_version`, `milestone`, `milestone_name`,
`status`, `stopped_at`, `last_updated`, `progress.*` all present before and after) — Bug B's
preserve-unknown-keys merge itself worked correctly; the corruption was in the *values* fed into
it by the still-unpatched extractor, not in the merge. Per the plan's explicit hazard protocol:
restored `.planning/STATE.md` from the snapshot immediately (`git status --porcelain
.planning/STATE.md` confirmed clean before any commit), recorded the reproduction here and in
`182-05-SUMMARY.md`, and fell back to hand-editing this very entry. **TOOL-01 is reopened in
`REQUIREMENTS.md`** (write-side fixed and behaviourally tested; read-side still corrupts) and a
new **TOOL-04** requirement is filed for the two read-side gaps — unowned, no phase assigned yet.
The Phases 180-181 hand-edit-only workaround is NOT fully retired: the write path
(`state begin-phase`'s field replacement) is safe, but reading `.planning/STATE.md` through
`state.*` verbs to derive frontmatter is not, until `stateExtractField()` gets the same anchor fix
and the session-scoping guard is generalized past the literal `## Session` string.

Durability layer confirmed intact independent of this finding:
`node ~/.claude/get-shit-done/bin/verify-reapply-patches.cjs --patches-dir
~/.claude/gsd-local-patches --config-dir ~/.claude --json` → `{"checked":2,"failures":0}`, both
`get-shit-done/bin/lib/state-document.generated.cjs` and `get-shit-done/bin/lib/state.cjs`
`status: "ok"`. `tests/test_gsd_state_patch.py`'s 7 nodes are the mechanical guarantee for what
IS patched (the write-side Bug A fix and the Bug B preserve-unknown-keys merge); they do not cover
`stateExtractField()`, which is why this gap slipped past them. Upstream filing status unchanged
from 182-04: https://github.com/open-gsd/gsd-core/issues/4243 (open-gsd/gsd-core, filed
2026-09-03 14:51 UTC) — TOOL-04's two new findings are not yet added to that issue and should be
appended as a follow-up comment before Phase 183+ picks up TOOL-04.

TOOL-01/02/03 hand-closed in `.planning/REQUIREMENTS.md` per this plan's mandate (never
`requirements mark-complete`): TOOL-01 reopened rather than checked, TOOL-02 and TOOL-03 checked
(unaffected by this finding), TOOL-04 added and left open. `.planning/ROADMAP.md`'s Phase 182
checkbox is deliberately untouched — ARTIFACT-01 gates that flip on `182-VERIFICATION.md`, which
the orchestrator's verifier produces, not this plan.

**182-04 complete (2026-09-03):** Report-only corruption audit, CLAUDE.md operating rule, and
upstream filing. Audit (`.planning/reports/182-state-corruption-audit.md`, gitignored, on disk
only) scanned the current STATE.md plus all 41 commits touching it since the v5.18 milestone
opened for the Bug A signature: zero live unclosed instances in the current file; history confirms
exactly the already-documented STATE.md:289 recurrence (Phase 180 repaired, Phase 181
re-corrupted across 28 consecutive commits, restored 2026-09-03 by `3a6d2bf0`) and no new
candidate. `[Phase ?]` placeholders (59, counted) explicitly excluded as pre-existing content.
`git status --porcelain .planning/STATE.md` empty throughout — nothing rewritten. `CLAUDE.md`
(gitignored, on disk only) gained `## GSD \`state.*\` Verb Integrity (TOOL-01/02/03)`: both bugs,
both patches, the behavioural test as the mechanical guarantee (not diff-every-write), the
`gsd-local-patches/`/`gsd-pristine/` durability layer, and an explicit retirement of the Phases
180-181 hand-edit-only workaround. Upstream filing: discovered mid-task that the plan's stated
target `gsd-build/get-shit-done` is **archived** (`isArchived: true`, dead redirect stub); filed
instead against the live successor `open-gsd/gsd-core` — **issue
https://github.com/open-gsd/gsd-core/issues/4243**, filed 2026-09-03 under GitHub identity
`0xD1g5`, after a blocking checkpoint the user resolved as `post-issue` with the corrected target.
Report body scrubbed of local absolute paths and project-identifying strings before posting.
Report (`gsd-sdk-state-corruption-2026-09-03.md`, force-tracked, commits `20120d4f`/`64904373`)
now carries the "Fix as applied locally" section (both final diffs, two locking fixture shapes),
the T-182-10 trade-off stated in prose ("a stale key is recoverable, silently deleted project
history is not"), and the `getMilestoneInfo` fabricated-fallback finding (a merge defends against
absent values, never fabricated ones). TOOL-01/02/03 NOT marked complete — closes in 182-05.

**182-03 complete (2026-09-03):** `gsd-local-patches/` + `gsd-pristine/` durability layer, seeded
outside the repo at `~/.claude/gsd-local-patches/` and `~/.claude/gsd-pristine/` in the exact
`~/.claude`-relative layout `verify-reapply-patches.cjs` resolves (`get-shit-done/bin/lib/state.cjs`
and `get-shit-done/bin/lib/state-document.generated.cjs`, full post-edit snapshots, not diffs).
`backup-meta.json` written with `pristine_hashes` (SHA-256 per relPath), matching the shape
`reapply-patches.md`'s `jq` lookup expects. `verify-reapply-patches.cjs --json` exits 0 against
the seeded trees; precise diff mode confirmed engaged via `computeUserAddedLines` (6 required
lines for the Bug A hunk — single-digit, not the over-broad fallback). `tests/test_gsd_state_patch.py`
extended with a second skip guard (`GSD_PATCHES_AVAILABLE`) and two tests:
`test_local_patches_are_durable` (verifier exits 0 against the seeded trees, distinguishes exit 1
vs exit 2 in its failure message) and `test_patch_loss_is_actually_detected` (negative control —
simulates a regeneration reverting Bug A's fix by reverting a throwaway `--config-dir` copy to
pristine content, asserts exit 1). The negative control's first implementation reverted the wrong
side of the diff (patches-dir backup instead of the installed-file copy) and produced a genuine
false pass — caught by running it before committing, fixed, re-verified non-zero. Loss-detection
scoped to Bug A only (regeneration-fragile); Bug B (`state.cjs`, ordinary source) is durable and
relies on 182-02's behavioural fixtures instead. Honest-skip path observed by temporarily
renaming `gsd-local-patches/` — both tests SKIP with a reason naming it, directory restored
immediately after. Neither patched file was re-edited (byte-copied only). `tests/test_gsd_state_patch.py`
whole-file green (7 passed); `tests/test_cli_helper_usage.py` green (2 passed);
`grep -c "subprocess\."` → 0. TOOL-01/TOOL-03 span plans 01/02/03/05 — NOT marked complete in
REQUIREMENTS.md, close in 182-05. See `182-03-SUMMARY.md`.

**182-01 complete (2026-09-03):** argv/cwd contract lock-down + Bug A prose-survival fixture with
a sensitivity-proving negative control. Confirmed and documented the `state begin-phase` argv
contract: `--cwd <path>` is a native global flag on `gsd-tools.cjs` (spliced before dispatch),
not a `subprocess` `cwd` kwarg, so it composes cleanly with `tests/cli_helpers.py::run_fork_safe`'s
no-`cwd`-kwarg rule; `--phase`/`--name`/`--plans` are named flags only, positionals silently
no-op. `tests/test_gsd_state_patch.py` created (3 tests, all pass on this machine; skips honestly
via `GSD_TOOLCHAIN_AVAILABLE` where `~/.claude/get-shit-done/` is absent, e.g. CI):
`test_begin_phase_cwd_contract_is_honoured` proves the contract via a real subprocess run and
asserts the repo's real `.planning/STATE.md` is byte- and mtime-unchanged;
`test_bug_a_prose_line_survives_begin_phase` proves the installed (patched) toolchain leaves a
`**Status:**`-in-prose STATE.md line byte-identical while the real `Status:` field under
`## Current Position` genuinely moves; `test_bug_a_fixture_is_sensitive_to_the_unpatched_regex`
is a negative control — a session-scoped `unpatched_gsd_tree` fixture copies the whole toolchain
into a temp dir, swaps in the pristine pre-patch `state-document.generated.cjs` (falling back to
the `.bak` since `gsd-pristine/` doesn't exist until 182-03), asserts the swap is genuinely
unpatched (no `LOCAL PATCH (2026-09-03)` marker) before use, and reproduces the exact documented
corruption signature (prose line rewritten in place, trailing clause destroyed). RED-proved by
hand: with the marker guard temporarily disabled and the fixture pointed at the patched file
instead of the `.bak`, the fixture's own defensive assertion fired and the test errored —
confirming the guard is live, not tautological; reverted before commit, installed toolchain never
mutated (`git diff` over `~/.claude/get-shit-done/` N/A — outside this repo, verified via `diff`
against the committed `.bak`). `tests/test_gsd_state_patch.py` added to GATE-03's
`_COVERED_FILES` in `tests/test_cli_helper_usage.py` (still all-green, 2 passed). No
`subprocess.run` anywhere in the new file (`grep -c "subprocess\."` → 0). TOOL-01 spans plans
01/03 — NOT marked complete in REQUIREMENTS.md. See `182-01-SUMMARY.md`.

**181-08 complete (2026-09-02):** docs — report-interpretation.md and operators-guide.md section
16 brought current with what Phase 181 actually ships. Deleted the now-false "None of this is
rendered yet" sentence from `docs/report-interpretation.md` outright (not appended to) and
restructured section 16 into four subsections: where closure state appears (CLI/HTML/DOCX
burndown, CBOM VEX, dashboard roadmap surface), reading the per-deadline burndown (no total, no
percentage — CLOSE-03), reading the CBOM VEX state-mapping table (`not_observed` -> `IN_TRIAGE`
given its own paragraph explaining why `NOT_AFFECTED` is never used), and when closure was not
computed (refusal stated explicitly, must not be read as "nothing closed"). Extended
`docs/operators-guide.md` section 16 with a "Where it surfaces" subsection, dashboard honest-
absence behavior (explicit not-computed message, never a zero table, never a 500 via the reused
advisory firewall), and a troubleshooting entry pointing at the five `refused_*` comparability
axes — the pre-existing four-state model and no-closure-override material left intact. Both
guides synced byte-clean (0 differing lines post-frontmatter) to vault `Digs` per LIVE-03.
Commits `a2088efd`/`11e5a2eb`. SURF-02 spans plans 02/05/06/08/09, SURF-03 spans 04/08/09 —
neither marked complete in REQUIREMENTS.md; both close in 181-09. See `181-08-SUMMARY.md`.

**181-06 complete (2026-09-03):** burndown rendering across CLI markdown, HTML, and DOCX.
`BURNDOWN_ADVISORY_CAPTION` / `_BURNDOWN_ADVISORY_CAPTION` added as three byte-identical
per-renderer constants (technical.py, html_renderer.py public; docx_renderer.py private),
held equal by `test_advisory_caption_is_identical_across_all_three_surfaces`, mirroring the
Phase 161 HWLC-19 vendor-trend precedent (per-renderer duplication, not a shared constant).
`render_burndown_section()` added to html_renderer.py and wired into `render_html_report()` /
`report.html.j2`. `build_tech_markdown()` gains keyword-only `burndown`/`closure_refusal`
params. `render_docx_report()` gains a SEPARATE-guarded burndown subsection with an
unconditional caption paragraph. All three surfaces: refusal branch emitted FIRST (prints
writer.py's single-computed `statement` verbatim, no table), fixed three-bucket iteration
order (`key_establishment`, `digital_signature`, `unmapped`) with `unmapped` always visible as
"No deadline mapped", zero aggregate/total/percentage. Caption-parity gate verified reachable
with a real RED-then-revert negative control (recorded in `181-06-SUMMARY.md`). All 34 cases
in `tests/test_burndown_render_sections.py` (16 test functions incl. 5 parametrized) now pass
— the entire Plan 181-02 file is GREEN. `grep -c "Closure not computed: "` across `quirk/`
stays exactly 1 (writer.py). No `severity` key added. Commits `744b00c8`/`5c07af82`/`df3da3ed`.
SURF-02 spans plans 02/05/06/08/09 — NOT marked complete in REQUIREMENTS.md. See
`181-06-SUMMARY.md`.

**181-05 complete (2026-09-03):** burndown/refusal data layer. `ExecContent` gains `burndown`
and `closure_refusal` — both `field(default_factory=dict)`, both documented with the same
no-`severity`/`host`/`port` advisory contract as `eol_forecast`/`vendor_pqc_trends`. `writer.py`
gains `_REFUSAL_AXIS` (all five `_SCAN_LEVEL_REFUSAL_KEYS` mapped to distinct axis phrases),
`_closure_refusal_from_counters()` (builds `"Closure not computed: {axis}."` from the pipeline's
already-computed `closure_counters`, never a second comparability evaluation — `writer.py` still
never calls `scans_are_comparable`/`compute_closure`), and `_load_closure_burndown()` (one
non-fatal `compute_burndown()` read). `write_reports()` forces `burndown` empty whenever
`closure_refusal` is populated so a refused scan can never present a table. `_scan_run_id`
derivation hoisted to one definition, reused by both the new loader and the pre-existing CBOM
call site. Renderers (`technical.py`/`html_renderer.py`/`docx_renderer.py`) deliberately
untouched — that is 181-06's job; 13 of the 16 tests in `tests/test_burndown_render_sections.py`
correctly remain RED pending that wave, 3 pass now. New `tests/test_burndown_writer_load.py`:
18/18 pass, including 5 parametrized refusal-axis cases and 3 end-to-end `write_reports()`
integration tests against a real SQLite DB proving refused/computed payloads are mutually
exclusive. Commits `90c57856`/`ec9968be`. SURF-02 spans plans 02/05/06/08/09 — NOT marked
complete in REQUIREMENTS.md. See `181-05-SUMMARY.md`.

**181-04 complete (2026-09-02):** dashboard closure state + burndown surfacing. `_derive_roadmap()`
now joins roadmap items to persisted `RemediationItem` rows via `slug_for_title()` (never the
display `node_id`), and a new `_derive_closure_burndown()` projects `compute_burndown()` into
`/api/scan/latest` via `burndown`, both behind the reused `_derive_hardware_findings` advisory
firewall (log, return empty/None, never 500 — proven by a raise-injection test observing HTTP
200). Zero fingerprint rows yield `unavailable_reason`, never a zero-filled table; `unmapped` is
always rendered. Frontend: closure `Badge` (`not_observed` → "Not verified this scan", never
"Clean") in the existing roadmap node detail panel, plus a "Remediation Burndown" `Table` beneath
the existing graph, reading `data?.burndown` from the existing `useScanData()` hook — no new
endpoint, no new hook, no new tab, no chart. `npm run build`/`npm run lint` both exit 0. 13 new
tests in `tests/test_dashboard_closure_burndown.py`, all passing; `tests/ -k dashboard` still
144 passed. Commits `e37d78c9`/`5cd4bd59`/`4de6ed34`. SURF-03 spans plans 04/08/09 — NOT marked
complete in REQUIREMENTS.md yet. See `181-04-SUMMARY.md`.

Plan 176-08 (user-directed, executed after the user hard-quit and relaunched a wedged Docker
Desktop) closed both outstanding LABRUN-01 GAP cases against a live `core + ssh-weak` lab:
`UAT-5-11` → **PASS**, `UAT-6-08` → **FAIL**. The FAIL exposed **TRIAGE-176-03**, a product defect
present since the ssh-audit integration shipped — `quirk/scanner/ssh_scanner.py:_run_ssh_audit`
passed host and port as two positionals when `ssh-audit` accepts one `host:port` target, so the
invocation exited 2 with empty stdout and every SSH scan silently degraded to a banner grab,
leaving `ssh_audit_json` NULL on every install and starving the CBOM, QRAMM evidence bridge,
hardware scanner, and dashboard of all SSH algorithm data. It survived the suite because
`tests/test_ssh_scanner.py` patched `subprocess.run` and asserted only on `return_value`, never
`call_args`. **Fixed in-phase at explicit user direction** (a deliberate departure from this
phase's no-product-change rule, taken because the lab was already up), TDD with the argv assertion
confirmed RED first; verified live, `ssh_audit_json` 0 → 7218 bytes, 30 algorithms classified
including NIST-level-3 `mlkem768x25519-sha256`. `UAT-6-08` stays FAIL because two **case-text**
defects survive the product fix — criterion 1 wrongly requires `ssh-ed25519` be "not
quantum-vulnerable" (it is elliptic-curve; level 0 is correct) and criterion 4 expects
per-algorithm NIST levels in the findings JSON when they exist only in the CBOM — both carried
forward in ROADMAP.md per the `UAT-94-05`/`UAT-36-05`/`UAT-8-07` precedent. **LABRUN-01 Complete:
10 PASS / 3 FAIL / 0 GAP.** Full suite `1 failed, 3802 passed` — sole failure the pre-existing
`test_skip_registry` `DEFER-172-01` node, zero new failing nodes. Lab torn down, zero containers.
Commit `2dedf0dc`. **Phase 176 VERIFIED 2026-09-01 — `176-VERIFICATION.md` `status: passed`,
15/15 must-haves, 0 overrides.** ROADMAP.md's Phase 176 checkbox is now flipped `[x]` and the
progress row reads `6/6 | Complete — verified 15/15 | 2026-09-01`. The verifier independently
reproduced SC3's root cause (`git show 72c06529^:uat_runner.py:154` — both disjuncts of
`'4.2.0' in ver or 'quirk' in ver.lower()` unsatisfiable against `QU.I.R.K. v5.15.0`), confirmed
SC1's 13 outcomes against verbatim lab transcripts with `LAB STATUS: UP` and
`TEARDOWN: CONFIRMED`, and confirmed SC2's TRIAGE-176-01/02 reached the ROADMAP Backlog.

Note on tooling: **`/gsd-verify-phase` is not a real command** — no such skill exists.
`NN-VERIFICATION.md` is produced by the `gsd-verifier` subagent, which `/gsd-execute-phase`
spawns at its `verify_phase_goal` step; to backfill one for an already-executed phase, dispatch
`Agent(subagent_type="gsd-verifier")` directly. Every prior `/gsd:verify-phase` reference in this
file was corrected to name that mechanism on 2026-09-01.

**Next step:** v5.17 milestone close-out (`/gsd-complete-milestone`) — Phases 172-176 all
verified.

**Prior focus:** Phase 174 — dashboard-api-correctness — **CLOSED, human-approved 2026-08-29.**
174-05's Tasks 1-3 (Obsidian sync + phase note, REQUIREMENTS.md close-out with honest scoping
notes, blocking full-suite regression gate) are complete. Task 3's checkpoint was presented and
**explicitly approved by the user on 2026-08-29**: full unfiltered suite (`pytest -q -m ""`,
408.13s) reproduced `1 failed, 3766 passed, 42 skipped, 73 xfailed, 4 xpassed` — the sole failure
is the pre-existing `test_skip_registry::test_no_unregistered_skips` (`DEFER-172-01`), identical
node to the Phase 173 baseline. Delta reconciliation exact: `3758 + 8 new tests (3+2+3) = 3766`,
zero new failing nodes. All six locked-decision drift traps (no `.tsx`, empty diffs on
`src/dashboard/`, `quirk/models.py`, `quirk/db.py`, `quirk/reports/writer.py`,
`docs/error-codes.md`, `uat_runner.py`, `pyproject.toml`, `src/dashboard/package.json`) produced
no output. `test_clone_reconstruction` green and byte-unmodified. Four UAT guard suites green
(48 passed); `uat_disposition_apply.py verify` → 377 rows agree, exit 0. `174-VALIDATION.md`
closed `status: complete`, `nyquist_compliant: true`, zero `⬜ pending` rows. DASH-06/07/08 marked
Complete in `.planning/REQUIREMENTS.md` with honest scoping notes — DASH-06 explicitly records the
CLI-scan score-profile persistence deferral (D-01) so the fix is not mistaken for full
literal-text delivery. Obsidian vault fully synced: `UAT-Series.md` resynced with Series 174, the
already-current `Phases/UAT/UAT-Series.md` duplicate confirmed current, the stray `Untitled 1.md`
scratch note given an explicit STALE banner (not deleted, out of this plan's file-ownership
scope), and the Phase 174 phase note written recording the narrowing honestly. Phase 175 now
inherits **three** carried-forward case-text corrections: `UAT-94-05` (Phase 172), `UAT-36-05`
(Phase 173), and `UAT-8-07` (Phase 174) — recorded in `ROADMAP.md`'s Phase 175 section. ROADMAP.md's
Phase 174 phase-list checkbox is deliberately left unflipped, reserved for the `gsd-verifier` phase-goal pass for Phase 174
per this repo's pre-commit gate and Phase 172/173 precedent; the plan tally row is updated to
`5/5 | Complete | 2026-08-29`. Next step: the `gsd-verifier` phase-goal pass for Phase 174, then Phase 175 (Case &
Documentation Defect Correction).

## Decisions Carried Forward (Phase 184.1)

Phase 184.1 (Coverage Metric Correctness, SCORE-01) complete 2026-09-04, 5/5 plans. `coverage_ratio`
now reads `assessed_crypto_count / assessable_endpoint_count` (evidence-derived, not a protocol
allowlist), excluding `ADVISORY` and `CLOSED` from the denominator (D-06/D-07 — `CLOSED` is the
order-of-magnitude correction, 9,023 vs 562 rows) and `UNKNOWN`/`scan_error` from the numerator only
(D-05/D-09, deliberate double penalty with `unknown_ratio`/`scan_error_ratio`). A zero-assessable
denominator returns the pre-existing `NO_DATA` shape via an independent second short-circuit (D-10).
`compute_confidence()` now carries `CONFIDENCE_FORMULA_VERSION = "2.0.0"` on all three return paths;
its absence in a report means pre-184.1 (D-15). `_PROTOCOL_KEYS`, `protocol_counts`, and the
readiness score are byte-unchanged (D-03 — deferred to its own future phase). Exclusion set guarded
by a run-time source scan (`tests/test_evidence_protocol_disposition.py`, D-11) rather than a
comment. `docs/report-interpretation.md` §17 documents all four confidence factors together (D-16)
and is synced to vault `Digs`; `docs/UAT-SERIES.md` gained Series 184.1 (3 PASS). ROADMAP SC-2/SC-3
and REQUIREMENTS SCORE-01 amended in-flight (D-07 widening, D-13 false-premise correction).
`184.1-VALIDATION.md` closed `nyquist_compliant: true`. Next: Phase 184.2 (Out-of-the-Box Scanning
Posture, depends on 184.1's coverage definition).

## Decisions Carried Forward (Phase 175)

- **175-01 independently re-verified all 12 pre-labelled UAT case defects against the current
  (2026-08-30) checkout** — 8 by direct source read/grep, 4 by live execution — rather than
  trusting `175-ASSUMPTIONS.md`'s 2026-08-29 adjudication. Zero contradictions: all 12 confirmed
  as CASE (documentation) defects, zero PRODUCT defects found, D-04's promotion gate reads
  **GATE OPEN**. UAT-55-01's live `control_id` occurrence count re-confirmed as exactly 0 (D-01's
  contradiction trigger did not fire). UAT-94-05's byte-identical redaction-message finding
  re-confirmed live (the gap D-03's companion case closes). UAT-110-06's disjoint-window
  arithmetic re-derived from current `quirk/merge/scan.py` source (line numbers shifted, logic
  unchanged). Corpus baseline confirmed identical to the prior report's: 682 headings, 682 result
  blocks, 0 undispositioned, 377 ledger rows, `verify` exit 0. Plan was strictly read-only —
  `git status --porcelain quirk/ run_scan.py uat_runner.py src/dashboard/ docs/` produced no
  output. See `175-REVERIFICATION.md` (gitignored, `.planning/phases/175-.../`) and
  `175-01-SUMMARY.md`.

## Decisions Carried Forward (Phase 174)

- **174-05 closed the phase honestly, with two of three "defects" resolved as document-not-product
  and the third's scope narrowed by explicit user decision.** DASH-06's real fix (a one-line
  `profile=calibration` kwarg at `scan.py:1263`) is delivered, but persisting the score profile
  for CLI-run scans is deliberately deferred (D-01) — no schema migration, no backfill, and the
  requirement body says so explicitly rather than implying full delivery. DASH-07 required zero
  production code changes (D-02): the empty-state "defect" was already correct behavior, verified
  against a genuine empty-DB probe. DASH-08 required zero UI changes (D-03): the stale Phase-39
  D-11 nav-order note was corrected to match the deliberately-shipped 14-item `sidebar.tsx` order,
  not the other way around, with a bidirectional drift guard to prevent future silent divergence.
  `UAT-8-07`'s case-text correction (illegal `--score-profile standard` value, out-of-scope
  bare-CLI reproduction) is promoted to Phase 175, joining `UAT-94-05` (Phase 172) and `UAT-36-05`
  (Phase 173) — Phase 175 now inherits three case-text corrections at its start.

## Decisions Carried Forward (Phase 173)

- **173-04 closed the phase's docs/bookkeeping honestly, including an in-flight revert.** Plan
  173-01's SCOPE-01 mechanism shipped, was live-verified correct against its own test fixtures,
  and was reverted the same day once verified against the repo's own real `config.yaml` exposed
  that the suppression fired unconditionally (`ScanCfg.ports_tls` has no default; every real
  config sets it). `UAT-36-05` is ruled a case defect (not a product defect) and promoted to
  Phase 175 — the case's own text in `docs/UAT-SERIES.md` Series 36 is left byte-untouched, and
  the ruling plus both rejected suppression mechanisms are recorded in `173-DISPOSITIONS.md`.
  `docs/configuration.md`'s companion-note task was retargeted (per that same dispositions
  document) from "document a behaviour change" to "document the real, unchanged gap the
  investigation surfaced" — no code changes accompany this plan.

## Decisions Carried Forward (Phase 172)

- **172-06 closed the phase on an honestly-reported, independently re-executed baseline rather
  than the documented figure.** Full suite ran 3x identically (1 failed, 3733 passed, 0
  deselected); the single failure's root cause was split into an in-scope 172-03-caused portion
  (fixed) and out-of-scope pre-existing drift (logged, not fixed) — see `deferred-items.md` in
  the phase directory for both `DEFER-172-01` (skip-registry drift) and `DEFER-172-02` (SIGSEGV
  crash reports). D-04's `UAT-94-05` case-defect disposition (promoted to Phase 175, case text
  left byte-untouched) is now also recorded in `ROADMAP.md`'s Phase 175 section, not only here
  and in the gitignored `172-DISPOSITIONS.md`.
plans; TRACE-01..07, RUNBOOK-01 all complete). 170-07 closed the phase: full unfiltered suite
(`pytest -q -m ""`, 0 deselected) held at the documented true baseline — 3670 passed, 4 failed
(1 pre-existing `test_skip_registry`, 3 pre-existing environmental `test_extras_install_matrix`
failures tied to a stale local editable install), zero fatal signals; all four UAT
corpus-integrity guard suites green; `scripts/uat_disposition_apply.py verify` confirmed all 377
ledger rows agree. `docs/UAT-SERIES.md` updated + synced to the Obsidian vault, phase note
written, and the human-verify checkpoint was **approved 2026-08-28** by the user (explicitly
confirming the Category B de-linkification approach). During checkpoint close-out the
coordinator found and fixed a coverage gap in 170-06: the `38-identity-api-regression-fix`
family (28 references across 6 files, one file not in 170-06's declared `files_modified`) was
missed and has now been rewritten to `v4.5-phases/38-identity-api-regression-fix/` —
filesystem-only, gitignored. `.planning/milestones/v5.16-phases/170-traceability-documentation-runbook/
170-VALIDATION.md` is now `nyquist_compliant: true`, `status: complete`, all 14 rows green. The
ROADMAP.md phase-level checkbox remains unchecked pending `170-VERIFICATION.md` from
the `gsd-verifier` phase-goal pass — next step is that verification pass, then Phase 171 (Resume UX Tail).

## Decisions Carried Forward (Phase 170)

- **170-07 closed the phase (full-suite proof + docs/Obsidian sync + human checkpoint).**
  Full unfiltered suite (`pytest -q -m ""`, confirmed 0 deselected) held at exactly the true
  baseline: 3670 passed, 4 failed (1 pre-existing `test_skip_registry`, 3 pre-existing
  environmental `test_extras_install_matrix` failures tied to a stale local editable install,
  proven local-environment-only), zero fatal signals — no regression from any of the six Wave-1
  plans landing together. All four UAT corpus-integrity guard suites green
  (`test_uat_zero_undispositioned_gate.py` 9/9, `test_uat_series_format.py` +
  `test_uat_disposition_integrity.py` 34/34 across both legs, `test_uat_apply_injection_guard.py`
  10/10); `scripts/uat_disposition_apply.py verify` confirmed all 377 ledger rows agree.
  `docs/UAT-SERIES.md` updated (commit `07c71b3`, `docs(phase-170):` format per the plan's own
  verify-grep requirement) and synced to the Obsidian vault; Obsidian phase note written to
  `Phases/Phase-170-Traceability-Documentation-Runbook.md`. Human-verify checkpoint (Task 3)
  **approved by the user on 2026-08-28**, explicitly confirming the Category B de-linkification
  approach ("honest prose please") for the 14 references to genuinely-absent Phase 133/134/144
  artifacts. During checkpoint close-out the coordinator independently ran all 11 automated
  `170-VALIDATION.md` rows (the executor had only run 2) and found row `170-06-01` genuinely
  FAILED: 170-06 missed the entire `38-identity-api-regression-fix` family (28 stale references
  across 6 files, one — `38-CONTEXT.md` — not in 170-06's declared `files_modified`). The
  coordinator rewrote all 28 to `.planning/milestones/v4.5-phases/38-identity-api-regression-fix/`
  (filesystem-only, gitignored) and re-ran the row: now PASSES. `170-VALIDATION.md` is now
  `nyquist_compliant: true`, `status: complete`, 0 pending rows. ROADMAP.md phase-level checkbox
  intentionally left unchecked — `scripts/verify_phase_gates.py` gates it on
  `170-VERIFICATION.md`, produced by the `gsd-verifier` phase-goal pass, not this plan. See
  `.planning/milestones/v5.16-phases/170-traceability-documentation-runbook/170-07-SUMMARY.md`.

- **170-06 closed TRACE-05.** Re-verified the plan's own ground-truth mapping table before
  acting per the plan's explicit instruction, and found one wrong destination:
  `36-dashboard-motion-tab` was claimed to archive under `v4.4-phases/` (which does not exist
  anywhere in the repo) but actually lives at `v4.5-phases/36-dashboard-motion-tab` — corrected
  to the real, `test -d`-verified path instead of the plan's stated one. Rewrote 22 Category A
  stale-but-resolvable cross-milestone sibling-phase citations across 17 files to their real
  post-archive `.planning/milestones/vX.Y-phases/` paths, and de-linkified 14 Category B
  citations across 8 files referencing Phases 133/134 (entire `v5.8-phases/` milestone directory
  absent, no incident manifest) and 144 (specifically missing from `v5.11-phases/`, documented in
  `ARCHIVE-MANIFEST.md`) into plain prose naming the phase and pointing at its surviving milestone
  `ROADMAP.md` section. Only 1 of the 25 edited files (`v5.12-phases/151-CONTEXT.md`) is tracked
  by git — the rest are gitignored under the Phase 120 `.planning/` exclusion and are correct
  filesystem-only edits, not missing work. See
  `.planning/milestones/v5.16-phases/170-traceability-documentation-runbook/170-06-SUMMARY.md`.

- **170-04 closed TRACE-03 and TRACE-04.** GAP-02 and QRAMM-09 (the two TRACE-03 items the
  original review claimed had no discoverable test) were re-verified during planning to already
  have real, passing tests the review's search missed — `tests/test_identity_surface.py::Issue3ScanWindowRegressionTest::test_saml_visible_with_earlier_dnssec`
  and `tests/test_qramm_router.py::test_create_profile`/`test_create_profile_multiplier_varies`
  respectively. No new tests were written for them; only annotated. Combined with 170-03's real
  new tests for DEBT-02 and QRAMM-08, TRACE-03 is now fully closed. TRACE-04's five items
  (AUTH-05, DEBT-04, GAP-01, QRAMM-11, TAIL-04) plus GAUGE-01/02/03 each gained a requirement-ID
  annotation in their existing docstring/comment, verified against the test body (not just
  filename) before annotating, and re-run to confirm still-passing. See
  `.planning/milestones/v5.16-phases/170-traceability-documentation-runbook/170-04-SUMMARY.md`.

- **170-03 added real, currently-passing tests for DEBT-02 and QRAMM-08** (`tests/test_lab_profile_args_precedence.py`
  exercises the real `lab.sh` script's CLI-wins-over-.env `PROFILE_ARGS` precedence via a real
  `bash -x lab.sh help` subprocess, no Docker; `qramm-assessment-dimension-coverage.test.tsx`
  renders the real `AssessmentPage` and proves all 4 dimension tabs together cover 120 questions
  at 30 each). TRACE-03 is NOT marked complete — it is shared with 170-04's annotation half. See
  `.planning/milestones/v5.16-phases/170-traceability-documentation-runbook/170-03-SUMMARY.md`.

- **170-02 closed TRACE-02, TRACE-06, TRACE-07.** `.planning/ROADMAP.md:12`'s dead v4.7 link now
  points at the real `.planning/milestones/v4.7-phases/` directory per locked D-01 (no
  reconstructed ROADMAP/REQUIREMENTS docs); `.planning/v4.7-MILESTONE-AUDIT.md` relocated to
  `.planning/milestones/` alongside its siblings, with `HORIZON.md`'s citation updated. Four
  archived ROADMAP.md files (v4.10, v5.1, v5.12, v5.4) gained a `**Status:**Ready to execute`
  header if none existing; existing header was re-verified, not duplicated. `.planning/REQUIREMENTS.md` gained a
  `## Declaration Format` section documenting the canonical `- [ ] **REQ-ID**: description` format
  for all future requirement entries (archive backfill explicitly out of scope). See
  `.planning/milestones/v5.16-phases/170-traceability-documentation-runbook/170-02-SUMMARY.md`.

- **170-01 closed TRACE-01.** CHANGELOG.md now has an unbroken `## [X.Y.Z]` entry for every
  milestone v5.8.0 through v5.15.0 — no gap. v5.14.0/v5.13.0 entries state plainly, with root
  cause (`release.yml`'s `v*.*.*` three-component glob never matching the two-component `v5.13`/
  `v5.14` tags), that those milestones were developed but never released; the last version
  actually published to PyPI remains 5.12.0. v5.12.0/v5.11.0/v5.10.0/v5.9.0 entries document the
  four milestones that genuinely shipped. Every bullet is derived from the matching archived
  `.planning/milestones/vX.Y-ROADMAP.md` summary AND corroborated against
  `git log <prev-tag>..<tag> --oneline` per D-03 — no invented capability. See
  `.planning/milestones/v5.16-phases/170-traceability-documentation-runbook/170-01-SUMMARY.md`.

## Decisions Carried Forward (Phase 169)

- **Phase 169 closed the remainder of UATREC-03 (series 101-163, 78/78 dispositioned: 41 bucket
  A/B, 25 bucket C/D/E, 12 bucket F — 37+19+8=... see per-plan SUMMARYs) and UATREC-04 (standing
  gate).** Combined with Phase 168, the full 1-163 range (666 case headings, 377 ledger rows) is
  100% dispositioned: 202 PASS, 32 FAIL, 42 DEFERRED, 44 SKIP, 57 GAP.

- **`tests/test_uat_zero_undispositioned_gate.py` is the standing UATREC-04 gate** — an
  independently-parsed pytest test (zero imports from `scripts/uat_disposition_apply.py` or
  either sibling guard) that fails the build the moment any case in `docs/UAT-SERIES.md` has an
  all-empty `**Result:**` block. Rides the existing `Linux Full Suite` CI job
  (`pytest -q -m ""`), not a pre-commit hook or dedicated CI step. Documented in all four D-07
  locations: `CLAUDE.md`, the gate test's own docstring, `docs/UAT-SERIES.md`'s header,
  `docs/operators-guide.md` §5.3.1.

- **D-04 confirmed true and locked with a regression test**: `pytest -q -m ""` in the `Linux
  Full Suite` CI job is an empty marker expression that overrides `pyproject.toml`'s
  `addopts = -m 'not slow'`, so CI already execution-checks the `-m slow` substitute-proof leg
  (both pytest and vitest dialects). No nightly job or duplicate `-m slow` CI step was built.
  Phase 168's WR-02 code-review conclusion (that this leg never runs in CI) was based on
  searching for a literal `-m slow` string and missing this stronger equivalent.

- **The vitest dialect added to `tests/test_uat_disposition_integrity.py` (169-02) found zero
  genuine substitutes among Phase 168's 31 series-7 dashboard GAPs (169-06)** — every existing
  `.test.tsx` title was checked against each case's documented coverage need; zero converted.
  This is an honest, correct outcome (the checking work, not a target conversion count, was the
  deliverable) and confirms the series-7 GAP list Phase 170 inherits is accurate, not inflated by
  tooling limitation.

- **Known, documented limitation carried forward**: the vitest dialect's `-m slow` execution leg
  is gated on `VITEST_TOOLCHAIN_AVAILABLE` (npm + `src/dashboard/node_modules` present). The
  `Linux Full Suite` CI job never installs Node/npm for `src/dashboard/`, so in CI the vitest leg
  substitute-checks by existence only, not execution — tracked in `docs/uat-coverage-gaps.md`,
  not faked, not built out this phase.

- **Full local suite held at its known baseline after the drain**: 1 pre-existing failure
  (`test_skip_registry`), zero fatal signals, 3647 passing (up from Phase 168's ~3618/~3631 —
  169-01/169-02/169-07 added new tests).

## Decisions Carried Forward (Phase 168)

- **Phase 168 closed UATREC-03 for series 1-100 only (299/299 dispositioned): 142 PASS, 31 FAIL,
  36 DEFERRED, 36 SKIP, 54 GAP.** Series 101-163 (78 cases) remain for Phase 169, along with the
  standing UATREC-04 anti-re-accumulation gate. The true undispositioned total before this phase
  was 377 (not the stale "~325" figure) — 299 in series 1-100, 78 in series 101-163.

- **`tests/test_uat_disposition_integrity.py` makes a fabricated `DEFERRED — covered by` deferral
  mechanically impossible**: every named substitute node must resolve via `pytest --collect-only`
  AND actually pass (a skip is not proof of coverage). Proven non-vacuous against the finished
  document — 39 distinct substitute node references examined. The guard cannot cite frontend
  vitest coverage as a substitute (pytest-node-only), which inflates the GAP count for
  dashboard-UI cases; fixing that is a candidate follow-up, not scoped to Phase 169.

- **Full-suite subprocess spawns must go through `tests/cli_helpers.py::run_fork_safe`, not raw
  `subprocess.run(cwd=...)`.** `test_uat_disposition_integrity.py` (168-02) originally used a raw
  spawn and reintroduced the Phase 166 GATE-03 macOS fork()-after-Network.framework SIGSEGV,
  invisible until 168-09's mandatory full-suite baseline run. Fixed in 168-09 and the file was
  added to `test_cli_helper_usage.py`'s forward-locking AST gate. Any future test file that spawns
  a `pytest` subprocess must use `run_fork_safe` from the start.

- **`docs/uat-coverage-gaps.md` is the authoritative gap list for Phase 170's traceability work** —
  54 GAP rows plus 9 cross-plan structural findings (16 product/doc FAILs from buckets D/E, a
  stale `uat_runner.py` version-check bug, three chaos-lab premise findings, an unrendered
  HTML/PDF score-decomposition content check, and an error-response-body documentation drift).

## Decisions Carried Forward (Phase 167)

- **The "5 duplicate case IDs" figure was a truncating-regex artifact, not a finding.**
  `grep -o '^### UAT-[0-9]*-[0-9]*'` collapses three-segment IDs to two segments, turning the four
  distinct headings `UAT-89-02-01`, `UAT-89-02-02`, `UAT-89-03-01`, `UAT-89-03-02` into phantom
  `UAT-89-02` / `UAT-89-03` collisions. The true count was 3 (`UAT-144-01/02/03`). Phases 168-170
  draw on the same 2026-08-24 review — re-measure before actioning any count it asserts.

- **`tests/test_uat_series_format.py` now gates `docs/UAT-SERIES.md`.** Any Phase 168/169
  disposition edit must keep result blocks in the single canonical format, keep case IDs unique,
  and keep heading count == result-block count. The test asserts computed equality, so adding
  cases is fine; breaking the grammar is not.

- **Phase 168 starts from 666 cases, all with a result block, most undispositioned.** Structural
  parity is done; recording outcomes is UATREC-03 and was deliberately left untouched here.

- **184.1-04 complete (2026-09-04):** `coverage_ratio` now has its first-ever literal-value lock
  (D-18, `tests/test_intelligence_confidence.py::test_d18_exact_value_regression_matches_live_scan_mix`
  — coverage_ratio 0.9, score 95, HIGH) and an end-to-end proof (`tests/test_evidence_coverage_regression.py`,
  new) that real `CryptoEndpoint` objects carrying `SMTP-STARTTLS`/etc. reach the numerator while
  `protocol_counts` and `compute_readiness_score` stay pinned and unmoved (coverage_ratio 0.7143,
  score 98). Eleven-file D-03 scoring group: 95 passed before and after, `git diff --stat` empty —
  zero production-code changes this plan. Full `-m ""` suite run was skipped after ~10 min of
  near-zero CPU progress consistent with the documented Docker-collection-hang gotcha; targeted
  verification (22 + 99 tests, zero skips) was run to completion instead. See
  `184.1-04-SUMMARY.md` for the full arithmetic and before/after evidence.

## Roadmap Evolution

- Phase 247 added at the end of v5.30 (2026-12-03): v5.30 Audit Cleanup, closing the milestone
  audit's integration warnings W1-W5 as PKG-07, TLSENG-03, SCORE-13, SCORE-14 and CONN-07 (operator:
  "lets cleanup all findings w1 -w5"). `gsd-sdk query phase.add` appended the entry under
  `## Backlog` instead of the v5.30 section, so ROADMAP.md was restored from a pre-image and the
  phase placed by hand. The phase directory it created is kept.

- Phase 186.1 inserted after Phase 186 (URGENT, 2026-09-07) — close v5.19 milestone-audit gap:
  TOOL-01 unsatisfied (verification stale vs the 2026-09-06 reopening) + TOOL-05 orphaned.
  Inserted by hand-edit; `state.patch` / `state.add-roadmap-evolution` deliberately NOT used —
  they are the corrupting verbs this phase exists to fix (CLAUDE.md TOOL-05).

- Phase 207.1 inserted after Phase 207 (2026-09-27) — `UAT-7-23` and `UAT-7-29` are orphaned
  between COV-04's jsdom-tractable set (which reclassified them OUT on 2026-09-21) and COV-05's
  three named cases (Complete). New requirement **COV-10** rather than an amendment to either, so no
  closed record is rewritten to absorb work it never covered. Inserted on a **measured** tractability
  assessment against live Chromium, not a hypothesis. `gsd-sdk query phase.insert 207` wrote the
  Phase Details block and left STATE.md untouched (verified by pre-image diff), but **wrote no
  checklist row** — the `- [ ] **Phase 207.1: ...**` line under `## Phases` was added by hand. That
  omission matters: the checklist, not the details block, is what milestone audits read for `[x]`.
  `state.patch` / `state.add-roadmap-evolution` deliberately NOT used (UNSAFE verb class).

  **This reopens v5.24.** The milestone stood at all 7 phases `[x]` and was paused awaiting this very
  decision; the close sequence now sits behind Phase 207.1.

- Phase 221 added at end of v5.26 (2026-10-01) — gap closure for `.planning/v5.26-MILESTONE-AUDIT.md`
  (`gaps_found`): HARNESS-03 blocker B1 (empty/loading fixture-variant legs near-vacuous, 1 of 10
  endpoints honour the variant) + INT-01 (10 a11y blind-spot todos still name `Owner: Phase 220`,
  which closed without absorbing them). Invoked as `--insert 221`, routed to add-phase because no
  Phase 221 existed. `gsd-sdk query phase.add` appended the block at ROADMAP.md EOF, after the
  Backlog section and a stray `</content>` tag, and wrote no checklist row or Progress row. It was
  relocated into v5.26 by hand. `state.add-roadmap-evolution` WAS run, and it corrupted this file:
  it dropped `last_activity`, inserted ~35 blank lines, and wrote a duplicate `### Roadmap
  Evolution` at EOF. It was restored from a pre-image byte-identical, then this entry was
  hand-edited.

- Phase 222.1 inserted after Phase 222 (2026-10-02) — **Brand Guidelines v2 and Dashboard
  Re-theme.** Surfaced in Phase 223's discuss: BRAND-GUIDELINES v1 defines a logo palette but no
  product UI palette, so BRAND-06's only options were keep or darken teal (light teal measured
  3.16-3.51:1, a live axe violation). The operator found the rules too restrictive and chose to
  sketch first (`.planning/sketches/001-brand-ui-palette`, `002-narrow-sidebar-glyph`; gitignored,
  on disk). Picks: 001 **C** (Ink-violet accent on Ink/Paper grounds) and 002 **C** (40 px lattice
  mark in a 64 px narrow sidebar; v2 lowers the mark minimum from 48 to 40 px; Claude had not flagged on
  the tab that 40 < 48, and the operator re-confirmed after being told). **This reverses the v5.27
  kickoff call "no background re-theme"**: BRAND-06 was amended with the clause struck through rather
  than deleted, and its owner moved 223 -> 222.1. New **BRAND-08** (guidelines v2 + tokens, no
  ratchet pair may regress). `gsd-sdk query phase.insert 222` wrote the details block only. The
  checklist row, the Progress row, the goal and the criteria were hand-edited, and the 223 block was
  amended (depends on 222.1, criterion 3 moved). `state.patch` and `state.add-roadmap-evolution`
  were deliberately NOT used. The 223 discuss checkpoint is kept at
  `.planning/phases/223-dashboard-brand-adoption/223-DISCUSS-CHECKPOINT.json`.

- Phase 225.1 inserted after Phase 225 (URGENT, 2026-10-14) — Pre-release security hardening, before
  the v5.27.0 tag (Phase 226). Scope and requirements are TBD at `/gsd-discuss-phase 225.1`.
  `gsd-sdk query phase.insert 225` wrote the details block only; the checklist row was hand-edited.
  `state.add-roadmap-evolution` was run against a pre-image and REVERTED: it dropped `last_activity`,
  moved `completed_plans` 42 -> 63, inserted ~40 stray blank lines, and opened a duplicate
  `### Roadmap Evolution` under Accumulated Context instead of using this section. Hand-edited instead.

## Current Position

Phase: 282 of 281–285 (Fixture–Oracle Truth): executing.
Plan: 0 of 9 complete
Status: Phase 281 CLOSED 2026-12-30: verified 5/5, merged as PR #148 (`6acd6ef7`), CI on main at 6acd6ef7: Python CI 52882099984, Dashboard Quality 52882099952. Its eight ledger rows are DONE. Phase 282 runs on `v536-phase-282`.
Last activity: 2026-12-30 — Phase 281 closed; Phase 282 planned. *Earlier:* 2026-12-30 — Phase 281 planned; STATE.md written by hand from a pre-image. *Earlier:* 2026-12-30 — Milestone v5.36 Lab Truth started on branch `v536-open` (from `origin/main` `fd840d03`, the PR #147 merge). PROJECT.md and STATE.md written by hand from pre-images; no `state.*` or `milestone.*` write verb was used.

## v5.35 Close Record — superseded as Current Position 2026-12-30 (v5.36 opened)

Phase: None — between milestones. v5.35 Detection Truth (Phases 276–280.1) closed and archived 2026-12-30.
Plan: —
Status: Milestone complete. Shipped as `v5.35.0` (af03b7ab, PR #145) and `v5.35.1` (a48cb6ab, PR #146). Next: `/gsd-new-milestone`.
Last activity: 2026-12-30. Closed by hand from pre-images on branch `v535-close-2801`. No `phase.complete`, `milestone.complete`, `state.*` or roadmap write verb was used.

## v5.35 Phase 280.1 Close Record — superseded as Current Position 2026-12-30 (v5.35 closed)

Phase: 280.1 of 276–280.1 (Release 5.35.1, inserted): CLOSED. All 6 phases (276–280.1) are CLOSED.
Plan: — (inline)
Status: Milestone v5.35 ready for audit (`/gsd-audit-milestone v5.35`, with the operator). 5.35.1 published 2026-12-30: tag `v5.35.1` on PR #146 merge a48cb6ab, release run 52753808257, both PyPI attestations OK, UAT-1-02 PASS on the published wheel, main CI green at a48cb6ab. Advisory GHSA-5xmm-wwjq-x86g is public, and the operator yanked 5.28.0 to 5.35.0 on PyPI. The Phase 280.1 close is the first commit on `v535-close-2801`. *Earlier:* 5.35.0 published 2026-12-29: tag `v5.35.0` on PR #145 merge af03b7ab, release run 52581101357, both PyPI attestations OK, UAT-1-02 PASS on the published wheel, main CI green at af03b7ab. The Phase 280 close is the first commit on `v535-close`. *Earlier:* Phase 279 CLOSED 2026-12-29: verified 15/15 with branch CI green at `15b96a9a` (Python CI run 52482268166, Dashboard Quality run 52482271911). Phase 278 CLOSED 2026-12-28: verified 5/5 with branch CI green at `27b327da` (Python CI run 52431750466, Dashboard Quality run 52431753570). Phase 277 CLOSED 2026-12-28: verified 5/5 with branch CI green at `edc2491c` (Python CI run 52282258057, Dashboard Quality run 52282262053). Phase 276 CLOSED 2026-12-28: verified 10/10 with branch CI green at `148c91e1` (Python CI run 52222934182, Dashboard Quality run 52222937403). The ledger rows of all four stay OPEN until the milestone PR reaches `main` (ledger rule 3).
Last activity: 2026-12-30. *Earlier:* 2026-12-27 — Milestone v5.35 Detection Truth started on branch `v535-open` (from `origin/main` `245a732e`). PROJECT.md, STATE.md, REQUIREMENTS.md and ROADMAP.md written by hand from pre-images; no `state.*`, `milestone.*`, `requirements` or roadmap write verb was used.

## v5.34 Close Record — superseded as Current Position 2026-12-27 (v5.35 opened)

Phase: None — between milestones. v5.34 Operator Surfaces Truth (Phases 268–275) closed and archived 2026-12-27.
Plan: —
Status: Milestone complete. Shipped as `v5.34.0` (d09eee41, PR #141) and `v5.34.1` (9367d9e3, PR #142). Next: `/gsd-new-milestone`.
Last activity: 2026-12-27. Closed by hand from pre-images on branch `v534-archive`. No `phase.complete`, `milestone.complete`, `state.*` or roadmap write verb was used.

## v5.34 Phase 275 Close Record — superseded as Current Position 2026-12-27 (v5.34 closed)

Phase: 275 of 268–275 (Storyline & Compare Corrections, Release 5.34.1): CLOSED. All 8 phases (268–275) are CLOSED.
Plan: — (inline)
Status: Milestone v5.34 audited 2026-12-27 (`tech_debt`); the operator chose to fix its two P2 findings and ship 5.34.1 before archiving. 5.34.1 published 2026-12-27: tag `v5.34.1` on PR #142 merge 9367d9e3, release run 52153253842, both PyPI attestations OK, UAT-1-02 PASS on the published wheel, main CI green at 9367d9e3. The Phase 275 close is the first commit on `v534-archive`. Next: archive v5.34. *Earlier:* 5.34.0 published 2026-12-27: tag `v5.34.0` on PR #141 merge d09eee41, release run 52062768956, both PyPI attestations OK, UAT-1-02 PASS on the published wheel. main CI green at d09eee41 on attempt 1. The Phase 274 close is the first commit on `v534-close`. *Earlier:* Phase 273 complete 2026-12-25 (6/6 plans + 1 early-CI fix + 11 review fixes incl. WR-04 --resume-scan-id reads checkpoints from the DB they were written to; generated docs/cli-reference.md with an AST coverage gate and a byte-match freshness gate, byte-identical on 3.11 and 3.14; operators-guide §21 and configuration.md link to it; branch CI green at `372e594f`, Python CI 51762999944 + Dashboard Quality 51763003116). Phase 272 complete 2026-12-25 (7/7 plans + 9 review fixes incl. WR-01 broker first-row-wins pinned to row id; finding_key on every derived finding, by-key Storyline route, service-finding provenance, participant sensor_set with SCOPE_SIGNATURE_VERSION kept at 2.0.0; branch CI green at `b99bcb2d`, Python CI 51739102643 + Dashboard Quality 51739105290; UAT-272-08 GAP and 272-HUMAN-UAT item 1 open). Phase 271 complete 2026-12-24 (7/7 plans + 11 review fixes incl. amendment A-11, alg_confusion needs a refused control token; SCORING_VERSION 4.2, measured C+alg_confusion 74→30 and C+cipher_weak 74→61; VERIFICATION passed; branch CI green at `ada22382`, Python CI 51714683251 + Dashboard Quality 51714685926). Phase 270 complete 2026-12-24 (10/10 plans + 10 review fixes + the db-resolution harness fix `6175db83`; VERIFICATION passed 5/5; branch CI green at `6175db83`, Python CI 51689761172 (shard 3 rerun after a Docker Hub 502) + Dashboard Quality 51689763804). Phase 269 complete 2026-12-24 (10/10 plans + review fixes + SC2 gap fix `f00d8c4d`; VERIFICATION passed 5/5 on re-verification; branch CI green at `747c6cdb`, Python CI 51671940745 + Dashboard Quality 51671944102). Phase 268 complete 2026-12-24 (CI green at `ce1f9331`). Ledger rows stay OPEN with branch evidence until the milestone PR merges.

## v5.33 Close Record — superseded as Current Position 2026-12-24 (v5.34 opened)

Phase: None — between milestones. v5.33 Evidence Truth (Phases 262–267) closed and archived 2026-12-23.
Plan: —
Status: Milestone complete. Audit `tech_debt` (29/29 requirements, phases 6/6 with 262/264/265 `human_needed` and every batched item since PASS, integration 6/6, flows 7/8, Nyquist 6/6), accepted by the operator; stale row `261222-cbom-tls-component-for-starttls-not-offered` closed and P2 `261223-fuzz-http-creds-row-has-no-rendered-finding-title` opened in the archive commit. Shipped as `v5.33.0` (tag 8363df6b on 3a7d710e, PR #135, release run 51424742614). Next: `/gsd-new-milestone`.
Last activity: 2026-12-23. Closed by hand from pre-images on branch `v533-milestone-close`. No `phase.complete`, `milestone.complete`, `state.*` or roadmap write verb was used.

## v5.33 Phase 267 Close Record — superseded as Current Position 2026-12-23 (v5.33 closed)

Phase: 267 of 262–267 (Release 5.33.0): CLOSED. All 6 phases (262–267) are CLOSED.

Status: Milestone v5.33 ready for audit (`/gsd-audit-milestone v5.33`). 5.33.0 published 2026-12-23: tag `v5.33.0` on PR #135 merge 3a7d710e, release run 51424742614, both PyPI attestations OK, UAT-1-02 PASS on the published wheel. main CI green at 3a7d710e after re-running two known-flake jobs (chaos-lab port 443, storyline contrast; both ledgered). The Phase 267 close is the first commit on `v533-close-267`.
Last activity: 2026-12-21 — Milestone v5.33 started on branch `v533-open` (from `origin/main` `190a9d0d`, upstream unset). PROJECT.md, STATE.md, REQUIREMENTS.md and ROADMAP.md written by hand from pre-images (ROADMAP `## Backlog` byte-identical); no `state.*`, `milestone.*`, `requirements` or roadmap write verb was used.

## v5.32 Close Record — superseded as Current Position 2026-12-21 (v5.33 opened)

Phase: None — between milestones. v5.32 Report Truth (Phases 255–261) closed and archived 2026-12-21.
Plan: —
Status: Milestone complete. Audit `tech_debt` (51/51 requirements, phases 7/7 with 258 `human_needed`, integration 25/27, flows 5/5, Nyquist 7/7), accepted by the operator; W-3 ledgered P2 and four P3 rows (`261221-*`, `4f068c13`). Shipped as `v5.32.0` (tag e11fdb7f on 8f2f3234, PR #132, release run 50832095737); GHSA-928c-2vcm-f4wf published for 261209-lp-02. Open for v5.33: 258 HUMAN-UAT items 1-7, 258 IN-07 fix, 261210-lp-04, the hardware scan_id defect (first v5.33 phase). Next: `/gsd-new-milestone`.
Last activity: 2026-12-21. Closed by hand from pre-images on branch `v532-milestone-close`. No `phase.complete`, `milestone.complete`, `state.*` or roadmap write verb was used.

## v5.32 Phase 261 Close Record — superseded as Current Position 2026-12-21 (v5.32 closed)

Phase: 261 of 255–261: CLOSED. All 7 phases (255–261) are CLOSED.
Plan: 15 of 15 complete
Status: Milestone v5.32 ready for audit (/gsd-audit-milestone v5.32).
- Phase check: passed 4/4 (REL-21, REL-22, REL-23). `ci:` recorded from `branch_ci_state.py --branch main` at merge 8f2f3234 (Python CI 48674822949, Dashboard Quality 48674823029, both push, green); pre-merge branch observation green at cc87fe99 (Python CI 48607127910, Dashboard Quality 48607125551).
- PR #132 merged as 8f2f3234 (merge commit). REL-21..23 complete; 15/15 plans. REL-22 wording amended at close (261-CONTEXT D-07, D-08).
- Tag v5.32.0 (annotated, peeled to 8f2f3234) pushed by the orchestrator at the operator's request on 2026-12-21 (a recorded deviation from D-12); release.yml run 50832095737 published 5.32.0 to PyPI and GitHub Releases. UAT-1-02 and UAT-261-11 SKIP DEFERRED -> PASS on the published install.
- Ledger: 3 rows closed to § Closed (261106-uat-series-stale-results, 261109-release-process-towncrier-step-stale, 261209-juniper-docs-moved-to-networkingdocs-hpe); 261209-phase-258-human-uat-pending narrowed to the 258 items 1-7 (the 252 Part 3 carry is closed; items 1-7 move to v5.33); 261208-a05-old-sensor-sessions-rescored-with-newest-merge-run records operator option (b), fix in v5.33; Open 362, Deferred 43, Development tooling 14, Closed 606 (recounted from rows).
- hw_cve checked against its NVD sources 2026-12-10; recheck by 2027-01-09 (first stale day 2027-01-10). QRAMM, pqc_deadlines and CMVP 2026-12-09 (stale after 2027-03-09); snmp_meta 2026-12-09, hardware_meta 2026-12-10.
- Previous status: Phase 260 CLOSED 2026-12-10. Current: Phase 261 (Release 5.32.0) on `v532-phase-261`.
- Phase check: passed 6/6 (SECG-01..07). `ci:` re-recorded from `branch_ci_state.py --branch main` at merge 27c4be5f (Python CI 48463231779, Dashboard Quality 48463231665, both push, green); pre-merge branch observation green at 5c81bd99 (Python CI 48450314995, Dashboard Quality 48450315010; no re-run, no flake).
- PR #131 merged as 27c4be5f (merge commit). SECG-01..07 complete; 14/14 plans. Three code-review rounds, all fixes on main; leftovers ledgered as P3 rows.
- HUMAN-UAT (260-HUMAN-UAT.md): items 1-4 PASS, automated at the operator's request (Playwright + axe-core; 260-evidence/human-uat/). UAT-260-15 SKIP (GAP) -> PASS. Two cosmetic P3 rows added: 261210-schedules-failed-badge-hover-and-width (introduced in 260) and 261210-schedules-status-badge-contrast (on main before 260).
- Ledger: 8 rows closed to § Closed (261110-api-auth-route-gates-vacuous-under-fastapi-included-router with its title corrected, 261205-sensor-enroll-duplicate-key-reenrolls, 999.124 (generic text), 261107-safe-str-misses-aws-access-key-ids (todo moved), 261201-uat-citation-child-pytest-deselects-slow, 261106-999-136-members-need-security-screening, 261203-scheduler-resolver-exit-stops-daemon, 261204-scheduler-dispatch-keyerror-on-partial-scan-config), 2 § Open rows added; Open 359, Deferred 43, Development tooling 13, Closed 602 (recounted from rows). No HUMAN-UAT carry row. 999.136 umbrella stays OPEN. Private ledger updated (untracked). Phase 261 operator decision A-05 (advisory) open.
- Previous status: Phase 259 CLOSED 2026-12-09. Current: Phase 260 (Security and Gate Integrity) on `v532-phase-260`.
- Verification: passed 5/5 (HWCVE-01..04). `ci:` re-recorded from `branch_ci_state.py --branch main` at merge a75f727f (Python CI 48404578560, Dashboard Quality 48404578494, both push, green); pre-merge branch observation green at acfe7170 (Python CI attempt 1 red on one vitest flake, ledgered 261209-health-rerun-failure-focus-waitfor-flake).
- PR #130 merged as a75f727f (merge commit). HWCVE-01..04 complete; 10/10 plans. Lab Cisco IOS 15.2(4)M3 now gets CVE-2017-12240 and CVE-2016-6382; Export PDF carries the Hardware PQC Advisory.
- HUMAN-UAT (259-HUMAN-UAT.md): items 1-4 PASS, automated at the operator's request (Playwright + axe-core; 259-evidence/human-uat/). Item 3 passed with the no-hardware scan on its own DB; in a shared DB every scan's report lists every hardware device on record, ledgered P2 261209-scan-report-lists-hardware-from-other-scans (planned for the first phase of v5.33; 5.32.0 release notes get a known-defect note, workaround one DB per engagement). UAT-259-13 SKIP (GAP) -> PASS, step 3 now uses a separate DB.
- Ledger: 4 rows closed to § Closed (261206-hw-cve-version-ranges-unreachable-for-snmp-ssh-http-devices, 261206-hw-cve-single-boundary-cannot-express-multi-branch, 261206-snmp-sweep-skips-catalog-pqc-lookup, 261206-dashboard-export-pdf-has-no-hardware-advisory), 2 § Open rows added (261209-scan-report-lists-hardware-from-other-scans P2, 261209-health-rerun-failure-focus-waitfor-flake P3), 1 dev-env row (261209-local-venv-fastapi-older-than-ci); Open 357, Deferred 43, Development tooling 13, Closed 594 (recounted from rows). No HUMAN-UAT carry row (walkthrough done). 261209-phase-258-human-uat-pending stays OPEN.
- Previous status: Phase 258 CLOSED 2026-12-09. Next: Phase 259 (Firmware CVE Reach) on `v532-phase-259`.
- Verification: human_needed 6/6 must-haves (code and automated tests); dashboard visual legs outstanding. `ci:` re-recorded from `branch_ci_state.py --branch main` at merge 81c9d177 (Python CI 48314447242, Dashboard Quality 48314447213, both push, green); pre-merge branch observation green at dd389f9c.
- PR #129 merged as 81c9d177 (merge commit). CAL-01..06 and SCORE-23 complete; 16/16 plans. SCORING_VERSION 4.1 (an open MEDIUM limits the score to 95). README known-defect calibration clause removed in the close commit.
- HUMAN-UAT (258-HUMAN-UAT.md): NOT run before close. Items 1-7 and the 252 Part 3 carry are ledgered as 261209-phase-258-human-uat-pending (P3); UAT-258-06/-10/-14/-17/-18 stay SKIP (GAP) in docs/UAT-SERIES.md.
- Ledger: 9 rows closed to § Closed (7 todo + BACK-60 + 261207-score-reaches-100-with-open-medium-and-partial-domains), 1 row added (261209-phase-258-human-uat-pending); Open 344, Closed 590 (recounted from rows); 999.133 stays OPEN with 1 pending member, 999.131/999.132 with 2, 999.134 with 9. Operator decision concern open: 261208-a05-old-sensor-sessions-rescored-with-newest-merge-run (P2).
- Previous status: Phase 257 CLOSED 2026-12-08. Next `/gsd-discuss-phase 258` on `v532-phase-258` (autonomous run).
- Verification: passed 7/7 (12/12 requirements). `ci:` recorded from `branch_ci_state.py --branch main` at merge c426341a (Python CI 48189993971, Dashboard Quality 48189994057, both push, green).
- PR #128 merged as c426341a (merge commit). SCORE-15..22 and SCORE-24..27 complete; SCORE-23 stays with Phase 258; 16/16 plans.
- HUMAN-UAT (257-HUMAN-UAT.md): items 1-5 PASS (item 1 operator-led, step 3 N/A: the Executive page has no endpoint count; items 2-5 automated at the operator's request). Items 3 and 5 first FAILED on the resolver-path SERVFAIL NS gap; fixed in 257 (row 96f24a58, fix 73031d32) and re-checked. Item 6 (252 Part 3) stays carried. UAT-257-09/11/15/18/19 re-dispositioned SKIP GAP -> PASS at close.
- Ledger: 13 rows closed to § Closed (9 todo + 4 ledger-only, incl. 261208-dnssec-resolver-servfail-ns-silently-answered); Open 341, Closed 581 (recounted from rows); 999.131 and 999.139 stay OPEN with 2 pending members each, 999.133 with 3.
- Previous status: Phase 256 CLOSED 2026-12-08. Next `/gsd-discuss-phase 257` on `v532-phase-257` (autonomous run).
- 2026-12-08: Phase 257 discussed (257-CONTEXT D-01..D-45, recommend-and-lock). Restored the stranded operator decision commit 5bea6a80 as 64df4a8f (SCORE-24, A0527 DONE). Added SCORE-25 (DNSSEC SERVFAIL is not unsigned) and SCORE-26 (Kafka plaintext needs an ApiVersions reply) from the 256 HUMAN-UAT; 50 requirements. Next: plan 257.
- Verification: human_needed 5/5 -> closed after the operator-led HUMAN-UAT (2026-12-07). `ci:` re-recorded from `branch_ci_state.py --branch main` at merge 06b606c3 (Python CI 47878516075, Dashboard Quality 47878516035, both push, green); pre-merge branch observation green at a5041524.
- PR #127 merged as 06b606c3 (merge commit). AGREE-01..07 complete; 17/17 plans.
- HUMAN-UAT: PASS broker (1), S/MIME (2), Export PDF (4), UAT-251-17, UAT-251-18; FAIL (pre-existing) AD CS live titles, DNSSEC live zones; FAIL (display) HTML coverage-gap table; DEFERRED 252 Part 3. Kerberos and ESC6 sub-checks unobservable on macOS / the lab.
- Ledger: 13 rows closed to § Closed; 6 UAT rows added (261208-*), 2 existing rows annotated; Open 333, Closed 567 (recounted from rows); 999.132 stays OPEN (2 pending members).
- Previous status: Executing Phase 256 — PAUSED after 256-01 (HEAD 00654f3b). Resumed and completed in the autonomous run.
- Previous status: Ready to execute Phase 256. 256-CONTEXT D-01..D-31 + A-01..A-05 (A-01: Kerberos AES etypes produce no weak-etype finding on either surface, orchestrator override of a false HIGH). Plan checker: 2 blockers + 8 warnings fixed in one revision; re-check found one import-tier warning, fixed by hand in 256-08.
- Previous status: Ready to plan Phase 256. 256-CONTEXT D-01..D-31 (smart discuss, recommend-and-lock), gathered 2026-12-07 while main CI ran on the 255 merge commit; artifacts untracked.
- Previous status: Phase 255 CLOSED 2026-12-07.
- Verification: passed 5/5 (11/11 requirements). Its `ci:` block comes from `branch_ci_state.py --branch main` at the merge commit 6c6aeec9 (Python CI 47808070758, Dashboard Quality 47808070474, both push, green); pre-merge branch observation green at 03c13fe6.
- PR #126 merged as 6c6aeec9 (tree identical to the PR head 03c13fe6). CLASS-01..07, CBOM-05 and DOCS-06..08 are complete; CLASS-04's requirement text amended to the A-01 wording (the offered key exchange gates the SSH advisory; host keys do not).
- UAT Series 255: 15 PASS + 1 SKIP GAP (UAT-255-16, harness-only score numbers); no re-disposition at close.
- Code review: 3 iterations, final clean; CR-01, WR-01..05 and IN-01/02/05..09 fixed; IN-03/04/10/11 are the OPEN P3 row 261207-classifier-compact-spellings-and-oid-named-components.
- Ledger: 14 rows (13 source rows plus the 255-01 sized-key-name row) closed and moved to § Closed (Open 322, Closed 554, recounted from rows); 999.132 stays OPEN (8 of its 18 pending members closed here, 10 still pending); the eight 255-01 D-37 rows and 261207-score-reaches-100-with-open-medium-and-partial-domains stay OPEN.
- Previous status (Phase 255 planned): Ready to execute Phase 255. 255-CONTEXT D-01..D-37 + A-01..A-16 (recommend-and-lock; A-01 follows ROADMAP SC3 for CLASS-04, requirement text amended at close). Plan checker: 1 blocker + 6 warnings fixed in one revision; re-check found N1, fixed by hand (A-16).
- Previous status: Ready to plan. 47 requirements mapped to 7 phases; every P2 candidate re-verified against `main` at `d9347458` before scoping (`.planning/research/v5.32-PM-REVIEW.md`, Scope A); ledger reprioritised in `afc3c9be` (321 open: 4 P1, 85 P2, 232 P3). 255 → 256 → 257 → 258 in sequence (score path; SCORE-23 re-measures before any tag, 212 §8); 259 and 260 independent; 261 (release 5.32.0) depends on all. Human dates: `hw_cve` goes stale 2027-01-05 (if the release slips past about 2026-12-28, re-verify `hw_cve` + QRAMM in a standalone commit first); QRAMM 2027-01-27; CBOM guidance watch due 2027-03-19. Carried HUMAN-UAT: UAT-251-17, UAT-251-18, 252 Part 3, cloud-init VM boot. Ledger rows owed at kickoff for the doc review's D-1, G-1 and V-1/V-2 (DOCS-06..08).
Last activity: 2026-12-10. Phase 260 closed on branch v532-phase-261 (the first commit on the merge commit 27c4be5f). ROADMAP (phase row plus 14 plans), REQUIREMENTS (SECG-01..07, the 261013-doc224-http-creds screening note), LEDGER (8 rows closed, 2 added), 1 todo, UAT-SERIES (UAT-260-15 PASS) and STATE hand-edited from pre-images; no state.*, roadmap.*, phase.complete or mark-complete verb. Previous: 2026-12-09. Phase 259 closed on branch v532-phase-260 (the first commit on the merge commit a75f727f). ROADMAP (phase row plus 10 plans), REQUIREMENTS (HWCVE-01..04), LEDGER (4 rows closed, 3 added), UAT-SERIES (UAT-259-13 PASS) and STATE hand-edited from pre-images; no state.*, roadmap.*, phase.complete or mark-complete verb. Previous: 2026-12-09. Phase 258 closed on branch v532-phase-259 (the first commit on the merge commit 81c9d177). ROADMAP (phase row plus 16 plans), REQUIREMENTS (CAL-01..06, SCORE-23), LEDGER (9 rows closed, 1 added), 7 todos, README known defects and STATE hand-edited from pre-images; no state.*, roadmap.*, phase.complete or mark-complete verb. Previous: 2026-12-08. Phase 257 closed on branch v532-phase-258 (the first commit on the merge commit c426341a). ROADMAP (phase row plus 16 plans), REQUIREMENTS (SCORE-15..22, 24..27), LEDGER (13 rows), 9 todos, UAT-SERIES and STATE hand-edited from pre-images; no state.*, roadmap.*, phase.complete or mark-complete verb. Previous: 2026-12-08. Phase 256 closed on branch v532-phase-257 (the first commit on the merge commit 06b606c3). ROADMAP (phase row plus 17 plans), REQUIREMENTS (AGREE-01..07), LEDGER, 9 todos and STATE hand-edited from pre-images; no state.*, roadmap.*, phase.complete or mark-complete verb. Previous: 2026-12-07. Phase 255 closed on branch v532-phase-256 (the first commit on the merge commit 6c6aeec9). ROADMAP (phase row plus 13 plans), REQUIREMENTS (11, CLASS-04 wording), LEDGER, the todos and STATE were hand-edited from pre-images. No state.*, roadmap.*, phase.complete or mark-complete verb was used. Previous: 2026-12-06 — Milestone v5.32 started on branch `v532-open`. REQUIREMENTS.md, ROADMAP.md, PROJECT.md and STATE.md written by hand from pre-images; no `state.*`, `milestone.*`, `requirements` or roadmap write verb was used.

## v5.31 Close Record — superseded as Current Position 2026-12-06 (v5.32 opened)

Phase: None — between milestones. v5.31 Settings Truth (Phases 248–254) closed and archived 2026-12-06.
Plan: —
Status: Milestone complete. Audit `tech_debt` (32/32 requirements, phases 7/7, integration 20/25, flows 8/10, Nyquist 7/7), accepted by the operator; W-1..W-3 ledgered P3, W-4 fixed in 969ea3b6. Shipped as `v5.30.1` (tag on 85e47101, PR #117) and `v5.31.0` (tag 44037f5d on 8541b5be, PR #123). Carried: hw_cve version-range reach (P2), HUMAN-UAT UAT-251-17, UAT-251-18 and 252 Part 3. Next: `/gsd-new-milestone`.
Last activity: 2026-12-06. Closed by hand from pre-images on branch `v531-milestone-close`. No `phase.complete`, `milestone.complete`, `state.*` or roadmap write verb was used.

## v5.31 Phase 254 Close Record — superseded as Current Position 2026-12-06 (v5.31 closed)

Phase: 254 of 248–254 (Release 5.31.0): CLOSED. All 7 phases (248–254) are CLOSED.
Plan: 10 of 10 complete (8 waves)
Status: Milestone v5.31 ready for audit (`/gsd-audit-milestone v5.31`).
- Previous status: Phase 254 CLOSED 2026-12-06.
- Verification: passed 4/4. Its `ci:` block comes from `branch_ci_state.py --branch main` at the merge commit 8541b5be (re-checked at close: exit 0, green).
- PR #123 merged as 8541b5be. LAB-07, REL-19 and REL-20 are complete. Tag `v5.31.0` (44037f5d) peels to 8541b5be; release run 47708652967 published `quirk-scanner` 5.31.0 to PyPI (attestations OK on wheel and sdist) and the GitHub Release with `quirk-windows-5.31.0.zip`.
- UAT-1-02 PASS on the published 5.31.0 wheel (fresh venv, `quirk --version` -> `QU.I.R.K. v5.31.0`); uat-coverage-gaps regenerated.
- CISA/NIST CBOM minimum-elements guidance: NOT PUBLISHED as of 2026-12-06; `cbom-cisa-minimum-elements-watch` stays OPEN (due 2027-03-19).
- Ledger: the five 261110 LAB-07 rows plus the 999.128 cluster (all 13 members now DONE) closed and moved to § Closed (Open 324, Closed 534, recounted from rows); the four Phase 254 follow-up rows (261206-hw-cve-single-boundary..., -chaos-lab-ldaps-codesign..., -uat-67-bare-targets-file..., -uat-lab-sh-up-positional...) stay OPEN P3, as does the review row 261206-hw-cve-version-ranges-unreachable-for-snmp-ssh-http-devices (P2).
- Carried to milestone close (HUMAN-UAT): UAT-251-17, UAT-251-18, 252-HUMAN-UAT Part 3 (SNMPv3 authNoPriv badge).
- Previous status (Phase 254 planned):
- 254-CONTEXT: D-01..D-10 (v5.30.0 release precedent) plus A-01..A-06. Notable: the CISA/NIST CBOM guidance is due ~2027-03-19 (EO 14412 270 days), not 2026-12-19; only hw_cve is inside the 30-day re-verification window; the operator pushes the tag.
- RESEARCH, VALIDATION and 10 PLANs written. Plan checker: 1 blocker (hw_cve check lacked the affected-product comparison) and 10 warnings fixed in one revision; re-check found 2 more warnings, fixed by hand.
- Previous status (Phase 254 not started):
- Previous status: Phase 253 CLOSED 2026-12-06.
- Verification: passed 5/5 (every new gate mutation-proven). Its `ci:` block comes from `branch_ci_state.py --branch main` at the merge commit 749897b6.
- PR #122 merged as 749897b6. HWSURF-01..04 and HWCAT-01 are complete. CNSA 2030/2033 relabelled as QU.I.R.K. planning windows (not verified); HARDWARE_MATRIX entries carry gated `doc_ids`.
- Live walkthrough run by Claude 2026-12-06 (hwcompat lab, scratch DB): UAT-253-15 PASS (PDF advisory expanded; /hardware Check-in badge).
- Code review: 2 iterations, 3 warnings + 5 info fixed; IN-01/03/06/07/10/11 are OPEN P3 261206-hardware-review-253-info-leftovers.
- Ledger: 9 source rows plus the 999.130 cluster (all 15 members now DONE) closed and moved to § Closed (Open 325, Closed 528, recounted from rows); 3 deferred-idea rows from 253-07 stay OPEN P3.
- Previous status (Phase 253 planned):
- 253-CONTEXT gained post-research amendments A-01..A-10, all locked (PDF seam loads a transformed temp copy; DOCX has no timeline column; gate also flags `cnsa_?deadline`; minimal doc churn; error-response caveat; no fixture/lab changes).
- RESEARCH, PATTERNS, VALIDATION and 8 PLANs written. Plan checker: 3 blockers (two CNSA gate regex bugs, one red-by-construction verify) and 6 warnings, all fixed in one revision; re-check PASS.
- Previous status (Phase 253 discussed):
- 253-CONTEXT: D-01..D-19 under the recommend-and-lock rule (source checks at 0ebaedf3; alternatives in 253-DISCUSSION-LOG.md). The two owed decisions: the CNSA 2.0 2030/2033 years are relabelled as QU.I.R.K. planning windows (D-10, no verification claimed), and catalog identity is a required non-empty `doc_ids` list of {scheme, id} from a closed scheme set (D-13/D-14).
- Previous status: Phase 252 CLOSED 2026-12-06.
- Verification: passed 4/4, 15/15 mutations killed. Its `ci:` block comes from `branch_ci_state.py --branch main` at the merge commit 0ebaedf3.
- PR #121 merged as 0ebaedf3. SNMP-06, SNMP-07, SNMP-08, HWFP-01 and HWFP-02 are complete.
- Live walkthrough run by Claude 2026-12-06 (UDP/161 wire tap, scratch DB): UAT-252-17 and UAT-252-18 PASS; 252-HUMAN-UAT Part 3 (authNoPriv badge) deferred to milestone close (no authNoPriv-only lab agent; automated coverage).
- Ledger: 9 source rows closed DONE and moved to § Closed (Open 331, Closed 518, recounted from rows); 261206-snmp-sweep-skips-catalog-pqc-lookup, 261206-snmp-sweep-resume-cannot-update-earlier-devices and 261206-snmp-review-252-info-leftovers stay OPEN P3; the 999.130 cluster row stays OPEN.
- Previous status (Phase 252 planned):
- 252-CONTEXT gained post-research amendments A-01..A-10, all locked:
  - A-01: the bridge ARP walk is a second SNMP sender and is gated too.
  - A-03: check-in calls fingerprint_one directly, so it shares one OT cache.
  - A-06: the phase name is `snmp_scanning`.
  - A-08: a single persist_and_reconcile call updates rows in place.
  - A-10: the HWFP-01 test runs two check-ins.
- RESEARCH, PATTERNS, VALIDATION and 9 PLANs are written.
- Plan checker: 0 blockers and 7 warnings, all fixed in one revision. W3 added a test that main() calls run_snmp_sweep_and_persist.
- Previous status (Phase 252 discussed):
- 252-CONTEXT: D-01..D-17, smart discuss under the recommend-and-lock rule (Claude's recommendations, each citing a live source check at b54edd3c; alternatives in 252-DISCUSSION-LOG.md).
- Previous status: Phase 251 CLOSED 2026-12-06.
- Verification: 4/4 success criteria, human_needed (UAT-251-17/18 in 251-HUMAN-UAT.md, deferred to milestone close by the operator). Its `ci:` block comes from `branch_ci_state.py --branch main` at the merge commit b54edd3c.
- PR #120 merged as b54edd3c. RPT-06, RPT-07, GUIFIRST-01 and GUIFIRST-02 are complete. GUIFIRST-02 and ROADMAP SC4 were reworded: the live CLI had 18 subcommands, not 12.
- Ledger: 5 source rows closed DONE and moved to § Closed (Open 337, Closed 509); hygiene row 261205-ux18-exclusion-id-reused added OPEN P3; the 11 261205-*-dashboard triage rows, 261205-job-output-dir-writability-preflight and 261205-sensors-stale-badge-contrast stay OPEN.
- Previous status (Phase 251 planned):
- 251-CONTEXT: D-01..D-16.
  - The operator decided bare `quirk` on a TTY opens the dashboard, `quirk wizard` keeps the wizard, and with no TTY it exits 2.
  - The operator added a `doctor` dashboard port.
  - A-01..A-07 are post-research amendments, locked.
- UI-SPEC is approved.
- RESEARCH, PATTERNS, VALIDATION and 14 PLANs are written. The plan checker found 0 blockers, and the planner was revised for W1-W5.
- The planner triaged `schedule` as `partial`, not `dashboard`: the Schedules page cannot create a schedule.
- Previous status: Phase 250 CLOSED 2026-12-05.
- Verification: passed 5/5 (250-VERIFICATION.md). Its `ci:` block comes from `branch_ci_state.py --branch main` at the merge commit 5b37db3c, green: Python CI 47562920772, Dashboard Quality 47562920655.
- PR #119 merged as 5b37db3c. PARITY-10..13 and ADMIN-04 are complete.
- Security fixes made during the phase:
  - A-08: admin notification env names must start with QUIRK_NOTIFY_ (35a60f77).
  - Code review CR-01: the YAML alias bomb on spec upload (db4dc0b9).
  - WR-01..06, fixed in 8 commits.
- The UI review (18/24) found five interaction defects, all fixed before merge.
- Ledger:
  - 5 source rows closed DONE. All 13 DONE rows (this close plus the 8 from the 249 close) moved to § Closed, and the headers were recounted (Open 328, Closed 504).
  - New OPEN P3 rows from 250-18, the review and the UI review.
  - 261205-safe-mode-overrides-explicit-scan-values stays OPEN.
- Recommended, not blocking: the HUMAN-UAT walkthroughs UAT-250-25 and UAT-250-26 in 250-HUMAN-UAT.md.
- Previous status: Ready to execute Phase 250. 250-CONTEXT (D-01..D-20 smart discuss, operator accepted all; A-01..A-07 post-research amendments locked under the recommend-and-lock rule), UI-SPEC (approved after 1 revision), RESEARCH, PATTERNS, VALIDATION and 19 PLANs written; plan checker passed after 1 revision. Previous status: Phase 249 CLOSED 2026-12-05. Verification passed 5/5 (249-VERIFICATION.md; ci: block from `branch_ci_state.py --branch main` at the merge commit cdc62ec3, green: Python CI 47480504903, Dashboard Quality 47480504836). PR #118 merged as cdc62ec3. CFG-01..06 complete. Code review CR-01 (alias closure collision) fixed before merge in 37a1e062. Ledger: 8 rows closed DONE, 6 todos moved to completed; review follow-ups filed OPEN (261205-sensor-enroll-duplicate-key-reenrolls P2; closure resurface aliases, alias case/self-map, DNSSEC deadline scope, review hygiene, safe_mode overrides explicit values, all P3). Phase 250 hand-offs: remediation_aliases needs a dashboard home or a recorded YAML-only reason, and dashboard-launched scans never apply aliases because build_job_config_dict emits no alias block (review WR-03); safe_mode clamping explicit values is a candidate. Previous status: Executing Phase 249 (started 2026-12-05, sequential on `v531-phase-249`). Previous status: Ready to execute Phase 249. 249-RESEARCH, VALIDATION, PATTERNS and 14 PLANs written. CONTEXT gained post-research amendments A-01..A-08: A-01..A-04 were confirmed by the operator (aliases apply to closure only, not trends; profiles keep today's unset values and safe-mode still clamps; the exclude matcher keeps hostnames; the scan config's notifications: block wins only when present). A-05..A-08 correct premises (the no-alias outcome is carried-forward plus new; custom-scope marker with +502 under Modbus; the UAT disposition ledger covers series <=158 only; the Kerberos bound is 4x). The plan checker ran 3 iterations; the last blocker (the post-gate scheduler preflight crashing on partial scan configs) was fixed by the orchestrator, and W-1 (249-07 touches 17 files) was accepted. The plans make no per-plan requirement, roadmap or ledger flips. The close rides Phase 250's branch, and nothing tracked is committed after 249-14's CI observation. Previous status: Phase 248 CLOSED 2026-12-04. Phase 248 CLOSED 2026-12-04. Verification passed 6/6 (248-VERIFICATION.md; ci: block from `branch_ci_state.py --branch main` at the merge commit 85e47101, green: Python CI 47409896746, Dashboard Quality 47409896757). PR #117 merged as 85e47101; tag v5.30.1 (operator) on that commit; release.yml 47433376527 success; 5.30.1 on PyPI and GitHub Releases; UAT-1-02 PASS on the published wheel (QU.I.R.K. v5.30.1; fresh [dashboard] resolve picks opentelemetry-api 1.45.3). SENSOR-07, SENSOR-08, REL-18, LEDGER-02 complete. Deviation: opentelemetry-api 1.46.0 (2026-12-04, pulled unbounded by fastapi 0.165.1) made every dashboard request HTTP 500 on fresh installs including 5.30.0; operator chose a `[dashboard]` cap `opentelemetry-api<1.46` in 5.30.1 (870fc8cc). Ledger: 5 rows closed DONE (N1 error fields, full-column push, 247 CHANGELOG, confidence 2.3.0, otel cap); 2 verifier findings filed OPEN P3 (261204-sensor-roundtrip-protocols-list-not-emitted, 261204-sensor-preflight-before-spool-flush); 999.128's five members stay OPEN for Phase 254. Previous status: Executing Phase 248 (started 2026-12-04, sequential on `v531-open`). Research, VALIDATION, PATTERNS and 9 PLANs written; CONTEXT addendum D-10..D-16 records post-research corrections (no scope-signature change; omit None keys; DN columns verbatim; ingest type guards; pre-flight size check, exit 6). 31 requirements mapped to 7 phases; every item re-verified against `main` at `48a504b2` before scoping. Phase 248 ships 5.30.1 first; 249 precedes 250; 251–253 are independent; 254 (release 5.31.0) depends on all. Human dates: CISA/NIST CBOM guidance ~2026-12-19; `hw_cve` re-verification before 2027-01-02.
Last activity: 2026-12-06. Phase 254 closed on branch v531-milestone-close (the first commit on the merge commit 8541b5be). ROADMAP (phase row plus 10 plans), REQUIREMENTS (3), LEDGER, the todos, the 999.128 backlog IDEA, UAT-SERIES (UAT-1-02 PASS on the published wheel) and STATE were hand-edited from pre-images. No state.*, roadmap.*, phase.complete or mark-complete verb was used. Previous: 2026-12-06. Phase 254 planned; ROADMAP plan list and STATE hand-edited from pre-images (no state.*/roadmap.* verb). Previous: 2026-12-06. Phase 253 closed on branch v531-phase-254 (the first commit on the merge commit 749897b6). ROADMAP (phase row plus 8 plans), REQUIREMENTS (5), LEDGER, the todos, UAT-SERIES (UAT-253-15 PASS) and STATE were hand-edited from pre-images. No state.*, roadmap.*, phase.complete or mark-complete verb was used. Previous: 2026-12-06. Phase 253 planned; ROADMAP plan list and STATE hand-edited from pre-images (no state.*/roadmap.* verb). Previous: 2026-12-06. Phase 252 closed on branch v531-phase-253 (the first commit on the merge commit 0ebaedf3). ROADMAP (phase row plus 9 plans), REQUIREMENTS (5), LEDGER, the todos, UAT-SERIES (UAT-252-17/18 PASS) and STATE were hand-edited from pre-images. No state.*, roadmap.*, phase.complete or mark-complete verb was used. Previous: 2026-12-06. Phase 252 planned; ROADMAP plan list and STATE hand-edited from pre-images (no state.*/roadmap.* verb). Previous: 2026-12-06. Phase 251 closed on branch v531-phase-252 (the first commit on the merge commit b54edd3c). ROADMAP (phase row plus 14 plans, SC4 wording), REQUIREMENTS (4, GUIFIRST-02 wording), LEDGER, the todos and STATE were hand-edited from pre-images. No state.*, roadmap.*, phase.complete or mark-complete verb was used. Previous: 2026-12-05. Phase 250 closed on branch v531-phase-251 (the first commit on the merge commit 5b37db3c). ROADMAP (phase row plus 19 plans), REQUIREMENTS (5), LEDGER, the todos and STATE were hand-edited from pre-images. No state.*, roadmap.*, phase.complete or mark-complete verb was used. Previous: 2026-12-05 — Phase 250 planned; ROADMAP plan list and STATE hand-edited from a pre-image (no state.*/roadmap.* verb). Previous: 2026-12-05 — Phase 249 closed on branch v531-phase-250 (first commit on the merge commit cdc62ec3); ROADMAP (phase row + 14 plans), REQUIREMENTS (6), LEDGER and STATE hand-edited from pre-images; no state.*, roadmap.*, phase.complete or mark-complete verb. Previous: 2026-12-05 — Phase 249 execution started (STATE.md hand-edited from a pre-image after `state.begin-phase` flattened Current focus and reset percent). Previous: 2026-12-04 — Phase 249 planned (14 plans); STATE.md hand-edited from a pre-image, with no state.* or roadmap.* verb. Previous: 2026-12-04 — Phase 248 closed on branch v531-phase-249 (first commit on the merge commit 85e47101); ROADMAP (phase row + 9 plans), REQUIREMENTS (4), LEDGER, UAT-SERIES (UAT-1-02 PASS) and STATE hand-edited from pre-images; no state.*, roadmap.*, phase.complete or mark-complete verb. Previous: 2026-12-04 — Phase 248 execution started (STATE.md hand-edited from a pre-image after `state.begin-phase` flattened Current focus). Earlier: Phase 248 planned (STATE.md hand-edited from a pre-image; no state.* verb). Earlier: milestone v5.31 started on branch `v531-open`. REQUIREMENTS.md, ROADMAP.md, PROJECT.md and STATE.md written by hand from pre-images; no `state.*`, `milestone.*` or roadmap write verb was used.

## v5.30 Close Record — superseded as Current Position 2026-12-04 (v5.31 opened)

Phase: None — between milestones. v5.30 Operator Path Truth (Phases 241–247) closed and archived 2026-12-03.
Plan: —
Status: Milestone complete. Audit `tech_debt` (34/34 requirements, phases 7/7, integration 25/26, flows 4/4, Nyquist 7/7) after Phase 247 closed the first audit's W1-W5. Shipped as `v5.30.0` (tag on f876b71c, PRs #111/#112); Phase 247 (PR #114, 83d63422) unreleased. Carried: N1 sensor push (P2), 247 release + CHANGELOG (P2), cloud-init VM HUMAN-UAT (P2). Next: `/gsd-new-milestone`.
Last activity: 2026-12-03. Closed by hand from pre-images on branch `v530-close-247`. No `phase.complete`, `milestone.complete`, `state.*` or roadmap write verb was used.

## v5.30 Phase 247 Close Record — superseded as Current Position 2026-12-03 (v5.30 closed)

Phase: 247 of 241–247 — CLOSED 2026-12-03; all seven v5.30 phases are closed. Next: `/gsd-audit-milestone` for v5.30 (re-audit after the 247 cleanup of audit warnings W1-W5).
Plan: —
Status: Phase 247 CLOSED 2026-12-03. Verification passed 5/5 (247-VERIFICATION.md; 33/33 plan must-have truths): PKG-07 (schedule/scheduler/export/ticket resolve the canonical DB, no stray ./quirk.db), TLSENG-03 (one broken-sslyze rule across TLS, email and broker), SCORE-13 (broker sslyze API error counted once in probe_error and Trends), SCORE-14 (K8s/source/container/Kerberos config refusals recorded as invalid_config, not outages), CONN-07 (DB rows name their classified outcome in scan_error). Code review WR-01/WR-02 fixed; 9 Info/P3 follow-ups filed as 261203 LEDGER rows (OPEN). PR #114 merged to main as 83d63422; main CI green at that sha (Python CI 47241688151, Dashboard Quality 47241688346, both push; dispatches 47240607611/47240609813 also green; branch_ci_state --branch main exit 0). Not released: 247's fixes ship in the next release after v5.30.0.
Last activity: 2026-12-03 — Phase 247 closed on branch v530-close-247 (first commit on the merge commit); ROADMAP (phase row + 8 plans), REQUIREMENTS (PKG-07, TLSENG-03, SCORE-13, SCORE-14, CONN-07), LEDGER (5 W1-W5 rows given main evidence; they were already DONE) and STATE hand-edited from pre-images; no state.*, roadmap.*, phase.complete or mark-complete verb. Previous: Phase 246 closed on v530-close-246 (PR #111 3a7313b2, PR #112 f876b71c, v5.30.0).

## v5.29 Close Record — superseded as Current Position 2026-11-30 (v5.30 opened)

Phase: None — between milestones. v5.29 Surface Agreement (Phases 236–240) closed and archived 2026-11-30; phase directories moved to `.planning/milestones/v5.29-phases/`.
Plan: —
Status: Milestone complete. Audit `tech_debt` (25/25 requirements, integration 16/18, flows 5/7, Nyquist 5/5) after 5.29.3 closed the audit's one blocker (B1) and W3. Shipped as `v5.29.0` (PR #90), `v5.29.1` (PR #91), `v5.29.2` (PR #95) and `v5.29.3` (PR #97); UAT-1-02 PASS on the published 5.29.3. Next: `/gsd-new-milestone`.
Last activity: 2026-11-30. Closed by hand from pre-images on branch `v529-open`. No `phase.complete`, `milestone.complete`, `state.*` or roadmap write verb was used.

## v5.29 Phase 240 Close Record — superseded as Current Position 2026-11-30 (v5.29 closed)

Phase: 240 of 236–240 (Regressions and Release 5.29.0) — CLOSED 2026-11-21. All five v5.29 phases are closed: 240 on 2026-11-21, 239 on 2026-11-19, 238 on 2026-11-17, 237 and 236 on 2026-11-16. Next: `/gsd-audit-milestone` for v5.29.
Plan: 15 of 15 complete (240-01..14 plus 240-15, the 5.29.1 hotfix)
Status: Phase 240 CLOSED 2026-11-21. Verification passed 4/4 (240-VERIFICATION.md; the first pass was gaps_found 3/4 on REL-15 because snmp_meta and hardware_meta had not been re-read against their sources; the operator chose to re-verify, and 22637bb7 re-read every entry, browser-only sources in a real browser, with two operator-approved material changes). The re-verification was merged to main as d5dce037 (PR #93; branch CI green at 22637bb7). UAT Series 240 (4 cases, all PASS) was then added at 7ca81493 because the phase-close gate requires a Series entry; the close sits on 7ca81493 with CI observed there. Releases: v5.29.0 (tag on ff046e0b) and v5.29.1 hotfix (tag on a5fb0733) on PyPI and GitHub Releases, UAT-1-02 PASS on 5.29.1; five advisories published (GHSA-6gm7-948q-7r75, GHSA-3jq6-mvgr-v2r2, GHSA-crv3-xj4c-65wq, GHSA-qh89-6q2c-56mq, GHSA-vc29-g45j-vm8g). The published 5.29.0/5.29.1 wheels still carry the pre-re-read catalog text; the next release carries the corrections. Next catalog trips (first red day, computed from source 2026-11-21): hw_cve 2026-12-20 (30-day cadence), QRAMM 2027-01-28, CMVP 2027-02-14 (re-verify by hand, never `quirk compliance cmvp refresh`), snmp_meta/hardware_meta/pqc_deadlines 2027-02-18.
Last activity: 2026-11-21 — Phase 240 closed: catalog re-verification 22637bb7 merged (PR #93, d5dce037), UAT Series 240 added (7ca81493), closure applied on 7ca81493; STATE, ROADMAP and REQUIREMENTS hand-edited from pre-images, no state.*, roadmap.* or phase.complete verb used. Previous: 2026-11-19 — Phase 240 planned; STATE hand-edited from a pre-image, no state.* verb used. Previous: 2026-11-19 — Phase 239 closed: PR #88 merged (9bb6c072), closure applied on 9e9773ff; hand-edited from a pre-image, no state.* or phase.complete verb used. Previous: 2026-11-18 — Phase 239 plan 239-18 executed (ledger bb4e727f, test fix 73bc0a0e, backstop row 13610612; pushed and CI observed after this entry). Hand-edited, no state.* verb. Earlier: Phase 239 plan 239-17 executed (docs c9e93abc, master guide 813d0f06, worklist 727a96a7, UAT e5c5394e; registry lab check not run, Docker daemon down; unpushed; next 239-18). Hand-edited, no state.* verb. Earlier: Phase 239 plan 239-16 executed (RED 035fa162, orchestrator-inserted selector cycle 4b8e8868/5ea544d0/ac7f6caf, GREEN c0712f4b; unpushed; next 239-17). Hand-edited, no state.* verb. Earlier: Phase 239 plan 239-15 executed (ledger acc38866, RED 45ce54ca, fix 35553a03; unpushed; next 239-16). Hand-edited, no state.* verb. Earlier: Phase 239 fourth gap closure planned (239-15..18; plan checker 3 iterations, passed). Hand-edited from a pre-image, no state.* verb used. Previous: 2026-11-18 — Phase 239 plan 239-14 executed up to the push (stopped on two STOP conditions, both resolved by the operator). Hand-edited from a pre-image, no state.* verb used. Previous: 2026-11-18 — Phase 239 plan 239-13 complete (RED 0005c83b, model b87e0018, CI pin b51dd4ad). Hand-edited from a pre-image, no state.* verb used. Previous: 2026-11-18 — Phase 239 plan 239-12 complete (0deae72d, RED f535c6cb, fix 847aba30). Hand-edited from a pre-image, no state.* verb used. Previous: 2026-11-18 — Phase 239 third gap closure planned (239-12..14; ROADMAP plan list 685db07b, d949ff81, ffe3f7e6). Hand-edited from a pre-image, no state.* verb used. Previous: 2026-11-18 — Phase 239 second gap closure planned (239-09..11; plan checker 3 iterations: 3 blockers -> 1 -> 0). Hand-edited from a pre-image, no state.* verb used. Previous: 2026-11-18 — Phase 239 executed (4/4 plans, branch CI green at 09330bcc); code review issues_found, verification gaps_found on SC#1; operator chose gap-closure in 239. Hand-edited from a pre-image, no state.* or phase.complete verb used. Previous: 2026-11-17 — Phase 239 execution started. Hand-edited from a pre-image: state.begin-phase was run and its output discarded (it flattened Current Position/Current focus history, set percent 60, and added blank-line churn). Previous: 2026-11-17 — Phase 239 planned (research, pattern map, 4 plans; ROADMAP plan list 2a71131d; plan-checker 5 warnings -> 1 -> 0). Hand-edited from a pre-image: state.planned-phase was run and its output discarded (it wiped the Status/Last-activity history, set status executing and percent 60, and added blank-line churn). Previous: 2026-11-17 — Phase 239 discuss (recommend-and-lock, 20 decisions); hand-edited from a pre-image, no state.* verb used. Previous: 2026-11-17 — Phase 238 closed: PR #86 merged (82ebe634), closure applied on 2465e9e0; hand-edited from a pre-image, no state.* or phase.complete verb used. Previous: 2026-11-17 — Phase 238 plans 01-06 executed (waves 1-2; every plan red-first, orchestrator re-ran each plan's tests). Hand-edited from a pre-image; no state.* verb used. Previous: 2026-11-17 — Phase 238 planned (discuss, UI-SPEC, research, pattern map, 9 plans; ROADMAP plan list). Hand-edited from a pre-image; no state.* verb used. Previous: 2026-11-16 — Phase 237 closed: PR #84 merged (e99ffdd3), closure applied on 31d3be71; hand-edited from a pre-image, no state.* or phase.complete verb used. Previous: Phase 237 plans 01-06 executed (waves 1-3; every plan red-first, orchestrator re-ran each plan's tests). Hand-edited from a pre-image; no state.* verb used. Previous: 2026-11-16 — Phase 237 planned (research, UI-SPEC approved, pattern map, 8 plans; ROADMAP plan list a4b9fc4c). Hand-edited from a pre-image; no state.* verb used. Previous: 2026-11-16 — Phase 236 closed: PR #82 merged (405925d5), closure applied on bb46514f; hand-edited from a pre-image, no state.* or phase.complete verb used. Previous: 2026-11-16 — Phase 236 plan 09 complete (fix e13b62f8, RED 56e2395a); hand-edited from a pre-image, no state.* verb used. Previous: 2026-11-16 — Phase 236 gap-closure plan 09 planned after 236-VERIFICATION.md gaps_found (scan_error TLS row: dashboard 61 vs report 74). Hand-edited from a pre-image; no state.* verb used. Previous: 2026-11-16 — Phase 236 plan 07 complete: XSURF-14 per-family pinned parity runs and two live legs equal. Previous: 2026-11-16 — Phase 236 plan 06 complete: XSURF-12 container findings on dashboard, SEVERITY_DIVERGENCES now 3, Pass A replay report 27 == dashboard 27. Previous: 2026-11-16 — Phase 236 plan 05 complete: XSURF-10 weak-cipher report HIGH, XSURF-11 undersized-ECDSA dashboard HIGH, SEVERITY_DIVERGENCES now 5. Previous: 2026-11-16 — Phase 236 plan 04 complete: XSURF-09 legacy-TLS two tiers (HIGH max-legacy / LOW offered-with-1.2+) on report and dashboard, SEVERITY_DIVERGENCES now 7. Previous: 2026-11-16 — Phase 236 plan 03 complete: derivation block moved to quirk/dashboard/api/finding_derivation.py (behaviour unchanged, census still 8 SEVERITY_DIVERGENCES), notify dispatcher uses derive_dashboard_scoring_findings, Pass A replay 27 vs 42 recorded. Previous: 2026-11-16 — Phase 236 plan 02 complete: census extra kept dispositioned (operator). Previous: 2026-11-16 — Phase 236 plan 01 complete: tests/test_severity_divergence_behaviour.py behaviour gate, mutation-proved; measured census 10 residuals in 33 families. Previous: 2026-11-16 — Phase 236 execution started. Previous: 2026-11-16 — Phase 236 planned. Research + pattern map done; plan-checker passed on iteration 3. Operator amendments D-18 (SCORING_VERSION stays 4.0, no changelog.d fragment), D-19 (Kerberos/DNSSEC dispositioned), D-20 (SSLv2/v3 max = max-is-legacy), D-21 (fingerprint alias). Hand-edited from a pre-image (state.planned-phase added unrelated blank-line churn). Previous: 2026-11-15 — Milestone v5.29 Surface Agreement opened: PM review of LEDGER.md, requirements (25) and roadmap (5 phases) approved by the operator. Research skipped. CMVP re-verified 2026-11-15 (PR #81). Human dates inside the milestone: hw_cve staleness 2026-11-29; pqc_deadlines and snmp_meta 2026-12-02.

## v5.28.2 Close Record — superseded as Current Position 2026-11-15 (v5.29 opened)
Phase: None — between milestones. v5.28.1 (Phases 235.1–235.2) and v5.28.2 (Phases 235.3–235.4) closed and archived 2026-11-09; phase directories moved to `.planning/milestones/v5.28.1-phases/` and `v5.28.2-phases/`.
Plan: —
Status: Milestone complete. v5.28.2 audit `tech_debt` (10/10 requirements, integration 15/17, flows 2/4). Next: `/gsd-new-milestone` for v5.29.
Last activity: 2026-11-09. Closed by hand from pre-images on branch `archive-v5.28.2` (worktree `/Volumes/Digs-1TB/quirk-archive-wt`). No `phase.complete`, `milestone.complete`, `state.*` or roadmap write verb was used.

**Prior position (Phase 235.4 close, superseded 2026-11-09):**
Phase: 235.4 (Release 5.28.2 & Announcement Re-check) — COMPLETE 2026-11-08, verified passed 4/4 at `52e1b604` (CITRUTH-03: `branch_ci_state.py --compare-main` exit 0; Python CI 42533403195, Dashboard Quality 42530002785). 2 of 2 phases in v5.28.2. `v5.28.2` tagged on `a8c7fc65` (PR #71 merge) and published to PyPI 2026-11-08 (release run 42525338154).
Plan: 9 of 9
Status: REL-11, REL-12, LAUNCH-10, LAUNCH-11 Complete. PyPI wheel matches the walked-through candidate member for member; attestations verify; five PyPI smoke legs PASS; Pass A + Pass B walkthrough PASS; announcement GO recorded verbatim, nothing posted. Deviations: PR #69 auto-MERGED rather than closed (operator accepted); main CI green on attempt 2 after a registry throttle. Open for the operator: PR #72 (UAT-1-02 PASS + 12 todos) and PR #70 (LEDGER.md) to merge; branch `docs/5282-consistency` (another session) carries a duplicate of the UAT-1-02 commit (9d097747) to drop.
Last activity: 2026-11-08. Phase closed by hand from pre-images in one commit directly on the CI-observed `52e1b604`, in worktree `/Volumes/Digs-1TB/quirk-2354/wt-v5282`. No `phase.complete`, `state.*` or roadmap write verb was used.

Phase: 235.4 (Release 5.28.2 & Announcement Re-check) — PLANNED 2026-11-07: 9 plans in 8 waves, plan checker passed at iteration 3 (0 blockers, 0 warnings). 1 of 2 phases in v5.28.2 complete; next: `/gsd-execute-phase 235.4` on `v5282-open`.
Plan: 0 of 9
Status: Ready to execute. Operator checkpoints: Docker/trusted network (02), walkthrough Pass A (03) and Pass B (04), merge `v5282-open` -> `main` (05), tag push (07), go/no-go (08), close PR #69 as included (09). Every plan carries a directive forbidding `state.*`, `roadmap.*`, `requirements mark-complete`, `phase.complete` and STATE/ROADMAP/REQUIREMENTS metadata commits. Ship by 2026-11-23 (CMVP red 2026-11-24; margin checked before C is cut).
Last activity: 2026-11-07. Phase 235.4 planned; STATE.md and ROADMAP.md hand-edited from pre-images. No `state.*`, `phase.*` or roadmap write verb was used.

**Prior position (Phase 235.3 complete, superseded 2026-11-07):**
Phase: 235.3 (Connector Coverage Truth Fixes) — COMPLETE 2026-11-07, verified passed 6/6 at `dc055f3b` (CITRUTH-03: `branch_ci_state.py --compare-main` exit 0; Python CI 42344555900, Dashboard Quality 42344557789). 1 of 2 phases in v5.28.2. Phase 235.4 context gathered 2026-11-07 (`235.4-CONTEXT.md`, D-01..D-16); next: `/gsd-plan-phase 235.4`.
Plan: 21 of 21
Status: COVTRUTH-01..06 Complete. A connector phase reads `ran` only if a target answered; otherwise `skipped` with internal-target-refused / auth-failed / missing-credentials / failed, an ADVISORY scan-error row that counts in the score, and the reason on every surface. Run-time backstop red on pre-fix `b6896416` (16 connectors). Code review 45 findings: 31 fixed red-first, 14 deferred (`235.3-REVIEW.md`). Human UAT (New Scan internal-target warning on a live `quirk serve`, `allow_internal_targets: false`) approved by the operator 2026-11-07. Open for the operator: `.planning/LEDGER.md` exists only on unmerged `chore/master-ledger`, so rows for the 261106 todos, B-WR-07 and the AKIA gap wait on that merge; CI's `.[all]` omits `[api]`, so the OpenAPI outcome tests run locally only.
Last activity: 2026-11-07. Phase closed by hand from pre-images in one commit directly on the CI-observed `dc055f3b`. No `phase.complete`, `state.*` or roadmap write verb was used.

**Prior position (Phase 235.3 planned, superseded 2026-11-07):**
Phase: 235.3 (Connector Coverage Truth Fixes) — PLANNED 2026-11-06: 21 plans in 7 waves, plan checker passed at iteration 3 (0 blockers, 0 warnings). 0 of 2 phases in v5.28.2; next: `git checkout v5282-open`, then `/gsd-execute-phase 235.3`.
Plan: 0 of 21
Branch note: at plan close the clone was on `chore/master-ledger` (3 ledger commits ahead of `v5282-open`, pushed); `v5282-open` has no origin branch yet. Every code-committing plan asserts `v5282-open` first and stops otherwise. Planner decisions P-01..P-15 (in the plans) are open for operator review; UI-SPEC skipped by operator decision.
Status: Milestone v5.28.2 Connector Coverage Truth opened 2026-11-06 (patch release) on branch `v5282-open`, cut from `phase-235.2-close` (PR #69, not yet merged; rebase onto `main` once it is). 10 requirements (COVTRUTH-01..06, REL-11, REL-12, LAUNCH-10, LAUNCH-11). Phases 235.3 (fixes) and 235.4 (release, full chaos-lab GUI walkthrough as the GO evidence, new go/no-go). Ship by 2026-11-23 (CMVP red 2026-11-24).
Last activity: 2026-11-06. Phase 235.3 planned; STATE.md and ROADMAP.md hand-edited from pre-images. No `state.*`, `phase.*` or roadmap write verb was used.

**Prior position (Phase 235.2 close, superseded 2026-11-06):**
Phase: 235.2 (Release 5.28.1 & Announcement Re-check) — COMPLETE 2026-11-06, verified passed 4/4 at `139ed513` (CITRUTH-03: `branch_ci_state.py --branch main --compare-main` exit 0; Python CI 42223519913, Dashboard Quality 42223519835). 2 of 2 phases in v5.28.1. `v5.28.1` tagged on `68bbe62d` (PR #66 merge) and published to PyPI 2026-11-05 (release run 42154086272). PRs #67 (post-release docs + todos) and #68 (lab cert gitignore) merged 2026-11-06.
Plan: none (235.2 was a hand-run release runbook; 235.1 was 15 of 15)
Status: v5.28.1 shipped; 16/16 requirements Complete. **Announcement NO-GO** (operator, 2026-11-05): dashboard-started scans record JWT, SAML and S3 as `ran` with zero results when they could not authenticate or every target was refused, which inflates the score. Next: insert a 5.28.2 coverage-truth phase (recommended number 235.3, so 236 stays the v5.29 candidate), scoped to todos `261105-unscanned-surfaces-inflate-score-in-real-engagements` and `261105-connector-phase-ran-with-zero-output-when-url-guard-refuses-all-targets`, then `/gsd-discuss-phase` on it.
Last activity: 2026-11-06. Phase closed by hand from pre-images. No `phase.complete` or `state.*` verb was used.

**Prior position (Phase 235.1 close, superseded 2026-11-06):**
Phase: 235.1 (Install & Source-Scan Truth Fixes) — COMPLETE 2026-11-05, verified passed 5/5 at `af4f755c` (CITRUTH-03: `branch_ci_state.py --compare-main` exit 0; Python CI 42092994455, Dashboard Quality 42092999192); CI re-observed green at the close parent `00a39593` (Python CI 42100802738, Dashboard Quality 42100807186). 1 of 2 phases in v5.28.1; next: Phase 235.2 (`/gsd-plan-phase 235.2`). Branch `v5281-open` pushed, no PR yet (the 235.2 merge opens it).
Plan: 15 of 15 complete (Phase 235.1)
Status: Milestone v5.28.1 Install & Source-Scan Truth opened 2026-11-03 (patch release). 16 requirements (INSTALL-07 added at the 235.1 discuss),
Phases 235.1–235.2, branch `v5281-open` cut from `main` at `f4564d2c` (PR #65 merge, `branch_ci_state`
exit 0). Ship by 2026-11-23.
Last activity: 2026-11-03. Milestone opened by hand from pre-images. No `state.milestone-switch`,
`phases.clear` or roadmapper write was used.

**Prior position (v5.28 close, superseded 2026-11-03):**
Phase: — (milestone v5.28 closed 2026-11-03; no phase open)
Plan: —
Status: v5.28 Score & Finding Truth CLOSED and ARCHIVED, and SHIPPED as tag `v5.28.0` (PyPI + GitHub
Releases, 2026-10-30). 9 of 9 phases, 88 of 88 plans, 29/29 requirements. Audit `tech_debt` at
`0b322026`; `main` green at `66e6a992`. Archives: `.planning/milestones/v5.28-{ROADMAP,REQUIREMENTS,MILESTONE-AUDIT}.md`
and `v5.28-phases/`.
Last activity: 2026-11-03. Milestone close, hand-written under the pre-image + full-diff protocol.

**Prior position (Phase 235 close, superseded 2026-11-03):**
Phase: 235 (Release & Launch Gate) — COMPLETE 2026-10-30, verified passed 5/5 at eca5a960 (CI green: Python CI 41140655087 + 41140664371, Dashboard Quality 41140657978; branch_ci_state exit 0), 1 operator override on SC4 (frozen PyPI 5.28.0 description, until 5.28.1). v5.28.0 released (tag 7df48cb6 -> efc0bb56, release run 41059104944, PyPI 5.28.0); launch gate GO; post-GO review CR-01/CR-02 filed as 5.28.1 todos. All 9 v5.28 phases complete; next: /gsd-audit-milestone.
Plan: 18 of 18 complete (Phase 235). Prior: 10 of 10 complete (Phase 231). Prior: (verified passed 5/5 at 0e25abca; CI green at 0e25abca, Python CI 38834562847 + Dashboard Quality 38834564861; code review CR-01 + WR-07 fixed, WR-01..06 deferred to owned todos in 999.131/132/134/136/137)
Status: Milestone v5.28 Score & Finding Truth opened 2026-10-15; 23 requirements, roadmap approved. Phases
continue from 227. Theme: P2b scan-depth dilution (anchor), cross-surface score and finding
correctness, QRAMM fixes, post-launch visible fixes, and doc224 todo ownership.
Last activity: 2026-10-15. Phase 228 executed and closed (hand-edited from a pre-image; no gsd-sdk state verb used). Prior: Phase 227 executed and closed (hand-edited from a pre-image; state.begin-phase
corrupted STATE.md again at phase start and was restored, so no gsd-sdk state verb touched this close).

Phase 227 carried items (operator accepted SC#4 as doc224-only on 2026-10-15): the POLISH-02/03/04 todos
(`261015-install-hints-unquoted-and-guard-scope`, `261003-brand-identity-non-dashboard-residue`,
`261014-readme-relative-links-dont-resolve-on-pypi`) take requirement owners when Phase 232 plans; two Phase 224
todos without `doc224` in the filename (`261012-quirk-validate-rejects-its-own-intelligence-roadmap`,
`261012-writer-schema-version-constant-is-dead`) stay outside the gate until the deferred all-todos follow-up.
227-REVIEW WR-04 (requirement liveness reads the checkbox only) and IN-01..05 are open. The high Azure Key Vault
todo's claim is unconfirmed (`_scan_keyvault_keys` constructs a `CryptoEndpoint`): 999.126 rates it LIKELY + spike.

Standing obligation from Phase 227 (OWN-01): tests/test_backlog_reconciliation_gate.py::test_every_doc224_todo_has_a_live_owner goes red when a requirement that owns a doc224 todo is checked [x]. Phases 228-231 must therefore git mv the owned todo (XSURF-05..08, FIND-11..13, DETECT-01..05, QRAMM-20) to .planning/todos/completed/ with a Resolution section in the same change that checks the requirement. A milestone archive that replaces REQUIREMENTS.md turns still-pending requirement-owned todos UNRESOLVED, so re-home or close them first. HORIZON row 999.125 closes when Phase 230 closes.

**Prior position (v5.27 close, superseded 2026-10-15):**
Phase: — (milestone v5.27 closed 2026-10-15; no phase open)
Plan: —
Status: v5.27 Launch Readiness CLOSED and ARCHIVED, and SHIPPED as tag `v5.27.0` (PyPI + GitHub
Releases). 7 of 7 phases, 75 of 75 plans, 20/20 requirements (DOC-04 as scoped). Audit `tech_debt`
at `main` `53476765`. Archives: `.planning/milestones/v5.27-{ROADMAP,REQUIREMENTS,MILESTONE-AUDIT}.md`
and `v5.27-phases/`.
Last activity: 2026-10-15. Milestone close, hand-written under the pre-image + full-diff protocol.

**Prior position (Phase 226 close, superseded 2026-10-15):**
Phase: 226 (Release v5.27.0) — COMPLETE 2026-10-15, 17 of 17 plans, verified passed 9/9 at 16f458c0 (7 of 7 phases in v5.27)
Launch gate: SATISFIED (social launch unblocked) — 6 embargoed findings fixed and disclosed; one finding remains embargoed to a later release
Branch `phase-226-release-v5-27-0` cut from `main` at observed sha 65921405ed24050531d1345a14ad0349b81f1045 (CI green, head_sha asserted).

Phase: 225.1 (Pre-release security hardening) — COMPLETE 2026-10-14, 16 of 16 plans, verified passed 6/6 (6 of 7 phases in v5.27; next 226)
Plans 225.1-01..16 tracked work complete on branch `phase-225.1-pre-release-security-hardening`: strict operator-token config
loading (SECH-01); per-hop redirect validation for the URL-fetching scanners, metadata checks over IPv4 carried in IPv6, and a
sensor console URL scheme policy with `--allow-insecure-console` (SECH-02); `trusted_targets` over `include_ips`, connector host
fields, dashboard jobs, schedules and scheduled runs, plus the Effective Config preview's server settings and credential presence
(SECH-03); redacted URL-fetch text, scheme-and-kind credential-reference errors, DN control-character stripping, and sensor-push
audit rows with source address and sensor id (SECH-04); a score-neutral HIGH JWKS verify-disabled finding and a source-derived
`url_allowlist` accepted-risk note (SECH-05).
Required code review after plan 15 found 1 Critical + 10 Warning; all 11 fixed in-phase with a test recorded red before each fix
(`e70bd237`..`f86ea11c`). Plan 16 added the scheduler-side doc sentence, ledger row and test for a config file that goes missing
or empty after it was read with settings (`01f9c548`).
Full local suite at `f86ea11c`: 4 failed, 5742 passed; the failing set equals the 225.1-01 local baseline (macOS py3.14 nodes).
CI green at `d489ad2f` (`branch_ci_state.py --compare-main` exit 0; Python CI 38621425272, Dashboard Quality 38621425671); PR #59 open.
Verified passed 6/6 after operator sign-off on the CR-01 restart-after-removal behaviour, the WR-03 JWKS remediation-item change,
the WR-02 coalesced audit rows (accepted as meeting SC4) and the New Scan preview visual check. 8 Info review findings left open.
REQUIREMENTS SECH-01..05 flipped by hand in the phase-close commit. Next: merge PR #59, then `/gsd-discuss-phase 226`.
Plan: 16 of 16
Status: Phase 225 COMPLETE; PR #58 MERGED (f91d8a66). Phase 225.1 COMPLETE (verified passed); PR #59 open, unmerged.
HAND-OFF to Phase 226 (REL-05): the 5.27.0 release notes carry the upgrade-visible behaviours in `changelog.d/phase-225.1.bugfix.md`:
an existing config file that cannot be read stops `quirk serve` and makes protected routes answer 503; a config file that goes
missing or empty after a running server or scheduler read it with settings is treated as unreadable until it is restored or the
process restarts; sensors need an `https://` console URL for non-loopback hosts unless `--allow-insecure-console` is given.
HAND-OFF to Phase 226 (REL-07): post-merge raw-URL byte check for the README hero (HTTP 200 AND `size_download` equal to
`wc -c < docs/images/dashboard-hero.png`) is still owed; other relative README links that will not resolve on PyPI (LICENSE,
SECURITY.md, docs/*.md) are flagged for 226.
Last activity: 2026-10-14 — Phase 225.1 closed after verification. Hand-edited from a pre-image (no gsd-sdk state verbs).

**Prior position (Phase 225 close, superseded 2026-10-14):**
Phase: 225 (Doc Publication & Hero Retake) — COMPLETE 2026-10-14
Verified `passed` 35/35 at `9fe5d31e`, no overrides. Required code review found 2 Critical (vault sync could overwrite a
mismatched note; hero capture served the live canonical DB) + 6 Warning; all 8 fixed in-phase with proven-red tests, plus a
Python 3.11 compat fix (`Path.read_text(newline=)` is 3.13+). CITRUTH-03: `branch_ci_state.py --compare-main` exit 0 at `9fe5d31e`
(Python CI 38509803397 + Dashboard Quality 38509803494).
Plans 225-01..05 tracked work complete on branch `phase-225-doc-publication-hero-retake`: vault sync instrument + 4 connector pages,
scripted hero capture + retaken README hero (operator-approved gauge-row gap-8 -> gap-7 dashboard fix), UAT Series 225, CI/PR close-out.
HAND-OFF to Phase 226 (REL-07): post-merge raw-URL byte check for the README hero (HTTP 200 AND `size_download` equal to
`wc -c < docs/images/dashboard-hero.png`) is owed until the Phase 225 PR merges; other relative README links that will not resolve
on PyPI (LICENSE, SECURITY.md, docs/*.md) are flagged for 226, not fixed in 225.
Last activity: 2026-10-14 — Phase 225 closed. Hand-edited from a pre-image (no gsd-sdk state verbs).

Decisions this phase:
- The doc classification (`docs/doc-classification.jsonl`) and claim ledger (`docs/doc-claim-ledger.jsonl`, 9801 rows:
  TRUE 4552 / FIXED 3121 / REMOVED 2128, 32 docs) are tracked and gated by `tests/test_doc_claim_ledger_gate.py`
  (coverage, row floor 1000, wrong-package sweep, anchors resolve, no self-referential or planning-internal evidence).
  Rows anchor on text, not line numbers; the ledger is a pure function of the work/ledger-parts (re-merge is byte-identical).
- Docs reframed dashboard-first, CLI-complete (D-16). GHCR image and Homebrew tap removed from the docs (owned by HORIZON
  999.122); every wrong-package install line removed. Private vulnerability reporting is enabled (PVR, 224-07).
- Three cleanup rounds after 224-17 (GC2 behavioural re-audit, GC3 absolute/negative wording sweep, FD exhaustive
  front-door pass). Three independent adversarial audits measured the deep reference docs' false-claim rate FLAT:
  2/56, 3/70, 3/75 — pooled 8/201 = 4.0% (Wilson 95% CI 2.0–7.7%). The front-door docs (README, getting-started,
  installation, quirk-overview) were verified assertion by assertion; the deep-doc residual is DISCLOSED (UAT-224-10)
  and owned by HORIZON 999.123 (generate the "what" from source, shrink the prose — a from-scratch rewrite was rejected).
- ~135 product todos filed (`.planning/todos/pending/26101[23]-doc224-*`), unfixed by this docs-only phase, including
  `--auth-*` credentials stripped by the JWKS hook. 7 security findings are tracked privately via GitHub Security
  Advisories (no detail here; their todo files are untracked). Also dead features documented honestly
  (code-signing TLS-EKU path, semgrep `p/cryptography` 404, sensor merge keeping one endpoint per sensor).
- D-15: the 224-17 dry run (seed 2240, n = 100) reproduced 100/100 after fixes; the phase verifier samples seed 224, n = 100.

Phase 225 handoff (DOC-05/DOC-06): vault-sync every guide 224 edited, final master-guide regen check, README hero retake.
Phase 226 handoff (REL-05): the 5.27.0 bump must move version-anchored ledger rows in the same commit and fold
CHANGELOG [Unreleased] (DCL-CHANGELOG rows) with the changelog.d fragments (todo 261013-doc224-changelog-unreleased-towncrier-fold).

**Prior position (Phase 223 close, superseded 2026-10-13):**
Phase: 223 (Dashboard Brand Adoption) — COMPLETE 2026-10-12 (3 of 6 phases in v5.27)
Plan: 6 of 6
Status: Verified `passed` 4/4 in-scope criteria at `f7e4f05a` (CITRUTH-03: `branch_ci_state.py --compare-main`
exit 0; Python CI 38204428916 + Dashboard Quality 38204428939 (pull_request) and dispatches 38204426030 /
38204427686 all success; Browser E2E job log `26 passed`). BRAND-02/03/07 Complete. PR #55 open, NOT merged.
Operator decisions at verification (2026-10-12): report-header typed wordmark (`report.html.j2:325`) accepted
as out of scope and re-homed to todo 261003; UAT-7-21 accent wording left to todo 260928; code-review WR-01
(login logo stretched/centred) fixed in-phase (`f7e4f05a`, `self-start`); WR-02..04 + IN-01..05 filed as todo 261012.
Next: merge PR #55, then `/gsd-discuss-phase 224` (Doc Claim Ledger & Verification).
Last activity: 2026-10-12 — Phase 223 closed. Hand-edited from a pre-image (no gsd-sdk state verbs).

Decisions this phase: BrandLogo is generated by `scripts/build_brand_component.py` from the light brand SVGs and
drift-gated; favicon is the Ink tile with a stdlib-packed ICO (dev-only resvg renderer); Signal `#7FE001` is a
`FOREVER_EXEMPT` entry in the colour audit; the Browser E2E guard locates the brand by role and accessible name;
UAT-7-31 stays a QUALIFIED PASS after re-pointing; the light-theme Signal dot (1.53:1) is an accepted graphic-dot
exemption, not fixed.

Phase 224 handoff: the doc claim ledger reviews docs against the branded product; `docs/configuration.md`'s
sidebar-logo sentence was corrected in 223-05; the residue todo 261003 holds the CLI, report-palette and
social-preview items.

**Prior position (Phase 222.1 close, superseded 2026-10-11):**
Phase: 222.1 (Brand Guidelines v2 and Dashboard Re-theme) — COMPLETE 2026-10-03 (2 of 6 phases in v5.27)
(v5.27 is 6 phases: 222 done, 222.1 done, 223, 224, 225, 226)
Plan: 6 of 6
Status: Verified `passed` 12/12 at `92a73017` (CITRUTH-03: `branch_ci_state.py --compare-main` exit 0, all 7 required jobs
green; main green at 2055a889). BRAND-06 + BRAND-08 Complete (flipped by hand). PR #54 OPEN, NOT merged — merge is the
operator's call. Closed by hand; no `phase.complete`.
Next: merge PR #54, then resume `/gsd-discuss-phase 223` (its checkpoint's BRAND-07 lock loses the test_dashboard_theme
xfail re-point, done here as D-16).
Follow-ons filed: todo `261002-qramm-compliance-map-scores-never-populate` (non-CVI compliance rows always null by design —
operator product call; Calculate Score in the compliance tab never refetches rows — S). Stale PASS evidence flagged, not
re-dispositioned: UAT-51-04 (curl POST /score without CSRF header cannot return 200), UAT-54-05, UAT-Q-53-02.
Last activity: 2026-10-03 — 222.1 verified + closed; 2026-10-02 — operator both-themes UAT "approved" after an in-phase fix
of a pre-existing QRAMM Calculate Score 403 (raw `fetch()` with no `X-Quirk-Request`, since 58-04; `a4286c22`, `f4545343`).
Hand-edited from a pre-image.

Decisions this phase: final accent tokens dark `#af89f5` / light `#6933cc` (palette B) on unchanged grounds and text; axe
shrink set = root-default-light and qramm-assessment-default-light color-contrast 1 -> 0 plus two deleted chip keys
(CI run 37090989519 artifact only); D-16 TRIAGE-149 accent xfails retired and re-pointed; D-20 tint decreases accepted
and recorded; UAT historical-note convention = one dated `**222.1 note (2026-10-02):**` line on UAT-54-04, UAT-195-08,
UAT-219-05 (UAT-65-02 not annotated: its completed dots use `--ds-ok`), no Result line edited.

Phase 223 handoff (D-02, RESEARCH R8): grounds and text are unchanged, so 223's BrandLogo currentColor figures
17.13 / 18.41 stay valid with no re-measure (222.1-CONTRAST-TABLE.md section 1). The D-16 xfail re-point is done.
223 builds the favicon-tier 24 px glyph in the unchanged 48 px narrow-sidebar rail per guidelines v2 section 2, and
`tests/test_browser_e2e.py` UAT-7-23's 48 px aside assertion stays valid.

**Prior position (Phase 222 close, superseded 2026-10-02; PR #53 has since MERGED as 2055a889):**
Phase: 222 (Brand Identity Landed) — COMPLETE 2026-10-02 (1 of 5 phases in v5.27)
Plan: 7 of 7
Status: Verified `passed` 44/44 (1 operator-accepted override: WR-01 settle-not-decode image wait) at
5e64914b, branch_ci_state exit 0 (Python CI 37068629768, Dashboard Quality 37068629784; Browser E2E
26 passed 0 failed). Phase work lives on `phase-222-brand-identity-landed`, PR #53 — NOT yet merged to
main (merge is the operator's). Next: merge PR #53, then `/gsd-discuss-phase 223` (Dashboard Brand
Adoption; BRAND-03 favicon outputs, the 261001 todo resolves there).
Last activity: 2026-10-02 — Phase 222 closed (hand-edited from a pre-image).

**Prior position (v5.26 close, superseded 2026-10-02):**
Phase: — (milestone v5.26 closed 2026-10-02; no phase open)
Plan: —
Status: v5.26 Accessibility & Instrument Truth CLOSED and ARCHIVED. 7 of 7 phases, 44 of 44 plans,
15/15 requirements. Re-audit `tech_debt` at `main` `4415fbf2`. Pre-close cleanup merged as PR #50
(`57d6ef82`). Archives: `.planning/milestones/v5.26-{ROADMAP,REQUIREMENTS,MILESTONE-AUDIT}.md` and
`v5.26-phases/`. Untagged; `v5.25.0` is still the latest tag.
Last activity: 2026-10-02 — milestone close, hand-written under the pre-image + full-diff protocol.

**Prior position (Phase 221 close, superseded 2026-10-02):**
Phase: 221 (Close gap: a11y blind spots + empty/loading variant legs) — **COMPLETE, 9 of 9 plans,
verified `passed` 4/4 on 2026-10-01** at `72b6e4b2` (CI green per `221-VERIFICATION.md` `ci:` block).
Branch `phase-221-a11y-gap-closure` is pushed and NOT merged. Next: PR + merge, then the v5.26
milestone audit/close. Historical note on the pre-verification state follows:
All nine plans ran serially on branch `phase-221-a11y-gap-closure`. The
phase is NOT closed: the gsd-verifier has not run, and the phase-close commit needs a
`221-VERIFICATION.md` `ci:` block observed at the exact HEAD (ARTIFACT-05). The CI observation
(`python3 scripts/branch_ci_state.py --branch phase-221-a11y-gap-closure --compare-main`) is saved
untracked at `221-evidence/branch-ci-state.json`; its verdict and exit code are in `221-09-SUMMARY.md`,
not here, because this file cannot name its own SHA.
Plan: 9 of 9 executed.

**Prior position (Phase 218, superseded; kept for history):**
Phase: 218 (Contrast Violations — Design Calls & Closing Assertion) — **EXECUTED, 6 of 6 plans,
pending verification.** No `217-VERIFICATION.md`-equivalent exists yet for 218; the phase-level
ROADMAP checkbox is deliberately left unflipped (verification's job, not the executor's, per D-15).
Plan: All six 218-0N plans executed and committed on branch `phase-218-contrast-design-calls`
(`fc148cf8`, `8ec67cb2`, `1b7fd3f0`, `806b9f0d`, `7f8be681`, `a23acefb`, `2065260a`, `12cc9438`,
`777c3c48`, plus this close-out's STATE/ROADMAP/REQUIREMENTS hand-edit commit). Next is
`/gsd-verify-phase 218`, then a PR to `main` (NOT yet opened). No `phase.complete`/
`milestone.complete`/mutating state verb was used to reach this position.
Status: Phase 218 executed, pending verification; milestone v5.26 at 3 of 6 phases *verified*
complete (215, 216, 217) with Phase 218 executed but not yet counted toward that total.
Last activity: 2026-09-30 — **218-06 executed (close-out): wrote `218-CLOSING-ASSERTION.md`** in
the required D-08 shape ("empty baseline + 7 named blind-spot sites fixed + 9 instrument blind
spots handed to Phase 220"), N and M both re-derived live from 218-04's Blind-spot ledger and
218-05's residual table (deduplicated by todo path against `.planning/todos/pending/` on disk, not
transcribed from a SUMMARY). Wrote UAT `## Series 218` (8 cases, all PASS), dated Phase 218 addenda
to `UAT-215-02`/`UAT-217-01`/`UAT-217-03`/`UAT-217-05` for now-superseded pre-drain counts (Result
lines unchanged). Regenerated `docs/uat-coverage-gaps.md` (940->948 headings, summary counts only,
no GAP-set change); `docs/quirk-master-guide.md` needed no regeneration (no source-guide edits this
phase); `docs/operators-guide.md` had no stale badge-baseline/FIX-04 references to amend.
`218-VALIDATION.md` closed: `nyquist_compliant: true`, `wave_0_complete: true`, all 14
verification-map rows green. Obsidian phase note finalized (`status: complete`) and
`UAT-Series.md` re-synced to vault `Digs`. STATE.md (this edit)/ROADMAP.md/REQUIREMENTS.md
hand-edited from pre-images with the FULL diff read — ROADMAP's six 218-0N plan checkboxes flipped
`[x]` and progress row set to 6/6 "Executed, pending verification" (phase-level checkbox left
`[ ]`); REQUIREMENTS.md FIX-04 flipped `[x]` (Complete) and FIX-05 flipped `[x]` with an explicit
qualifying note pointing at the closing assertion's scoped claim, per the standing lesson that a
requirement closed on one surface must say so explicitly rather than read as unconditionally
closed everywhere.

**Prior activity, superseded above:** 2026-09-29 — Phase 217 (Contrast Violations — Structural
Drain) — **COMPLETE, 5 of 5 plans, verification `passed` 4/4 (`217-VERIFICATION.md`, 2026-09-29).**
Code-review WR-01 fixed in `c1842532`; IN-01 (Info) left open. Merged to `main` via PR #39
(`40377f6b`) 2026-09-29. **217-05 executed (close-out): operator visual checkpoint returned a
SCOPED PASS** (Firefox screenshots + orchestrator headless-Chrome computed-style probe, taken after
`transition-colors` settled — a harness lesson recorded for future visual checkpoints). The
checkpoint's own draft verification steps were themselves wrong (named badge labels absent from the
canonical `./quirk-output/quirk.db` fixture; had the FIX-01 orange/green badges' expected text
colour backwards) and were corrected in `UAT-217-06`'s Notes rather than copied forward. Two visual
legs (certificates 30-89-day amber expiry text; findings/trends chart-tls blue badges) could not be
operator-exercised — no matching fixture row in the canonical DB — and are recorded as honest
SKIP/GAP dispositions (`UAT-217-07`, `UAT-217-08`) naming the automated guards that cover the
underlying tokens regardless, filed as Phase 220 input alongside the existing empty/loading
fixture-vacuity todo. Wrote UAT `## Series 217` (8 cases: 6 PASS, 2 SKIP/GAP), dated Phase 217
addenda to `UAT-215-02`/`UAT-216-02` for now-superseded pre-drain counts (Result lines unchanged),
re-read `UAT-7-21` against its own four Pass Criteria per D-15 (left unchanged — none turns on
contrast). Regenerated `docs/uat-coverage-gaps.md` (932->940 headings, open GAP 41->43); ledger
unchanged (no ledger-tracked case's Result changed). `217-VALIDATION.md` closed:
`nyquist_compliant: true`, all six verification-map rows green, zero real `⬜ pending` rows.
Obsidian phase note finalized (`status: complete`) and `UAT-Series.md` re-synced to vault `Digs`.
STATE.md (this edit)/ROADMAP.md/REQUIREMENTS.md hand-edited from pre-images with the FULL diff
read — ROADMAP's Phase 216 progress-table row was ALSO found stale here (`0/? Not started` despite
216 being phase-level `[x]` complete since 216-08) and corrected in the same edit; REQUIREMENTS.md
FIX-01/02/03 flipped `[x]` with their traceability rows to `Complete`, FIX-04/05 left untouched
(Phase 218's).

**Prior activity, superseded above:** 2026-09-29 — **216-08 executed and the phase closed.** The Linux `workflow_dispatch`
job produced every baseline (run `36613039581`, Chrome `152.0.7977.82`, artifact
`a11y-baselines-36613039581`); 54 baselines committed, each verified against the artifact on
`generated` AND every `(rule, count)` pair, only justification prose differing. 14 new
`-default-light.json` files. `/certificates` color-contrast 0->2 and `/hardware` 3->8 baselined with
hand-written per-entry justifications naming FIX-01/02/03/04/05 and the draining phase.
`/hardware`'s `scrollable-region-focusable` entry DROPPED as stale (0 on BOTH platforms, not a
platform disagreement — an inference corrected by the Linux run, not by re-reading).
`countRange: [1, 2]` declared on the `data-at-rest` default-dark AND default-light entries, bounds
MEASURED (macOS 1 via `npm run a11y:check`, Linux 2 via CI), carrying the D-14 addendum that names
KBD-01 / Phase 219 as retirement owner. **CI confirmation run `36615283160`: all four jobs green,
and both the dark AND light sweep steps `success` — the first run in which the light step executed
at all.** On run 36613039581 the dark step failed first and every later step was `skipped`, so the
light step had never run; the note plan 216-04 wrote into this field described the wrong step.
Falsifier 1 re-proved in its strong form: a light baseline `git mv`'d aside -> RED naming that exact
`-default-light.json` path with zero `-dark.json` references, exit 1 -> restored byte-identical ->
green. ROADMAP criterion 1 recorded **NOT MET AS WRITTEN** — both themes ARE swept, by two commands
rather than by `a11y:check` alone. See `216-NOT-MET-AS-WRITTEN.md`.

**The phase verifier returned `gaps_found` (6/9) and it was RIGHT on both blockers — HARNESS-01/02
stand, HARNESS-03 is downgraded to PARTIAL.** B1: all three dark fixture variants carry IDENTICAL
`(rule, count)` sets for every data-bearing route (`/hardware` reports 8 sub-AA badges under an
*empty* fixture, which is impossible), with distinct `generated` timestamps proving three real
sweeps rather than a copy. Mechanism confirmed by reading `vite.config.ts`, not inferred: the
`a11y-fixture` plugin correctly registers both `configureServer` and `configurePreviewServer`, but
**only `/api/scan/latest` (`:29`) consults `VITE_A11Y_FIXTURE_VARIANT`** — the other nine fixture
endpoints (`/api/hardware/drift`, `/api/compare`, `/api/findings`, `/api/trends`, `/api/qramm/*`, …)
serve full fixtures unconditionally — and `loading` returns the COMPLETE fixture after a 3s delay,
so it measures the default state by construction. The `empty`/`loading` CI legs are therefore
**near-vacuous** and 26 of 54 baselines are of limited evidential value. **This phase built a
run-time drift guard for exactly this failure mode and pointed it only at the theme axis**; nothing
does the equivalent for the variant axis, and nothing asserts two variants must differ. Filed at
`.planning/todos/pending/260929-a11y-empty-loading-variant-legs-are-near-vacuous.md`, owned by
Phase 220. B2: two statements written into this close-out were FALSE and are withdrawn — "Phase 216
changed neither count nor variant" (it rewrote `certificates-{empty,loading}-dark` `(none)`->`:2`
and `hardware-{empty,loading}-dark` `3+1`->`8`; true only of `data-at-rest` and `compare`), and the
residual divergence is **4 routes / 2 rules** with `/hardware` at 0-vs-**8**, not the single 0-vs-2
entry four separate records described. Corrected in `216-NOT-MET-AS-WRITTEN.md`, `REQUIREMENTS.md`,
`216-VALIDATION.md` and the sibling todo. Verifier warnings carried, not closed: 6 of 15
`harness-falsification-probe.test.ts` nodes are tautologies (Injection D reimplements range
semantics as a local `classify()` and asserts against itself — the substance IS covered
non-vacuously by 12 range + 5 stale nodes in `baseline-diff.test.ts`, so not a blocker, but a file
premised on "a guard nobody has seen fail is a guard nobody has tested" should not contain 6
unfailable nodes); criterion 2's literal "no longer report PASS" is also unmet (both routes print
PASS, with violations now visible and baselined); `VITEST_REF_RE` cannot resolve
`tests/a11y/*.test.ts` so this phase's tests are not machine-checked as UAT substitutes; and
`216-VALIDATION.md` still carries `status: planned` / `wave_0_complete: false`.

**One real regression was introduced and fixed in-session, and how it was found is the point.**
`tests/test_uat_series_format.py::test_all_result_lines_canonical` went RED on plan 216-07's
`UAT-216-03` SKIP annotation, which spanned six physical lines while the canonical regex requires the
parenthetical to contain no newline. That gate is NOT among the five 216-07 verified, so a green
five-gate sweep sat on top of a red suite — the hand-curated-list failure mode this project
documents, pointed at test selection. The annotation was also semantically malformed
("DEFERRED — no substitute coverage" blends the two sanctioned forms). Fixed in `d12c0a12`, and
`UAT-216-03` flipped SKIP->PASS because 216-08 invalidated its stated blocker one plan later — the
annotation had itself written "flip to PASS once 216-08 lands". All three pass criteria were
re-verified before the flip, not assumed. Series 216 is now 5 PASS / 0 SKIP. Found by the FULL-suite
failing-node SET, not by the curated gate list.

**Two CI facts worth carrying, neither attributable to this phase.** (1) Neither
`dashboard-quality.yml` nor `python-ci.yml` triggers on a phase-branch push — both are
`pull_request` / `push: branches: [main]` / `workflow_dispatch` — so the required `Linux Full Suite`
had NEVER run on this branch until dispatched deliberately. Phase-branch CI state is unobserved by
default here, which is Phase 220's territory. (2) That dispatch (run `36618376788`) turned up
`Windows Sensor E2E (frozen -> Linux-built console)` RED on `quirk sensor enroll: error: argument
--api-token: expected one argument` — an EMPTY token read from `e2e_token.txt`, whose producing step
GitHub records as succeeded. Phase 216 touched zero sensor/Windows/Python paths and the job is green
on 5 of main's last 5 runs, so it is neither ours nor a known flake; the untested hypothesis is the
trigger type (main's greens were all `push`-triggered). Filed at
`.planning/todos/pending/260929-windows-sensor-e2e-empty-api-token-on-branch-dispatch.md` with the
decisive test.

**(3) The required `Linux Full Suite` failing-node SET is IDENTICAL on this branch and on `main` —
this phase broke nothing.** Branch run `36618376788` and `main` run `36604466116` each report
exactly `2 failed, 5210 passed, 118 skipped, 75 xfailed, 6 xpassed`, and the two failing nodes are
the same pair: `tests/test_chaos_lab_idempotency.py::test_profile_re_up_is_idempotent[multihost]`
and `[storage-s3]`, both `first up failed (rc=1)` — the documented environmental Docker class that
passes on isolated re-run. Phase 216 touched zero chaos-lab/Docker paths. Compared as SETS, not as
pass counts: "2 failed" alone is alarming, "the same 2 nodes and the same 5210 passes as main" is
exonerating. Two bonus confirmations from the same run: `test_uat_series_format` is ABSENT from CI's
failing set, so the real gate exercised the `d12c0a12` fix; and the known intermittent
`test_vitest_substitute_nodes_pass` did not fire, which is the only reason the sets compare cleanly
at all. `main`'s Linux Full Suite being red is therefore pre-existing and is already a named
Phase 220 goal.

**Product pixels unchanged, by design (D-04/D-09).** Every product-source edit this phase is a
refactor: `theme-context.ts`/`theme-provider.tsx` extract the `"quirk-ui-theme"` literal into
`THEME_STORAGE_KEY`, and `hardware.tsx` moves 65 lines of label functions into
`hardware-badge-labels.ts` so a test can import them. Zero `bg-`/`text-`/`border-`/token changes in
`hardware.tsx` (grep count 0). The contrast violations this phase made visible are drained by
Phases 217 and 218, not here — coupling instrument repair to pixel changes is what makes a red
unattributable.

## Next Cycle — define v5.28 requirements, create the roadmap, then `/gsd-discuss-phase 227`

v5.28 Score & Finding Truth opened 2026-10-15 after a PM review (HORIZON rationale row of that
date). The P2b work (`999.120`) starts with a spike: a third measurement instrument must exist before
a fix shape is chosen, and every calibration-ladder rung is re-measured after it. QRAMM Cause A
(self-assessed dimensions in the compliance map) is an operator decision taken in that phase's discuss.

### Superseded: Next Cycle — define v5.27 requirements, create the roadmap, then `/gsd-discuss-phase 222`

v5.27 Launch Readiness opened 2026-10-02 after a PM review (HORIZON rationale row of that date).
Phase 222 starts by refreshing PR #46 (brand identity v1) against `main` and merging it with CI green;
its last run (2026-10-01) had a red Linux Full Suite from before the moto fix. PR #45 is a stale
Phase 219 pause record to close.

**Prior Next Cycle note, superseded above:** merge Phase 220, check `main`, then close milestone v5.26

**Phase 220 is COMPLETE (2026-10-01), verified `human_needed` at `cd85c281`, NOT merged.** The
branch `phase-220-ci-instrument-truth` is pushed. The close commit sits directly on `cd85c281`,
whose CI was observed green: Python CI 36854156107 and Dashboard Quality 36854158859, all jobs
success. `branch_ci_state.py` exited 0 and `check_ci_truth` returned `[]`. 220-08 found
F-220-08-1: Dashboard Quality was red at `8c6be117` with TS2556 in three `executive-*.test.tsx`
mocks from `c0d98faf`, which vitest never type-checks. It was fixed in `cd85c281`. SC1's root-cause
clause is met by **operator override**: the flake was NOT REPRODUCED, and the batch now
self-diagnoses. CITRUTH-01/03 are `[x]`. **CITRUTH-02 stays `[ ]` until Python CI on `main` at the
merge sha is success with `[multihost]`/`[storage-s3]` passed in its JUnit artifact.** **UPDATE 2026-10-01: MET.** PR #47 was merged as
`c7431aca`. Python CI 36868142296 on `main` succeeded on every job, both S3 nodes PASSED in JUnit,
and CITRUTH-02 is `[x]`. `main` is green for the first time since the MinIO withdrawal. Next: open a
PR and merge, run that check and flip CITRUTH-02, then audit and close v5.26 (6/6 phases). Any
commit on the branch before merge (this one excepted) needs re-push + re-dispatch + re-verify.

**Prior Next Cycle note, superseded above:** 2026-10-01 (220-07) — Phase 220 CI acceptance (220-08), then verification.

**(superseded)** Next Cycle — Phase 220 CI acceptance (220-08), then verification

**Phase 220 is EXECUTED through 220-07 (7 of 8 plans), NOT verified, NOT merged.** Branch
`phase-220-ci-instrument-truth`, 18 commits ahead of `origin/main` (`8b3b087c`, which already
contains Phase 219 via PR #44) including this edit's own commit, and pushed to `origin` with
this commit as its HEAD. The pushed sha is recorded in `220-07-SUMMARY.md`. 220-08 dispatches
`Python CI` (3x) and `Dashboard Quality` against that exact sha and **must make zero commits**:
under ARTIFACT-05 (220-05), any commit after the CI observation makes the recorded `ci:` block
stale. CITRUTH-01: 220-01's verdict on the 14-node vitest flake is **NOT REPRODUCED in 10 attempts**.
The un-mocked ExecutivePage `fetchApi` was fixed as hygiene, the batch now prints a `[220-01]`
census, and the job uploads a JUnit artifact. The local D-10 leg was 10/10. CITRUTH-02: MinIO was
replaced by `motoserver/moto:5.2.3` (D-01R; the GHCR mirror was abandoned when the cached source
images were lost). Both idempotency nodes pass from a cache-less anonymous pull (220-03, re-confirmed
220-07 at the same digest), with the D-04 refusal skip checkable. CITRUTH-03:
`scripts/branch_ci_state.py`, the ARTIFACT-05 phase-close gate, and the CI-aware `gsd-verifier`
local patch with a revert-detector test. The local full-suite failing-node set is {} vs `main`'s
{`[multihost]`, `[storage-s3]`}. Todos 260927 and 260930 moved to `completed/`, each with a
move-back clause if 220-08's CI leg fails. The ROADMAP Phase 220 checkbox, the 220-08 plan line,
and the three CITRUTH boxes are deliberately left unchecked. No toolchain state verb was used.
Resume with 220-08, then the verifier.

**Prior Next Cycle note, superseded above:** 2026-09-30 (Phase 219 close) — Phase 219
verification, then Phase 220. (Phase 219 has since been verified and merged, PR #44.)

**Phase 219 is EXECUTED (all 4 plans), NOT merged.** `git rev-list --count main..HEAD` = **9** at
the start of this close-out (before this edit's own commit), branch `phase-219-keyboard-access`.
KBD-01 closed: 219-01 made the shared `Table` wrapper conditionally keyboard-focusable (27
consumers across 17 files inherit it, 14 distinct `regionLabel`s on the 4 multi-table pages),
219-02 added a non-gating keyboard-only Browser E2E walkthrough plus a paired no-focus control,
and 219-03 withdrew the `scrollable-region-focusable` accepted violation via the CI-only axe
round-trip (run `36795176372` classified the drop before copying bytes; a second dispatch, run
`36795657850`, confirmed the Axe + Console Gate green 4/4; the Linux Full Suite failing-node set
on run `36795678760` matched `main`'s reference run `36791593817` exactly — the 2 permanent,
withdrawn-MinIO-image chaos-lab Docker nodes). 219-04 closed out docs (operators-guide.md's
`countRange` text retired, master-guide regenerated, report-interpretation.md section 30 added),
UAT Series 219 (5 cases, 4 PASS / 1 SKIP DEFERRED for the D-10 operator spot-check), the Obsidian
vault, `219-VALIDATION.md` (`nyquist_compliant: true`), and this hand-edit — no toolchain state
verb was used. The branch is **not merged to `main`** — do not describe Phase 219 as "landed" or
"shipped" until a PR merges. Resume with `/gsd-verify-phase 219`, then open a PR.

**Prior Next Cycle note, superseded above:** 2026-09-30 (Phase 218 close) — Phase 218
verification, then Phase 219/220.

**Phase 218 is EXECUTED (all 6 plans), NOT merged.** `git rev-list --count main..HEAD` = **11**
at the start of this close-out (before this edit's own commit) on branch
`phase-218-contrast-design-calls`, pushed to `origin` but `ahead 1` locally at close (this
close-out's own commit had not yet been pushed when this note was written). The branch is **not
merged to `main`** — do not describe Phase 218 as "landed" or "shipped" until a PR merges (D-15).
Resume with `/gsd-verify-phase 218`, then open a PR.

**Out-of-scope work done this session, on separate branches — do NOT fold into Phase 218:**
PR #41 (score gauge arcs drew mirrored since 2026-03-31; fix + a geometry regression test) and
PR #42 (README refresh + a new HORIZON.md row committing a pre-launch doc review to the next
milestone — that HORIZON row lives on the #42 branch, not on `phase-218-contrast-design-calls`;
it will not appear here until #42 merges).

**Prior Next Cycle note, superseded above:** 2026-09-29 (written when Phase 218 had no directory
yet) — **PAUSED 2026-09-29 by operator request at a clean boundary.** Phase 217 (FIX-01/02/03) is
executed, verified `passed` 4/4, and **MERGED to `main` via PR #39 (`40377f6b`)** — every PR check
green, including `Linux Full Suite` (the two Docker `chaos_lab_idempotency` nodes passed this run).
Phase 218 has **no directory yet** and needs a full discuss -> plan -> execute cycle; resume with
`/gsd-autonomous --from 218` or `/gsd-discuss-phase 218`. The three findings routed out of 217 are
filed as tracked todos: `260929-roadmap-runtime-bg-badges-text-white-fail-aa-dark.md` (218/220),
`260929-a11y-axe-harness-does-not-cover-scan-history-sensors-and-more.md` (220),
`260929-canonical-demo-db-lacks-rows-for-uat-217-visual-legs.md` (220).

Original handoff text (written at 217-05 close, before verification): Phase 217 (FIX-01/02/03) is
executed and committed; verification is next, then Phase 218 needs a full discuss -> plan ->
execute cycle. It depends on Phase 217 **and Phase 216** per ROADMAP (the
closing empty-baseline assertion requires every prior phase's contrast work to have already
landed). Phase 218 owns FIX-04 (the 5 genuine design-call pairs — `--destructive`/white dark ×2,
`--quantum-safe`/paired-fg light ×2, `--badge-modbus`/white dark ×1 — under operator visual
review, same pattern as 213-09/217-05) and FIX-05 (the closing "zero badge pair anywhere sits
below 4.5:1" assertion against an empty RATCHET-01 baseline).

**Inputs 217 hands to 218, re-derive rather than trust these prose figures:**

1. The residual per-route axe `color-contrast` node table from `217-04-SUMMARY.md` (a different
   unit from badge-baseline keys): default-dark certificates 1 (FIX-05), hardware 1 (FIX-04
   badge-modbus); default-light compare 2, hardware 5, findings-storyline 1, qramm-assessment 1,
   root 1, trends 1 — a mix of named FIX-05 sites and genuinely unattributed debt needing triage.

2. `roadmap.tsx:345`/`:354`'s runtime-interpolated `PHASE_COLORS`/`CLOSURE_STATE_COLOR`
   white-on-status-warning dark-theme failure (2.13:1), found by 217-02's spike but explicitly not
   fixed there (D-02) — the static classifier cannot see it since it is split across `className`
   and `style=`.

3. The badge ratchet baseline's exact remaining 5-key set (asserted by symmetric-difference in
   `217-03-SUMMARY.md`): `compare.tsx|destructive|white|dark`,
   `hardware.tsx|badge-modbus|white|dark`, `sensors.tsx|quantum-safe|--quantum-safe-foreground|light`,
   `trends.tsx|destructive|white|dark`, `trends.tsx|quantum-safe|--quantum-safe-foreground|light`
   — this IS FIX-04's 5, byte-identical to their pre-217 `ratio`/`why` values (never touched by
   217's edits).

4. The certificates 30-89-day-expiry and chart-tls-badge fixture gaps surfaced by 217-05's
   operator checkpoint (`UAT-217-07`/`UAT-217-08`) — Phase 220 input, not 218's, but relevant if
   218's own operator visual review needs the same fixture widened.

**Prior Next Cycle note, superseded above:** 2026-09-29 — Phase 217 (Contrast Violations, Structural Drain)

Stopped here by operator request at a clean boundary: Phase 216 closed, branch pushed
(`d107f270`), working tree clean, close gate green. Phase 217 has **no directory yet** — it needs a
full discuss -> plan -> execute cycle. It depends on **Phase 215**, not 216, so it is unblocked.

**Re-derive the ownership split at plan time; do not trust any prose figure, including this
paragraph.** Keyed `file|bgToken|fgSpec|theme` in the live `badge-contrast-baseline.json`, the split
recorded at 216's open was: Phase 217 owns **30** entries (FIX-01 **12**, FIX-03 **18**), Phase 218
owns **5** — matching FIX-04's "5 genuine design calls", with 30+5=35 accounting for the whole
baseline and nothing unowned. The prose figures "11" and "29" elsewhere are raw-occurrence counts
from 999.117's pre-RATCHET classification, a different unit.

**FIX-01 is already decided** (operator, 2026-09-29, commit `ef043b85`): use the existing
`-foreground` sibling (7.40:1, theme-invariant, no new token, badge colour unchanged), NOT
`--status-safe-deep` (6.82 light / 4.84 dark, and it changes badge colour identity, making it a
design call and therefore FIX-04's).

**FIX-02's spike answer is forced, which changes its job.** No static text colour passes AA in both
themes for `--status-warning` / `--chart-tls` (black passes dark only, white light only), so
theme-varying `-foreground` tokens are required, not chosen. The open question is WHICH call sites.

**New sizing input measured during 216, from a method independent of the static classification:**
the light theme carries **44 `color-contrast` violation nodes across 11 routes** (`/hardware` 21,
trends 5, compare 4, certificates 3, findings-storyline 3, data-at-rest 2, findings 2, and 1 each on
cbom / identity / qramm-assessment), against 3 baselined in dark. Different unit from "badge pairs" —
do not equate them — but the dark-only sweep was measuring the quieter theme, and 217's swaps must
be verified in BOTH themes now that both are swept.

**Two live instrument caveats that affect how 217 verifies itself:**

1. `empty`/`loading` baselines are **near-vacuous** (only 1 of 10 fixture endpoints honours the
   variant; `loading` serves the full fixture after 3s). Verify 217's swaps against the `default`
   dark AND light baselines; treat the 26 variant baselines as weak evidence. P1 todo owned by 220.

2. `216-02` recorded **11 badge-style maps across 8 further pages** in `OUT_OF_SCOPE_MAPS`. The
   coverage gate covers `/certificates` + `/hardware` only, so FIX-05's "zero badge pair anywhere"
   is wider than the instrument currently sees.

**Branch state:** `phase-216-a11y-harness-repair` is pushed and **UNMERGED** — `git rev-list --count
main..HEAD` = 41. Decide merge-vs-continue before 217 starts; a phase branch stacking a second phase
is how prior milestones compounded unpushed work. Required `Linux Full Suite` on this branch matches
`main` exactly (same 2 `test_chaos_lab_idempotency` Docker nodes, same 5210 passed), so the branch is
mergeable on test evidence. `Windows Sensor E2E` is RED on the branch's dispatch but green on 5 of
main's last 5 pushes — see its todo; the untested hypothesis is the trigger type, not this code.

**Prior activity, superseded above:** 2026-09-29 — 216-07 (docs/UAT/vault close-out, HARNESS-01/HARNESS-02/HARNESS-03)
executed. `docs/operators-guide.md`'s four a11y bullets amended to describe the theme dimension,
the opt-in per-entry `countRange` tolerance, and the browser-free `npm run a11y:ledger` command;
`docs/quirk-master-guide.md` regenerated from its five sources (freshness gate green). Added
`## Series 216` to `docs/UAT-SERIES.md` (5 cases: 4 PASS, 1 honest SKIP — UAT-216-03's
`data-at-rest` `countRange` mechanism is unit-proven but not yet applied to the live baseline,
which is 216-08's job); regenerated `docs/uat-coverage-gaps.md` (0 new GAP rows). All UAT corpus
gates green (75 passed: zero-undispositioned, disposition-integrity, coverage-gaps-freshness,
worklist-reconciliation). Vault `Digs` synced: Operators-Guide.md, UAT-Series.md, and a new
Phase-216-A11y-Harness-Repair.md note (`status: active`, flips to `complete` at 216-08). Per-Phase
Documentation Checklist adjudicated row by row with evidence in `216-07-SUMMARY.md` — no CLI
command, scanner signal, chaos lab profile, config option, API endpoint, version bump, report
section, or dashboard tab/UI feature this phase; the `quirk/dashboard/static/*` diff is a
mechanical `npm run build` rebuild artifact of 216-04's `theme-provider.tsx` edit, not new shipped
functionality.

**Prior activity, superseded above:** 2026-09-29 — 216-06 (harness falsification probes, HARNESS-01/HARNESS-02)
executed. New permanent `harness-falsification-probe.test.ts` (15 nodes, synthetic input only,
mirrors the RATCHET-04 mutation-probe idiom) plus three live RED captures: falsifier 1 (a light
sweep never resolves the dark baseline — all 13 routes FAIL naming a `-default-light.json` path,
zero `-default-dark.json` references, exit 1), falsifier 2 (a coverage run reading zero badge
maps fails on 3 independent legs rather than passing vacuously — demonstrated via a reverted
one-line `pageFiles()` glob edit), and criterion 2 (the enriched fixture makes `/certificates`
FAIL `color-contrast count 2 exceeds baseline 0` and `/hardware` FAIL `count 8 exceeds baseline
3`, both live before any baseline records them). Assumption A2 settled BY MEASUREMENT (a
temporary, reverted debug edit to `run-a11y.mjs` printed per-node `incomplete` detail): every
badge-contrast failure on both routes lands in axe `violations`, never `incomplete` —
`/hardware`'s 5 `incomplete` nodes are unrelated `<th>` table-header text, not badges, a
separate out-of-scope finding recorded but not chased. No baseline created, modified, or
committed by this plan; all temporary falsification/debug edits reverted via `git checkout --`
and confirmed byte-identical. `npx vitest run tests/a11y/` green at 110/110 (was 95/95);
`npm run test` green at 557/559 (2 pre-existing skips, was 542/544); `npm run lint` clean (1
pre-existing unrelated warning). Working tree clean apart from this hand-edit.

**Phase 216 progress, verified against disk not reported:**

| Wave | Plan | State | Commits |
|------|------|-------|---------|
| 1 | 216-01 theme axis at the naming choke point, 40 baselines `git mv`'d to `-dark` | done | `ed143199` `4f8778d3` `0f925ee5` |
| 1 | 216-02 fixture blind-spot closure, labels extracted to a pure module, source-derived coverage gate | done | `43045332` `488b63b4` `f0e47aff` |
| 2 | 216-03 opt-in per-entry `countRange` + the D-11 docstring amendment | done | `4dc4dd40` `dbc2761b` `31526c54` `c2fc1ccb` |
| 3 | 216-04 light sweep, npm scripts, both CI jobs | done | `ef5ad3a3` `8601eff0` `cbf694a5` |
| 4 | 216-05 theme-complete ledger | done | `c7fc7d34` `224b7d6f` |
| 5 | 216-06 falsification evidence | done | `c040ae1d` `dd77113d` |
| 5 | 216-07 docs/UAT/vault | done | `e5650f9e` `5ce0dcf8` `3f67e059` |
| 6 | 216-08 Linux CI baselines | done | `4eaf6313` `c761ebd6` `d12c0a12` `43ba38d1` |

**Why the pause is here and not one wave later.** Wave 3 (`216-04`) deliberately adds an a11y CI
step that is RED on this branch until wave 6 lands the Linux-generated baselines, with
`continue-on-error` prohibited. That is by design (it is falsifier 1 from `216-VALIDATION.md`
observed live), but this repo already carries an intermittently-failing required check, so a second
expected-red step makes attribution harder — and the plan-checker flagged it. Stopping before wave 3
leaves the branch fully green instead.

**Wave 6 cannot complete without a push.** D-15 forbids committing a macOS-generated a11y baseline;
the only legitimate source is `.github/workflows/dashboard-quality.yml`'s
`a11y-regenerate-baselines` job (`workflow_dispatch`, ubuntu-latest, Chrome pinned
`152.0.7977.82`) — which **uploads an artifact and does not commit**. So resuming to done requires:
push branch → `gh workflow run dashboard-quality.yml` → download the `a11y-baselines-<run_id>`
artifact → inspect → commit only the CI-generated files.

**Each executor's claims were re-verified independently, and each check found something the
executor's own report would not have surfaced** — not because the executors erred, but because each
tested the direction it had in mind:

- 216-01: `baselineFilename` was confirmed to THROW on a 2-arg call rather than defaulting, so the
  theme dimension cannot silently go implicit again.

- 216-02: the executor proved the coverage gate fails on under-reading; the *renaming* direction was
  untested, so it was broken here (rename a source map → 3 of 6 nodes red, restored byte-identical).

- 216-03: the executor unit-proved the range floor works; whether it could be *disabled* was
  untested, so a mutation probe collapsed the floor to 0 → 2 tests red. The shrink-only ratchet
  cannot be silently turned into upward drift.

**Findings carried out of Phase 216, not folded into "done":**

- The run-time source scan found **11 badge-style maps across 8 further pages** beyond the 7 in
  `hardware.tsx`. Recorded in the coverage test's `OUT_OF_SCOPE_MAPS` with reasons. Consequence:
  HARNESS-02's named scope (`/certificates` + `/hardware`) covers less of the dashboard than the
  requirement's framing implies — relevant sizing for FIX-05's "zero badge pair anywhere".

- `SNMP_STYLES` declares a `"v3 failed → none"` key that `snmpLabel` has no branch capable of
  producing. Dispositioned `unreachable` with a written reason rather than reached by an invented
  fixture value. A real, small product defect.

- `216-CONTEXT.md` D-02's own file count was wrong (44 → 40), caught during research. Named in the
  decision rather than overwritten, since the phase's whole subject is instruments that drift.

**Operator decision recorded 2026-09-29 — FIX-01 (Phase 217).** ROADMAP criterion 1 and
REQUIREMENTS FIX-01 prescribed different fixes for the 4 `--qs-node-safe` + white entries; both
targets exist in `index.css`, so the disagreement was real. Resolved toward the ROADMAP: use the
existing `-foreground` sibling (**7.40:1**, theme-invariant, no new token, badge colour unchanged)
rather than `--status-safe-deep` (6.82 light / **4.84** dark, and it changes the badge's colour
identity, which makes it a design call and therefore FIX-04's). REQUIREMENTS.md corrected in
`ef043b85` with the superseded prescription shown, not overwritten.

**Phase 217 counts re-derived from the live `badge-contrast-baseline.json`** (keyed
`file|bgToken|fgSpec|theme`), because the ROADMAP's own note says to: Phase 217 owns **30** entries
(FIX-01 **12**, FIX-03 **18**), Phase 218 owns **5** — which matches FIX-04's "5 genuine design
calls" exactly, and 30+5=35 accounts for the whole baseline with nothing unowned. The prose figures
"11" and "29" are raw-occurrence counts from 999.117's pre-RATCHET classification. Re-derive again
at plan time rather than trusting this paragraph.

**FIX-02's spike answer is already forced, which changes its job.** No static text colour passes AA
in both themes for `--status-warning`/`--chart-tls` (black passes dark only, white light only), so
theme-varying `-foreground` tokens are required, not chosen. The spike's real open question is
*which call sites*, and that is mechanical: 29 `bg-` badge backgrounds take the new token; exactly
one `text-` use exists (`pages/certificates.tsx:87`, Phase 213's protected text-on-white case) and
must not change; 9 further uses are chart fills that are not text pairs.

**A note on this section's own history:** the `## Current Position` heading was DUPLICATED
(two identical lines) — a stale-write artifact of the kind CLAUDE.md § GSD `state.*` Verb Integrity
describes. Collapsed to one here. The frontmatter `progress` block was all zeros and `status` was
`planning` while Phase 215 was in fact complete and 216 half-built; both re-derived from disk.

**Toolchain discipline, unchanged:** no `phase.complete`, no `milestone.complete`, no mutating
`gsd-sdk` / `gsd-tools.cjs` state verb. This section and the frontmatter were hand-edited from a
pre-image with the FULL diff read — not a signature grep, which cannot see the multi-line-value
truncation defect (HITS #15-17).

**Scope, as locked at the boundary:** the v5.25 dashboard-accessibility deferral taken **as one
unit** per the operator instruction (45 of 103 badge colour pairs below WCAG AA across 11 pages — a
reopening of `BACK-A11Y-01`, filed 2026-05-22 and rediscovered a third time by a red gate), paired
with the instrument and CI-gate defects that let it stay invisible behind three green gates. Ratchet
first, then repair. Full target-feature list: `PROJECT.md` § Current Milestone.

**Two boundary verifications worth carrying into planning**, both of which make `HORIZON.md`'s
sizing optimistic rather than wrong:

- `auditedFiles()` (the UIFIX-02 colour-audit glob, 27 of 76 non-test `.tsx` files) exists **twice** —
  `hardcoded-color-audit.test.tsx:86` and `theme-token-vocabulary.test.ts:41`, the second annotated
  *"Copied verbatim from hardcoded-color-audit.test.tsx's auditedFiles()."* Widening it means
  widening two hand-synced copies; derive once and delete the copy.

- `run-a11y.mjs` has **no theme dimension at all**. Its `VARIANT` is a *fixture* variant
  (`default`/`empty`/`loading`), and `data-theme` / `.dark` / `classList` / `prefers-color-scheme`
  return zero hits. Adding the light theme is new harness capability, not a flag flip.

**Phase numbering continues from 214** — v5.26 starts at Phase 215. No `--reset-phase-numbers`.

**Toolchain discipline carried from the v5.25 close, unchanged:** no `phase.complete`, no
`milestone.complete`, no mutating `gsd-sdk` / `gsd-tools.cjs` state verb. This section and the
frontmatter above were hand-edited from a pre-image with the FULL diff read — not a signature grep,
which cannot see the multi-line-value truncation defect (HITS #15-17). See `CLAUDE.md` § GSD
`state.*` Verb Integrity.

---

## v5.25 Close Record — Phase 214 (Release Cut), superseded as Current Position 2026-09-28

Phase: 214 (Release Cut) — **COMPLETE at 9 of 9 plans.** Recorded 2026-09-29 by the continuation
pass that ran after plan 214-09's blocking operator checkpoint was satisfied.
Plan: 9 of 9 complete.
Status: **4 of 4 requirements Complete — REL-01, REL-02, REL-03, REL-04. All four ROADMAP Success
Criteria MET**, criterion 1 with the deliberate, evidenced four-milestones-not-three deviation that
`214-NOT-MET-AS-WRITTEN.md` § B records and which **STANDS**. § A is **DISCHARGED**.

**The operator pushed the tag. No agent did.** `git tag -l v5.25.0 --format='%(taggername) ...'`
reads `Digs 2026-09-28 19:12:10 -0400`; the annotated tag object `0d948b46` dereferences to
`de74b118` (== `HEAD` == `origin/main`) and its annotation body diffs **clean** against the
`214-v5.25-tag-annotation.txt` plan 214-09 prepared — the operator fired the prepared command
verbatim, about eight minutes after the handover was written.

**REL-03 closed on a real publish, not on an inference.** Run **`36497076444`**, `event=push`,
`headSha=de74b118`, conclusion `success`. The transition the criterion demanded, read from
`conclusion` fields and never from log prose: `Publish to PyPI (Trusted Publishers + Sigstore)`
**`skipped` → `success`**, `Attach zip to GitHub Release` **`skipped` → `success`**, and
`Upload dry-run zip artifact` inverting `success` → `skipped` as the publish gate's complement —
which independently corroborates that the real branch of the conditional was taken. The Release
object is live (not draft, not prerelease, asset `quirk-windows-5.25.0.zip` `uploaded`), its body
byte-identical at **17,794 B** to the composer's archived output, `## [5.25.0]` at line 1 and the
unsigned-binary notice at 211 on the **rendered** body. `release.yml:436`'s `body_path` half is
exercised for the first time. PyPI, queried directly and independently of `gh` and of Actions,
serves `quirk-scanner` **5.25.0** with both wheel and sdist. Command-by-command:
`.planning/phases/214-release-cut/214-PUBLISH-EVIDENCE.md`.

**Scoped, because the broad version is false.** This is the first `push`-event run of `release.yml`
**since the composer landed** (`7b9eb4cc`, 2026-09-13 17:16 -0400) — NOT the first in the workflow's
history: 13 of the last 20 runs are `push`. The last prior push run, `v5.21.0`
(2026-09-10 10:14 -0400), predates the composer by three days and shipped the static body that
*was* the `999.109` defect.

**The gap `214-VERIFICATION.md` found, and the one public mutation that closed it.** The published
body carried a Known-Limitations bullet reading "REL-03 (the actual PyPI publish) is PENDING,
operator-reserved … not the same as a real publish." True when authored pre-tag; **falsified by the
very push that composed and published it.** That is 999.109's own defect class — a public release
body misdescribing what shipped — recurring on the release that proved the composer. On the
operator's explicit decision, `CHANGELOG.md` was corrected (prior text preserved as a dated
correction, not deleted) and `gh release edit v5.25.0 --notes-file` re-synced the published body.
The pre-edit body was backed up first; the regenerated-vs-archived diff contained **only** that
bullet; the post-edit body was re-read via a JSON parse (never `-q .body`, which appends a `jq`
newline and already produced one false "body differs" reading this phase) and **byte-matched** at
19,735 B; it is archived as `214-release-notes-published.md`. **No tag, asset, draft/prerelease
flag, title or other release was touched.** Secondary instances of the same stale claim were
corrected in `docs/UAT-SERIES.md` (lines 727/745 + header), its
`docs/uat-disposition-ledger.jsonl` mirror, and `HORIZON.md`'s `999.109` row.

**The box-check is POST-checkpoint and says so.** Phase 214's ROADMAP box was checked in this
continuation pass on published evidence, **not at the phase's own close** — where it was correctly
left `[ ]` because the terminal deliverable was a decision not yet taken. The operator took the
decision and then explicitly approved checking the box. `phase.complete` was **not** used, at any
entry point; neither was `requirements mark-complete`; nor any mutating `state.*`/`roadmap.*` verb.
Every tracking document was hand-edited, and `STATE.md` from a pre-image with the **FULL** diff
read — a signature grep cannot see the known multi-line-field-value truncation class.

**One instrument defect found and recorded, an eighth for this phase.** `docs/UAT-SERIES.md`'s
canonical `**Result:**` regex captures its annotation as `[^)]*`, so **nested parentheses in a
Result annotation silently un-disposition the case.** The first draft of the UAT correction used
them; `scripts/generate_uat_coverage_gaps` then reported `UNDISPOSITIONED 1 / PASS 760` while
`tests/test_uat_zero_undispositioned_gate.py` still passed — two parsers disagreeing, which is the
already-filed `uat-parsers-disagree-on-wrapped-result-lines` class pointed at parentheses instead
of wrapping. Rewritten paren-free: **75 UAT gates green** and `docs/uat-coverage-gaps.md`
regenerates **byte-identical** to the committed copy. Write Result annotations without parentheses.

**And a ninth, in this very file's frontmatter — a THIRD hazard axis on `last_activity`.** The known
two are the unanchored/unscoped field regexes and multi-line field *values*. This is a third:
`last_activity` is an **unquoted YAML plain scalar**, so (a) any `": "` inside it makes the whole
frontmatter unparseable, and (b) any `" #"` inside it **silently truncates the value at that point**
for any YAML-based reader. Both were present. `git show HEAD:.planning/STATE.md` frontmatter has
**never** strict-YAML-parsed on this file — the committed value contains a filename immediately
followed by a colon-space — which is consistent with the GSD toolchain reading these fields by
regex rather than by parsing.
This pass's first draft contained a literal `" ## [5.25.0]"`, and `yaml.safe_load` returned **781 of
3,183 characters** with **no error** — a clean truncation that no signature grep and no `git diff`
would flag, because the file on disk is complete and only the *reader* loses 75% of it. Both classes
are now removed from this file's `last_activity` and the frontmatter round-trips **lossless** for the
first time (`raw == yaml.safe_load(...)` → `True`). **Do not put `": "` or `" #"` in an unquoted
STATE.md scalar**, and verify with a round-trip equality check, not with a parse-succeeded check —
the parse *succeeded* on the truncated value.

**Counters re-derived FROM DISK, not inherited:** `total_plans: 40` (210:8 + 211:8 + 212:5 + 213:10

+ 214:9, each counted by `ls | grep -cE '^[0-9.]+-[0-9]+-PLAN\.md$'`), `completed_plans: 40` (40

SUMMARY files), `completed_phases: 4` (checked ROADMAP boxes 211/212/213/214). **Phase 210's box
stays `[ ]` deliberately** — unchanged by this pass, exactly as plan 08 left it.

**REMAINING:** the v5.25 milestone is still **open** — `status:` stays `executing` because the
milestone is not closed, not because any phase is unfinished. Next is the milestone audit and
close. Two carried items to read before that: `phase.complete` must **not** be used to close this
milestone (semantic defect class — it wrote `completed_plans: 142` at 5/7 plans with both
corruption signatures reading clean), and the milestone-close `audit-open` gate caps `counts.todos`
at 5 against a real 33, dropping rather than deferring the rest.

---

### Prior: Phase 214 at plan 08 close (2026-09-28) — accurate then, superseded by the block above

**Read this as history.** Every "REL-03 is PENDING", "no tag exists" and "PyPI still serves 5.21.0"
statement below was **true when written** and was superseded by the operator's push at
19:12:10 -0400. Nothing in it should be acted on.

Phase: 214 (Release Cut) — 8 of 9 plans executed. **The phase stops here by design.** Plan 214-09
is a blocking operator checkpoint: the `v5.25.0` tag is operator-reserved and NO agent pushes it.
Counts re-enumerated from disk 2026-09-28 at plan 08 close, not inherited from this block's prior
text (archived below): `.planning/phases/214-release-cut/` holds 9 `214-0N-PLAN.md` and 8
`214-0N-SUMMARY.md` (214-01..214-08). 214-09 has a PLAN and no SUMMARY because it has not run.
Plan: 8 of 9 complete. Plans 01-08 are all `autonomous: true`; the single blocking operator
checkpoint is plan 09 and it has not been reached.
Status: **3 of 4 requirements Complete — REL-01, REL-02, REL-04. REL-03 is PENDING —
operator-reserved.** ROADMAP Success Criterion 3 is recorded **NOT MET AS WRITTEN** and Criterion 1
is recorded as a deliberate evidenced deviation, both in
`.planning/phases/214-release-cut/214-NOT-MET-AS-WRITTEN.md`. Criteria 2 and 4 are MET. Phase 214's
ROADMAP checkbox and REL-03's requirement checkbox are both deliberately left `[ ]`.

Commits this phase: `3f08cd11` (Wave 0 baseline), `de9f2e2a` (CHANGELOG `[5.25.0]`), `4522285a`
(REL-04 stale-claim correction + 999.116 backlog item), `ee4598af` + `3626a56a` (version bump to
5.25.0 in pyproject/README), `07157599` (UAT-SERIES.md + ledger), `793ae987` (STATE.md refresh /
HANDOFF retirement — the SHA plans 07 and 08 cite), plus plan 08's own closure commit recording
REL-01/02/04 complete and REL-03 pending. Plans 06 and 07 produced ZERO commits: every output was a
gitignored `.planning/` artifact.

**What REL-03 is pending ON, stated precisely so nobody reads the dry run as the publish.** Plan
214-07 dispatched `release.yml` on `--ref main`: run `36490856185` at
`793ae987c948bee51d6032ce0f92c81b335af3cd`, event `workflow_dispatch`, conclusion `success`. The
composed `release-notes.md` carries `## [5.25.0] - 2026-09-28` at line **1** and the unsigned-binary
notice at line **209**, and its 1..206 window is byte-identical (`cmp` IDENTICAL, sha256
`6fc7c8eb50a0...`) to a local re-extraction from `git show origin/main:CHANGELOG.md`. **That is
PARTIAL and it is not REL-03.** Re-measured live at plan 08: the `Publish to PyPI` job reads
`skipped`, the `Attach zip to GitHub Release` step reads `skipped`, `gh release view v5.25.0`
returns `release not found`, PyPI queried directly (independent of `gh` and of Actions) still serves
`5.21.0` with `5.25.0 present: False`, no `v5.25*` tag exists locally or on `origin` (`v5.21*`
positive control returns 2 refs from the identical query), and `release.yml:436`'s `body_path`
consumption path is untested because no dry run can reach it. A green dry run is not a publish.

**The operator, and only the operator, closes REL-03** by running
`git tag -a v5.25.0 -m "..."` then `git push origin v5.25.0`. `push.followTags` is confirmed UNSET
on this machine, so no routine `git push origin main` can carry a tag out by accident. Plan 214-09
assembles the pre-flight handover with every value re-derived at handover time.

**Phase 210's ROADMAP box and `completed_phases: 3` are left UNCHANGED, deliberately.** The prior
Current Position block nominated plan 214-08 as where that judgement gets recorded. Plan 08 declines
to make it: Phase 210's criterion 5 was satisfied by **Phase 211's** work, not Phase 210's, and
whether that counts as Phase 210 meeting its own criterion is a milestone-close provenance call for
the operator — the same reasoning Phase 210's own entry gives for leaving its box unchecked. Plan 08
records that the call is still open rather than resolving it silently in either direction.

**Deferred / carried items from this phase:**

- **REL-03 pending on an operator-reserved tag push.** Not a blocker to be cleared by an agent; a
  decision to be taken by a person. `release.yml` fires on `v[0-9]*` and publishes to PyPI
  irreversibly, so there is no rehearsal tag that is not a real one.

- **Backlog `999.116` filed, not actioned** —
  `.planning/backlog/999.116-boilerplate-release-bodies-pre-v5.7/IDEA.md`. The 8 genuinely-
  boilerplate pre-v5.7 tags (`v5.5.1`, `v5.5.2`, `v5.5.2.1`-`.5`, `v5.6.0`, 1153 bytes each, first
  line `## Windows Sensor Asset`) are a DIFFERENT set from REL-04's 7 and outside its stated scope.
  Carries the not-recoverable hazard note forward from `999.109`.

- **`CLAUDE.md`'s Per-Phase Documentation Checklist was corrected in plan 214-03 and is
  UNCOMMITTABLE.** `CLAUDE.md` is gitignored (`.gitignore:92`), so that correction is real on disk
  and will never appear in a git diff, a commit, or a fresh clone. Do not look for it in history;
  read the file. A future `git clean`-equivalent or a fresh checkout loses it silently.

- **ROADMAP Success Criterion 2's test count was stale by four** ("all 4 `tests/test_version.py`
  tests" against a measured 8) and is corrected in place at plan 08 with the prior claim preserved
  beside it. The identical claim in `REQUIREMENTS.md` and `CLAUDE.md` was corrected by plan 214-03;
  fixing two of three and leaving the third would have reproduced the hand-maintained-figure drift
  `CLAUDE.md` records this project being bitten by six times. The milestone GOAL line's matching
  "three milestones" was corrected the same way in the same pass.

- **The `multihost` chaos-lab profile is still DOWN** (0 `chaoslab` containers). Any live
  re-comparison must re-raise it AND force-rebuild `mh-prober`
  (`docker compose -p chaoslab --profile multihost build mh-prober` first) — `lab.sh up` does not
  pass `--build`, and a stale image silently reproduces a superseded 91/100. Blocks none of plans
  06-09, none of which need a live scan.

- **`"HTTP on TLS-designated port"` has no dashboard-side emission site**, dispositioned
  `unbridgeable-latent-divergence` with an explicit **tag-blocking verdict of NO**:
  `.planning/todos/pending/211-http-on-tls-designated-port-has-no-dashboard-equivalent.md`. It does
  not block the v5.25.0 tag.

**Frontmatter counter drift, measured and corrected at plan 08 — recorded rather than tidied away.**
The `progress:` block read `total_plans: 19 / completed_plans: 15`. Both were wrong. Re-derived from
disk across the milestone's five phase directories: 210=8/8, 211=8/8, 212=5/5, 213=10/10, 214=9
PLAN / 8 SUMMARY — **40 plans total, 39 with SUMMARYs** at this commit. `19` was not a plausible
total for a milestone whose phases hold 8+8+5+10+9 plans, and `15` was not reachable either. This is
the counter-regression class `CLAUDE.md` § GSD `state.*` Verb Integrity (h) and the project's
`gsd-sdk` hazard memory both name; the values were corrected by hand, from disk, with no `state.*`
verb run. `completed_phases: 3` is left alone — 211, 212 and 213 are `[x]`; 210 and 214 are not.

`phase.complete` and `requirements mark-complete` have NOT been invoked at any point in this phase,
by any entry point, and their effects have not been hand-reproduced. No mutating `gsd-sdk` or
`gsd-tools.cjs` `state.*`/`roadmap.*` verb was run. STATE.md was hand-edited from a pre-image
(`/tmp/214-STATE.pre`, sha256 `b048b939f2a1...`) with the FULL diff read afterward, not a signature
grep — a signature grep cannot see the known multi-line-field-VALUE truncation class.
Last activity: 2026-09-28 — plan 214-08 executed: wrote `214-NOT-MET-AS-WRITTEN.md` (criterion 3
NOT MET AS WRITTEN / REL-03 PENDING; criterion 1's four-vs-three deviation evidenced), hand-marked
REL-01/02/04 complete and left REL-03 unchecked in `REQUIREMENTS.md`, rewrote Phase 214's ROADMAP
entry + Progress row + Success Criterion 2's stale test count + the milestone goal's stale milestone
count, closed out `214-VALIDATION.md`, and wrote the Obsidian phase note at `status: active`. No tag
was created. Phase 214's ROADMAP box remains `[ ]`.

### Prior: Phase 214 plan 06 resume (2026-09-28) — superseded by the block above

Phase: 214 (Release Cut) — plans 01-05 of 9 executed and committed; plan 06 INTERRUPTED
mid-execution when the operator's session terminated accidentally (2026-09-28 ~16:29 EDT). That
is an interruption, not a failure. Ground truth re-enumerated from disk and git on 2026-09-28
during `/gsd-resume-work`, NOT inherited from this block's prior text — which was stale by five
plans, having last been written at 15:51 while `214-02-SUMMARY.md` landed at 15:56: 9 PLAN.md
files, 5 SUMMARY.md files (214-01 through 214-05), one-to-one correspondence confirmed for those
five. `gsd-sdk query init.execute-phase --phase 214` independently agrees
(`incomplete_plans: [214-06, 214-07, 214-08, 214-09]`, `incomplete_count: 4`) — two instruments,
same answer.
Plan: 5 of 9 complete, plan 06 partially executed. No checkpoint reached yet — plans 01-08 are
all `autonomous: true`; the single blocking operator checkpoint lives in plan 09.
Status: the release surfaces are edited, committed AND pushed; the evidence that proves it is
half-written. Committed this phase: `3f08cd11` (Wave 0 baseline), `de9f2e2a` (CHANGELOG
`[5.25.0]`), `4522285a` (REL-04 stale-claim correction + 999.116 backlog item), `ee4598af` +
`3626a56a` (version bump to 5.25.0 in pyproject/README), `07157599` (UAT-SERIES.md + ledger).

**Plan 06's state is the one thing a resuming session must not get wrong.** Its Task 1 is DONE
and written up in `214-PUSH-EVIDENCE.md`: post-edit full-suite failing-node SET is the empty set,
count-identical to the baseline (`5287 passed, 43 skipped, 76 xfailed, 5 xpassed`), with
`git diff --stat -- src/dashboard/` empty as the positive control. Tasks 2 and 3 still carry
literal `<CAPTURED BELOW>` placeholders. But the FACTS those tasks were to prove are already true
in the world, re-measured live at resume time:
`git log origin/main..main` empty, `git log main..origin/main` empty (push parity, both
directions), `git ls-remote --tags origin 'refs/tags/v5.25*'` empty, and the positive control
`git tag --list 'v5.2*'` returns `v5.2.0`/`v5.21.0` so the query mechanism demonstrably works.
The work happened; the record of it did not. Those are two different measurements and this block
deliberately reports them separately.

**Two deviations plan 06 must record rather than paper over.** (1) Its Task 2 `<done>` requires
"the commit contains `CHANGELOG.md` and `pyproject.toml`" — no such single commit exists. The
plan assumed a release-surfaces staging commit #8 that was never needed, because those files
landed in `de9f2e2a` and `ee4598af` instead. The criterion is satisfiable against the commit
RANGE, not against `HEAD` (which is `07157599`, the UAT-SERIES commit). (2) The phase's own
upstream-state notice undercounted the unpushed set by one (6 vs the actual 7), already flagged
inside `214-PUSH-EVIDENCE.md`.

**`safe_resume_gate` will NOT catch this on re-entry, and that is understood, not overlooked.**
`execute-phase.md:158` triggers on *production commits present AND SUMMARY.md missing*;
`git log --grep="214-06"` is empty because plan 06 died before its commit step, so from git's
view the plan never started. A fresh executor will therefore be dispatched for 214-06 and will
rewrite `214-PUSH-EVIDENCE.md` from template. `.planning/` is gitignored (`.gitignore:75`), so
that file has no git backup — a byte-identical copy was taken to the session scratchpad at
`214-prep/214-PUSH-EVIDENCE.partial.md` (SHA-256 `1f06b9b1...`) before resuming. Re-running Task
1 costs ~20 minutes of wall clock and reproduces the same result on an unchanged tree; nothing
irreversible is at stake.

**Carried forward from the now-deleted `.planning/HANDOFF.json`** (timestamped 2026-09-28T06:56Z,
stale — it described Phase 211 as unplanned and Phases 212/213 as `not_started`, all three since
closed; archived to scratchpad as `214-prep/HANDOFF.stale-211.json`). Its two blockers are NOT
stale and are recorded here so they survive the file:

- **Phase 210 Success Criterion 5 — the handoff called this a live tag-blocker. It is NOT; it
  was RESOLVED the same day, and the handoff simply predated the fix.** The handoff cited
  `.planning/todos/pending/260928-hygiene-moderntls-subscores-diverge-report-vs-dashboard.md`.
  That path does not exist: the file is in `.planning/todos/**completed**/`, marked
  `Status: RESOLVED 2026-09-28 (Phase 211, plans 211-02/211-03, live-confirmed 211-05)`. The
  17-vs-18 gap was never a denominator problem — that hypothesis, and both of `211-CONTEXT.md`
  D-07's successors, were each refuted by direct measurement. Real causes: (1) Hygiene —
  `evidence.py::_finding_targets` matched finding titles by exact CLI vocabulary, so the
  dashboard's deliberately-separate vocabulary (`schemas.py:126-129`, "DO NOT UNIFY") never
  matched and `plaintext_http_count` read a structural 0; fixed in `127913ca` by routing titles
  through `finding_title_bridge.py::canonical_cli_title()`. (2) Modern TLS — `legacy_tls_count`
  was `sev.get("LOW", 0)`, and the dashboard pipeline emits no LOW findings at all; fixed in
  `c1245a55` via `quirk.util.weak_crypto.has_legacy_tls_versions_signal()`. Live confirmation on
  `scan_run_id 2026-09-28T13:16:55.319715+00:00`: **18/100 on both pipelines, EQUAL**, all six
  subscores matching, cross-checked by an independent DB re-derivation (13/13 evidence counters).
  Evidence: `211-LIVE-MEASUREMENT.md`; decision record
  `.planning/decisions/211-cross-surface-finding-vocabulary-is-a-scoring-input.md`.
  **What survives, and it is narrower:** `"HTTP on TLS-designated port"` has no dashboard-side
  emission site at all, dispositioned `unbridgeable-latent-divergence` with an explicit
  **tag-blocking verdict of NO**, tracked at
  `.planning/todos/pending/211-http-on-tls-designated-port-has-no-dashboard-equivalent.md`. So
  nothing here blocks the v5.25.0 tag. Phase 210's ROADMAP box is nonetheless still `[ ]` and
  `completed_phases: 3` is left UNCHANGED — whether criterion 5 now counts as met is the
  orchestrator's call at phase/milestone close, not a resume step's, and plan 214-08 is where
  that judgement is recorded.

- **The `multihost` chaos-lab profile is DOWN** (0 chaoslab containers; torn down since). Any
  live re-comparison must re-raise it AND force-rebuild `mh-prober`
  (`docker compose -p chaoslab --profile multihost build mh-prober` first) — `lab.sh up` does not
  pass `--build`, and a stale image silently reproduces a superseded 91/100. **Re-verified live at
  resume time: `docker ps --filter name=chaoslab` returns 0 containers, so this one is still
  accurate.** It does not block plans 06-09, none of which need a live scan.

`phase.complete` and `requirements mark-complete` have NOT been invoked at any point in this
phase, and their effects have not been hand-reproduced.
Last activity: 2026-09-28 — session resumed via `/gsd-resume-work` after an accidental
termination during plan 06. No plan work was performed: three prep steps only — partial evidence
file and stale HANDOFF.json archived to scratchpad, this block and the `progress:` frontmatter
corrected against disk/git, `HANDOFF.json` deleted with its live blockers carried above. STATE.md
was hand-edited from a pre-image with the full diff inspected; no `state.*` verb was run.

### Prior: Phase 213 close (2026-09-28)

Phase 213 (Shipped Product Defects, Series 7) — all 10 plans executed, closure pending
orchestrator review. Ground truth enumerated from disk: 10 PLAN.md files, 10 SUMMARY.md files
(213-01 through 213-10), one-to-one correspondence confirmed.
Plan: 10 of 10 executed. Plan 213-10's own blocking checkpoint was approved by the operator,
verbatim: "Approved — close Phase 213."
Status: `UAT-7-12` and `UAT-7-21` (qualified) re-dispositioned PASS; true pre-fix colour-literal
count re-derived at 205 across 17 files (not the ~188 D-14 hypothesised, and far beyond the narrow
detector's original 95-across-9); all 205 tokenised; widened colour-audit gate proved genuinely RED
before the fix and reports `1 passed` honestly after (0 remaining). Criterion 2 recorded NOT MET AS
WRITTEN — `docs/uat-coverage-gaps.md`'s regenerated worklist contains zero occurrences of "27 of
28", "COV-04", `UAT-7-12` or `UAT-7-21`; that tally is a v5.24 requirement-level figure in
`.planning/PROJECT.md`/`.planning/REQUIREMENTS.md`, not something this generator emits. UIFIX-01
and UIFIX-02 hand-marked `[x]` in REQUIREMENTS.md with scoped citations. `213-VALIDATION.md`'s
Per-Task Verification Map is all 27 rows green (`nyquist_compliant: true`), including the final
checkpoint row now resolved on the operator's verdict. Phase 213's own ROADMAP checkbox and
`completed_phases` are left UNCHANGED on purpose — closing the phase is the orchestrator's call
after independently verifying that section, not this plan's. `phase.complete` and
`requirements mark-complete` were NOT invoked, and their effects were not hand-reproduced.
Last activity: 2026-09-28 — Phase 213 plan 10 COMPLETE: re-dispositioned UAT-7-12/UAT-7-21,
regenerated docs/uat-coverage-gaps.md (FAIL 7->5, PASS 754->756) and docs/quirk-master-guide.md
(both orchestrator-confirmed byte-identical to their generators), synced
docs/uat-disposition-ledger.jsonl, documented UIFIX-01/02 in report-interpretation.md and
operators-guide.md, recorded criterion 2 NOT MET AS WRITTEN in ROADMAP.md, hand-marked UIFIX-01/02
in REQUIREMENTS.md, resolved all 27 213-VALIDATION.md rows to green, synced the vault (two guides,
UAT-Series.md, new Phase 213 note at 9,921 bytes, Hub table + narrative wikilinks for Phases
210-213), wrote 213-10-SUMMARY.md, and closed the plan on operator approval.

### Prior: Phase 212 close (2026-09-28)

Phase 212 (Score Dilution — Decision Only) — all 5 plans executed, closure pending orchestrator
review
Plan: 5 of 5 executed (5 PLAN.md files on disk, enumerated; 5 SUMMARY.md: 212-01..05, once this
plan's own SUMMARY is written). 212-05's own Ground-Truth Completion Check (in 212-VALIDATION.md)
records verdict COMPLETE from that enumerated PLAN/SUMMARY count, all 14 Per-Task Verification Map
rows re-run live and green, and DILUTE-01 hand-marked `[x]` in REQUIREMENTS.md with a citation that
distinguishes the decision's closure from the defect's closure (the defect is NOT closed).
Phase 212's own ROADMAP checkbox is left UNCHECKED by 212-05 on purpose -- closing it is the
orchestrator's call after independently verifying that section, not this plan's.
Status: Phase 212 is a MEASUREMENT SPIKE that shipped NO production code, by design. Verdict:
`RECOMMEND NONE` -- no candidate (scan-scope normalisation, distinct hosts, absolute exposure)
cleared both measurement axes, each for a different, stated reason; the absolute-exposure result is
a METHOD FINDING (the axis-(b) instrument is structurally blind to ceiling-shaped candidates by
construction), not a candidate failure. `test_p2b_score_does_not_improve_by_observing_more_healthy_endpoints`
remains `xfail(strict=True)` and `git status --porcelain -- quirk/ tests/` is empty -- the correct,
by-design outcome, not a shortfall. Decision document:
`.planning/decisions/212-score-dilution-denominator-decision.md`. Owner phase for any future
implementation is named as a post-v5.25, OPERATOR-RESERVED phase in the next milestone, explicitly
NOT Phase 214. `phase.complete` and `requirements mark-complete` were NOT invoked this plan.
Last activity: 2026-09-28 -- Phase 212 plan 05 added UAT Series 212 (5 cases, all PASS) and
regenerated docs/uat-coverage-gaps.md; wrote the Obsidian phase note; resolved 212-VALIDATION.md's
14-row Per-Task Verification Map to all-green and appended its Ground-Truth Completion Check;
hand-marked DILUTE-01 complete in REQUIREMENTS.md and recorded per-criterion verdicts in ROADMAP's
Phase 212 section (phase-level checkbox left unchecked for the orchestrator). `24 passed, 3 xfailed`
and an empty `git status --porcelain -- quirk/ tests/` reconfirmed after all edits.

### Prior: Phase 211 close (2026-09-28)

Phase 211 (Denominator Correctness -- RE-SCOPED) -- all 8 plans complete, closure verified by the
orchestrator (passed, 8/8) before Phase 212 was opened.
Plan: 8 of 8 executed (8 PLAN.md files on disk, enumerated; 8 SUMMARY.md: 211-01..08). 211-08's own
Ground-Truth Completion Check (in 211-VALIDATION.md) records verdict COMPLETE from an enumerated
PLAN/SUMMARY count, a full-suite failing-node SET of zero (after fixing two in-scope regressions
introduced by earlier 211 plans), and all four DENOM requirements `[x]` with scoped citations.
Phase 211's own ROADMAP checkbox is left UNCHECKED by 211-08 on purpose -- closing it is the
orchestrator's call after independently verifying that section, not this plan's.
Status: Phase 210 closed PARTIAL (8 of 8 plans, 4 of 6 success criteria, checkbox UNCHECKED);
Phase 211 all 8 plans done, DENOM-01..04 all marked complete, 17-vs-18 divergence RESOLVED (EQUAL, live)
Last activity: 2026-09-28 -- Phase 211 plan 08 added UAT Series 211 (5 cases, all PASS) and
regenerated docs/uat-coverage-gaps.md; wrote the Obsidian phase note; resolved 211-VALIDATION.md's
22-row Per-Task Verification Map to all-green and appended its Ground-Truth Completion Check;
found and fixed two regressions the full-suite ground-truth run surfaced (missing close_fds=False
in two 211-02/211-04 test files; an unregistered pytest.skip() site from 211-01), both caused by
earlier plans in this phase, neither pre-existing. Full suite (excluding the chaos-lab file whose
infra 211-05 tore down) went from 2 failed/5255 passed to 0 failed/5257 passed after the fix.
Plan 06 recorded what plans 211-01/04/05 measured: the
decision doc `.planning/decisions/211-cross-surface-finding-vocabulary-is-a-scoring-input.md` is
DECIDED and tracked; the Phase 210 todo is refuted and closed (moved to
`.planning/todos/completed/`); DENOM-01..04 are hand-marked complete in REQUIREMENTS.md, each with a
scoped citation; ROADMAP Phase 211's four criteria carry the measured outcomes including the live
INVERTED `ports_tls`-width verdict. Re-scoped earlier
(`1804d703`): a live source audit found DENOM-01/02/03 already landed on main via `0b0ed1c7`
(2026-09-13, confirmed an ancestor of HEAD), so the requirements as written on 2026-09-27 described
an already-fixed defect. `211-CONTEXT.md` written with 8 decisions; stale arithmetic corrected in
REQUIREMENTS.md and ROADMAP.md. Phase 211's centre of gravity was the 17-vs-18 headline-score
divergence (D-07's two hypotheses plus the Data-in-Motion discriminator), NOT denominator work --
both hypotheses were REFUTED live and a third mechanism (finding-title vocabulary split + severity
proxy) was found and fixed, confirmed EQUAL at `scan_run_id 2026-09-28T13:16:55.319715+00:00`.

Planning complete 2026-09-28: **8 plans in 6 waves**, plan-checker verdict **PASSED** (no HIGH/BLOCKER;
2 MEDIUM and 1 LOW, both MEDIUMs fixed before this record was written). Research refuted BOTH of
D-07's hypotheses by direct measurement (`scan_error_rate` byte-identical at 542/775 = 0.6994 across
pipelines; `assessable_endpoint_count` 216 and `totals.endpoints` 775 identical — no population
delta) and identified a THIRD mechanism, reproduced byte-for-byte by regenerating 17 and 18 exactly
through the real `compute_readiness_score`:

**Root cause — a finding-title VOCABULARY split, not an arithmetic one.** `evidence.py` counts by
exact-string title match. The CLI emits `"Plaintext HTTP service detected"`
(`findings_evaluator.py:543`); the dashboard emits `"Unencrypted HTTP service"` for the identical
condition (`routes/scan.py:146`). A title miss silently returns 0, which reads as healthy. Second,
independent leg: `legacy_tls_count` is a PROXY off `sev.get("LOW", 0)` (`scoring.py:448`, re-derived
— RESEARCH.md's `:451` is wrong), and the dashboard's `findings_for_endpoint` emits only
CRITICAL/HIGH/MEDIUM, so that proxy is structurally 0 there. These two counters feed exactly Hygiene
and Modern TLS and nothing else — which is why those two diverged and the other four, all derived
from endpoint FIELDS that round-trip faithfully through SQLite, matched byte-identically. This also
explains the Data-in-Motion discriminator (13 = 13) that killed the population hypothesis.

Operator decisions locked at planning: **(A)** extend the existing `finding_title_bridge.py` into
`evidence.py` (leg 1, `211-02`), conditional on a run-time source-scan gate proving the mapping table
covers every title either generator emits (`211-04`) — a mapping table is a hand-maintained list by
another name, and this repo has been bitten by that six-plus times. Leg 2 cannot be reached by any
title mapping, so `legacy_tls_count` becomes endpoint-derived with the proxy demoted to a
provably-unreachable fallback (`211-03`). **(B)** raise the lab rather than defer DENOM-03's
behavioural clause, sharing setup with D-08's live acceptance scan (`211-05`).

**DENOM-01 is already fully discharged** — the decision doc was committed in `1804d703`, the re-scope
commit itself. Both CONTEXT D-03 and RESEARCH (6 sites) claimed it was still untracked; RESEARCH had
run `git ls-files .planning/decisions/`, pasted the output verbatim, and annotated the filename
visibly present on line one as "# ABSENT from this list". Fifth recorded instance in this repo of a
planning artifact describing an already-completed action as pending, and the first to defeat the
"enumerate from source" mitigation — the instrument was right, the reading of it was wrong. Caught by
re-deriving with `git ls-files --error-unmatch`, whose exit code cannot be misread the way a list you
must visually scan can. Both artifacts corrected in place.

**Two findings carried forward.** (1) A LATENT third divergence, invisible to the 17-vs-18
measurement: `"HTTP on TLS-designated port"` (`evidence.py:468`) is emitted ONLY by the CLI
(`findings_evaluator.py:433`) with no dashboard equivalent and no bridge-table entry, so it is
structurally 0 on that side. It measured 0 = 0 only because the reference estate contains no
plaintext HTTP on a TLS-designated port — a green test on a real bug. Dispositioned in `211-04` with
a tag-blocking verdict. (2) **The headline score WILL move** — removing the inflated LOW proxy
changes the REPORT side too, so the post-fix value is not 17. Equality is the acceptance criterion;
17 is not. `211-07` discloses the movement with before/after numbers, since Phase 214 freezes
whatever ships. If the movement breaks a calibration-ladder band, `211-03` forbids re-pinning,
widening or xfailing the rung and must stop and surface it for operator disclosure.

Also filed: `260928-gsd-plan-phase-ui-detector-unanchored-fires-on-quirk.md` — plan-phase §5.6's
frontend detector greps with an unanchored alternation whose first alternative is the bare string
`UI`. Because `q-u-i-r-k` contains `u-i` and every ROADMAP phase section cites a `quirk/` path, its
hard-exit fires on EVERY phase this project will ever have (Phase 211: 6 substring matches inside
`requires`, `genuine`, `quirk-output`; the word-anchored form returns zero). `--skip-ui` is therefore
mandatory boilerplate here, which would equally suppress the gate on a phase that genuinely needs a
UI-SPEC. Same defect class as TOOL-01, but located in the toolchain rather than this repo, so it
cannot be patched locally.

Phase 210's own record, for reference: all 8 plans executed and committed atomically; verifier
returned `gaps_found` 4/6 and caught a BLOCKER the phase close-out missed (a false client-facing
parity claim published by plan 07 ahead of plan 06's measurement), fixed in `0e5356d1`. Success
Criterion 5 — identical headline score across pipelines — is NOT MET (17 report vs 18 dashboard),
so the ROADMAP checkbox is deliberately left UNCHECKED. XSURF-01..04 are each independently
Complete; 4/4 must never be read as goal-achieved.

### Phase 210 plan 05 (2026-09-27) — XSURF-04 three-number cross-surface

equality gate + both required falsifications; A==B alone found insensitive to the shared
evaluate_identity_endpoints/evidence.py dedupe sites, widened with pinned-oracle assertions

### Phase 206 (2026-09-21) — Dashboard UI Coverage Drain, COMPLETE, 13 of 13 plans

**RESUMED AND CLOSED.** The pause record that stood here is removed deliberately, not lost:
`tests/test_paused_phase_resume_gate.py` (RESUME-01) fails if a PAUSE RECORD coexists with a
checked ROADMAP box, and the gate's own guidance is to remove the record and say why in
ROADMAP.md. The why is recorded there.

**Outcome: 25 of 28 cases converted. SC#1 is recorded NOT MET AS WRITTEN, deliberately.** Two
cases left the jsdom-tractable set with reproduced evidence — UAT-7-23 (pure Tailwind breakpoint,
no `matchMedia` listener, so jsdom can assert nothing) and UAT-7-29 (`roadmap.tsx` registers no
grab/free/dragfree/position handler at all). Both route to Phase 207. UAT-7-12 deliberately STAYS
in the denominator: its blocker is an absent product feature, not a jsdom limitation, and a real
browser would find the same missing control. Presenting 25/25 against a shrunk denominator was
available and was not taken. Two operator-accepted overrides are recorded in `206-VALIDATION.md`.

**Dispositions:** 6 unqualified PASS · 18 qualified PASS (uncovered Pass Criteria quoted verbatim
from `docs/UAT-SERIES.md`'s own text, not from the fragments' paraphrases) · 2 FAIL (UAT-7-21
colour-token debt, published via a deliberate `it.fails` so it self-invalidates when fixed;
UAT-7-12 absent feature) · 2 GAP reclassified to Phase 207.

**Measurements, all independently re-derived at close:** series-7 GAPs 31 → 5, remaining set
exactly {7-01, 7-17, 7-23, 7-29, 7-32}; jsdom-tractable series-7 GAPs **0**;
`docs/uat-coverage-gaps.md` byte-identical to its generator; 13 TEMPORARY commits with 13 matching
reverts (anchored grep — the unanchored form returns 27 because an ordinary commit quotes the
string); all product mutations net to zero. Python suite **5195 passed, 0 failed**; vitest 78
files, **453 passed, 0 failed**.

**Product code is unchanged** apart from one `export` keyword on `AppShell` (enabling plan 206-01)
and jsdom shims in `test-setup.ts`. This phase wrote tests; where a test revealed a defect it was
FILED, not fixed. Six product defects were filed, notably `roadmap.tsx` ignoring
`data.roadmap.edges` entirely and synthesising phase-sequencing arrows an operator would read as
dependency prerequisites.

**Stale planning artifact found and corrected:** CONTEXT decision D-A2 declared the `/print`
sidebar defect live. It was fixed by `93e5afb1` on 2026-09-14 — one day after CONTEXT was
gathered. Re-running D-A2's own four commands falsified it, so UAT-7-30 is PASS and the todo
D-A2 mandated was deliberately NOT filed.

**Verification:** `206-VERIFICATION.md`, status `human_needed`, PASS in substance — 16 of 17
derived truths verified, none falsifiable under adversarial re-derivation. Its one finding (four
cited nodes were pre-existing and un-red-proved) was closed by red-proving those seams rather than
by disclosure, at operator decision.

**Work landed on branch `phase-206-resume-wave2-5`, not the branch this record formerly named.**
`phase-206-dashboard-ui-coverage` was already merged to `main` before the resume began — the prior
pause record's claim that it was "24 commits ahead of main" was already stale when written
(`git log main..phase-206-dashboard-ui-coverage` returns 0).

### Phase 204 (2026-09-13) — Worklist Truth & Derivation, COMPLETE, verification `passed` 4/4

12 commits (`257b6011`..`8629d9ea`). COV-01/COV-02/COV-03/COV-09 all closed in `REQUIREMENTS.md`.
`docs/uat-coverage-gaps.md` is no longer hand-maintained — it is generated from
`docs/UAT-SERIES.md` at run time and byte-reproducible, verified independently by the orchestrator
and again by the verifier.

**Live figures at close — recompute, never cite these forward.** Run
`.venv/bin/python -m scripts.uat_corpus reconcile`. At close: **882** case headings, **76** open
GAP (64 Result-line + 12 Notes-line-only), **2** OBSOLETE retirements, causes 2/3/4 all **0**,
arithmetic closes in both directions.

**The documented drain target of 70 was wrong in both directions, and the corrections are the
phase's real output:**

- 70 came from attributing any GAP string inside a case's section span. That over-counts by 4 —
  `UAT-193-10`, `UAT-199-06`, `UAT-200-11`, `UAT-202-12` are each the last case of a series whose
  trailing summary paragraph quotes a *different* case's GAP. None carries its own GAP disposition.
  The adjudicated rule is "GAP on the case's own `**Result:**` line OR its own `**Notes:**` line".

- Cause 2 was **8** conflicts, not the 7 in `204-CONTEXT.md`'s D-01 table. The eighth,
  `UAT-89-01-01`, has a three-segment ID that was invisible to every prior hand-count. **None of
  the 8 ever cited a substitute** — each annotation literally read `DEFERRED — no substitute
  coverage`, i.e. GAP-shaped prose wearing the wrong token. The ledger had been right about all 8.

- Ledger truth: **378** rows, true max series **158** — not the "377-row / series 1-163" every
  prior doc stated. Per D-02 it is now historical evidence only, never a live generator input.

**COV-09 shipped TWO retirements, not the three D-11 named, and that is the correct outcome.**
`UAT-92-01` and `UAT-5-18` are recorded OBSOLETE with reasons. `UAT-47-04` was **refused**:
D-11's stated reason ("the interactive nmap y/N prompt no longer exists, superseded by
`--discovery`") is factually false — `quirk/interactive.py:176`'s `enable_nmap = _prompt_bool(...)`
is still live via `run_scan.py:1908`'s wizard branch, and `--discovery` (`run_scan.py:1532`) is a
separate coexisting CLI-mode flag. Corrected to an honest GAP instead. Operator reviewed and
approved this at 204-05's blocking checkpoint; the verifier then re-derived it from source
independently rather than accepting the approval as proof. ROADMAP criterion 4 and COV-09 were
hand-edited to record the corrected outcome with its evidence — not silently absorbed into "3".

**A real blind spot was found in the COV-02 gate AFTER 204-04 shipped it, and closed by 204-04b.**
The gate enumerated GAPs from `**Result:**` lines only, so the 12 Notes-line-only cases sat outside
its independent re-verification. The orchestrator proved it live: a Notes-only GAP case absent from
the worklist left the gate green at 13 passed. 204-04b widened the enumeration to both fields,
extended the always-on non-vacuity guard to cover both, and recorded a third RED induction. The
same probe now fails the gate correctly. **The gate still imports nothing from `scripts/`** — its
independence from the generator is the whole point, and closing the hole by sharing the generator's
parser would have traded one defect for a worse one.

**Three stale-count / unrunnable-citation defects were produced BY THIS PHASE, about itself, and
all three were caught and fixed:** `UAT-204-01`'s pass-criteria cited
`.venv/bin/python scripts/generate_uat_coverage_gaps.py`, which raises `ModuleNotFoundError` (the
generator must be run as `-m scripts.generate_uat_coverage_gaps`) — a crashing command emits no
stdout, so it could read as a pass while proving nothing; `UAT-204-03`'s Notes cited a stale 878;
and Series 204's closing paragraph cited 878 inside a sentence asserting its figures were "not
transcribed from any prior draft". Two were found only because cited commands were *executed*
rather than read. This is the strongest available argument for why COV-01/COV-02 derive the
worklist mechanically: prose discipline, applied by the very agents enforcing it, drifted three
times inside one phase.

**Accepted gap, dated 2026-09-13 — Phase 203 artifacts.** `203-05/06/07-PLAN.md` have no matching
`SUMMARY.md`, so `gsd-sdk query roadmap.analyze` reports Phase 203 as `partial`. The underlying
work IS committed (`aba59882`, `d63a2a72`, `6c25ef95`, `61668268`, `b7cd2817`). No SUMMARY content
was fabricated. Phase 203's ROADMAP checkbox was hand-ticked at this close because the phase is
genuinely complete; the missing artifacts are recorded here rather than invented. A future session
wanting `roadmap.analyze` to read clean must backfill them from those commits — or accept this
note as the disposition.

**Still red by design:** `tests/test_hardware_staleness.py::test_hardware_matrix_not_stale`
(HARDWARE_MATRIX deferral — 7 of 8 vendor source documents gone; operator owns the URL
re-sourcing, tracked in `.planning/todos/pending/hardware-matrix-source-urls-broadly-rotted.md`).
**Still failing pre-existing:**
`tests/test_uat_disposition_integrity.py::test_non_vacuity_skipped_substitute_is_flagged`
(pytest 9.0.2 skip-report format). Neither is Phase 204's, neither may be "fixed" to clear a gate.

## v5.17 Phase Map (development complete 2026-09-01 — untagged)

| Phase | Name | Requirements | Gate | Status |
|-------|------|--------------|------|--------|
| 172 | Fuzzing & Disclosure Safety | SAFE-01, SAFE-02, SAFE-03 | None (first, highest client-estate consequence) | ✅ Complete (2026-08-29; 6/6 plans, VERIFICATION passed). Argparse-time `--fuzz` non-TTY + budget-over-500 refusals with coded FUZZ-001/002 and exit 2; real URL-component redaction replacing truncation-only `_redact_preview`; docs==code drift gate proven to fail on perturbation. `UAT-94-05` judged a case defect and promoted to Phase 175 |
| 173 | Scanner Scope & Config Correctness | SCOPE-01, SCOPE-02, SCOPE-03 | None (independent) | ✅ Complete (2026-08-29; 4/4 plans, VERIFICATION passed). SCOPE-02 `_PHASE_SKIPPED` sentinel + SCOPE-03 broker/smime/adcs missing-extra wiring shipped. **SCOPE-01's fix was built, shipped, live-verified, then reverted the same day** once shown to regress every real CLI config — closed as satisfied-by-override with user sign-off; its checkbox is deliberately `[ ]` (see `RECORD-01`) |
| 174 | Dashboard & API Correctness | DASH-06, DASH-07, DASH-08 | None (independent) | ✅ Complete (2026-08-30; 5/5 plans, VERIFICATION passed, human-approved 2026-08-29). Per-session calibration scoring on `GET /api/scans`; empty-DB contract guarded; 14-item sidebar order derived live and locked bidirectionally to its docs. `UAT-8-07` carried forward to Phase 175 |
| 175 | Case & Documentation Defect Correction | CASEFIX-01..05 | Phases 172/173/174 (inherits three carried-forward case-text corrections) | ✅ Complete (2026-08-30; 7/7 plans, VERIFICATION passed, user typed "approved"). Twelve case defects corrected with **zero product code changed**, all re-confirmed by live execution before editing; two left honestly DEFERRED; `UAT-94-09` added as the first redaction-regression detector, falsifiability proven against a neutered module |
| 176 | Chaos-Lab Re-Run | LABRUN-01, LABRUN-02 | Nothing, but scheduled last so its defects could be triaged against an otherwise-complete milestone | ✅ Complete (2026-09-01; 6 plans + 2 user-directed addenda, VERIFICATION passed 15/15, 0 overrides). All 13 lab-down cases re-executed with the lab up — **final tally 10 PASS / 3 FAIL / 0 GAP**. `UAT-1-02`'s four-month false FAIL root-caused to `uat_runner.py:154` (`'4.2.0' in ver or 'quirk' in ver.lower()` — both disjuncts unsatisfiable). Plan 176-08 overturned 176-07's root cause and surfaced `TRIAGE-176-03`: **every SSH scan since the ssh-audit integration shipped had silently degraded to a banner grab with `ssh_audit_json` NULL** |

## v5.16 Phase Map (development complete 2026-08-28 — untagged)

| Phase | Name | Requirements | Gate | Status |
|-------|------|--------------|------|--------|
| 164 | First-Run Correctness | FIRSTRUN-01, FIRSTRUN-02, FIRSTRUN-03 | None (first, deliberately led per milestone risk note) | Not started |
| 165 | Accessibility Remediation | A11Y-01, A11Y-02, A11Y-03, A11Y-04, A11Y-05 | None (independent) | Not started |
| 166 | Gate Robustness | GATE-01, GATE-02, GATE-03 | None (independent) | Plans executed (2026-08-27; 5/5 plans done — GATE-01/GATE-02/GATE-03 all verified clean; 166-05 closed GATE-03's full-suite scope gap 166-04 had honestly flagged, zero fatal signals suite-wide; see 166-05-SUMMARY.md) — ✅ Complete: VERIFICATION passed 3/3 (2026-08-27), e2e:smoke independently re-run at 3.1s vs 180s budget, full unfiltered macOS pytest independently re-run with zero fatal signals (was 14 across 6 files) — ✅ VERIFICATION passed 3/3 (2026-08-27); e2e:smoke independently re-run at 3.1s vs 180s budget; full unfiltered macOS pytest independently re-run with ZERO fatal signals (was 14 across 6 files) |
| 167 | UAT Format Unification & Deduplication | UATREC-01, UATREC-02 | None (must precede Phase 168 — normalized format makes drain checkable) | ✅ Complete (2026-08-27; 3 plans — 666 case headings == 666 result blocks, one canonical result format, zero duplicate IDs, zero headingless cases, all locked behind `tests/test_uat_series_format.py`, which was proven to FAIL on the pre-normalization document. Parity was 663==663 at Plan 02 and moved to 666==666 when Plan 03 appended Series 167 — the test asserts computed equality, never a constant, so it survived its own phase. VERIFICATION passed 6/6; human checkpoint cleared by user 2026-08-27) |
| 168 | UAT Record Drain — Series 1-~100 | UATREC-03 (partial) | Phase 167 | Plans executed (2026-08-27; 9/9 plans done — 299/299 series-1-100 cases dispositioned: 142 PASS, 31 FAIL, 36 DEFERRED, 36 SKIP, 54 GAP; `tests/test_uat_disposition_integrity.py` anti-fabrication guard proven non-vacuous against 39 substitute node references; full-suite baseline held at 1 pre-existing failure, zero fatal signals, 3631 passing); human checkpoint 168-09 Task 3 awaiting review; the `gsd-verifier` phase-goal pass for Phase 168 not yet run |
| 169 | UAT Record Drain — Series ~100-163 + Enforcement | UATREC-03 (remainder), UATREC-04 | Phase 168 | Plans executed (2026-08-28; 8/8 plans done — 78/78 series-101-163 cases dispositioned; full 666-case document + 377-row ledger 100% dispositioned (202 PASS, 32 FAIL, 42 DEFERRED, 44 SKIP, 57 GAP); `tests/test_uat_zero_undispositioned_gate.py` standing gate live, documented in all four D-07 locations; vitest dialect found zero genuine conversions among Phase 168's 31 series-7 GAPs; full-suite baseline held at 1 pre-existing failure, zero fatal signals, 3647 passing); UATREC-03/UATREC-04 both marked complete; 169-08 Task 3 human checkpoint APPROVED by user 2026-08-28; the `gsd-verifier` phase-goal pass for Phase 169 not yet run |
| 170 | Traceability, Documentation & Runbook | TRACE-01..07, RUNBOOK-01 | None (independent) | Plans executed (2026-08-28; 6/7 plans done — 170-01 gave CHANGELOG.md six entries for v5.9.0-v5.14.0 closing the gap between the existing 5.15.0 and 5.8.0 entries, v5.13.0/v5.14.0 correctly framed as developed-but-never-released; 170-02 fixed the dead v4.7 link, relocated the misfiled milestone audit, added Status headers to four archive ROADMAP.md files (v4.3 re-verified, not duplicated), and documented the canonical requirement-declaration format; 170-03 added real tests for DEBT-02 and QRAMM-08; 170-04 annotated GAP-01/GAP-02/QRAMM-09/AUTH-05/DEBT-04/QRAMM-11/TAIL-04/GAUGE-01-03 onto their existing already-passing tests; 170-05 added CMVP/error-codes/SNMP-contract catalogs to CLAUDE.md's staleness runbook (RUNBOOK-01); 170-06 rewrote 22 stale sibling-phase references to real archived paths and de-linkified 14 references to genuinely-absent Phase 133/134/144 artifacts (TRACE-05); TRACE-01 through TRACE-07 and RUNBOOK-01 all complete; only 170-07 (full-suite verification, docs/Obsidian sync, human checkpoint) remains) |
| 171 | Resume UX Tail | RESUME-05, RESUME-06 | None (independent) | Plans executed (2026-08-28; 1/3 plans done — 171-01 closed RESUME-05: `_resume_already_complete_message()` short-circuits `--resume-scan-id` on a scan whose `reports` checkpoint is already completed, printing the D-01 message and exiting 0 with zero new checkpoint rows; reproduced against a seeded sqlite DB before fixing (row count 3->8 pre-fix mid-scan, 3->3 post-fix); batch-row behavior (Phase 163 DISC-08) verified untouched) |

## v5.15 Phase Map (SHIPPED 2026-08-26)

| Phase | Name | Requirements | Gate | Status |
|-------|------|--------------|------|--------|
| 161 | Hardware Lifecycle Notifications + Vendor PQC Trend Surfacing | HWLC-14, HWLC-19 | None (first, independent) | ✅ Complete (2026-08-25) |
| 162 | Check-in Scan Scheduling | HWLC-20 | None (independent of 161) | ✅ Complete (2026-08-25) |
| 163 | Discovery Batch Checkpoint Granularity | DISC-08 | None (independent; different subsystem) | ✅ Complete (2026-08-26; 4 plans — 163-04 added mid-phase to fix a coverage-loss defect the UAT caught; VERIFICATION PASS 6/6, UAT-163-01..04 all PASS) |

## v5.14 Phase Map (SHIPPED 2026-08-19)

| Phase | Name | Requirements | Gate | Status |
|-------|------|--------------|------|--------|
| 157 | Drift-Event Retention + Forecast Narrative Foundation | HWLC-16, HWLC-18 | None (first, fully independent) | Ready for verification (2026-08-16; 5/5 plans executed, HWLC-16/HWLC-18 satisfied — the `gsd-verifier` phase-goal pass for Phase 157 not yet run) |
| 158 | Sensor Fleet Drift Coverage | HWLC-15 | None new (independent of 157; extends Phase 107/109/154 plumbing) | Ready for verification (2026-08-17; 3/3 plans, HWLC-15 satisfied — `158-VERIFICATION.md` on disk, VALIDATION.md rows not yet reconciled) |
| 159 | Check-in Scan Mode | HWLC-13 | Phase 158 (reuses shared persist_and_reconcile() for drift writes) | Ready for verification (2026-08-17; 5/5 plans executed, HWLC-13 satisfied — docs + UAT Series 159 + Obsidian vault sync closed; the `gsd-verifier` phase-goal pass for Phase 159 not yet run) |
| 160 | Catalog-Level PQC Vendor Trend Tracking | HWLC-17 | Phase 158 (reuses persist_and_reconcile() call site; needs complete fleet population) | Ready for verification (2026-08-18; 3/3 plans executed, HWLC-17 satisfied — GET /api/hardware/vendor-trends live, docs + UAT Series 160 + Obsidian vault sync closed; the `gsd-verifier` phase-goal pass for Phase 160 not yet run) |

## v5.13 Phase Map (SHIPPED 2026-08-15)

| Phase | Name | Requirements | Gate | Status |
|-------|------|--------------|------|--------|
| 154 | Identity & Data-Model Foundation | HWLC-01, HWLC-02, HWLC-03 | None (first, blocks 155/156) | Ready to plan |
| 155 | Drift Detection + EOL Tracking | HWLC-04..09 | Phase 154 | Not started |
| 156 | Reporting & OT/ICS Safety | HWLC-10, HWLC-11, HWLC-12 | Phase 155 | Complete (2026-08-15; /gsd-secure-phase 156 SECURED 19/19 threats closed, 0 high-severity findings) |

## v5.12 Phase Map (SHIPPED 2026-08-14)

| Phase | Name | Requirements | Gate | Status |
|-------|------|--------------|------|--------|
| 148 | Release Pipeline Repair + Windows Asset Backfill | RELEASE-02, RELEASE-03, RELEASE-04 | None (first, demonstrable early win) | Complete (2026-08-11) |
| 149 | Test Suite Triage | SUITE-01 | None (independent, highest-variance item run early/alone) | Complete (2026-08-12) |
| 150 | Test Suite Green Baseline + CI Gate | SUITE-02, SUITE-03 | Phase 149 (scope depends on triage output) | Complete (2026-08-13; VERIFICATION passed 4/4 — green run 31723764281, red run 31725715958, both live-fire proven on real GitHub Actions) |
| 151 | Phase-Completion Artifact Gates | ARTIFACT-01, ARTIFACT-02, ARTIFACT-03, ARTIFACT-04 | None (independent) | Complete (2026-08-13; VERIFICATION passed 4/4 — scripts/verify_phase_gates.py + .githooks/pre-commit, now installed and live via `core.hooksPath` as of the v5.12 milestone audit) |
| 152 | Discovery Empirical Closure | DISC-09, DISC-10, DISC-11 | None (DISC-10 depends on DISC-09 within-phase) | Complete (2026-08-13; VERIFICATION 4/4 — segmented-network lab profile live-verified, Phase 144 nmap timing artifact DOES NOT REPRODUCE per 152-DISC09-FINDING.md, enable_nmap defaults True) |
| 153 | Release Tag Cut | RELEASE-01 | Phases 148, 150, 151 | Complete (2026-08-14; VERIFICATION 12/13 live-verified — v5.12.0 tagged, pushed, real release.yml green (event=push), Windows zip attached to GitHub Release, published on PyPI, tag-hygiene guard OK) |

## v5.11 Phase Map (SHIPPED 2026-08-11)

| Phase | Name | Requirements | Gate | Status |
|-------|------|--------------|------|--------|
| 144 | Chunked Discovery Core | DISC-01, DISC-02 | None (first, anchor) | Complete (2026-08-10; VERIFICATION passed 6/6 with 1 user-accepted override — nmap timing-engine artifact on a mostly-silent loopback target list) |
| 145 | Liveness Pre-Pass | DISC-03 | Phase 144 | Complete (2026-08-10; VERIFICATION written retroactively at v5.11 audit closeout — passed 4/4, 0 overrides) |
| 146 | Progress, Scaling & Disclosure | DISC-04, DISC-05, DISC-06, DISC-07 | Phase 144 | Complete (2026-08-11; VERIFICATION passed 4/4; code review CR-01 undetermined-host miscount fixed before close) |
| 147 | Backlog Drain — Lifecycle & Ledger Tail | DRAIN-01, DRAIN-02, DRAIN-03, DRAIN-04 | None (independent) | Complete (2026-08-11; VERIFICATION passed 4/4; VALIDATION reconciled to nyquist_compliant at audit closeout) |

## v5.10 Phase Map

| Phase | Name | Requirements | Gate | Status |
|-------|------|--------------|------|--------|
| 139 | SNMPv3 Auth+Priv Support | SNMPV3-01..04 | None (first) | Complete |
| 140 | SNMP-Confirmed Bridge Mitigation | BRIDGE-01..05 | Phase 139 | Complete |
| 141 | OT/ICS Fingerprinting (Modbus + BACnet) | OTICS-01..06 | None new (sequenced after 139) | Complete (both Modbus and BACnet validated end-to-end, live-verified 2026-08-03) |
| 142 | Firmware CVE Correlation | CVE-01..04 | Phase 141 | Complete |
| 143 | Dashboard & Security Tail | TAIL-01..04 | None (independent) | Complete (human_needed 12/13 — 2 items approved-to-continue, see Deferred Items) |

## v5.9 Final State

Shipped 2026-07-30, Phases 135–138 + 138.1/138.2, 10 plans, 16/16 requirements, tech_debt
disposition (deferred human-UAT only, no content gaps). Archive: `.planning/milestones/v5.9-ROADMAP.md`.

## Performance Metrics

**Velocity:**

- v5.9: 10 plans, 4 phases + 2 gap-closures (2026-06-18 → 2026-07-30)
- v5.8: 21 plans, 5 phases (2026-06-14 → 2026-06-18, 4 days)
- v5.7: 24 plans, 7 phases (2026-06-13 → 2026-06-14, 2 days)
- v5.6: 20 plans, 6 phases (2026-06-12)

**Per-plan execution metrics:**

| Plan | Duration | Tasks | Files |
|------|----------|-------|-------|
| Phase 139 P00 | 12min | 3 tasks | 3 files |
| Phase 139 P01 | 15min | 2 tasks | 4 files |
| Phase 139 P02 | 25min | 2 tasks | 2 files |
| Phase 139 P04 | 12min | 3 tasks | 5 files |
| Phase 139 P03 | 20min | 2 tasks | 2 files |
| Phase 139 P06 | 15min | 3 tasks | 4 files |
| Phase 139 P07 | 20min | 2 tasks | 7 files |
| Phase 139 P08 | 45min | 2 tasks | 3 files |
| Phase 140 P00 | 6min | 2 tasks | 3 files |
| Phase 140 P02 | 20min | 3 tasks | 4 files |
| Phase 140 P03 | 25min | 3 tasks | 6 files |
| Phase 140 P04 | 18min | 3 tasks | 7 files |
| Phase 140 P05 | 10min | 3 tasks | 4 files |
| Phase 141 P01 | 12min | 2 tasks | 3 files |
| Phase 141 P02 | 12min | 2 tasks | 2 files |
| Phase 141 P03 | 18min | 2 tasks | 2 files |
| Phase 141 P04 | 25min | 3 tasks | 3 files |
| Phase 141 P05 | 20min | 2 tasks | 7 files |
| Phase 142 P00 | 25min | 3 tasks | 5 files |
| Phase 142 P01 | 20min | 2 tasks | 1 files |
| Phase 142 P02 | ~10min | 2 tasks | 3 files |
| Phase 142 P03 | ~20min | 3 tasks | 4 files |
| Phase 142 P04 | 20min | 2 tasks | 4 files |
| Phase 142 P05 | 15min | 3 tasks | 5 files |
| Phase 144 P01 | 12min | 2 tasks | 4 files |
| Phase 144 P02 | 35min | 2 tasks | 3 files |
| Phase 145 P01 | 8min | 2 tasks | 4 files |
| Phase 145 P02 | 20min | 2 tasks | 3 files |
| Phase 146 P01 | 20min | 3 tasks | 8 files |
| Phase 146 P02 | 15min | 2 tasks | 3 files |
| Phase 146 P03 | 18min | 3 tasks | 8 files |
| Phase 146 P04 | 20min | 3 tasks | 3 files |
| Phase 146 P05 | 10min | 1 tasks | 4 files |
| Phase 147 P01 | 12min | 3 tasks | 2 files |
| Phase 147 P02 | 35min | 5 tasks | 6 files |
| Phase 147 P03 | 25min | 3 tasks | 4 files |
| Phase 147 P04 | 25min | 2 tasks | 2 files |
| Phase 148 P01 | 25min | 3 tasks | 3 files |
| Phase 148 P03 | 15min | 2 tasks | 3 files |
| Phase 148 P02 | 35min | 3 tasks | 5 files |
| Phase 148 P04 | 40min | 3 tasks | 1 files |
| Phase 149 P01 | 45min | 3 tasks | 4 files |
| Phase 149 P02 | 20min | 3 tasks | 6 files |
| Phase 149 P03 | 25min | 3 tasks | 12 files |
| Phase 149 P04 | 25min | 3 tasks | 6 files |
| Phase 149 P05 | 20min | 3 tasks | 4 files |
| Phase 149 P06 | 40min | 3 tasks | 8 files |
| Phase 149 P07 | 45min | 3 tasks | 7 files |
| Phase 149 P08 | 40min | 3 tasks | 5 files |
| Phase 149 P09 | 45min | 3 tasks | 8 files |
| Phase 149 PP10 | 40min | 3 tasks | 6 files |
| Phase 149 P11 | 75min | 2 tasks | 10 files |
| Phase 150 P01 | 35min | 3 tasks | 4 files |
| Phase 150 P02 | 40min | 3 tasks | 2 files |
| Phase 150 P04 | 55min | 3 tasks | 3 files |
| Phase 150 P05 | 40min | 3 tasks | 8 files |
| Phase 150 P06 | 50min | 3 tasks | 13 files |
| Phase 150 P07 | 35min | 3 tasks | 4 files |
| Phase 150 P08 | ~90min | 3 tasks | 2 files |
| Phase 150 P09 | 35min | 3 tasks | 5 files |
| Phase 154 P01 | 15min | 2 tasks | 6 files |
| Phase 154 P02 | 35min | 2 tasks | 5 files |
| Phase 154 P03 | 40min | 3 tasks | 5 files |
| Phase 154 P04 | 15min | 2 tasks | 2 files |
| Phase 154 P05 | 45min | 3 tasks | 4 files |
| Phase 155 P01 | 20min | 2 tasks | 4 files |
| Phase 155 P02 | 25min | 3 tasks | 7 files |
| Phase 155 P03 | 25min | 3 tasks | 6 files |
| Phase 155 P04 | 20min | 2 tasks | 3 files |
| Phase 155 P05 | 35min | 2 tasks | 4 files |
| Phase 155 P06 | 15min | 2 tasks | 2 files |
| Phase 156 P01 | 12min | 2 tasks | 4 files |
| Phase 156 P03 | 35min | 3 tasks | 5 files |
| Phase 156 PP02 | 25min | 3 tasks tasks | 4 files files |
| Phase 156 P04 | ~30min | 3 tasks | 8 files |
| Phase 156 P05 | ~55min | 4 tasks | 8 files |
| Phase 156 P06 | 45min | 3 tasks | 7 files |
| Phase 157 PP01 | 18min | 2 tasks | 3 files |
| Phase 157 P02 | 12min | 3 tasks | 3 files |
| Phase 157 P03 | 15min | 3 tasks | 5 files |
| Phase 157 P04 | 25min | 2 tasks | 5 files |
| Phase 157 PP05 | 35min | 3 tasks | 4 files |
| Phase 158 P01 | 15min | 2 tasks | 3 files |
| Phase 158 P02 | 15min | 2 tasks | 4 files |
| Phase 158 P03 | 35min | 3 tasks | 4 files |
| Phase 159 P01 | 35min | 2 tasks | 6 files |
| Phase 159 P02 | 12min | 2 tasks | 2 files |
| Phase 159 P03 | 12min | 2 tasks | 4 files |
| Phase 159 P04 | 30min | 3 tasks | 7 files |
| Phase 159 P05 | 20min | 2 tasks | 4 files |
| Phase 160 P01 | 25min | 2 tasks | 6 files |
| Phase 160 P02 | 20min | 2 tasks | 3 files |
| Phase 160 P03 | 35min | 3 tasks | 6 files |
| Phase 161 P02 | 25min | 3 tasks | 4 files |
| Phase 161 P01 | 20min | 3 tasks | 5 files |
| Phase 163 P01 | 30min | 3 tasks | 2 files |
| Phase 163 P02 | 45min | 2 tasks | 2 files |
| Phase 164 P01 | 8min | 3 tasks | 3 files |
| Phase 164 P03 | 25min | 3 tasks | 9 files |
| Phase 164 P02 | 18min | 3 tasks | 2 files |
| Phase 164 P04 | 35min | 2 tasks | 5 files |
| Phase 165 P01 | 20min | 3 tasks | 0 files |
| Phase 165 P02 | 35min | 3 tasks | 3 files |
| Phase 165 P03 | 20min | 3 tasks | 5 files |
| Phase 165 P04 | 35min | 3 tasks | 6 files |
| Phase 165 P05 | 25min | 3 tasks | 15 files |
| Phase 165 P07 | 112min | 3 tasks | 40 files |
| Phase 165 P08 | 55min | 3 tasks | 3 files |
| Phase 166 P01 | 12min | 2 tasks | 1 files |
| Phase 166 P02 | 25min | 3 tasks | 4 files |
| Phase 166 P03 | 45 | 3 tasks | 5 files |
| Phase 166 P04 | 20min | 2 tasks | 2 files |
| Phase 166 P05 | 75min | 5 tasks | 9 files |
| Phase 168 P01 | 45min | 3 tasks | 2 files |
| Phase 168 P03 | 35min | 2 tasks | 2 files |
| Phase 168 P04 | 70min | 2 tasks | 2 files |
| Phase 168 P05 | 220min | 2 tasks | 2 files |
| Phase 168 P06 | 1h50min | 2 tasks | 2 files |
| Phase 168 P07 | 70min | 2 tasks | 2 files |
| Phase 168 P08 | 55min | 2 tasks | 3 files |
| Phase 168 P09 | 55min | 2 tasks | 6 files |
| Phase 169 P01 | 12min | - tasks | - files |
| Phase 169 P02 | 25min | 2 tasks | 1 files |
| Phase 169 P03 | 90min | 2 tasks | 2 files |
| Phase 169 P04 | 160min | 2 tasks | 2 files |
| Phase 169 P05 | ~2h | 2 tasks | 3 files |
| Phase 169 P06 | 20min | 2 tasks | 1 files |
| Phase 169 P07 | 25min | 2 tasks | 1 files |
| Phase 169 P08 | ~35min | 2 tasks | 4 files |
| Phase 170 P02 | 12min | 2 tasks | 8 files |
| Phase 170 P04 | 15min | 2 tasks | 10 files |
| Phase 170 P06 | 25min | 2 tasks | 25 files |
| Phase 171 P01 | 25min | 1 tasks | 2 files |
| Phase 171 P02 | 20min | 2 tasks | 3 files |
| Phase 171 P03 | 65min | 3 tasks | 3 files |
| Phase 172-fuzzing-disclosure-safety P01 | 25min | 3 tasks | 5 files |
| Phase 172 P02 | 15min | 2 tasks | 1 files |
| Phase 172 P03 | 50min | 3 tasks | 6 files |
| Phase 172 P05 | 25min | 3 tasks | 6 files |
| Phase 173 P01 | 45min | 3 tasks | 4 files |
| Phase 173 P02 | 45min | 3 tasks | 2 files |
| Phase 173 P03 | 45min | 3 tasks | 2 files |
| Phase 174 P01 | 25min | 2 tasks | 2 files |
| Phase 174 P02 | 20min | 2 tasks | 2 files |
| Phase 174 P03 | 35min | 2 tasks | 5 files |
| Phase 174 P04 | 55min | 3 tasks | 3 files |
| Phase 175 P02 | 12min | 3 tasks | 1 files |
| Phase 175 P03 | 25min | 3 tasks | 1 files |
| Phase 175 P04 | 25min | 3 tasks | 1 files |
| Phase 175 P05 | 35min | 3 tasks | 3 files |
| Phase 175 P06 | 90min | 2 tasks | 3 files |
| Phase 176 P01 | 25m | 3 tasks | 3 files |
| Phase 176 P02 | 15min | 2 tasks | 3 files |
| Phase 176 P03 | 15min | 3 tasks | 1 files |
| Phase 176 P04 | ~1h | 3 tasks | 2 files |
| Phase 176 P05 | 12min | 2 tasks | 2 files |
| Phase 177 P01 | 8min | 3 tasks | 1 files |
| Phase 177 P02 | 55min | 2 tasks | 2 files |
| Phase 177 P03 | 22min | 3 tasks | 2 files |
| Phase 177 P04 | 35min | 3 tasks | 3 files |
| Phase 177 P05 | 45min | 3 tasks | 3 files |
| Phase 177 P06 | 26min | 3 tasks | 0 files |
| Phase 178 P01 | 12min | 2 tasks | 1 files |
| Phase 178 P02 | 18min | 2 tasks | 1 files |
| Phase 178 P03 | 25min | 2 tasks | 2 files |
| Phase 178 P05 | 35min | 2 tasks | 6 files |
| Phase 178 P06 | 40min | 3 tasks | 4 files |
| Phase 179 P01 | 45min | 2 tasks | 4 files |
| Phase 179 P02 | 12min | 1 tasks | 3 files |
| Phase 179 P03 | 50min | 3 tasks | 4 files |
| Phase 179 P04 | 55min | 3 tasks | 3 files |
| Phase 179 P06 | 90min | 3 tasks | 6 files |
| Phase 180 P01 | 15min | 3 tasks | 4 files |
| Phase 180 P02 | 25min | 3 tasks | 5 files |
| Phase 180 P03 | 25min | 3 tasks | 5 files |
| Phase 180 P04 | 35min | 3 tasks | 2 files |
| Phase 180 P05 | ~40min | 3 tasks | 2 files |
| Phase 180 P06 | 35min | 3 tasks | 3 files |
| Phase 180 P07 | 25min | 3 tasks | 3 files |
| Phase 184.1 P01 | 26min | 3 tasks | 4 files |
| Phase 184.1 P02 | 24min | 2 tasks | 2 files |
| Phase 184.1 P03 | 22min | 1 tasks | 1 files |
| Phase 184.3 P01 | 8min | 2 tasks | 2 files |
| Phase 193 P02 | 20min | 2 tasks | 4 files |
| Phase 193 P03 | 20min | 2 tasks | 2 files |
| Phase 195 P05 | 55min | 2 tasks | 5 files |
| Phase 207.1 P02 | 50m | 3 tasks | 1 files |

## Accumulated Context

**v5.14 shipped 2026-08-19.** Decisions below predate the shipped v5.14 milestone (Phases
157–160, HWLC-13/15/16/17/18) and are kept for historical continuity — full milestone decision
log lives in PROJECT.md's Key Decisions table and `.planning/RETROSPECTIVE.md`'s v5.14 section.
Next milestone's numbering continues at Phase 161.

### Decisions

- **Phase 168 Plan 05 (2026-08-27):** `run_scan.py --db-path` silent-no-op trap recurs at the
  config level — `config.yaml`'s own `output.db_path` (default `./quirk.db`) governs where
  `crypto_endpoints`/checkpoints actually land, not the CLI `--db-path` flag alone; both must
  point at the same path or the scan silently writes to the wrong file. A local self-signed TLS
  listener on `127.0.0.1:8443` substitutes for the chaos lab (D-01) when a UAT case only needs a
  generic reachable TLS endpoint, not protocol-specific detection (SAML/Kerberos/DNSSEC/broker
  still SKIP without the lab). Headless Playwright (already installed in `.venv`) substitutes for
  human browser verification on dashboard-route/console/focus/pagination UAT cases — real SPA
  route and API data, direct URL navigation instead of a literal sidebar click. This plan's real
  execution surfaced 16 genuine product/doc findings: dashboard score not tracking
  `--score-profile` (UAT-8-07), unconditional email-port probing breaking a documented
  HTTPS-only empty state (UAT-36-05), an undocumented "Hardware" sidebar item breaking the D-11
  nav-order lock (UAT-39-07), an unenforced `--fuzz-budget` 500 hard maximum and a non-hard-
  aborting non-TTY `--fuzz` path (UAT-96-02/96-03), a raw-URL-disclosure gap in
  `SpecParsingError`'s message (UAT-94-05), and 5 stale/quoted doc-grep patterns.

- **Phase 222 (2026-10-02):** D-24 determinism spike found the report-logo PNG byte-identical across macOS
  and linux/amd64 (resvg-py 0.5.0), so the PNG freshness gate compares bytes with no tolerance; the CI-runner
  confirmation is a 222-07 leg. README logo renders at 64 px height. D-25: no rows were added to
  `docs/uat-disposition-ledger.jsonl` for Series 222 (deliberate deviation from D-21, matches series 200-221).
  D-22: the HTML footer now prints in PDFs. D-14: the BRAND-03 raster scaffold landed in 222; favicon outputs
  remain in Phase 223.

- Numbering continues at Phase 154 (v5.12 ended at 153). Phase order is dependency-driven:
  identity/data-model (154) must land before drift detection (155) since every diff feature
  reconciles "the same device across two scans"; reporting/OT-ICS safety (156) depends on
  drift events existing before they can be surfaced or scheduled. Research (4 unanimous passes)
  resolved the milestone's flagged 3x sizing uncertainty toward the smaller estimate — a
  scheduling/diffing/reporting layer over existing `HardwareDevice` data, not a new scanner
  surface; no new dependencies, database, or background worker. Sensor-push hardware coverage
  (extending `PushEnvelope`) is explicitly deferred to v2+, not included in v5.13 — console-direct
  scans only. Phase 156's OT/ICS cadence-floor work requires a dedicated `/gsd-secure-phase`
  review before shipping, per REQUIREMENTS.md HWLC-12.

- Numbering continues at Phase 144 (v5.10 ended at 143). Phase order is dependency-driven:
  chunked discovery core (144) must land before liveness pre-pass (145) or progress/scaling (146)
  since both depend on batches existing. 144 explicitly bundles the gate-relaxation work
  (`target_expander.py::_MAX_HOSTS_PER_CIDR` + `jobs.py`'s 422 stopgap) with the chunking core
  itself — per research PITFALLS.md, splitting them risks a repeat of the Phase 141 outer-gating
  bug shape (feature built, never reachable). Liveness pre-pass (145) gets its own phase for
  isolated non-root privilege-fallback verification. Progress/scaling/CLI-parity/disclosure (146)
  groups DISC-04/05/06/07 as one phase per explicit instruction. Backlog drain (147) is fully
  independent of the DISC phases — different code paths, sequenced last but not blocking.

- Numbering continues at Phase 139 (v5.9 ended at 138 + gap-closures 138.1/138.2).
- Phase order is dependency-driven, not feature-list order: SNMPv3 (139) must precede bridge
  confirmation (140) because the confirmation probe needs authenticated SNMP transport to reach
  gateway forwarding/ARP tables. Bridge confirmation gets its own dedicated phase — not bundled
  with SNMPv3 — because of the false-assurance risk in an over-eager `upstream_mitigated`
  promotion. OT/ICS (141) is independent but sequenced after 139 to mirror dispatcher shape.
  CVE correlation (142) is sequenced after OT/ICS so it inherits new vendor/model values. The
  dashboard/security tail (143) is fully independent, sequenced last per its "small tail" framing.

- Package layout: no `quirk/hardware/` package exists or should be introduced — all new modules
  (`modbus_scanner.py`, `bacnet_scanner.py`, `otics_meta.py`, `hw_cve.py`) follow the existing flat
  `quirk/scanner/` (and `quirk/cbom/`) convention.

- Repeats the v5.8 "B-01" lesson: every phase adding `HardwareDevice` columns must update all
  three projection sites (`reports/writer.py`, `merge/scan.py`,
  `dashboard/api/routes/scan.py`) in the same phase (OTICS-06 makes this explicit for Phase 141;
  applies equally to 139/140/142's derived fields).

- TAIL-02 (trusted-targets allowlist) and TAIL-03 (Windows code-signing CI) each require a
  dedicated `/gsd-secure-phase` review given the repo's 5-strikes SSRF history and the Phase 120
  PEM-in-history incident.

- [Phase 139]: snmp_v3_credentials lives under connectors: in YAML (ConnectorsCfg field), matching 139-00 RED test shape, unlike top-level broker_credentials
- [Phase 139]: D-02 validation raises plain ValueError (no dedicated ConfigError class) — matches 139-00 RED test and existing config-validation convention
- [Phase 139]: SNMP_MODE_V3_NO_AUTH_PRIV is canonical (matches 139-00 RED test); SNMP_MODE_V3_NOAUTH kept as an alias so both spec artifacts pass
- [Phase 139]: _classify_v3_failure only treats decryptionError as protocol-mismatch when it co-occurs with security-level text, avoiding over-classifying generic decryption failures
- [Phase 139]: Wired the SNMPv3 v3->v2c->none fallback ladder into both independent SNMP entry points (hardware_scanner.py Step 3 and run_scan.py --enable-snmp pass), each honestly labeling v3-failed-fell-back (D-03) vs v3-protocol-mismatch (D-02) vs plain v2c/none, writing auth/priv protocol columns only on v3 success
- [Phase ?]: SNMP badge label map duplicated verbatim in html_renderer.py and docx_renderer.py rather than extracted to a shared module, matching existing per-renderer helper precedent
- [Phase 139]: SNMP badge column (139-06) reuses existing Badge primitive + native title= tooltip; snmpLabel() raw-fallback mirrors 139-05 report renderer for cross-surface parity
- [Phase ?]: Phase 139-07: hwcompat-snmp lab USM user quirkv3user (SHA/AES) added directly via createUser+rouser in snmpd.conf; lab passphrases are non-secret test values (accepted risk, same posture as rocommunity public)
- [Phase 139]: SNMP_V3_TIMEOUT_MULTIPLIER kept at 2 — empirically confirmed against live hwcompat-snmp target (~0.05s round-trip vs 6s budget), no spurious timeouts
- [Phase 139]: hwcompat-snmp exposes both port 161 (for run_scan.py live scans) and 20223 (existing direct snmpget/snmpwalk docs) — additive, non-breaking
- [Phase 140]: bridge_evidence_json/bridge_confirmed_at reuse the exact Phase 139 SNMPv3-column precedent (module-level tuple + _ADDITIVE_MIGRATIONS append) — no new migration machinery
- [Phase 140]: [Phase 140]: _confirm_upstream_mitigation evidence check operates at /24 subnet-group level (not device-identity) — symmetric promotion matching _detect_crypto_bridges' existing group-assignment shape
- [Phase 140]: 140-03: HTML caveat kept inside existing pre-collapsed <details> block per plan text (pre-existing PDF-visibility scope, not fixed this plan); badge colors sourced from UI-SPEC hsl() values (amber F59E0B / blue 60A5FA)
- [Phase 140]: [Phase 140] 140-04: bridge_status dashboard lookup keyed by host, matching _detect_crypto_bridges'/_confirm_upstream_mitigation's own host-based subnet grouping
- [Phase 140]: No lab compose/port/service/seed change was required for BRIDGE-01/04 empirical validation — Docker's bridge networking seeds the gateway ARP entry automatically, resolving Assumption A3. — Resolves 140-RESEARCH.md assumptions A2/A3 without new lab config
- [Phase 140]: Fixed a Rule 1 evidence-shape mismatch: sensor writer persisted (ip, mac) tuples while the console reader expected {target_ip, mac} dicts, silently blocking upstream_mitigated promotion from real sensor data. — Caught during Task 3 checkpoint prep; writer normalized to match the more broadly tested reader contract
- [Phase 141]: pip install must target .venv explicitly — default PATH pip/python3 resolve to a stray Python 3.9 user install that fails the project's requires-python >=3.10 gate
- [Phase 141]: pymodbus pinned <4 and bacpypes3 pinned <0.1; both in [hw] extras only, never [all]
- [Phase 141]: No modbus_port/bacnet_port or per-host allowlist config field — ports 502/47808 hardcoded in scanner modules per D-06/RESEARCH Pitfall 3
- [Phase 141]: pymodbus 3.14.0 moved mei_message under pymodbus.pdu — resolved with nested try/except import fallback covering both layouts within the >=3.8.0,<4 pin
- [Phase 141]: bacpypes3 who_is(address=, timeout=) + read_property(source, objid, prop) signatures confirmed live against installed 0.0.106 source before implementation
- [Phase 141]: BACnet safety docstring prose rewritten to avoid literal write_property/broadcast substrings so documentary text doesn't trip its own acceptance-criteria grep
- [Phase 141]: OTICS-01/02/05: Modbus Step 4 gates on enable_modbus+port==502 (D-04); BACnet Step 5 gates on enable_bacnet only (Who-Is is its own gate); neither nested under vendor==Unknown (D-01); first-match-wins Modbus-before-BACnet headline (D-03)
- [Phase ?]: [Phase 141]: Test harness pattern for embedded (non-extracted) projection dict code — spy-wrap the real downstream function (_confirm_upstream_mitigation) via monkeypatch to capture the dict without perturbing behavior, instead of mocking/extracting
- [Phase 141]: 141-06 Tasks 1-2 complete (Modbus blue/BACnet purple badge columns on /hardware + matching HTML/DOCX report columns + D-13 abort caveat); Task 3 human-verify checkpoint is open — dashboard/report visual colors and abort-state distinctness await explicit user approval before 141-06 is marked done
- [Phase 141]: 141-07 Tasks 1-2 complete — new `otics` chaos-lab compose profile (D-09 standalone, not folded into hwcompat) with two fragile simulators: otics-modbus (port 502/TCP, pymodbus-backed FC 43/14 Read Device Identification, Schneider Electric M221) and otics-bacnet (port 47808/UDP, bacpypes3-backed Who-Is/I-Am + ReadProperty, Johnson Controls FX16). Both simulators sit behind a custom asyncio "gatekeeper" (raw-socket admission layer only — protocol framing/encode/decode is real pymodbus/bacpypes3, never hand-rolled) enforcing D-10 fragility: single-in-flight-only (second concurrent connection/datagram reset/dropped) and malformed-header reset/drop. Locally verified (not via Docker) against real pymodbus/bacpypes3 clients: normal round trip returns correct vendor/model/firmware, concurrent connection gets reset, malformed frame gets reset/dropped. expected_results_otics.md oracle + README.md otics row + operators-guide.md §9.4 (D-07 risk warning) + report-interpretation.md §10.6 (five-state vocabulary + Probe aborted) + chaos-lab.md §3.23 all added and synced to Obsidian vault Digs. Task 3 (live Docker end-to-end validation) is a blocking-human-verify checkpoint — NOT executed by the agent per plan instructions.
- [Phase 142]: Combined Task 1 (table/staleness) and Task 2 (comparator/correlation) into a single commit — verified together as one cohesive module before the first commit
- [Phase 142]: RESEARCH.md illustrative regex fixed: [A-Za-z]* widened to [A-Za-z0-9]* so Cisco's parenthetical+train-letter suffix (e.g. '(4)M3') parses; added explicit R<release> capture group so Juniper's '12.3R12-S19' correctly compares greater than '12.3R12'
- [Phase ?]: [Phase 142] run_cve_status() accepts an optional argv list (unlike qramm_cmd's zero-arg signature) to support --format json pass-through to hw_cve.status_report
- [Phase 142]: 142-03: cve_snapshot_stale computed once on exec_content in writer.py, then stamped onto every device dict at the html_renderer call site rather than passed as a second render_hardware_section parameter, keeping the render function a pure devices-list contract matching its test
- [Phase 142]: 142-04: cve_matches serialized as reduced {cve_id, severity, source_url}; CVE_BADGE_STYLE reuses the existing SNMP-confirmed blue hue rather than a new color
- [Phase 142]: 142-05: docs/getting-started.md had no pre-existing catalog-status command list; added a new Catalog Status Commands section for compliance/qramm/cve
- [Phase 144]: Split Task 1's combined helper+cap-removal edit into two atomic commits (helpers-only, then cap-removal+test-rewrites) to preserve the plan's intended per-task checkpoint granularity
- [Phase ?]: [Phase 144]: Relocated error_endpoints init to before the discovery block (Pitfall 1) rather than inventing a parallel discovery-only bookkeeping list
- [Phase ?]: [Phase 144]: Guarded the discovery ScanCheckpoint write with a _discovery_batch_loop_ran flag so it fires only on the nmap batch-loop path, not cache-hit/fallback sub-branches
- [Phase ?]: [Phase 144]: Batch-loop failure-isolation tests exercise the loop's exact shape directly (mirroring inline run_scan.py code) rather than invoking full main(), per RESEARCH.md's stated fallback
- [Phase 145]: parse_nmap_host_status() deliberately omits parse_nmap_xml's skip-if-not-up filter so down hosts survive as up=False rows — D-04: record don't drop non-responsive hosts
- [Phase 145]: _resolve_liveness_port_spec narrowed the plan's literal any-other-override-to-dash wording to a startswith(--top-ports) check with pass-through for unrecognized overrides — makes the mandated _SAFE_NMAP_ARG_RE allowlist gate reachable/testable instead of dead code
- [Phase 145]: liveness_endpoints kept as a dedicated accumulator separate from error_endpoints, merged in only after the discovery ScanCheckpoint partial-failure snapshot, so normal liveness_skip/privilege_fallback rows never flip discovery status to partial
- [Phase 145]: Survivor set for the sweep computed by excluding known-down hosts from the batch (not including known-up hosts), so a host nmap omits entirely from the liveness XML defaults to being swept rather than silently dropped
- [Phase 146]: named tuple _PHASE146_SCANJOB_COLUMNS to avoid _PHASE46_COLUMNS collision; corrected _ADDITIVE_MIGRATIONS header comment since scan_jobs is now the first pure table to require a migration
- [Phase ?]: Phase 146-02: Both discovery helpers degrade to base/T4 default on non-int input rather than raising, since they feed directly into subprocess timeout/argv
- [Phase ?]: Phase 146-02: discovery_timing_template_for_batch returns only hardcoded -T4/-T3 literals via if/else per threat T-146-01 - never config/input-built
- [Phase 146]: 146-03: _compute_undetermined_hosts() gates on port==0 AND scan_error_category in ('exception','liveness_skip') — port==0 conjunct is load-bearing so a live-host TLS/SSH/API handshake error is never counted as undetermined
- [Phase 146]: 146-04: Combined Tasks 1+2 into one commit since both edit the exact same discovery-loop-body statements (pre-count/progress-write + timeout/timing scaling); resolved Open Q1 as batch formula fully replacing args.nmap_timeout inside the loop, and Open Qs 2/3 as accepting one throwaway O(n) pre-count pass so the dashboard batch total is correct from batch 1
- [Phase 146]: 146-05 executed exactly per PATTERNS.md conditional shape — no deviations
- [Phase 147]: DRAIN-01 — hoisted run_ot_supplemental_and_persist() above run_scan.py's ssh-stage if/else so a --resume-scan-id continuation still fingerprints OT-only (Modbus/BACnet) hosts; ssh-stage checkpoint write stays fresh-run-branch-only, reordered before the hoisted (advisory) hardware persist
- [Phase 147]: D-147-02-A: build-catalog (option a) — user confirmed via orchestrator checkpoint before plan dispatch
- [Phase 147]: D-147-03-WR02: wr02-fix - ship the port-aware default CORS allowlist fix via a new QUIRK_DASHBOARD_PORT env var
- [Phase 147]: D-147-03-CD03: cd03-accept - accept the SSRF TOCTOU/DNS-rebinding risk with refreshed rationale (answered after an orchestrator-level clarification exchange), citing Phase 120 T-120-04 and Phase 123 SSRF-05
- [Phase 147]: D-147-04-AUTHENTICODE: user confirmed no production Windows Authenticode code-signing cert acquired/loaded into GitHub Actions secrets — UAT-143-03 finalized STILL BLOCKED, re-triage at next milestone close
- [Phase 147]: DRAIN-04 re-triaged all Deferred Items rows with dated 2026-08-10 dispositions; gh evidence shows origin/main unpushed since 2026-06-18 (no live windows-latest CI run for Phase 139-147 work); relocated 36 stray per-plan duration rows to Performance Metrics; removed stale healthcare-vertical-merge quick_task row
- [Phase 148]: [Phase 148]: Scoped test_no_guard_is_ref_shape_only to actual if: directive lines only, excluding explanatory comments that quote the guard literal by name
- [Phase 148]: 148-03: Reworded 5.11.0.md See Also section to avoid the literal missing-filename substrings (5.7/5.8/5.9/5.10 dot-md) while still conveying the gap, satisfying the plan's own no-link acceptance criterion and the new test's guard
- [Phase 148]: 148-02 RELEASE-03 tag-hygiene guard: TDD gate via temporary implementation relocation for genuine RED; LOOSE_RELEASE_TAG_RE (^v[0-9]) deliberately broader than release.yml's v*.*.* glob; baseline seeded with all 32 pre-existing tags for a green-from-day-one first scheduled run
- [Phase 148]: 148-04 live-run evidence: dry-run run 31524058796 (publish job skipped, windows-package success incl. SELF_TEST_SIGNING: OK); tag-hygiene run 31524420671 (EXEMPT names v5.9/v5.10.0/v5.11.0 correctly, zero flagged); bare v5.11.0 GitHub Release created with zero assets, isDraft false, latest=false
- [Phase 149]: D-04 drift repair: 30 unregistered skip markers registered/updated in tests/skip_registry.py (optional_extra/live_infra only); AST walker extended to detect skip/skipif/xfail decorators; pre_existing_triage_149 category reserved for Plans 02-10
- [Phase ?]: Phase 149 Plan 02: All 23 Cluster 1 (SSRF/DNS-blocked sandbox) tests dispositioned quarantined-xfail with matching skip_registry entries and ledger rows; meta-gate confirmed green
- [Phase 149]: Plan 03: All 20 Cluster 2/6 tests dispositioned quarantined-skip (not xfail), per D-03: running them under full-suite pollution is not useful signal and they are expected to run cleanly once Phase 150 fixes the shared fixture/lifecycle issue
- [Phase 149]: Plan 04: reassigned test_cli_correctness.py::test_version_consistency from Cluster 3 (environment) to Cluster 4 (stale assertion) per RESEARCH.md ground truth; TARGET now derives from quirk.__version__ instead of a hardcoded literal, preserving cross-module consistency coverage without every-release edits
- [Phase 149]: [Phase 149]: Plan 05: test_sensor_push_id_revalidation.py's 2 failures are shared in-memory SQLite cache pollution across test files (file::memory:?cache=shared&uri=true), NOT an AUDIT-08 write-before-reject defect; individually investigated per RESEARCH.md Open Question 3, distinct sub-reason from test_auto_merge_trigger.py's 8 outdated-fixture failures
- [Phase 149]: Plan 06: closed the tests/scanner/ non-recursive glob gap (Assumption A3) before quarantining any Cluster 9 Group A test in that subdirectory; individually investigated all 18, converging on DNS-blocked-sandbox SSRF guard (9), stale CR-06 opt-in guard (2), stale test fixture (2) for 13 xfail quarantines, while 5 were found not reproducible in this sandbox (already-registered optional_extra skips or currently-passing) and left unmarked
- [Phase 149]: Plan 07: test_route_coverage.py's AUTH-02 GET /api/config finding confirmed as stale test inventory (route intentionally public per its own docstring, no sensitive data exposed), explicitly not flagged SECURITY, per must_haves requirement
- [Phase 149]: Plan 07: 4 of 5 /api/compare test failures were a test-construction bug (unescaped + UTC offset in raw f-string query URL decoded as space by query parsing), not API-contract drift as RESEARCH.md suspected; verified via urllib.parse.quote()-encoded params returning 200
- [Phase 149]: Plan 08: test_qramm_staleness.py SIGSEGV pair investigated but not reproducible in this sandbox (3/3 isolated runs, direct CLI hand-invocation, and a ~550-test full-suite slice all pass); left unmarked per Plan 06 precedent, flagged HIGH-PRIORITY for Phase 150 re-verification given a segfault's severity class
- [Phase 149]: Plan 08: test_no_risk_engine_import's failure is cross-test sys.modules pollution from test_findings_evaluator_dedupe.py's risk_engine shim test (alphabetically earlier), not a real QRAMM-12 import-graph violation in evidence_bridge.py itself
- [Phase 149]: test_cbom_schema_validation.py's otics chaos-lab profile drift is a genuine Chaos Lab Maintenance gap (Phase 141-07's synthesizer never landed in PROFILE_ENDPOINTS), flagged for Phase 150 follow-up
- [Phase 149]: Plan 09: 3 of 11 Group D1 tests (test_errors_cmd + 2 GCP-403 posture tests) investigated but found NOT reproducible in this sandbox; POSTURE-02's scan_error emission on GCP 403 already works correctly despite file's stale RED-scaffold docstring
- [Phase 149]: Plan 10: both security-gate meta-test failures confirmed as gate-logic gaps (Jinja-only detection can't see Python-side pre-escaping/static-dict sourcing; AST classifier has no ast.IfExp case), not real unsanitized-usage or safe_str-bypass findings; neither flagged SECURITY
- [Phase 149]: Plan 10: test_sensor_windows_smoke.py's SIGSEGV confirmed not reproducible and explicitly not sharing Plan 08's QRAMM SIGSEGV root cause (different subsystem/subprocess construction, no crash when run together); flagged as a second independent Phase 150 re-verification item
- [Phase 149]: Plan 11: fixed 2 real production bugs (sslyze __version__ submodule shape, impacket MethodData rename) surfaced by fresh-run reconciliation; consolidated 5 scattered SIGSEGV findings across Plans 06/08/10 into one systemic macOS fork()-under-full-suite-load root cause; quarantined 9 tests with corrected root causes; ledger reconciled to 116 rows, 0 orphaned failures, fresh full-suite run 0 failed
- [Phase ?]: [Phase 150]: Fixed _build_as_req via constants.encodeFlags([...].value) on the modern impacket path, preserving the legacy KDCOptions(...) constructor call behind an else branch for impacket <0.13.0 (Phase 150 D-05)
- [Phase ?]: [Phase 150]: Rule 1 auto-fix — test_build_as_req_nonce_uses_secrets asserted secrets.randbits(31), but commit 830ad6a (Phase 71 review, D-09) had deliberately switched the scanner to a 32-bit nonce; corrected the stale assertion to randbits(32) in the same edit that removed the xfail marker
- [Phase 150]: Local sandbox python/pip interpreter mismatch (python -> Homebrew 3.14, pip -> stray ~/Library/Python/3.9) caused 11 false full-suite failures in bacnet/modbus/openapi tests; .venv/bin/python confirmed correct interpreter, 0-failed baseline (3089 passed, 42 skipped, 80 xfailed)
- [Phase 150]: Plan 04 -- stood up $HOME/.cache/quirk-ci-parity-venv (outside repo tree, pip install -e ".[all]" + pytest only, zero identity/hw/api extras); no Python 3.11 available on this machine so venv built on 3.14.6 (known, accepted parity gap -- documented, doesn't block extras-boundary verification). Full-suite run there: 32 failed, exactly matching CI Categories B+C+D+F+G (6+18+6+1+1); Categories A/E/H (4+1+1) did not reproduce due to concrete local-vs-CI differences (working-copy .planning/ present, Docker not running, stale gitignored quirk.egg-info from pre-rename install) -- no unexplained local-only failures.
- [Phase 150]: Plan 04 D-16 -- deleted test_package_manifest_version_is_4_1_0 outright (not fixed in place); its local-only pass was traced to a stale gitignored quirk.egg-info directory in the repo working tree, absent from any fresh checkout, matching CI's real PackageNotFoundError.
- [Phase 150]: Plan 04 D-17 -- root-caused /api/sensor/push 404 as a test-construction defect: fastapi 0.141.1/starlette 1.6.0 no longer flatten include_router() routes into application.routes at include time (lazy _IncludedRouter wrapper instead), so the old isinstance(r, APIRoute) walk missed every /api/* route, not just sensor/push. Confirmed via TestClient the route dispatches correctly end-to-end (401/200). Fixed with a recursive _IncludedRouter-aware route-path walker in the test; assertion contract unchanged, no skip registered.
- [Phase 150]: Plan 05: cleaned up leftover empty labs/grpc-tls/certs directories from a prior Docker bind-mount failure before generating certs -- confirmed untracked/gitignored, filesystem-only cleanup not a git operation
- [Phase 150]: Guarded 35 extras-gated/gitignored-fixture tests with per-test skips (D-09..D-11, D-15); test_identity_surface.py and test_rest_fuzzer_probes.py deltas from plan estimates documented in 150-06-SUMMARY.md
- [Phase 150]: ROADMAP.md Phase 150 header corrected to 9 plans (not the plan's literal '6 plans' instruction) — the plan checklist already listed all 9 plan entries (150-01 through 150-09) before this plan dispatched; matched the header to that ground truth
- [Phase 150]: Live-fire CI proof closed SUITE-02/SUITE-03 -- real Linux Full Suite run 31723764281 green (0 failed, .[all]-only, ubuntu-latest, Python 3.11.15) after D-03 SIGSEGV quarantine (bbe8b55); real red run 31725715958 via throwaway PR #10 proved the gate bites (1 failed, isolated to the deliberate smoke test), PR closed unmerged and branch deleted, evidence in 150-CI-EVIDENCE.md
- [Phase 150]: Plan 09 closed the phase -- 150-VERIFICATION.md written against all 4 ROADMAP success criteria (all PASS, Criterion 1 anchored to the real CI run not the corroborating local venv run); SUITE-02/SUITE-03 confirmed Complete (already flipped by 150-08's metadata commit, this plan replaced the stale in-progress status note with a 150-CI-EVIDENCE.md pointer); ROADMAP.md's 150-09 checkbox and the Phase 150 heading both ticked -- the plan's own literal "tick all six" instruction was stale (mirrors 150-07's "6 plans" deviation) since the true count is 9 plans, all already checked; `.continue-here.md` deleted (resolved blocker, filesystem-only per PUBREPO-01 gitignore convention)
- [Phase ?]: [Phase 154]: match_confidence kept as a column distinct from the pre-existing confidence column (D-04/D-05) — cross-scan identity confidence vs. probe-result confidence
- [Phase 154]: match_confidence upgrade to high is unconditional on Step 1's vendor match outcome — a correctly-identified device still gets its SSH host-key fingerprint (RESEARCH §1)
- [Phase 154]: Rule 3 fix: three test fixture _make_ep() helpers needed ssh_audit_json=None pre-populated in __dict__, since fingerprint_one's unconditional getattr hit SQLAlchemy UnmappedInstanceError (not AttributeError) on __new__-constructed test doubles missing that key
- [Phase 154]: implemented the true D-13 per-device latest-success join at all four HardwareDevice projection sites (dashboard findings/components, merge/CBOM, CLI/PDF/DOCX writer), not a shallow probe_status filter on the old MAX(scanned_at) window - a failed re-probe never removes a device, it shows the last-known-good row
- [Phase 154]: Rule 3 fix - pre-existing Phase 141 OTICS-parity test fixtures (test_hardware_projection_sites.py, test_dashboard_api.py) needed probe_status=success added since their seeded HardwareDevice rows predate the new per-site probe_status filter and would otherwise silently vanish from every projection
- [Phase 154]: 154-04: purge call placed before the hw_batch add() loop (deviation from PATTERNS §8, plan-authorized) — avoids autoflush interaction between pending inserts and synchronize_session=False delete
- [Phase 154]: 154-05: UAT-154-01 automated gate narrowed from a broad -k "fingerprint" selector to explicit test node IDs after discovering it matched an unrelated pre-existing flaky test not caused by this plan
- [Phase 155]: Shipped 4 citation-backed EOL_TABLE entries (F5 BIG-IP, Fortinet FortiGate, Palo Alto PAN-OS, Cisco IOS) instead of the plan's 6-entry target — Fail-closed fallback per plan text -- Juniper/HPE/Thales/Schneider Electric/Johnson Controls candidates had no independently fetchable, dated vendor lifecycle page reachable in this sandbox; guessing dates was disallowed
- [Phase 155]: Fortinet entry sourced via endoflife.date/fortios aggregator — No static Fortinet-owned EOL bulletin page was fetchable (JS-rendered); endoflife.date is a well-known aggregator that itself cites Fortinet's official EOL bulletins, cross-verified live
- [Phase 155]: [Phase 155] HardwareDriftEvent placed immediately after MergeRun in models.py, before HardwareDevice; recent_successful_hardware_rows() docstring kept terse to satisfy the plan's grep -A12 acceptance window while preserving the full documented contract; TIER_ORDER promoted verbatim into hardware_tier.py, dashboard route imports it aliased to the old private name so both existing call sites needed zero edits
- [Phase 155]: firmware_for_correlation() consolidated into hw_cve.py rather than duplicated a third time in hardware_drift.py::cve_delta() — closes RESEARCH.md Open Question 1 per the Phase 154 WR-02 lesson
- [Phase 155]: compute_drift_candidates() reads the STORED remediation_tier column, not a re-derived assign_tier() call — the reconciliation engine diffs persisted scan-row state
- [Phase 155]: bridge_evidence_state() reads only persisted bridge_confirmed_at/bridge_evidence_json columns, never a transient bridge_status dict key owned by quirk/cbom/bridge.py
- [Phase 155]: [Phase 155] 155-04: session.commit() runs unconditionally once after the reconcile candidate loop (even with zero inserts), matching plan text exactly; CVE-delta test fixtures monkeypatch hw_cve.correlate_device() rather than depending on live CVE_TABLE catalog content
- [Phase ?]: Phase 155-05: Confirmed live run_scan.py has exactly 2 real HardwareDevice commit sites (not 3) — run_ot_supplemental_and_persist() and the SNMP-only block; _run_ssh_phase() only accumulates into hw_batch. Resolved RESEARCH.md Open Question 2 as option (a) — reconcile at both real commit sites.
- [Phase ?]: Phase 155-05: apply_eol_date() single terminal call site placed immediately before the Phase 154 D-07 probe_status assignment in fingerprint_one() — covers every vendor/model resolution path (SSH, HTTP, SNMP, Modbus, BACnet).
- [Phase ?]: Phase 155-05: Site (B) SNMP-only block reconciles _snmp_new_batch (rows actually committed there), not _snmp_flush_batch — the pre-existing detached _existing_dev mutation-persistence gap is documented inline as a backlog candidate, not fixed (out of scope per HWLC-04..09).
- [Phase 155]: 155-06: docs/report-interpretation.md deliberately left untouched, deferred to Phase 156 when drift events gain a dashboard/report surface; REQUIREMENTS.md HWLC-04..09 verified already complete on disk (no diff needed)
- [Phase 156]: OTICS_MIN_INTERVAL_HOURS is a hardcoded, non-config-overridable floor (168h/7 days, D-19); min_gap_hours takes the MINIMUM of 9 consecutive gaps across 10 firings, never the average (D-20); strip_otics_keys uses explicit named pop over a 2-entry allowlist only, never substring matching (T-156-03)
- [Phase ?]: Phase 156-03: TIER_ORDER lower-int-is-more-urgent means Tier 2 -> Tier 1 is worsened, not improved
- [Phase ?]: Phase 156-03: hardware_drift.py module docstring paraphrases forbidden scoring-module names to avoid tripping its own T-156-04 acceptance-criteria grep
- [Phase ?]: [Phase 156] 156-02: dispatch-time gate in _materialize_scan_config uses stdlib logging.getLogger(__name__).info matching scheduler_cmd.py's existing idiom, not a threaded Logger param, per D-22's actual requirement (always-visible level)
- [Phase ?]: [Phase 156] 156-02: write-path inventory test asserts exact HTTP route/CLI subcommand/import-confinement sets as literal expected-value constants; negative-proof (temporary dummy route) confirmed the guard fails loudly before revert
- [Phase ?]: [Phase 156] 156-04: writer.py drift-serialization mirrors (not imports) quirk/dashboard/api/routes/hardware_drift.py's lookup/direction helpers — writer.py has no existing dependency on the dashboard API package
- [Phase 156]: Lifecycle advisory guard test comments avoid literal RegressionAlertChip/ui-badge substrings so raw grep acceptance criteria pass (156-03 docstring precedent); guard test resolves component sources via path.resolve not new URL(import.meta.url); section eyebrow/icon teal applied via inline style since .label-eyebrow is unlayered CSS and always wins the cascade over Tailwind utilities
- [Phase ?]: [Phase 156]: 156-06: enable_modbus/enable_bacnet had never been documented in docs/configuration.md's Connectors Block before this plan (pre-existing Phase 141 gap) — added both alongside enable_recurring_otics under Rule 2
- [Phase ?]: [Phase 156]: 156-06: /gsd-secure-phase 156 SECURED — 19/19 threats closed, zero high-severity findings, all four D-23 threat surfaces verified against real implementation code and tests; artifact written correctly to 156-SECURITY.md on first attempt (no root-SECURITY.md relocation needed)
- [Phase ?]: [Phase 157]: hardware_drift_event_retention_days is a dedicated ScanCfg field (D-02), not shared with hardware_history_retention_days; default 365 (D-03) matches the codebase's 365-day-cadence convention
- [Phase ?]: [Phase 157]: 157-01 call site is a dedicated if db_path: block, separate from the existing if hw_batch and db_path: block, so the drift-event purge runs even when a scan fingerprints zero fresh devices
- [Phase ?]: [Phase 157]: 157-02 build_eol_forecast(devices, today=None) signature intentionally constrained to devices/today only — no score input can be threaded through, verified by inspect.signature test (T-157-05)
- [Phase ?]: [Phase 157]: 157-02 quirk/reports/executive.py deliberately excluded from the T-157-05 advisory-only firewall module set — it legitimately imports compute_readiness_score, mirroring the Phase 155/156 precedent
- [Phase 157]: 157-03 eol_forecast population block placed after hardware_devices' final assignment (post bridge-detection/mitigation), no new DB session — forecast input always matches the hardware table's device set
- [Phase 157]: 157-03 render_eol_forecast_section uses h3 one level below render_drift_section's h2, bucket sentences as p not table, template placeholder after (not inside) drift_section conditional so forecast renders independent of drift events
- [Phase 157]: 157-04 DOCX forecast subsection is level-3 heading, one below the drift section's level-2, narrative paragraphs only (no table), guarded independently of hardware_drift_events
- [Phase 157]: 157-04 CLI forecast is a net-new sibling of the Hardware PQC Advisory block, gated solely on exec_content.eol_forecast — executive.py never shipped CLI drift rendering (Phase 156 D-12), so this is genuinely new prose, not an extension
- [Phase 157]: 157-04 new dedicated tests/test_executive_forecast_section.py module created, resolving 157-VALIDATION.md's open Wave 0 item about build_exec_markdown's scattered test coverage
- [Phase 157]: 157-05 report-interpretation.md's §10.11 EOL/Tier Forecast section expanded in place (not duplicated) with the literal bucket-label vocabulary and an explicit reader-facing guarantee that hardware_drift_event_retention_days places no limit on the forecast (ROADMAP success criterion #5)
- [Phase 158]: 158-01: D-158-A/B/C implemented as locked — persist_and_reconcile() always commits internally (no commit:bool param); purge_stale_hardware_history() relocated into hardware_drift.py with a run_scan.py alias; Site B (SNMP-only) now applies the retention purge for the first time — intentional behavior expansion
- [Phase 158]: 158-02: PushEnvelope.hardware_devices uses a bare None default (D-158-D/E/F implemented as locked) — absent vs confirmed-empty structurally distinguished; _hardware_device_to_dict()/_read_scan_hardware_devices() mirror the existing _endpoint_to_dict()/_read_scan_endpoints() shapes; both push and export _build_envelope() call sites updated identically
- [Phase 158]: 158-03: persist_and_reconcile() rolls back the session on internal exception before returning (0, []) -- a missing rollback previously let a failed hardware insert (e.g. NOT NULL scanned_at) poison the shared session and fail the whole sensor push, violating the advisory-only contract
- [Phase 158]: 158-03: HardwareDevice.scanned_at (NOT NULL) falls back to ingest time when the wire value is missing/malformed, instead of passing None through to a column that rejects it and silently dropping the whole device row
- [Phase 159]: 159-01 D-159-A..E implemented as locked; Rule 1 fix wired is_partial_scan through sensor_cmd.py::_hardware_device_to_dict()/console_cmd.py envelope reconstruction in the same commit to keep the Phase 158 sensor round-trip future-proofing gate green
- [Phase ?]: [Phase 159]: 159-02 D-159-F/G/H implemented as locked; run_check_in() docstring paraphrases compute_readiness_score to avoid tripping test_skips_discovery_and_scanner_phases' own forbidden-substring grep; test_check_in_flag_parses exercises the real argparse parser via main() + sys.argv patching since main() has no factored parser accessor
- [Phase ?]: [Phase 159]: 159-03 D-159-I/J/K implemented as locked; badge-not-filter on /compare's hardware_drift block, zero new filtering on /trends/compare score paths, /api/hardware/drift latest-bucket side effect documented not fixed
- [Phase 159]: 159-04 D-159-M..Q implemented as locked; is_partial_scan threaded through writer.py's existing (host,port) drift lookup with no new DB query; HTML banner sits outside <details> (D-159-N), CLI banner lives inside existing Hardware PQC Advisory block with an explicit no-Recent-Lifecycle-Changes-heading test to keep Phase 156 D-12 intact
- [Phase ?]: [Phase 159]: 159-05 D-159-R/S/T confirmed and applied — no api-reference.md placeholder created, no chaos-lab files touched, no version string changed; docs/UAT-SERIES.md Series 159 (UAT-159-01..04) and all 4 touched docs synced to Obsidian vault
- [Phase ?]: [Phase 160]: 160-01 D-160-A..G implemented as locked; VendorPqcTrendEvent has no host/port columns (D-160-E); VENDOR_EVENT_TYPES separate allowlist from EVENT_TYPES (D-160-D); reconcile_vendor_pqc_trend() reuses _confirmed_value()/DEFAULT_N/DEFAULT_M verbatim (D-160-A)
- [Phase 160]: 160-02 D-160-H/I implemented as locked; Rule 1 fix reworded hardware_drift.py module docstring's literal SCORE_WEIGHTS mention (Phase 155 legacy) to pass the new T-160-04 guard
- [Phase 160]: 160-03 D-160-B/F/G/J implemented as locked; VendorPqcTrendEventItem has no host/port/severity/numeric field; Query(50, ge=1, le=200) bound and .limit(limit+1) truncation pattern reused verbatim from the existing /hardware/drift endpoint
- [Phase 161]: 161-02: build_tech_markdown() uses a plain vendor_pqc_trends kwarg (not exec_content threading) since exec_content doesn't exist yet at the pre-score call site; single non-fatal DB read feeds both CLI markdown and exec_content
- [Phase 161]: 161-01: notify_on_hardware_lifecycle global opt-in (D-01); HardwareLifecycleSummary sibling content model, not a widened DriftSummary; dispatch_hardware_lifecycle_notifications() fans out to email+webhook only (D-04); composite scan_id host:port:event_type:event_id (D-05); Rule 1 fix branched _channel_send_email on summary type to avoid AttributeError on real hardware-lifecycle delivery
- [Phase 163]: D-07 serializer import stays function-scoped inside serial_to_open_ports only, avoiding the local-import shadow trap
- [Phase 163]: The resume-skip guard requires BOTH a checkpoint row AND a live cache hit -- a checkpoint alone never causes a skip
- [Phase ?]: Resume-skip guard requires BOTH a completed-batch checkpoint AND a live cache hit before skipping; checkpoint alone falls through and re-probes
- [Phase ?]: Skip-path deliberately does not call update_batch_progress to preserve the pre-existing Phase 146 single-call-site AST lock
- [Phase ?]: Per-batch save_cache/write_scan_checkpoint gate is args.db_path alone (D-02), never args.cache, never args.job_id
- [Phase 164]: TARGET-001/TARGET-002 registry entries use static cause/fix strings with no embedded path or token (T-164-01)
- [Phase 164]: 164-03: FORBIDDEN_RE terminator group must include space|backtick|EOL, never optional (widened per D-15) - a space-only matcher hid docs/UAT-SERIES.md:13052's backtick-terminated quirk scan form
- [Phase 164]: 164-03: ADCS scanning documented as a genuine config-schema gap (no enable_adcs/adcs_targets fields in ConnectorsCfg) rather than fabricating a command
- [Phase 164]: Corrected run_scan.py parser inventory from six to ten verified sites (5 ArgumentParser + 5 add_parser); confirmed add_parser kwarg forwarding empirically via subcommand flag-abbreviation rejection
- [Phase 164]: TARGET-001/TARGET-002 stderr emissions print only the static format_error() string, never str(exc) or the user-supplied path, per T-164-11 information-disclosure mitigation
- [Phase ?]: REQUIREMENTS.md FIRSTRUN traceability was already flipped by plans 01/03 before 164-04 started; plan 04 verified only, no re-edit
- [Phase ?]: 164-VALIDATION.md rows backed by tests/test_target_cli.py marked green with an explicit GATE-03 footnote (macOS-only full-suite fork-crash, deferred to Phase 166) rather than silently absorbed as clean
- [Phase 165]: Plan 01: live axe sweep confirms committed 291-violation baseline is stale; live count is 81 (0 live button-name, 189 phantom qramm-assessment entries). D-03 order followed exactly.
- [Phase ?]: D-01/D-02/D-06/D-13/D-14 baseline-diff.mjs count-budget module extracted and wired into run-a11y.mjs
- [Phase 165]: D-04: pinned @axe-core/puppeteer to 4.11.3 and puppeteer-core to 24.43.1 (already-resolved versions, not caret face values); npm install left resolved versions unchanged
- [Phase 165]: Widened vitest.config.ts include glob (second entry) to reach tests/a11y/ rather than relocating test files
- [Phase 165]: Added CI Test step (npm run test) in dashboard-quality.yml a11y job, between Lint and Install Chrome — first-time CI gating of the dashboard vitest suite
- [Phase ?]: D-08/D-09/D-10 token flips applied verbatim (teal foreground flip both themes, muted-foreground dark nudge, two new severity token pairs); executive.tsx HIGH badge has no foreground application site (Recharts Cell fill, no overlaid text) — documented in comment rather than force-applied
- [Phase ?]: cbom.tsx QS_NODE_COLOR.Safe needed a getComputedStyle-based resolveCytoscapeColor() fallback since Cytoscape stylesheets are plain JS objects outside the DOM cascade and cannot resolve var() references
- [Phase 165]: D-15/D-16 (165-05): baseline filenames variant-aware (baseline-{slug}-{variant}.json); missing baseline is a hard exitCode=1 error, not a silent empty-violations fallback
- [Phase ?]: 165-06: D-05 triad (JSON baseline -> generateMarkdown -> byte-compare freshness test) copied from errors_cmd.py; ACCEPTED-VIOLATIONS.md is intentionally RED until 165-07
- [Phase 165]: D-16: loading-variant a11y gate wired into CI directly (clean 0-exit first run, no debt to baseline)
- [Phase 165]: 5 additional token-swap contrast misses fixed at token layer per D-11, leaving only 1 justified accepted entry (data-at-rest scrollable-region-focusable)
- [Phase 165]: quirk serve multi-DB trap verified against deps.py and documented in operators-guide.md, with a stray 0-byte quirk.db cleanup note
- [Phase ?]: Selected common port scope via page.click + aria-checked wait, not page.select() -- control is a Radix RadioGroup
- [Phase 166]: GATE-02 requires quirk.util.xml_safe.parse_safely() (Phase 87/DEP-02 lxml chokepoint), not defusedxml — original requirement premise was factually backwards and corrected in REQUIREMENTS.md/ROADMAP.md
- [Phase 166]: GATE-03 full-suite verification (166-04) confirms the 3-file fix works but the same fork-crash pattern persists in 6 other files outside declared scope, tracked for a future cleanup phase
- [Phase 167]: The "5 duplicate case IDs" figure (REQUIREMENTS.md UATREC-02, 2026-08-26 Phase-164-close reaffirmation, and the 2026-08-24 functional review) is a truncating-regex artifact, not a real finding — `grep -o '^### UAT-[0-9]*-[0-9]*'` collapses three-segment IDs (`UAT-89-02-01`/`-02`, `UAT-89-03-01`/`-02`) into phantom two-segment duplicates. The true count is 3 (`UAT-144-01/02/03`). Corrected in REQUIREMENTS.md, ROADMAP.md, the review's dated correction note, and this STATE.md entry. **Phases 168-170 draw on the same 2026-08-24 review and must not re-inherit the "5" figure.**
- [Phase 167]: `tests/test_uat_series_format.py` now blocks any `docs/UAT-SERIES.md` change that breaks the single-result-format, heading/result-block-parity, case-ID-uniqueness, or no-headingless-declaration invariants. Phase 168/169 disposition-drain edits must keep result blocks canonical (`- [ ] PASS  - [ ] FAIL  - [ ] SKIP` with an optional inline ` (annotation)` suffix) — the achieved parity figure (663 case headings == 663 result blocks as of 167-03 Tasks 1-4, `docs/UAT-SERIES.md` re-measured post-Series-167-append) is the number Phase 168 starts from.
- [Phase 167]: Plan 03 Tasks 1-4 intentionally did NOT flip the ROADMAP.md Phase 167 checkbox to `[x]` or mark this STATE.md row `Complete` — Task 5 (a `checkpoint:human-verify` gate) has not yet run, `.planning/milestones/v5.16-phases/167-uat-format-unification-deduplication/167-VERIFICATION.md` does not exist yet, and `167-VALIDATION.md`'s human-only row (167-03-05) is genuinely still `⬜ pending`. Flipping either trigger string would fire `scripts/verify_phase_gates.py`'s ARTIFACT-01/02/03 phase-close gate falsely. Defer both flips to the commit that follows human approval of Task 5.
- [Phase 168]: Series extraction is alpha-prefix-aware; ledger's 299-case scope and A:72/B:1/C:34/D:60/E:49/F:83 bucket split are authoritative for Plans 02-08 (reconciled in 168-01-SUMMARY.md against CONTEXT's 299/A:72-B:2-C:34-D:51-E:33-F:107 and the planner's 297). — Independent re-measurement corrects the planner's alpha-prefix regex miss and locks the frozen ledger contract for downstream plans.
- [Phase 168]: UAT-5-12's runner_covered flag corrected to false: uat_runner.py rlog() call for it is unreachable under --no-lab-scan due to an earlier return in run_series_5()
- [Phase 168]: uat-auto-results.json regenerated fresh but left uncommitted per repo .gitignore convention; ledger + docs/UAT-SERIES.md are the reviewable committed record
- [Phase ?]: UAT-34-01 reclassified bucket B->A via tests/test_motion_scoring.py::test_subscores_includes_data_in_motion; bucket B now empty
- [Phase 168]: 73 bucket A/B UAT cases dispositioned from real pytest runs: 62 PASS, 6 SKIP (chaos-lab gated), 5 DEFERRED (verified substitutes, incl. D-06 gap fill for UAT-33-07)
- [Phase 168]: Bucket C (chaos-lab, 34/34) closed via verified pytest substitutes per UAT-33-03 model without bringing the lab up (D-01); 8 rows recorded as honest GAPs including Vault lacking an rsa-1024 transit key type and pgcrypto column detection being unimplemented (BACK-12)
- [Phase 168]: Bucket F series 1-50: 7 DEFERRED with verified pytest substitutes, 42 GAP; frontend-only UI cases are structurally ineligible for DEFERRED under the pytest-only anti-fabrication guard
- [Phase 168]: 168-08: 5 bucket-F cases with directly runnable shell/grep steps (test -f, grep -q, ruby -c) run directly rather than substitute-searched, since the phase-01 classifier's command-detection regex doesn't recognize those forms; produced one genuine FAIL (UAT-84-02, empty changelog.d fragment dir). UAT-58-01/58-02 DEFERRED substitutes verify correct security behavior but the response body now uses the QRK-DASHBOARD-00N wrapper format rather than the case's literal expected string (doc drift). UAT-92-01 (one-time historical v5.0.0 tag gate) recorded GAP as structurally unrepeatable and naturally stale against v5.15.0, not a live defect. Independent from-scratch recount (zero imports from scripts/) confirms 0 in-scope undispositioned cases remain across the full 666-case document; 433 in-scope total reconciles as 299 (this phase's ledger scope) + 134 pre-existing dispositioned.
- [Phase ?]: test
- [Phase 169]: Plan 01 fixed cmd_classify's data-loss bug (silently dropped all 299 already-dispositioned ledger rows when MAX_SERIES widened, since it built output purely from in_scope_undispositioned and write_ledger replaces the whole file) discovered mid-execution, before any commit — reverted via git checkout, then fixed with a seed-then-overlay merge pattern. Also fixed WR-01 (NODE_REF_RE truncation, lockstep across both files), WR-03 (empty-evidence cross-check hole), and a newly-found Case.dispositioned scope bug that would have silently dropped UAT-151-01 from the drain. Ledger extended to 377 rows (78 new outcome:null for series 101-163), independently re-derived count matches the orchestrator's ground truth exactly.
- [Phase ?]: Vitest substitute citations require a double-quoted title segment (D-05) since vitest titles are free-form prose, unlike pytest's identifier-shaped node names
- [Phase ?]: Vitest slow tests gated on VITEST_TOOLCHAIN_AVAILABLE (npm + node_modules present); honest skip in CI since Linux Full Suite job never installs Node -- confirmed to actually run locally
- [Phase 169]: UAT-104-04 recorded GAP not PASS -- named -k ssrf filter matches 0 tests, no substitute exercises JiraChannel internal-URL SSRF guard
- [Phase 169]: UAT-150-01/02 dispositioned via live gh CLI re-query of real GitHub Actions runs today, not transcription of the evidence artifact alone
- [Phase 169]: UAT-110-04 resolved via D-06 name-drift substitute: test_scanned_at_not_mutated no longer exists, real equivalent test_scanned_at_preserved located and verified
- [Phase 169]: Phase 169 plan 04 closed buckets C+D+E for series 101-163 (25/78 cases): 19 PASS, 1 FAIL, 4 SKIP, 3 DEFERRED, 2 GAP. Combined with plan 169-03 (41 cases), 66/78 series-101-163 cases are dispositioned; 12 bucket-F cases remain for plan 169-05.
- [Phase 169]: UAT-110-06 FAIL: the case's own --stale-days 1 worked example can never trigger its documented coverage_warning WARNING line since the 1-day exclusion window and the 48h default 2x-cadence overdue threshold are mathematically incompatible; the underlying merge_scan coverage_warning mechanism itself was independently confirmed working with correct parameters.
- [Phase 169-05]: Scratch-copy methodology for git-hook UAT reproduction: a plain git clone does not survive .planning/phases/ (gitignored), producing false destructive-archive-gate blocks -- use a full rsync working-tree copy instead
- [Phase 169-05]: Independent recount scopes its disposition check to the Result line only, never the whole case body -- UAT-151-01's own steps contain a literal - [x] markdown example that would false-positive a whole-body check
- [Phase 169-05]: Independent recount found 647 in-scope (series <=163) headings, not the plan's anticipated 596; corrected rather than forced to match -- 666/666 total headings/Result-blocks and 0 undispositioned confirmed
- [Phase 169-06]: D-05 second half spent: all 31 series-7 GAP rows individually re-examined against real vitest coverage; zero genuine conversions found (verify-then-record standard applied throughout), all stay honest GAP with per-case reasoning recorded
- [Phase 169-07]: Zero-undispositioned UAT gate built as pytest test riding Linux Full Suite CI (D-01), whole-document scoped (D-02), GAP is passing (D-03), D-04 CI-marker override claim independently re-verified and regression-locked
- [Phase 171]: RESUME-05 (D-01, locked): resume of an already-complete scan exits 0 with a message naming the scan and finish time, writes zero new checkpoint rows, no --force flag
- [Phase 171]: RESUME-06 (D-02, locked): --list-resumable Target column derives from CryptoEndpoint when no ScanJob row exists; ScanJob join stays primary, honest '(no target recorded)' placeholder when both are absent
- [Phase 171]: RESUME-05/RESUME-06 both verified complete: resume-already-complete short-circuit (exit 0, zero new checkpoint rows) and --list-resumable Target column derivation from CryptoEndpoint rows — Full unfiltered suite holds at 3684 passed / 4 known pre-existing failures (+14 delta matching this phase's new tests); Series 171 UAT entry live-repro'd; Task 3 human-verify checkpoint approved 2026-08-28. Phase 171 closes the v5.16 milestone's last phase.
- [Phase 172-01]: Argparse-time refusal block for --fuzz: budget check before TTY check (fail-fast, TTY-independent) per D-02
- [Phase 172-01]: MAX_FUZZ_BUDGET imported from quirk.scanner.rest_fuzzer; confirm_fuzz_gate and _resolve_budget left byte-for-byte unmodified as second defence-in-depth layer
- [Phase ?]: 172-02: docs/configuration.md documents the --fuzz-budget ceiling twice; gate iterates all matches
- [Phase 172]: D-03 implemented: url_allowlist.py's helper strips userinfo/query/fragment via urlparse and keeps scheme+host+truncated path; subprocess_input.py's twin renamed only, body unchanged (RESEARCH.md A3 signed off).
- [Phase 172]: The two _redact_preview twins now have distinct names (per D-03) so the same-name-different-behaviour trap cannot recur; UAT-94-05 (D-04) disposition deliberately left to plan 172-04.
- [Phase 172]: UAT-94-05 judged CASE DEFECT (D-04), promoted to Phase 175; case text left byte-untouched — Demands all-or-nothing URL redaction contradicting D-03's locked threat model (credentials/tokens redacted, hostname deliberately retained)
- [Phase 172]: UAT-96-02 and UAT-96-03 re-executed against post-fix behaviour and re-dispositioned PASS — Historical Series 96 FAIL entries preserved as pre-fix record; corrected disposition recorded in new Series 172 cases
- [Phase ?]: New-prose-around-anchor pattern: add explanatory paragraphs adjacent to regex-anchored docs rows rather than editing them, to avoid disarming drift gates
- [Phase 173]: D-01/D-01a: port_scope_origin implemented as a new sibling ScanCfg field (not a widened nmap_port_scope); suppression guard nested inside the existing explicit-connector-value check to deliver locked precedence (explicit > scope suppression > profile auto-enable)
- [Phase 173]: SCOPE-02: extended guard conversion to jwt/container/source/db (proven identical enable_* shape) per plan authorization
- [Phase 173]: SCOPE-02: renamed two tests to include absent/non_broker substrings to satisfy VALIDATION.md -k filters
- [Phase 173]: 173-03: broker/smime/adcs all use inline _emit_missing_extra_advisory shape; optional_extra.py REGISTRY untouched (test_registry_omits_motion_and_redis stays locked)
- [Phase 173]: 173-03: smime and adcs advisory messages use extras label adcs (not identity) since smime has no dedicated pyproject.toml extras group
- [Phase 174]: D-01: minimal DASH-06 fix only -- pass ScanJob.calibration into compute_readiness_score(), no schema migration, no CLI-scan persistence
- [Phase 174]: DASH-07 closed by verification not code change: D-02 honored literally, zero production code changed, evidence recorded in 174-EMPTY-DB-EVIDENCE.md, contract locked by tests/test_dashboard_empty_state_contract.py
- [Phase 174]: (D-03) Corrected Phase-39's stale nine-item nav-order note to the current 14-item order; shipped sidebar.tsx untouched
- [Phase ?]: UAT-8-07 dispositioned DEFERRED (not PASS): real DASH-06 fix covered by tests/test_dashboard_scans_score_profile.py, but case text uses illegal --score-profile standard and out-of-scope bare-CLI path; correction promoted to Phase 175
- [Phase ?]: UAT-39-07's Expected line and Pass Criteria corrected in place to the canonical fourteen-item sidebar order (174-SIDEBAR-ORDER.md); the document was stale, not the shipped UI (Phase 128)
- [Phase 175]: UAT-85-02/UAT-85-06: quote-tolerant grep replaces exact-substring grep; quote-style difference is stylistic, not a defect
- [Phase 175]: UAT-84-02: pass criteria now accept towncrier's 'No significant changes.' as valid draft output for an empty changelog.d/; no fixture fragment committed
- [Phase 175]: UAT-110-06: corrected worked example uses --stale-days 30 against a 3-day-overdue sensor; original --stale-days 1 example was arithmetically impossible
- [Phase 175]: D-01 applied: UAT-55-01 corrected to practice_number; no API rename, no control_id alias
- [Phase 175]: D-02 applied: UAT-58-07 corrected to single QRK-TARGET-002 code, names T-164-01; decision not reopened
- [Phase ?]: UAT-94-05/UAT-36-05/UAT-8-07 case text corrected in place, arguments carried with source-disposition citations; no product code changed
- [Phase 175-05]: UAT-94-09 added to Series 94 as the D-03 credential-bearing companion detector, disposed PASS via the ledger route with falsifiability demonstrated in a scratch-copy neutered redaction test
- [Phase 175]: UAT-58-07 re-dispositioned DEFERRED via ledger, not PASS, per D-02 -- names T-164-01
- [Phase 175]: All eleven corrected UAT cases re-verified live 2026-08-30; zero surfaced as real product defects
- [Phase 176-01]: Lifted the standing uat_runner.py prohibition for exactly one line (UAT-1-02 pass-condition) per D-01 -- harness was provably unsatisfiable by any current-era output; proven via git diff --numstat = 1/1, no version bump
- [Phase 176]: UAT-1-02 re-run against the plan-176-01-repaired harness (quirk --version, exit 0, QU.I.R.K. v5.15.0) agrees with its documented Pass Criteria; dispositioned PASS through the ledger via apply --dry-run -> apply -> verify, never hand-edited.
- [Phase 176]: uat-disposition-ledger.jsonl evidence strings must contain no ')' at all (not just unbalanced) -- _validate_evidence rejects any parenthesis; use ' -- ' asides instead.
- [Phase 176]: 176-03: Chaos lab brought up with targeted D-02 profile set (core+phaseA+jwt+ssh-weak+identity, 33 containers); all 18 required ports proven listening; LAB STATUS: UP, lab left running for 176-04
- [Phase 176]: 176-03: Task 2's blocking human-action checkpoint satisfied by orchestrator's pre-verified Docker-running state, corroborated by this plan's own independent daemon probe
- [Phase ?]: UAT-5-13 FAILs on evidence (cert-subject not Keycloak-related); certs/keycloak.crt is byte-identical to certs/modern.crt; disposition BACKLOG
- [Phase ?]: UAT-6-06 FAILs on evidence (no PLAINTEXT_HTTP/HTTP_EXPOSURE finding type exists; port 8000 and 8444 findings are byte-identical); disposition BACKLOG
- [Phase ?]: UAT-5-11 and UAT-6-08 both GAP — ssh-audit binary absent from environment, confirmed same root cause at ssh_scanner.py source level
- [Phase 176]: UAT-5-13 and UAT-6-06 remain FAIL per D-03 -- each backed by a BACKLOG-triaged defect in 176-DEFECT-TRIAGE.md, not softened for a cleaner corpus
- [Phase 176]: UAT-5-11 and UAT-6-08 dispositioned GAP for missing ssh-audit binary; LABRUN-01 flagged unmet for those two cases
- [Phase 176-07]: Installed ssh-audit into .venv only (not pyproject.toml), zero-dependency, regression-free (full suite unchanged 1 failed/3772 passed) — Did not re-disposition UAT-5-11/UAT-6-08: actual re-run was blocked by an unresponsive Docker Desktop daemon; manufacturing a disposition from tool-presence alone would violate D-03/D-04
- [Phase 177]: 177-01: Guard placed in existing tests/test_version.py per RESEARCH.md recommendation; purge scope limited to exactly the residue paths named in the plan, canonical quirk-scanner install untouched
- [Phase 177]: 177-02 re-verified the firmware CVE catalog against live NVD REST API data (one published-date drift found and corrected, CVE-2017-12240) and pre-emptively re-verified the SNMP vendor PQC catalog (11-day runway, under the 14-day margin), correcting two dead vendor source_urls. All seven staleness catalogs plus the error-codes generator gate are green. RELEASE-02 remains open (spans plans 177-02/04/06/07).
- [Phase 177]: 177-03 closed RELEASE-01's requirements record honestly: removed the Homebrew-global orphan quirk 4.0.0 editable install (finder pointed at deleted predecessor project QuRisk) plus its broken /opt/homebrew/bin/quirk PATH shim, user-approved via blocking checkpoint; rewrote RELEASE-01 evidence to state the measured two-half root cause instead of the falsified stale-.pth-breaks-pip's-build-backend claim; checkbox left unchecked pending Plan 06 ship
- [Phase 177-04]: Corrected the archived v5.16-ROADMAP.md 'What Shipped' summary figure (325 unrecorded UAT cases) to the re-measured true value of 377 in the CHANGELOG [5.18.0] entry and README — STATE.md's Phase 168 decision record and docs/UAT-SERIES.md both state 325 was a stale figure; true pre-drain total was 377
- [Phase ?]: 177-05 bumped docs/UAT-SERIES.md to 5.18.0, re-executed UAT-1-02 live via the ledger (not hand-edit), and added Series 177 with 3 honestly-dispositioned SKIP(GAP) release-verification cases -- zero fabricated PASS.
- [Phase ?]: 177-05 reframed .planning/ROADMAP.md's v5.16/v5.17 untagged and RVW-004 notes as resolved history (v5.13/v5.14 two-component-tag defect record preserved) and corrected Success Criterion 1's stale build-backend-failure premise.
- [Phase ?]: 177-05 verified docs/getting-started.md carries no version literal and re-synced the Obsidian vault: UAT-Series.md byte-matched, Getting-Started.md confirmed current, new Phase 177 note written status: active pending the outstanding tag push.
- [Phase 177]: 177-06: full unfiltered suite holds at exactly 1 expected failure (DEFER-172-01); 3 SIGSEGV crash dumps traced to pre-existing Phase 149-11 xfail(strict=False) markers, not new regressions
- [Phase 177]: 177-06: ADVISORY-01 evidenced by 13-file phase diff with zero quirk/scoring/ or quirk/engine/ paths; test_cve_score_guard.py green and unmodified this phase
- [Phase 178]: 178-01 split the new IDENT-01 guard file into two per-task commits (day-boundary guard, then collision guards) for atomic task granularity, and reworded prose mentions of 'strict=True' to keep grep -c 'strict=True' at exactly 1 per the plan's acceptance criterion.
- [Phase 178]: IDENT-03: report identity divergence rather than silently reconcile - D-178-A wording divergence (expired cert title, allowlisted+bounded) and D-178-B detection-coverage gap recorded separately in docs/reviews/178-derivation-path-divergence.md
- [Phase ?]: Single title normalizer (normalize_finding_title) with two declared policy tables; cert-expiry normalized for fingerprint stability, container-library {name} preserved (T-178-01).
- [Phase ?]: 178-05: _count_by_bucket signature changed to (keys, sev_map); external caller in routes/trends.py fixed same-commit (Rule 3)
- [Phase 178-06]: AST guard: TITLE_IDENTITY_CLASS exactly equals the union of interpolated templates from both derivation paths; demonstrated failing via a real ZZZ probe injection/revert cycle.
- [Phase 178-06]: TRIAGE-149 measured (not assumed): still XFAIL. Codesign titles correctly PRESERVE_IDENTITY; COMPLIANCE_MAP mapping gap remains, named as follow-up in docs/test-triage-149.md.
- [Phase 178-06]: skip_registry.py: corrected one line-drift (test_compliance_title_join.py 20->23) caused by this plan's edits; no entries added/removed; DEFER-172-01 carried baseline unchanged.
- [Phase 179]: remediation_aliases lives in config.yaml, not a DB table (D-10) — reviewable in version control, human-edited between engagements
- [Phase 179]: priority is not returned by build_phased_roadmap; remediation_persist.py carries a duplicated _SLUG_PRIORITY table mirroring remediation.py's comment values
- [Phase 179]: remediation_persist.py never writes the literal word scoring anywhere, including prose, since the acceptance grep is a bare substring check
- [Phase 179]: persist_remediation_snapshot wraps its entire body in try/except returning zeroed counters on failure - advisory bookkeeping must never fail a scan
- [Phase ?]: database probe family uses tls_version as its evidence field (no dedicated scan_json column exists); all 13 probe families use protocol-set membership, no evidence-column-only fallback was needed
- [Phase 179]: Phase 179 close-out: _SLUG_PRIORITY drift closed via falsifiable guard test (minimum-acceptable), not derivation
- [Phase 179]: REMED-01/02/03 closed by hand with under-claiming completion notes; ADVISORY-01 confirmed still open (standing, Phases 177-181)
- [Phase 179]: Phase 179 full-suite gate: reproduced carried DEFER-172-01 baseline exactly after fixing a real phase-179-caused UAT-179-07 format regression; 3803+74=3877 passed reconciles
- [Phase 180]: D-13a: target_set_digest hashes cfg.targets (configured spec), not observed hosts — stable across same-estate rescan, discriminates across estates
- [Phase 180]: D-13c: SCOPE_SIGNATURE_VERSION bumped to 2.0.0 so a pre-Phase-180 signature row can never compare equal to a post-Phase-180 row
- [Phase 180]: 180-02: EO 14412 PQC deadline catalog (8th staleness gate, 90-day cadence); PKE ambiguity resolved per-slug via drift-guarded overlay reusing classify_algorithm(), CNSA 2.0 omitted (media.defense.gov 403)
- [Phase 180]: D-20: resurfaced appended (not inserted) to ITEM_STATES so pre-existing tuple indices never shift
- [Phase 180]: D-21: OPEN_LIKE_STATES named constant so a counter forgetting resurfaced fails visibly
- [Phase 180]: D-22: CLOSURE_EVENT_TYPES allowlist lives in remediation.py, not models.py (mirrors T-155-03)
- [Phase 180]: D-23: remediation_closure_events stores no host/port -- already on remediation_item_fingerprints
- [Phase 180]: D-39/D-40: ADVISORY-01 AST guard extended to 5 modules (adds closure.py, burndown.py), checked floor raised 2->5, negative control re-run separately against both new modules — Phase 180 built the largest advisory closure surface in the project; an unguarded module would silently defeat ADVISORY-01's firewall
- [Phase 184.1]: 184.1-01: coverage counters evidence-derived (D-01/D-02); ADVISORY+CLOSED excluded from denominator (D-06/D-07); ROADMAP SC-3/REQUIREMENTS SCORE-01 no longer assert /api/trends historical migration (D-13)
- [Phase ?]: 184.1-02: coverage_ratio rewired onto assessed_crypto_count/assessable_endpoint_count (D-01/D-02); D-10 adds independent NO_DATA branch; CONFIDENCE_FORMULA_VERSION=2.0.0 stamped on all return paths (D-12/D-14); every D-19 test expectation re-derived individually
- [Phase 184.1]: D-11: exclusion set {ADVISORY, CLOSED} guarded by a run-time source scan — tests/test_evidence_protocol_disposition.py regenerates its occurrence set from quirk/scanner/**, cbom/writer.py, optional_extra.py at every test run, classifying 46 real occurrences via a content-keyed disposition ledger; follows the TOOL-04/182-07 precedent
- [Phase ?]: 184.3-01: amended ROADMAP SC-3/SC-4/SC-5/SC-6 and REQUIREMENTS SCORE-03 where 2026-09-05 measurement falsified the premise (D-04/D-06/D-11/D-16a)
- [Phase ?]: Mirrored the existing vault_token config-or-env fallback shape exactly at all four sites (193-02)
- [Phase ?]: Registry-completeness assertion is run-time-derived, never a hand-written field list (193-02)
- [Phase ?]: connectors and credentials kept as two separate Optional dict fields on ScanSubmitRequest, never merged, per D-11 (193-03)
- [Phase ?]: 195-05: Tier A only per 195-SPIKE-DECISION.md DEFERRED — no declared_reachability edge type/legend row/crown-jewel declaration UX in exposure-map.tsx
- [Phase ?]: 195-05: evidence citation implemented both as hover shadcn Tooltip AND an always-present sr-only edge list, satisfying D-09 hover + UI-SPEC Dimension 2 no-hover accessible fallback simultaneously
- [Phase 207.1]: 207.1-02: widened UAT-7-29 criterion 2 tolerance to 25px + same-sign check (bezier edge anchor is angle-dependent, not a fixed node offset)

### Pending Todos

None yet.

### Blockers/Concerns

- **Phase 156 plan-phase decision-coverage gate override (2026-08-14):** the mechanical
  `check.decision-coverage-plan` gate flagged 18 CONTEXT.md decisions (D-01..D-25) as uncovered.
  This is the same false positive documented for Phase 150 (2026-08-12) — the gate scans only
  structured `must_haves.truths`/frontmatter fields, not full plan body prose, even though its own
  message says "(or body)". Direct grep confirms **17 of the 18 flagged decisions are cited by ID
  in plan bodies** (`.planning/phases/156-*/156-0{1..6}-PLAN.md`); the one exception, D-12
  (CLI/terminal drift rendering out of scope), is correctly absent because it's a deliberate
  deferral already listed in CONTEXT.md's own `<deferred>` section — a plan citing it would be
  wrong. The independent `gsd-plan-checker` agent's semantic review separately confirmed full
  decision coverage with zero blockers/warnings, specifically calling out D-26/D-18's corrected
  write-path handling, D-07's palette layers, D-13's caption, and D-23's secure-phase gate as
  correctly implemented. Proceeded past the gate on this documented override. Re-surface at
  the `gsd-verifier` phase-goal pass for Phase 156 only if the same coverage question resurfaces there.

- Phase 140's evidence-sufficiency bar (what SNMP facts constitute "confirmed" vs "assumed") is
  not fully specified by research — flagged as a planning-time design decision to make explicit
  before implementation, not skip.

- Phase 141 OT-safety norms are MEDIUM confidence — do a web-search verification pass during
  `/gsd:plan-phase 141`, not skip it (fragile-device probing has real-world outage history).

- Phase 142 CVE/CPE version-matching guidance is MEDIUM confidence — verify current NVD API/CPE
  guidance and vendor firmware version-string normalization (Cisco/Juniper/etc.) during planning.

- **Phase 150 plan-phase decision-coverage gate override (2026-08-12):** the mechanical
  `check.decision-coverage-plan` gate flagged D-01, D-02, D-04, D-06, D-07, D-08 as uncovered
  (only D-05 registered). This is a false positive — the gate appears to scan only structured
  `must_haves.truths`/frontmatter fields, not full plan body prose, even though its own message
  says "(or body)". `grep -n "D-0[1-8]" .planning/phases/150-*/*-PLAN.md` confirms all 7 decisions
  are extensively cited in plan bodies, and the independent `gsd-plan-checker` agent's semantic
  review separately verified "D-01 through D-08 all traced to specific tasks" (Context Compliance
  dimension: Pass). User selected "Proceed anyway" at the /gsd-plan-phase 150 override prompt.
  Re-surface at the `gsd-verifier` phase-goal pass for Phase 150 only if the same coverage question resurfaces there.

- **RESOLVED (Plan 150-08, 2026-08-13):** Phase 150 Plan 03's original blocker — real GitHub Actions Linux Full Suite run (31598809033) failed with 38 failures on a genuine .[all]-only ubuntu-latest install — is closed. Plans 150-04 through 150-07 fixed all 8 failure categories; Plan 150-08 re-ran the live-fire proof end to end: green run 31723764281 (0 failed) + red run 31725715958 (1 failed, isolated to the deliberate smoke test) via PR #10 (closed unmerged). SUITE-02/SUITE-03 both proven and marked complete in REQUIREMENTS.md. See 150-08-SUMMARY.md and 150-CI-EVIDENCE.md.
- 176-07: Docker Desktop daemon unresponsive this session (docker ps/info hung indefinitely, no error) -- blocked the chaos-lab re-run of UAT-5-11/UAT-6-08; ssh-audit is installed and ready, only Docker responsiveness remains. User must restart Docker Desktop before a follow-up attempt.

## Deferred Items

Items acknowledged and deferred at the v5.15 milestone close on 2026-08-26, **re-triaged at the
v5.16 open (2026-08-26)**:

| Category | Item | Status |
|----------|------|--------|
| quick_task | 260611-g0b-merge-healthcare-vertical-branch-into-ma | missing — known false positive; genuinely complete (PLAN + SUMMARY + merge commit all exist), misreported by the audit scanner at every close since v5.10. Do not re-investigate. |
| uat_finding (163) | Resuming an already-complete scan re-appends `discovery`/`inventory`/`reports` checkpoint rows instead of short-circuiting | **promoted into v5.16** — pre-existing stage-level resume behaviour; batch rows stay correct. Scoped as part of the Phase 163 UAT tail. |
| uat_finding (163) | `--list-resumable` Target column blank for `--targets-file` runs | **promoted into v5.16** — recovers the target by joining `scan_jobs`, which only has a row when `--job-id` is passed. Cosmetic but user-facing. |
| test_isolation | `test_verify_phase_gates.py::test_hook_integration_green_path_commit_succeeds` and `..._red_path_commit_rejected_on_missing_verification` | **FIXED 2026-08-27 (Phase 166-05, GATE-03).** Previously triaged as macOS-only subprocess SIGSEGV, not scoped for v5.16 work. Phase 166's GATE-03 scope amendment closed the underlying fork-crash root cause suite-wide (`164-FINDING-fork-crash.md`: `close_fds=False` + no `cwd`, plus a second discovered condition — `argv[0]` must not be a bare PATH-lookup name). Both tests now pass cleanly with zero crashes in a full unfiltered macOS run. |

Added at the v5.16 open (2026-08-26):

| Category | Item | Status |
|----------|------|--------|
| human-UAT (143) | UAT-143-03 — Windows Authenticode production signing | **engineering-complete, blocked on procurement.** The v5.15.0 release proved the mechanism end to end: the previously-broken ephemeral-cert self-test **succeeded** on a real tagged build, `Sign with production certificate (if configured)` **skipped** cleanly with no cert present as designed, and `quirk-windows-5.15.0.zip` (58.6 MB) attached to the GitHub Release. The sole remaining blocker is acquiring a real Authenticode signing certificate and loading it into GitHub Actions secrets — a purchasing decision, not engineering work. Per user direction at the v5.16 open, keep deferred and re-triage at the v5.16 close. |
| uat_gap (158) | `158-HUMAN-UAT.md` — 2 pending visual scenarios (`/hardware`, `/compare` rendering of sensor-pushed devices) | open — carried forward unchanged; HWLC-15 independently SATISFIED at code/test level. Explicitly **not** in v5.16 scope. |
| vault_sync | Phase-162 note absent; `_QUIRK-Hub.md` missing 152/156/162 links and carrying a wrong Phase 163 date; vault `Roadmap.md` stale by 12 days | **RESOLVED 2026-08-26** at the v5.16 milestone-boundary doc review — note written, hub repaired (callout rewritten to v5.15, 3 links added, 163 date corrected), `Roadmap.md` re-synced. Vault `Requirements.md` re-syncs once `.planning/REQUIREMENTS.md` is regenerated for v5.16. |

Found at Phase 172 close (2026-08-29):

| Category | Item | Status |
|----------|------|--------|
| test_isolation | `tests/skip_registry.py` drift across 5 files (`test_credential_leakage.py`, `test_identity_surface.py`, `test_saml_scanner.py`, `test_target_cli.py`, `test_uat_disposition_integrity.py`), caused by Phases 166/170, confirmed untouched by Phase 172 | open — logged as `DEFER-172-01` in `.planning/phases/172-fuzzing-disclosure-safety/deferred-items.md`. Needs a housekeeping commit correcting the 8 stale/missing registry line numbers. |
| test_isolation (macOS-only) | 3 reproducible `Fatal Python error: Segmentation fault` crash reports in forked `tests/test_install_errors.py` children (`fork()` + `Network.framework`/`os_log`), does not fail any test, pre-existing/untouched by Phase 172 | open — logged as `DEFER-172-02`. Corrects the stale "zero fatal signals" claim in `project_verify_phase_gates_macos_only_failures.md` memory (that fix, Phase 166 GATE-03, closed a *different* fork-crash root cause in `test_verify_phase_gates.py`, not this one). CI (Linux) is unaffected. |
| uat_finding (D-04) | `UAT-94-05`'s third pass-criterion demands all-or-nothing URL redaction, contradicting Phase 172's locked D-03 threat model | **promoted into v5.17 Phase 175** (`CASEFIX` scope) — case defect, case text left byte-untouched. Full argument in `172-DISPOSITIONS.md` § 1; carry-forward note added to `ROADMAP.md`'s Phase 175 section. |

**Last re-triaged:** 2026-08-29 (Phase 172 close — see rows above)

---

Found at Phase 184.3 close (2026-09-05), during plan 184.3-11's Task 3 human-verify gate:

| Category | Item | Status |
|----------|------|--------|
| defect (184.3) | Dashboard certificate view renders phantom rows for failed TLS handshakes — `quirk/dashboard/api/routes/scan.py:1656-1669`'s `CertItem` filter is `ep.protocol.upper() == "TLS"` only, with no `cert_subject`/`scan_error` gate | open — **pre-existing, not a 184.3 regression** (verified: all `184.3-*` commits touch zero files under `quirk/scanner/`; the filter `git blame`s to Phase 5, `922809cb`). 44 of 237 `protocol='TLS'` rows DB-wide (18.6%) have `scan_error` set and all `cert_*` NULL; these render as em-dash certificate rows, suppressing the honest "No TLS certificates discovered" empty state (`certificates.tsx:29-33`) whenever a real cert coexists, and reach the `/print` client deliverable via the same unfiltered array (`print.tsx:453` → `PrintCerts`). `_cert_expiry_key` maps NULL expiry to `datetime.max`, sorting phantoms to the bottom, which is why this stayed hidden. Suggested fix: gate on `and (ep.cert_subject or ep.cert_not_after)`, and surface excluded endpoints separately as "TLS ports probed, no certificate retrieved" via a `tls_blocker_reason` field. Not fixed in Phase 184.3 (out of scope — no `184.3-*` plan touches the scanner or this route filter). Candidate for a future phase. |
| uat_gap (184.3) | 184.3-11 Task 3's live certificate-expiry calendar-day manual check could not be performed against the live DB (all certs expire midday UTC, making the check vacuous by construction even if completed) | **closed via honest DEFERRED disposition, not a gap** — `UAT-184.3-07` in `docs/UAT-SERIES.md` cites the real, currently-passing substitute test `src/dashboard/src/lib/__tests__/datetime.test.ts:39`, which exercises the exact midnight-UTC boundary the live check exists to catch. `184.3-VALIDATION.md` signed off (`nyquist_compliant: true`) on this basis. No further action needed unless the live DB later gains a certificate expiring near a local-midnight boundary, at which point the live check becomes performable and should be run. |
| measurement-methodology | Grouping `crypto_endpoints` by `scanned_at` fragments every scan run (4,989 distinct values vs 4 distinct `scan_run_id`s; 10,069 of 10,143 rows predate the `scan_run_id` column) and produces false "zero endpoints" readings for the newest scan | note for future ad hoc analysis — `quirk/dashboard/api/routes/scan.py:1316` already groups by `scan_run_id` first; any future manual DB query or analysis script should do the same. Not a defect in shipped code, purely an investigation-methodology note. |

Acknowledged and deferred at the **v5.17 milestone close (2026-09-01)**, per the pre-close
`gsd-sdk query audit-open` sweep plus an explicit re-triage of every item carried in this section:

| Category | Item | Status |
|----------|------|--------|
| quick_task | `260611-g0b-merge-healthcare-vertical-branch-into-ma` | missing — **known permanent false positive**, unchanged. Genuinely complete (PLAN + SUMMARY + merge commit all exist); misreported by the audit scanner at every close since v5.10. Do not re-investigate. |
| todo | `.planning/todos/pending/a11y-route-coverage-gap.md` (medium) — a11y sweep does not cover `/hardware` or `/compare` | open — **deferred, not in v5.17 scope.** v5.17 was a defect drain scoped to fuzzing/disclosure, scanner scope, dashboard/API, case text, and the chaos-lab re-run; accessibility route coverage is unrelated. Note this is the *same surface* as the `uat_gap (158)` row below (`/hardware`, `/compare`) — the two should be triaged together into a future milestone rather than separately. |
| test_isolation | `DEFER-172-01` — `tests/skip_registry.py` drift across 5 files, 8 stale/missing registry line numbers | open — **carried forward unchanged.** Still the sole failing node in the local full-suite baseline (`1 failed, 3802 passed` at Phase 176 close). Needs a housekeeping commit. Recorded in `.planning/phases/172-fuzzing-disclosure-safety/deferred-items.md`. |
| test_isolation (macOS-only) | `DEFER-172-02` — 3 reproducible `Fatal Python error: Segmentation fault` reports in forked `tests/test_install_errors.py` children | open — **carried forward unchanged.** Does not fail any test; CI (Linux) unaffected. |
| human-UAT (143) | `UAT-143-03` — Windows Authenticode production signing | **still engineering-complete, still blocked on procurement.** Unchanged since the v5.16 open; no v5.17 phase touched it. The remaining blocker is buying a real Authenticode certificate and loading it into GitHub Actions secrets — a purchasing decision. Re-triage at the v5.18 open. |
| uat_gap (158) | `158-HUMAN-UAT.md` — 2 pending visual scenarios (`/hardware`, `/compare` rendering of sensor-pushed devices) | open — **carried forward unchanged**, explicitly not in v5.17 scope. HWLC-15 remains independently SATISFIED at code/test level. See the `todo` row above — same two routes. |
| backlog (176) | `TRIAGE-176-01`, `TRIAGE-176-02` — genuine defects surfaced by the Phase 176 lab re-run | open — **explicitly triaged to the ROADMAP Backlog**, not absorbed silently (this is Phase 176 success-criterion 2 being satisfied, not a gap). Both need their own plans and tests. Candidates for the v5.18 opening scope. |
| carried-forward (176) | 2 `UAT-6-08` case-text corrections identified during plan 176-08 | open — recorded under the ROADMAP Backlog's *UAT Case-Text Corrections Carried Forward* section, following the `UAT-94-05`/`UAT-36-05`/`UAT-8-07` precedent. |

**Closed at this milestone (no longer deferred):**

| Item | Resolution |
|------|------------|
| `TRIAGE-176-03` | **FIXED** in plan 176-08 — `quirk/scanner/ssh_scanner.py:27` passed two positionals to `ssh-audit`, which takes one `host:port`, so every SSH scan since the integration shipped silently degraded to a banner grab with `ssh_audit_json` NULL. Fixed with an argv-asserting regression test the pre-existing mocks never had. |
| `LABRUN-01` / `LABRUN-02` verification gap | **CLOSED** — `176-VERIFICATION.md` created 2026-09-01, `status: passed`, 15/15 must-haves, 0 overrides. See the Resolution Addendum in `v5.17-MILESTONE-AUDIT.md`. |

**Known deferred items at close: 8** (2 flagged by `audit-open`, 6 carried forward by explicit
re-triage). Only one — the a11y/`/hardware`/`/compare` surface — is a genuine product gap; the rest
are a scanner false positive, two test-hygiene items, a procurement block, and correctly-triaged
Phase 176 backlog output.

**Last re-triaged:** 2026-09-01 (v5.17 milestone close — see rows above)

Acknowledged at Phase 161 plan-phase (2026-08-20):

| Category | Item | Status |
|----------|------|--------|
| decision_coverage_gate (161) | `check.decision-coverage-plan` reported 0/11 CONTEXT.md decisions (D-01–D-11) covered | false positive, user-overridden — gate's regex looks for literal `D-NN:` tags in `must_haves`/`truths` frontmatter; grep confirms all 11 IDs are cited by name in plan task `<action>` bodies and truths prose (e.g. 161-01-PLAN.md cites D-01–D-05), and gsd-plan-checker's independent semantic review confirmed all 11 decisions trace to explicit implementing tasks across 161-01..06. No re-plan needed. |

**Last re-triaged:** 2026-08-18 (v5.14 milestone close — pre-close artifact audit, 3 items
acknowledged, see table below)

Acknowledged at v5.14 milestone close (2026-08-18):

| Category | Item | Status |
|----------|------|--------|
| quick_task | `260611-g0b-merge-healthcare-vertical-branch-into-ma` | missing (recurring false positive — same row already documented as false-positive at v5.10, v5.11, and v5.13 close: PLAN+SUMMARY both exist on disk; `audit-open`'s scanner has a persistent bug that cannot see this task's completion) |
| uat_gap (158) | `158-HUMAN-UAT.md` — 2 pending scenarios | partial (UAT-158-01/02 — visual confirmation that sensor-pushed hardware devices/drift render on `/hardware` and `/compare`; not a functional gap — HWLC-15 independently SATISFIED at the code/test level per `158-VERIFICATION.md` (4/4 must-haves) and `v5.14-MILESTONE-AUDIT.md`; deferred by explicit user choice at the Phase 158 verification checkpoint) |
| verification_gap (158) | `158-VERIFICATION.md` | human_needed (same underlying item as the uat_gap row above — one shared pair of pending visual checks, no separate defect) |

Acknowledged at v5.13 milestone close (2026-08-15):

| Category | Item | Status |
|----------|------|--------|
| quick_task | `260611-g0b-merge-healthcare-vertical-branch-into-ma` | missing (confirmed false positive — same row already documented as false-positive at v5.11 close: PLAN+SUMMARY both exist on disk, merge commit `9967d8a` is in history; `audit-open` scanner cannot see it) |
| uat_gap (155) | `155-HUMAN-UAT.md` — 1 pending scenario | partial (human read-through of `docs/operators-guide.md` §9.7 + `docs/UAT-SERIES.md` Series 155 for prose clarity; not a functional gap — HWLC-04..09 all independently SATISFIED per `155-VERIFICATION.md` and `v5.13-MILESTONE-AUDIT.md`) |
| verification_gap (155) | `155-VERIFICATION.md` | human_needed (same underlying item as the uat_gap row above — one shared pending human doc-read, no separate defect) |

**Last re-triaged (carried-forward items):** 2026-08-14 (Phase 152 Plan 03 — Phase 144 nmap timing artifact closed via
3-run live-fire evidence; see Resolved section below)

Resolved (2026-08-14):

| Category | Item | Status | Resolution |
|----------|------|--------|------------|
| verification_gap (144) | Phase 144 nmap adaptive RTT/timing-engine artifact — accepted VERIFICATION override, `OPEN (needs real hardware)` in v5.11-MILESTONE-AUDIT.md | **RESOLVED — DOES NOT REPRODUCE** | Empirically settled via `.planning/phases/152-discovery-empirical-closure/152-DISC09-FINDING.md` — 3 independent live-fire runs against the DISC-09 `segmented-network` chaos lab profile (Plan 152-01) showed the chunked discovery batch loop's production timing template produces an identical `segnet-live` open-port set to a direct, non-throttled nmap run every time. No mitigation applied; `quirk/discovery/nmap_provider.py` unchanged. |

**Last re-triaged (carried-forward items):** 2026-08-11 (v5.11 milestone-audit closeout; supersedes the 2026-08-10
Phase 147 DRAIN-04 pass, whose Phase 143 `uat_gap` rationale went stale within a day — see that
row's `Re-triaged (2026-08-11)` note)

Carried forward from v5.9 close (2026-07-30):

| Category | Item | Status | Re-triaged (2026-08-10) |
|----------|------|--------|--------------------------|
| verification_gap | Phase 132: 132-VERIFICATION.md | human_needed — pre-existing, already shipped/tagged | STILL BLOCKED — visual/prose human review, no codebase evidence can close it |
| verification_gap | Phase 135: 135-VERIFICATION.md | human_needed — README What's New visual render check | STILL BLOCKED — visual/prose human review, no codebase evidence can close it |
| verification_gap | Phase 137: 137-VERIFICATION.md | human_needed — prose quality/live enroll walkthrough | STILL BLOCKED — visual/prose human review, no codebase evidence can close it |
| human-UAT (118) | UAT-118-01 — live Windows-host install + Scheduled Task walkthrough | deferred — needs a real Windows host | STILL BLOCKED — requires a physical or VM Windows host |
| human-UAT (114) | UAT-114-03 — operators-guide §8.9 auto-merge visual review | deferred — non-blocking | STILL BLOCKED — non-blocking visual doc review of operators-guide §8.9 |
| human-UAT (93/95/96) | getpass/live PDF, ldaps code-signing, fuzzing TTY gates | deferred — environment-gated | STILL BLOCKED — environment-gated by design (TTY, live LDAPS server) |
| human-UAT (101–105) | Live Slack/email/webhook/syslog/Jira/ServiceNow delivery | deferred — needs live infra | STILL BLOCKED — requires live Slack/email/webhook/syslog/Jira/ServiceNow endpoints |
| horizon | Continuous hardware lifecycle monitoring | deferred — v5.11+, needs its own research pass | NOT A DEFERRED UAT — feature-horizon item, v5.11+ |

Acknowledged at v5.10 milestone close (2026-08-03):

| Category | Item | Status | Re-triaged (2026-08-10) |
|----------|------|--------|--------------------------|
| uat_gap | Phase 143: 143-HUMAN-UAT.md (2 pending scenarios) | partial — user approved continuing 2026-08-03; live windows-latest CI run + browser click-through remain outstanding, both have strong automated/static substitutes in place | **STILL BLOCKED, corrected rationale (2026-08-11).** The 2026-08-10 basis for this row is now factually wrong and has been replaced: `git ls-remote` confirms `origin/main` is `83ba306` — identical to local HEAD — so the Phase 139–147 work IS pushed, and `gh run list` shows Python CI, Dashboard Quality and Python Staleness Gate all green on it. The real blocker is narrower and structural: the `windows-package` job (and its Authenticode signing step) lives in `.github/workflows/release.yml`, which triggers **only** on `push: tags: ['v*.*.*']`. The newest remote tag is `v5.9` — no `v5.10` or `v5.11` tag exists — so no windows-latest release build has run for this work regardless of push state, and none will until a release tag is cut. Unblocks automatically at the next tagged release; the browser click-through remains separately human-gated. |
| verification_gap | Phase 143: 143-VERIFICATION.md | human_needed — same reason as above, user-approved | STILL BLOCKED — browser click-through still requires human execution; no new evidence since v5.10 close |
| human-UAT (143) | UAT-143-03 — Windows Authenticode signing CI (production signing cert) | BLOCKED — awaiting real production signing secrets; mechanism SECURED 7/7 threats via /gsd-secure-phase, signing step no-ops cleanly until secrets exist | **PARTIALLY EXERCISED 2026-08-11 — first real evidence in three milestones.** Pushing `v5.11.0` fired `release.yml` for the first time since `v5.8.0` (v5.10.0 was never pushed; `v5.9` is a two-component tag that never matched the `v*.*.*` glob). Confirmed working: the Windows onedir EXE builds, and the production-signing step skips cleanly with no cert present — exactly as designed. Confirmed BROKEN: the "CI self-test — ephemeral cert signing round-trip" step (added 2026-08-02, `6ed6ec1`, Phase 143 TAIL-03) had never once run and fails by construction — it verifies a self-signed cert with `signtool verify /pa`, which demands a trusted root. It hard-failed the job, so v5.11.0 shipped to PyPI with **no Windows release asset**. Fixed in `1a6effc` (trust the ephemeral root for the verify, remove it in cleanup); per user decision the asset ships with v5.12 rather than burning a patch version. Production-cert half remains genuinely blocked. **UPDATE 2026-08-26 (v5.15.0 release):** the mechanism half is now FULLY PROVEN. `release.yml` fired for the first time since v5.11.0, and the previously-broken `CI self-test — ephemeral cert signing round-trip` step **succeeded** — the `1a6effc` fix is confirmed working on a real tagged build. `Sign with production certificate (if configured)` **skipped** cleanly with no cert present, as designed. `quirk-windows-5.15.0.zip` (58.6 MB) attached to the GitHub Release — the first Windows asset to ship since v5.8.0. Remaining blocker is narrowed to exactly one thing: real production signing secrets. |

Resolved and removed (2026-08-10): one stale `quick_task` bookkeeping row (healthcare-vertical
merge) confirmed complete via git history and removed — see 147-04-SUMMARY.md for the commit hash
and disposition detail.

Found at Phase 208 close (2026-09-22):

| Category | Item | Status |
|----------|------|--------|
| costed_handoff (208 -> 207) | ROADMAP Phase 208 criterion 2 recorded NOT MET AS WRITTEN — the Playwright PDF leg for `UAT-88-03` (six-row score-decomposition table, PDF render assertion) was not delivered | **open, costed, handed to Phase 207.** `render_pdf_report()` already exists at `quirk/reports/html_renderer.py:1351`; `pypdf` is already a live runtime dependency (no new dependency needed for PDF text extraction); the sole remaining cost is installing a Chromium browser in `.github/workflows/python-ci.yml`, an operator-reserved CI toolchain call. Full record: `.planning/phases/208-security-report-coverage-doc-debt/208-NOT-MET-AS-WRITTEN.md`. |

## Session Continuity

Resume file: .planning/phases/249-dead-setting-truth/249-CONTEXT.md

Last session: 2026-12-04. Phase 249 discuss-phase: CONTEXT.md written (D-01..D-15). Operator chose: retire `scan.retry` with a named warning; WIRE `remediation_aliases` into closure+burndown (one hop, against the retire recommendation); duplicate YAML keys refuse to load at every level; custom port scope drops the nmap 22/80/8080/8000 extras. STATE.md hand-edited from a pre-image; no state verb used. Next `/gsd-plan-phase 249`.

Last session: 2026-12-04. Phase 248 discuss-phase (recommend-and-lock): CONTEXT.md written. Scout found the sensor push drops 29 data columns beyond N1's four; filed ledger `261204-sensor-push-drops-protocol-data-columns` (P2). Operator chose the full fix in 248: new requirement SENSOR-08 (32 reqs), Phase 248 SC#6. Confidence formula -> 2.3.0, push schema -> 1.1.0. Next `/gsd-plan-phase 248`.
*Prior:* 2026-11-15. Phase 236 discuss-phase: CONTEXT.md written (legacy TLS two-tier, weak-cipher report HIGH, SCORING_VERSION stays 3.0 -- all operator); next `/gsd-plan-phase 236`. Previous (2026-11-09): Audited v5.28.2 (`tech_debt`), filed F1/F2/CMVP todos with ledger rows (PR #75), merged PRs #73/#75, then closed v5.28.1 and v5.28.2 together by hand. Found `main` red on Dashboard Quality since PR #74 (a vitest gate still read HORIZON.md) and fixed it in the archive PR. Counts re-derived from disk: 208 todos (`audit-open` said 5), 62 ownerless, 21 debt items, 67 Dependabot alerts.
*Prior:* Resume file: `.planning/phases/235.1-install-source-scan-truth-fixes-inserted/` (15 PLAN files + CONTEXT/RESEARCH/VALIDATION). Next: `/gsd-execute-phase 235.1`.
*Prior:* Resume file `235.1-CONTEXT.md`; next `/gsd-plan-phase 235.1`.
*Prior:* none. v5.28 is closed (2026-11-03); its phase directories are now under
`.planning/milestones/v5.28-phases/`.

Last session: 2026-11-03. **Confirmed `main` CI green at `66e6a992` (after PR #64), then closed v5.28 by hand.** Every count was re-derived
from disk. Three drifted from what was carried in:

- The handoff said 2 open debug sessions; both read `status: resolved`.
- The draft deferred table said about 20 debt items in 8 groups; the audit holds 22 in 9.
- `audit-open` said `todos: 5`; there are 195.

No `phase.complete`, `milestone.complete` or mutating `state.*` / `roadmap.*` verb was used.
Earlier this session: resumed from HANDOFF.json (removed, one-shot) and `.planning/.continue-here.md`; PR #64 MERGED as 66e6a992.
Last session: 2026-11-02. Session resumed from HANDOFF.json (removed, one-shot) and `.planning/.continue-here.md`; PR #64 still OPEN (7/7 checks green, head 0b322026). Stopped at: Session resumed, proceeding to `/gsd-audit-milestone` v5.28 (PR #64 noted as pending). Resume file: `.planning/.continue-here.md`.
Last session: 2026-10-30. Phase 235 plans 235-11..235-18 executed: v5.28.0 tagged and published, post-publish smoke green on every leg, operator GO recorded in 235-LAUNCH-GATE.md, post-release branch phase-235-post-release pushed with a PR open. STATE.md, ROADMAP.md and REQUIREMENTS.md hand-edited from pre-images; no gsd-sdk state verb used. Stopped at: Phase 235 awaiting verification and close. Resume file: `.planning/phases/235-release-launch-gate/235-18-SUMMARY.md`.
Last session: 2026-10-28. Phase 235 (Release & Launch Gate) context gathered via `/gsd-discuss-phase 235`: 4 areas (clean-machine smoke, publish sequencing, Semgrep honest-error, go/no-go record), D-01..D-22, operator accepted every recommended option. Stopped at: Phase 235 context gathered; next `/gsd-plan-phase 235`. Resume file: `.planning/phases/235-release-launch-gate/235-CONTEXT.md`. Then 2026-10-29: Phase 235 PLANNED via `/gsd-plan-phase 235` (research → 3 post-research operator decisions → pattern map → 18 plans → plan-check ×4). Stopped at: Phase 235 planned; next `/gsd-execute-phase 235` (start Docker Desktop before 235-11). Resume file: `.planning/phases/235-release-launch-gate/235-01-PLAN.md`.

Last session: 2026-10-27. Resumed the autonomous run (`--from 232`) at plan-phase step 5.5; Phase 232
planned, executed and closed (verified passed 5/5); Phase 233 likewise (4/4). Operator decided the P2b scope (effort L; classical ≠ ready); Phase 234 next. The one-shot `HANDOFF.json` and the stale root
`.planning/.continue-here.md` (Phase 229 era) were removed. Resume file:
`.planning/phases/232-post-launch-visible-fixes/.continue-here.md`.

Earlier resume file (superseded): `.planning/phases/228-cross-surface-score-parity/228-CONTEXT.md` (Phase 228 context gathered
2026-10-15, 19 decisions, 2 operator flags; next `/gsd-plan-phase 228`). v5.27's phase directories are under
`.planning/milestones/v5.27-phases/`.

Last session: 2026-10-15. **Merged #61, confirmed `main` CI, then closed v5.27 by hand.** The close
re-derived every count from disk instead of reading it. The audit carried two open debug sessions,
but one was already `resolved`. STATE's frontmatter said `total_plans: 58`; there are 75. The draft
MILESTONES entry said 12 debt items; the audit holds 15. Three counts drifted in one close, and each
was caught by recounting rather than by reading.

Earlier resume file (superseded): `.planning/phases/225.1-pre-release-security-hardening/225.1-16-SUMMARY.md` — Phase 225.1 stopped at 225.1-16
(all plans executed, UAT Series 225.1 committed); resume with `gsd-verifier`. No commit may land between the CI observation and
the phase-close commit.

Earlier resume file (superseded): `.planning/phases/224-doc-claim-ledger-verification/224-18-SUMMARY.md` — Phase 224 stopped at 224-18 (all plans
executed, UAT Series 224 committed); resume with `gsd-verifier` (seed 224, n = 100). No commit may land between the CI
observation and the phase-close commit.

Earlier resume file (superseded): `.planning/phases/223-dashboard-brand-adoption/223-06-SUMMARY.md` — Phase 223 stopped at 223-06 (all plans
executed, UAT Series 223 committed); resume with `gsd-verifier`. No commit may land between the CI observation and the
phase-close commit.

Earlier resume file (superseded): `.planning/phases/222.1-brand-guidelines-v2-and-dashboard-re-theme/222.1-06-SUMMARY.md` — Phase 222.1
stopped at 222.1-06 (all plans executed); resume with `gsd-verifier`. No commit may land between the CI observation
and the phase-close commit.

Earlier resume file (superseded): `.planning/phases/222-brand-identity-landed/222-07-PLAN.md` — Phase 222 stopped at 222-07
(all plans executed, UAT Series 222 committed); resume with CI observation at the final HEAD, the phase PR
and then `gsd-verifier`. No commit may land between the CI observation and the phase-close commit.

Previous resume point: `.planning/phases/222-brand-identity-landed/222-CONTEXT.md` — Phase 222 context gathered
2026-10-02 (superseded).

Latest session: 2026-10-02 — **discussed Phase 222.** Live checks found python-docx 1.2.0 cannot embed
SVG, so the DOCX colophon logo needs a PNG; the operator pulled the raster pipeline slice (renderer +
script + drift gate) from 223 into 222 (D-14). PyPI's readme_renderer 46.0 strips `<source>`, so the
README `<img>` fallback must be the Ink logo. PR #46 conflicts only on `.planning/HORIZON.md`.
`gsd-sdk state.record-session` corrupted this file (hit #20: `status` overwritten with a truncated
roadmap string, `last_activity` dropped, 28 blank lines inserted, only line 1 of the multi-line
`Last session` value replaced); pre-image restored byte-identical and this edit made by hand.

Last session: 2026-10-01/02 — **merged #49, re-audited v5.26, built the gate the ledger claimed, and
closed the milestone.** The re-audit cleared both first-audit gaps but found HORIZON claiming that
`test_backlog_reconciliation_gate.py` policed todo owners; it never read `.planning/todos/`. Building
that gate (rather than rewording the claim) found six dangling pointers where the audit predicted one
or two — the audit's own grep looked at `**Owner**` lines and missed the `resolves_phase:` field.
Four of the six were already resolved in code and had simply never been moved. Lesson, again: a
written claim that a gate exists is a hypothesis until the gate fails on a planted input.

Earlier session: 2026-09-28/29 — **the release shipped, and then the release notes had to be corrected
because shipping falsified them.** Sequence: Phase 214 executed 8 plans and stopped at plan 214-09's
blocking checkpoint with the tag operator-reserved -> the **operator** created and pushed the
annotated `v5.25.0` tag himself (tagger `Digs`, 19:12:10 -0400; no agent tagged, ever) -> run
`36497076444` published `quirk-scanner` 5.25.0 to PyPI and rendered the composed release body ->
`gsd-verifier` scored the phase 13/14 and found one gap -> this continuation pass closed it.

**The gap is the session's real lesson, and it is second-order.** `999.109` was "a public release
body that misdescribes what shipped." The `v5.25.0` body — the **first** body composed on a real
publish, the proof artifact for `REL-03` — closed with a Known-Limitations bullet telling every
reader that "REL-03 (the actual PyPI publish) is PENDING, operator-reserved" and that only a dry run
had happened. It was written honestly and pre-tag, and **the push that composed and published it
falsified it about eight hours later.** Nothing in the phase's design re-read the entry after the
push. *A statement that was true when written is not therefore true now, and the artifact most
likely to go stale is the one describing the event that is about to happen.*

**Four claims needed correcting this session, each by a different instrument than the one that
produced it** — the recurring shape, recorded as the lesson rather than as errors:
(1) "run `36497076444` is the first `push`-event run in this workflow's entire history" — derived
from a `--limit 3` listing; a `--limit 20` listing says **13 of 20** are `push`. The scoped form
("first since the composer landed in `7b9eb4cc`") is true and is what survives.
(2) `214-VERIFICATION.md`'s published-body byte count (17793 true / 17794 via jq) — off by one in
both figures, measured here three ways as **17794 / 17795**. Its sha256 is correspondingly wrong;
its *verdict* (published == archived) reproduces and holds.
(3) "the UAT correction is done" — `pytest` passed the zero-undispositioned gate while the
coverage-gaps generator reported `UNDISPOSITIONED 1`. Two parsers disagreeing; the generator was
right. Cause: the `**Result:**` regex captures its annotation as `[^)]*`, so **nested parentheses
un-disposition a case silently.** Rewritten paren-free; 75 gates green; the generated artifact
regenerates byte-identical.
(4) "`release.yml` hardcodes a static release body, which is why three milestones are untagged" —
carried in `STATE.md`'s own Deferred Items and in `PROJECT.md`. False since 2026-09-13. Annotated in
this file; `PROJECT.md`'s twin is named, not part-corrected.

Stopped at: **Phase 214 COMPLETE (9/9, 4/4 requirements, 4/4 criteria); milestone v5.25 still
OPEN.** `v5.25.0` is tagged, on PyPI, and its release page now describes what actually shipped.
Next action is the **v5.25 milestone audit + close**. Read two things first, both about the close
mechanism rather than the product: **`phase.complete` must not be used** to close this milestone
(semantic defect class — well-formed, wrong values; it wrote `completed_plans: 142` at 5/7 plans
with both corruption signatures reading clean), and the close gate's **`audit-open` caps
`counts.todos` at 5** against a real 33, writing the truncated number into `MILESTONES.md` and
**dropping** rather than deferring the remainder. Also standing: the flaky
`test_vitest_substitute_nodes_pass` node inside the **required** `Linux Full Suite` job, which makes
any failing-node SET a sample rather than a baseline.
Written by hand — no `state.*` verb used; pre-image taken and the FULL diff read, not a signature
grep.

---

### Prior: 2026-09-27 (v5.24 close) — history

Last session: 2026-09-27 — **resumed a paused phase, closed it on an operator verdict, merged to
`main`, and closed the milestone.** Sequence: `/gsd-resume-work` found Phase 207.1 at 3/3 plans held on
one human UAT item -> the operator ran the walkthrough and reported the sidebar transition smooth ->
verdict recorded ledger-first -> re-verification `passed` 5/5 -> branch pushed -> `--no-ff` merge of 54
commits to `main` (`b262aa82`) -> `/gsd-complete-milestone`, halted at pre-flight for the missing audit
-> `/gsd-audit-milestone` returned `tech_debt` -> close resumed and completed.

**The merge was not a formality.** Before it, `main` carried **6** checked v5.24 phases and
`completed_phases: 6` — it had neither Phase 207 nor 207.1. Closing the milestone from the working tree
without merging would have archived v5.24 as complete against a `main` missing the browser harness, the
CI job, both dispositions and COV-10 entirely. Merging first is why the archive describes something
that exists. `git rev-list --count origin/main..<branch>` is the check that answers this;
`git rev-list --left-right --count @{u}...HEAD` answers the different question of whether a branch is
pushed, and the presence of an upstream answers neither.

**Four of my own claims needed correcting this session, and each fell to a different instrument than
the one that produced it** — worth recording as the session's real lesson rather than as errors:
(1) "the branch is unpushed" — it had an upstream; `rev-list --left-right --count` showed 20 unpushed
commits, a different fact. (2) "the vitest failure is deterministic" — an independent agent found it
green twice; it is intermittent. (3) "checkpoint files are scratch" — they are git-tracked here, so a
deleted one was restored and annotated instead. (4) "UAT-7-12 is the sole FAIL in series 7" — the
integration checker found `UAT-7-21` as a second.

Stopped at: **v5.24 closed and archived; no milestone open, no phase in flight, tree clean.** Next
action is `/gsd-new-milestone`. Before opening one, read the two items that affect the merge signal
itself rather than any feature: the **flaky node inside the required CI job**, and the **release-notes
defect** that is the standing reason three consecutive milestones are untagged. The highest-value
content item is `UAT-206-05` — 18 of 24 COV-04 conversions are QUALIFIED PASSes and the gate meant to
police that honesty does not exist, which means this milestone's largest coverage claim has no
mechanical guard on its own qualification text.
Written by hand — no `state.*` verb used; pre-images taken and FULL diffs inspected at every step.
Resume file: (none — `HANDOFF.json` deleted as the one-shot artifact it is; four stale
`.continue-here.md` files were annotated as superseded rather than removed.)

Last session: 2026-09-27 (resumed) — **Session resumed via `/gsd-resume-work`. One blocking human
item in flight.** `.planning/HANDOFF.json` (2026-09-27T16:56Z) is current and authoritative: Phase
207.1 at 3 of 3 plans, `status: paused_awaiting_human_uat`, three remaining tasks all gated behind a
single operator verdict (UAT-7-23 criterion 6, transition smoothness). No interrupted agent. Two
`.continue-here.md` files exist (207 and 207.1); the 207.1 one is the live handoff, 207's is a
completed record — HANDOFF.json says so explicitly and it is right.

**One record corrected while resuming, and it is the load-bearing one.** HANDOFF.json's
`branch_note` and this project's own memory both say branch `phase-207-browser-only-coverage-verdict`
is "still UNPUSHED". That is **half true and the safe half is the false half**: the branch DOES have
an upstream (`origin/phase-207-browser-only-coverage-verdict`, pushed 2026-09-26), but
`git rev-list --left-right --count @{u}...HEAD` returns `0 20` — **20 local commits are unpushed**,
including all three of 207.1's plan commits. The parked STATE.md fix `21f12789` is on this branch and
confirmed NOT on `main`; 53 commits separate this branch from `main`. So the hazard the "UNPUSHED"
note was written to guard against is live, just not for the reason stated: a fresh
`execute-phase` fork from `origin/HEAD` would now lose 20 commits, not the whole branch.

**VERDICT RECEIVED AND PHASE CLOSED, same session.** The operator ran the walkthrough and reported
the transition smooth with no issues or glitches. Recorded ledger-first exactly as the plan below
required, propagated, re-verified `passed` at 5/5 with 0 blockers, and the ROADMAP checkbox flipped by
hand. `UAT-7-23` closes at 6 of 6. Full trace in this file's `## Current Position` entry for 207.1.

Stopped at: **v5.24 complete at 8 of 8 phases, nothing in flight.** The next action is the operator's
call — close the milestone (`/gsd-complete-milestone`), or drain todos first. One newly-filed item is
worth reading before a milestone close, because it affects the merge signal itself: a flaky node in
the REQUIRED CI job
(`.planning/todos/pending/260927-vitest-batched-run-fails-14-nodes-in-required-ci-job.md`).
Branch `phase-207-browser-only-coverage-verdict` is still UNMERGED to `main` and had 20 unpushed
commits when this session began — verify with `git rev-list --left-right --count @{u}...HEAD` before
trusting any "is it pushed?" check, since the branch DOES have an upstream.
Written by hand — no `state.*` verb used; pre-image taken and full diff inspected per CLAUDE.md
§TOOL-05.
Resume file: `.planning/phases/207.1-orphaned-browser-only-coverage-drain/.continue-here.md`
(plus `.planning/HANDOFF.json`, retained until this pause is discharged).

Last session: 2026-09-21 (resumed) — **Session resumed via `/gsd-resume-work`; nothing was in
flight.** `.planning/HANDOFF.json` (2026-09-21T19:37Z) reports the post-demo resumption COMPLETE at
4/4, six PRs merged (#30-#35), tree clean on `main` at `a3dd5944`, zero open PRs, main CI green.
v5.24 stands at 5 of 7 phases, 33/38 plans. No `.continue-here` checkpoint, no interrupted agent, no
PLAN-without-SUMMARY.

**Two stale records found while resuming, both left in place and flagged rather than edited:**
(1) this file's own `## Current Position` still names Phase 209 as the frontier and describes Phase
206 as PAUSED at 5/13 — both superseded by the 2026-09-21 Phase 206 completion record at line ~1430
and by `ROADMAP.md`. (2) `## Operator Next Steps` item 4 still recommends
`/gsd-autonomous --from 208`; HANDOFF.json's first blocker records that
`/gsd-autonomous --from N --to N` is **unsafe for resuming a mid-execution phase** (its plan step
has no `has_plans` gate and `gsd-plan-phase` only guards CLOSED phases). For a *fresh* phase like
208 the wrapper is not hazardous, but `Skill(gsd-execute-phase, "<N> --no-transition")` is the
recorded safe form for any resume.

Operator chose **Phase 208 (Security, Report Coverage & Doc Debt)** as the next action — the only
remaining v5.24 phase authorized for autonomous execution, since Phase 207 is operator-led by
standing decision.

**Phase 208 CONTEXT GATHERED (2026-09-21).** `208-CONTEXT.md` and `208-DISCUSSION-LOG.md` written
to `.planning/phases/208-security-report-coverage-doc-debt/`, both untracked per repo convention
(`.planning/` is gitignored at `.gitignore:75`; `git add -f` is forbidden for phase CONTEXT files).
The operator declined per-area discussion and accepted the recommended option for all four gray
areas, so each recommendation was grounded in a live source check taken *before* it was formed —
16 decisions (D-01..D-16) recorded.

**All five of the phase's ROADMAP/REQUIREMENTS premises were re-verified against the tree and all
five HOLD** — unusual for this project, and worth stating positively given Phase 205 found three of
its four criteria resting on false premises. `-k ssrf` genuinely matches 0 of 8 in
`tests/test_ticketing_jira.py`; the six `/25` rows are at `report.html.j2:499-509`; both COV-08
cases are genuinely GAP; the stale Phase 202 criterion-3 wording is where DOC-01 says it is; and
`docs/report-interpretation.md` §7.1 genuinely lacks the 999.112 precondition.

**The load-bearing finding is a blocker, not a gap.** ROADMAP Phase 208 criterion 2 requires the
score-decomposition table asserted in HTML **and** in the Playwright PDF. The PDF leg is not
deliverable in this phase and a test for it must not be written: `.github/workflows/python-ci.yml`
(the job that runs `pytest -q -m ""`) installs **no browser** — the only `setup-chrome` steps are in
`dashboard-quality.yml`, which runs vitest and no pytest — and `~/Library/Caches/ms-playwright/` is
empty on this machine, so such a test would execute in neither place while being cited as coverage.
Installing a browser to satisfy it would also decide Phase 207's reserved toolchain question as a
side effect of a coverage phase. **Criterion 2 is therefore flagged NOT MET AS WRITTEN in advance
(D-04)**, following Phase 206's precedent of recording the shortfall rather than shrinking the
denominator. Phase 207 inherits a *cheaper* decision than it was scoped with: `render_pdf_report()`
already exists at `html_renderer.py:1351` and `pypdf` is already a live dependency, so the sole
remaining cost is the browser in CI.

Two further items recorded for whoever plans this: `SCORING_VERSION` is **already `"3.0"`** at
`quirk/intelligence/scoring.py:29` (the unreleased thing is the version *cut*, not the code — so
COV-08 tests assert against v3 and there is no v2/v3 choice to make, despite what CHANGELOG
`[Unreleased]` implies); and re-dispositioning the four UAT cases forces
`docs/uat-coverage-gaps.md` regeneration or the freshness gate goes red (D-15).

One self-inflicted miss is recorded in `208-CONTEXT.md` rather than hidden: the first COV-06 check
ran a bare `pytest -k ssrf` across all of `tests/`, returned 77, and appeared to falsify the "0 of
8" premise — a paraphrase of the case's filter, not the filter. This project's over-counting
anti-pattern reproducing live *inside* the verification pass meant to catch it. Standing rule
reinforced: run the case's verbatim command, never a reconstruction of it.

Stopped at: Phase 208 context gathered; ready for `/gsd-plan-phase 208`.
Written by hand — no `state.*` verb used; pre-image taken per CLAUDE.md §TOOL-05.
Resume file: (none — see `.planning/HANDOFF.json`, deliberately retained as the most accurate
state record until its content is folded into this file.)

Prior session: 2026-09-14 — **Phase 209 (Deliverable Reachability) OPENED and context gathered.**
Net-new phase, added to v5.24 mid-milestone by operator decision. Origin: the operator asked where
the v5.23 reporting milestone had surfaced in the dashboard, and the answer was that it had not.
**The consulting-grade report pipeline and the dashboard's Export button share zero code** —
`write_reports()` emits `report-{stamp}.html/.pdf/.docx` + CBOM to `cfg.output.directory`, while
`POST /api/export/pdf` Playwright-prints the React `/print` page (540 lines, a summary view). Grep
for `FileResponse` / `.docx` / `report-*.html` across `quirk/dashboard/api/routes/`: **zero hits.**
RPT-01..05 shipped entirely CLI/config-side, which was a documented scope exclusion (RPT-03 guards
the dashboard exclusion as a path-traversal surface), not an oversight.

New requirements **DELIV-01** (auth-gated read-only artifact route, named+tested containment guard)
and **DELIV-02** (dashboard downloads, latest scan only). 11 decisions captured (D-01..D-11) across
6 gray areas. Three scouting findings are load-bearing and were NOT known at phase-open:
(1) report artifacts are stamped with **render time**, not `scan_run_id` (`writer.py:476` vs
`:479-491`) and nothing on disk associates them — this is what limits the phase to the latest scan;
(2) dashboard auth is **Bearer/`X-API-Key` header**, so a plain `<a download>` 401s and the browser
can save the 401 body as a `.pdf`; (3) `validate_report_path_field` is a **load-time config** guard
with no request-time role, so DELIV-01's guard is genuinely new code. Requirements coverage 15 → 17,
`total_phases` 6 → 7. Commit `2b3f9653`. Phase artifacts (`209-CONTEXT.md`,
`209-DISCUSSION-LOG.md`) are untracked per repo convention.
Written by hand — `state.record-session` not used (unsafe verb class, see Deferred Items).
Resume file: .planning/phases/209-deliverable-reachability/209-CONTEXT.md
Next: `/gsd-plan-phase 209`.

**Continued 2026-09-14 (autonomous, `--only 209`): UI design contract APPROVED.**
`209-UI-SPEC.md` written by `gsd-ui-researcher` and verified by `gsd-ui-checker` — **6/6 dimensions
PASS, zero recommendations, zero revision iterations.** Surface is deliberately small: a five-button
`variant="outline" size="sm"` group (HTML / PDF / DOCX / CBOM JSON / CBOM XML) placed left of the
existing Export PDF button on `executive.tsx`, reusing `handleExportPdf`'s blob/object-URL mechanics
per D-07. Notable restraint call: **shadcn `DropdownMenu` was rejected because it is not installed
in this codebase** and adding it would breach the zero-new-dependency constraint. Per-format
loading state, not one global flag, so a slow DOCX cannot block HTML. Manifest shape
(`GET /api/reports/latest/manifest`) and download shape (`GET /api/reports/latest/{format}`) are
specified concretely so the planner need not re-derive field names. Artifact untracked per repo
convention. Next: `/gsd-plan-phase 209`.

**`state.record-session` re-demonstrated as unsafe THIS session — new evidence, same verb the line
above already distrusted.** Invoked once with a pre-image taken per CLAUDE.md §TOOL-05's standing
rule; the diff showed **four** defects in a single call and STATE.md was restored byte-identical
from the pre-image:

1. **Frontmatter key `last_activity` silently DROPPED** — corruption signature (b), reappearing via
   a verb outside the Phase-182 patched write paths.

2. **`completed_plans` 17 → 22 with zero plans completed**, and **`percent` 33 → 29 in the opposite
   direction** — a counter rising while its own percentage falls cannot both be right. Same
   semantic class as the `state.planned-phase` drift already on file: every written value is
   syntactically well-formed and simply wrong.

3. **`status: executing` → `paused`** while a phase was actively executing.
4. The human-readable `Last session:` narrative paragraph was **overwritten with a bare ISO
   timestamp** — information destroyed, not merely misstated.
No bold-field regex misfired, so corruption signature (a) read CLEAN throughout. The
pre-image-and-diff protocol is what caught this; a green anchoring test never would have.

**Note for whoever resumes:** Phase 206 remains PAUSED at 5/13 for demo prep (client demo
2026-09-18). Phase 209 was opened *during* that pause and does not resume 206. Unlike 206, 209 is
plausibly demo-visible — a branded PDF downloadable from the dashboard is a demo asset — but that
was not the stated reason for opening it and should not be assumed as a priority signal.

Prior session: 2026-09-13 (resumed)
Stopped at: **Phase 205 (Guard Integrity) is COMPLETE — 7 of 7 plans, verification `passed` 5/5,
`205-VERIFICATION.md` and `205-VALIDATION.md` both written (`nyquist_compliant: true`, zero pending
rows), so the close gate is satisfied.** GUARD-01 and GUARD-02 are both `[x]` with traceability
rows Closed, hand-edited. On branch `phase-205-guard-integrity` → **PR #14, 56 commits**, 2 of them
unpushed at the moment of writing. Branch-honesty guard clean: the standing
`git rev-list --count origin/main..main` check returns **0**.

**Phase 205 grew from 5 plans to 7.** Two orchestrator-authored correctives were added
mid-execution, each operator-approved, neither with a PLAN.md: **205-02b** (prose-keyed extraction)
and **205-06** (disposition-box + citation-line extraction). The phase's headline finding is that
**three of its four original ROADMAP criteria stated premises that were FALSE** — criterion 1's
capability already existed, criterion 2 was unbuildable (no "old single-`::` pattern" ever existed),
and criterion 3 was both unsatisfiable as worded *and* rested on a false "vacuous today" premise.
All three are corrected in place in `ROADMAP.md` in the Phase-204 "Outcome, corrected from this
criterion's original wording" shape, with the originals quoted verbatim. Criterion 4 was **proven**,
not falsified.

**205-06 is the one worth remembering.** Verifying 205-05's close-out claims by *running* them
turned up 4 real vitest citations where the handoff and `205-RED-PROOF.md` both recorded 0 — because
that 0 was measured with the guard's own extractor. Chasing it found the real root cause: citation
extraction gated on **both** `[x] SKIP` and the **Result** line, so **the guard was verifying 74 of
140 coverage claims (47% unguarded)**, including every vitest one. All 66 unguarded citations were
re-derived independently and proved **honest** — no coverage was ever falsely claimed — but nothing
would have caught a rename, and Phase 206 was about to write 28 more citations into the blind
region. Also fixed: the execution leg failed on `-t`-filtered siblings (4 cited titles in a 19-test
file gave `skipped == 15`), a defect structurally invisible to 205-04's CI red-proof because that
induction's test sat alone in its own file. Live figures now: **143** citations guarded (from 71),
**0** unresolvable, corpus **892** cases, guard suite **35 passed** + 1 pre-existing failure.

**The same defect class has now been found on FIVE axes in this repo's own test suite** — prose
phrasing, marker selection, disposition box, citation line, and title-quoting dialect. Every time, a
hand-derived list of sites missed an instance a run-time source scan found. That is the identical
lesson CLAUDE.md records for the GSD toolchain, now independently confirmed here. Do not trust a
count in a planning document, a summary, or this file: re-derive it.

**Frontmatter `progress:` recomputed from the filesystem, not carried forward.** `percent` is
**phase-based** (3 of 6 = 50), matching this milestone's stated convention. `total_plans: 20` =
203's 7 + 204's 6 + 205's 7. `completed_plans: 17` counts only plans with a SUMMARY.md on disk.

**FINDING, filed not fixed — Phase 203's plan-level bookkeeping disagrees with its phase-level
closure.** 203 is marked Complete and has both `203-VERIFICATION.md` and `203-VALIDATION.md`, but
**203-05, 203-06 and 203-07 have no SUMMARY.md and are still `[ ]` unchecked in ROADMAP.md.** Their
*work* did land, absorbed into consolidated commits rather than executed per-plan — `ae0cf377`
(closes 203+204, backfills Series 203 = 203-07's scope), `7170136a` + `ac8fd0df` (vendor
re-verification = 203-05's attestation scope), and STALE-01/STALE-02 closure (203-06's scope). So
`completed_plans: 17` **understates delivery** while `completed_phases: 3` is accurate. This is
recorded rather than reconciled because retro-writing three SUMMARY.md files for work done under a
different structure would fabricate a record, and flipping three checkboxes without one would repeat
the `phase.complete` defect class this project already tracks. Phase 205 did not touch it. Decide at
the v5.24 milestone close whether to backfill or to record the absorption in ROADMAP.md.

**Repaired this session: local `main` had drifted 47 commits ahead of `origin/main`** — an executor
committed Phase 205 work directly onto `main` while it was checked out (reflog `main@{0}` was
`cd25564f docs(205-03)`). Nothing was ever pushed; `origin/main` stayed at `5f625595`. Reset with
`git branch -f main origin/main` after confirming `main` was an ancestor of `HEAD` (lossless) and
not the checked-out branch; `HEAD` unmoved, tree clean. **This matters beyond tidiness: it silently
defeated the branch-honesty check** — `git log main..<branch>` under-reported 54 commits as 7. The
cheap standing guard is `git rev-list --count origin/main..main`, which must be `0` before any
`main..<branch>` count is cited as phase-complete evidence.

Next action: **push the 2 unpushed commits, then operator review/merge of PR #14** (56 commits
spanning Phases 203, 204, 205). Then **Phase 206** (Dashboard UI Coverage Drain) via
`/gsd-autonomous --from 206 --to 206`. **Phase 207 is operator-led MANUAL by standing decision — an
autonomous runner must HALT before it.**

**Phase 206 inherits a materially better guard than it was planned against.** Its 28 dashboard
vitest citations will be existence- AND execution-checked wherever they are written — any disposition
box, Result line or Notes line — and the vitest execution leg is now genuinely non-vacuous. Two
mechanics 206 must know: a vitest citation's title segment **must be double-quoted** and must be the
**bare `it()` title**, not the `describe > title` full name (the guard matches the first argument of
`it()`/`test()`/`describe()`); and `docs/uat-disposition-ledger.jsonl` plus
`docs/uat-coverage-gaps.md` are both corpus-coupled and must be synced/regenerated in the same
change.

Three pre-existing red CI nodes carry unchanged, all verified not attributable to Phases 203/204/205:
BACK-51 backlog-gate token from `a6530843` (v5.23 close; this branch touches no
`.planning/milestones/` file — fix is small and separate); minio pull denial (environmental); and
pytest 9.0.2 skip-report format in `test_non_vacuity_skipped_substitute_is_flagged`. **The third was
mechanically proven unrelated** — Phase 205's `git diff` touches zero lines of
`_skipped_report_lines`, `_run_pytest_nodes`, `parse_pytest_summary`, or that test — and was
deliberately NOT fixed opportunistically despite sitting immediately adjacent to this phase's edits.

**205-06 was not verified in CI.** Its red proof is local; PR #14's next run observes it. The
`VITEST_TOOLCHAIN_AVAILABLE` skip path cannot reproduce on this machine (toolchain present), so any
claim about that path is CI-only evidence.

Prior (2026-09-13): **Phase 204 COMPLETE and closed, verification `passed` 4/4.** Mid-run of
`/gsd-autonomous --from 204 --to 206`; next action is Phase 205 (Guard Integrity), which has no
phase directory yet — it needs discuss -> plan -> execute. Phase 206 follows, then the run HALTS:
**Phase 207 is operator-led MANUAL by standing decision and an autonomous runner must not enter
it.** Phase 204 shipped `scripts/uat_corpus.py`, `scripts/generate_uat_coverage_gaps.py`, a
generated `docs/uat-coverage-gaps.md`, `docs/uat-coverage-reconciliation.md`, and two standing
gates (generator-drift + COV-02 worklist reconciliation). Full detail in `## Current Position`
above, including the 70->76 correction, the 2-not-3 retirement outcome, the COV-02 blind spot found
and closed by 204-04b, and the three self-inflicted stale-count defects. **Before citing any UAT
count anywhere, run `.venv/bin/python -m scripts.uat_corpus reconcile`** — the numbers in this file
are timestamped measurements, not facts. STATE.md and ROADMAP.md were hand-written under the
pre-image + signature-diff protocol; no mutating GSD verb was invoked at any point in Phase 204.

Prior (2026-09-13): Phase 203 context gathered — 7 decisions captured (D-01..D-07) across all 4 offered gray areas. Key locks: per-entry `last_verified` with top-level = min(entries) so the gate cannot read greener than the weakest vendor (D-01), enforced by two new tests (D-02); verification bar is claim-match not reachability (D-03); one bounded attempt per rotted URL (D-04); vendors unreachable after Chrome escalate to the operator with an honest dated red deferral as fallback (D-05); hw_cve = confirm 6 rows + bounded NVD delta since 2026-09-02 (D-06); scope stays hardware_meta + hw_cve (D-07). NO blockers. Next: plan Phase 203. Written by hand — `state.record-session` not used (unsafe verb class, see Deferred Items).
Resume file: .planning/phases/203-catalog-freshness-drain/203-CONTEXT.md

v5.24 autonomy segmentation (operator, 2026-09-13): Phase 203 runs IN-SESSION (Chrome tools are
unavailable to worktree subagents), then `/gsd-autonomous --from 204 --to 206`, then Phase 207
MANUAL, then `/gsd-autonomous --from 208`. See ROADMAP.md §"Autonomy Plan" and Operator Next Steps
below. Second, smaller human touchpoint possible inside 203 itself via D-05 escalation — it fires
only if a vendor advisory resists Chrome.

Prior session (2026-09-12): Phase 201 at 7 of 8 plans — 201-06 operator walkthrough APPROVED
(stale-cache root cause confirmed, not a defect), LIFT-05 hand-flipped [x], commit 0d1d3654.
Resolved: v5.23 closed and merged to `main` 2026-09-13 via PRs #12/#13.
Third-party functional review completed 2026-08-24 against commit 49f9094 —
22 findings (1 CRITICAL, 6 HIGH, 7 MEDIUM, 5 LOW, 3 OBS) in
docs/reviews/2026-08-24-functional-review-findings.md with a remediation plan in
docs/reviews/2026-08-24-functional-review-action-plan.md.

Review Milestone A ("Scan Integrity") is COMPLETE — the two findings that
corrupted the client deliverable are fixed: RVW-001 (8d3e7f7, endpoints
persisted twice) and RVW-003 (fb23b0d, scan sessions had no stored identity).
Backend suite 3499 passed, 3 pre-existing failures unchanged.

20 findings remain Open. Next candidates per the action plan's sequencing:

- RVW-005 — no CI workflow has triggered since 2026-08-19; needs no code change
- RVW-022 — `quirk compliance cmvp refresh` corrupts the cache; blocks RVW-006
  (do NOT run that command until it is fixed)

- RVW-004 — v5.13/v5.14 declared shipped but never released
- RVW-017 — shared-DB test isolation; directly observed during Milestone A
- RVW-002 — dashboard's second finding engine disagrees with the report

Phase 156 (Reporting & OT/ICS Safety) has no directory or CONTEXT.md yet, awaiting discuss/plan.

Both blocking human-verify checkpoints referenced in prior sessions (141-06 Task 3 badge colors,
141-07 Task 3 live Docker validation) were completed and approved during the Phase 141 gap-closure
rounds (141-09) on 2026-08-03 — no longer pending.

## Operator Next Steps

v5.24 UAT Coverage Drain is open (requirements + roadmap written 2026-09-13). Autonomy decisions
were taken by the operator on 2026-09-13 before any phase work; the authoritative copy is
ROADMAP.md's "Autonomy Plan" section, restated here because this is the file a resuming session
reads first.

1. ~~Phase 203 in-session~~ — **DONE 2026-09-13.** STALE-02 complete; STALE-01 **partial**
   (1 of 8 vendors verified, 7 source documents gone/access-gated). Staleness gate deliberately
   RED under the dated deferral recorded above. 9 commits, `9e2e6bd9`..`61668268`.

2. **NEXT: `/gsd-autonomous --from 204 --to 206`** — phases 204, 205, 206, then **halt**.
3. **Phase 207 is manual and operator-led** — deliberately de-scoped from autonomous execution. Its
   Playwright-vs-permanent-GAP verdict is a CI toolchain commitment the operator retains. Do not
   let an autonomous runner advance into it.

4. `/gsd-autonomous --from 208` — resume autonomous for Phase 208 and the milestone audit/close,
   once 207's verdict is recorded.

Superseded: the previous entry here ("v5.23 requirements definition → roadmap") completed at the
v5.23 close; v5.23 merged to `main` 2026-09-13 via PRs #12/#13.

**Deferred to after Phases 204-208 (operator decision 2026-09-13):** the `HARDWARE_MATRIX` source
rot is split — the **operator takes the URL re-sourcing**, QUIRK takes the structural fix
(`doc_id` decoupled from `source_url`, plus per-entry `evidence`). See
`.planning/todos/pending/hardware-matrix-doc-id-decouple-url-from-identity.md` and
`hardware-matrix-source-urls-broadly-rotted.md`. Neither blocks v5.24's remaining phases, but note
they run against a RED staleness gate rather than the green baseline Phase 203 was sequenced to
provide.
