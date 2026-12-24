# Requirements: QU.I.R.K. — v5.33 Evidence Truth

**Defined:** 2026-12-21
**Core Value:** A consulting-grade cryptographic inventory whose findings a consultant can hand to a
client without qualification. That includes every number the tool shows being correct on every
surface that shows it.

**Milestone goal:** every report, CBOM and score covers only the evidence that belongs to it: this scan's
hardware, this session's calibration, and the protocol actually observed. Every scanner turns what it saw
into an assessed result, not a scan error or a false finding. 5.33.0 ships before the `hw_cve` catalog goes
stale on 2027-01-09.

**Operator scoping decisions (2026-12-21 kickoff, after the PM review of `.planning/LEDGER.md`):**
- Scope: "Evidence Truth" (Scope A of `.planning/research/v5.33-PM-REVIEW.md`, Phases 262–267), as
  recommended. It is the v5.32 review's Scope B ("Detection Truth"), led by the items the operator locked at
  the v5.32 close.
- Locked at the v5.32 close (2026-12-21): `261209-scan-report-lists-hardware-from-other-scans` is the first
  phase, with W-3 `261221-merged-cbom-drops-hardware-cve-ids` as its companion. `261208-a05-…` is FIXED
  by resolving each sensor session against the first MergeRun with `merged_at >=` its last `scanned_at`.
  The private Phase 260 review follow-up is scheduled in this milestone. The Phase 258 HUMAN-UAT items 1-7
  run in this milestone.
- Every open P2 row and every pending member of a P2 umbrella was re-checked against `main` at `190a9d0d`
  before scoping. None was already fixed; six are partly fixed. The review's ledger corrections are
  `88e8afc3`: two DUPLICATE rows and eight dated re-check notes. Open: 365 (0 P1, 52 P2, 313 P3).
- Research was skipped: every item is a re-checked defect with `file:line` evidence and a fix shape.
  Per-phase research still runs in `/gsd-plan-phase`.
- The milestone-boundary version-drift audit was clean: 5.32.0 in `pyproject.toml`, README, UAT-1-02
  and CHANGELOG.

**Sequencing constraint:** Phases 265 and 266 change score inputs (the STARTTLS finding, unreachable mail
ports, the plaintext Redis fingerprint, the http_creds relabel, the designated-ports deriver). Each records
the score movement it causes and decides whether `SCORING_VERSION` moves. Phase 267 cuts the tag and changes
no score code. Phase 262's migration lands before any later phase reads the new hardware column.

**Decisions owed to discuss passes (not decided here; the PM review §4 gives a recommendation for each):**
- 262: the policy for legacy hardware rows that carry no scan key.
- 263: how HTTP and UNKNOWN rows are modelled in the CBOM; whether Historical CMVP certificates are shown
  (labelled) or excluded.
- 264: which calibration a sensor session pushed after the newest merge gets.
- 265: the severity of a mail host without STARTTLS.
- 266: whether http_creds is relabelled or tested (never by sending credentials over plaintext HTTP), and
  the Kerberos realm source.

**Public-repo note:** ROADMAP.md, PROJECT.md, STATE.md, REQUIREMENTS.md and LEDGER.md are tracked in a
public repo. SECG-08 is described generically here. Its acceptance criteria live only in
`.planning/security-embargo/LEDGER-PRIVATE.md`. Nothing from `.planning/security-embargo/` may be copied
into a tracked file, and plan text that quotes it needs the whole-tree word check before any push.

---

## v5.33 Requirements

### Hardware scan scoping (HWSCOPE, HWCVE)

- [x] **HWSCOPE-01**: Every hardware device row records the scan run that found it (an additive migration).
  The CLI report, `/print`, Export PDF and the per-scan CBOM list only that scan's devices. A device from
  another scan or another engagement never appears, and rows recorded before the migration follow the
  policy decided in Phase 262. Source: `261209-scan-report-lists-hardware-from-other-scans` (P2).
- [x] **HWSCOPE-02**: Fleet-wide surfaces (the Hardware page, drift, re-probe and lifecycle views) keep
  their cross-scan view and say so on screen, so no per-scan surface and fleet surface can be mistaken for
  each other. Source: same row (the scope-split half).
- [x] **HWSCOPE-03**: The merged sensor CBOM carries the same firmware CVE ids (`quirk:hw-cve-ids`) and
  confidence as the per-scan CBOM for the same device. Both build them from one shared projection, and a
  parity test compares them. Source: `261221-merged-cbom-drops-hardware-cve-ids` (P2, audit W-3).
- [x] **HWCVE-05**: The IOS-XE catalog gap is settled against NVD. Entries are added only for CVEs that NVD
  lists as affecting IOS XE, each with its own `last_verified`; otherwise the row closes with the NVD
  evidence. Source: `261209-hw-cve-catalog-has-no-ios-xe-entries` (P2).

### CBOM and compliance assertion truth (CBOM, CMVP)

- [x] **CBOM-06**: The CBOM's `quirk:fips140-3-status` comes from an explicit FIPS 140-3 approved-algorithm
  table (SP 800-140C/D), independent of the NIST post-quantum level. FIPS-approved RSA and ECDSA are never
  labelled non-approved. Source: `261206-cbom-fips-status-derived-from-quantum-level` (P2).
- [x] **CBOM-07**: HTTP (plaintext) and UNKNOWN endpoint rows never emit a `protocol:tls` CBOM component,
  using the modelling decided in Phase 263. The CBOM golden fixtures are regenerated once for CBOM-06 and
  CBOM-07 together. Source: `261206-cbom-http-unknown-rows-emit-protocol-tls` (P2).
- [x] **CMVP-08**: Each CMVP certificate in the cache carries its NIST CSRC status, re-verified by hand
  against CSRC (never by `quirk compliance cmvp refresh`). A Historical certificate is never reported as
  current CMVP coverage. Source: `261209-cmvp-cache-lists-historical-certificates-as-coverage` (P2).

### Sensor history truth (SENSOR, SECG)

- [x] **SENSOR-09**: Every past sensor session (History row, Compare side, Trends point, headline) is
  scored with the calibration of the first MergeRun whose `merged_at` is on or after that session's last
  `scanned_at`. It is never scored with the newest run. A session pushed after the newest merge gets the
  fallback decided in Phase 264. Source: `261208-a05-old-sensor-sessions-rescored-with-newest-merge-run`
  (P2, 258 IN-07).
- [x] **SENSOR-10**: One session that fails to score does not fail the History list. The list returns the
  other sessions, and the failed one shows an error state. Source:
  `261013-doc224-history-timeline-scoring-exception-fails-request`.
- [x] **SENSOR-11**: Air-gap `.qpush` files imported out of order merge by scan time, not receipt time, so an
  older file never becomes the latest push. Source: `261015-find-airgap-out-of-order-qpush-becomes-latest-push`.
- [x] **SENSOR-12**: The finding storyline drawer shows the same score lift as the roadmap for sensor rows and
  legacy rows with no scan run id. Source: `999.111` (P2; re-check found sensor rows hit the same empty path).
- [x] **SENSOR-13**: Sensor enrolment guidance is correct: the Sensors page empty state shows the real enrol
  command, and `quirk sensor enroll` does not print a token that is never used. Sources:
  `261013-doc224-sensors-empty-state-wrong-enroll-command`, `261013-doc224-sensor-enroll-prints-unused-token`.
- [x] **SECG-08**: The privately tracked follow-up from the Phase 260 code review is resolved to its
  private acceptance criteria. Any server option it adds is settable from dashboard Settings. Public text
  stays generic. Source: `.planning/security-embargo/LEDGER-PRIVATE.md` (operator scheduling decision,
  2026-12-21).

### Mail and broker detection truth (DETECT)

- [x] **DETECT-08**: A mail host that does not offer STARTTLS is recorded as an assessed result with a
  finding at the severity decided in Phase 265. It is never recorded as a `scan_error`, and it no longer
  lowers scan confidence. Source: `261013-doc224-smtp-without-starttls-is-a-scan-error-not-an-assessment`
  (P2).
- [x] **DETECT-09**: A mail port that is unreachable (network or host unreachable, DNS failure, platform
  errno variants) reads as unreachable. It is never scored as plaintext mail. Source:
  `261015-xsurf-unreachable-mail-ports-still-scored-plaintext`.
- [x] **DETECT-10**: A host that serves only mail ports is scanned by the email scanner when it is in the
  target set. If it cannot be, the operator is told it was skipped. Source:
  `email-scanner-host-derivation-is-invisible-to-operators` (P2).
- [x] **DETECT-11**: A resumed scan keeps every email and broker protocol label (SMTP/SMTPS/submission,
  KAFKA-TLS/KAFKA-PLAIN, REDIS-TLS/REDIS-PLAIN, AMQP/AMQP-PLAIN). The filter imports the scanners' own label
  sets, not copies. Source: `261015-xsurf-resume-path-email-filter-drops-five-of-six-labels` (P2; wider than
  its title).
- [x] **DETECT-12**: A plaintext Redis service on any port is identified as plaintext Redis. It never
  produces the "TLS handshake blocked" MEDIUM. Source: `261110-plaintext-redis-reads-tls-handshake-blocked`
  (P2).
- [x] **DETECT-13**: The dashboard Motion tab does not list a refused or unanswered port-25 probe as STARTTLS
  stripping. Source: `261015-xsurf-motion-tab-lists-refused-port-25-as-starttls-stripping`.

### API and identity detection truth (FUZZ, DETECT, IDENT)

- [x] **FUZZ-05**: The REST fuzzer attaches the operator's `--auth-*` credential to ordinary probes, never
  to the forged-token probe, and keeps it redacted in logs, findings and errors. Source:
  `261023-detect-rest-fuzzer-attaches-no-auth-credential` (P2).
- [x] **FUZZ-06**: The http_creds finding no longer claims a tested HIGH it never tested. It is relabelled or
  re-severitised as decided in Phase 266, and credentials are never sent over plaintext HTTP to test it.
  Source: `261013-doc224-http-creds-finding-not-tested` (P2).
- [x] **FUZZ-07**: `--fuzz` with an OpenAPI spec given as a URL fuzzes that spec, reusing the spec the OpenAPI
  phase already fetched within scope. It is no longer a silent no-op. Source:
  `261013-doc224-fuzz-url-spec-never-fuzzed` (P2).
- [x] **FUZZ-08**: Fuzz budgets reject zero and negative values at config load and at the CLI. Source:
  `261013-doc224-fuzz-budget-accepts-zero-and-negative`.
- [x] **DETECT-14**: The merged sensor view, notifications and Trends derive findings with the configured
  TLS-designated ports, so their findings match the per-scan report for the same endpoints. Source:
  `261015-xsurf-default-report-deriver-drops-tls-designated-ports`.
- [x] **IDENT-08**: A Kerberos target given as an IP literal is not used as the realm. The realm comes from
  the source decided in Phase 266, and the coverage rows name the real cause when it cannot be found.
  Source: `261023-detect-kerberos-ip-literal-target-used-as-realm` (P2).
- [x] **IDENT-09**: The Kerberos scanner's LDAP leg runs against a deadline. The scanner rejects short-form
  numeric IPv4 targets, backslashes in names, and decoder input with an unconsumed remainder. Source:
  `261023-detect-kerberos-ldap-leg-and-input-hardening` (P2).

### Release 5.33.0 (REL)

- [x] **REL-24**: `hw_cve.py` is re-verified against its sources before 2027-01-09, as a standalone `chore:`
  commit if the release slips past about 2027-01-05, and never as a bare date bump. Every other catalog due
  within 30 days of the tag is re-verified too. The CBOM minimum-elements guidance watch is re-checked.
- [x] **REL-25**: The Phase 258 HUMAN-UAT items 1-7 are run. Script-judgeable legs are automated
  (Playwright against a scratch DB, CLI checks). Legibility and VoiceOver legs are operator-led. The
  UAT-258 dispositions and ledger row `261209-phase-258-human-uat-pending` are updated from the results.
- [x] **REL-26**: 5.33.0 is tagged and published to PyPI (both attestations) and GitHub Releases, and UAT-1-02
  passes on the published wheel.

## Future Requirements (v5.34+ candidates)

**Scope B — Operator Surfaces Truth (v5.34 candidate):**
- Dashboard state truth: `261013-doc224-exposure-map-tab-ignores-unavailable-reason`,
  `261116-compare-shows-incomplete-scan-numbers`, `261116-print-coverage-raw-reasons-and-disabled-count`,
  `261120-export-pdf-latest-not-pinned-to-displayed-scan`, `261120-export-pdf-unresolved-scan-id-reports-dashboard-012`,
  `261025-qramm-surface-state-edge-cases`, `261110-sidebar-footer-covers-nav-links-at-877px`,
  `a1-copy-conflates-no-theme-with-cannot-determine`, `999.137` members (scan-date badge, executive verdict
  text, connector panels).
- Notifications and ticketing: `999.135` (7 members), `261012-doc224-ticket-create-exits-0-when-every-dispatch-failed`.
- Operator logging: `261013-doc224-otics-suppression-log-line-never-printed`.
- `999.123` generated reference docs (scope decision first).
- Remaining `999.134` members: Trends INFO severity comments, wall-clock certificate-expiry rescoring,
  ingest retention.

**Scope C — Lab Truth:** `999.119`, `261012-doc224-chaos-lab-scanner-cannot-reach-fixtures`,
`261023-chaos-lab-kerberos-profile-healthcheck-and-port-88`, `261105-chaos-lab-full-bringup-defects`,
`261109-multihost-oracle-remeasure-39-targets`, `261110-reg-distributed-e2e-non-uuid-ids-and-shared-token`,
`261111-chaos-lab-fixtures-diverge-from-oracles`, `261013-doc224-auto-merge-tests-quarantined-by-stale-fixture-ids`.

**Other carried P2s:** `261105-report-sections-per-enabled-connector` (design decisions first),
`finding-item-id-not-unique-per-finding`, `261016-closure-evidence-shape-residue` and `999.138` (needs a
fast-vs-deep spike), `261208-sensor-phase-record-push-and-merged-coverage-chips` (L, wire bump).

## Out of Scope

| Item | Reason |
|------|--------|
| `999.118` accessibility colour calls | Waits on operator colour decisions; ratcheted baselines hold the line meanwhile |
| `261201-cloud-init-venv-vm-boot-unverified` | Needs a real Ubuntu VM; run opportunistically if the operator has one at release time |
| `cbom-cisa-minimum-elements-watch` implementation | Guidance unpublished (due 2027-03-19); REL-24 only re-checks it |
| Sensor phase-record push (`261208-sensor-phase-record-push-…`) | L-sized wire-format bump plus a likely migration; not an evidence-truth fix |
| Scope B and C items | Listed under Future Requirements; deliberately next milestones |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| HWSCOPE-01 | Phase 262 | Complete |
| HWSCOPE-02 | Phase 262 | Complete |
| HWSCOPE-03 | Phase 262 | Complete |
| HWCVE-05 | Phase 262 | Complete |
| CBOM-06 | Phase 263 | Complete |
| CBOM-07 | Phase 263 | Complete |
| CMVP-08 | Phase 263 | Complete |
| SENSOR-09 | Phase 264 | Complete |
| SENSOR-10 | Phase 264 | Complete |
| SENSOR-11 | Phase 264 | Complete |
| SENSOR-12 | Phase 264 | Complete |
| SENSOR-13 | Phase 264 | Complete |
| SECG-08 | Phase 264 | Complete |
| DETECT-08 | Phase 265 | Complete |
| DETECT-09 | Phase 265 | Complete |
| DETECT-10 | Phase 265 | Complete |
| DETECT-11 | Phase 265 | Complete |
| DETECT-12 | Phase 265 | Complete |
| DETECT-13 | Phase 265 | Complete |
| FUZZ-05 | Phase 266 | Complete |
| FUZZ-06 | Phase 266 | Complete |
| FUZZ-07 | Phase 266 | Complete |
| FUZZ-08 | Phase 266 | Complete |
| DETECT-14 | Phase 266 | Complete |
| IDENT-08 | Phase 266 | Complete |
| IDENT-09 | Phase 266 | Complete |
| REL-24 | Phase 267 | Complete |
| REL-25 | Phase 267 | Complete |
| REL-26 | Phase 267 | Complete |

**Coverage:** 29 requirements, 29 mapped, 0 unmapped.
