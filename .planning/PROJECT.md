# QU.I.R.K. — Quantum Infrastructure Readiness Kit

## Current State (updated 2026-12-30)

**v5.35 Detection Truth CLOSED 2026-12-30, shipped as `v5.35.0` and `v5.35.1`.** 6 phases (276–280.1), 41 plans,
**30/30 requirements**. Audit `tech_debt`, no blockers: requirements 30/30, phases 6/6, integration 7/7 seams wired (one warning,
W1, ledgered), no broken flow, Nyquist 6/6.
Archive: `.planning/milestones/v5.35-ROADMAP.md`.

**v5.36 Lab Truth is OPEN (2026-12-30, Phases 281–285).** See `## Current Milestone` below. It opened after the PM
review of `.planning/LEDGER.md` (`.planning/research/v5.36-PM-REVIEW.md`), with the in-scope lab rows re-checked at
`0e8f5680` (code identical to main `a48cb6ab`). Branch `v536-open` from main `fd840d03` (PR #147 merge).

**Releases:**
- `v5.35.0` on `af03b7ab` (PR #145, 2026-12-29, release run 52581101357): Phases 276–280. PR #144 (`6fd8f1d9`)
  merged 276–279 to `main` first.
- `v5.35.1` on `a48cb6ab` (PR #146, 2026-12-30, release run 52753808257): Phase 280.1, a security fix with advisory
  GHSA-5xmm-wwjq-x86g. The operator yanked 5.28.0 to 5.35.0 on PyPI.
- Both on PyPI as `quirk-scanner` with both attestations OK and on GitHub Releases with the Windows zip; UAT-1-02 PASS on
  each published wheel. `SCORING_VERSION` moved from 4.2 to 4.3 in 5.35.0.

**What shipped:**
- **Identity scanner truth (276).** AD CS reads certificates under `;binary` and names a CA it could not assess; DNSSEC
  reads DS at the parent, gives one verdict in any nameserver order, and records a failed query as not checked; Kerberos
  follows the KDC's real realm and reads a silent IP target as unreachable; the lab's DNSSEC zones load.
- **Broker, certificate key and API target truth (277).** Broker-only hosts are probed or named as not probed; Redis says
  "no auth" only when it had none, and Redis over TLS is `REDIS-TLS`; RSA-PSS keys are named and raise every RSA finding;
  the REST fuzzer keeps the spec's base path.
- **OpenAPI findings and scoring 4.3 (278).** A plaintext OpenAPI server (HIGH) and unauthenticated operations (MEDIUM)
  are findings on every surface; each OpenAPI or fuzz fact is charged once; a score that could not be computed reads
  "not computed", never 0. `SCORING_VERSION` 4.3, movement measured both ways (172 estates: 6 rose, 12 fell).
- **Identity cards, Findings filters and QRAMM print (279).** No card reads "Clean" over a MEDIUM or a failed check; the
  Findings filter offers every protocol that can carry a finding, pinned by a parity test; evaluator findings show their
  risk badge and true source; QRAMM state is labelled per practice area.
- **Releases (280, 280.1).** 5.35.0 with `hw_cve` re-verified and the four umbrella ledger rows recounted; 5.35.1 makes
  the AD CS, S/MIME and code-signing connectors use TLS for `ldaps://` and read a certificate under any attribute option.

**What to carry forward:**
- **P2, older than v5.35, found during it:** `261228-adcs-search-with-zero-entries-leaves-no-trace` and
  `261228-listed-plaintext-redis-port-reads-did-not-respond`. Also P2: the cloud-init VM boot
  (`261201-cloud-init-venv-vm-boot-unverified`) and the CBOM minimum-elements watch
  (`cbom-cisa-minimum-elements-watch`, due 2027-03-19).
- **From the audit:** W1 `261230-closure-repeats-openapi-title-strings` (P3); the random-refusal row
  `261228-mail-suite-check-random-refusals-can-read-clean` should name brokers in its title too.
- **Never measured against Microsoft AD** (UAT-276-12 and UAT-276-13 SKIP GAP; the 5.35.1 notes say so).
- **Suggested next:** Lab Truth, then Dashboard Parity (`.planning/milestones/v5.35-REQUIREMENTS.md`, Future Requirements).
- **Dates:** `hw_cve` was verified 2026-12-29 on a 30-day cadence, so it goes stale after 2027-01-28.
- 56 pending todos, 30 with no owner field, 2 high priority. 0 open debug sessions. `.planning/LEDGER.md`:
451 open (23 P2, 428 P3), 0 P1, 0 P0.

<details>
<summary>Current State at the v5.35 open (2026-12-27) — superseded</summary>

**v5.35 Detection Truth is OPEN (2026-12-27, Phases 276–280.1).** See `## Current Milestone` below. It opened after the
PM review of `.planning/LEDGER.md` (`.planning/research/v5.35-PM-REVIEW.md`), with the main in-scope defects
re-checked in source at `245a732e`. `pyproject.toml` and README both read 5.34.1.

**v5.34 Operator Surfaces Truth CLOSED 2026-12-27, shipped as `v5.34.0` and `v5.34.1`.** 8 phases (268–275), 48 plans,
**46/46 requirements**. Audit `tech_debt`, no blockers: requirements 41/41, phases 7/7 (271 and 272 `human_needed`, every human item since PASS),
integration 12/14 seams with two defects (W1, W2), flows 8/9, Nyquist 7/7. The operator had both defects fixed first, in
Phase 275 (5 more requirements, verified 5/5), and shipped them as 5.34.1.
Archive: `.planning/milestones/v5.34-ROADMAP.md`. v5.35 opened the same day.

**Releases:**
- `v5.34.0` on `d09eee41` (PR #141, 2026-12-27, release run 52062768956): Phases 268–274.
- `v5.34.1` on `9367d9e3` (PR #142, 2026-12-27, release run 52153253842): Phase 275.
- Both on PyPI as `quirk-scanner` with both attestations OK and on GitHub Releases with the Windows zip; UAT-1-02 PASS on
  each published wheel (clean venv, Python 3.13). `SCORING_VERSION` moved from 4.1 to 4.2 in 5.34.0.

**What shipped:**
- **Export and compare truth (268).** Export PDF prints the scan on screen and fails fast for a deleted one; Compare
  withholds numbers for Incomplete scans; /print coverage counts only phases that should have run.
- **Dashboard text and state truth (269).** The executive verdict, New Scan panels, credential warnings, scan-date
  badge, QRAMM states and Roadmap contrast match the behaviour behind them.
- **Notifications and ticketing truth (270).** Internal notify endpoints need a server-policy opt-in; skipped and failed
  deliveries are visible; ticket and SIEM exit codes tell the truth; ticket fingerprints keep instances apart.
- **REST fuzz findings (271).** Every REST fuzz result at MEDIUM or above is a finding on every surface;
  `SCORING_VERSION` 4.2.
- **Finding identity and closure (272).** Every derived finding has a stable `finding_key`; idle fleet sensors no longer
  block closure between CLI scans.
- **Generated CLI reference (273).** `docs/cli-reference.md` is built from the parsers and gated for drift.
- **Releases (274, 275).** 5.34.0, then 5.34.1 with the audit's two P2 findings fixed: the Storyline theme and the Compare
  Endpoints tab, plus the weak-cipher advice.

**What to carry forward:**
- **P2:** `261224-openapi-scanner-rows-reach-no-finding-surface` (the fix moves the score); the cloud-init VM boot
  (`261201-cloud-init-venv-vm-boot-unverified`); the CBOM minimum-elements watch (`cbom-cisa-minimum-elements-watch`,
  due 2027-03-19).
- **Next milestone, operator decision:** /print labels QRAMM state per practice area
  (`261226-qramm-print-unanswered-practice-self-assessed`).
- **P3 from Phase 275:** four Compare Endpoints edge cases, the key-size gap, the storyline API's RC4-only guidance, and
  the container job that can start before pip sees a new release (`261227-*`).
- **Dates:** `hw_cve` was verified 2026-12-27 on a 30-day cadence, so it goes stale after 2027-01-26.
- 56 pending todos, 30 with no owner field, 2 high priority. `.planning/LEDGER.md`: 396 open (23 P2, 373 P3), 0 P1, 0 P0.

</details>

<details>
<summary>Current State at the v5.34 open (2026-12-24) — superseded</summary>

**v5.34 Operator Surfaces Truth is OPEN (2026-12-24, Phases 268–274).** See `## Current Milestone` below.
It opened after the PM review of `.planning/LEDGER.md` (`.planning/research/v5.34-PM-REVIEW.md`). That review
re-checked every in-scope row and umbrella member against `main` at `851d00b6` and found none already fixed
(eight partly fixed). The milestone-boundary version-drift audit was clean: 5.33.0 in `pyproject.toml`,
README, UAT-1-02 and the UAT-SERIES header.

**v5.33 Evidence Truth CLOSED 2026-12-23, shipped as `v5.33.0`.** 6 phases (262–267), 52 plans, **29/29
requirements**. Audit `tech_debt`, no blockers: phases 6/6 (262, 264, 265 `human_needed`, every batched HUMAN-UAT
item since PASS), integration 6/6 seams, flows 7/8, Nyquist 6/6. The operator completed the milestone and accepted
the audit's tech debt. Archive: `.planning/milestones/v5.33-ROADMAP.md`. v5.34 opened 2026-12-24, after PR #137 carried the
close and archive to `main` and PR #139 fixed the port-443 CI flake (`851d00b6`).

**Release:** `v5.33.0` (2026-12-23, annotated tag `8363df6b` on `3a7d710e`, PR #135, release run 51424742614), on
PyPI as `quirk-scanner` 5.33.0 with both attestations OK and on GitHub Releases with the Windows zip; UAT-1-02 PASS
on the published wheel (clean venv, Python 3.13). No separate milestone tag. Every commit after `3a7d710e` is
planning or docs (the Phase 267 close `75e589bc`, PR #136, and this archive). The stacked phases 262–266 reached
`main` in one PR (#134, merge `fea98b96`).

**What shipped:**
- **Hardware scan scoping (262).** Hardware rows record the scan or sensor push that found them; each scan's CLI
  report, `/print`, Export PDF and CBOM list only that scan's devices; the Hardware, drift, re-probe and lifecycle
  views are labelled fleet-wide, with legacy rows shown as "Scan not recorded"; the merged sensor CBOM carries
  `quirk:hw-cve-ids`; the IOS-XE catalog gap is settled against NVD.
- **CBOM and compliance assertion truth (263).** `quirk:fips140-3-status` comes from the new date-gated
  `quirk/compliance/fips_approved.py` table (a cited basis per row, complete by a run-time gate) instead of the
  post-quantum level; HTTP, UNKNOWN and ERROR rows emit no `protocol:tls` component; CMVP certificates carry their
  CSRC status and Historical ones never count as coverage.
- **Sensor history truth (264).** Each past sensor session is scored with the merge calibration in force when it
  was scanned (`as_of` resolver, balanced fallback with a note); one unscorable session no longer fails History or
  Trends; air-gap pushes merge in scan order; the storyline lift matches the roadmap for sensor rows; the Sensors
  empty state shows the real enrol commands; the private Phase 260 follow-up is resolved.
- **Mail and broker detection truth (265).** A mail host without STARTTLS is an assessed HIGH, unreachable mail
  ports read as unanswered, mail-only hosts are probed or named, resumed scans keep every email and broker label,
  plaintext Redis is identified on any port, and the Motion tab drops refused port-25 probes.
- **API and identity detection truth (266).** The REST fuzzer attaches the operator's credential only to in-scope
  HTTPS probes and scrubs it by value; `http_creds` is one MEDIUM spec-level row; URL specs are fuzzed from the
  OpenAPI phase's copy; budgets below 1 are refused (`QRK-FUZZ-003`); merged, notify and Trends findings use the
  console's designated TLS ports; Kerberos never uses an IP literal as the realm (KDC reply, then a BASE-scope
  rootDSE read) and its LDAP leg is time-bounded.
- **Release 5.33.0 (267).** `hw_cve` re-verified, the CBOM guidance watch re-checked (not published), the Phase 258
  HUMAN-UAT walkthrough passed, three walkthrough fixes, and 5.33.0 published. `SCORING_VERSION` stays 4.1.

**What to carry forward:**
- **New P2 from the audit:** `261223-fuzz-http-creds-row-has-no-rendered-finding-title` (the fuzz `http_creds` row
  has no finding title on any surface while three docs promise one).
- **Carried P2:** `261201-cloud-init-venv-vm-boot-unverified`, `261016-a11y-storyline-contrast-flake`,
  `cbom-cisa-minimum-elements-watch` (due 2027-03-19).
- **CI:** chaos-lab runner port-443 flake, six hits this milestone (`261222-ci-chaos-lab-runner-port-443-held`).
- **P3:** 40 rows opened during v5.33 remain OPEN, among them the FIPS judgement calls awaiting NIST rulings.
- Human dates: `hw_cve` was checked against its sources 2026-12-23 (30-day cadence; the gate trips about
  2027-01-22). Work out ages from source rather than reading this line.
- 81 pending todos, 35 with no owner field, 2 high priority. `.planning/LEDGER.md`: 376 open (37 P2, 339 P3), 0 P1,
  0 P0.

</details>

<details>
<summary>Current State at the v5.33 open (2026-12-21) — superseded</summary>

**v5.33 Evidence Truth is OPEN (2026-12-21, Phases 262–267).** See `## Current Milestone` below.
It opened after the PM review of `.planning/LEDGER.md` (`.planning/research/v5.33-PM-REVIEW.md`, Scope A). That
review re-checked every open P2 row and P2 umbrella member against `main` at `190a9d0d` and found none already
fixed. Its ledger corrections are commit `88e8afc3` (365 open: 0 P1, 52 P2, 313 P3). The milestone-boundary
version-drift audit was clean: 5.32.0 in `pyproject.toml`, README, UAT-1-02 and CHANGELOG.

**v5.32 Report Truth CLOSED 2026-12-21, shipped as `v5.32.0`.** 7 phases (255–261), 101 plans, **51/51
requirements**. Audit `tech_debt`, no blockers: phases 7/7 (258 `human_needed`), integration 25/27, flows 5/5,
Nyquist 7/7. The operator completed the milestone and accepted the audit's tech debt. Archive:
`.planning/milestones/v5.32-ROADMAP.md`. v5.33 opened 2026-12-21, after PR #133 carried the close and archive
to `main` (`190a9d0d`).

**Release:** `v5.32.0` (2026-12-21, annotated tag `e11fdb7f` on `8f2f3234`, PR #132, release run 50832095737), on
PyPI as `quirk-scanner` 5.32.0 with both attestations OK and on GitHub Releases with the Windows zip; UAT-1-02 PASS
on the published wheel (Python 3.13). No separate milestone tag. Every commit after `8f2f3234` is planning or docs
(the Phase 261 close `55d7d39d` and the audit's ledger rows `4f068c13`). GHSA-928c-2vcm-f4wf was published
2026-12-21 for `261209-lp-02` (quirk-scanner >=5.5.0,<=5.31.0, patched in 5.32.0, CVSS 3.3 Low, CWE-347).

**What shipped:**
- **Classification and CBOM correctness (255).** DNSSEC ECDSA reads quantum-vulnerable, a P-256 SAML certificate
  raises no false CRITICAL, ML-DSA certificates are recorded with credit, the SSH advisory follows the offered
  KEX, legacy-only TLS is HIGH on both surfaces, and the CBOM registers no component for advisory or closed
  rows; README, `report-interpretation.md` and the vault hub caught up.
- **Report and dashboard agreement (256).** Kerberos, DNSSEC, S/MIME and AD CS weaknesses are named findings in the
  CLI report and the dashboard from one evaluator; the divergence gate matches on canonical titles with exact
  per-family counts.
- **Score inputs (257).** Scan-error counters count scanned assets only, one legacy-TLS source, the burndown counts
  observed classical KEX, the PQC probe row no longer counts as an asset, QRAMM stale detection reads the
  saved answers, and DNSSEC SERVFAIL and Kafka plaintext need a real answer.
- **One calibration profile (258).** Each scan records its calibration and every surface (headline, Trends,
  Compare, merge, notifications, merged sensors) scores it from that row; certificate reuse is counted per scan; the CLI report
  shows the burndown or the closure refusal; `SCORING_VERSION` 4.1, where an open MEDIUM limits the score to 95.
- **Firmware CVE reach (259).** Firmware versions are read from `sysDescr` and banners, matched with a train-aware,
  fail-closed comparator and multi-branch ranges; the SNMP sweep gets the PQC lookup; Export PDF carries the
  Hardware PQC Advisory.
- **API-auth and gate fixes (260).** One recursive route walker backs the API-auth gates on every FastAPI
  version, sensor enroll refuses a repeated YAML entry, `999.124` is resolved, `safe_str` redacts AWS access ids, one bad
  schedule cannot stop the scheduler daemon, and the UAT citation gate runs slow nodes.
- **Release 5.32.0 (261).** Every catalog on a 90-day or shorter cadence checked against its source, the CBOM
  guidance watch re-checked (not published), stale UAT results re-run, towncrier removed, an authNoPriv lab user,
  and 5.32.0 published.

**What to carry forward:**
- **First v5.33 phase:** `261209-scan-report-lists-hardware-from-other-scans` (P2; known defect in the 5.32.0 notes,
  workaround one DB per engagement), with audit W-3 `261221-merged-cbom-drops-hardware-cve-ids` (P2) as companion.
- **258 IN-07:** `261208-a05-old-sensor-sessions-rescored-with-newest-merge-run` (P2), fix in v5.33.
- **Private:** `261210-lp-04` needs scheduling in v5.33 (id only).
- **HUMAN-UAT:** 258-HUMAN-UAT items 1-7 (UAT-258-06/-10/-14/-17/-18 and the 258-03/-11/-12 live confirmations,
  `261209-phase-258-human-uat-pending`), and the cloud-init VM boot (`261201-cloud-init-venv-vm-boot-unverified`,
  P2).
- **Audit P3 rows:** `261221-scan-latest-score-fallback-reports-zero`, `261221-dashboard-cbom-tab-skips-non-asset-rule`,
  `261221-two-finding-derivers-parity-risk`, `261221-trends-calibration-fields-unread-by-ui`.
- **Watch:** CISA/NIST CBOM minimum-elements guidance, due 2027-03-19 (`cbom-cisa-minimum-elements-watch`).
- Human dates: `hw_cve` was checked against its NVD sources 2026-12-10; re-check by 2027-01-09 (the gate trips
  2027-01-10). Work out ages from source rather than reading this line.
- 97 pending todos, 36 with no owner field, 2 high priority. `.planning/LEDGER.md`: 367 open (52 P2, 315 P3), 0 P1,
  0 P0.

</details>

<details>
<summary>Current State at the v5.32 open (2026-12-06) — superseded</summary>

**v5.32 Report Truth is OPEN (2026-12-06, Phases 255–261).** See `## Current Milestone` below.
It opened after the PM review of `.planning/LEDGER.md` (`.planning/research/v5.32-PM-REVIEW.md`, Scope A) and a
re-verification of every P2 candidate against `main` at `d9347458`; the ledger reprioritisation it recommended is
`afc3c9be` (321 open: 4 P1, 85 P2, 232 P3). The milestone-boundary version-drift audit was clean apart from
README's "What's New" block, which stops at v5.29 (DOCS-06).

**v5.31 Settings Truth CLOSED 2026-12-06, shipped as `v5.30.1` and `v5.31.0`.** 7 phases (248–254), 83 plans,
**32/32 requirements**. Audit `tech_debt`, no blockers: phases 7/7, integration 20/25, flows 8/10, Nyquist 7/7.
The operator completed the milestone and accepted the audit's tech debt. Archive:
`.planning/milestones/v5.31-ROADMAP.md`. v5.32 opened 2026-12-06, after PR #124 carried the close and archive
to `main` (`d9347458`).

**Releases:** `v5.30.1` (2026-12-04, tag on `85e47101`, PR #117, release run 47433376527) and `v5.31.0`
(2026-12-06, tag `44037f5d` on `8541b5be`, PR #123, release run 47708652967), each on PyPI with attestations and
on GitHub Releases with the Windows zip; UAT-1-02 PASS on each published wheel. Every commit after `8541b5be` is
planning or docs (the W-4 CHANGELOG and release-notes wording, `969ea3b6`).

**What shipped:**
- **Release 5.30.1 (248).** Phase 247's v5.30 audit cleanup with real CHANGELOG notes, and the N1 fix: sensor
  pushes carry every data column through a model-derived wire codec, so an error-only row is never counted clean.
- **Dead-setting truth (249).** DNSSEC/SAML/Kerberos timeouts bound their scanners, `scan.retry` is retired with a
  named warning, profiles keep explicit values, repeated YAML keys are reported, CIDR excludes work.
- **Dashboard settings parity (250).** Every per-scan setting is on New Scan, server-wide settings are on an
  API-token admin page, no control does nothing, Clone keeps the whole configuration, and a run-time parity gate
  holds it.
- **Per-scan reports and GUI-first defaults (251).** Any scan's reports download from the dashboard, bare `quirk`
  opens the dashboard on a TTY (`quirk wizard` keeps the wizard), a Health Check page ports `doctor`, and every
  CLI-only subcommand has a recorded reason.
- **SNMP and fingerprint truth (252).** Fingerprinting honours `enable_snmp` and the configured community; the
  bulk sweep stores only real, tiered answers; SNMPv3 levels are named right; OT probes run one at a time per host.
- **Hardware surfaces and catalog identity (253).** Truthful hardware states in reports, CBOM and dashboard; CNSA
  2030/2033 labelled as planning windows, not verified deadlines; every `HARDWARE_MATRIX` entry has a `doc_ids`.
- **Release 5.31.0 (254).** Lab docs match the lab, every catalog re-verified, the CISA/NIST CBOM guidance checked
  (not yet published), 5.31.0 published.

**What to carry forward:**
- **P2:** firmware CVE version ranges never match SNMP/SSH/HTTP-identified devices
  (`261206-hw-cve-version-ranges-unreachable-for-snmp-ssh-http-devices`), disclosed in the 5.31.0 CHANGELOG.
- **Audit W-1..W-3 (P3):** `261206-sensor-ingest-lifecycle-alerts-ignore-admin-notifications`,
  `261206-clone-drops-single-value-credentials-silently`, `261206-dashboard-export-pdf-has-no-hardware-advisory`.
  W-4's CHANGELOG wording is fixed in `969ea3b6`; the published 5.31.0 GitHub Release body keeps the old wording.
- **HUMAN-UAT:** UAT-251-17 and UAT-251-18 (`251-HUMAN-UAT.md`), 252-HUMAN-UAT Part 3 (SNMPv3 authNoPriv badge),
  and the cloud-init VM boot (`261201-cloud-init-venv-vm-boot-unverified`, P2).
- **Watch:** CISA/NIST CBOM minimum-elements guidance, due 2027-03-19 (`cbom-cisa-minimum-elements-watch`).
- Deferred at the v5.31 open: the `999.136` detection-quality members and the P2 clusters `999.131`–`999.135`,
  `999.137`–`999.139`.
- Human dates: `hw_cve` was re-verified 2026-12-06 for 5.31.0 (30-day cadence); recompute ages rather than
  reading this line.
- 135 pending todos, 39 with no owner field, 2 high priority. `.planning/LEDGER.md`: 327 open, 0 P1, 0 P0.

</details>

<details>
<summary>Current State at the v5.31 open (2026-12-04) — superseded</summary>

**v5.31 Settings Truth is OPEN (2026-12-04, Phases 248–254).** See `## Current Milestone` below.
It opened after the PM review of `.planning/LEDGER.md` and a re-verification of every candidate against
`main` at `48a504b2`; the milestone-boundary version-drift audit was clean (5.30.0 everywhere).

**v5.30 Operator Path Truth CLOSED 2026-12-03, shipped as `v5.30.0`.** 7 phases (241–247), 69 plans,
**34/34 requirements**. Audit `tech_debt` after Phase 247 closed the first run's five warnings: phases 7/7,
integration 25/26, flows 4/4, Nyquist 7/7. Archive: `.planning/milestones/v5.30-ROADMAP.md`.
v5.31 opened 2026-12-04, after PR #115 carried the close and archive to `main` (`48a504b2`).

**Release:** `v5.30.0` (2026-12-03, tag on `f876b71c`, PRs #111 and #112, release run 47116548868), on PyPI with
attestations and on GitHub Releases with the Windows zip; UAT-1-02 PASS on the published wheel. **Phase 247
(PR #114, main `83d63422`) is on `main` but not yet released.**

**What shipped:**
- **Connector truth (241).** Azure Key Vault keys become endpoints, Azure Blob encryption reads correctly in the
  CBOM, one bad Kubernetes entry cannot stop the others, a MySQL client error is named, and the PostgreSQL
  database is selectable.
- **Source and container scanning truth (242).** A bundled Semgrep crypto ruleset, honest refusal of URL source
  targets, and true install hints and missing-extra advisories.
- **Operator guidance truth (243).** Every hint and doctor remediation names something real; the compliance
  title-join gate runs strict.
- **Packaging, install and release tooling (244).** `db migrate`, the fresh-clone hook, the Windows installer,
  cloud-init in a venv and the release tooling do what they say.
- **v5.29 carry-forward (245).** Trends counts every weak key, confidence counts probe failures only, and the
  chaos-lab idempotency test tells an outage from a regression.
- **Security, dependencies and release (246).** No lab private key tracked, 0 open Dependabot alerts, sslyze 6
  and 7 via `sslyze_compat` with no silent fallback, every catalog green, 5.30.0 published.
- **Audit cleanup (247, unreleased).** Every CLI command resolves the canonical DB; a broken sslyze follows one
  rule; a broker sslyze error counts once; config refusals are not outages; DB rows name their real outcome.

**What to carry forward:**
- **N1 (P2):** the sensor push drops `scan_error` and its siblings, so error-only rows count as clean endpoints on
  the console (`261203-sensor-push-drops-error-fields`).
- **Release Phase 247 (P2):** CHANGELOG `[Unreleased]` is empty (`261203-changelog-unreleased-empty-for-247`);
  decide the confidence/evidence version bump first (`261203-confidence-version-not-bumped-for-247`, P3).
- **HUMAN-UAT (P2):** cloud-init on a real Ubuntu 22.04/24.04 VM (`261201-cloud-init-venv-vm-boot-unverified`).
- The nine Phase 247 review follow-ups (261203, P3), and the 243/245/246 OPEN rows.
- Deferred at the v5.30 open and still open: dashboard parity for operator YAML settings (`261105`, P1) with
  `999.121`, and hardware-matrix document ids (P1).
- Human dates: `hw_cve` was re-verified for 5.30.0 (30-day cadence); recompute ages rather than reading this line.
- 171 pending todos, 44 with no owner field, 4 high priority. `.planning/LEDGER.md`: 325 open, 4 P1, 0 P0.

</details>

<details>
<summary>Current State at the v5.30 open (2026-11-30) — superseded</summary>

**v5.30 Operator Path Truth is OPEN (2026-11-30, Phases 241–246).** See `## Current Milestone` below.
It opened after the PM review of `.planning/LEDGER.md` and a re-verification of every cluster member
against `main` at `da5fc57f`; the milestone-boundary version-drift audit was clean (5.29.3 everywhere).

**v5.29 Surface Agreement CLOSED 2026-11-30, shipped as `v5.29.0`–`v5.29.3`.** 5 phases (236–240), 59 plans,
**25/25 requirements**. Audit `tech_debt` after 5.29.3 closed its one blocker: phases 5/5, integration 16/18,
flows 5/7, Nyquist 5/5. Archive: `.planning/milestones/v5.29-ROADMAP.md`. v5.30 opened the same day.

**Releases:** `v5.29.0` (2026-11-19, PR #90) and the `v5.29.1` hotfix (2026-11-20, PR #91); `v5.29.2`
(2026-11-29, PR #95: re-verified SNMP/hardware catalogs, an image-reference redaction residual, `sslyze<7`);
`v5.29.3` (2026-11-30, PR #97: the audit's B1/W3, outcome-label and trust-gate user-part parsing). All on PyPI and
GitHub Releases; UAT-1-02 PASS on the published 5.29.3. Advisory GHSA-qh89-6q2c-56mq reads patched in 5.29.3.

**What shipped:**
- **Surface agreement.** For the same scan the dashboard and report give the same severities and headline score,
  and a new divergence fails CI (236). History, Trends, Compare, the Executive Skipped badge, Export PDF and notify
  count every finding, skip and outage, and a running scan is never shown as the latest (237).
- **Identity and certificate findings (238).** Weak JWKS keys score; the Identity page shows JWT results; a
  non-metadata SAML answer reads `unexpected_response`; mTLS is detected under TLS 1.3; SHA-1 leaf certificates
  produce a finding.
- **Trust gate (239).** One target shape and one parser per connector field, no LDAP referrals, non-ASCII IP
  literals refused, registry-only container scanning with plain image references.
- **Confidence and release truth (240).** Confidence below 60 above 50% probe errors; known-defect wording
  withdrawn only for what was fixed; every date-gated catalog re-verified against its source.

**What to carry forward:**
- **W1 (P2):** Trends/Compare/notify collapse several weak keys on one JWKS URL to one finding
  (`261130-trends-collapse-weak-jwks-keys-on-one-url`).
- **W2 (P2):** the confidence ceiling counts connector-skip ADVISORY rows as probe errors
  (`261130-confidence-ceiling-counts-connector-skip-rows-as-errors`); whether mTLS-blocked and
  unexpected-response rows should count is an operator call.
- **sslyze 7:** `SUPPORTED_GROUPS` migration before the `<7` cap can lift, and a loud failure when sslyze errors
  (`261129-tls-scanner-sslyze-7-supported-groups`, `261129-sslyze-api-error-falls-back-silently`, both P2).
- **CI:** the chaos-lab idempotency flake now fails on Ubuntu mirror outages as well as Docker Hub throttles
  (`261108-chaos-idempotency-throttle-unclassified`, P2); it cost two reruns on PR #97.
- Deferred to v5.30 at the v5.29 open and still open: the connector, packaging and docs clusters
  (`999.126`–`999.129`), the chaos-lab fixtures cluster, Azure Key Vault endpoints, `install.ps1` sensor
  config, the Semgrep ruleset, and `A0527:PUBREPO-LAB-KEYS` (P1).
- Human dates: hardware_meta and snmp_meta were re-verified 2026-11-21 (90-day cadence); `hw_cve` has the
  tightest window (30 days); recompute ages rather than reading this line.
- 202 pending todos, 40 with no owner field. `.planning/LEDGER.md`: 323 open, 12 P1, 0 P0.

</details>

<details>
<summary>Current State at the v5.29 open (2026-11-15) — superseded</summary>


**v5.29 Surface Agreement is OPEN (2026-11-15).** See `## Current Milestone` below. It opened after
the PM review of `.planning/LEDGER.md` the operator asks for at every boundary, and after the
milestone-boundary version-drift audit (clean: pyproject, README, UAT-SERIES, CHANGELOG and the
latest tag all read 5.28.2). Phase 236 (score-divergence closure, `999.132`) is carried in as the
first phase.

**v5.28.2 Connector Coverage Truth SHIPPED 2026-11-08 as `v5.28.2`** (tag on `a8c7fc65`, the PR #71
merge; release run 42525338154). 2 phases (235.3–235.4), 30 plans, **10/10 requirements**. Audit
`tech_debt`: phases 2/2, integration 15/17, flows 2/4, Nyquist 2/2. **The announcement is GO**
(operator, 2026-11-08), with the SAML non-metadata-answer known issue added. No agent has posted it.

**v5.28.1 Install & Source-Scan Truth SHIPPED 2026-11-05 as `v5.28.1`** (tag on `68bbe62d`, the PR
#66 merge). 2 phases (235.1–235.2), 15 plans, **16/16 requirements**. No milestone audit was run;
each phase verified `passed`. Its announcement was NO-GO, which v5.28.2 resolved.

**What shipped:**
- **A connector reads `ran` only if a target answered (v5.28.2).** Otherwise it reads `skipped` with
  a named reason (`internal-target-refused`, `auth-failed`, `missing-credentials`, `failed`), emits
  an ADVISORY scan-error row that counts in the score, and Scan Coverage, the empty states and the
  reports show why. A run-time backstop enumerates connectors from source and was red on the
  pre-fix code. The New Scan form warns about internal JWT/SAML URLs.
- **Install truth (v5.28.1).** An unpinned install on Python 3.15 fails loudly instead of
  backtracking (4.10.0–5.21.0, 5.25.0 and 5.27.0 yanked). A missing `semgrep` or `syft` reads as
  not assessed and counts as a scan error. `doctor` reports the Python range, missing scanners and
  unusable DB paths truthfully.
- **Release evidence that cannot pass falsely.** The smoke harness, audit and attribution scripts
  and the Semgrep/CHANGELOG gates each have red-on-defect fixtures. 5.28.2 was released only after a
  two-pass chaos-lab GUI walkthrough of the exact wheel that was then published.

**What to carry forward:**
- **F1 (P1, a 235.3 regression):** the Executive Skipped badge drops later skipped connectors after
  a connector error row with no category. Score and Scan Coverage are unaffected. Todo
  `261109-executive-skipped-badge-drops-null-category-entries`.
- **F2:** the dashboard Export PDF shows a skip-lowered score with no reason. Todo
  `261109-dashboard-export-pdf-omits-coverage-skip-reasons`.
- Trends and notify hide a full JWT/SAML/DNSSEC outage (B-WR-07, wider than first recorded); a SAML
  URL answering with a non-metadata page reads `ran`/0 (disclosed).
- **Phase 236 (v5.29 candidate):** the four score-affecting dashboard/report divergences
  (`999.132`). `999.131`, `999.139`, `999.135` and DETECT-02 carry over from v5.28.
- Human actions:
  - **re-verify CMVP by hand before 2026-11-24** (never `quirk compliance cmvp refresh`); hw_cve
    trips 2026-11-29, pqc_deadlines and snmp_meta 2026-12-02, hardware_meta 2026-12-13;
  - post the GO'd announcement;
  - triage the 67 open Dependabot alerts on `main` (0 critical, 32 high).
- 208 pending todos, 62 with no owner field. `.planning/LEDGER.md` holds every open item.

</details>


<details>
<summary>Current State at the v5.28 close (2026-11-03) — superseded</summary>

**Now open: v5.28.1 Install & Source-Scan Truth** (patch release, Phases 235.1–235.2; see Current
Milestone below). Ship by 2026-11-23.

**v5.28 Score & Finding Truth CLOSED and ARCHIVED 2026-11-03, and it SHIPPED as `v5.28.0`
(2026-10-30).** All 9 phases complete (227–235), 88 plans, **29 of 29 requirements satisfied**.
`quirk-scanner` 5.28.0 is on PyPI and GitHub Releases (tag `7df48cb6` on `efc0bb56`, the PR #63
merge). The audit at `0b322026` returned `tech_debt`: phases 9/9, integration 24/28, flows 9/12,
Nyquist 9/9, with no requirement, integration or flow gaps. `main` was re-observed green at
`66e6a992` after PR #64 (`branch_ci_state.py` exit 0). Archived to `.planning/milestones/v5.28-*`,
and `.planning/REQUIREMENTS.md` was removed on purpose.

**The announcement launch gate is GO** (operator, 2026-10-30, `235-LAUNCH-GATE.md`). It was decided
by the D-30 attributed-gap rule: score-affecting dashboard/report divergences are disclosed as
known defects in the CHANGELOG and README instead of being fixed first. The announcement draft is
claim-checked, but as of this close nobody has posted it.

**What shipped:**
- **Scoring 4.0, chosen by measurement (P2b, `999.120` closed).** A third, independent instrument
  (Phase 233) ruled out all three of 212's candidate fix shapes. Phase 234 applied what the
  measurement pointed to:
  - an absolute count curve anchored at `N_REF=40`;
  - classical certificate keys (RSA, ECDSA, EdDSA) no longer count as ready;
  - a PQC certificate-key bucket;
  - an mTLS presence credit.

  Observing more healthy endpoints no longer raises a score. The P2b property test passes, and all
  five ladder rungs were re-measured: R5 moved from 18/71 to 18/74, and R1–R4 are unchanged.
- **Cross-surface parity (XSURF-05..08):**
  - Near-expiry certificates are MEDIUM on both surfaces.
  - Certificate checks run only on TLS rows.
  - Trend, timeline, merge, per-segment and compare scores apply consequence ceilings.
  - Refused or timed-out mail ports are not scored as plaintext.
- **Finding and state truth (FIND-11..13):** closure states reflect what each scan observed, drift
  notifications compare two real scan runs, and `sensor merge` keeps every endpoint of each sensor's
  latest push.
- **Findings that fire (DETECT-01..05):** code-signing EKU, Kerberos etype (decoded KRB_ERROR 25),
  JWKS credentials on the wire, RFC 7617 `--auth-basic`, and `alg: none` as an ordinary CRITICAL.
- **QRAMM surfaces (QRAMM-17..20, SCORE-10):**
  - The compliance map refetches.
  - The scorecard says "Not assessed", self-assessed dimensions score at full weight, and overall
    is the mean of the assessed dimensions.
  - Stale and legacy scores read "Stale - recalculate".
  - `doctor`, `qramm` and `cve --help` work.
- **Post-launch visible fixes (POLISH-01..04):** `/fonts` is served, every install hint is a
  pasteable quoted `pip install 'quirk-scanner[...]'`, the report header carries the brand logo,
  and the README links resolve on PyPI.
- **Release (LAUNCH-01..05):** `v5.28.0` passed a clean-install smoke from PyPI on every leg, with
  verified attestations. Source scanning fails honestly when the Semgrep ruleset is unavailable,
  `doctor` separates required from optional tools, and Python 3.10–3.14 is the stated range.

**What to carry forward:**
- **5.28.1 comes before v5.29.**
  - CR-01: the `<3.15` requires-python cap makes an unpinned install on Python 3.15 silently pick
    5.27.0 (`999.129`).
  - CR-02: a missing `semgrep` binary with `source_targets` set records the source phase as
    "ran" with zero findings, and `doctor` exits 0 (`999.127`).
  - The CHANGELOG `[5.28.0]` known-defect wording and the frozen PyPI long description also need
    correcting. The Phase 235 SC4 operator override expires with that release.
- **Phase 236 (v5.29 candidate):** close the four score-affecting xsurf divergences (`999.132`).
- Calibration profile is ignored on trend/compare/merge/notify (`999.131`).
- The QRAMM Scorecard legacy/stale branch is unreachable (`999.139`).
- Sensor-push rows interleave in drift sessions (`999.135`).
- Kerberos weak-etype findings are dashboard-only (DETECT-02, disclosed).
- The README hero is still the 5.27.0 capture.
- Human actions:
  - re-verify CMVP by hand before 2026-11-24 (never `quirk compliance cmvp refresh`);
  - post the announcement;
  - triage the 80 Dependabot alerts on `main` (4 critical, 33 high).
- 195 pending todos, 45 with no owner field. OWN-01's gate polices `doc224` todos only.

</details>

<details>
<summary>Current State during v5.28 (Phases 227–228, 2026-10-15) and at the v5.27 close — superseded</summary>

**v5.28 Phase 227 (Todo Ownership Gate) complete 2026-10-15 — OWN-01 validated.** All 118 pending `doc224`
todos name a live owner (13 v5.28 requirements; 105 open HORIZON rows: 999.119, 999.121 and new
999.126-999.137), with zero closures from the live D-13 triage. `tests/test_backlog_reconciliation_gate.py`
now fails on an ownerless, unquoted-`999.N`, closed-row or checked-requirement owner for any `*doc224*` todo.
Next: Phase 228 (Cross-Surface Score Parity).

**v5.28 Phase 228 (Cross-Surface Score Parity) complete 2026-10-15 — XSURF-05..08 validated.** Near-expiry
certificates are MEDIUM on both surfaces, certificate/TLS checks run only on TLS rows, trend, timeline, merge,
per-segment and compare scores apply consequence ceilings, and refused or timed-out mail ports are not scored.
The dashboard and report pipelines still diverge on Kerberos/DNSSEC, legacy TLS and weak-cipher classes
(999.132); the phase does not claim they always agree. Next: Phase 229 (Finding & State Correctness).

**v5.27 Launch Readiness CLOSED and ARCHIVED 2026-10-15, and it SHIPPED as `v5.27.0`.** All 7
phases complete (222–226, with 222.1 and 225.1 inserted), 75 plans, **20 of 20 requirements
satisfied**. DOC-04 was accepted as scoped by operator override. `quirk-scanner` 5.27.0 is on PyPI
and GitHub Releases, tagged on `265ea2e8`. It is the first tag since `v5.25.0`, so it also ships the
v5.26 accessibility work. The audit at `main` `53476765` returned `tech_debt`: phases 7/7,
integration 13/15, flows 3/3, Nyquist 7/7. Archived to `.planning/milestones/v5.27-*`, and
`.planning/REQUIREMENTS.md` was removed on purpose.

**The social-launch gate is satisfied.** The operator committed to posting QUIRK publicly only after
a claim-by-claim doc review and a tagged release. Both are done, and the gate is recorded in HORIZON
and STATE (REL-07).

**What shipped:**
- **Brand on every served surface:** the README `<picture>` logo (GitHub light/dark, and PyPI), a
  "Generated by" colophon on HTML, PDF, DOCX and `/print`, the sidebar logo and narrow-rail glyph,
  and the SVG/PNG/ICO favicon. All of it is regenerated from source and byte-gated by
  `tests/test_brand_assets_freshness.py`. Brand guidelines v2 adds a Product UI palette (Ink-violet
  accent, unchanged grounds), and no contrast ratchet regressed.
- **Doc claims are verified, not asserted:** the user-facing doc set is enumerated from the repo,
  and `docs/doc-claim-ledger.jsonl` (8,927 rows) is gated by `tests/test_doc_claim_ledger_gate.py`.
  Each claim was checked by running the command, grepping the source or hitting the registry. The
  master guide was regenerated, the vault is synced by `scripts/sync_vault_guides.py`, and the README
  hero was retaken from the canonical DB with correct gauges.
- **Pre-release security hardening (225.1):** strict operator-token config loading, per-hop
  redirect validation, `trusted_targets` over every entry point, redacted error text, sensor-push
  audit rows, and a score-neutral HIGH finding for JWKS with verification disabled. Six advisories
  were published.

**What to carry forward.** DOC-04's 4.0% residual in deep reference docs is owned by `999.123`.
The bundled JetBrains Mono was never served (W15); fixed in Phase 232 (`1197e608`), which mounts `/fonts`. 118 `doc224` product-defect todos exist,
14 of them high priority and 117 with no owner field, so no gate polices them. The next milestone's
PM review owes them an owner. `999.120` (P2b, P1, operator-reserved) is the v5.28 anchor.

<details>
<summary>Current State at the v5.26 close and v5.27 Phase 222 (2026-10-02) — superseded</summary>


**v5.27 in progress — Phase 222 Brand Identity Landed COMPLETE 2026-10-02 (1 of 5).** PR #52 and
PR #46 merged to `main`. The phase branch is PR #53, which is open and is the operator's to merge.
**BRAND-01, BRAND-04 and BRAND-05 are Complete:**
- **Reproducible brand:** the brand regenerates byte-identically, and the new generator-drift gate
  `tests/test_brand_assets_freshness.py` covers the SVGs, the packaged copies and a resvg-py PNG. The
  PNG matches byte for byte on macOS and Linux CI.
- **README logo:** a `<picture>` element with light and dark sources. The operator approved it on
  GitHub; the PyPI render is checked in Phase 226.
- **Report colophon:** a "Generated by" logo on HTML, PDF, DOCX and the dashboard `/print` export,
  with the client cover logo unchanged.

Verified `passed` 44/44 at `5e64914b`, with one operator override (the WR-01 image wait now waits
for images to settle rather than decode). **BRAND-03 stays Pending:** only its raster scaffold
landed, and Phase 223 does the favicon.

**v5.26 Accessibility & Instrument Truth CLOSED and ARCHIVED 2026-10-02 — development complete,
untagged.** All 7 phases complete (215–221; 221 inserted to close the first audit's two gaps), 44
plans, **15 of 15 requirements satisfied**, FIX-05 qualified to what its instruments measure. The
first audit returned `gaps_found` (HARNESS-03 partial, INT-01 orphaned hand-off); Phase 221 closed
both and the re-audit at `main` `4415fbf2` returned `tech_debt`: integration 9/10 seams WIRED + 1
PARTIAL, 0 broken, flows 3/3, Nyquist 7/7. Archived to `.planning/milestones/v5.26-*`;
`.planning/REQUIREMENTS.md` removed on purpose. `v5.25.0` remains the latest tag.

**`BACK-A11Y-01` is no longer invisible.** The debt lost at the v5.0 archive is a measured,
shrink-only number: the RATCHET-01 badge-contrast baseline is `{}` in both themes; the axe harness
sweeps dark and light with per-theme baselines; the empty/loading variant legs are mutation-proven;
every unmeasured place is a source-derived row in `UNMEASURED-EXCLUSIONS.md` (UX-01..17); tables
are keyboard-scrollable. What the instruments still cannot see, or see failing, is owned by
HORIZON `999.118`, not by a phase that will close.

**The CI instruments tell the truth again.** `main` is green on Python CI (the MinIO images were a
permanent registry withdrawal, misdiagnosed twice as flaky; moto replaced them), and phase
verification refuses `passed` over red or unobserved branch CI (`scripts/branch_ci_state.py`,
`verify_phase_gates.check_ci_truth`). The 14-node vitest flake was closed by operator override:
not reproduced in 10 attempts, now self-diagnosing.

**What to carry forward.** The milestone's own failure mode recurred inside it: ten a11y todos were
handed to Phase 220, which never took them, so they named a closed phase as owner — the exact
archive-loss shape that lost `BACK-A11Y-01`. It was repaired by hand, then the re-audit found the
ledger claiming a gate that did not exist. That gate now exists
(`test_no_pending_todo_points_at_a_closed_owner`); its first run found **six** dangling pointers
where the audit predicted one or two, including P2b scan-depth dilution, which Phase 212 had handed
to a v5.25-close decision that never happened. It is now `999.120` (P1, operator-reserved).

<details>
<summary>Current State at the v5.25 close (2026-09-28) — superseded</summary>


**v5.25 Score Truth & Release Cut CLOSED and ARCHIVED 2026-09-28 — and it SHIPPED.** All 5 phases
complete (210–214), 40 plans, **15 of 15 requirements satisfied**, two of them (XSURF-04, UIFIX-02)
honestly narrowed at close rather than quietly accepted. Audit `tech_debt`: integration **6/6 seams
WIRED with 0 blockers**, Nyquist 5/5 compliant, staleness green across all 9 date-gated catalogs and
all 5 generator-drift gates, 9 warnings. Archived to `.planning/milestones/v5.25-*`;
`.planning/REQUIREMENTS.md` removed on purpose.

**`v5.25.0` is tagged and on PyPI — the first tagged release since `v5.21.0` (2026-09-10)**, carrying
four milestones of accumulated work (v5.22, v5.23, v5.24, v5.25). The tag was created and pushed **by
the operator**, not by an agent; run `36497076444` (`event=push`) published wheel + sdist and rendered
the composed release body from `CHANGELOG.md`.

**The score means one thing now.** One live scan (`scan_run_id 2026-09-28T13:16:55.319715+00:00`,
775 endpoints): report **18/100** == dashboard **18/100**, all six subscores equal, CRITICAL 6==6,
certificates 20==20. Worth keeping the provenance: Phase 210's own Success Criterion 5 was NOT met at
its close (17 vs 18) and was closed by **Phase 211's** work.

**What to carry forward.** Two findings this milestone produced could only come from a measurement,
not an argument. Phase 213's literal count was predicted at 50-across-8 and 95-across-9; a run-time
re-derivation on four independent instruments found **205 across 17** — the narrow detector's blind
spot was the size of the defect it reported. And the closing audit's mutation probes showed
XSURF-04's parity gate **passes** when Phase 211's fixes are reverted, so the two gates are
complementary and neither alone satisfies the requirement as written. A count, and a green gate, are
both hypotheses until an independent instrument agrees.

**Largest item deferred, as one unit by operator decision:** dashboard accessibility debt — **46 of
103 badge colour pairs below WCAG AA 4.5:1** in at least one theme; 1 fixed, 45 remain. It is a
**reopening of `BACK-A11Y-01`** (filed 2026-05-22, v5.0 Phase 87), lost at that milestone's archive
and rediscovered a third time by a red CI gate rather than by anyone reading the ledger. Recorded in
`HORIZON.md` and backlog `999.117` — the files that survive archiving — and deliberately not as a
ROADMAP Backlog row.

**v5.26 Accessibility & Instrument Truth opened 2026-09-28** — that deferral is this milestone, taken
whole per the operator's instruction, paired with the instrument and CI-gate defects that let it hide.
See the Current Milestone section below.

<details>
<summary>Previous: v5.24 UAT Coverage Drain — CLOSED and ARCHIVED 2026-09-27</summary>

**v5.24 UAT Coverage Drain CLOSED and ARCHIVED 2026-09-27.** All 8 phases complete (203–209 incl. the
mid-milestone insert 207.1), 53 plans, **17 of 18 requirements satisfied + COV-04 PARTIAL at 27 of 28**.
Audit `tech_debt`: integration **4/4 seams WIRED with 0 blockers**, Nyquist 8/8 compliant, staleness
green across all 9 date-gated catalogs. Merged to `origin/main` at `b262aa82`; archived to
`.planning/milestones/v5.24-*`; `.planning/REQUIREMENTS.md` removed on purpose. Open drainable GAPs
**47 → 41**. **v5.25 Score Truth & Release Cut opened 2026-09-27** — see the Current Milestone
section below.

**What this milestone was actually about: evidence integrity, not features.** Nearly every phase exists
because a coverage claim turned out to rest on something weaker than it looked — a worklist maintained
by hand and therefore drifting, guards that could pass vacuously, dispositions citing tests that did
not assert what was claimed, and two cases falling between requirements that each assumed the other
owned them. The recurring lesson, hit repeatedly and in both directions, is that **a count is a
hypothesis until re-derived with an instrument independent of the thing being counted.**

**The audit landed `tech_debt` deliberately, and the reasoning matters more than the label.** `passed`
would have been dishonest — the milestone ships two known product-defect FAILs in series 7 and its
largest coverage claim has no gate policing its own qualification text. `gaps_found` would have been
wrong more expensively: it routes to "insert a closure phase per gap", which would have manufactured a
phase to build a product feature COV-04 never asked for, to satisfy a checkbox, to close a milestone.
COV-04 asked for tests of *existing* behaviour; one of its 28 cases describes behaviour the product
does not have.

**Three items are carried forward above any new feature**, because they affect the merge signal rather
than the product: ~~`release.yml` hardcodes a static release body~~ — **CORRECTED 2026-09-27 at the
v5.25 boundary pass: this fix is already on `main`** (`release.yml:293` "Compose release notes from
CHANGELOG" + `:436 body_path: release-notes.md`; the static `body:` is gone and `:343` hard-fails when
the version's `## [x.y.z]` section is missing). `999.109`'s HORIZON ledger row, and this sentence,
both outlived the fix by two weeks — the blocker is discharged and what remains is an actual release
cut, not a workflow change. A **flaky node inside the required CI job**; and `UAT-206-05`, where 18 of
24 COV-04 conversions are QUALIFIED PASSes with no
mechanical guard on the qualification text. 35 items acknowledged as deferred at close — 33 todos + 1
open debug session + 1 known false positive, all counted from disk because the close gate caps its own
todo count at 5.

<details>
<summary>Superseded — Phase 208 close state as of 2026-09-22</summary>


**Phase 208 complete 2026-09-22 — 4 of 5 success criteria met as written.** COV-06 (Jira SSRF
guard proved to fire before construction), COV-08 (hygiene and identity-trust subscores asserted in
isolation), DOC-01 and DOC-02 all closed. **COV-07 is PARTIAL and deliberately left open**: the
six-row decomposition table is now asserted at render-output level in HTML, but the Playwright PDF
leg is an honest GAP costed and handed to Phase 207 — so ROADMAP criterion 2 is recorded NOT MET AS
WRITTEN rather than shrunk to fit what shipped. Open GAP count 51 -> 47. Phase 207 remains the only
unstarted phase in v5.24; Phase 209 is complete but still unmerged on its own branch.



</details>

**v5.24 UAT Coverage Drain — OPENED 2026-09-13.** Ops/integrity cycle, following four
capability-leaning milestones. Anchor: write the missing tests behind the honest UAT GAPs and make
the gap worklist derive itself. Live measurement at open: **70 GAP-annotated cases across 878**,
25 of them in series 164–202 that `docs/uat-coverage-gaps.md` (scoped to series 1–163, claiming 57)
has never absorbed. Opens with a catalog re-verification drain because
`tests/test_hardware_staleness.py` is RED on `main` at 91/90 days. Phase numbering continues at
**203**. See `## Current Milestone` below.

**v5.23 Deliverable Experience — development complete 2026-09-12, audit `gaps_found`, merged to
`main` 2026-09-13.** All 4 phases (199–202), 28 plans, 14/14 requirements, 4/4 Nyquist-compliant,
5/6 integration seams with **1 blocker accepted by the operator at close** (999.111 — drawer and
roadmap disagree on score-lift where endpoints lack a shared `scan_run_id`; missing rather than
wrong information, pinned by a characterization test). 999.112 filed P3. The milestone's best
process outcome was **research falsifying two LOCKED decisions before any plan ran**: `FindingItem.id`
turned out to be `CryptoEndpoint.id` with 2–4 findings sharing one, so the drawer's planned route
could never have identified a finding; and 41% of fingerprints proved multi-theme, so "the owning
theme" was never a data-model invariant. **Phase 199 (Wave A Correctness Drain) COMPLETE 2026-09-11** —
TRIAGE-10/TRIAGE-11 validated: fractional scores round-trip via Optional[float] transport
widening (merge/trends/scan + TS mirrors, null-honest SubscoreSlot gauges), combined
connectors+advanced overlay regression test green; verification passed 8/8, full suite
4845/0. **Phase 200 (Report Branding & Templates) COMPLETE 2026-09-11** — RPT-01..05
validated: report.branding config + HTML/PDF/DOCX/CLI rendering, sandboxed template_dir
override (SSTI gate GO, 13/13 payloads), named path guard + dashboard-exclusion sweep,
report profiles + CLI, 999.105 Tier 2 NO-GO spike; operator-approved live walkthrough;
full suite 4909/0.

**v5.22 SHIPPED (closed 2026-09-11) — Release & Parity Tail.** All 3 phases (196–198), 13 plans.
Audit `passed` 10/10 (REL-02/03, HOUSE-01, HUAT-01, PARITY-05..09, GATE-04); 5/5 integration
seams wired; Nyquist 3/3. **v5.21.0 published to PyPI 2026-09-10** — first release since 5.19.0,
carrying v5.20 + v5.21 content (release run 34520340774 green ×3 jobs, Sigstore verified,
human-pushed three-component tag). 999.104 fully closed: Tier 2 (37 connector detail fields,
Phase 197) + Tier 3 (19 scan-behavior fields, Phase 198); Tier 4 stays out (PARITY-T4).
Standing backlog-reconciliation gate green end-to-end — the full-suite expected failing-node
SET is now EMPTY (former local-only RED fixed by U+2011-escaping fake example IDs across 9
files). Close hand-written under pre-image + signature-diff; **no v5.22 git tag** (release.yml
fires on v[0-9]*). Archives: `.planning/milestones/v5.22-{ROADMAP,REQUIREMENTS,MILESTONE-AUDIT}.md`.
Next: `/gsd-new-milestone`.

**v5.21 SHIPPED (closed 2026-09-10) — Dashboard Parity & Exposure Capability.** All 5 phases (191–195), 42 plans (40 executed, 2 Tier B spike-gated skipped per MAP-01 DEFERRED → 999.107). Audit: 13/13 requirements satisfied, 6/6 cross-phase integration seams wired, 5/5 phases Nyquist-compliant, status `tech_debt` accepted by operator (2 deferred Phase-192 browser checks, 11 INFO-level review items, Tier B deferral). Close hand-written under the pre-image + signature-diff protocol; **no v5.21 git tag** (two-component tags fire release.yml — v5.20 precedent). Archives: `.planning/milestones/v5.21-{ROADMAP,REQUIREMENTS,MILESTONE-AUDIT}.md`. Next: `/gsd-new-milestone`.

**v5.21 ALL PHASES COMPLETE (2026-09-10) — Phase 195 (Quantum Exposure Map) closed; milestone lifecycle (audit → complete → cleanup) pending.** MAP-01/02/03 validated: the MAP-01 spike resolved reachability-source as DEFERRED (operator-confirmed; Tier B → 999.107), and Tier A shipped a zero-fabrication attack-path map — key-reuse + upstream_mitigated-only hardware-bridge edges, per-edge evidence tooltips, honest empty state, and a new-file score-firewall test. All 13 v5.21 requirements are now Complete.

**v5.21 in progress — Phase 194 (Advanced Scan Fields, Executive Verdict & Phantom-Cert Fix) complete 2026-09-09.** PARITY-04/VERDICT-01/DASH-09 validated: dashboard Advanced section exposes TLS ports / tls_enum_mode / SNI / timeouts / retry / data_classification through the same delta-overlay path (SSH ports dropped as non-parity → 999.106); Executive Verdict ships by default (cherry-picked f05e7dc7, flag-gate removed, consumes rating/rating_cap_reason, honest-absence card); phantom TLS-handshake rows filtered from cert inventory + /print PDF via one shared predicate with an honest empty state. The 999.104 CLI-vs-form parity audit (121 real fields) closed tiers 1-3. Only Phase 195 (Quantum Exposure Map) remains in v5.21.

**Phase 193 (Connector & Credential Parity) complete 2026-09-09.** PARITY-02/PARITY-03 validated: all 25 connectors toggleable from the dashboard behind a two-source availability probe (REGISTRY + per-scanner flags, 422 on unavailable), credentials ride an in-memory env-var path (never ScanJob/config.yaml/logs — sentinel-guard-tested), delta-only YAML overlay preserves _user_set_fields precedence. Verification passed 9/9; code review resolved (3 criticals fixed: dead SNMP env fallback, loader-discarded broker creds, never-matching default host slots). Phases 191-193 done; 194-195 remain.

**v5.20 shipped 2026-09-08** — v5.19.0 live on PyPI; scoring v2 (coverage-honest readiness score, single-producer severity bands); config + scanner correctness drained (no silent port no-ops, broker/Modbus end-to-end). 10/10 requirements, audit passed.

**v5.19 Drain & Tooling Integrity — development complete 2026-09-07.** Phases 182–186.1, 77 plans,
audit `passed` at 15/15 requirements, 10/10 phases Nyquist-compliant.
→ `.planning/milestones/v5.19-ROADMAP.md`

The milestone's spine was **tooling integrity**: the GSD toolchain that writes this project's own
planning files had been silently corrupting `.planning/STATE.md` — nine documented occurrences
across Phases 179–181. Phase 182 anchored the bold-field regex class; Phase 186.1 then scoped the
plain-field fallback at **21 sites across 4 files in 2 separate installs**, after a run-time source
scan found **29 bare-field sites where planning had predicted 6**. The closure rests on a live
six-run re-demonstration against the real `STATE.md`, restored byte-identical — deliberately not on
a green unit test, because a green function-level test promoted into a command-level claim is how
this exact work was falsified once before.

Alongside it: test-suite honesty gates made drift-proof (DRIFT-01/02 — glob-derived file sets and a
`(file, qualname)`-keyed skip registry), readiness-score correctness across coverage metric,
default scanning posture, timestamps, and a single-producer severity-band contract
(SCORE-01…SCORE-05), a stabilised a11y baseline environment (DRIFT-03), and a carried-defect drain
(TRIAGE-01/02).

**What v5.19 did NOT close, stated plainly:**
- A **second, semantic** toolchain defect class is open — verbs writing syntactically perfect but
  *wrong* values. `phase.complete` was reproduced marking a phase complete at 5/7 plans with an
  impossible `completed_plans: 142`. **It is unsafe to close a phase on this machine**; v5.19's own
  close was hand-written under a pre-image + signature-diff protocol. Three todos filed.
- TOOL-01/TOOL-05 are closed for the two installs **on this machine**, for the write paths the
  tests exercise. An npx version bump lands a fresh content-addressed `_npx/<hash>/` with no
  patches and **no signal**. CI provisions neither install, so those tests skip there — green CI is
  not evidence.
- Frontend/backend severity-band consistency remains open (`ScoreGauge.tsx` vs `severity_bands.py`,
  backlog 999.92). SCORE-05 is satisfied *as scoped* to the backend.

**Next milestone:** v5.21 Dashboard Parity & Exposure Capability — opened 2026-09-08. See
`## Current Milestone` below. Opened after a milestone-boundary pass that ran the doc-review
template (version drift PASS — 5.19.0 consistent everywhere, correct since v5.20 deliberately cut
no tag; coverage gaps PASS; Obsidian: 2 stale items found — `_QUIRK-Hub.md` callout and vault
Roadmap/Requirements — queued for re-sync once the v5.21 roadmap exists) and a PM review of
HORIZON's Open-Item Ledger. New backlog item **999.104** (CLI config ↔ dashboard parity) filed at
this boundary at the PM's direction.

<details>
<summary>Previous state — v5.18 Migration Execution (shipped 2026-09-03)</summary>


**Shipped:** `v5.18.0` on PyPI — first published release since 5.12.0, carrying v5.16
(Review Drain & Gate Integrity) and v5.17 (Defect Drain) content alongside v5.18's own.

**v5.18 Migration Execution** closed the loop: QUIRK now tracks remediation items to completion
across re-scans and shows movement against the roadmap, not only against the score. Closure is
machine-observed under a two-sided condition and never human-asserted; `resurfaced` is modelled
explicitly; burndown is per-deadline (EO 14412: key establishment 2030-12-31, digital signatures
2031-12-31, separately) rather than a single scalar; and closure state is surfaced as CycloneDX
VEX in the CBOM plus advisory-only burndown in the CLI/HTML/DOCX reports and on the dashboard.

**Standing constraint, now machine-enforced:** closure state is advisory-only and never feeds the
quantum-readiness score (ADVISORY-01), guarded across intelligence, report, CBOM, and dashboard
surfaces.

**Carried into the next milestone:** the a11y baseline environment mismatch (33 baselines generated
on macOS, enforced on Linux CI), sensor-origin findings excluded from closure, `DEFER-172-01`
skip-registry line drift, and TRIAGE-176-01/02.

**Phase 184.2 complete (2026-09-05) — the shipped config now states its scanning posture.**
`quirk/config_template.yaml` carries all 25 connector flags as live, disposition-tagged YAML
(7 ship `true`, was 0 live `true` with 11 flags absent entirely), and `ports_tls` is the 17-port
`CONSULTING_TLS_PORTS` list rather than a 3-port default containing the `4443` typo. Silence was
the defect: shipping a connector "off" is a legitimate decision, shipping it *unstated* is not.
Template/working-config drift is closed by declaration rather than regeneration — `config.yaml`
and `lab-registry.yaml` carry in-file chaos-lab-only markers with enumerated exception lists, and
a gate reads those markers. Every obligation in that gate is derived at run time from
`dataclasses.fields()` and `git ls-files`, with no hardcoded path or field list; the derivation
immediately found a fourth config file the planning docs had not anticipated. Requirement
SCORE-02 closed. The widened port default was confirmed against the live chaos lab as a strict
coverage gain (15 ports gained including a CRITICAL expired certificate; one port lost with
nothing listening on it), not assumed neutral from source.

**Phase 184.3 complete (2026-09-05) — timestamps now denote the same instant end to end.**
The API stamps an explicit `+00:00` at the serialization boundary and nowhere else
(`quirk/dashboard/api/_timestamp_utils.py`: `stamp_utc_iso()` plus the `UTCDateTime` annotated
Pydantic type on 10 response fields, with 8 hand-rolled `.isoformat()` route sites routed through
the same helper). The database keeps storing naive UTC by deliberate decision (D-01) — migrating
~80 call sites to aware storage would turn every naive-vs-aware bound comparison in `routes/scan.py`
into a `TypeError`, so the fix lives at the boundary, on the serialization direction only. The
frontend renders through one display-policy module (`src/dashboard/src/lib/datetime.ts`), the sole
permitted `new Date(`-with-an-argument call site, with a visible zone label; `/print` and the four
Python report renderers instead emit labeled fixed UTC (D-13), and reports now carry a
`Scan Completed` instant distinct from `Generated` — a distinction that did not previously exist,
and whose absence had a cover row *labeled* "Scan Date" silently rendering report-build time.
`datetime.utcnow()` is gone from `quirk/`. Requirement SCORE-03 closed.

**What made it stick:** two run-time source-scan gates that re-derive their occurrence set from
source on every run rather than consulting a maintained list — `tests/test_timestamp_serialization_gate.py`
(18 tests) and `src/dashboard/src/components/__tests__/new-date-argument-guard.test.ts` (15 tests).
The backend gate justified itself on first execution by finding an undispositioned identity
`.isoformat()` at `scan.py:1319` that the *previous plan's* hand-derived enumeration had missed with
the file open. That is the CLAUDE.md TOOL-04 failure class recurring inside a single phase, and it
is the strongest available argument for derivation over enumeration. Caveat recorded honestly in the
gate's own preamble: the vitest gate is not CI-enforced, because the `Linux Full Suite` job installs
no Node for `src/dashboard/` — CI substitute-checks it by file existence, not execution.

**One human-verify leg deferred, not passed.** The live certificate calendar-day-shift check is
vacuous against available data: every certificate in the local DB expires at 15:17 UTC, and a
calendar-day shift can only manifest for instants inside the local-offset window around midnight.
It would report success whether the code were correct or broken. Dispositioned `DEFERRED` citing
`src/dashboard/src/lib/__tests__/datetime.test.ts:39`, which pins the real boundary under
`America/New_York`. A check that cannot fail is not evidence.

**Surfaced by that human gate, deliberately not fixed here:** the dashboard certificate view renders
**failed TLS handshakes as phantom certificate rows** — `routes/scan.py:1656-1669` filters on
`protocol == "TLS"` alone with no `cert_subject`/`scan_error` gate, so timed-out and reset handshakes
appear with em-dashes in every column and suppress the honest "no certificates discovered" empty
state. 44 of 237 TLS rows DB-wide (18.6%), and the same unfiltered array feeds `print.tsx` — so the
phantoms reach a client deliverable. It dates to Phase 5, not to this phase (verified: all 35
`184.3-*` commits touch zero files under `quirk/scanner/`, and the filter is byte-unchanged). It
stayed hidden because `_cert_expiry_key` sorts NULL expiries to `datetime.max`, pushing phantoms
below the fold whenever real certificates coexisted — invisible under exactly the conditions the
project normally tests. Tracked at
`.planning/todos/pending/dashboard-cert-view-phantom-tls-rows.md`.

**Surfaced by that lab run, deliberately not fixed here:** a scan scoring >=55 with even one
CRITICAL finding produces **no report artefacts at all** — `_rating()` has no CRITICAL floor
while the reporting congruence guard requires zero CRITICAL for EXCELLENT/GOOD/MODERATE. It is a
re-discovery of BACK-89 (filed 2026-05-21, invisible for ~3.5 months, and escalated from P2 to a
hard blocker in the interim by Phase 98's guard). Tracked at
`.planning/todos/pending/rating-band-critical-floor-halts-reports.md`, scheduled as its own phase.

**Also carried forward:** 57 of 92 `BACK-*` items are referenced by no requirements file and only
3 appear in `HORIZON.md`, so "closed" and "never tracked" are currently indistinguishable in that
ledger. A reconciliation phase plus a run-time derived gate is queued at
`.planning/todos/pending/backlog-reconciliation-and-derived-gate.md`.

</details>

</details>

</details>

</details>

</details>

## Current Milestone: v5.36 Lab Truth (opened 2026-12-30, Phases 281–285)

**Goal:** every chaos-lab profile comes up clean on a fresh checkout and produces what its oracle promises, measured
live, so lab evidence can back the scanner's claims. Cut 5.36.0 only if a file that ships in the wheel changes;
re-verify `hw_cve` (stale after 2027-01-28) either way.

**Target features:**
- **Lab bring-up (281):** `./lab.sh all` and plain `./lab.sh up` come up healthy and as documented on a fresh checkout
  on macOS and Linux; tests and UAT steps drive the lab the way `lab.sh` expects.
- **Fixtures and oracles (282):** each profile serves what its `expected_results_*.md` oracle claims (Kafka TLS,
  tls-modern ciphers, step-ca, Redis ciphers, fuzz-target, segnet), fixtures sit where the scanner looks, and oracle,
  README and compose text agree with the code.
- **Multihost and distributed (283):** the multihost oracle is re-measured live over all targets; the distributed e2e
  script and the auto-merge acceptance tests run on UUID sensor ids and per-sensor tokens.
- **CI and lab hygiene (284):** the `999.119` remainder, chaos idempotency traces and flakes, semgrep pin drift, and one
  private P2 credential-scope fix (detail only in the private ledger).
- **Close (285):** conditional 5.36.0, `hw_cve` re-verified, ledger rows closed with evidence on main.

**Out of this milestone (ledger-owned):** Launch Truth (fix-first list, Azure AD lab run, mixed-server truth lab,
go/no-go), Dashboard Parity, the `999.134` sensor cluster, `999.123`'s full scope, the cloud-init VM boot.

## Previous Milestone: v5.35 Detection Truth — SHIPPED 2026-12-30 (tags `v5.35.0`, `v5.35.1`; opened 2026-12-27, Phases 276–280.1)

**Outcome:** all 30 requirements satisfied; shipped as 5.35.0 (PR #145) and 5.35.1 (PR #146, security fix,
GHSA-5xmm-wwjq-x86g). Audit `tech_debt`, no blockers, 7/7 seams wired. Archive: `.planning/milestones/v5.35-ROADMAP.md`.

**Goal:** when a scan reaches a weakness, the finding appears, is named correctly and is scored once; when a check
could not run, the tool says so and never reads "Clean". 5.35.0 ships before `hw_cve` goes stale after 2027-01-26.

**Target features:**
- **Identity scanners (276):** AD CS assesses every CA it reads and reports lost checks as lost; DNSSEC reads DS
  records from the parent and does not depend on nameserver order; Kerberos finds the real realm and tells a silent
  KDC from bad input; the DNSSEC lab zones load.
- **Broker, certificate key and API targets (277):** broker-only hosts are not skipped silently; Redis and RSA-PSS
  are identified correctly without losing findings; the REST fuzzer keeps the API's base path.
- **OpenAPI findings and scoring 4.3 (278):** plaintext servers and unauthenticated operations are findings on every
  surface; OpenAPI and REST fuzz facts are charged once; a failed score reads "not computed".
- **Identity cards, Findings filters and QRAMM (279):** no "Clean" over a finding or a failed check; every protocol
  with findings can be filtered to; QRAMM state is labelled per practice area.
- **Release 5.35.0 (280):** `hw_cve` re-verified before 2027-01-26; umbrella ledger rows recounted; 5.35.0 published.

**Out of this milestone (ledger-owned):** the rest of Lab Truth (suggested for v5.36), Dashboard Parity, the
`999.134` sensor cluster, `999.118` colour decisions, `999.123`'s full scope and the cloud-init VM boot.

## Previous Milestone: v5.34 Operator Surfaces Truth — SHIPPED 2026-12-27 (tags `v5.34.0`, `v5.34.1`; opened 2026-12-24, Phases 268–275)

**Outcome:** all 46 requirements satisfied; shipped as 5.34.0 (PR #141) and 5.34.1 (PR #142). The audit found two operator
surfaces still stating something untrue (Storyline theme, Compare Endpoints); Phase 275 fixed both before the archive.
Archive: `.planning/milestones/v5.34-ROADMAP.md`.

**Goal:** every surface an operator acts on (Export PDF, Compare, the dashboard pages and panels, notifications,
tickets, the findings list) states what actually happened, and every REST fuzzer result reaches the findings it
is documented to produce. 5.34.0 ships before `hw_cve` goes stale on 2027-01-22.

**Target features:**
- **Export and compare truth (268):** Export PDF prints the scan on screen and fails fast with "scan not found"
  for a deleted scan; Compare marks Incomplete scans and withholds their numbers, tolerates an empty body and
  tells multi-key findings apart; the /print coverage headline counts only phases that should have run, in plain
  words; the exposure-map tab shows why it could not be computed.
- **Dashboard text and state truth (269, `999.137`):** the executive verdict, New Scan panels, blank-credential
  warnings, connector overlay validation, sidebar scan-date badge, QRAMM states, A1 storyline copy, sidebar at
  877px, scanner-status overflow and Roadmap light contrast all match the behaviour behind them.
- **Notifications and ticketing truth (270, `999.135`):** internal notify endpoints via a YAML/server-policy
  `allow_internal` (cloud metadata always refused); `quirk ticket create` and `export --siem` exit codes tell
  the truth; parse failures and skipped Slack deliveries are visible; drift notifications pair scan runs, not
  sensor pushes; ticket fingerprints keep multi-key findings apart; the OT/ICS strip reason reaches stderr.
- **REST fuzz findings (271):** every REST_FUZZ row at MEDIUM or above (`http_creds`, `hsts_missing`,
  `cipher_weak`, `tls_downgrade_accepted`, `alg_confusion`) is a finding on the CLI, dashboard and report
  surfaces, with `SCORING_VERSION` 4.2 and a measured before/after.
- **Finding identity and closure truth (272):** each derived finding carries a stable per-finding key used by
  the storyline; email, broker and code-signing findings on `/api/scan/latest` carry provenance; fleet sensors no
  longer block closure between two CLI scans.
- **Generated CLI reference (273, `999.123` minimal):** `docs/cli-reference.md` generated from the argparse
  surface with a byte-match freshness gate, replacing the hand-written flag tables.
- **Release 5.34.0 (274):** `hw_cve` re-verified before 2027-01-22; the port-443 CI row closed on several green
  `main` runs; the CBOM-guidance watch re-checked; 5.34.0 published.

**Out of this milestone (ledger-owned):** Scope C Lab Truth (`999.119`, 261012, 261023, 261105, 261109, 261110,
261111, auto-merge xfails), Docker-bound; `999.118` colour decisions; `999.134` sensor cluster and
`261208-sensor-phase-record-push-and-merged-coverage-chips`; the cloud-init VM boot; `999.123`'s full scope
(config reference, finding-title catalogue, the UAT-224-10 re-audit).

## Previous Milestone: v5.33 Evidence Truth — SHIPPED 2026-12-23 (tag `v5.33.0`; opened 2026-12-21, Phases 262–267)

**Outcome:** all 29 requirements satisfied; shipped as 5.33.0 (2026-12-23, tag `8363df6b` on `3a7d710e`, PR #135).
Audit `tech_debt`, no blockers; the operator accepted the debt. The audit closed one stale ledger row
(`261222-cbom-tls-component-for-starttls-not-offered`, fixed by 5b0624da) and opened one P2
(`261223-fuzz-http-creds-row-has-no-rendered-finding-title`). Archive: `.planning/milestones/v5.33-ROADMAP.md`.

**Goal:** every report, CBOM and score covers only the evidence that belongs to it (this scan's hardware, this
session's calibration, the protocol actually observed), and every scanner turns what it saw into an assessed
result, not a scan error or a false finding. 5.33.0 ships before `hw_cve` goes stale on 2027-01-09.

**Target features:**
- **Hardware scan scoping (262, operator-locked first phase):** hardware rows carry the scan they were found in.
  The CLI report, /print, Export PDF and the per-scan CBOM list only that scan's devices
  (`261209-scan-report-lists-hardware-from-other-scans`, a cross-engagement disclosure). The merged sensor CBOM
  carries firmware CVE ids (W-3, `261221-merged-cbom-drops-hardware-cve-ids`). The IOS-XE catalog gap is
  re-verified against NVD (`261209-hw-cve-catalog-has-no-ios-xe-entries`).
- **CBOM and compliance assertion truth (263):** the CBOM FIPS 140-3 status comes from an approved-algorithm
  table, not the post-quantum level. HTTP and UNKNOWN rows emit no `protocol:tls` component. Historical CMVP
  certificates are labelled and do not count as coverage, re-verified by hand and never by `cmvp refresh`.
- **Sensor history truth (264):** each past sensor session is scored with the merge calibration in force when
  it was scanned (`261208-a05-…`, the operator's 2026-12-21 decision). The History list survives one bad
  session. Air-gap pushes merge in scan order. The storyline lift works for sensor rows (`999.111`). One
  privately tracked hardening item from the Phase 260 review is also scheduled here; any server option it adds
  gets dashboard Settings parity.
- **Mail and broker detection truth (265, `999.131`, `999.136`):** a mail host without STARTTLS is an assessed
  finding, not a scan error. Unreachable mail ports are not scored as plaintext. Mail-only hosts are not
  silently skipped. Resumed scans keep every email and broker label. Plaintext Redis is not reported as a blocked
  TLS handshake. The Motion tab drops refused port-25 probes.
- **API and identity detection truth (266, `999.136`):** the REST fuzzer sends the operator's credential. The
  http_creds finding no longer claims an untested HIGH. A URL OpenAPI spec is fuzzed. Fuzz budgets are bounded
  both ways. The merged and notify findings use the configured TLS-designated ports. Kerberos gets its realm
  from the KDC, not an IP literal, with a time-bounded LDAP leg and hardened input parsing.
- **Release 5.33.0 (267):** `hw_cve` re-verified against its sources before 2027-01-09, and the CBOM-guidance
  watch re-checked. The Phase 258 HUMAN-UAT items 1-7 are run, automated where a script can judge them and
  operator-led for legibility and VoiceOver. 5.33.0 is published.

**Out of this milestone (ledger-owned):** Scope B Operator Surfaces (dashboard state-truth S items, `999.135`
notifications and ticketing, the OT/ICS log line, `999.123` generated references), the v5.34 candidate; Scope C
Lab Truth (`999.119`, 261012, 261023, 261105, 261109, 261110, 261111), Docker-bound; `999.118` colour
decisions; `261208-sensor-phase-record-push-and-merged-coverage-chips` (L, wire bump); the cloud-init VM boot.

## Previous Milestone: v5.32 Report Truth — SHIPPED 2026-12-06 → 2026-12-21 (tag `v5.32.0`; opened 2026-12-06, Phases 255–261)

**Outcome:** all 51 requirements satisfied; shipped as 5.32.0 (2026-12-21, tag `e11fdb7f` on `8f2f3234`, PR #132).
Audit `tech_debt`, no blockers; the operator accepted the five integration warnings as ledger rows (W-3 P2, the
rest P3) and moved the 258 HUMAN-UAT items to v5.33. GHSA-928c-2vcm-f4wf published for `261209-lp-02`. Archive:
`.planning/milestones/v5.32-ROADMAP.md`.

**Goal:** every finding, severity, CBOM component and score in a client deliverable is true, and the CLI
report and the dashboard say the same thing; firmware CVE correlation reaches SNMP/SSH/HTTP-identified
devices, the gates that guard the API check what they claim, and 5.32.0 ships before `hw_cve` goes stale
on 2027-01-05.

**Target features:**
- **Classification and CBOM correctness (255, three of the four P1 rows, `999.132`):** DNSSEC ECDSA
  algorithms 13/14 stop reading quantum-safe in the CBOM, a P-256 SAML certificate stops raising a false
  CRITICAL, an ML-DSA certificate gets credit instead of a scan error; the SSH advisory, legacy-TLS tiers, the
  DES narrative and CMVP 4885 are fixed, and phantom CBOM components go. The doc review's gaps ride here:
  README "What's New" (stops at v5.29), the "Planning Window" column in `report-interpretation.md`, and the
  vault hub (140 phase notes unlinked).
- **Report and dashboard agreement (256, `999.132`):** Kerberos, DNSSEC, S/MIME and AD CS weaknesses lower
  the score today but never appear in the CLI report; they become findings, the remaining surface
  divergences are fixed or settled by decision, and the divergence gate keys on titles.
- **Score inputs (257, `999.131`, `999.139`):** liveness/closed-port/advisory rows, ML-DSA bearer tokens,
  the legacy-TLS proxy, the burndown key-establishment bucket, the PQC probe row and QRAMM stale detection.
- **One calibration profile (258, `BACK-60`):** one scan, one score on the headline, Trends, Compare,
  merge, notifications and merged sensors; key reuse per scan; burndown and closure refusal in the CLI
  report; `quirk.validate` accepts the roadmap dict; one consolidated score re-measurement (SCORE-23).
- **Firmware CVE reach (259, `261206-hw-cve-version-ranges-unreachable-for-snmp-ssh-http-devices` P2):**
  version extraction from `sysDescr` and banners with a train-aware comparator, multi-branch boundaries,
  the SNMP sweep's PQC lookup, and the Hardware PQC Advisory in the dashboard Export PDF (audit W-3).
- **Security and gate integrity (260, the fourth P1):** the API-auth route gates inspect 0 routes under the
  FastAPI CI resolves; sensor enroll swallows a duplicate key; `999.124`; `safe_str` misses AWS key ids; the
  UAT citation child run deselects slow nodes; the `999.136` members are screened so v5.33 can start.
- **Release 5.32.0 (261):** all six catalogs with a cadence of 90 days or less re-verified, the CBOM guidance
  watch re-checked (due 2027-03-19), stale UAT results and the towncrier doc step fixed, 5.32.0 published by
  2026-12-31 with the carried HUMAN-UAT listed.

**Key context:**
- **212 §8 applies.** Phases 255–258 change score inputs, so they run in sequence, each records its score
  movement, and 258 closes with one re-measurement and a `SCORING_VERSION` decision. The release phase
  changes no score code.
- **Catalog clock.** `hw_cve` (30-day cadence, last verified 2026-12-06) turns CI red on 2027-01-05 and
  QRAMM on 2027-01-27. If the release slips past about 2026-12-28, re-verify `hw_cve` and QRAMM in a
  standalone `chore:` commit before 2027-01-05. Never bump a date without re-verifying.
- **Deferred, stated rather than absorbed:** Scope B "Detection Truth" (mail/broker, identity, API/fuzzer
  detection, ops logging; v5.33) and Scope C "Lab & Operator Surfaces" (chaos-lab bring-up, dashboard state,
  Export PDF truth, notifications/sensors, accessibility; v5.34). Out of scope: a social announcement.
  Decided at kickoff (operator, 2026-12-06): `A0527:PUBREPO-PLANNING-EXCL` closed by keeping the curated
  `.planning/` set public (`.planning/decisions/A0527-planning-dir-public-curated-set.md`); the coverage-credit
  step gets a neutral entry value in Phase 257 (SCORE-24).
- **Human items:** HUMAN-UAT UAT-251-17, UAT-251-18 and 252 Part 3 (authNoPriv badge) stay carried and are
  listed in the 5.32.0 release notes; the cloud-init VM boot (`261201`) stays open for the operator.

## Previous Milestone: v5.31 Settings Truth — SHIPPED 2026-12-04 → 2026-12-06 (tags `v5.30.1`, `v5.31.0`; opened 2026-12-04, Phases 248–254)

**Outcome:** all 32 requirements satisfied; shipped as 5.30.1 (2026-12-04, Phase 248) and 5.31.0 (2026-12-06,
Phases 249–254). Audit `tech_debt`, no blockers; the operator accepted W-1..W-3 as P3 ledger rows, W-4 was fixed
on the close branch, and the hw_cve version-range reach gap (P2) is carried. Archive:
`.planning/milestones/v5.31-ROADMAP.md`.

**Goal:** every setting an operator is told to set is read, honoured and settable from the dashboard (or
carries a recorded server-policy reason), every hardware and SNMP opt-out is respected, and Phase 247 plus
the N1 sensor fix ship early as 5.30.1.

**Target features:**
- **Release 5.30.1 (248):** sensor push carries `scan_error` and the other error fields, so the console
  stops counting error-only rows as clean (N1); Phase 247 ships with real CHANGELOG notes; ledger matches `main`.
- **Dead-setting truth (249, `999.136`):** inert DNSSEC/SAML/Kerberos timeouts, `scan.retry` and
  `remediation_aliases` wired or retired, profiles keep explicit values, duplicate YAML keys reported,
  CIDR `exclude_ips`, lifecycle notifications and custom port scopes follow the scan's config.
- **Dashboard settings parity (250, `261105` P1, `999.121`):** measured 149 documented keys, 101
  dashboard-settable (about 9 inert), 41 YAML-only with no stated reason. Per-scan keys on New Scan, an
  admin settings page for server-wide keys, no no-op controls, full Clone, and a run-time parity gate.
- **Per-scan reports and GUI-first defaults (251, `999.121`):** any scan's reports downloadable,
  including dashboard-started scans; bare `quirk` and the 12 CLI-only subcommands triaged.
- **SNMP and fingerprint truth (252, `999.130`):** fingerprinting honours `enable_snmp` (today it probes
  SNMP v2c "public" even when the operator opted out) and the configured community; the bulk sweep stores
  only real answers, keeps fingerprinted-device results, tiers devices and records its phase.
- **Hardware surfaces and catalog identity (253, `999.130`):** truthful hardware labels in reports, CBOM
  and dashboard; CNSA 2030/2033 not shown as verified; `HARDWARE_MATRIX` document ids (demoted P1 → P2:
  no runtime effect today).
- **Release 5.31.0 (254):** lab docs match the lab (`999.128`'s five members), catalogs re-verified
  (`hw_cve` stale 2027-01-02), CISA/NIST CBOM minimum-elements guidance checked, 5.31.0 published.

**Deferred to v5.32, stated rather than absorbed:** the detection-quality `999.136` members (two of them
security-sensitive) and the P2 clusters `999.131`–`999.135`, `999.137`–`999.139`.

**Human items inside the milestone:** CISA/NIST CBOM minimum-elements guidance due about 2026-12-19;
`hw_cve` re-verification before 2027-01-02; the cloud-init VM boot UAT (`261201`) stays open for the operator.

## Previous Milestone: v5.30 Operator Path Truth — SHIPPED 2026-12-03 (tag `v5.30.0`; opened 2026-11-30, Phases 241–247)

**Outcome:** all 34 requirements satisfied (29 + 5 from Phase 247); shipped as 5.30.0 (2026-12-03). Phase 247,
added from the first audit, fixed W1–W5 and is on main (`83d63422`), unreleased. Audit `tech_debt` (N1 sensor
push, P2, carried). Archive: `.planning/milestones/v5.30-ROADMAP.md`.

**Goal:** what the docs, hints, installers and connectors tell an operator to do actually works, the
v5.29 audit carry-forward is closed, and 5.30.0 ships with its dependency and lab-key hygiene done.

**Target features:**
- **Connector truth (241, `999.126`):** Azure Key Vault keys become endpoints (P1), Azure Blob encryption
  in the CBOM, Kubernetes bad-entry isolation, the MySQL client crash, a PostgreSQL database name.
- **Source and container scanning truth (242, `999.127`):** a bundled Semgrep crypto ruleset (the
  registry `p/cryptography` ruleset 404s, P1), honest refusal of URL source targets, true install hints
  and missing-extra advisories.
- **Operator guidance truth (243, `999.128`):** no hint names a nonexistent header, command or block,
  none recommends `cmvp refresh` (P1); the compliance title-join gate runs strict (10 orphans today).
- **Packaging, install and release tooling (244, `999.129`):** `db migrate`, the fresh-clone hook, the
  Windows installer's sensor id and scan config (P1), cloud-init in a venv, release tooling that cannot
  pass falsely.
- **v5.29 audit carry-forward (245):** W1 (Trends counts every weak key), W2 (confidence counts probe
  failures only), the chaos-lab throttle/mirror classifier.
- **Security, dependencies and release (246):** lab private keys untracked (`A0527`, P1), Dependabot
  triage (P1; 68 open, 17 on the shipped bundle), sslyze 6.x and 7.x with no silent fallback, catalogs
  green (`hw_cve` by 2026-12-19), 5.30.0 published.

**Deferred to v5.31, stated rather than absorbed:** dashboard parity for every operator YAML setting
(`261105`, P1) with the `999.121` GUI-first gaps, and hardware-matrix document ids (P1, needs a discuss
pass).

**Human dates inside the milestone:** `hw_cve` goes stale 2026-12-19 (gate red 2026-12-20); the CISA/NIST
CBOM minimum-elements watch item is due about 2026-12-19. Re-verify against `source_url`; never bump
without checking.

## Previous Milestone: v5.29 Surface Agreement — SHIPPED 2026-11-19 → 2026-11-30 (tags `v5.29.0`–`v5.29.3`; opened 2026-11-15, Phases 236–240)

**Goal:** for any scan, every surface (dashboard, report, history/trends/compare, CBOM, notify) shows
the same findings, counts and score, and connector targets cannot get past the trust gate.

**Target features:**
- **Score divergence closure (236):** the four score-affecting dashboard/report divergences owned by
  `999.132`, the severity-gate and Slack drift blindness (`261015-xsurf-…-gate-blind`, P1), and the
  headline-score divergence (`261108-headline-score-divergence`).
- **History and count truth (237):** Scan History, Trends and Compare count every finding
  (`261110-scan-history-trends-compare-count-endpoint-severities`, P1); the Executive Skipped badge
  (F1, P1); Export PDF skip reasons (F2); a running scan is not published as the latest; Trends shows
  a full connector outage.
- **Identity and certificate findings (238):** weak JWKS algorithms become findings that score
  (`261110-jwks-weak-alg-no-finding-no-score`, P1) and appear on the Identity page; a SAML URL that
  answers with something other than metadata is not `ran` (P1); mTLS-required endpoints are detected
  under TLS 1.3 (`[REG]`); SHA-1-signed certificates produce a finding.
- **Connector target trust-gate hardening (239):** the two P1 security items owned by `999.136`.
- **Regressions and release 5.29.0 (240):** scan confidence reflects a high scan-error rate
  (`[REG]`), then the 5.29.0 release and its UAT walkthrough.

**Deferred to v5.30, stated rather than absorbed:** the connector, packaging and docs clusters
(`999.126`–`999.129`), the chaos-lab fixtures cluster (`261111`), Azure Key Vault endpoints,
`install.ps1` sensor config, the Semgrep ruleset, and `A0527:PUBREPO-LAB-KEYS` (deferral recorded in
the ledger, re-rated P1).

**Human dates inside the milestone:** `hw_cve` staleness trips 2026-11-29; `pqc_deadlines` and
`snmp_meta` trip 2026-12-02. Re-verify each against its `source_url`; never bump without checking.
CMVP was re-verified 2026-11-15 (PR #81).

**Outcome:** all 25 requirements satisfied; shipped as 5.29.0 (2026-11-19), 5.29.1 (2026-11-20), 5.29.2
(2026-11-29) and 5.29.3 (2026-11-30). Audit `tech_debt` after 5.29.3 closed B1 (W1, W2 carried as P2 ledger rows).
Archive: `.planning/milestones/v5.29-ROADMAP.md`.

## Previous Milestone: v5.28.2 Connector Coverage Truth — SHIPPED 2026-11-08 (tag `v5.28.2`; opened 2026-11-06, Phases 235.3–235.4)

**Goal:** a scan never records a connector as `ran` when it could not look at anything. The 5.28.1
announcement was NO-GO on 2026-11-05 because dashboard scans recorded JWT, SAML and S3 as `ran` with
zero rows when the server policy refused every internal URL or no AWS credentials were available,
so the score came out higher than the estate deserved. Then ship `v5.28.2` by 2026-11-23 and
re-check the announcement against it.

**Target features:** a connector phase reads `ran` only if a target answered (COVTRUTH-01); new
skip reasons `internal-target-refused` and `auth-failed`, with skips counting as scan errors
(COVTRUTH-02); a run-time, source-enumerated backstop (COVTRUTH-03); the reason on every surface
(COVTRUTH-04); a New Scan internal-target warning (COVTRUTH-05); an operators-guide "before a
client scan" checklist (COVTRUTH-06); release, smoke and a full chaos-lab GUI walkthrough as the GO
evidence (REL-11/12, LAUNCH-10/11).

**Outcome:** all 10 requirements satisfied; shipped 2026-11-08; announcement GO. Audit `tech_debt`
(F1, F2 filed). Archive: `.planning/milestones/v5.28.2-ROADMAP.md`.

## Previous Milestone: v5.28.1 Install & Source-Scan Truth — SHIPPED 2026-11-05 (tag `v5.28.1`; opened 2026-11-03, Phases 235.1–235.2)

**Goal:** Ship a 5.28.1 patch that fixes the two Critical findings in the published 5.28.0 package
and the release-evidence and doctor defects from the same post-GO review. Then re-check the
announcement against 5.28.1, so the social launch is posted on a release whose known-issues list
contains no false-clean result.

**Target features:**
- **CR-01 (`999.129`):** drop the `requires-python <3.15` cap, so an unpinned install on 3.15 stops
  backtracking to 5.27.0. Enforce 3.10–3.14 in `quirk doctor`, and guard the 3.10 `tomllib` import.
- **CR-02 (`999.127`):** a missing `semgrep` (and `syft`) reads as skipped / Not assessed, never as a
  clean scan. `doctor` warns when the tool is configured but missing, and the source scanner keeps
  partial results.
- **Doctor DB check:** an unusable DB path fails instead of reading OK.
- **Release-evidence gates:** the smoke harness, audit and attribution scripts, and the
  Semgrep-claim and CHANGELOG-parity tests can no longer pass falsely.
- **Dependabot:** the four critical alerts are closed. Three are dev-only `vitest`/`tinypool`, and
  one is `grpc` in a chaos-lab fixture.
- **Release:** CHANGELOG `[5.28.1]` plus corrected `[5.28.0]` wording, tag and publish `v5.28.1` by
  **2026-11-23** (CMVP goes red on 2026-11-24), a clean PyPI smoke on every leg, the README hero
  recaptured, and the announcement re-checked with an operator go/no-go.

**Operator scoping decisions (2026-11-03 kickoff):**
- The core scope and all four optional post-GO extras were accepted.
- Dependabot is limited to the criticals.
- Research was skipped, because every item is a reproduced or code-read defect.
- Phases are numbered 235.1 and 235.2 so Phase 236 stays the v5.29 score-divergence candidate.
- Precedent: v4.10.1.

## Previous Milestone: v5.28 Score & Finding Truth — SHIPPED 2026-10-30 (tag `v5.28.0`; opened 2026-10-15, Phases 227–235)

**Goal:** Every number and finding QU.I.R.K. shows a client is correct and agrees across surfaces.
The readiness score stops rewarding scan depth, findings that should fire do fire, and QRAMM's
scoring surfaces work.

**Target features:**
- **P2b scan-depth dilution (`999.120`, the anchor):** build a third measurement instrument first,
  then choose the fix by measurement, re-measure the five-rung calibration ladder, and turn the
  `xfail(strict=True)` P2b property test into a pass.
- **Cross-surface score parity:** near-expiry certificate severity, dashboard-only findings,
  consequence ceilings in trend and merge scores, and closed mail ports counted as plaintext.
- **Finding and state correctness:** closure states, drift notifications that compare two real scan
  runs, and `sensor merge` keeping each sensor's latest push.
- **Findings that never fire:** the code-signing TLS-EKU path, Kerberos etype enumeration against
  pre-auth KDCs, and `999.125` (JWKS credentials, `--auth-basic` encoding, `alg: none`).
- **QRAMM fixes:** the compliance map refetches after Calculate Score, the scorecard gets a "Not
  assessed" state, `quirk qramm` / `doctor` / `cve --help` work properly, and whether self-assessed
  dimensions appear in the compliance map (Cause A) is decided in the phase discuss.
- **Post-launch visible fixes:** serve the bundled `/fonts` (W15), unquoted install hints (`261015`),
  the old-blue report wordmark (`261003`), and README links on PyPI (`261014`).
- **Todo ownership:** every remaining `doc224` todo gets an owner so the todo -> owner gate polices it.

**Operator scoping decisions (2026-10-15 kickoff):** the PM review recommended "Score & Finding Truth"
(P2b anchor + the high-priority scoring/finding `doc224` defects + `999.125` + post-launch fixes +
todo ownership), and the operator accepted it and added the QRAMM fixes. QRAMM Cause A is deferred to
the phase discuss. Research was skipped because every item is a source-confirmed defect. Four
high-priority `doc224` todos stay out of scope and get owners rather than fixes (Azure Key Vault keys,
the Semgrep `p/cryptography` 404, the CMVP-refresh error hints, the Windows `install.ps1` sensor
identity). `999.124` and `999.121` stay on the backlog. This milestone has no release phase: P2b
rescales every ladder rung and must not share a phase with a tag (212 §8).

*Superseded 2026-10-16:* the operator added Phase 235 (Release & Launch Gate), run strictly after
Phase 234 so the ladder was re-measured before the tag. That kept 212 §8 intact, and the milestone
shipped as `v5.28.0`.

## Previous Milestone: v5.27 Launch Readiness — SHIPPED 2026-10-15 (tag `v5.27.0`; opened 2026-10-02, Phases 222–226)

**Goal:** Make QU.I.R.K. ready to be shown publicly: its own identity on every product surface, every
user-facing doc claim verified against the code, and a tagged release that contains all of it. The
operator posts QUIRK on social media only after this milestone closes (launch gate, HORIZON
rationale log 2026-09-30).

**Target features:**
- **Brand adoption** — land PR #46 (brand identity v1, `docs/brand/`) refreshed against `main` with
  CI green; dashboard sidebar logo + mark, favicon SVG + PNG/ICO via a raster pipeline with a
  generator-drift gate, README `<picture>` light/dark (absolute URL so PyPI renders it), report-footer
  "Generated by" logo (client cover logo unchanged), and an explicit `--ds-accent` decision (one token
  only — no background re-theme; Signal `#7FE001` stays logo-only). UAT-7-31, the branding test, the
  UAT ledger and `uat-coverage-gaps.md` move in the same phase.
- **Pre-launch doc review** — every user-facing doc checked claim by claim with a method independent
  of the doc (run the command, grep the flag, hit the registry); master guide regenerated; stale
  screenshots retaken; Obsidian vault synced.
- **Release cut v5.27.0** — version bump, CHANGELOG section, tag, PyPI + GitHub release verified. v5.26
  is untagged, so this release also ships the accessibility work.

**Operator scoping decisions (2026-10-02 kickoff):** brand scope = logo/mark/favicon + an accent-token
decision (the open question PR #46 reserved for this kickoff; the brand-Ink background re-theme is
NOT in scope because it reopens the 216-219 contrast ratchets and 999.118). `999.120` P2b is deferred
to v5.28 as its anchor. Research skipped. This is the fourth consecutive non-capability cycle; the
operator's launch commitment outranks the 2:1 ratio, and v5.28 owes a capability/credibility anchor.

## Previous Milestone: v5.26 Accessibility & Instrument Truth — development complete 2026-10-02 (untagged; opened 2026-09-28, Phases 215–221)

**Goal:** Drain the dashboard's WCAG-AA badge-contrast debt as one unit, and repair the instruments
that let 45 real violations sit behind three green gates — including the CI gates that report green
on a required job without measuring it.

**This is a reopening of `BACK-A11Y-01`, not a new item.** Filed 2026-05-22 in v5.0 Phase 87
("genuine WCAG-AA violations — `color-contrast` on muted-foreground text / accent backgrounds /
**severity badges**"), it went invisible at that milestone's archive and survives only at
`.planning/milestones/v5.0-ROADMAP.md:848`. It was rediscovered a **third** time on 2026-09-28 — by a
red CI gate, not by anyone reading the ledger, roughly four months and ten milestones after it was
first written down. Stating that here is part of the scope: a milestone that closes this debt without
recording why it was invisible has scheduled the fourth rediscovery.

**Operator scoping constraint (2026-09-28):** worked **as one unit** — its own milestone or bundled
whole — explicitly **not** drained piecemeal across phases that each happen to touch a page.

**Target features:**

- **Ratchet before repair.** Generalise
  `src/dashboard/src/components/__tests__/cbom-badge-contrast-guard.test.ts` to every page and both
  themes, with the 45 remaining failures as a baseline that can only shrink (same idiom as
  `tests/a11y/baseline-*.json`). This fixes nothing and goes first anyway: it converts an unbounded,
  invisible liability into a drainable number, and it runs in vitest with no browser, so it covers the
  light theme and every route regardless of fixture data.
- **Single-source the audited file set.** `auditedFiles()` covers **27 of 76** non-test `.tsx` files
  (`src/pages/*.tsx` + `sidebar.tsx`), so six colour literals ship from three unaudited, reachable
  components — `LifecycleEventRow.tsx`, `VendorTrendList.tsx`, `LifecycleEventList.tsx` (v5.25 audit
  W-4). Verified 2026-09-28: the function exists **twice**, at
  `hardcoded-color-audit.test.tsx:86` and `theme-token-vocabulary.test.ts:41`, the second carrying the
  comment *"Copied verbatim from hardcoded-color-audit.test.tsx's auditedFiles()."* Widening a
  hand-synced duplicate is the enumeration-vs-derivation defect living inside the gate built to catch
  enumeration defects; derive it once and delete the copy.
- **Give the a11y harness a theme axis.** Verified 2026-09-28: `run-a11y.mjs`'s `VARIANT` is a
  *fixture* variant (`default`/`empty`/`loading`), and `data-theme`, `.dark`, `classList` and
  `prefers-color-scheme` return **zero** hits in that file. The harness has no theme dimension at all,
  so 4 of the 7 contrast classes are invisible to CI and this is new capability rather than a
  misconfigured flag — size accordingly. Separately, axe coverage is **fixture-dependent**:
  `/certificates` and `/hardware` are both in `routes.json` and both reported PASS while rendering
  2.30:1 badges their fixture data never shows.
- **Drain the violations.** 11 free swaps with zero design input (7 × `--risk-badge-high` + white
  2.85 → its existing `-foreground` sibling 5.97; 4 × `--qs-node-safe` + white 2.30 →
  `--status-safe-deep` 4.83/6.79; precedent already at `data-at-rest.tsx`, `identity.tsx`,
  `findings.tsx:145`). Then 2 new theme-varying foreground tokens + 29 sites (17 × `--status-warning`
  + `text-black`, 12 × `--chart-tls` + `text-black`) — **spike 3–4 sites first**: those tokens are
  used both as text-on-white, where the light values are correct, and as badge backgrounds, where they
  are not, and if the 29 are a mix this stops being find-and-replace and becomes per-site
  classification. Finally the 5 genuine design calls (`--destructive` + white 3.82 dark ×2,
  `--quantum-safe` + paired fg 3.87 light ×2, `--badge-modbus` + white 2.86 dark ×1) routed through
  operator visual review, as 213-09 routed light-palette values.
- **Keyboard/focus pass on `components/ui/table.tsx`.** `scrollable-region-focusable` is the one
  accepted violation whose own justification says it is "tracked as follow-up work, **not accepted as
  permanent debt**" — the shadcn wrapper has no `tabIndex`/`role`, so a keyboard user cannot scroll it
  independently. WCAG 2.1.1/2.1.3, app-wide across every table consumer.
- **CI instrument truth.** The 14 intermittent vitest nodes inside the `Linux Full Suite` job every PR
  must pass (`tests/test_uat_disposition_integrity.py::test_vitest_substitute_nodes_pass`; each passes
  standalone, so a green run is a sample, not health). `main`'s `Python CI` red from Docker-registry
  `unauthorized` on seed-image pulls. And phase verification that can see its branch's CI state —
  five v5.25 phases verified `passed` and a release was tagged and published while `main` was failing,
  and no `VERIFICATION.md` mentions it.
- **`data-at-rest` baseline: exact count → tolerance.** The baseline's own text says the rule "only
  fires on a container *actually overflowing* at render time… a function of viewport, font metrics,
  and rendered row widths — not of markup". It trips locally on macOS (observes 1, baseline 2) while
  passing CI, so it is a live source of false signal during exactly this work.

**Why this is one cohesive milestone rather than eight chores:** the ratchet, the harness theme axis,
the duplicated glob and the `data-at-rest` pin are all **instrument** defects — the reason 45 real
violations sat behind three green gates. The swaps, the tokens, the design calls and the focus pass
are the violations themselves. Fixing the violations without fixing the instruments guarantees a
third rediscovery of the same debt; Phase 213 built a colour-literal gate that asks "is this a
literal?" and never "does this contrast?", which is precisely how a hand-tuned AA-clearing value got
laundered into a token reference that looked correct in review.

**Deliberately out of scope, stated so it is deferred rather than forgotten:** HORIZON Candidate A
(Migration Execution — its 3x sizing question is still unresolved), Candidate B (detection breadth —
still no demand signal), `999.104` PARITY-T4, `999.107` Exposure Map Tier B, `999.105` customizable
reporting engine, `999.110` multi-host lab topology, `999.111` (P2, the operator-accepted v5.23
blocker), `999.112`, and the seven scoring follow-on todos v5.25 filed but did not fix
(`p2b-healthy-endpoints-dilute-the-readiness-score`,
`readiness-score-denominator-is-probe-count-not-assessable-endpoints`,
`score-drivers-leak-from-domains-excluded-from-the-headline`,
`saml-one-certificate-counted-twice-c-and-d`, `cli-dashboard-score-divergence-same-scan`,
`r5-ladder-fixture-is-not-the-measurement-it-claims`,
`211-http-on-tls-designated-port-has-no-dashboard-equivalent`).

**Full detail and the per-class site inventory:**
`.planning/backlog/999.117-dashboard-accessibility-debt/IDEA.md`; the 8-item breakdown with sizes is
in `HORIZON.md` § "Carried forward from v5.25"; audit rows are `.planning/v5.25-MILESTONE-AUDIT.md`
W-4 and W-9 (archived at `.planning/milestones/v5.25-MILESTONE-AUDIT.md`).

## Previous Milestone: v5.25 Score Truth & Release Cut — SHIPPED 2026-09-28 (tag `v5.25.0`)

**Opened:** 2026-09-27, after a boundary pass that ran a PM review of HORIZON's Open-Item Ledger, the
33 pending todos re-counted from disk, and the v5.24 audit's `tech_debt` set.

**Goal:** Make the readiness score mean one thing on every surface a client can see, then ship it —
the first tagged release since v5.21, carrying three milestones of accumulated work.

**Target features:**

- **One score, one number, every surface.** A single scan currently yields 15/100 + 5 CRITICAL from
  the report pipeline and 19/100 + 7 CRITICAL from the dashboard pipeline. Three confirmed causes:
  SAML emits one `IdentityFinding` per endpoint row (`routes/scan.py:480-498`) so one RSA-1024 key
  becomes two CRITICALs and the `use=encryption` row is mistitled "signing"; the CLI omits the SAML
  finding entirely while still scoring it (`identity_saml_weak_signing_ratio: 0.0054` with no
  matching row in `findings-*.json`); and `SESSION_BRACKET = 5min` merges distinct scan runs on the
  no-`scan_id` branch, inflating certificates 17 -> 34 and CRITICALs 7 -> 14.
- **The denominator decision (999.113).** Every ratio penalty divides by `totals.endpoints` — a
  probe count — rather than the population its numerator is drawn from. Measured: a 31-host estate
  with 5 of 17 certificates expired scored Identity **25/25** and headline **91/100**, and four
  successive rounds of adding real detected vulnerabilities moved every subscore by exactly zero.
- **A written denominator decision for P2b, implementation deferred.** Adding only healthy endpoints
  still raises the computed score (71 -> 82 across a 14x dilution); 999.115's consequence ceiling
  masks it to 18 -> 20 without fixing it. Three candidates are unvalidated, so this milestone spikes
  and decides rather than implements.
- **The release cut.** Promote `CHANGELOG.md`'s `## [Unreleased]` to `## [5.25.0]`, bump `5.21.0`,
  prove the CHANGELOG composer on a real tag push (it has only ever run on `workflow_dispatch`
  dry-runs), and backfill the 7 public release bodies still carrying Windows-sensor boilerplate.
- **The two shipped series-7 product defects** v5.24's audit recorded rather than absorbed:
  `certificates.tsx` expiry-column sort (UAT-7-12, S) and the hardcoded colour literals bypassing
  theme tokens (UAT-7-21 — the todo counts 50 across 8 files, the audit says 95 across 9; the
  disagreement is itself a finding to re-derive).

**Sequencing (operator decision, 2026-09-27): score first, release last.** A tag freezes whatever
number the scorer emits, so the release is the final phase. The accepted risk is a fourth untagged
milestone if the denominator work runs long; the rejected alternative was publishing the known
15-vs-19 contradiction under a version number.

**Key context and constraints:**

- **999.113 D5 — never tune to a target.** Choose the denominator *by measurement against the
  calibration ladder*, not by argument. Fixing a genuine double-count is correctness, not tuning —
  but any plan doing so must state the distinction explicitly rather than leave it inferred.
- **P2b is a spike, not a plan.** The right denominator is genuinely UNKNOWN (distinct hosts /
  absolute exposure term / scan-scope normalisation). Reuse the existing ladder harness in
  `tests/test_score_properties.py`; verify the control reproduces the baseline before trusting any
  row. Do not weaken `test_p2b_...`'s pre-ceiling assertion — it exists so the ceiling cannot hide
  the defect from its own test.
- Changing any denominator re-scores every ladder rung, so **CBOM golden fixtures and
  `score-strings.json` must be regenerated** (both generator-drift-gated), and
  `_apply_weighted_impacts`' 25-point clamp will saturate more often.
- **Never push a test tag** — `release.yml` fires on `v[0-9]*` and publishes to PyPI (Phase 187).
  The version cut is operator-reserved.
- `hw_cve.py` trips its 30-day gate around **2026-10-13**, inside this milestone's likely window.
- The `SESSION_BRACKET` window is **load-bearing for legacy NULL-`scan_run_id` rows** — read
  `get_latest_scan`'s docstring before narrowing it.

**Explicitly out of scope:** net-new detection breadth (HORIZON Candidate B needs a demand signal
that does not exist); Migration Execution (Candidate A needs a shaping pass and carries a 3x sizing
question); `999.104` CLI/dashboard field parity; `999.110` multi-host lab topology; `999.107`
reachability/crown-jewel declaration; the four GSD-toolchain todos (operator machine, not product).

## Previous Milestone: v5.24 UAT Coverage Drain — development complete 2026-09-27 (untagged)

**Opened:** 2026-09-13, after a boundary pass that ran the doc-review template and a PM review of
HORIZON's Open-Item Ledger.

**Boundary doc review (2026-09-13):**
- **Version drift — PASS.** `pyproject.toml`, `README.md`, `docs/UAT-SERIES.md` header, and
  `CHANGELOG.md`'s top entry all read **5.21.0**, which is correct: v5.22 and v5.23 deliberately
  cut no tag (`release.yml` fires on `v[0-9]*`; two-component tags silently no-op'd at v5.13/v5.14),
  so 5.21.0 remains the last published release. `docs/getting-started.md` carries no version
  string, only a correct `(v5.23+)` feature marker.
- **Coverage gaps — 2 found, both carried into this milestone as doc tasks.** (a) `ROADMAP.md`'s
  Phase 202 criterion-3 wording is stale — it says per-finding score-lift, but the shipped
  behaviour is theme-level (`score_lift` is keyed by remediation theme covering N findings; see
  v5.23 D-01/D-08/D-09). (b) 999.112's fix shape is undelivered — `docs/report-interpretation.md`
  still lacks the precondition note that LIFT-05's four-surface numeric-equality guarantee holds
  only for *unmodified* report templates.
- **Obsidian — PASS with 2 pending.** All 7 synced guides verified **byte-identical to source**
  after frontmatter stripping (mtime and file size both gave false staleness signals — the 107-byte
  delta is the injected frontmatter). Phase notes 199–202 all present. Vault `Roadmap.md` and
  `Requirements.md` are stale at 2026-09-11 and the `_QUIRK-Hub.md` callout needs a refresh — both
  resolved by this boundary's own writes.

**Predecessor merged first.** v5.23's 155 commits sat unmerged in stacked PRs #12 → #13 at this
boundary. Both were merged to `main` on 2026-09-13 (`623fa502`, `5f625595`) before any v5.24
artifact was written, so phase-complete evidence for this milestone is branch-honest from the
start — `git log main..<branch>` is the only check that distinguishes merged from unmerged work,
and Phase 185's close-out was invisible for exactly this reason.

**Goal:** Turn QU.I.R.K.'s release-gate document from a record of *what was checked* into a record
of *what is covered* — write the missing tests behind the honest GAPs, and make the gap worklist
derive itself so it can never silently accumulate again.

**Target features:**
- **Catalog re-verification (opening drain, gating)** — `HARDWARE_MATRIX.last_verified` is 91/90
  days and `tests/test_hardware_staleness.py` is RED on `main` right now; re-verify against all 8
  per-vendor `source_url`s (not just the NSA page, which 403s non-browser agents) and check
  `hw_cve.py` in the same pass — its 30-day cadence trips ≈2026-10-02, mid-milestone. A red
  staleness gate is a poor backdrop for a coverage-integrity milestone. Never bump a date without
  really re-verifying (CLAUDE.md §Staleness Review Cadence).
- **Re-derive the gap worklist from the live corpus** — `docs/uat-coverage-gaps.md` is scoped to
  series 1–163 and claims 57 GAPs. A live parse of `docs/UAT-SERIES.md` on 2026-09-13 finds **70
  GAP-annotated cases across 878 total**, of which **25 sit in series 164–202** the worklist has
  never absorbed, accruing at roughly 1.4 per phase. Derive it, gate it — a hand-maintained list of
  sites is not a safeguard, in this file or anywhere else.
- **Close the 31 series-7 dashboard-UI GAPs** — the largest coherent block. Phase 169-06 already
  spent the vitest-citation dialect against all 31 and converted **zero**, having read every
  `it()`/`test()` title in all 21 existing `.test.tsx` files: no genuine substitute exists today.
  Three (`UAT-7-01`, `-17`, `-32`) describe headless-browser/real-PDF/full-navigation behaviour
  jsdom cannot structurally exercise — they need Playwright or they stay honest GAPs.
- **Fix the guards that make real coverage uncitable** — `NODE_REF_RE` cannot span a second `::`,
  forcing `Class*method` glob workarounds instead of natural `Class::method` node syntax; and the
  vitest `-m slow` execution leg never runs in CI because `Linux Full Suite` installs no Node, so
  vitest substitutes are existence-checked only there. `dashboard-quality.yml` is the candidate home.
- **Close the security- and report-relevant non-UI GAPs** — `UAT-104-04` (Jira SSRF guard is wired
  but *never exercised*; no test anywhere constructs a `JiraChannel` with an RFC1918 URL);
  `UAT-88-02`/`-03` (the six-row score-decomposition table has no render-output coverage in HTML
  and none at all in PDF); `UAT-8-04`/`-05` (hygiene and identity-trust subscore isolation).
- **Retire un-closable rows as recorded OBSOLETE, not perpetual GAPs** — `UAT-92-01` (a one-time
  historical v5.0.0 tag-creation gate, not re-verifiable by any substitute), `UAT-47-04` (the
  interactive nmap y/N prompt no longer exists — superseded by `--discovery`), `UAT-5-18` (Vault
  Transit has no `rsa-1024` key type at all, so the case's own premise is untestable). A permanent
  GAP that can never close is noise in the worklist, not honesty.

**Key context:** Ops/integrity cycle, following four capability-leaning milestones (v5.20
correctness → v5.21 capability → v5.22 capability tail → v5.23 capability). Drain-before-net-new is
the standing PM preference and this item has been "important, not urgent" for three boundaries
while the worklist kept growing — the BACK-89 invisibility pathology in slow motion. **v5.24 was
committed as UAT Coverage Drain at the v5.23 boundary specifically so it could not slip a fourth
time.** Phase numbering continues at **203**. Explicitly NOT opened, each by its own standing gate:
999.105 Tier 2 report composition (NO-GO, ~15–16 plans, needs a guard-redesign spike first),
999.107 Exposure Map Tier B (gated on 999.110's live data), 999.110 multi-host lab topology
(considered as a GAP-enabler and set aside to keep the drain's anchor sharp), Tier 4 config-file
parity, and detection breadth (no demand signal). CBOM minimum-elements watch item re-checked
2026-09-13: no guidance landed yet (due ≈2026-12-19). `phase.complete`/`milestone.complete`/
`state.*` verbs remain unsafe on this machine — every close is hand-written under the pre-image +
signature-diff protocol.

## Previous Milestone: v5.23 Deliverable Experience — development complete 2026-09-12

**Closed 2026-09-12:** audit `gaps_found` — 14/14 requirements, 4/4 phases, 4/4 Nyquist-compliant,
but 5/6 integration seams, with **one blocker accepted by the operator at close** rather than
downgraded (999.111 — the roadmap surface and the storyline drawer disagree on score-lift where
endpoints do not share a `scan_run_id`; the failure is *missing* rather than *wrong* information,
and a characterization test pins it). 999.112 filed P3. Merged to `main` 2026-09-13 via PRs #12/#13.
Section retained as the opening record.

**Opened:** 2026-09-11, after a boundary pass that ran the doc-review template (version drift
PASS — 5.21.0 consistent everywhere, correct since v5.22 deliberately cut no tag; coverage gaps
PASS — Phases 196–198 each ran the per-phase doc checklist; Obsidian PASS — phase notes 196–198
present, guides + Roadmap/Requirements/UAT-Series synced 2026-09-11, hub callout refresh queued
for when the v5.23 roadmap exists) and a PM review of HORIZON's Open-Item Ledger (2 stale rows
corrected at this boundary: 999.97 closed by v5.20 Phase 189 QRK-CONFIG-001/002; the
backlog-reconciliation derived-gate todo discharged by Phase 189/198 GATE-04).

**Goal:** Give the consulting deliverable a dedicated makeover — operator-controlled report
composition and branding, a score-lift-framed migration roadmap, and a finding storyline
drawer — after a small gating drain of carried correctness debt.

**Target features:**
- **Wave A drain (gating)** — trends.py/merge.py int-coerced score fields fix (recorded in
  `188-05-SUMMARY.md`, breaks fractional scores in trend/merge paths since scoring v2); combined
  connectors+advanced overlay CI regression test (v5.22 non-blocking tech debt).
- **999.105 Tier 1 — Customizable reporting engine** — operator-controlled composition/templates/
  branding on top of the existing `ReportContent` → three-renderer (CLI/HTML+PDF/DOCX) split.
  Shape + feasibility: `.planning/backlog/999.105-customizable-reporting-engine/IDEA.md`.
- **999.101 — Migration Roadmap NOW/NEXT/LATER re-frame with score-lift** — filed twice, four
  months apart (999.101 and BACK-07); frame roadmap items by expected score movement.
- **999.102 — Finding storyline drawer** — the Obsidian Pro design remnant (999.102/BACK-88);
  per-finding narrative drawer on the dashboard.
- **BACK-51 opportunistic fold-in** — migration_planner dual categorization
  (`build_phased_roadmap()` vs `categorize_waves()`, both reaching the operator in one pass);
  in scope if the 999.101 re-frame touches that code anyway — roadmapper's call.

**Key context:** Capability cycle; cadence in balance (v5.19 ops → v5.20 correctness → v5.21
capability → v5.22 capability tail). 999.105 ↔ 999.101/999.102/BACK-51 treated as one deliverable
surface per 999.105's IDEA.md interaction note. **Sequencing commitment recorded in HORIZON's
rationale log: v5.24 = UAT Coverage Drain** (`docs/uat-coverage-gaps.md`, 57+ GAPs) so it cannot
slip a fourth boundary. Phase numbering continues at 199. Tier 4 config-file parity, 999.107
Exposure Map Tier B, and detection breadth all stay gated/out. `phase.complete`/
`milestone.complete`/`state.*` verbs remain unsafe on this machine — every close is hand-written
under the pre-image + signature-diff protocol. CBOM minimum-elements watch item re-checked
2026-09-11: no guidance landed yet (due ≈2026-12-19).

## Previous Milestone: v5.22 Release & Parity Tail — SHIPPED 2026-09-11

**Closed 2026-09-11:** audit `passed` 10/10; v5.21.0 published to PyPI; 999.104 closed across
tiers 1–3; EMPTY full-suite failing-node baseline. Section retained as the opening record.

**Opened:** 2026-09-10, after a boundary pass that ran the doc-review template (version drift
PASS — 5.19.0 consistent, correct until the release phase bumps it; coverage gaps PASS; Obsidian
PASS with vault Roadmap/Requirements re-sync queued for when the v5.22 roadmap exists) and a PM
review of HORIZON's Open-Item Ledger (8 stale rows closed with evidence at this boundary).

**Goal:** Ship the two milestones of accumulated unreleased content (v5.20 scoring v2 + all of
v5.21) as a real PyPI release, then close the dashboard parity residue and drain the small
standing items.

**Target features:**
- **Release v5.21.0** — gating first phase per the v5.18/v5.20 precedent: version bump (+
  editable reinstall for `test_version.py`), CHANGELOG/README/UAT-1-02 surfaces, correctly-formed
  3-component tag, `release.yml` green through PyPI publish + Sigstore verification.
- **999.104 Tier 2 residue** — the 37 connector credential/endpoint/target sub-fields not yet on
  the dashboard (per-connector target lists for jwt/container/source/identity connectors, cloud
  provider IDs, k8s config, vault_addr), riding the existing delta-overlay plumbing
  (`194-PARITY-AUDIT.md` enumerates the exact fields).
- **999.104 Tier 3 residue** — the 23 remaining scan-behavior fields (11 per-scanner timeouts,
  4 concurrency knobs, retry backoff, misc) in the Advanced section.
- **Small-drain set** — derived-gate step 3 (high todo: no BACK-*/999.* ID neither
  closed-with-evidence nor ledgered); repo-root housekeeping (untracked `config-lab-*.yaml` /
  `output-*/` clutter); the 2 deferred Phase-192 browser checks (Scan Coverage chips, Raw YAML
  redaction) folded into release verification.

**Key context:** Phase numbering continues at 196. No domain research — all audited brownfield
residue. Tier 4 (server-side `config.yaml` editing) remains explicitly OUT (needs its own threat
model, PARITY-T4). `phase.complete`/`milestone.complete` remain unsafe on this machine — every
close is hand-written under the pre-image + signature-diff protocol. CBOM minimum-elements watch
item re-checked 2026-09-10: no guidance landed yet (due ≈2026-12-19).

## Previous Milestone: v5.21 Dashboard Parity & Exposure Capability — SHIPPED 2026-09-10

**Closed 2026-09-10:** all 13 requirements Complete; audit tech_debt accepted. Section retained
as the opening record.

**Goal:** Make the dashboard a full operating surface a consultant can trust — config parity with
the CLI, honest visibility when scanners don't run, phantom-free certificate views — and ship the
first genuinely new detection capability since OT/ICS: the Quantum Exposure Map.

**Target features:**
- **999.104 — CLI config ↔ dashboard parity, tiers 1–3** (PM-filed at this boundary) — the scan
  form exposes 6 knobs (`scan-new.tsx:19-29`) against ~138 YAML fields (`quirk/config.py`).
  Tier 1: effective-config visibility (read-only resolved `QuirkCfg`); Tier 2: the 25 connector
  `enable_*` flags + credential/endpoint fields at scan-submit time (closes 999.96's feature
  half); Tier 3: scan-behavior fields (ports, tls_enum_mode, discovery, timeouts/retry as
  advanced). **Tier 4 (server-side `config.yaml` editing) explicitly OUT** — new security
  surface, deferred by decision. Shape + feasibility:
  `.planning/backlog/999.104-cli-config-dashboard-parity/IDEA.md`.
- **999.96 — silent connector skips, observability half** — skipped phases reported in UI,
  report, and log; the feature half is absorbed by 999.104 tier 2.
- **Phantom-cert dashboard rows** (todo, high) — failed TLS handshakes render as certificate
  rows with em-dash columns and reach the client PDF (`routes/scan.py:1656-1669`, 44 of 237 TLS
  rows DB-wide).
- **999.100 — Executive Verdict layer** — already implemented flag-gated on `origin/UX-Updates`,
  verified against main; cheapest real win in the UX set.
- **999.98 — SPKI fingerprint persistence** — per-endpoint cert SPKI fingerprint, the hard
  prerequisite for key-reuse detection.
- **999.99 — Quantum Exposure Map** — attack-path view, operator-endorsed; milestone-sized on
  its own, in by explicit PM decision ("big but worth it").

**Key context:** capability-leaning cycle by design — v5.19/v5.20 were back-to-back
ops/correctness cycles and the cadence note said v5.21 should lean capability. Deliberately
deferred, still visible in HORIZON's Open-Item Ledger: the P3 UX set (999.101/999.102/
BACK-01/03/08), 999.103 broker scanner-logic noise, trends.py/merge.py int-coercion, the GSD
tooling todos, and the UAT coverage-gaps worklist. `phase.complete` remains unsafe on this
machine — all phase/milestone closes happen under the pre-image + signature-diff protocol.
CBOM minimum-elements watch item re-checked 2026-09-08: no guidance landed yet (due ≈2026-12-19).

## What This Is

QU.I.R.K. is a consulting-grade cryptographic inventory scanner and readiness assessment platform
for enterprise networks. It discovers, classifies, and scores an organization's full cryptographic
surface — TLS endpoints, SSH services, API/JWT tokens, cloud KMS configurations, containers,
and source code — then produces a Cryptographic Bill of Materials (CBOM) and a prioritized
quantum-readiness roadmap. It is a **dashboard-first, CLI-complete** application: the local web
dashboard is the primary way to run scans, review results and export the deliverable, and every
scan capability stays scriptable from the CLI for automation, scheduling, distributed sensors and
repeat engagements. (Repositioned 2026-10-12 from "CLI + local web dashboard". The GUI-first
transition backlog is HORIZON 999.121; the former "SaaS platform on the strategic roadmap" clause
moved there too.)

Primary users: security consultants, IT generalists, and compliance officers running
post-quantum readiness assessments as a billable service.

## Core Value

Produce a complete, defensible cryptographic inventory with a CBOM deliverable and
quantum-readiness score that a consultant can hand to a client in under two hours.

## Requirements

### Validated

**Baseline (pre-milestone)**
- ✓ TLS endpoint scanning (cert extraction, cipher enumeration, expiry detection) — existing
- ✓ SSH banner detection — existing
- ✓ HTTP/plaintext detection — existing
- ✓ Risk engine with findings (severity-ranked) — existing
- ✓ Intelligence layer (4-subscore readiness model, calibration, confidence, delta reports) — existing
- ✓ SQLite persistence — existing
- ✓ Scan profiles (quick/standard/deep) with caching and rate limiting — existing
- ✓ Docker-based chaos lab for scanner validation — existing

**v3.9 Gap Closure milestone (Phases 1–11)**
- ✓ Package renamed QuRisk → QU.I.R.K. / quirk (qcscan/ → quirk/) — Phase 1
- ✓ sslyze integration — primary TLS scanner with fallback (tls_capabilities_json) — Phase 1
- ✓ ssh-audit integration — threaded SSH scanner with full KEX/hostkey/MAC enumeration — Phase 1
- ✓ Single scoring path through intelligence/scoring.py (assessment/ imports removed) — Phase 1, 9
- ✓ cert_pubkey_alg correctly extracted as first probe in _extract_cert_key_type() — Phase 1
- ✓ CycloneDX CBOM pipeline — classifier, builder, writer producing JSON+XML per scan — Phase 2
- ✓ NIST PQC quantum-safety classification per algorithm (50+ entry lookup table) — Phase 2
- ✓ API/JWT scanner — REST endpoint discovery, JWKS fetch, JWT algorithm and key-size classification — Phase 3
- ✓ Container/binary scanner — Syft subprocess wrapper with 23-entry CRYPTO_LIB_ALLOWLIST — Phase 3
- ✓ Source code scanner — semgrep p/cryptography ruleset, file:line service_detail format — Phase 3
- ✓ Cloud connector (AWS) — ACM, KMS, CloudFront, ELBv2 via boto3, KMS_KEY_SPEC_MAP (13 entries) — Phase 3
- ✓ Cloud connector (Azure) — Key Vault + App Gateway via azure-sdk-for-python — Phase 3
- ✓ 6 Docker Compose chaos lab profiles (jwt, registry, source, storage, ssh-weak, ldaps) — Phase 4
- ✓ FastAPI + React SPA dashboard — exec summary, findings table, cert inventory, CBOM viewer, PDF export — Phase 5, 11
- ✓ 7-guide documentation suite including CBOM compliance guide — Phase 6
- ✓ v4.0.0 packaging — quirk init, HTML/PDF reports, visual identity, pip-installable — Phase 7
- ✓ Legacy debt cleanup — removed dead code, connectors, fixed CLI references, modernized datetime — Phase 8
- ✓ Profile-based weight multipliers (strict/balanced/lenient) in compute_readiness_score() — Phase 9
- ✓ E2E dashboard flow — db_path, port propagation, SSH CBOM entries all wired correctly — Phase 11

**v4.1 Foundation Polish (Phases 12–16)**
- ✓ CLI correctness — correct config field names, `quirk --config` command, no `[owner]` placeholder — Phase 12
- ✓ v4.1.0 version string consistent across CLI, reports, CBOM, pyproject.toml — Phase 12, 16
- ✓ Interactive mode rewritten — auto-TZ, profile selection, 17-port consulting defaults, scanner surfacing, targets-first order — Phase 13
- ✓ Calibration profiles (strict/balanced/lenient) applied end-to-end in scoring and dashboard — Phase 14
- ✓ validate.py and migration_advisor corrected — no false validation failures — Phase 14
- ✓ Dead code eliminated — legacy connector stubs, orphaned scorecard.py, SSH cfg.scan guard fixed — Phase 15
- ✓ All 16 Nyquist VALIDATION.md files up to date — Phase 15, 16
- ✓ Flow C (interactive wizard → scan → dashboard with correct profile) fully wired — Phase 16

**v4.2 Identity Crypto (Phases 17–24)**
- ✓ SQLite schema gains kerberos_scan_json, saml_scan_json, dnssec_scan_json columns; [identity] extras group in pyproject.toml — Phase 17
- ✓ DNSSEC scanner — dnspython authoritative NS query, DO-bit, RFC 8624/9905 3-tier classification (CRITICAL/HIGH/SAFE), NSEC/DS-chain detection, CBOM integration — Phase 18
- ✓ BIND9 chaos lab profile — 4 pre-signed DNSSEC zones (RSASHA1-weak, ECDSAP256SHA256-safe, broken-chain, unsigned) — Phase 18
- ✓ SAML/OIDC scanner — defusedxml XXE-safe parsing, RSA-1024/2048 cert extraction, SHA-1 URI detection, OIDC discovery, CBOM integration — Phase 19
- ✓ SimpleSAMLphp chaos lab profile — RSA-1024 signing cert for scanner validation — Phase 19
- ✓ Kerberos scanner — impacket AS-REQ unauthenticated probe, 7-etype severity map (RC4 HIGH, DES CRITICAL, AES-256 SAFE), LDAP graceful degradation, CBOM integration — Phase 20
- ✓ Samba DC chaos lab profile — QUIRK.LAB realm with RC4 enabled, start_period 90s healthcheck — Phase 20
- ✓ Identity surface — evidence.py counters (identity_weak_etype_count, saml_weak_signing_count, dnssec_weak_algo_count) wired into scoring; FastAPI IdentityFinding model; identity_findings[] in /api/scan/latest; React Identity tab — Phase 21
- ✓ Identity CBOM pass 2+3 skip lists — no spurious X.509 CertificateProperties or TLS protocol components for SAML/Kerberos/DNSSEC endpoints — Phase 22-23
- ✓ Scan-session timestamp isolation — shared session_start from run_scan.py into all 3 identity scanners; ISSUE-3 scan-window timing defect eliminated — Phase 24

**v4.3 Data at Rest (Phases 25–31) — SHIPPED 2026-04-26**
- ✓ Identity Findings Accuracy (Phase 25) — RS-family OIDC check in _derive_identity_findings(), TLS-bleed guard in _derive_findings(), ldap3>=2.9.1 in [identity] extras, chaos lab expected results — v4.3
- ✓ GCP connector — Cloud KMS (47-entry algorithm map including PQC), Cloud SQL TLS enforcement, GCS CMEK detection; `[cloud]` extras group; gcs_scan_json ORM column; CBOM Pass 1/2/3 integration — v4.3
- ✓ Database encryption detection — PostgreSQL 3-tier SSL probe (pg_has_role), MySQL Ssl_cipher scanner, RDS StorageEncrypted+KmsKeyId; `[db]` extras group; `dat_scan_json` ORM column; `dar_` evidence counters + `data_at_rest` as 5th subscore; CBOM Pass 1/2/3 integration; Docker chaos lab database profile (25432/23306) — v4.3
- ✓ Object storage audit — S3 severity ladder (HIGH/MEDIUM/None via ThreadPoolExecutor), Azure Blob keySource ladder (CMK/platform-managed), GCS sentinel reuse (zero duplicate API calls); dar_storage_* evidence counters + SCORE_WEIGHTS (12.0/4.0); CBOM Pass 1/2/3 skip-lists; MinIO chaos lab (storage-s3 profile) — v4.3
- ✓ Kubernetes secrets inspection — EKS/GKE/AKS managed encryption APIs, secret type enumeration, RBAC-403 degradation, K8S-03 inaccessible-finding invariant; dar_k8s_* evidence counters + CBOM integration — v4.3
- ✓ HashiCorp Vault connector — transit keys (VAULT-01 + PQC), PKI root+intermediate CA (VAULT-02), auth method risk tiering (VAULT-03); dar_vault_weak_count HIGH-only counter; CBOM Pass 1 algorithm registration, Pass 2+3 skip; dedicated --profile vault chaos lab (port 28200) — v4.3
- ✓ Trend analysis across scan sessions — score delta (D-01 match key), net-new/resolved findings by severity, scan error delta, React /trends dashboard page — v4.3

**v4.4 Data in Motion (Phases 32–37) — SHIPPED 2026-04-29**
- ✓ Email protocol scanning — SMTP/SMTPS, IMAP/IMAPS, POP3/POP3S TLS posture across 7 standard ports; STARTTLS-stripping detection on port 25; weak-cipher HIGH findings; Postfix+Dovecot chaos lab — Phase 32
- ✓ Message broker TLS — Kafka (9092/9093/9094) with optional AdminClient enrichment, RabbitMQ AMQPS (5671) + management API, Redis TLS (6380), Azure Service Bus, AWS SQS; plaintext-listener HIGH findings (KAFKA-PLAIN/AMQP-PLAIN/REDIS-PLAIN); Kafka+RabbitMQ+Redis chaos lab profile — Phase 33
- ✓ Data-in-motion intelligence — six `motion_*` evidence counters, three `motion_*_ratio` scoring weights with profile multipliers; `data_in_motion` 6th named subscore alongside `tls`/`ssh`/`api`/`identity`/`data_at_rest`; D-12 backward compatibility (legacy scans preserve full credit) — Phase 34
- ✓ Motion CBOM integration — Pass-1 algorithm components for email/broker TLS endpoints with quantum-safety classification; Pass-2/3 skip-lists for plaintext-only labels; golden snapshot fixtures; AMQPS/Azure-ServiceBus passthrough — Phase 35
- ✓ Dashboard Motion tab — `/motion` React route with email per-port table + STARTTLS warnings, broker per-family grouped sections + plaintext flags; "Data in Motion" 6th `ScoreGauge`; `motion_findings` field on `/api/scan/latest` — Phase 36 *(wave_0_complete deferred — DEF-v4.4-01)*
- ✓ v4.4.0 release artifacts — version locked across 6 surfaces by `tests/test_version.py`; `[motion]` meta-extra over `[email]+[broker]+[kafka]`; INFRA-03 18-test Nyquist coverage module; first top-level `CHANGELOG.md` + `docs/release-notes/4.4.0.md` — Phase 37

**v4.5 Reliability & Gap Closure (Phases 38–44) — SHIPPED 2026-05-03**
- ✓ Identity API regression fixed — 5-min backward SESSION_BRACKET restores SAML/OIDC in `/api/scan/latest`; DEF-v4.4-02 closed — Phase 38
- ✓ Phase 36 wave_0_complete flip — 36-VALIDATION.md restored from git history, `wave_0_complete: true`; DEF-v4.4-01 closed — Phase 38
- ✓ Data at Rest dashboard tab — 4 per-category tables (Database/ObjectStorage/Kubernetes/Vault) wired to DarFinding Pydantic model; DASH-05 closed — Phase 39
- ✓ Chaos lab parity — `_derive_all_profiles()` reads docker-compose.yml at runtime (zero-drift); `expected_results_v4.md` oracle for 13 listener profiles; docs/chaos-lab.md 8 new profile sections — Phase 40
- ✓ CI stability + scanner robustness — TimeoutsCfg/RetryCfg sub-tables on ScanCfg; `_wrapped_phase` BaseException wrapper; `scan_error_category` column; zero code-reason skips; `pytest` default run < 60s — Phase 41
- ✓ CBOM correctness — CycloneDX 1.6 schema validation gate for all 18 profiles; classifier coverage report (no unknown fallbacks); Pass-2/3 skip-list parametrized tests; MOTION_PLAINTEXT_PROTOCOLS + DAR_SKIP_PROTOCOLS constants — Phase 42
- ✓ Dashboard WCAG AA — zero browser console errors across all routes; visible focus rings; keyboard navigation; semantic heading order; axe-core baseline captured in GHA workflow — Phase 43
- ✓ UAT debt automation — Phase 27 DB integration tests (PostgreSQL/MySQL vs chaos lab); Phase 25/30 traceability annotations + Vault UAT-30-01 live test; Phase 31 seeded-DB /api/trends test; 7 of 14 carry-over items closed — Phase 44

**v4.8 Pre-Primetime Hardening + Operating Model (Phases 57–68) — SHIPPED 2026-05-14**
- ✓ Scanner security hardening — JWT JWKS TLS verification, SAML SSRF allowlist, semgrep/syft argument-injection guards, broker hardcoded-credential removal, broker TLS-required default — Phase 57
- ✓ Dashboard API hardening — single-user bearer auth + CSRF, CORS allowlist lockdown, per-route rate limiting, path-traversal guards for `quirk init` and `@file`, PDF SSRF clamp — Phase 58
- ✓ Credential leakage sweep — shared `safe_str(exc)` helper across all connectors/routes; AST-based pytest gate prevents regressions — Phase 59
- ✓ Score arithmetic correctness — readiness clamp ≤100, QRAMM multiplier guard, confidence-bonus zero-data guard, contiguous maturity threshold bands — Phase 60
- ✓ CBOM Pass-1 coverage + report sanitization — algorithm components for 12+ protocol families previously emitting zero; VAULT classification consistent across all passes; markdown report escaping — Phase 61
- ✓ React hook cancellation pattern — `if (!cancelled)` guards across all data-fetch hooks; QRAMM debounce coalescing; `confirmAnswer` flush; Vitest+MSW test infra; CI guard script — Phase 62
- ✓ Scheduled/continuous scanning — `scheduled_scans`/`scheduled_runs` SQLite tables; `quirk schedule` CRUD CLI; `quirk scheduler run` dispatcher; dashboard `/schedules` page — Phase 63
- ✓ Trend analysis foundation — `/api/trends/timeline` multi-scan endpoint; 7-series Recharts LineChart on `/trends`; `RegressionAlertChip` on executive dashboard with per-session localStorage dismissal — Phase 64
- ✓ Audit residual blockers — 5 code fixes (algo hints, staleness date, years clamp, ms-precision session window, non-transactional init_db); 14 D-06 structured dispositions for remaining BLOCKERs — Phase 64.1
- ✓ Dashboard-initiated scan — `/scan/new` form with Pydantic-shared validation; `/scan/job/:id` live stage polling; post-completion navigation; `ScanJob` backend model — Phase 65
- ✓ Scan history + clone/compare — `/scans` history list with enriched fields; Clone pre-fill with reconstruction notice for CLI scans; `/compare` diff view (score delta, 6 subscore pillars, findings diff) — Phase 66
- ✓ Resumable/partial-failure scans — `scan_checkpoints` table; `--resume-scan-id` CLI; per-scanner `_wrapped_phase()` uniform error capture; `ScannerStatusCard` on executive dashboard — Phase 67
- ✓ Operator error-message pass — `quirk/errors.py` stable registry (50 codes, cause+remediation); `quirk errors` CLI; `format_error()` applied across all CLI exits, dashboard 4xx/5xx, and install-day paths — Phase 68

**v4.7 Governance & Compliance Platform (Phases 51–56) — In Progress**
- ✓ QRAMM core infrastructure — `QRAMMSession`/`QRAMMAnswer`/`QRAMMProfile` ORM models; 120-question CSNP catalog; weakest-link scoring engine; 5-endpoint FastAPI CRUD router at `/api/qramm/`; 35-test suite; DEBT-01 `datetime.utcnow` deprecation closed — Phase 51
- ✓ Compliance uplift & health check — SOC2/ISO 27001:2022 mappings; CBOM FIPS 140-3 2-tier annotations (approved/non-approved; `certified` deferred to CMVP attestation phase per D-01); `quirk doctor` pre-engagement health dashboard with Rich table; lab.sh PROFILE_ARGS CLI override fix; `ports_scanned`/`hosts_scanned` in run-stats JSON; DEBT-02/03/04 closed — Phase 52
- ✓ QRAMM Evidence Bridge — `quirk/qramm/evidence_bridge.py` auto-populates 30 CVI dimension questions with `suggested_answer` from the SESSION_BRACKET scan cohort; D-05/D-06/D-07 quartile derivation; `confirmed_at` auto-set in `save_answers` (D-09); badge signal via `suggested_answer IS NOT NULL AND answer_value IS NULL` (QRAMM-14); zero `risk_engine` imports; 8-test TDD suite all GREEN — Phase 53

**v4.6 Enterprise Readiness (Phases 45–50) — SHIPPED 2026-05-05**
- ✓ Install-Day UX — `[all]` meta-extra + `quirk.util.optional_extra` probe registry; coverage-gap advisory findings for missing scanner extras; zero ImportError crashes on `pip install quirk` — Phase 45
- ✓ TLS Finding Gaps — 5 new finding types (expired CRITICAL, self-signed HIGH, untrusted-CA MEDIUM, RSA<2048/EC<256 HIGH); `chain_verified` DB column; `tls-cert-defects` chaos lab profile — Phase 46
- ✓ Nmap Discovery + Multi-Target Wizard — comma/`@file`/CIDR target ingestion; optional nmap pre-scan with 10,000-probe budget guard; `--targets-file` CLI flag; `quirk.util.targets` module — Phase 47
- ✓ Rich Finding Context — `_build_finding` chokepoint enforces non-empty `description`/`remediation`; FIPS 203/204/205 algorithm names replace stale Kyber/Dilithium; CI grep gate — Phase 48
- ✓ Compliance Mapping — `quirk/compliance/` module maps 24 finding categories to PCI-DSS 4.0.1/HIPAA/FIPS 140-3; staleness CI gate; `quirk compliance status` CLI; Compliance Summary in HTML/PDF reports — Phase 49
- ✓ Enterprise Documentation — `docs/architecture.md` + `docs/operators-guide.md` with compliance runbook; both synced to Obsidian vault Reference/ — Phase 50
- ✓ Executive Narrative + Score Transparency — shared `ExecContent` model; readiness narrative, top business risks, effort/impact remediation roadmap, subscore decomposition + ÷1.5 rollup; congruence guard; cross-surface parity (EXEC-01..04, TRANS-01..03) — v5.2 Phase 98
- ✓ Per-Finding Context + Code-Signing Expiry — `ALGO_IMPACT_MAP` 3-tuple + `REMEDIATION_CATALOG`; per-finding quantum-risk "so what" + weakness-specific remediation on every finding; code-signing expiry as a first-class finding via `evaluate_codesign_endpoints` (CTX-01/02/03) — v5.2 Phase 99
- ✓ Professional & Editable Report Delivery — branded PDF cover (configurable logo) + print CSS / clean pagination; editable DOCX export auto-emitted from the shared content model, `[docx]` optional extra with graceful skip (FMT-01/02/03) — v5.2 Phase 100

**v5.4–v5.6 Distributed Scanner + Public Launch — SHIPPED 2026-05-26 → 2026-06-12**
- ✓ Sensor/console distributed architecture — per-segment scan → authenticated push → Option-A merge into one CBOM + one score — v5.4
- ✓ Per-sensor Bearer-token auth + revocation; automatic merge on full sensor check-in — v5.5
- ✓ Production Windows frozen sensor — `--onedir` PyInstaller build, smoke + E2E auth on `windows-latest` CI, zip + PowerShell Scheduled-Task installer, GitHub Release asset — v5.6
- ✓ Public repository — gitleaks-clean 3-pass history rewrite, branch protection with required `Windows Sensor Smoke` check, SSRF guard hardening, Actions SHA-pinning — v5.6
- ✓ Port-scope discovery control — common/top1000/all/custom scopes GUI→nmap + zero-result completion signal — v5.6
- ✓ 11-item audit tech-debt sweep (confidence bonus gate, production compliance-staleness gate, score clamp, redaction/rendering fixes) — v5.6

**v5.7 Hardening + Hardware Compatibility & Lifecycle Remediation — SHIPPED 2026-06-14**
- ✓ SSRF cluster closed — REST fuzzer via `PinnedIPAdapter` + raw-socket validation; GCP metadata aliases blocked; path-shaped image refs rejected before syft; console self-SSRF blocked before `allow_internal` short-circuit; DNS-rebinding mitigated via `resolved_ip` pinning — v5.7 Phase 123
- ✓ Scoring correctness — severity KeyError → LOW fallback; QRAMM partial-answer inflation resolved (0.0 injection before `min()`); EdDSA agility credit in ECDSA bucket; AES-CCM_8 classified as distinct truncated-tag AEAD; cross-tenant evidence contamination resolved via `session_created_at` anchor — v5.7 Phase 124
- ✓ Posture defaults — GCP/AWS IAM 403/AccessDenied surfaced as scan_error findings; same-second merge tiebreak via `MAX(id)`; notify fan-out isolated from auxiliary commit failures; POSTURE-01 (Phase 113) ledgered — v5.7 Phase 125
- ✓ Audit ledger drained — all 7 criticals remain closed; 29 warning rows dispositioned (fixes + wont-fix + deferred-v5.8 with rationale); FE-01/03/04 fixed; Dashboard Quality CI green — v5.7 Phase 126
- ✓ Hardware fingerprinting — agentless SSH-banner + HTTP-mgmt fingerprinting via 8-vendor PQC matrix (`hardware_meta.py`, 90-day CI staleness gate); `HardwareDevice` ORM + `hwcompat` chaos lab profile — v5.7 Phase 127
- ✓ CNSA 2.0 tier assignment — `assign_tier()` (Tier 1/2/3/N/A + confidence cap); advisory in HTML collapsible, executive narrative, DOCX table, `/hardware` dashboard tab; advisory-only (zero SCORE_WEIGHTS references) — v5.7 Phase 128
- ✓ Crypto-bridge detection + CBOM Pass 4 — /24 subnet heuristic annotates `partial_only`; CBOM Pass 4 emits `ComponentType.FIRMWARE` with `quirk:hw-*` properties; `HARDWARE` in Pass 2/3 skip-lists; CycloneDX 1.6 validates — v5.7 Phase 129

**v5.8 Audit Closeout + SNMP Fingerprinting — SHIPPED 2026-06-18**
- ✓ 15-row Wave A audit drain — codesign column rename, REST fuzzer per-scan dedup, Kerberos RFC 4120 TCP→UDP comment, DOCX exception logging with stack trace, SOURCE algo-hint granularity (RSA/AES variants preserved), rate-limit idle-bucket eviction, job target 422 validation, sensor-push UUID re-validation, SSRF TOCTOU accepted-risk doc, sensor CLI UUID guard, SIEM SSRF guard + CEF space escaping, console enroll single-session (no race), auth token sessionStorage + CSP header, HTML cover-page layout fix — v5.8 Phases 130–132
- ✓ SNMP fingerprinting — opt-in `[hw]` extras (pysnmp>=7.1.0,<8 + sysdescrparser); 3-OID probe per target (sysDescr/sysName/sysObjectID); dual-path vendor parsing; 4 HardwareDevice ORM columns; Cisco IOS Net-SNMP chaos lab container (port 20223/udp); CBOM quirk:hw-snmp-oid property; snmp_meta.py 90-day staleness gate — v5.8 Phase 133
- ✓ CBOM DEVICE/FIRMWARE hierarchy — DEVICE parent component + FIRMWARE children via Component.components; HardwareComponent Pydantic schema on /api/scan/latest; dashboard CBOM tab HardwareInventory with distinct DEVICE/FIRMWARE Badge rows — v5.8 Phase 134
- ✓ B-01 distributed path fix — merge/scan.py hw_devices_for_cbom dict now projects all 4 SNMP fields; quirk:hw-snmp-oid emitted on distributed/merge path — v5.8 post-audit fix (6eb512e)

**v5.9 Documentation Audit & Living Docs System — SHIPPED 2026-07-30**
- ✓ Core docs refresh — README v5.8.0 title/What's New/feature list, CHANGELOG [5.7.0]/[5.8.0] entries, getting-started.md Optional Hardware Scanning `[hw]` section, architecture.md §12 Hardware Scanning (signal chain, SNMP, CBOM hierarchy) — CORE-01/02/03, v5.9 Phase 135
- ✓ Operators guide hardware section — `docs/operators-guide.md` §9 (SNMP enable, CNSA 2.0 tiers, crypto-bridge) cross-checked verbatim against `hardware_tier.py`/`scan.py` source constants — OPS-01/02/03, v5.9 Phase 136
- ✓ Consultant + admin documentation — `docs/report-interpretation.md` §10 Hardware Inventory; new `docs/admin-guide.md` (console deploy, sensor enrollment, auth lifecycle, SNMP setup) — OPS-04/ADMIN-01/02/03, v5.9 Phase 137
- ✓ Chaos-lab hwcompat profile documented (§3.22) + living-docs governance — `CLAUDE.md` gains a mandatory Per-Phase Documentation Checklist and a Milestone-Boundary Doc Review Template — LAB-01/02/LIVE-01/02/03, v5.9 Phase 138
- ✓ Gap-closure self-test — audit found and closed 2 real defects via inserted phases: CORE-04 (architecture.md §12 CNSA 2.0 tier severity had shipped inverted vs. `hardware_tier.py` and operators-guide.md; Phase 138.1) and LIVE-03 (2 Obsidian vault guides stale vs. their `docs/` sources, re-synced with content-diff verification not just mtime; Phase 138.2) — proof the new CLAUDE.md governance machinery works, since 138.1/138.2 themselves followed it (UAT-SERIES.md updates, vault sync)

**v5.10 Hardware Lifecycle Depth — SHIPPED 2026-08-03**
- ✓ SNMPv3 auth (auth+priv) support, alongside existing v5.8 SNMPv2c — Phase 139
- ✓ `upstream_mitigated` SNMP-confirmed bridge detection (promotes from conservative `partial_only`) — Phase 140, evidence scoped to the specific gateway↔backend pair (CR-01 hardened post-review)
- ✓ OT/ICS fingerprinting (Modbus/BACnet) — Phase 141, required 2 gap-closure rounds (inner gate + outer SSH-gating bug) before genuinely end-to-end
- ✓ Firmware CVE correlation against fingerprinted hardware/firmware versions — Phase 142, advisory-only
- ✓ Dashboard & UX tail: persistent scan-date badge, scoped trusted-targets allowlist, Authenticode code-signing for the Windows sensor — Phase 143 (signing CI mechanism only; awaiting production cert)

**v5.11 Discovery at Scale + Backlog Drain — SHIPPED 2026-08-11**
- ✓ Large (>1024-host) range scans reachable end-to-end from the dashboard job-creation endpoint — both hard-reject gates relaxed in the same phase as the chunking that replaces them (DISC-01) — Phase 144
- ✓ Per-batch failure isolation: one unresponsive batch no longer fails the whole discovery job (DISC-02) — Phase 144
- ✓ TCP-SYN/ACK liveness pre-pass (not ICMP) skipping dead hosts while still counting them, with explicit SYN→connect privilege-fallback detection (DISC-03) — Phase 145
- ✓ Incremental discovery progress (batch N of M / hosts checked) on the dashboard via the existing poll loop (DISC-04) — Phase 146
- ✓ Discovery timeout and `-T` timing scaled to each batch's own size, replacing the hardcoded 300s (DISC-05) — Phase 146
- ✓ CLI `--discovery nmap` and dashboard converge on one shared chunked-discovery call site, locked by an AST regression test (DISC-06) — Phase 146
- ✓ Undetermined (unreachable/filtered) host counts disclosed across CLI markdown, HTML, DOCX and terminal summary (DISC-07) — Phase 146
- ✓ `--resume-scan-id` continuation fingerprints OT-only hosts even when the SSH stage was already checkpointed complete (DRAIN-01) — Phase 147
- ✓ BACnet vendor-ID + model-family resolution making the Johnson Controls / Facility Explorer CVE entry reachable (DRAIN-02) — Phase 147
- ✓ 2026-05-27 audit ledger reconciled to zero undecided/stale rows with verified commit citations; port-aware default CORS allowlist (DRAIN-03) — Phase 147
- ✓ STATE.md deferred human-UAT ledger re-triaged with dated dispositions (DRAIN-04) — Phase 147

**v5.14 Hardware Lifecycle Tail — Fleet Coverage & Forecasting — SHIPPED 2026-08-19**
- ✓ HWLC-16/18: `hardware_drift_events` calendar-cutoff retention sweep + hedged, catalog-cited
  12-month EOL/tier forecast narrative in every report format, structurally isolated from scoring
  — Phase 157
- ✓ HWLC-15: Sensor-scanned segments reach the console's drift history identically to
  console-direct scans, via `PushEnvelope.hardware_devices` and a new shared
  `persist_and_reconcile()` chokepoint — Phase 158
- ✓ HWLC-13: Lightweight `--check-in` re-probe of already-known devices only (never a `--profile`
  value), badged (not filtered) on drift surfaces, excluded from scored comparisons by
  construction — Phase 159
- ✓ HWLC-17: Vendor-level PQC-status trend tracking (catalog-level, cross-device/cross-vendor) via
  a new `vendor_pqc_trend_events` table — Phase 160, the least-precedented item in the milestone

**v5.13 Continuous Hardware Lifecycle Monitoring — SHIPPED 2026-08-15**
- ✓ Stable device re-identification — SSH host-key fingerprint secondary match key with explicit low-confidence fallback to host:port, surviving DHCP/re-IP between engagements — Phase 154
- ✓ Failed-probe-safe hardware state — per-device latest-successful-row projection at all four read sites (dashboard, CBOM merge, CLI/PDF/DOCX reports); a failed re-probe never erases last-known-good data — Phase 154
- ✓ Configurable hardware history retention (`hardware_history_retention_days`, default 180) bounding per-device storage growth — Phase 154
- ✓ Drift reconciliation engine — two-scan diff across CNSA 2.0 tier, PQC/bridge-mitigation status, EOL/EOS proximity, and CVE set, each a distinct N-of-M-confirmed event type persisted to `hardware_drift_events` — Phase 155
- ✓ Curated EOL/EOS catalog (`hardware_eol.py`, 365-day staleness gate, 4th instance of the pattern) populating the `HardwareDevice.eol_date` column dormant since Phase 127 — Phase 155
- ✓ Dashboard + report "what changed since last scan" surfacing — `GET /api/hardware/drift`, `CompareResponse.hardware_drift`, `LifecycleEventList` on `/hardware`/`/compare`, HTML/DOCX "Recent Lifecycle Changes" sections — structurally distinct from scored findings, zero `SCORE_WEIGHTS` references, machine-enforced — Phase 156
- ✓ OT/ICS recurring-rescan safety rail — explicit `enable_recurring_otics` opt-in + hardcoded 168-hour cadence floor enforced at the sole scheduler dispatch chokepoint; `/gsd-secure-phase 156` SECURED 19/19 threats — Phase 156

- ✓ Fuzzing safety rails — `--fuzz` on non-TTY stdin and `--fuzz-budget` > 500 both hard-abort at argparse time with coded FUZZ-001/FUZZ-002 errors and exit 2, before any config load; documented ceiling tied to the enforced constant by a drift gate proven to fail on perturbation — Phase 172 (SAFE-01, SAFE-02)
- ✓ Disclosure safety on spec-parse failure — real URL-component redaction (`_redact_url_preview`) replaces truncation-only, with its misleadingly-named non-URL twin renamed `_truncate_preview` — Phase 172 (SAFE-03)
- ✓ Honest run-stats for skipped phases — `_PHASE_SKIPPED` sentinel omits `timings_sec` keys for the 19 scanner phases that never ran, with an inversion guard proving ran-but-empty phases keep theirs — Phase 173 (SCOPE-02)
- ✓ Missing-extra advisories for broker/smime/adcs — broker's gate now consults all three availability flags instead of SSLYZE alone; smime and adcs gained their first wiring, closing a silent exit-0 gap the existing source-grep tests were blind to — Phase 173 (SCOPE-03)
- ✓ Dashboard scores track their own scan's calibration — `GET /api/scans` scores each session under its stored profile instead of defaulting every row to "balanced" — Phase 174 (DASH-06)
- ✓ Dashboard empty state and sidebar order locked — empty-DB contract re-probed and guarded; the 14-item sidebar order derived live and locked bidirectionally to its documentation — Phase 174 (DASH-07, DASH-08)
- ✓ UAT corpus case-defect correction — twelve cases whose own criteria were wrong against correct product behaviour corrected with zero product code changed, each independently re-confirmed by live execution first, two left honestly DEFERRED, plus `UAT-94-09` added as the first redaction-regression detector (falsifiability proven) — Phase 175 (CASEFIX-01..05)
- ✓ Chaos-lab re-run carries true outcomes — all 13 lab-down cases re-executed with the lab up (33 containers, 18 ports verified), final tally 10 PASS / 3 FAIL / 0 GAP, every genuine defect explicitly triaged; surfaced `TRIAGE-176-03`, a live scanner bug degrading every SSH scan to a banner grab — Phase 176 (LABRUN-01)
- ✓ `UAT-1-02` false-FAIL root-caused — `uat_runner.py:154` gated PASS on `'4.2.0' in ver or 'quirk' in ver.lower()`, both disjuncts unsatisfiable against `QU.I.R.K. v5.15.0`; fixed under a narrow lift with a shape-pinning regression test — Phase 176 (LABRUN-02)

**v5.21 Dashboard Parity & Exposure Capability (Phases 191–195, shipped 2026-09-10)**
- ✓ SPKI SHA-256 fingerprint persisted on `CryptoEndpoint` across every scan path including sensor push/merge, with a round-trip integration test guarding the v5.8 B-01 silent-drop recurrence — Phase 191 (SPKI-01)
- ✓ Key-reuse detection via `GROUP BY`-derived clusters (no denormalized boolean), framed as remediation leverage ("one re-key closes N findings") on CLI/HTML/DOCX — Phase 191 (SPKI-02)
- ✓ Effective-config visibility — auth-gated `GET /api/config/effective` with fail-closed credential redaction, provenance badges, preview ≡ submit guaranteed by shared `build_job_config_dict` path — Phase 192 (PARITY-01)
- ✓ Structured per-phase skip records (`ScanPhaseRecord`) with 5 distinguishable reasons; Scan Coverage disclosure on dashboard chips + CLI/HTML/DOCX — a scan that assessed nothing in a domain says so — Phase 192 (OBS-01, OBS-02)
- ✓ All 25 connectors enable/configure/credential from the dashboard behind two-source run-time availability probes with 422 server-side re-check — Phase 193 (PARITY-02)
- ✓ In-memory-only credential path — env-var injection at `Popen` time, never in `ScanJob`/job YAML/logs, sentinel-guard-tested — Phase 193 (PARITY-03)
- ✓ Advanced scan-behavior fields (TLS ports, tls_enum_mode, SNI, timeouts/retry, data_classification) as delta-only overlays merged last, one recorded precedence rule, 422 at submit AND preview — Phase 194 (PARITY-04)
- ✓ Executive Verdict default-on — cherry-pick of `f05e7dc7` only, flag-gate removed, consumes `rating`/`rating_cap_reason` from the API with an honest-absence card — Phase 194 (VERDICT-01)
- ✓ Phantom-cert fix — `_is_real_cert_endpoint()` single shared server-side filter; certificates view + `/print` PDF show only real certificates with honest empty states and an excluded-count disclosure — Phase 194 (DASH-09)
- ✓ Reachability-source spike as a hard go/no-go gate BEFORE rendering was planned — DECISION: DEFERRED, Tier B parked as 999.107 — Phase 195 (MAP-01)
- ✓ Zero-fabrication Quantum Exposure Map — key-reuse clusters + `upstream_mitigated`-only hardware-bridge chains, per-edge evidence, explicit "no path data" empty state, zero inferred edges — Phase 195 (MAP-02)
- ✓ Exposure-map score firewall machine-enforced — dedicated `test_exposure_map_score_guard.py` with AST-walk import guard and a negative control proving it can fail — Phase 195 (MAP-03)

**v5.24 UAT Coverage Drain milestone (Phases 203–209 incl. 207.1)** — development complete
2026-09-27, audit `tech_debt`, untagged by design
- ✓ Vendor catalog claims re-verified by hand, not just re-dated — 5 of 5 claims checked were WRONG in
  both directions, incl. Palo Alto's entry being INVERTED (PAN-OS strips PQC groups and drops PQC-only
  sessions; it is a downgrade point, not a capable device) — Phase 203 (STALE-01)
- ✓ `hw_cve.py` 6/6 rows re-verified against the live NVD API — Phase 203 (STALE-02)
- ✓ Gap worklist derives itself and is gated; regenerates byte-identically — Phase 204 (COV-01/02/03)
- ✓ OBSOLETE retirements adjudicated, not rubber-stamped — 2 of 3 accepted, `UAT-47-04` corrected to
  GAP instead of retired — Phase 204 (COV-09)
- ✓ Citation guard hardened; its own stated premise falsified during execution and the requirement
  closed on re-measurement instead — Phase 205 (GUARD-01)
- ✓ vitest substitute-execution leg proven NON-VACUOUS inside the gating job and red-proved in CI —
  Phase 205 (GUARD-02)
- ⚠ Dashboard UI coverage drained to **27 of 28** — SC#1 recorded NOT MET AS WRITTEN; sole remainder
  `UAT-7-12` is an accepted product-absence FAIL (`certificates.tsx` has no sort state, no column
  handler, no table library, so there is no behaviour to assert) — Phase 206 + 207.1 (COV-04, PARTIAL)
- ✓ Real browser tier where jsdom structurally cannot reach — Playwright harness, subprocess uvicorn on
  a real port, DB seeder, SPA-mount guard, in a deliberately NON-GATING `Browser E2E` job — Phase 207
  (COV-05), Phase 207.1 (COV-10)
- ✓ Every browser conversion red-proved by a paired control that omits the triggering interaction,
  rather than merely observed passing — Phases 207/207.1
- ✓ `UAT-7-23` closed at 6 of 6, its sixth criterion ("transition is smooth") discharged by an operator
  HUMAN-UAT verdict because it has no mechanical referent — routed rather than dropped or mechanized
  into a proxy — Phase 207.1 (COV-10)
- ✓ Jira SSRF guard proved to fire BEFORE construction; hygiene/identity-trust subscores asserted in
  isolation — Phase 208 (COV-06, COV-08)
- ✓ Score-decomposition table asserted at render-output level in HTML; the Playwright PDF leg costed
  and handed onward rather than faked — Phase 208 (COV-07, adjusted)
- ✓ Two carried doc corrections landed — Phase 208 (DOC-01, DOC-02)
- ✓ Report artifacts finally reachable from the dashboard — auth-gated read-only route whose
  containment guard never joins client input into a path at all, only a server-side filename template,
  with enum membership as the routing rule; reachability confirmed into the committed JS bundle —
  Phase 209 (DELIV-01, DELIV-02)

**SaaS Platform (Future Milestone)**
- [ ] Multi-tenant architecture design
- [ ] Scan job queue (Celery + Redis or similar)
- [ ] User auth and org management
- [ ] Cloud deployment (Docker Compose → Kubernetes)
- [ ] Hosted reporting and CBOM storage

### Active

v5.36 Lab Truth: see `## Current Milestone` and `.planning/REQUIREMENTS.md`.

(The v5.29 list that stood here was stale through v5.30–v5.32; each milestone's outcome is in its
`## Previous Milestone` section.)

The v5.27-era paragraph below is kept as history; the open items it names now live in
`.planning/LEDGER.md`.

Deferred, owned by HORIZON ledger rows rather than by this milestone: `999.120` P2b (P1,
operator-reserved, v5.28 anchor), `999.118` a11y design calls, `999.119` CI/lab hygiene, `999.104`,
`999.110`, `999.107`, `999.105`, `999.112`, and the pending todos. The v5.24-era list that stood here
was stale: `release.yml` was fixed 2026-09-13, the vitest flake was closed in Phase 220, and UAT-7-21
is owned by 999.118.

Standing carry-forward, unchanged by v5.24:

- [ ] **Phase 158 human-UAT** — 2 deferred visual scenarios (`/hardware` and `/compare` rendering of
      sensor-pushed devices); code-level criteria independently satisfied, opportunistic only.
- [ ] **UAT-143-03 Windows Authenticode** — engineering-complete and proven by the v5.15.0 release;
      blocked solely on procuring a production signing certificate.

Resolved by v5.15 and the review remediation (no longer active): RVW-001 (every endpoint persisted
twice), RVW-002 (dashboard's divergent finding engine — TLS cert findings converged with a parity
test), RVW-003 (scan sessions had no stored identity), RVW-004/RVW-013/RVW-016 (v5.13/v5.14 declared
shipped but never released — one defect, not three), RVW-005 (CI red on `main` — root cause was 32
unpushed commits, not a trigger fault), RVW-017 (31 test files sharing one in-memory database),
RVW-022 (`quirk compliance cmvp refresh` corrupting the compliance cache). Plus the whole v5.15
requirement set: HWLC-14, HWLC-19, HWLC-20, DISC-08.


### Out of Scope (v1)

| Feature | Reason |
|---------|--------|
| S/MIME message-content scanning | Email *transport* TLS shipped in v4.4; S/MIME *content* (signed/encrypted email at rest) remains out of scope — agentless model cannot inspect mailbox content |
| Windows AD CS live connector | Complex Kerberos/NTLM auth; stub remains, deferred to v2 |
| Network traffic capture (Zeek/Wireshark) | Requires passive tap; out of scope for agentless model |
| OpenVAS / Nessus integration | Full vuln scanner; different scope, heavy dependency |
| Mobile app | Web-first; SaaS phase determines mobile need |
| Real-time continuous monitoring | SaaS milestone, not v1 |

## Previous Milestone: v5.16 Review Drain & Gate Integrity — SHIPPED 2026-08-28

**Goal:** Close every open finding from the 2026-08-24 third-party functional review, so QUIRK's
own gating documents, accessibility baseline and first-run path are as trustworthy as the scan
pipeline v5.15 fixed.

**Target features:**

- **First-run correctness (RVW-021)** — the dashboard empty state instructs `quirk scan --targets`,
  a command that does not exist; `--targets` prefix-matches `--targets-file` and raises an uncaught
  `FileNotFoundError`. Fix the instructed command, correct `docs/chaos-lab.md:676` and the six UAT
  step definitions, and make an unparseable target argument fail with a coded error (UX-02) rather
  than a traceback.
- **Accessibility triage (RVW-012)** — 291 violations are permanently baselined across all 11
  routes, 0 of 11 clean. The 3 `button-name` failures are screen-reader blockers and get fixed, not
  baselined. Record impact and WCAG level so acceptance is a decision rather than an accumulation.
  Re-key baselines off something stabler than axe's full CSS-selector path; pin
  `@axe-core/puppeteer` exactly instead of `^`.
- **Gate robustness (RVW-011, RVW-020)** — `npm run e2e:smoke` must pass on a developer machine
  (currently a 140s scan against a 120s budget). `uat_runner.py` moves to `defusedxml`; stdlib
  `ElementTree` is XXE-vulnerable by default, which is indefensible in a security product.
- **UAT record drain, full (RVW-008)** — all ~325 unmarked cases get a recorded result or an
  explicit deferral naming a substitute test, per the UAT-33-03 model. Resolve the 3 duplicate case
  IDs (UAT-144-01/02/03). Largest item in the milestone; will span multiple phases.
- **Format unification (RVW-014)** — one requirement declaration format and one UAT result format
  for new documents. Sequenced *before* the RVW-008 drain, because a normalized format is what makes
  drain completeness mechanically checkable. Backfilling archives stays optional.
- **Traceability and docs (RVW-007, -009, -010, -015, -018, -019)** — `CHANGELOG.md` backfill for
  v5.9–v5.14; v4.7's dead archive link; tests for the four requirements that have none (DEBT-02,
  GAP-02, QRAMM-08, QRAMM-09) plus five annotations; status headers on five archive documents;
  16 pre-archive path references; GAUGE-01/02/03 annotation.
- **Catalog runbook (RVW-006 remainder)** — add the CMVP, error-codes and SNMP-contract catalogs to
  CLAUDE.md's Staleness Review Cadence so the runbook matches `python-staleness.yml`.
- **Phase 163 UAT tail** — resuming an already-complete scan re-appends `discovery`/`inventory`/
  `reports` checkpoint rows instead of short-circuiting; `--list-resumable` shows a blank Target for
  `--targets-file` runs.

**Explicitly out of scope:**

- **RVW-002's wholesale `findings_evaluator` merge.** TLS certificate findings already converged
  with a cross-surface parity test in v5.15; what remains is a design-judgment refactor, not a
  review finding.
- **SaaS multi-tenancy** — still parked, unchanged since v5.4, no business-model signal.

**Key context:**

- **Cadence.** This is the ops milestone the 2:1 capability/ops ratio has owed since v5.12
  (2026-08-14). v5.13, v5.14 and v5.15 were all capability or capability-drain cycles.
- **Baseline is healthy going in.** All three CI workflows green on `main`, `v5.15.0` published to
  PyPI with a Windows asset attached, nothing unpushed, working tree clean.
- **Local `pytest -q` has nine pre-existing failures, not two.** Phase 162 established
  `test_verify_phase_gates`'s two as macOS-only (subprocess SIGSEGV, not git-specific) with Linux CI
  green. Phase 165 re-measured at close and found **nine**: those two, plus five in
  `test_target_cli.py` and one consequent `test_skip_registry` failure. The five are
  *order-dependent* — all nine tests in the file pass in isolation at both the pre- and post-phase
  commits, but fail inside the full suite, so something earlier in the run mutates parser/CLI state.
  Verified identical at pre-phase commit `89894e8` in a throwaway worktree, so none are regressions.
  This is squarely Phase 166's GATE-03 ("a full macOS pytest run stops crashing subprocess-based CLI
  tests") — the ordering bug is the concrete lead. To distinguish a real regression from this
  baseline, diff the failure list against a pre-phase worktree; do not assume the set is still two.
- **Phase 165 corrected this milestone's own "291 violations" premise.** RVW-012's number was
  restated without re-measuring. Live measurement found **81**; after token-layer contrast fixes,
  **1** remains (accepted, justified). The 291→81 gap is pure staleness — 72% were already phantoms.
  **Corrected 2026-09-01 against `165-VERIFICATION.md`:** *two* of the three `button-name`
  screen-reader blockers were phantoms (stale baselines predating existing `aria-label`s on
  `findings.tsx`/`cbom.tsx`), not all three. The third, `ScanSelector.tsx:33`, was genuinely
  unlabelled and was fixed in this milestone (`fbb478e`, `aria-label="Select scan"`) on
  structural/textual merit rather than live axe evidence. Direct empirical input to Phase 170's
  record-drift work.
- **UAT-143-03 (Windows Authenticode)** is engineering-complete. The v5.15.0 release proved the
  mechanism end to end — the ephemeral-cert self-test passed and the production-signing step skipped
  cleanly as designed. The sole remaining blocker is procuring a real signing certificate, which is
  a purchasing decision. Re-triage at v5.16 close.
- **HORIZON.md** gets its rationale-log entry for this milestone plus the forward-outlook sketch it
  has owed since 2026-08-11, covering what follows v5.16.

Phase numbering continues at **164** (v5.15 ended at 163).


## Previous Milestone: v5.15 Lifecycle Tail Drain — SHIPPED 2026-08-26

**Delivered:** Closed the hardware-lifecycle backlog tail and the discovery-checkpoint gap, and
cut the first published release since 5.12.0.

- **HWLC-14** — opt-in email/webhook notification on device tier-crossing and EOL/EOS events,
  through the existing Phase 101 fan-out. Never-raising advisory hook; a notification failure
  cannot fail a scan.
- **HWLC-19** — vendor PQC-status trend data given its first consumer: a `/hardware` dashboard
  section plus CLI, HTML and DOCX report sections, advisory-only and machine-guarded.
- **HWLC-20** — `quirk schedule add --check-in` puts HWLC-13's lightweight re-probe on a cadence.
  Uncovered and fixed **SCHED-02**, a three-month-old defect where every CLI-created schedule
  without an explicit profile died at argparse and was logged "failed" with no reason.
- **DISC-08** — batch-granular discovery resume. The roadmap assumed this layer existed; it did
  not, and the phase built it. A /16 interrupted at batch 60 of 64 now re-probes ~4,000 hosts on
  resume rather than ~65,000.

**Release integrity (RVW-004 closed):** `pyproject.toml` moved 5.12.0 → 5.15.0 and the tag is
three-component (`v5.15.0`). v5.13/v5.14 were never published because their two-component tags
missed `release.yml`'s old `v*.*.*` glob; that trigger is now `v[0-9]*`.

**Process note worth carrying forward:** Phase 163's blocking human-verify checkpoint caught a
defect that every automated criterion passed over — resumed scans silently under-reported swept
coverage while reporting the correct endpoint count. The criterion was right in intent ("zero
silently dropped hosts") and wrong in scope ("host/port inventory count"). Human UAT gates earn
their cost.

## Previous Milestone: v5.14 Hardware Lifecycle Tail — Fleet Coverage & Forecasting — SHIPPED 2026-08-19

**Delivered:** Closed the sensor-fleet drift gap left open by v5.13 and rounded out lifecycle
monitoring with a low-cost check-in scan mode and catalog-level PQC trend forecasting. 4 phases
(157–160), 16 plans, 5/5 HWLC requirements satisfied. Milestone audit
(`.planning/milestones/v5.14-MILESTONE-AUDIT.md`) scored `tech_debt` — 5/5 requirements satisfied,
0 blockers, cross-phase integration independently re-verified end-to-end (the shared
`persist_and_reconcile()` chokepoint all 3 later phases converge on was traced through every
call site with correct ordering and fault isolation). Every phase closed via a code-review→
fix→re-review cycle; Phase 158's cycle closed a BLOCKER-severity session-rollback bug, Phase 159's
closed a BLOCKER where the React dashboard silently dropped a field the backend already
serialized, and Phase 160's research caught a design flaw (single-host confirmation-gate
domination) before implementation ever touched it. Non-blocking tech debt carried forward: 2
deferred human-UAT scenarios from Phase 158 (`/hardware`/`/compare` visual rendering, never
functionally in doubt — code-level criteria independently satisfied), and `GET /api/hardware/
vendor-trends`' presentation layer is explicitly unwired by locked scope (backend/API fully
shipped; report/dashboard surfacing deferred to a future phase). Awaiting next milestone via
`/gsd:new-milestone`.

## Previous Milestone: v5.13 Continuous Hardware Lifecycle Monitoring — SHIPPED 2026-08-15

**Delivered:** v5.10's point-in-time hardware fingerprinting now tracks lifecycle change over
time. A stable SSH host-key-fingerprint secondary match key survives DHCP/re-IP, failed re-probes
never erase last-known-good state, and a two-scan drift-reconciliation engine surfaces CNSA 2.0
tier crossings, PQC/bridge-mitigation shifts, EOL/EOS proximity, and CVE deltas as four distinct,
N-of-M-confirmed event types — visible on the dashboard (`/hardware`, `/compare`) and in HTML/DOCX
reports as structurally separate advisory content (zero `SCORE_WEIGHTS` references, machine-
enforced). Recurring OT/ICS (Modbus/BACnet) re-probing is now opt-in with a hardcoded 168-hour
cadence floor, closed by an independent `/gsd-secure-phase` review (19/19 threats, 0 high-severity
findings). 3 phases (154–156), 17 plans, 12/12 HWLC requirements satisfied. Milestone audit
(`.planning/v5.13-MILESTONE-AUDIT.md`) scored `passed` — 12/12 requirements, cross-phase
integration independently re-verified end-to-end (identity/probe-status work → drift engine →
dashboard/report surfacing → OT/ICS scanner gating), 0 blockers. Minor non-blocking tech debt:
`hardware_drift_events` has no retention policy (unlike `HardwareDevice`, backlog candidate).
Full record: `.planning/milestones/v5.13-ROADMAP.md`.

**Original goal:** Extend v5.10's hardware-fingerprinting foundation (`HardwareDevice` table,
`hw_cve.py`, CNSA 2.0 tier assignment) from a point-in-time scan into ongoing lifecycle
tracking — detecting drift in firmware/EOL/vendor-PQC-status over time and alerting when a
device crosses a CNSA 2.0 tier boundary.

**Target features:** TBD — this milestone opens with a research pass before requirements are
scoped, per HORIZON.md's flagged open question.

**Why this shape (PM review 2026-08-14):** the last substantial unbuilt backlog theme, deferred
since v5.10 as "needs its own research pass" — restores the 2:1 capability/ops cadence after
v5.12's ops cycle. The open question (new scanner surface vs. scheduling/diffing layer over
existing data) changes this milestone's size by roughly 3x, so it must be answered before
requirements can be scoped, not guessed at.

**Explicitly out of scope (carried from HORIZON.md):** SaaS multi-tenancy (still parked, no
business-model signal).

**Progress:** Phase 154 (Identity & Data-Model Foundation) complete 2026-08-14 — HWLC-01/02/03
validated. `HardwareDevice` now carries a stable SSH host-key-fingerprint secondary match key
(with explicit low-confidence fallback to host:port), a truthful `probe_status` distinguishing
a failed re-probe from an honestly-unrecognized vendor, a genuine per-device latest-successful-row
projection at all four read sites (dashboard, CBOM merge, CLI/PDF/DOCX reports) so a failing
probe never erases a device's last-known-good state, and a configurable opportunistic retention
purge (`hardware_history_retention_days`, default 180) bounding per-device history growth. This
is the blocking foundation Phases 155 (drift detection) and 156 (reporting) build on.

**Phase 155 (Drift Detection + EOL Tracking) complete 2026-08-14** — HWLC-04/05/06/07/08/09
validated. Two-scan reconciliation now surfaces CNSA 2.0 tier crossings, bridge/upstream-mitigation
status shifts, CVE-set deltas, and EOL/EOS state changes as four distinct, N-of-M-confirmed,
deduplicated event types persisted to `hardware_drift_events`; a new curated EOL/EOS catalog
(`hardware_eol.py`, 4th staleness-gated instance) finally populates the previously-dormant
`HardwareDevice.eol_date` column. Advisory-only — zero scoring-visible effect, machine-enforced.

**Phase 156 (Reporting & OT/ICS Safety) complete 2026-08-15** — HWLC-10/11/12 validated, the
milestone's final phase. `GET /api/hardware/drift` + a `CompareResponse.hardware_drift` block
surface "what changed since last scan" on `/hardware` and `/compare`, and in HTML/DOCX reports,
via a structurally and visually separate `LifecycleEventList` component (no `RegressionAlertChip`
reuse, no shared hue with the tier/PQC/confidence badges, an always-visible advisory caption in
every rendered format — human-verified live against a running dashboard in both themes).
Recurring OT/ICS (Modbus/BACnet) re-probing now requires an explicit `ConnectorsCfg` opt-in and
is bounded by a hardcoded 168-hour cadence floor derived from the true minimum cron gap (not the
average), enforced as a hard dispatch-time strip-and-continue gate with a write-time advisory
(never a 422 — a one-off manual scan stays unaffected). `/gsd-secure-phase 156` ran independently
and returned SECURED: 19/19 threats closed, all four D-23 threat surfaces verified against real
code and passing tests. All 3 phases (154, 155, 156) of v5.13 are now complete — 17/17 plans,
12/12 HWLC requirements satisfied. Ready for `/gsd-complete-milestone`.

---

## Previous Milestone: v5.12 Release & Verification Integrity — SHIPPED 2026-08-14

**Goal:** Make QU.I.R.K.'s own signals trustworthy again — cutting a tag produces a complete,
verified artifact set without supervision; a phase cannot be marked complete while its
verification artifacts are missing; and a green test suite means something.

**Shipped:** 6 phases (148–153), 36 plans, 14/14 requirements. Version 5.12.0 — real tag cut,
pushed, PyPI published, Windows operator zip attached to the GitHub Release. Release pipeline
repair + tag-hygiene guard proven live (148); ~102 pre-existing test failures each explicitly
dispositioned, then a green `pytest -q` baseline held by a CI gate (149/150); a phase-completion
artifact gate (`scripts/verify_phase_gates.py` + `.githooks/pre-commit`, now installed and live
in this checkout) that blocks a phase close missing VERIFICATION.md/stale VALIDATION.md/missing
UAT-SERIES.md entry, plus a destructive-archive guard (151); the Phase 144 nmap timing-engine
artifact empirically settled — does not reproduce on a realistic segmented-network chaos lab
profile — and the interactive nmap-discovery default flipped to Yes (152); the real `v5.12.0`
tag cut and independently verified against live GitHub Actions and PyPI, including one real,
human-approved recovery from a silently-dropped tag-push event (153).

Milestone audit (`.planning/milestones/v5.12-MILESTONE-AUDIT.md`) scored `passed`. One real
integration gap was found and fixed during the audit itself: Phase 151's own VALIDATION.md docs
(and Phase 153's) had been left in their pre-execution draft state even though the underlying
work was genuinely done — because the pre-commit hook the phase built was never actually
installed in this working copy. Fixed, and `core.hooksPath` is now live going forward.

Full rationale: `.planning/HORIZON.md`. Archive: `.planning/milestones/v5.12-ROADMAP.md`.

---

## Previous Milestone: v5.11 Discovery at Scale + Backlog Drain — SHIPPED 2026-08-11

**Goal:** Make QU.I.R.K. able to scan large, sparse IP ranges from the dashboard's
nmap-discovery path — closing backlog item 999.90 — while draining the small debt
accumulated since v5.8/v5.10 (audit-ledger reconciliation, two small hardware bugs,
deferred-UAT re-triage) so it doesn't keep aging across milestones.

**Target features:**
- Chunked nmap discovery with partial-result tolerance (batch large ranges, don't fail
  the whole job on one slow batch)
- Cheap liveness pre-pass to filter sparse ranges before the expensive port sweep
- Visible per-batch discovery progress instead of binary pass/fail
- Timeout/parallelism scaled to actual batch size, not one hardcoded guess
- OT/ICS `--resume-scan-id` checkpoint gap fix
- CVE table BACnet key coverage decision
- 2026-05-27 audit ledger reconciliation (flip already-fixed rows, resolve WR-02/CD-03)
- Deferred human-UAT re-triage from the STATE.md Deferred Items table

**Key context:**
- Anchor is backlog item 999.90 (`.planning/backlog/999.90-nmap-discovery-chunking-large-ranges/IDEA.md`)
  — a real user-reported failure with a fail-fast stopgap already shipped (commit `9bfdd6e`),
  not yet a real capability fix.
  This closes the gap directly rather than continuing to reject large ranges.
- Backlog item 999.91 (Modbus Step4 gate) was independently confirmed already fixed by
  Phase 141's gap-closure rounds (141-08/141-09/141-11) — folder should be closed/removed,
  not carried forward.
  SaaS multi-tenancy stays PARKED (unchanged).
- Numbering continues from Phase 143. Source of truth for forward outlook: `.planning/HORIZON.md`
  (needs a revision pass at this milestone's close — it was last updated pre-v5.10-ship).

## Previous Milestone: v5.10 Hardware Lifecycle Depth — SHIPPED 2026-08-03

**Shipped (Phases 139–143, 36 plans, 23/23 requirements):** SNMPv3 auth+priv fingerprinting with a
v3→v2c→none fallback ladder and zero credential leakage (139); SNMP-confirmed bridge mitigation —
`partial_only` → `upstream_mitigated` only on real gateway-specific ARP evidence, never scored
(140); OT/ICS fingerprinting for Modbus/TCP + BACnet/IP, requiring two gap-closure rounds after
initial ship — an inner unsatisfiable-gate bug (141-08) and a deeper outer SSH-gating bug
(141-11) that silently skipped OT/ICS-only devices with zero SSH endpoints — both fixed and
live-validated together against the real chaos-lab containers (141); firmware CVE correlation,
advisory-only and staleness-gated (142); a dashboard/security tail — scan-date badge,
server-enforced trusted-targets allowlist, Windows Authenticode signing CI mechanism (secret-gated,
awaiting a production cert) — with dedicated `/gsd-secure-phase` reviews for both security-relevant
changes (143). Audit: tech_debt disposition, 0 blockers, integration clean (20/20). Full record:
`.planning/milestones/v5.10-ROADMAP.md`.

**Key decisions:** Continues the Hardware Compatibility & Lifecycle Remediation arc anchored in
v5.7/v5.8. Continuous hardware lifecycle monitoring stays deferred to v5.11+. Numbering continued
from Phase 138 (+ gap-closure 138.1/138.2) at **Phase 139**. The Phase 141 gap-closure history is a
notable case study: a live human-verify checkpoint caught a real defect (the outer SSH-gating bug)
that three rounds of plan-checker review focused on the narrower inner-gate fix had not surfaced.

## Previous Milestone: v5.8 Audit Closeout + SNMP Fingerprinting — SHIPPED 2026-06-18

**Shipped (Phases 130–134, 21 plans, tag `v5.8.0`):** Wave A drained 15 deferred audit rows across scanner quality (codesign rename, fuzzer dedup, Kerberos RFC comment, DOCX exception logging, SOURCE algo-hints), API/dashboard hardening (rate-limit eviction, target validation, sensor UUID guards, console enroll race, SIEM SSRF guard, CEF escaping), and frontend polish (sessionStorage + CSP, HTML cover-page fix). Wave B shipped SNMP fingerprinting as the third hardware detection signal (pysnmp 7, `[hw]` extras, sysdescrparser dual-path, Cisco IOS chaos lab container, CBOM quirk:hw-snmp-oid property, snmp_meta staleness gate) and the CBOM DEVICE/FIRMWARE hierarchy (DEVICE parent + FIRMWARE children, HardwareComponent schema, dashboard HardwareInventory). B-01 distributed SNMP field projection gap fixed before tag (6eb512e). Full record: `.planning/milestones/v5.8-ROADMAP.md`.

## Previous Milestone: v5.9 Documentation Audit & Living Docs System — SHIPPED 2026-07-30

**Shipped (Phases 135–138 + gap-closure phases 138.1, 138.2; 10 plans; 16/16 requirements):** Every top-level doc entry point (README, getting-started, architecture) now accurately reflects v5.4–v5.8's distributed architecture, SNMP/hardware fingerprinting, CNSA 2.0 tiers, and CBOM DEVICE/FIRMWARE hierarchy. `docs/operators-guide.md` gained a full §9 Hardware Scanning section cross-checked verbatim against source constants. A brand-new `docs/admin-guide.md` covers console deployment, sensor enrollment, auth lifecycle, and SNMP setup — closing the admin-facing gap the distributed architecture (v5.4+) had left undocumented. `docs/chaos-lab.md` documents the hwcompat SNMP profile, and `CLAUDE.md` now carries a mandatory Per-Phase Documentation Checklist + Milestone-Boundary Doc Review Template — permanent governance machinery, not a one-time doc sweep.

**Self-proving governance:** the first milestone audit found 2 real defects the phases had shipped — CORE-04 (architecture.md §12 had the CNSA 2.0 tier severity *inverted* relative to the shipping code and operators-guide.md) and LIVE-03 (2 Obsidian vault guides gone stale). Both were closed by inserted gap-closure phases (138.1, 138.2), and a re-audit independently re-verified both fixes end-to-end against source code, not just against the phases' own claims. 138.1 and 138.2 also demonstrated the new CLAUDE.md checklist actually gets followed by later phases (UAT-SERIES.md updates, vault re-sync), not just documented in principle.

**Audit:** tech_debt disposition — 16/16 requirements satisfied, integration clean, 0 blockers. Remaining debt is entirely deferred human-UAT prose/visual reviews (README rendering, admin-guide/report-interpretation readability, live sensor-enroll walkthrough) plus one missing SUMMARY.md artifact — no content gaps. Full record: `.planning/v5.9-MILESTONE-AUDIT.md`.

**Key decisions:** Numbering continued at Phase 136 (135 pre-existed). Docs-only milestone — zero code changes except the two gap-closure doc fixes. `.planning/REQUIREMENTS.md` ledger edits for gap-closure phases were applied on-disk only (not committed) per the Phase 120 `.planning/`-exclusion policy for the public repo.

## Previous Milestone: v5.6 Distributed Completion + Public Launch — SHIPPED 2026-06-12

**Shipped (Phases 117–122, version 5.6.0):** Production Windows `--onedir` frozen sensor binary + PowerShell Scheduled Task installer + GitHub Release asset (117–118); public-repo cutover — forensic git-history rewrite (12 path categories stripped, gitleaks 0/2652 commits), Actions SHA-pinning, SECURITY_CHECKLIST canonicalization, branch protection + `Windows Sensor Smoke` required CI check (119–120); port-scope discovery control — four-option GUI selector, nmap layer decoupled from 6-port hardcode, zero-result signal (121); 11-item tech-debt sweep from 2026-05-27 audit + version bump to 5.6.0 (122). Full record: `.planning/milestones/v5.6-ROADMAP.md`.

**Goal:** Ship the production Windows sensor binary that v5.5's spike sized, and take the repo public with enforced CI — finishing the cross-platform + launch story the distributed architecture (v5.4/v5.5) began.

**Key context:**
- Carry-forward drain (HORIZON priority) before the net-new Hardware Compatibility & Lifecycle Remediation capability (HWCOMPAT-01..06), which anchors v5.7.
- Numbering continues at **Phase 117**. Authenticode code-signing and HWCOMPAT are OUT of scope; SaaS stays parked. Research skipped — the one unknown (Windows freezing) was the v5.5 spike. Forward outlook: `.planning/HORIZON.md`.

## Previous Milestone: v5.5 Distributed Hardening + Stabilization — SHIPPED 2026-05-27

**Shipped (Phases 113–116, 11 plans, local tag `v5.5.0`):** per-sensor opaque Bearer-token auth + revocation (113), automatic merge on full sensor check-in via a failure-isolated BackgroundTask (114), a live-UAT stabilization sweep — idempotent enroll, importlib.resources cmvp packaging, scheduler arg fix with target preservation, phantom-row elimination + a weak-TLS segment-b lab target (115), and a GO-conditional Windows packaging PyInstaller spike (116). Audit PASSED-with-tech-debt: 13/13 requirements satisfied, 0 blockers, integration 12/12 + 3/3 E2E flows clean. Security audit added for 113 (threats_open 0). Code review caught + fixed real defects in 114/115/116 (inverted revoked-sensor filter, cron-loop crash, overbroad hardgate test). 2 human-UAT deferred (doc review, live windows-latest CI build). Full record: `.planning/MILESTONES.md` + `.planning/milestones/v5.5-ROADMAP.md`.

**Goal:** Harden the v5.4 distributed scanner into production shape — per-sensor authentication, automatic merge, and a clean re-runnable lab — while sweeping the defects the live distributed E2E surfaced. Honors the 2:1 stabilization breather that v5.4 deliberately deferred.

**Target features:**
- **Per-sensor token auth + revocation (TD-1):** replace the shared-token model with per-sensor tokens that can be individually revoked. The one net-new security surface in this milestone; reuses v5.3/v5.4 token-auth + delivery-audit primitives.
- **Automatic merge-trigger (106 D-06):** the console merges sensor results into one CBOM + one score without a manual `quirk sensor merge` — poll-on-full-check-in or equivalent trigger.
- **Live-UAT bug sweep (999.85–89):**
  - `quirk console enroll` idempotent so `lab.sh distributed e2e` is re-runnable without `down -v` (999.86)
  - `cmvp_cache.json` shipped in the installed package — no more "CMVP cache unavailable" on merge (999.87)
  - `quirk scheduler` stops passing unsupported `--output`/`--target` to `run_scan` (same class as the fixed sensor bug — scheduled scans may exit 2) (999.88)
  - Investigate/fix stray `scanned_at=None` / port-0 `email_scanner`/`broker_scanner` rows in the console DB after e2e (999.89)
  - Weak-crypto target in the distributed lab so the Phase 111 segment filter can be exercised E2E (999.85, testability)
- **Windows packaging — SPIKE ONLY (106 D-05):** one research/spike phase sizes the PyInstaller frozen-EXE + Windows Scheduled Task host effort and proves feasibility; the full build splits to v5.6 if it's deep. Caps the documented balloon risk.

**Key context:**
- **Public-repo cutover is OUT of scope** — repo stays private this milestone; `windows-sensor-smoke` stays non-blocking CI; enforcing it as a required status check is deferred until the public-repo launch decision is made separately (ops decision, 2026-05-26).
- **Full Windows frozen-binary build is OUT of scope** — gated on the spike outcome → v5.6 fast-follow if deep.
- **SaaS multi-tenancy stays PARKED** — unchanged from v5.4; gated on a business-model signal that does not yet exist.
- **Cadence:** v5.4 broke the 2:1 capability/ops rhythm deliberately; v5.5 is the owed stabilization/hardening breather. Numbering continues at **Phase 113**. Source of truth for forward outlook: `.planning/HORIZON.md`.
- **Live human-UAT keeps catching real bugs** that automated verification (which injected matching in-memory rows) missed — the entire 999.85–89 set came from the post-ship live distributed E2E. Treat live E2E as a first-class gate this milestone.
## Previous Milestone: v5.18 Migration Execution — SHIPPED 2026-09-03

**Goal:** Close the loop. QUIRK detects, scores, and produces a prioritized remediation roadmap —
then stops, and the client executes it elsewhere. v5.18 tracks remediation items to completion
across re-scans, showing movement against the roadmap rather than only against the score. Ships the
two unreleased milestones first.

**Phases:** 177–181. **Requirements:** 16. **Opened:** 2026-09-01.

**Why this, now:** honours the forward caveat recorded when v5.17 opened — three consecutive
inward-facing cycles had broken the 2:1 capability/ops ratio, and v5.17's close produced nothing
resembling the evidence density that would justify a fourth.

**Shaped by research, not opened on the sketch.** HORIZON framed the milestone as a 3x sizing
question. Re-measurement found 4-5x, and that the two readings are not two sizes of one feature:
ticketing readback delegates item identity to the client's tracker, which is the entire problem the
native reading must solve. A third option the sketch never named is the actual foundation.

**Two live defects became prerequisites,** both found while sizing and independently verified: the
trend report is structurally dead (10,069 live rows, 0 non-NULL severity, so every scan reports
0 new / 0 resolved), and cert-expiry findings mint a fresh Jira ticket daily because the "stable"
ticketing fingerprint interpolates the day count into its input.

**Locked at the boundary:** closure state is advisory-only and never feeds the readiness score
(ADVISORY-01), extending the machine-enforced `test_cve_score_guard.py` firewall rather than
amending it. Closure is machine-observed under a two-sided condition, never human-asserted;
`not_observed` is an honest third state; burndown is relative to a named target date, because
EO 14412 deadlines key establishment (2030-12-31) and signatures (2031-12-31) separately.

## v5.19 Outcome Record — Phase 184.4 (superseded as 'Current State' at the 2026-09-07 archive)

**v5.19 Phase 184.4 Rating Band Severity Floor — complete 2026-09-06 (SCORE-04, SCORE-05).** A scan
scoring >= 55 with one open CRITICAL finding used to halt report generation entirely, emitting zero
artifacts — a complete, successful scan that yielded nothing handable to a client. The readiness
band now carries a CRITICAL severity floor: any CRITICAL >= 1 caps the band to FAIR while leaving
the numeric score byte-identical, and a structured `rating_cap_reason` explains the cap on all six
render surfaces (HTML/PDF, CLI, DOCX, scorecard, intelligence JSON, React dashboard).

**The phase's real lesson is about duplicated producers, not about scoring.** The defect survived
~3.5 months as BACK-89 partly because TWO functions independently derived a band — `_rating()` in
scoring and `_score_band()` in the HTML renderer — while a third function, `_check_congruence()`,
asserted what bands were legal. Fixing the arithmetic in one place would have left the others free
to disagree again. So the fix collapsed the producers to one (`_score_band()` deleted outright,
thresholds moved into a stdlib-only `quirk/severity_bands.py` that both `intelligence` and
`reports` read), and then made the collapse durable with an AST gate that regenerates the set of
band-producing functions from source at every test run. That gate immediately found a fourth,
previously-undocumented scale nobody had listed (`quirk/notify/payload.py::_score_to_band()`) —
which is the argument for run-time derivation over a written list, made concrete.

**Verified live, not only in tests.** The operator re-ran the original chaos-lab reproduction on
2026-09-06: 86/100 — still above the EXCELLENT threshold of 85, so the floor demonstrably fired on
a real scan and every report artifact generated. Two things were found by that human pass that no
test caught: the `config-lab-core.yaml` example in `docs/chaos-lab.md` cannot load at all (missing
required `scan.concurrency` / `scan.ports_tls`, stale since those fields lost their defaults), and
the Severity Breakdown chart tooltip renders its series text dark-on-dark. Both are recorded as
durable backlog entries (999.93, 999.94) rather than prose, with the tooltip routed to Phase 185's
a11y work; neither was in scope here.

**Standing note:** PROJECT.md's `## Current Milestone` header still reads v5.18 while STATE.md
tracks v5.19 — pre-existing drift for a milestone-boundary pass to reconcile, not a phase-close
edit. Phases 184.2 and 184.3 completed between 184.1 and this entry without a PROJECT.md pass;
their detail lives in their own SUMMARY/VERIFICATION artifacts.

**v5.19 Phase 184.1 Coverage Metric Correctness — complete 2026-09-04 (SCORE-01).** `coverage_ratio` now counts every crypto-bearing protocol QUIRK successfully assessed, not the TLS+SSH share of endpoints, and the change is versioned via `confidence_formula_version` so a client can be told why a confidence number moved.

**The phase is most useful as a case study in where a metric change actually leaks.** It failed its first verification on SC-3: `compute_confidence()` returned the version marker correctly, but three independent allowlists — `reports/writer.py`'s compat dict, `ConfidenceData`'s Pydantic schema, and `executive.py`'s markdown — each dropped it before any client saw it. Every test passed throughout, because they asserted the function's return value rather than the emitted artifact. That also made `docs/report-interpretation.md`'s documented absence-means-pre-184.1 rule false against every report QUIRK shipped. Gap-closure plans 06/07 wired all three surfaces and moved the assertions onto written JSON, generated markdown, and the HTTP response body.

**The same defect class then surfaced twice more during close-out, both times found by a gate rather than by a person reading the diff.** The code review found CR-02: the executive summary's `Coverage:` caption still read "(TLS+SSH successful / total in-scope endpoints)" while its percentage came from the new ratio — a correct number under a false label, two lines from the bullet the gap-closure plan had just added. And the close gate itself turned out to be unable to match any decimal phase (`## Series \d+:` could not read `## Series 184.1:`), so no X.Y gap-closure phase could ever have satisfied it; fixing that exposed a second, opposite fail-open where a `184.1` series heading silently discharged phase `184`'s gate. Both are now covered by tests that read the real corpus.

**Standing note:** PROJECT.md's `## Current Milestone` header still reads v5.18 while STATE.md tracks v5.19 — pre-existing drift for a milestone-boundary pass to reconcile, not a phase-close edit.

**v5.17 Defect Drain — development complete and archived 2026-09-01.** All 5 phases (172–176),
28 plans plus 2 user-directed addenda, 16/16 requirements satisfied, 107 commits over five days.
All five phases carry a `NN-VERIFICATION.md`.

The milestone drained the defects v5.16's UAT corpus drain had surfaced. **Its scope was
re-measured from the ledger before opening rather than inherited:** v5.16's reported "32 product
FAILs" was a ledger tally, not a defect count — re-measurement found **18 genuine defects** (9
product bugs, 9 case/doc defects), 13 chaos-lab-down artifacts, and 1 spurious. That made it the
fourth headline count on this project to fail re-measurement.

**Shipped:** argparse-time refusal of `--fuzz` on a non-TTY and of `--fuzz-budget` over 500, plus
real URL-component redaction on spec-parsing failures (172); a `_PHASE_SKIPPED` sentinel so
`timings_sec` carries no key for phases that never ran, and missing-extra advisory wiring for
broker/smime/adcs (173); per-session calibration scoring on `GET /api/scans`, an empty-DB contract
guard, and a sidebar order locked bidirectionally to its docs (174); twelve UAT case-text
corrections with zero product code changed, plus a new redaction detector proven falsifiable
against a neutered module (175); and the 13 lab-down cases re-executed with the lab actually up,
final tally **10 PASS / 3 FAIL / 0 GAP** (176).

**The most valuable outcome was a bug nobody was looking for.** Phase 176's re-run blamed two
remaining GAPs on a missing `ssh-audit` binary. Installing it exposed `TRIAGE-176-03`:
`quirk/scanner/ssh_scanner.py` passed two positionals to a tool that takes one `host:port`, so
**every SSH scan since that integration shipped had silently degraded to a banner grab with
`ssh_audit_json` NULL**. A rubber-stamp re-run would have taken the PASS. Fixed with an
argv-asserting regression test the pre-existing mocks never had.

**Recurring lesson, now four milestones deep: the project's own records are the least reliable
input.** v5.17 falsified its own premises repeatedly — the inherited defect count, `SCOPE-01`'s
requirement text (its fix was built, shipped, live-verified, then reverted the same day once shown
to regress every real CLI config), Phase 176's success criterion ("no such literal exists in
`uat_runner.py`" — a `git show` proved it did), and plan 176-07's root cause (overturned by
176-08). Every one of these was caught by re-deriving rather than re-reading.

**Milestone audit** (`milestones/v5.17-MILESTONE-AUDIT.md`) initially scored `gaps_found` with two
gaps, both of which were the same thing: Phase 176 had no `176-VERIFICATION.md`, so no independent
verifier had re-derived its self-reported claims. Closed 2026-09-01 — `status: passed`, 15/15
must-haves, 0 overrides — and recorded as a Resolution Addendum that leaves the original findings
verbatim.

**Test baseline at close:** `1 failed, 3802 passed`. The sole failure is the pre-existing
`DEFER-172-01` `test_skip_registry` node.

**Carried forward:** `TRIAGE-176-01`/`TRIAGE-176-02` (two genuine lab-re-run defects, explicitly
triaged to ROADMAP.md's Backlog with evidence), two `UAT-6-08` case-text corrections,
`DEFER-172-01`, a11y route coverage for `/hardware` and `/compare` (same surface as the 2 pending
`158-HUMAN-UAT.md` scenarios — triage together), and Windows Authenticode signing, which is
engineering-complete and blocked on a certificate purchase. Eight deferred items total, re-triaged
2026-09-01 in STATE.md `## Deferred Items`.

**Still unreleased.** `pyproject.toml` remains `5.15.0`. v5.16 and v5.17 are both archived
untagged: a version bump alone fails `tests/test_version.py` without `pip install -e . --no-deps`,
and the local editable install is broken by a stale `__editable__.quirk-4.0.0.pth`. Since
`release.yml` now triggers on `v[0-9]*`, a wrong tag would fire a real release rather than
silently no-op — so tagging is blocked behind that toolchain repair, not laziness. **This is the
strongest candidate for v5.18's opening scope:** two milestones of user-visible fixes are sitting
on `main` unshipped.

**Next milestone:** not yet opened. `/gsd-new-milestone` will PM-review HORIZON.md and the
carry-forward table before scoping.

## v5.16 Outcome Record — development complete 2026-08-28, untagged

*(The v5.16 goal and target features, as scoped at open, are recorded separately above.)*

**v5.16 Review Drain & Gate Integrity — SHIPPED and archived 2026-08-28.** All 8 phases (164–171)
complete, 47 plans, 24/24 requirements satisfied, 187 commits over three days.

The milestone closed every open finding from the 2026-08-24 third-party functional review. Its
headline outcome: **QUIRK's own release-gate document went from 325 unrecorded cases to zero
undispositioned across all 666**, held there by a standing CI gate
(`tests/test_uat_zero_undispositioned_gate.py`) that was proven load-bearing by mutating a scratch
corpus and confirming it names the offending case by ID and line.

**The substantive deliverable is the honest record, not the green gate:** 32 recorded FAIL dispositions — **18 of them genuine product defects**, 13 chaos-lab-down artifacts from a sweep that was required not to start the lab, and 1 spurious (its observed output matched the expectation) — plus 57 honest coverage GAPs FAILs
and 57 named coverage GAPs, each stating what would be needed to close it. `docs/uat-coverage-gaps.md`
is the worklist; the FAILs are enumerated with command/expected/observed evidence in the Phase
168/169 summaries. A corpus reading 100% PASS would have been worth nothing.

A CRITICAL security finding surfaced and was fixed mid-milestone: **CR-01**, an evidence-newline
injection in `scripts/uat_disposition_apply.py` that could splice a fabricated, fully-`[x] PASS` UAT
case into the gating document past all three guards simultaneously — the zero-undispositioned gate
saw a PASS, heading/result parity was preserved, and the fabricated ID was novel. Root cause was a
`[^)]*` annotation group matching newlines. Fixed in two layers with 8 regression tests that fail
against the pre-fix code.

Also shipped: first-run correctness (164), 291 baselined accessibility violations converted from an
accumulation into documented decisions — live re-measurement found only 81, of which 1 remains, and
of the 3 claimed `button-name` blockers 2 were phantoms and 1 (`ScanSelector.tsx:33`) was genuinely
fixed (165), e2e smoke +
XXE-safe UAT XML parsing + a suite-wide macOS fork-after-Network.framework SIGSEGV fix (166), UAT
format unification with mechanically-verified count parity (167), and a traceability tail that
backfilled CHANGELOG v5.9–v5.14 — honestly marking v5.13/v5.14 developed-but-never-released — and
repaired 230 stale cross-phase references (170). Resume behaviour and `--list-resumable`'s Target
column were closed last (171).

Milestone audit (`.planning/v5.16-MILESTONE-AUDIT.md`) scored `gaps_found` with **one gap, accepted
and carried to v5.17**: GATE-03's fork-safety forward-lock is a hand-maintained 11-file allowlist,
while 18 files carry 38 call sites matching its own crash-exposed criterion. Latent and
order-dependent — the full unfiltered suite passes with zero fatal signals — but the gate cannot
deliver the protection its docstring claims from an enumerated list. Fixing it needs a scoped phase,
not an unplanned close-time change.

**Test baseline at close:** `pytest -q -m ""` → 3,684 passed, 4 failed, zero fatal signals. The 4
are `test_skip_registry::test_no_unregistered_skips` plus 3 `test_extras_install_matrix` failures
that are pre-existing and environmental (a stale `__editable__.quirk-4.0.0.pth` breaks pip's
build-backend locally; CI installs fresh).

**Carried forward:** seven items are recorded in `.planning/HORIZON.md`'s v5.16 section rather than
ROADMAP.md's Backlog, because archived roadmaps swallow backlog items — `BACK-A11Y-01` was invisible
for three months that way.

**Recurring lessons recorded:** the 2026-08-24 review's symptoms were reliable while its counts
failed re-measurement every single time (5→3 duplicate IDs, 4→2 missing tests, 16→230 stale
references); and **enumeration loses entries where derivation does not** — three successive
hand-written slug lists each silently omitted work, and the same flaw was then found in GATE-03's
own allowlist.

**Next milestone:** not yet opened. `/gsd-new-milestone` will PM-review HORIZON.md and the
carry-forward table before scoping.


## Previous Milestone: v5.3 Adoption & Integration Surface — SHIPPED 2026-05-25

**Delivered:** QU.I.R.K. is now load-bearing in others' workflows. Scheduled-scan drift fans out to Slack/email/webhook (101); findings push to any SIEM as syslog/CEF (103); per-finding tickets auto-open in both Jira (104) and ServiceNow (105) with idempotent SHA256 dedup behind one shared `TicketingChannel` abstraction; and a team can share a single-tenant dashboard via a rotatable API token + login form (102, which also fixed the CLI score-source tax). All integrations sit on one SSRF-safe, secret-scrubbing delivery layer established by the Phase 101 anchor. **Audit PASSED** (21/21 requirements, 18/18 cross-phase integration, 3/3 E2E flows; all 5 phases Nyquist-compliant). 20 plans, 50 tasks. 19 live-delivery items remain as human-UAT (network sends unit-tested with mocked transports). Local tag `v5.3.0`.

**Original goal:** Make QU.I.R.K. load-bearing inside someone else's workflow — findings and scheduled-scan drift events flow into the tools security teams already use, rather than living only in QU.I.R.K.'s own reports.

**Delivered features:**
- **Notification fan-out (ANCHOR):** Slack / email / webhook delivery of scheduled-scan drift events. Drift events are already emitted internally but never delivered — half-built, so this is the lowest-risk, highest-signal starting point. Finish this first as the North Star before adding breadth.
- **SIEM / observability export:** one export integration (Splunk HEC / Elastic / generic syslog+CEF) so findings surface in existing security stacks.
- **Ticketing integration:** one of Jira / ServiceNow — auto-ticket per finding carrying QRAMM evidence, closing the remediation loop.
- **Dashboard team auth:** API-key / token-based single-tenant dashboard auth for team sharing — explicitly NOT SaaS multi-tenancy (that stays deferred to v5.4, gated on a real adoption signal).
- **Tax (folded from v5.2):** thread `exec_content.score_total/score_band/subscores` into the CLI executive markdown instead of re-deriving locally, and add a score-number cross-surface parity test.

**Key context:**
- **Anchor-first to avoid grab-bag sprawl.** HORIZON's explicit risk for this milestone is integration sprawl; mitigation is to finish notification fan-out first, then add exactly ONE export + ONE ticketing integration — not all of everything.
- **Single-tenant only.** SaaS multi-tenancy stays parked (gated on a business-model signal). Distributed multi-node (999.22, on-prem agent/console split) was decoupled from the SaaS gate on 2026-05-25 — the multi-segment on-prem ask surfaced and it's now the committed **v5.4 anchor** (network-topology necessity for segmented enterprise engagements, not a SaaS bet). See HORIZON.md.
- Third-party integration APIs (Slack/webhooks, Splunk HEC/Elastic/CEF, Jira/ServiceNow) are unfamiliar external surfaces with real auth/format/rate-limit pitfalls — research-first milestone.
- 2:1 cadence holds: v5.2 deliverable → **v5.3 adoption/ops** → v5.4 stabilization + SaaS-validation. Numbering continues at Phase 101. Source of truth for forward outlook: `.planning/HORIZON.md`.

## Previous Milestone: v5.2 Consulting-Grade Reporting — SHIPPED 2026-05-24

**Delivered:** The report is now a consulting-grade deliverable. From one scan and a single shared content model (`build_exec_content` / `ExecContent` + the findings dict), QU.I.R.K. produces a CISO-readable executive narrative with transparent scoring (subscore decomposition + ÷1.5 rollup), a finding list enriched into an advisory document (per-finding quantum-risk "so what" + weakness-specific remediation), code-signing certificate expiry as a first-class finding, a branded client-ready PDF (configurable logo, clean pagination), and an editable DOCX export — the same story across CLI, HTML, PDF, and DOCX. 4 phases (97–100), 12 plans, audit PASSED (13/13 requirements). Local `v5.2.0` tag. Next-up: v5.3 Adoption & Integration (continues at Phase 101).

<details>
<summary>v5.2 original scope (as opened)</summary>

**Goal:** Make the artifact a consultant hands a client genuinely client-ready — a narrative, defensible, professionally-formatted deliverable — rather than a raw finding dump.

**Target features:**
- **Narrative executive report (ANCHOR):** a CISO-readable executive summary that leads with the quantum-readiness *story* (posture, trajectory, top risks, recommended actions) rather than a finding list.
- **Rich per-finding context (999.72):** every finding carries a quantum-risk "so what" explanation + actionable remediation guidance — turning a finding list into an advisory document a non-cryptographer can act on.
- **Score-transparency in executive reports (999.56):** show how the readiness number is built (subscore decomposition, weighting) so the client can trust *and understand* the score.
- **Executive-summary score↔severity consistency (999.82):** fix the latent inconsistency where the exec summary can contradict the detail tables — a correctness/credibility gap for a paid deliverable.
- **Professional PDF formatting / layout / branding (999.2):** presentation quality as the credibility signal for a billable artifact.
- **Code-signing cert expiry as a finding (WR-05 carry-over):** v5.1 computed `not_after`/expired but never surfaced it — a report-content gap that folds naturally into the finding-quality theme.
- **v5.1 tech-debt cleanup (WR-02/03/04/06):** small dedicated phase — env-var all-caps contract, per-call str copies in `CredentialContext`, `_append_query_param` overwrite, sentinel test pre-scrubbed assertions, scheduler `.yml` heuristic, 5xx-cascade-counter connection-exception reset.

**Key context:**
- **The deliverable IS the product.** v4.x–v5.1 built a deep, broad detection engine across six scanner families; no milestone has owned the *output layer*. Reporting compounds every prior detection investment and is the engagement moment-of-truth. Explicit user-anchored North Star.
- **Render consistency across three surfaces** (CLI markdown / HTML / PDF) is a hard constraint — the v4.10.1 lesson: report render paths are physics-coupled, so a change to the score narrative must land identically in all three or it displays a *different* wrong story. The existing single-canonical-scoring-engine + ÷1.5 rollup (v5.0/v4.10.1) is the source of truth to render from.
- **Risk — scope creep into endless visual polish.** Mitigation: anchor on the executive narrative + prioritized remediation roadmap as the must-ship core; treat branding/theming as nice-to-have, time-boxed.
- Numbering continues at Phase 97 (v5.1 ended at Phase 96). Deliverable/output milestone; holds the HORIZON 2:1 capability/ops cadence (v5.0 ops → v5.1 capability → v5.2 deliverable). Selected via the 2026-05-23 product-lens re-prioritization (see `.planning/HORIZON.md`); next-up after v5.2 is v5.3 Adoption & Integration.

</details>

## Previous Milestone: v5.1 Authenticated Scanning + API Surface Depth — SHIPPED 2026-05-23

**Shipped 2026-05-23** — 4 phases (93–96), 16 plans, 21/21 requirements; audit PASSED; local `v5.1.0` tag. Delivered an optional ephemeral credential model (Bearer/OAuth2 + API-key header/query + HTTP Basic, in-memory-only, never persisted) with an 11-surface security-review gate; `analyze-token` JWT classifier; `$ref`-SSRF-hardened OpenAPI spec scanner; LDAP `userCertificate` + TLS-EKU code-signing inventory with cross-source CBOM dedup; and `CONFIRM`-gated/non-TTY-aborted active REST fuzzing (alg-confusion + crypto-posture probes) under an unbypassable budget ceiling. `[api]` extras excluded from `[all]` with a CI guard; `SCORE_WEIGHTS` walked 283.0 → 303.0/41 via the existing `agility_signals` subscore (no 7th pillar). Carried to v5.2: WR-05 (cert-expiry finding) + WR-02/03/04/06 cleanup; 6 environment/TTY-gated human-UAT deferred (non-blocking). Archive: `.planning/v5.1-MILESTONE-AUDIT.md` + `.planning/milestones/v5.1-ROADMAP.md`.

## Previous Milestone: v5.0 — Stabilization + Tech Debt Sweep — SHIPPED 2026-05-22

**Shipped 2026-05-22** — 6 phases (87–92), 16 plans, 21/21 requirements satisfied. Audit PASSED (4/4 integration seams, 0 blockers); local `v5.0.0` tag. Headline: a demoable post-quantum scoring ceiling (digest-pinned OQS-nginx X25519MLKEM768 hybrid profile + raw-openssl PQC probe → genuine quantum-safe CBOM component + agility bonus). Also: Node 20→24 + defusedxml→hardened-lxml; scoring transparency (six /25 subscores + ÷1.5 rollup across CLI/HTML/PDF) and the 5 zero-algo CBOM profiles fixed; 5 new weak-TLS chaos-lab profiles + identity evidence verified; vulture-confirmed dead-code cleanup + permanent conftest DB-isolation. 4 human-UAT deferred (non-blocking, environment-gated). Archive: `.planning/milestones/v5.0-ROADMAP.md` + `v5.0-REQUIREMENTS.md`. **Next:** v5.1 capability work via `/gsd:new-milestone`.

<details><summary>Original v5.0 goal + scoping (historical)</summary>

**Goal:** A deliberate "breathe" milestone after four heavy capability cycles (v4.7 QRAMM, v4.8 Pre-Primetime, v4.9 Audit Depth, v4.10 Launch Readiness). Close chaos-lab coverage gaps, sweep dead code and dependency hygiene, and fix the v4.10/v4.10.1 scoring residuals. No new capability surface. Numbering continues at **Phase 87**; HORIZON guardrail caps scope at **≤6 phases** so v5.1 capability work can start within ~2 weeks.

**Target features (candidate bundles — scoped via requirements pass after research):**
- **Dependency hygiene (deadline-driven, sequenced FIRST as Phase 87):** Node.js 20→24 in `.github/workflows/release-container.yml` action versions — hard GitHub deadline **2026-06-02**; `defusedxml.lxml` → `lxml` migration with manual XXE controls (BACK-67)
- **Scoring residuals:** EVIDENCE-TALLY-01 (3 subscores show 25 despite HIGH/CRITICAL findings — evidence-summarizer root cause), RENDER-CLI-01 + RENDER-PDF-01 (CLI/HTML/PDF report same-bug-class scoring audit, deferred from v4.10.1), Phase 42 OBS-1 CBOM Pass-1 fix (5 profiles emit zero algo components), BACK-63 score transparency
- **Chaos lab targets:** BACK-80 postgres-tls + redis-tls, BACK-81 OQS-nginx PQC-hybrid (scoring-ceiling anchor — the only profile that scores *above* good classical TLS), BACK-82 SMTP/STARTTLS, BACK-83 gRPC TLS, BACK-84 Kafka TLS
- **Identity lab gap:** BACK-78 identity scoring evidence keys (Kerberos KDC, SAML SP, DNSSEC zone)
- **Code cleanup:** BACK-49–57 dead code, deprecation, version drift (CI guards against regression)
- **Bookkeeping:** BACK-62 Nyquist VALIDATION.md updates; BACK-58 JWT `verify=False` docs

**Key context:**
- Theme locked in `.planning/HORIZON.md` 2026-05-22 (Candidate C, pulled forward from v5.2). Done-when criteria: every listed chaos lab profile up + scanner-verified; BACK-49–57 dead code gone with CI guards; lxml/XXE migration shipped; Node 24 bump landed before 2026-06-02; Phase 42 OBS-1 fix lands so the 5 vacuously-passing profiles emit real algo components.
- Approach: research-first (full 4-agent sweep) → full-sweep requirements scoping, trimmed per-category to ≤6 phases.
- BACK-81 OQS-nginx is the strategic centerpiece — grounds the post-quantum side of the score in a concrete demoable artifact.
- **Risk (from HORIZON):** doesn't move adoption forward; could feel like marking time if customer feedback arrives mid-cycle. Mitigation: tight scope, fast turnaround.

</details>

## Previous Milestone: v4.10.1 SHIPPED 2026-05-22

v4.10.1 "Scoring Correctness Hotfix" shipped 2026-05-22 — 1 phase (86), 3 plans, 8/8 requirements. Patched the marquee overall-readiness score that always rendered `100 / EXCELLENT` regardless of posture — a triple-layer scale collision (backend summed six 0–25 subscores then clamped at 100; the frontend gauge declared its input as 0–100 and colored red < 50). Fixed as a single-phase vertical MVP slice because backend and frontend are physics-coupled — fixing only one half would have displayed a *different* wrong number.

**What changed:** backend aggregator at `quirk/intelligence/scoring.py` rewritten `_clamp(sum, 0, 100)` → `int(round(sum / 1.5))` (canonical `25+25+23+3+25+19 = 120` → **80 GOOD**, not **100 EXCELLENT**); `ScoreGauge.tsx` gained a `maxValue?: number` prop with `_gaugeColor()` rewritten onto a normalized 0–1 fraction (red < 50 %, amber 50–79 %, green ≥ 80 %), wired `maxValue={25}` into six executive subscore radials + the Data at Rest tab gauge; version bumped 4.10.0 → 4.10.1 with an operator-language towncrier changelog documenting the accepted 100 → ~80 visual jump. The underlying penalty model (`SCORE_WEIGHTS`, `_apply_weighted_impacts`) is unchanged. Verifier PASSED 5/5; HUMAN-UAT closed PASS (4/4 criteria, post-hard-refresh).

**Backwards compat:** stored SQLite score values untouched; historical scans display the new math when re-rendered (no migration).

**Deferred to v5.0 Phase 01 (Stabilization):** EVIDENCE-TALLY-01 (3 subscores show exactly 25 despite HIGH/CRITICAL findings — separate root cause in the evidence summarizer), RENDER-CLI-01 + RENDER-PDF-01 (same backend-scale vs render-scale audit for the CLI/HTML/PDF report renderers, which likely carry the same bug class). Captured as Future Requirements so the v5.0 plan absorbs them without re-discovery.

Archive: `.planning/milestones/v4.10.1-ROADMAP.md` + `.planning/milestones/v4.10.1-REQUIREMENTS.md`.

**Next milestone (v5.0 — Stabilization):** theme locked 2026-05-22; not yet scoped. Run `/gsd-new-milestone` to open it (Phase 01 should pre-load the three deferred requirements above).

## Previous Milestone: v4.10 SHIPPED 2026-05-21

v4.10 "Launch Readiness" shipped 2026-05-21 — 8 phases (78–85), 31 plans, 52/52 requirements satisfied. Coverage gap closure for S/MIME (LDAP-only `userCertificate`/`userSMIMECertificate`) and Windows AD CS (impacket LDAP enumeration, ESC1–ESC8 observable crypto properties); CMVP attestation feed wired as informational coverage list (never `certified: true`); HTML/PDF injection hardening via `nh3` chokepoint + `| safe` CI gate; SCORE_WEIGHTS invariant flipped green (sum 275.0, count 36).

**Release engineering foundation:** PyPI distribution name `quirk-scanner` registered; Trusted Publishers (GitHub OIDC) + Sigstore attestations wired in `release.yml`; multi-arch GHCR image build in `release-container.yml`; Homebrew tap formula at `0xD1g5/homebrew-quirk`; towncrier+changelog.d/; version single-source-of-truth in `pyproject.toml [project.version]`; SECURITY.md (90-day disclosure SLA), CODE_OF_CONDUCT.md (Contributor Covenant v2.1), docs/release-process.md (semver policy + release runbook + attestation verification + curl|bash non-decision).

**Public-launch polish:** README augmented with badge row + persona triptych (security consultant / IT generalist / compliance officer) + 3-command quickstart; v4.x → v4.10 upgrade guide + `quirk db migrate` CLI (idempotent, additive-only); 4 deterministic sample CBOM fixtures under `examples/cbom/`.

**Deferred to release dry-run (5 human UAT items):** real dashboard hero screenshot, asciinema demo recording, end-to-end quickstart test on clean macOS arm64, first `v4.10.0` tag-push verification (PyPI/GHCR/Sigstore), Homebrew tap repo bootstrap with real sdist sha256.

**Tech debt → v4.10.1:** 6 user-facing docs still reference legacy `pip install quirk[…]`; documentation sweep to use `quirk-scanner`.

Archive: `.planning/milestones/v4.10-ROADMAP.md` + `.planning/milestones/v4.10-REQUIREMENTS.md`.

**Next milestone:** not yet defined — run `/gsd-new-milestone` to open scope.

## Previous Milestone: v4.9 SHIPPED 2026-05-15

v4.9 "Audit Depth" shipped 2026-05-15 — 9 phases (69–77) + inserted Phase 69.1, 38 plans, 210 commits, 339 files changed (+37,658 / −2,359). All 169 findings from the 2026-05-08 audit ledger are dispositioned: 166 `[x] closed`, 2 `[ ] deferred-*` with rationale, 4 `[ ] wont-fix` with rationale. The zero-bare-open invariant is locked forward via `tests/test_audit_ledger_zero_open.py` (Phase 77 D-31), which fails CI on any regression and additionally enforces that deferred/wont-fix rows carry inline rationale.

Subsystem coverage shipped by phase: Phase 69 (scanner/cloud resource correctness — sslyze cleanup, GCP Cloud SQL severity routing, K8s empty-cluster guards, Azure Blob 3-way branch, cache TTL semantics, TokenBucket capacity), Phase 70 (API/QRAMM FK retrofit + DDL allowlist), Phase 71 (protocol scanner WARNINGs — coverage clamp, case-insensitive severity, nmap hardening, identity bounds), Phase 72 (cloud scanner WARNINGs — AWS/Azure/GCP correctness, Cache, profiles mutation guards, Vault PEM hardening), Phase 73 (CBOM/intel/reports — PDF cleanup, weak-crypto helper consolidation via `quirk/util/weak_crypto.py`, SCORE_WEIGHTS normalization), Phase 74 (QRAMM/compliance — practice score validation, TZ-safe evidence bridge, migration advisor precision), Phase 75 (API/CLI/core — doctor actionability, microsecond-safe scan-id window, list_scans grouping, interactive/validate/route input hardening), Phase 76 (React frontend — useScanList error surfacing, localStorage allowlist, PDF unmount cleanup, cert regex, Cytoscape typing, Scorecard math), Phase 77 (29 INFO rows + LEDGER-01 closure + D-31 CI gate).

**Next milestone (v5.0):** not yet defined. v4.9 closes the 2026-05-08 audit ledger entirely; the next milestone scope should be opened via `/gsd-new-milestone`. Backlog candidates include Phase 999.83 (Chaos Lab Service Config Drift — gitea/minio/vault/mysql config drift bugs filed during BACK-89 verification), plus the standing Future Requirements in REQUIREMENTS.md (HTML/PDF injection hardening, migration_planner.py deletion, CMVP attestation feed, S/MIME, Windows AD CS).

## Previous Milestone: v4.8 SHIPPED 2026-05-14

v4.8 shipped 2026-05-14 — 13 phases (57–68), 53 plans, 122 tasks. All 15 audit blockers closed (Wave A) and 6 operating-model features shipped (Wave B). QU.I.R.K. now supports auth-gated dashboard, scheduled scans, trend regression alerts, dashboard-initiated scans, scan history with clone/compare, resumable partial-failure scans, and a stable error-code registry across all operator-facing surfaces.

Phase 64.1 complete (2026-05-10) — audit residual blockers: 5 code fixes with regression tests (algo hints CR-03, staleness date comparison BL-03, years clamp BL-04, sub-second session window CR-05 corrected to ms precision, db init idempotency CR-08); 14 structured D-06 dispositions for remaining BLOCKERs (13 deferred-v4.9, 1 wont-fix); AUDIT-TASKS.md now has zero bare-open BLOCKERs. 32/32 regression tests pass.

Phase 62 complete (2026-05-10) — React hook cancellation pattern: all post-await state setters in useScanData, useScanList, useQRAMMSession wrapped in `if (!cancelled)`; synchronous stale-data clear before each refetch; QRAMMProvider debounce coalescing (1 POST per 300ms window); confirmAnswer flush method; unmount cleanup; print sentinel; reactive system theme. Vitest+MSW test infra added; 2 regression tests (scan-switch stale-data + debounce coalescing); check-cancelled-guards.sh CI script. All 9 audit rows BR-01..BR-06/WR-01/WR-03/WR-14 closed; HOOK-01..04 requirements closed. Code review found 4 warnings (WR-01 setArchiving after navigate, WR-02 narrow CI setter allowlist, WR-03 fetchApi header type gap, WR-04 npm test missing from CI) — advisory.

Phase 60 complete (2026-05-10) — score arithmetic correctness: readiness score clamped to [0,100] (SCORE-01), TLS confidence bonus zeroed on absent TLS data (SCORE-02), QRAMM multiplier guard fires as explicit 400 before DB access (SCORE-03), maturity-band sweep confirmed (SCORE-04). Code-review fix CR-01 also applied: QRAMM overall score clamped to CSNP [0,4.0] scale. 45/45 tests pass. Audit ledger rows BL-01, BL-02, CR-04, CR-06, WR-05 closed.

Phase 59 complete (2026-05-10) — credential leakage sweep: `safe_str()` scrubbing helper built (LEAK-01), applied to all 9 leaky callsites across scanner/discovery/CBOM modules (LEAK-02), AST CI gate enforcing no-raw-exc in `scan_error` writes (LEAK-03). 32/32 tests pass.

v4.8 "Pre-Primetime Hardening + Operating Model" initialized 2026-05-09 following the comprehensive pre-v4.8 codebase audit (2026-05-08). Audit findings: 41 blockers, 91 warnings, 22 info across 116 files in 6 subsystems; top-15 blockers triaged as gating for primetime cutover. Wave A (6 hardening phases) blocks Wave B (6 operating-model phases) — shipping operating-model features on top of unhardened security/correctness foundations would invert the primetime quality goal.

v4.7 "Governance & Compliance Platform" shipped 2026-05-08: 6 phases + 1 close-out (51, 52, 53, 54, 55, 56, 56.1), 27 plans. QRAMM data model, evidence bridge, assessment UI, scorecard, compliance mapping view, PDF export with governance section, and CI staleness gate all delivered. SOC2 + ISO 27001 mappings shipped alongside FIPS 140-3 annotations and `quirk doctor` health-check CLI.

v4.6 "Enterprise Readiness" shipped 2026-05-05 (tag `v4.6.0`). 6 phases, 24 plans, 3-day execution. QUIRK can now be installed with `pip install quirk` without crashes, surfaces 5 new TLS certificate-defect finding types, accepts multi-target and CIDR input with optional nmap discovery, enriches every finding with FIPS-compliant PQC remediation guidance, maps findings to PCI-DSS/HIPAA/FIPS 140-3 controls, and ships two enterprise reference documents. Compliance mapping introduces staleness infrastructure (quarterly review cadence enforced by CI gate).

## Context

- **Current version**: package version `5.12.0` (`pyproject.toml`, tagged/released via the Phase 153 release pipeline); planning milestones v5.13/v5.14 shipped since without a corresponding package version bump — GSD milestone tags (`v5.13`, `v5.14`) track *planning* completion, not PyPI releases; next package release should reconcile this gap. Repo PUBLIC at github.com/0xD1g5/QU.I.R.K with branch protection + required `Windows Sensor Smoke` check; Windows sensor zip on GitHub Releases
- **Test suite**: 3455 passed as of v5.14 close (`.venv/bin/python -m pytest`); 3 pre-existing failures unrelated to any v5.14 phase (CMVP catalog staleness — separate 90-day cadence gate; 2 macOS-local-only git-hook-integration test-ordering failures, green on CI)
- **Language**: Python 3.11+ (core scanner, FastAPI backend)
- **Frontend**: React + shadcn/ui + Tailwind CSS (built React bundle in `quirk/dashboard/static/`)
- **Database**: SQLite (local, `./quirk.db`); designed for Postgres migration at SaaS phase
- **Chaos lab**: Docker Compose, 20 profiles (core + 6 Phase 4 + 3 v4.2 identity: dnssec/saml/kerberos + storage-s3 + database + vault + email + broker + tls-cert-defects Phase 46 + hwcompat Phase 127)
- **Business model**: Consulting deliverable — tool enables billable assessments
- **Delivery model**: `pip install quirk[all]` (meta-extra, excludes impacket) or `pip install quirk` (TLS-only minimal); `quirk init` + `quirk --config` + `quirk serve`; SaaS platform (future milestone)
- **Target users**: Security consultants (power), IT generalists (guided), compliance officers (reports)
- **Key differentiators**: CBOM output (CycloneDX 1.6 JSON+XML); 6-pillar quantum-readiness scoring with NIST PQC classification; compliance mapping to PCI-DSS/HIPAA/FIPS 140-3; identity protocol scanning; data-at-rest + data-in-motion coverage; enterprise-grade TLS certificate defect detection; nmap-backed multi-target scanning; chaos lab for client-side scanner validation; polished HTML/PDF reports
- **Test coverage**: ~750+ tests passing (pytest); CI runs in < 60s
- **Known tech debt at v4.6 close**: Phase 46 VERIFICATION.md not authored (code verified live); Phase 47 4 manual TTY tests pending; `test_cbom_schema_validation.py` fails in envs missing cyclonedx json-validation extra; BACK-87 lab.sh PROFILE_ARGS override bug; 7 carry-over UAT items from v4.5
- **v4.6 milestone shipped** (2026-05-05): 6 phases (45–50), 24 plans — install-day UX, TLS finding gaps, nmap/multi-target, rich finding context, compliance mapping, enterprise docs

## Constraints

- **Python-native where possible**: Prefer pip-installable libraries (sslyze, cyclonedx-python, paramiko) over subprocess wrappers
- **Agentless default**: Scanner must work without installing agents on target hosts
- **Consultant UX**: Zero-to-scan in under 10 minutes on a fresh machine; guided setup
- **Offline capable**: Core scan + reporting must work with no internet access (critical for air-gapped client engagements)
- **Existing SQLite schema**: New fields must be additive; no breaking schema migrations in v1

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| FastAPI + React (shadcn/ui) for dashboard | Richest ecosystem for polished security dashboards; SaaS-ready; Playwright PDF | ✓ Good — dashboard ships with exec summary, findings, cert inventory, CBOM viewer, PDF export |
| sslyze over testssl.sh | Python-native, programmatic API, no bash dependency | ✓ Good — sslyze primary path with fallback; tls_capabilities_json column captures deep cipher data |
| ssh-audit over raw paramiko | JSON output, full algorithm enumeration, maps to CBOM | ✓ Good — ssh_audit_json feeds both CBOM builder and dashboard CBOM viewer correctly |
| cyclonedx-python-lib for CBOM | Only Python SDK with full CycloneDX 1.4+ CBOM schema support | ✓ Good — CycloneDX 1.6 JSON+XML outputs validate; CBOM viewer in dashboard renders bipartite graph |
| IBMKit Hyperion over QSE | Open source, CBOM-native output, no proprietary lock-in | ✓ Good — semgrep p/cryptography ruleset used; Hyperion not yet integrated (deferred) |
| Consulting deliverable model | Tool enables billable services; lower GTM friction than SaaS | ✓ Good — CLI + local dashboard is the right v1 model; zero infra cost |
| SaaS on roadmap (not v1) | Avoid premature infrastructure; prove value with CLI first | ✓ Good — SaaS remains future milestone; v4.0 ships without it |
| Rename QuRisk → QU.I.R.K. | Brand identity aligned with product scope and market positioning | ✓ Good — rename complete (Phase 1+7); zero stale references in live codebase |
| Intelligence profile kwarg wired to dashboard | Dashboard reads calibration.profile from intelligence JSON at request time (Phase 14 fix) | ✓ Good — dashboard profile now matches CLI report for same scan; interactive users get correct profile via quirk-output dir alignment (Phase 16) |
| Direct authoritative NS query for DNSSEC | System resolver strips DO bit and DNSKEY records — must query NS directly via dnspython | ✓ Good — scanner correctly retrieves DNSSEC records; authoritative query is the only reliable path |
| impacket in [identity] extras only | pyOpenSSL transitive conflict risk prevents placing impacket in core deps | ✓ Good — identity extras group keeps core install lightweight; consultants opt in with pip install quirk[identity] |
| SAML_NS dict constant required | lxml XPath produces empty results without explicit namespace dict — silent failure without it | ✓ Good — SAML_NS as module-level constant is the correct lxml pattern; discovered during RED test debugging |
| Shared session_start from run_scan.py | Per-scanner datetime.now() at endpoint creation time caused scan-window timing to exclude early-stamped identity endpoints | ✓ Good — ISSUE-3 eliminated; all identity endpoints from one scan share one scanned_at timestamp |
| ldap3 added in Phase 25 | ldap3 was absent from pyproject.toml at v4.2 ship; fixed as first task of v4.3 | ✓ Good — ldap3>=2.9.1 in [identity] extras; KERB-03 LDAP path is now reachable |
| `[motion]` as a meta-extra over `[email]+[broker]+[kafka]` (v4.4 INFRA-02) | `pip install quirk[motion]` becomes one command for the full data-in-motion surface; sub-extras stay independently installable for narrow deployments | ✓ Good — `email = []` (zero non-core deps), `broker = ["redis>=5.0"]`, `kafka = ["kafka-python>=2.0"]`; legacy `[redis]` preserved for back-compat |
| Single auditable Nyquist coverage module (v4.4 INFRA-03) | Spreading 18 Nyquist tests across phase-VALIDATION matrices fragments review; collecting them in one file (`tests/test_infra03_nyquist_coverage.py`) makes coverage trivially auditable | ✓ Good — 18 explicit functions (6 entry points × 3 scenarios) all GREEN; matrices in 32/33-VALIDATION.md cite them |
| Azure Service Bus + AWS SQS dispatched through `scan_rabbitmq_targets` | Cloud broker probes share AMQPS/HTTPS-only TLS posture path with on-prem RabbitMQ; separate top-level functions would duplicate code | ✓ Good — `azure_namespaces=`/`sqs_regions=` parameters route to the same probe pipeline; protocol labels (`AMQPS/Azure-ServiceBus`, `HTTPS/AWS-SQS`) distinguish provenance |
| `data_in_motion` legacy-scan backward compatibility (v4.4 D-12) | Re-loading a v4.3 scan in v4.4 should not artificially deflate the score — pre-Phase-34 scans have no `motion_*` keys | ✓ Good — absence of `motion_*` keys is detected and treated as "full credit" rather than "zero findings" |
| No git-tag and no `/gsd-complete-milestone` inside Phase 37 (D-10/D-11) | Tagging and milestone close are visible-to-others actions; reserve them for explicit user trigger after Phase 37 lands | ✓ Good — Phase 37 closed cleanly, then user triggered tag and `/gsd-complete-milestone v4.4` separately |
| `_derive_all_profiles()` reads docker-compose.yml at runtime (v4.5 Phase 40) | Hardcoded ALL_PROFILES list in lab.sh drifted 3 times in one milestone — structural fix more durable than discipline | ✓ Good — profile names are now always in sync; grep pattern extended to `[a-zA-Z0-9_-]` to handle uppercase (phaseA) profile names |
| `_wrapped_phase` BaseException helper in run_scan.py (v4.5 Phase 41) | Per-scanner try/except was inconsistent — 12 scanner phases, 12 different patterns; single helper enforces D-14 uniformly | ✓ Good — KeyboardInterrupt/SystemExit re-raised; all other exceptions captured as `scan_error_category='exception'`; trends.py excludes `missing_extra` from regression counts |
| TimeoutsCfg/RetryCfg as ScanCfg sub-tables with deprecation aliases (v4.5 Phase 41) | 4 flat timeout fields on ScanCfg with no single source of truth; BACK-45 cfg.scan mutation spread across callers | ✓ Good — `@dataclass(init=False)` + custom `__init__` makes legacy kwarg routing self-documenting; BACK-45 dissolved by passing explicit kwargs |
| CycloneDX 1.6 schema validation in CI via `[validation]` umbrella extra (v4.5 Phase 42) | Schema validation was missing — silent output drift between releases; `jsonschema` + `lxml` already present, gating was the gap | ✓ Good — per-profile JSON+XML validated in pytest; docker-compose drift sentinel added to catch profile-name changes without oracle update |
| MOTION_PLAINTEXT_PROTOCOLS + DAR_SKIP_PROTOCOLS as module-level frozensets (v4.5 Phase 42) | Duplicated inline sets across Pass-2/3 skip logic were invisible to parametrized testing | ✓ Good — constants extracted; skip-list parametrized unit tests cover all 14 motion labels and 7 DAR protocols |
| `_build_finding` chokepoint as single finding dict emitter (v4.6 Phase 48) | Per-branch description drift was invisible — 20+ call sites, no enforcement; helper enforces non-empty description/remediation | ✓ Good — CI grep gate + chokepoint together prevent stale PQC terminology from re-entering |
| `COMPLIANCE_MAP` keyed by finding category string (v4.6 Phase 49) | Finding category (title prefix) is the stable API surface shared by risk_engine and compliance module | ✓ Good — `_normalize_for_compliance` longest-prefix-first matching; UNMAPPED_TITLES allow-list covers 7 intentionally unmapped cases |
| `[all]` meta-extra excludes `[identity]` (v4.6 Phase 45) | impacket pyOpenSSL transitive conflict downgrades `cryptography`, breaking TLS scanner | ✓ Good — `[all]` is safe for most users; `[identity]` requires explicit opt-in; documented in operators-guide |
| Hybrid docs structure: canonical sections + "See also" links (v4.6 Phase 50) | Avoids duplicating connector guides while keeping operators-guide self-contained | ✓ Good — operators-guide stays under 1,000 lines; existing connector docs remain authoritative |
| Wave A hard-gates Wave B (v4.8 D-01) | Shipping operating-model features on top of unhardened security/correctness foundations would invert the primetime quality goal | ✓ Good — all 15 audit blockers closed before any Wave B phase started; no audit finding escaped to Wave B |
| Wave A internally parallel (v4.8 D-02) | Phases 57–62 touch disjoint code paths; independent agents can execute concurrently | ✓ Good — 6 phases completed on 2026-05-09/10 with subagent parallelism |
| `safe_str(exc)` shared helper over per-site scrubbing (v4.8 Phase 59) | 9 leaky callsites; fixing individually would leave gaps; AST gate prevents regression | ✓ Good — LEAK-01/02/03 closed; 32 tests pass; CI gate catches future bypasses |
| `if (!cancelled)` guard pattern from useTrendsData.ts as canonical (v4.8 Phase 62) | Selecting one hook as canonical prevents per-hook interpretation drift; CI script enforces it | ✓ Good — 4 hooks migrated; 2 Vitest tests; check-cancelled-guards.sh exits 1 on violation |
| `quirk errors` registry with stable error codes (v4.8 Phase 68) | Operator-facing errors need stable codes for runbook references; raw exceptions are unusable in production | ✓ Good — 50 codes, cause+remediation for each; `format_error()` applied at all exit points |
| Markdown injection in HTML/PDF deferred to v4.9+ (v4.8 D-06) | REPORT-SAN-01 covers markdown tables only; HTML/PDF injection is a separate attack surface shape | — Pending — deferred intentionally; AUDIT-TASKS.md tracks the open WARNING rows |
| PyPI distribution name `qu-i-r-k` (v4.10 D-01 / Phase 84-01) | `pip index versions quirk` on 2026-05-16 returned 0.1.1/0.1.2/0.1.3 — the bare `quirk` name is already claimed by an unrelated package on PyPI; fallback `qu-i-r-k` per pre-registered D-84-R1 plan | ⚠ Superseded 2026-05-22 by v4.10-D-06 — PyPI Pending Publisher form rejected `qu-i-r-k` with PEP 541 "too similar to existing project" (the `quirk` squatter); renamed to `quirk-scanner` at release time. See D-06 below. |
| pyproject.toml `[project.version]` is canonical version SoT (v4.10 D-02 / D-84-R1 / Phase 84-01) | Modern Python packaging best practice (PEP 621 + importlib.metadata); REVERSES legacy RELENG-08 wording that named `__init__.py` as canonical | ✓ Good — `quirk/__init__.py::__version__` resolves dynamically via `importlib.metadata.version(_DIST_NAME)` (currently `quirk-scanner` per D-06) with a `tomllib` fallback for unpackaged dev runs; `quirk/config.py:279` `IntelligenceCfg.intelligence_version` derives from `quirk.__version__`; `tests/test_version.py` enforces parity in the new direction |
| PyPI distribution name `quirk-scanner` (v4.10 D-06 / supersedes D-01 / UAT-85-11 release-time) | UAT-85-11 Gate 5.5 surfaced PyPI's PEP 541 typosquat rejection of `qu-i-r-k` — too similar to the existing `quirk` squatter project. `quirk-scanner` is a compound name with a semantic suffix; PEP 541 distance is high; Pending Publisher form accepted dry-run on 2026-05-22. Identifiers UNCHANGED: CLI command, Python import name, GHCR image, Homebrew tap repo — D-06 only touches the PyPI namespace identifier. | ✓ Good — Pending Publisher dry-run passed; sweep applied to 15 active production + planning files; archived milestone snapshots under `.planning/milestones/v4.10-*` preserved as historical record (they reflect milestone-close state of `qu-i-r-k`). Lesson for BACK-90 / Phase 86: future PyPI name verification must include Pending Publisher dry-run, not just `pip index versions`. |
| Overall readiness aggregation `int(round(sum / 1.5))` replaces `_clamp(sum, 0, 100)` (v4.10.1 / 86-01-D-01) | Six 0–25 subscores sum to 0–150; clamping at 100 hid all real posture above the clamp, always rendering `100 / EXCELLENT`. `sum / 1.5` maps 0–150 → 0–100 linearly. Canonical 120 → 80. Penalty model (`SCORE_WEIGHTS`) unchanged — this is an aggregation fix, not a re-weighting. | ✓ Good — boundary tests assert 100 only at all-25 ceiling, 0 only at all-zero; verifier PASSED 5/5; HUMAN-UAT PASS |
| Single-phase atomic ship — backend + frontend + release coupled (v4.10.1-D-01) | The bug spans backend aggregation and frontend gauge math; fixing only one half displays a *different* wrong number. Splitting would yield contradictory half-fixes. | ✓ Good — one phase, 3 plans, shipped as one unit; gauge value + color matched backend post-fix |
| No stored-score migration (v4.10.1-D-02) | SQLite score values are untouched; old scans display the new math when re-rendered. The 100 → ~80 visual jump is documented in CHANGELOG.md as an accepted trade-off. | ✓ Good — zero migration risk; release notes set operator expectations |
| Render-side + evidence-tally fixes deferred to v5.0 Phase 01 (v4.10.1-D-03 / D-04) | Same bug class likely lives in CLI/HTML/PDF renderers (RENDER-CLI-01/PDF-01); the evidence-tally gap (3 subscores at 25 despite findings) is a separate root cause in the summarizer (EVIDENCE-TALLY-01). A full-stack scoring sweep is the right shape; mixing into a hotfix risks new bugs. | — Pending — captured as Future Requirements in archived v4.10.1-REQUIREMENTS.md; v5.0 Phase 01 pre-loads them |
| Three-pass git-filter-repo history rewrite before going public (v5.6 / 120-04) | Tracked PEM keys + 1314 `.planning/` files + dev-only artifacts in history were a posture BLOCK for the public flip; rewrite is the only way to remove them from history. Two-step pattern locked: `git rm --cached` + commit FIRST, then filter-repo (pass-2 on still-tracked paths deleted 86 working-tree files — recovered from mirror). | ✓ Good — gitleaks 0 findings post-rewrite; 989→901 files, 6260→2952 commits; recovery mirror at `~/Backups/QUIRK-pre-rewrite-2026-05-28.git` |
| Branch-protection required check uses GitHub check-run DISPLAY name, not YAML job key (v5.6 / 579f6bf) | GitHub matches required-status contexts against check-run display names (`Windows Sensor Smoke`), not workflow YAML job keys (`windows-sensor-smoke`); the key form would have made the requirement unsatisfiable on every PR. | ✓ Good — live `gh api` shows the context enforced and satisfiable; verified on the v5.6.0 tagged commit |
| `.planning/` + CLAUDE.md excluded from the public repo (gitignore + history strip) (v5.6 / 120-03/04) | Planning internals and agent instructions are not part of the public product surface. Consequence accepted: worktree subagents can't see them (absolute main-repo paths required) and planning docs are disk-only/uncommitted. | ✓ Good — public HEAD clean; GSD workflows adapted (absolute paths, no docs commits) |
| Tag release gated on the required check only, not all workflows (v5.6 / 122-04) | Dashboard Quality was red on main from pre-existing a11y/E2E failures unrelated to the release; the protection contract names `Windows Sensor Smoke` as the gate. Human checkpoint approved with full CI picture presented. | ✓ Good — v5.6.0 released with green required check; redness ledgered for v5.7 |
| HWCOMPAT advisory-only lock (v5.7 / 127-01-D-01) | Hardware device remediation is a multi-year procurement decision with a different timescale than crypto-hygiene calibration; mixing it into the readiness score would mislead clients into thinking they can act on it immediately. CI-verifiable via grep on `SCORE_WEIGHTS`. | ✓ Good — zero hardware counter in SCORE_WEIGHTS; `test_score_weights_invariant.py` CI gate unchanged |
| CBOM Pass 4 uses `ComponentType.FIRMWARE` (v5.7 / 129-02-D-08) | The detectable artifact is the device firmware version string reported in SSH banner or HTTP management headers; DEVICE+firmware child hierarchy requires richer data (serial numbers, hardware model IDs) not available from agentless probing. `ComponentType.DEVICE` is the v5.8 refinement. | ✓ Good — FIRMWARE components validate against CycloneDX 1.6 schema; procurement teams can filter by bom_ref prefix `hw/` |
| Bridge detection `/24` heuristic only (v5.7 / 129-01) | Full CIDR routing table knowledge requires SNMP (deferred to v5.8); the /24 heuristic is zero-install-footprint, correct for the common single-broadcast-domain case, and conservative on misses (unknown = no pairing = no false positive). | ✓ Good — 6/6 contract tests pass; `partial_only` is conservative by design; `upstream_mitigated` reserved for v5.8 SNMP path |
| Jinja2 `\| safe` required on pre-rendered hardware HTML (v5.7 / 128-02) | `select_autoescape(["html", "j2"])` escapes all `{{ }}` output by default; pre-rendered HTML from `render_hardware_section()` must use `\| safe` or it displays as literal `&lt;details&gt;` text in the browser. | ✓ Good — UAT-128-02 confirmed advisory block appears; `| safe` is the canonical Jinja2 pattern for pre-rendered content |
| `CLAUDE.md` Per-Phase Documentation Checklist + Milestone-Boundary Doc Review Template as structural enforcement (v5.9 / 138-02, LIVE-01/02/03) | Doc staleness had accumulated silently across v5.4–v5.8 (distributed architecture, SNMP, CBOM hierarchy all shipped with no admin-guide, stale README/architecture); discipline alone hadn't prevented drift, so the fix is a checklist that's non-skippable at phase and milestone boundaries | ✓ Good — self-proven: the same audit that verified this section landing also caught CORE-04/LIVE-03 drift, and the follow-up gap-closure phases (138.1/138.2) both correctly followed the new checklist (UAT-SERIES.md + vault sync) |
| Cross-document consistency verification over presence-only checks (v5.9 / 138.1) | The CORE-04 defect (inverted CNSA 2.0 tier severity in architecture.md) shipped and passed Phase 135's verification because that pass checked the section *existed*, not that its content agreed with `hardware_tier.py` and operators-guide.md | ✓ Good — 138.1's verifier explicitly cross-referenced code + both docs; the milestone re-audit repeated this cross-reference independently and found zero re-inversion or drift anywhere else |
| Obsidian vault sync verified by content diff, not mtime (v5.9 / 138.2) | LIVE-03 shipped believing vault guides were "synced" based on file-exists + timestamp checks; two guides were actually stale despite passing that check | ✓ Good — 138.2 diffed vault body against `docs/` source byte-for-byte; the milestone re-audit repeated the diff check on all six vault guides and confirmed zero content drift |

| Relax reject gates in the SAME phase as the chunking that replaces them (v5.11 / 144-01) | Splitting gate-relaxation from the chunking core risks a repeat of the Phase 141 outer-gating bug shape — a feature fully built, fully tested, and never reachable in production because an outer gate still rejects the input | ✓ Good — live end-to-end submission confirmed 201 acceptance and job completion; had the gates been deferred, every unit test would still have passed against unreachable code |
| Dedicated `discovery_exception` category, never the generic `"exception"` (v5.11 / 146 CR-01) | `_wrapped_phase()` emits `scan_error_category="exception"` with a scanner-name label (not a host) at 20+ call sites; filtering on it for the undetermined-host count conflates an unrelated TLS/SSH crash with host unreachability in a consulting deliverable | ✓ Good — caught by code review, not CI: the phase's own regression test asserted the wrong exclusion case and passed straight over the bug |
| Fail open when nmap's liveness accounting doesn't reconcile (v5.11 / 145-03) | Real `-sn -PS` subnet sweeps emit `<host>` elements only for hosts nmap can positively report on, so an absent host is ambiguous; inferring "down" from absence is only safe when `<runstats>` proves `exit=success` AND `total == len(targets)` | ✓ Good — the D-06 non-root human gate caught the pre-pass filtering zero hosts on every real sweep; the fix preserves the reliability-first rule that a live host must never be wrongly marked dead |
| Do not tune nmap timing flags to make one synthetic live check pass (v5.11 / 144-03) | Changing default `-T`/RTT bounds alters behavior for every production scan, trading false negatives on slow real networks against a artifact only reproducible on unassigned macOS loopback aliases | — Pending — accepted via signed override; resolution deferred to a real routed segment, best paired with DISC-09's lab profile |
| SSH host-key fingerprint as the stable secondary match key, unconditional on vendor match (v5.13 / 154-02) | A device re-identified across scans needs a signal independent of `host:port`; gating extraction on vendor-recognition would silently exclude Unknown-vendor devices from ever gaining a strong identity | ✓ Good — `match_confidence` correctly upgrades to "high" even when vendor stays Unknown, closing the exact gap the decision anticipated |
| Drift reconciliation reads the shared last-known-good projection, not a raw scan-window query (v5.13 / 155-02..04) | Phase 154 built `probe_status`-filtered projection specifically so a flaky re-probe never looks like device state; a drift engine bypassing it would re-introduce the exact bug Phase 154 closed | ✓ Good — integration audit independently confirmed `reconcile_device_history()` consumes `recent_successful_hardware_rows()`, which filters on `probe_status == "success"` |
| OT/ICS cadence gate lives exclusively at the scheduler dispatch chokepoint, never duplicated in the scan engine (v5.13 / 156-02) | Two enforcement sites risk silent drift (one gets patched, the other doesn't); a single chokepoint that strips config keys before they reach `run_scan.py` is bypass-proof by construction | ✓ Good — `test_otics_cadence_floor.py` asserts only the scheduler layer imports `otics_cadence`, confirmed by independent integration audit |
| Hardcoded 168-hour OT/ICS cadence floor, not config-overridable (v5.13 / 156-01, D-19) | Fragile Modbus/BACnet devices were built for one read-only probe per engagement; a configurable floor could be set to zero by an impatient operator, silently reintroducing the exact production risk the gate exists to prevent | ✓ Good — confirmed as a module-level constant, never read from config, by both code review and the independent verifier |
| One shared `persist_and_reconcile()` chokepoint for every hardware-persist call site — console-direct, sensor-ingest, check-in, vendor-trend (v5.14 / 158-01, extended 159-02, 160-02) | Three later phases in the same milestone each needed to hook into hardware persistence; a single well-tested chokepoint means every caller gets purge/commit/reconcile/badge/trend behavior identically instead of drifting per call site | ✓ Good — integration audit traced all 4 call sites end-to-end (`run_scan.py` ×2, `run_check_in()`, `console_cmd.py`) and confirmed correct ordering and fault isolation at every stage with zero bypass paths |
| `HardwareDriftEvent.is_partial_scan` captured at insert time from the producing probe, not joined from current device state (v5.14 / 159 code-review WR-03 fix) | A current-state join lets a later scan silently flip an older event's badge — the exact class of staleness bug the phase was designed to prevent | ✓ Good — verified by the milestone's own iteration-3 re-review; the fix is provenance-correct and immune to subsequent scans |
| Vendor-trend N-of-M window scoped to distinct devices via `vendor_fleet_snapshot()`, not raw scan history (v5.14 / 160-01) | A naive raw-history query would let one repeatedly-rescanned host (especially under Phase 159's check-in cadence) dominate the confirmation gate for its entire vendor | ✓ Good — caught by research *before* implementation, not by review after the fact; named regression test proves a single host cannot dominate |
| Vendor-trend report/dashboard surfacing deferred to a future phase, backend/API shipped standalone (v5.14 / 160-CONTEXT.md locked scope) | ROADMAP itself flagged "how to bucket/summarize" as genuinely unresolved; locking a premature display design risked getting it wrong twice | — Pending — `GET /api/hardware/vendor-trends` has zero consumers today (confirmed by integration audit); revisit if vendor-trend visibility becomes a client ask |
| Re-measure an inherited defect count from the ledger before opening a milestone, never from the prior milestone's prose (v5.17 open, 2026-08-28) | v5.16 reported "32 product FAILs" — a ledger tally, not a defect count. Scoping a milestone against it would have committed five phases to a number nobody had checked | ✓ Good — re-measurement found 18 genuine defects, 13 lab-down artifacts, 1 spurious. Fourth headline count on this project to fail re-measurement, after 5→3 duplicate IDs, 16→230 stale references, and 4→2 missing tests |
| Revert `SCOPE-01`'s literal fix the same day it shipped, and close the requirement as satisfied-by-override rather than force it (v5.17 / 173-01, user sign-off 2026-08-29) | The requirement's own text asserted behaviour the product deliberately does not have (`standard`/`deep` auto-enable `enable_email`/`enable_broker` by design since Phase 32/33/72-D-02). The shipped fix regressed every real CLI config, because `ports_tls` is a required YAML key so "user narrowed the scan" was unconditionally true | ✓ Good — the real operator-facing gap (docs never said auto-enable is independent of `scan.ports_tls`) was closed in `docs/configuration.md` instead. Checkbox intentionally left `[ ]`; `RECORD-01` in the milestone audit warns against "fixing" it |
| Treat a phase's own success criterion as falsifiable, not as ground truth (v5.17 / Phase 176 SC3) | The criterion asserted "no such literal exists in `uat_runner.py`". A `git show` proved it did — `'4.2.0' in ver or 'quirk' in ver.lower()`, both disjuncts unsatisfiable against `QU.I.R.K. v5.15.0` because the dots defeat the substring check | ✓ Good — the phase corrected the premise with evidence rather than inheriting it, and the independent verifier reproduced the correction rather than accepting the summary |
| Re-run a "known cause" investigation instead of accepting its first answer (v5.17 / 176-07 → 176-08) | Plan 176-07 attributed two GAPs to a missing `ssh-audit` binary and stopped there | ✓ Good — installing the binary exposed `TRIAGE-176-03`: `ssh_scanner.py` passed two positionals to a tool taking one `host:port`, so **every SSH scan since that integration shipped** silently degraded to a banner grab with `ssh_audit_json` NULL. A rubber-stamp re-run would have taken the PASS |
| Backfill a missing `NN-VERIFICATION.md` by dispatching `gsd-verifier` directly rather than skipping the gate (v5.17 close, 2026-09-01) | Phase 176's execute-phase run ended without the verifier, leaving the milestone audit blocked on two gaps that were both just the missing artifact. `/gsd-verify-phase` — the command STATE.md had been recommending for ten phases — does not exist | ✓ Good — the verifier passed 15/15 and independently re-derived every claim. The phantom command name was corrected across 14 references so it is not reinvented |
| Archive v5.16 and v5.17 untagged rather than tag a release whose source carries the wrong version (2026-08-28, re-affirmed 2026-09-01) | `pyproject.toml` still reads `5.15.0`. Since `release.yml` now triggers on `v[0-9]*`, a wrong tag fires a real release instead of silently no-opping — the failure mode that made v5.13/v5.14 "shipped" on paper only | ⚠️ Revisit — correct, but two milestones of user-visible fixes are now unshipped on `main`. The blocker is a broken local editable install (stale `__editable__.quirk-4.0.0.pth`) preventing the `pip install -e . --no-deps` that a version bump requires. Strongest candidate for v5.18's opening scope |
| Gate the public social launch on a claim-by-claim doc review plus a tagged release (v5.27, operator 2026-09-30) | A consulting tool whose public docs overclaim loses the credibility it sells. The review had to be checked by something other than the doc itself | ✓ Good — 8,927 ledger rows, each verified independently, gated in CI. The 4.0% residual in deep reference docs is disclosed, not hidden (`999.123`) |
| Accept DOC-04 as scoped instead of reopening the review (operator override, 2026-10-13) | Deep reference docs measured 8/201 false claims after correction. Rewriting them by hand would be a new milestone; generating the "what" from source is the durable fix | — Pending — `999.123` (P2) owns it; UAT-224-10 stays an intentional FAIL until it lands |
| Insert a security-hardening phase (225.1) before the release tag | A launch tag that ships known findings forces either a quick follow-up release or a silent one | ✓ Good — six advisories published with the release; one finding stays embargoed by design |
| Brand palette B (Ink-violet accent on the current grounds), picked after viewing sketches rather than descriptions (2026-10-02) | Variant C, picked from a description, would have re-themed the grounds and reopened the 216–219 contrast ratchets | ✓ Good — no ratchet pair regressed; the lesson is to sketch before deciding on a visual |
| Split P2b into a measure-only phase (233) and a fix phase (234), with no fix shape chosen before the measurement closed (v5.28) | 212 had three candidate shapes and two instruments that could not tell them apart; choosing first would have fitted the fix to the hypothesis | ✓ Good — the third instrument ruled out all three candidates and every ceiling shape; scoring 4.0 (absolute count curve, classical ≠ ready) made the P2b xfail pass with 100/100 instrument agreement |
| GO the public announcement with score-affecting dashboard/report divergences disclosed rather than fixed (D-30 attributed-gap rule, operator 2026-10-30) | Closing every divergence before launch was a milestone of its own; an attributed, published defect list keeps the docs true | — Pending — Phase 236 (v5.29 candidate, `999.132`) owns the four score-affecting cases; the disclosure is withdrawn only when they close |
| Accept Phase 235 SC4 by operator override while the PyPI 5.28.0 long description stays frozen (2026-10-30) | A published PyPI description cannot be edited; only a new release replaces it | ✓ Expired — 5.28.1 shipped 2026-11-05 with CR-01 and CR-02 fixed, replacing the frozen 5.28.0 description |
| Give 261030 todos open HORIZON clusters as owners and carry the release target in a separate `target_release` key (v5.28 audit, 2026-11-02) | The OWN-01 gate accepts only a quoted `999.N` with an OPEN HORIZON row, or a requirement ID; "5.28.1" is neither | ✓ Good — the gate stays strict and the 5.28.1 scope is still machine-findable |
| Ship CR-01/CR-02 as patch release 5.28.1 in inserted phases 235.1–235.2 before v5.29, and yank the pre-sslyze releases (operator, 2026-11-03/05) | Both were install-time or doctor-time truth defects in a published release; new scope would have shipped on top of them | ✓ Good — an unpinned 3.15 install fails `ResolutionImpossible`; 5.25.0 and 5.27.0 had to be yanked too, which the requirements had wrongly ruled out |
| NO-GO the 5.28.1 announcement until connectors that could not scan stop reading as `ran` (operator, 2026-11-05) | An unscanned surface added zero findings and raised the score in a real engagement shape | ✓ Good — v5.28.2 fixed it in two phases and the announcement went GO on 2026-11-08 |
| A connector reads `ran` only if a target answered; a skip emits an ADVISORY scan-error row that counts in the score (235.3 D-01..D-07) | "Ran with zero rows" was indistinguishable from "clean"; the 5.28.1 missing-binary rule already set the precedent | ✓ Good — backstop red on pre-fix code; ⚠️ F1: forwarding the in-band rows broke the Executive Skipped badge when a row has no category |
| GO evidence for 5.28.2 is a two-pass chaos-lab GUI walkthrough of the exact candidate before the tag (235.4 D-05..D-11) | Unit tests had passed while the 5.28.1 defect was live in the GUI | ✓ Good, with a limit — the published wheel matched the candidate, but neither pass produced an in-band error row, so F1 went unseen until the audit |
| Move every open item into one ledger, `.planning/LEDGER.md` (operator, 2026-11-06) | HORIZON's ledger, todo folders and backlog folders disagreed on what was open | ✓ Good — gated by `test_ledger_completeness.py`; one dashboard vitest gate still read HORIZON.md and kept Dashboard Quality red on `main` from PR #74 until the v5.28.2 close fixed it |
| Re-verify `snmp_meta` and `hardware_meta` against their sources rather than accept REL-15 by override, then ship the re-read text as 5.29.2 (operator, 2026-11-21) | The 5.29.0 and 5.29.1 wheels carried catalog text nobody had re-read; an override would have extended a stale attestation | ✓ Good — browser reads of the bot-blocked vendor sources worked; Cisco SNMP re-rated `partial` |
| Cap `sslyze<7` in 5.29.2 instead of migrating to `SUPPORTED_GROUPS` in a patch release (2026-11-29) | sslyze 7.0.0 silently turned every fresh-install sslyze TLS scan into the built-in fallback; the cap is a one-line fix, the migration is not | — Pending — the cap holds; the migration and a loud failure on sslyze errors are P2 ledger rows |
| No interim notice or yank for 5.29.0/5.29.1; ship 5.29.2 instead (operator, 2026-11-29) | The window between the fix and the next release was short and nobody was expected to install in it | ✓ Good — 5.29.2 published the same day |
| Close the milestone audit's blocker as 5.29.3 before `/gsd-complete-milestone` rather than accept it as debt (operator, 2026-11-30) | B1 was the same credential-exposure class as a published advisory whose text said "fully patched" | ✓ Good — fixed, published and the advisory corrected within a day |
| A target parser must agree with whatever reads the value downstream, not share one parser everywhere (5.29.3) | Image-ref user parts may hold `/`, but URL fields are read by `urlsplit`, which ends the authority at the first `/` | ✓ Good — the dashboard preflight was left on its first-`/` split on purpose |
| Remove the chaos-lab private keys from the tree only, with no history rewrite, and generate every key at lab bring-up (operator, Phase 246 D-01) | Force-pushing a public `main` costs more than throwaway keys in history; a regenerated lab trusts none of the old keys | ✓ Good — `gen_lab_certs.sh` plus a content-scan gate; 0 tracked keys |
| Support sslyze 6 and 7 through a feature-detecting `sslyze_compat` shim (`sslyze>=6.2,<8`) and make every fallback visible (Phase 246) | The `<7` cap from 5.29.2 only postponed the `SUPPORTED_GROUPS` migration, and a silent fallback had already broken published releases once | ✓ Good — `sslyze_fallback` marker and once-per-scan warning |
| Dismiss the dev-only Dependabot alerts with no in-range fix as tolerable_risk (Phase 246-07) | They reach only the a11y/E2E harness through puppeteer-core 24, not the shipped bundle | ✓ Good — 0 open alerts; the puppeteer 24→26 lockfile tangle is ledgered |
| Close a phase as the first commit on the next branch, recorded against `main`'s post-merge CI, instead of a separate close PR (2026-12-02, after CI sharding, PR #109) | Each close PR waited on the full suite again for a planning-only change | ✓ Good — used for 245, 246 and 247 |
| Fix the first v5.30 audit's five warnings as Phase 247 before completing the milestone, rather than carry them as debt (2026-12-03) | W1 made a read-only CLI command create a second DB that then blocked `db migrate` and the dashboard | ✓ Good — W1–W5 CLOSED on re-audit; the re-check found one new seam (N1, sensor push) |
| Ship Phase 247 and the N1 sensor fix early as 5.30.1, before the milestone's own work (v5.31 open, 2026-12-04) | 247's fixes sat unreleased on `main`, and N1 made the console count error-only rows as clean endpoints | ✓ Good — 5.30.1 published 2026-12-04, the first day of the milestone |
| Derive the sensor wire format from the `CryptoEndpoint` model with a run-time column gate, instead of a hand-kept field list (Phase 248) | N1 happened because a hand-kept serialiser had never carried the error fields | ✓ Good — a new column fails the gate until it is pushed or excluded with a reason |
| Add dashboard controls only for settings that take effect: Phase 249 before Phase 250 (v5.31 open) | A control for an inert setting is a no-op control, the defect class 250 was removing | ✓ Good — `scan.retry` retired with a named warning rather than given a control |
| Keep server-wide settings on a token-protected admin page with a layered, fail-closed resolver, separate from per-scan New Scan fields (Phase 250) | Server policy must not be settable per scan, and a missing or bad value must not open anything up | ✓ Good — admin notification env names are limited to `QUIRK_NOTIFY_` (A-08); W-1 found one ingest path that skips the layer (P3) |
| Bare `quirk` opens the dashboard on a TTY and exits 2 without one; the wizard moves to `quirk wizard` (operator, Phase 251) | The product is dashboard-first, CLI-complete | ✓ Good — documented as a migration note in the 5.31.0 CHANGELOG |
| Label CNSA 2.0 2030/2033 as QU.I.R.K. planning windows rather than verified deadlines (Phase 253 D-10) | The primary source returns 403 to non-browser agents and secondary sources are not accepted | ✓ Good — a source-scan gate stops the claim from returning; primary-source verification ledgered (P3) |
| Complete v5.31 and accept the audit's W-1..W-3 as P3 debt rather than add a cleanup phase (operator, 2026-12-06) | No blocker and no broken flow; each warning was a partial surface, not a failed requirement | — Pending; W-1..W-3 and the hw_cve P2 are ledgered for the next milestone |
| Run the score-changing phases 255 → 256 → 257 → 258 in sequence, each recording its own score movement, and decide `SCORING_VERSION` once in 258 (v5.32 open, 212 §8) | A score number frozen in a tag must have been measured against the code that ships | ✓ Good — one consolidated four-column measurement; `SCORING_VERSION` 4.1 with an explicit "not comparable" note in the 5.32.0 CHANGELOG |
| Produce CLI report and dashboard findings from one shared evaluator per protocol family, and match the divergence gate on (host, port, severity, canonical title) with exact per-family counts (Phase 256) | Kerberos, DNSSEC, S/MIME and AD CS weaknesses lowered the score while the report named none of them | ✓ Good — zero undispositioned divergences; two derivers still feed the score, guarded by parity tests (W-2, P3) |
| An open MEDIUM finding limits the score to 95 (Phase 258, SCORE-23) | A score of 100 with an open MEDIUM finding and partial domains read as "nothing left to do" | ✓ Good — shipped in 5.32.0 as part of `SCORING_VERSION` 4.1 |
| Record each scan's calibration on its own row and score every surface from that row, not from the current config (Phase 258) | The same scan showed different numbers on the headline, Trends, Compare and the merged view | ✓ Good — a run-time AST gate routes all 29 score calls; A-05 re-scoring of old sensor sessions accepted for now, fix in v5.33 |
| Match firmware CVE ranges with a train-aware comparator that fails closed on an unknown train (Phase 259) | A numeric compare across IOS/Junos trains would invent matches; a silent no-match hides real ones | ✓ Good — the lab Cisco IOS device gets its two CVEs; reports listing hardware from other scans in a shared DB shipped as a documented known defect |
| Ship 5.32.0 with the hardware-from-other-scans defect documented and a one-DB-per-engagement workaround, and make the fix the first v5.33 phase (Phases 259/261) | The fix needs a `scan_id` on hardware rows, a schema change too large for the release phase | — Pending; first v5.33 phase, with W-3 as companion |
| Complete v5.32 and accept the audit's five integration warnings as ledger rows, moving the 258 HUMAN-UAT items to v5.33 (operator, 2026-12-21) | No blocker and no broken flow; each warning is a partial leg, and the 258 items are visual confirmations of tested behaviour | — Pending; W-3 (P2), four P3 rows and `261209-phase-258-human-uat-pending` stay open for v5.33 |
| Add `scan_run_id` and `push_payload_id` to hardware rows; per-scan surfaces read only that scan's rows, fleet surfaces stay fleet-wide and say so, and pre-5.33 rows read "Scan not recorded" (Phase 262 D-01..D-07) | Every report in a shared DB listed every device ever seen, a cross-engagement disclosure | ✓ Good — closed `261209-scan-report-lists-hardware-from-other-scans`; legacy NULL rows appear only on fleet views |
| Derive CBOM FIPS 140-3 status from a cited, date-gated approved-algorithm table, never from the post-quantum level (Phase 263 D-01..D-08) | `approved` meant "NIST PQ level >= 1", wrong in both directions | ✓ Good — new 365-day catalog `fips_approved.py`; X25519, SSH ML-KEM hybrids and judgement-call rows ledgered for NIST rulings |
| Score each past sensor session with the newest merge run at or after its scan time, falling back to balanced with a note rather than a later run (Phase 264 D-01..D-03) | Old sessions were re-scored with the newest calibration (258 IN-07) | ✓ Good — fallback is common (auto-merge waits for all sensors; air-gap never auto-merges), shown with a note |
| A mail port that does not offer STARTTLS is an assessed HIGH finding, not a scan error (Phase 265 D-01/D-02) | Missing STARTTLS is the plaintext exposure itself | ✓ Good — HIGH caps the score near the top of MODERATE; `SCORING_VERSION` stays 4.1 |
| Relabel `http_creds` as a MEDIUM spec-level statement and never send a credential to an `http://` URL to test it (Phase 266 D-06/D-07) | The old HIGH claimed a test that was never run | ⚠️ Revisit — the row has no rendered finding title (`261223-fuzz-http-creds-row-has-no-rendered-finding-title`, P2) |
| Run 262–266 autonomously on one stacked branch, each phase verified against branch CI at its own HEAD, close commit first on the next phase, one milestone PR (operator, 2026-12-21) | One PR instead of five full-suite waits | ✓ Good — PR #134 merged 2026-12-23; batched HUMAN-UAT at one checkpoint found and fixed the rootDSE scope bug before merge |
| Complete v5.33 and accept the audit's two warnings and 40 P3 rows as ledgered debt (operator, 2026-12-23) | No blocker, 6/6 seams connected, FUZZ-06 holds as written | — Pending; `261223-fuzz-http-creds-row-has-no-rendered-finding-title` (P2) opened for v5.34 |
| Make every REST fuzz row at MEDIUM or above a finding and bump `SCORING_VERSION` to 4.2 (Phase 271) | Documented results reached no surface, so the score ignored them | ✓ Good — 74 to 30 and 74 to 61 measured on `--fuzz` scans; other scans unchanged |
| Fix the audit's two P2 findings and ship 5.34.1 before archiving, amending 269 D-08 (operator, 2026-12-27) | The milestone's goal was that surfaces tell the truth, and two did not | ✓ Good — verified 5/5; four P3 Compare edge cases ledgered |
| /print labels QRAMM state per practice area (operator, 2026-12-26) | An unanswered practice reads as self-assessed | — Pending; next milestone, `261226-qramm-print-unanswered-practice-self-assessed` |
| v5.35 is Detection Truth, ahead of Lab Truth and Dashboard Parity (operator, 2026-12-27) | A missed weakness or a false "Clean" costs a client more than a lab or parity gap | ✓ Good — 30/30 requirements, 7/7 seams wired; shipped as 5.35.0 and 5.35.1 |
| OpenAPI rows become findings, and OpenAPI and REST fuzz facts are charged once, under `SCORING_VERSION` 4.3 (operator, 2026-12-27) | One scoring change for clients to absorb; some scores rise and some fall | ✓ Good — measured once over the final rows (172 estates: 6 rose, 12 fell) and named in the 5.35.0 notes |
| Insert Phase 280.1: the LDAP connectors use TLS for `ldaps://` and read every certificate option; ship 5.35.1 with an advisory and yank 5.28.0 to 5.35.0 (operator) | Credentials crossed the wire in clear to targets written as TLS | ✓ Good — wire check on both published wheels; GHSA-5xmm-wwjq-x86g public |
| Complete v5.35 and accept the audit's tech debt as ledgered (operator, 2026-12-30) | No blocker; both P2 rows found are older than the milestone | — Pending |

---
*Last updated: 2026-12-30 after the v5.35 Detection Truth milestone close (shipped as 5.35.0 and 5.35.1); previously 2026-12-27 at the v5.35 Detection Truth milestone open; previously 2026-12-27 after the v5.34 Operator Surfaces Truth milestone close (shipped as 5.34.0 and 5.34.1); previously 2026-12-24 at the v5.34 Operator Surfaces Truth milestone open; previously 2026-12-23 after the v5.33 Evidence Truth milestone close (shipped as 5.33.0); previously 2026-12-21 at the v5.33 Evidence Truth milestone open; previously 2026-12-21 after the v5.32 Report Truth milestone close (shipped as 5.32.0); previously 2026-12-06 at the v5.32 Report Truth milestone open; previously 2026-12-06 after the v5.31 Settings Truth milestone close (shipped as 5.30.1 and 5.31.0); previously 2026-12-04 at the v5.31 milestone open*

## Evolution

This document evolves at phase transitions and milestone boundaries.

**After each phase transition** (via `/gsd:transition`):
1. Requirements invalidated? → Move to Out of Scope with reason
2. Requirements validated? → Move to Validated with phase reference
3. New requirements emerged? → Add to Active
4. Decisions to log? → Add to Key Decisions
5. "What This Is" still accurate? → Update if drifted

**After each milestone** (via `/gsd:complete-milestone`):
1. Full review of all sections
2. Core Value check — still the right priority?
3. Audit Out of Scope — reasons still valid?
4. Update Context with current state
