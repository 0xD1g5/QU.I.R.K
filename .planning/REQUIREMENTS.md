# Requirements: QU.I.R.K. — v5.34 Operator Surfaces Truth

**Defined:** 2026-12-24
**Core Value:** A consulting-grade cryptographic inventory whose findings a consultant can hand to a
client without qualification. That includes every number the tool shows being correct on every
surface that shows it.

**Milestone goal:** every surface an operator acts on (Export PDF, Compare, the dashboard pages and panels,
notifications, tickets, the findings list) states what actually happened, and every REST fuzzer result reaches
the findings it is documented to produce. 5.34.0 ships before the `hw_cve` catalog goes stale on 2027-01-22.

**Operator scoping decisions (2026-12-24 kickoff, after the PM review of `.planning/LEDGER.md`):**
- Scope: "Operator Surfaces Truth" (`.planning/research/v5.34-PM-REVIEW.md`, Phases 268–274), as recommended;
  the standing v5.34 candidate from the v5.33 review, plus the v5.33 audit's REST fuzzer P2.
- REST_FUZZ rows become findings on every surface, with `SCORING_VERSION` 4.2 and a measured before/after
  (not the docs-only or score-neutral alternatives).
- The notify `allow_internal` opt-in is YAML / server policy only; the dashboard shows it read-only with a
  server-policy reason. Cloud-metadata addresses stay refused regardless.
- Included borderline items: per-finding `finding_key`; ticket fingerprint carries `instance`; scope-signature
  sensor set; service-finding provenance on `/api/scan/latest`.
- Every in-scope row and umbrella member was re-checked against `main` at `851d00b6` before scoping. None was
  already fixed; eight are partly fixed (the requirements below cover only the remaining part).
- Research was skipped: every item is a re-checked defect with `file:line` evidence and a fix shape.
  Per-phase research still runs in `/gsd-plan-phase`.
- The milestone-boundary version-drift audit was clean: 5.33.0 in `pyproject.toml`, README, UAT-1-02 and the
  UAT-SERIES header.
- Run mode: `/gsd-autonomous` for 268–273 on one stacked branch (`v534-open`), branch CI per phase, stopping
  before 274 (publish) and before the milestone audit and close.

**Sequencing constraint:** Phase 271 is the only phase that moves the readiness score; it records the movement
and bumps `SCORING_VERSION` to 4.2 (4.1 shipped in 5.32.0). Phase 272's `finding_key` must cover the findings
271 adds, so 272 follows 271. Phase 273 runs after 268–272 so the generated reference sees their final flags.
Phase 274 cuts the tag and changes no score code.

**Decisions owed to discuss passes (recommendations in the PM review §5):**
- 268: Compare with an Incomplete scan (banner plus withheld numbers; rows stay selectable); coverage headline
  wording.
- 269: NOT_ASSESSED verdict wording; the Raw YAML tab (real YAML or rename); 422 echo; QRAMM legacy recalculate
  (hydrate or delete); sidebar layout; scanner-status wrap or label; Roadmap text token; A1 wording.
- 270: ticket exit-code contract and any scripts relying on exit 0; fingerprint migration (one-time duplicate);
  whether Trends separates sensor sessions in step with the notifier.
- 271: which kinds become findings, titles and severities.
- 272: `finding_key` derivation; scope-signature sensor set scoped to participants or dropped for CLI scans.

## v5.34 Requirements

### Export and compare truth (EXPORT, COMPARE, COVTRUTH, DASH)

- [x] **EXPORT-01**: Export PDF with no scan selected prints the scan shown on screen, even when a newer scan
  finishes before the export (`261120-export-pdf-latest-not-pinned-to-displayed-scan`).
- [x] **EXPORT-02**: Export PDF for a scan id that no longer resolves returns "scan not found" quickly, without
  launching the browser, and never reports that Playwright is not installed; a /print render error maps to a
  4xx, not DASHBOARD-012 (`261120-export-pdf-unresolved-scan-id-reports-dashboard-012`).
- [x] **COMPARE-01**: Compare marks an Incomplete scan and never presents its score or finding diff as final
  (`261116-compare-shows-incomplete-scan-numbers`).
- [x] **COMPARE-02**: Compare shows its error state, not a crash, when the API body is empty or malformed
  (`261001-compare-page-tolerate-empty-object-response`), and its Added/Removed tables tell apart findings on
  one URL by instance (`261202-compare-finding-lacks-instance`).
- [x] **COVTRUTH-07**: The /print and PDF Scan Coverage headline counts only phases that should have run
  (config-disabled phases counted separately), the section is not shown when only disabled phases are non-ran,
  and every `SCAN_PHASE_SKIP_REASONS` value has plain-words wording, pinned by a parity test against
  `quirk/models.py` (`261116-print-coverage-raw-reasons-and-disabled-count`, remaining part).
- [x] **DASH-10**: When exposure-map computation fails, the tab states it could not be computed and why, never
  "no verified exposure" (`261013-doc224-exposure-map-tab-ignores-unavailable-reason`).

### Dashboard text and state truth (DASH, QRAMM, STORY, A11Y)

- [x] **DASH-11**: A NOT_ASSESSED scan's executive verdict says nothing was assessed, not "pre-v5.21 data"
  (`261012-doc224-executive-verdict-pre-v521-text-for-not-assessed`).
- [x] **DASH-12**: New Scan panel labels describe what the code does: the effective-config tab's format and the
  effect of TLS-designated ports (`261012-doc224-new-scan-panels-ui-text-drifts-from-behaviour`, remaining part).
- [x] **DASH-13**: A blank-credential warning covers Vault and promises only what each connector actually
  records (`261013-doc224-blank-credential-warnings-misstate-and-omit-vault`).
- [x] **DASH-14**: Job submit and the connector-overlay preview accept or reject the same overlay (a float
  where an int is expected is rejected by both), and a validation rejection never echoes submitted values
  (`261013-doc224-connector-overlay-submit-preview-drift`).
- [x] **DASH-15**: The sidebar scan-date badge shows the selected scan's date, updates when a scan finishes,
  and shows a load error rather than "No scan yet" (`261013-doc224-scan-date-badge-shows-newest-not-selected-scan`,
  `261107-sidebar-no-scan-yet`).
- [x] **DASH-16**: The Executive Scanner Status category cell cannot overrun the detail column at 1440px
  (`261223-exec-scanner-status-category-overflow`).
- [x] **QRAMM-21**: A QRAMM catalog load failure is shown to the operator, and "Compliance map updated." is
  announced only after a successful reload; `coverage_status` is a closed type
  (`261025-qramm-surface-state-edge-cases`, remaining WR-02/IN-03/IN-06, plus IN-01/IN-04 re-checked).
- [x] **QRAMM-22**: The Scorecard's legacy Recalculate branch is either reachable (a saved pre-4.x score is
  hydrated on session load) or removed (`261027-qramm-scorecard-legacy-recalculate-branch-unreachable`).
- [x] **STORY-03**: An unbridged finding's storyline says its theme cannot be determined, distinct from a
  finding that has no theme (`a1-copy-conflates-no-theme-with-cannot-determine`).
- [x] **A11Y-06**: Every sidebar link can be reached at a 877px-high viewport with the scan selector shown,
  proven by a browser test (`261110-sidebar-footer-covers-nav-links-at-877px`).
- [x] **A11Y-07**: The Roadmap "Projected score" value meets 4.5:1 contrast in the light theme, without
  changing other surfaces that use the shared status token (`261223-roadmap-projected-score-light-contrast`).

### Notifications and ticketing truth (NOTIFY, TICKET, SIEM, OTICS)

- [x] **NOTIFY-08**: A notification channel (email, webhook, Slack) with `allow_internal: true` set in YAML
  delivers to an RFC1918 or loopback host; without it both are refused; cloud-metadata addresses are refused
  either way; the dashboard shows the key read-only with a server-policy reason in the parity table
  (`261012-doc224-notify-channels-cannot-reach-internal-hosts`).
- [x] **NOTIFY-09**: A `QUIRK_CONFIG_PATH` file that exists but fails to parse produces a WARNING naming the
  file and the error class (no file content), and never raises
  (`261013-doc224-notifications-config-parse-failure-is-silent`, remaining part).
- [x] **NOTIFY-10**: A Slack delivery skipped because `slack_sdk` is missing or the webhook env var is unset is
  recorded as skipped (with its reason), never `ok` (`261013-doc224-skipped-slack-delivery-audited-as-ok`,
  remaining part).
- [x] **NOTIFY-11**: Drift notifications compare the two most recent complete scan runs, regardless of sensor
  pushes stored between them (`261015-find-notifier-sensor-sessions-interleave-with-scan-runs`).
- [x] **TICKET-05**: `quirk ticket create` exits non-zero when every dispatch failed and with a distinct code
  when some failed, and its summary counts failures (`261012-doc224-ticket-create-exits-0-when-every-dispatch-failed`).
- [x] **TICKET-06**: `quirk ticket create` against an unreachable backend or an uninitialised database exits
  non-zero with one `ERROR:` line and no traceback, and failed rows persist
  (`261013-doc224-ticket-create-unreachable-backend-and-uninitialised-db`, remaining part).
- [x] **TICKET-07**: Findings that differ only by `instance` get distinct ticket fingerprints, and fingerprints
  of instance-less findings are unchanged (`261202-ticket-fingerprint-collapses-multi-key-findings`).
- [x] **TICKET-08**: The fingerprint docstring and alias comments name the title families that actually
  re-key, and a test pins normalisation of the container-image prefixes against real evaluator titles
  (`261013-doc224-ticket-rekey-targets-dashboard-only-title`, remaining part).
- [x] **SIEM-03**: `quirk export --siem` never exits non-zero after every event was delivered (an audit-write
  failure on an uninitialised database is a warning) (`261012-doc224-ticket-create-exits-0-…`, SIEM half).
- [x] **OTICS-07**: When a scheduled run strips Modbus/BACnet below the cadence floor, the reason reaches the
  scheduler's stderr with no logging configuration (`261013-doc224-otics-suppression-log-line-never-printed`).

### REST fuzz findings (FUZZ, SCORE)

- [x] **FUZZ-09**: Every REST_FUZZ row at MEDIUM or above (`http_creds`, `hsts_missing`, `cipher_weak`,
  `tls_downgrade_accepted`, `alg_confusion`) yields a finding with a documented title and severity in the CLI
  findings evaluator; INFO rows (`probe_skipped`, missing extra) stay inventory-only
  (`261223-fuzz-http-creds-row-has-no-rendered-finding-title`).
- [x] **FUZZ-10**: The dashboard finding deriver, the Executive/Technical reports and /print show the same
  REST fuzz findings as the CLI evaluator, pinned by the cross-surface vocabulary parity tests.
- [x] **FUZZ-11**: No doc states a REST fuzz title, severity or placement that the product does not render;
  `docs/report-interpretation.md`, `docs/configuration.md` and the regenerated master guide match FUZZ-09.
- [x] **SCORE-28**: `SCORING_VERSION` is 4.2, with the score movement measured before and after on the fixture
  corpus, any golden regenerated once, and the change named in the 5.34.0 release notes.

### Finding identity and closure truth (FIND, XSURF, CLOSE)

- [x] **FIND-14**: Every derived finding carries a `finding_key` that is unique within a scan and stable
  across re-derivation (including findings with no endpoint id), added without breaking existing `id`
  consumers (`finding-item-id-not-unique-per-finding`).
- [x] **FIND-15**: The finding storyline endpoint and the dashboard resolve a finding by `finding_key` alone,
  and Storyline is available for findings that have no endpoint id.
- [x] **XSURF-15**: Email, broker and code-signing findings on `/api/scan/latest` carry id, segment and
  compliance provenance and open in the detail drawer
  (`261015-xsurf-service-findings-on-scan-latest-lack-provenance`).
- [x] **CLOSE-04**: Two identical CLI scans close findings against each other when fleet sensors exist that
  took no part in either scan (`261013-doc224-scope-signature-sensor-set-blocks-cli-closure`, 999.133).

### Generated CLI reference (DOCS)

- [x] **DOCS-09**: A generator emits `docs/cli-reference.md` listing every top-level command, subcommand and
  flag; a test re-derives the command set from the CLI dispatch source at run time and fails on any command
  missing from the output (999.123, minimal scope).
- [x] **DOCS-10**: A byte-match freshness gate compares the committed `docs/cli-reference.md` with the
  generator output in the Linux Full Suite, and CLAUDE.md's generator-drift table lists it.
- [x] **DOCS-11**: `docs/operators-guide.md` §21 and the `docs/configuration.md` CLI Flag Reference link to
  the generated reference instead of restating per-flag defaults and descriptions; retired doc-claim ledger rows
  are removed or re-anchored; the master guide is regenerated; the new doc has a `generated` classification row
  and a vault-sync entry.

### Release 5.34.0 (REL)

- [x] **REL-27**: `hw_cve` is re-verified against its sources before 2027-01-22 in a standalone `chore:`
  commit (never a bare date bump), every other catalog due within 30 days of the tag is re-verified, and the
  CBOM minimum-elements watch is re-checked.
- [x] **REL-28**: `261222-ci-chaos-lab-runner-port-443-held` is closed with the run ids of several green `main`
  runs after `851d00b6` that show no `port_bind` failure.
- [x] **REL-29**: 5.34.0 is tagged and published to PyPI (both attestations) and GitHub Releases, and UAT-1-02
  passes on the published wheel in a fresh venv.

### Corrections from the milestone audit, release 5.34.1 (added 2026-12-27)

- [ ] **STORY-04**: The Storyline shows the remediation theme the scan stored for every finding type, and says a
  finding is not mapped to a theme only when that is true (`261227-storyline-says-no-theme-link-for-cli-titled-findings`).
- [ ] **COMPARE-03**: Compare's Endpoints tab lists a change only when both scans observed the same service and the
  values differ (`261227-compare-endpoint-diff-uses-one-row-per-host`).
- [ ] **FIND-16**: The weak TLS cipher finding advises removing the weak suites on every surface
  (`261227-weak-cipher-finding-recommends-replacing-md5`).
- [ ] **DOCS-12**: The wrong 5.34.0 documentation statements are corrected (`261227-5340-doc-statements-wrong`).
- [ ] **REL-30**: 5.34.1 is tagged and published to PyPI (both attestations) and GitHub Releases, and UAT-1-02
  passes on the published wheel in a fresh venv.

## Future Requirements (v5.35+ candidates)

- Scope C "Lab Truth": chaos-lab bring-up defects and fixture/oracle divergence (`999.119`, 261012, 261023,
  261105, 261109, 261110, 261111) and the auto-merge acceptance xfails. Docker-bound.
- `999.123` full scope: generated config key/type/default reference, finding-title catalogue, editorial
  shrink and a re-run of the Phase 224 seeded audit (UAT-224-10).
- `999.134` sensor cluster, including `261208-sensor-phase-record-push-and-merged-coverage-chips` (wire bump).
- `261222-designated-ports-not-persisted-per-scan`.
- The cloud-init VM boot check (`261201-cloud-init-venv-vm-boot-unverified`).

## Out of Scope

| Item | Reason |
|---|---|
| `999.118` dashboard colour design calls | Operator design decisions across the design system; only the one Roadmap token (A11Y-07) is in scope |
| Dashboard-editable notify `allow_internal` | Operator decision 2026-12-24: widens SSRF reach to dashboard admins |
| Score-neutral REST fuzz findings | Operator decision 2026-12-24: fuzz results count in the score (SCORE-28) |
| Changing the readiness score outside Phase 271 | Only 271 is score-moving; other phases change surfaces, not scoring |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| EXPORT-01 | Phase 268 | Complete |
| EXPORT-02 | Phase 268 | Complete |
| COMPARE-01 | Phase 268 | Complete |
| COMPARE-02 | Phase 268 | Complete |
| COVTRUTH-07 | Phase 268 | Complete |
| DASH-10 | Phase 268 | Complete |
| DASH-11 | Phase 269 | Complete |
| DASH-12 | Phase 269 | Complete |
| DASH-13 | Phase 269 | Complete |
| DASH-14 | Phase 269 | Complete |
| DASH-15 | Phase 269 | Complete |
| DASH-16 | Phase 269 | Complete |
| QRAMM-21 | Phase 269 | Complete |
| QRAMM-22 | Phase 269 | Complete |
| STORY-03 | Phase 269 | Complete |
| A11Y-06 | Phase 269 | Complete |
| A11Y-07 | Phase 269 | Complete |
| NOTIFY-08 | Phase 270 | Complete |
| NOTIFY-09 | Phase 270 | Complete |
| NOTIFY-10 | Phase 270 | Complete |
| NOTIFY-11 | Phase 270 | Complete |
| TICKET-05 | Phase 270 | Complete |
| TICKET-06 | Phase 270 | Complete |
| TICKET-07 | Phase 270 | Complete |
| TICKET-08 | Phase 270 | Complete |
| SIEM-03 | Phase 270 | Complete |
| OTICS-07 | Phase 270 | Complete |
| FUZZ-09 | Phase 271 | Complete |
| FUZZ-10 | Phase 271 | Complete |
| FUZZ-11 | Phase 271 | Complete |
| SCORE-28 | Phase 271 | Complete |
| FIND-14 | Phase 272 | Complete |
| FIND-15 | Phase 272 | Complete |
| XSURF-15 | Phase 272 | Complete |
| CLOSE-04 | Phase 272 | Complete |
| DOCS-09 | Phase 273 | Complete |
| DOCS-10 | Phase 273 | Complete |
| DOCS-11 | Phase 273 | Complete |
| REL-27 | Phase 274 | Complete |
| REL-28 | Phase 274 | Complete |
| REL-29 | Phase 274 | Complete |
| STORY-04 | Phase 275 | In progress |
| COMPARE-03 | Phase 275 | In progress |
| FIND-16 | Phase 275 | In progress |
| DOCS-12 | Phase 275 | In progress |
| REL-30 | Phase 275 | In progress |
