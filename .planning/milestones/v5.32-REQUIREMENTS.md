# Requirements: QU.I.R.K. — v5.32 Report Truth

**Defined:** 2026-12-06
**Core Value:** A consulting-grade cryptographic inventory whose findings a consultant can hand to a
client without qualification. That includes every number the tool shows being correct on every
surface that shows it.

**Milestone goal:** every finding, severity, CBOM component and score in a client deliverable is true,
and the CLI report and the dashboard say the same thing. Firmware CVE correlation reaches the devices
SNMP, SSH and HTTP identify, the security and test gates that guard the API check what they claim to
check, and 5.32.0 ships before the `hw_cve` catalog goes stale on 2027-01-05.

**Operator scoping decisions (2026-12-06 kickoff, after the PM review of `.planning/LEDGER.md`):**
- Scope: "Report Truth" (Scope A of `.planning/research/v5.32-PM-REVIEW.md`, Phases 255–261), as
  recommended: classification and CBOM correctness first, then report and dashboard agreement, score
  inputs, one calibration profile for every score, firmware CVE reach, security and gate integrity, and
  the 5.32.0 release.
- Scope B ("Detection Truth") is the v5.33 candidate and Scope C ("Lab & Operator Surfaces") the v5.34
  candidate; both are listed under Future Requirements. The `999.136` security screening runs inside this
  milestone (SECG-06) so that Scope B can start unblocked.
- The ledger reprioritisation from the review was applied before this file was written (`afc3c9be`):
  four rows raised to P1 (DNSSEC ECDSA quantum-safe in the CBOM, the false CRITICAL on a P-256 SAML
  certificate, ML-DSA certificates dropped as scan errors, the API-auth route gates that inspect 0 routes
  in CI), nine raised P3 → P2, ten lowered P2 → P3, `999.121` and the lab profile-cert row closed DONE,
  four rows marked DUPLICATE. `.planning/LEDGER.md` now reads 321 open: 4 P1, 85 P2, 232 P3, 0 P0.
- Every P2 row was re-verified against `main` at `d9347458` before scoping (2026-12-06): 87 open with live
  `file:line`, 2 already fixed and closed, 6 not decidable from source alone (none of those six is in scope).
- Research was skipped: every item is a re-verified defect with `file:line` evidence and a fix shape.
  Per-phase research still runs in `/gsd-plan-phase`.
- The milestone-boundary version-drift audit was clean apart from one stale block: README's "What's New"
  stops at v5.29 (DOCS-06). Pins, title, UAT-SERIES, CHANGELOG and pyproject all read 5.31.0.

**Sequencing constraint (212 §8, re-scoring inside a tag freezes an unmeasured number):** Phases 255–258
change score inputs (legacy-TLS tiers, ML-DSA certificate credit, findings ported into the CLI report,
evidence counters, calibration threading). They run in order, each records the score movement it causes,
and Phase 258 closes with one consolidated re-measurement and a `SCORING_VERSION` decision (SCORE-23).
Phase 261 cuts the tag and changes no score code.

**Decisions owed to discuss passes (not decided here):** which surface is right for the Kerberos, DNSSEC
and HTTP/mTLS-pair divergences (256); whether the old-OpenSSL PQC advisory keeps counting as hybrid
(PQC-02 D-05, 257); report key reuse scoped to the scan, reversing D-03's global choice (258); how far
the firmware version extractor reaches over SSH banners (259); the `999.124` spike shape (260); README
"What's New" per-version block or a pointer to the CHANGELOG (255).

**Public-repo note:** ROADMAP.md, PROJECT.md, STATE.md, REQUIREMENTS.md and LEDGER.md are tracked in a
public repo. `999.124` keeps its generic title here; if the `999.136` screening (SECG-06) marks a member
sensitive, its detail goes only to `.planning/security-embargo/LEDGER-PRIVATE.md`. Nothing from
`.planning/security-embargo/` may be copied into a tracked file.

---

## v5.32 Requirements

### Classification and CBOM correctness (CLASS, CBOM, DOCS)

- [x] **CLASS-01**: The CBOM and every surface that reads the classifier rate the DNSSEC ECDSA algorithms
  13 and 14 (`ecdsap256sha256`, `ecdsap384sha384`) quantum-vulnerable (NIST PQ level 0), as the SSH ECDSA
  entries already are. Source: `261012-doc224-dnssec-ecdsa-algorithms-classified-quantum-safe` (P1).
- [x] **CLASS-02**: A P-256 or P-384 SAML signing certificate is assessed by the elliptic-curve rules and
  never raises the CRITICAL "Weak SAML signing certificate" meant for short RSA keys; an RSA key under 2048
  bits still does. Source: `261201-saml-p256-certificate-reported-weak-critical` (P1).
- [x] **CLASS-03**: The TLS scanner records an ML-DSA leaf certificate's key type, signature algorithm and
  expiry instead of a scan error; a signature hash it cannot name (ML-DSA, MD2, MD4) never raises; and the
  endpoint earns the PQC certificate credit. Sources: `261013-doc224-tls-scanner-drops-ml-dsa-certificates`
  (P1), duplicate `261027-tls-scanner-ml-dsa-leaf-raises-unknown-key-type`.
- [x] **CLASS-04**: The "SSH quantum planning advisory" fires only for an SSH service whose offered key
  exchange is classical-only (host keys do not gate it: every deployed SSH host key is classical, and a host
  key is authentication, not harvest-now-decrypt-later exposure; orchestrator ruling A-01, Phase 255), not
  for every SSH service. Source: `261013-doc224-ssh-advisory-ignores-negotiated-algorithms`.
- [x] **CLASS-05**: A supported-versions list holding only legacy TLS is rated HIGH even when the
  negotiated `tls_version` is empty, and the evidence `legacy_tls_count` counts the SSLv2/SSLv3-only tier,
  so an SSLv3-only endpoint never scores above a TLS 1.0-only one. Sources:
  `261116-max-legacy-tls-missing-version-falls-to-low-tier`, `261116-legacy-tls-count-ignores-ssl-max-tier`.
- [x] **CLASS-06**: The report narrative matches DES as a whole word, so a "TLS-designated" finding never
  gets the DES narrative. Source: `261013-doc224-report-narrative-des-substring-matches-designated`.
- [x] **CLASS-07**: CMVP certificate 4885's curated vendor and match hint name the module's real vendor,
  re-verified by hand against the NIST CSRC source (never with `quirk compliance cmvp refresh`). Source:
  `261115-cmvp-4885-curated-vendor-and-match-hint-say-wolfssl`.
- [x] **CBOM-05**: The CBOM emits no protocol component for a PQC ADVISORY row or for a refused or
  timed-out email probe row; the golden CBOM fixtures are regenerated and the inventory a client receives
  shrinks by exactly those phantom components. Sources:
  `261013-doc224-cbom-pqc-advisory-phantom-protocol-component`,
  `261015-xsurf-cbom-emits-tls-component-per-unanswered-email-row`.
- [x] **DOCS-06**: README's "What's New" covers v5.30 and v5.31 (or is replaced by a pointer to the
  CHANGELOG and release notes, per the 255 discuss pass), and the score "Known defect" paragraph points at a
  section that exists. Source: v5.32 doc review D-1 (ledger row owed at kickoff).
- [x] **DOCS-07**: `docs/report-interpretation.md` describes the hardware "Planning Window" column, the
  planning-window advisory note and the new hardware `remediation` strings; the doc-claim ledger gate is
  green and the vault copy is synced. Source: v5.32 doc review G-1 (ledger row owed at kickoff).
- [x] **DOCS-08**: The vault hub `_QUIRK-Hub.md` links every phase note under `Phases/` (including
  241–247), and the three non-phase notes in `Phases/` move to a reference folder with no dead wikilink
  left. Source: v5.32 doc review V-1, V-2 (ledger row owed at kickoff).

### Report and dashboard agreement (AGREE)

- [x] **AGREE-01**: The CLI report (HTML, DOCX, PDF and technical markdown) lists Kerberos and DNSSEC
  weaknesses as findings with the same title and severity the dashboard shows, and both surfaces score one
  KDC or zone the same. Sources: `260927-kerberos-dnssec-may-share-the-saml-cli-reporting-gap`,
  `261115-kerberos-weak-etype-dashboard-only-score-divergence`, `261115-dnssec-dashboard-only-score-divergence`.
- [x] **AGREE-02**: S/MIME and AD CS weaknesses that the scanners rate appear as findings in the report and
  on the dashboard. Source: `261013-doc224-smime-adcs-severities-never-surface-as-findings`.
- [x] **AGREE-03**: An HTTP row beside an mTLS-required TLS row carries one severity on both surfaces, as
  decided in 256-CONTEXT.md. Source: `261115-http-mtls-pair-dashboard-only-score-divergence`.
- [x] **AGREE-04**: The report and the dashboard Findings page show one finding population: the report-only
  MEDIUM "TLS certificate uses quantum-vulnerable RSA key" and LOW "Legacy TLS cipher suites accepted"
  findings, and the scan-error findings for errored TLS/HTTP rows, appear on both or on neither. Sources:
  `261116-report-only-medium-low-population-gap`, `261116-errored-tls-http-rows-absent-from-dashboard-findings`.
- [x] **AGREE-05**: A TLS failure after a successful handshake keeps the findings already observed (legacy
  version, expired certificate and the rest) and records the error beside them, not instead of them. Source:
  `261116-post-handshake-tls-failure-drops-observed-findings`.
- [x] **AGREE-06**: A broker endpoint with a weak cipher yields one "Weak cipher suite on broker TLS
  endpoint" finding, and History and Trends report the same HIGH count. Source:
  `261120-duplicate-broker-weak-cipher-findings`.
- [x] **AGREE-07**: The severity divergence gate keys on canonical finding titles, one disposition cannot
  absorb unrelated residuals at its key, and the gate reports zero undispositioned divergences; the
  `999.132` umbrella closes or narrows to named members outside v5.32. Sources:
  `261116-divergence-gate-title-blind-and-disposition-absorbs-residuals`, `999.132`.

### Score inputs (SCORE)

- [x] **SCORE-15**: The evidence `scan_error_count` excludes liveness-skip, closed-port and advisory rows,
  and a liveness pre-pass row is never an INFO finding. Sources:
  `261013-doc224-liveness-skip-rows-lower-score-and-become-findings` (canonical),
  `261027-scan-error-count-includes-closed-and-advisory-rows` (DUPLICATE).
- [x] **SCORE-16**: The bearer weak-algorithm counter asks the classifier, so a quantum-safe ML-DSA token
  is not counted weak. Source: `261013-doc224-bearer-weak-alg-counter-ignores-classifier`.
- [x] **SCORE-17**: The legacy-TLS roadmap trigger and score lift key on the legacy-TLS evidence, not on
  the count of LOW findings. Source: `261012-doc224-legacy-tls-roadmap-and-lift-still-use-low-severity-proxy`.
- [x] **SCORE-18**: The EO 14412 burndown counts TLS and SSH key-exchange findings under key establishment.
  Source: `261013-doc224-burndown-tls-ssh-kex-never-reaches-key-establishment`.
- [x] **SCORE-19**: The old-OpenSSL PQC advisory either stops counting as a hybrid detection or keeps
  counting under PQC-02 D-05 with the reason recorded in 257-CONTEXT.md and stated in
  `docs/report-interpretation.md`. Source: `261012-doc224-pqc-probe-old-openssl-advisory-counted-as-hybrid`.
- [x] **SCORE-20**: The PQC probe's extra TLS row is never counted as a failed handshake or as a key-reuse
  member. Source: `261013-doc224-pqc-probe-tls-row-counted-as-failed-handshake`.
- [x] **SCORE-21**: QRAMM stale detection compares answer values, so changing an answer without changing
  the number answered marks the score stale. Source: `261027-qramm-stale-detection-compares-counts-not-values`.
- [x] **SCORE-22**: The `999.131` and `999.139` umbrellas close, or narrow to named members outside v5.32
  with the reason recorded, and the scoring code comments stop quoting stale weight sums and line numbers.
  Sources: `999.131`, `999.139`, `261012-doc224-stale-scoring-weight-and-technical-line-comments`.
- [x] **SCORE-24**: A domain assessed for the first time enters the headline score at the mean of the domains
  already assessed, not at 25/25, so a clean first row no longer raises the score while the domain's weaknesses
  still lower it (behaviour when no domain is yet assessed is decided in 257-CONTEXT.md). The pin
  `test_newly_assessed_domain_step_is_deliberate_coverage_credit` changes to assert the new property, and the
  ladder movement is part of SCORE-23's measurement. Source:
  `261027-score-newly-assessed-domain-step-is-coverage-credit` (operator decision 2026-12-06: neutral entry).
- [x] **SCORE-25**: A DNSSEC zone whose DNSKEY query is answered with SERVFAIL, REFUSED or any rcode other than
  NOERROR, or is not answered, is never recorded as an unsigned zone or reported as "DNSSEC: NONE"; it is recorded
  as an unanswered target. Source: `261208-dnssec-servfail-reported-as-unsigned-zone-high` (added 2026-12-08 from
  the Phase 256 HUMAN-UAT, 257-CONTEXT D-34..D-39).
- [x] **SCORE-26**: A port is recorded as a plaintext Kafka listener only when it answers a Kafka ApiVersions request
  with a well-formed reply, so a Redis, AMQP or TLS port never gets "Plaintext Kafka listener detected". Source:
  `261208-kafka-plaintext-probe-claims-any-open-port` (added 2026-12-08, 257-CONTEXT D-34..D-39).
- [x] **SCORE-27**: A port is recorded as a plaintext AMQP listener only when it answers the AMQP protocol header
  with a well-formed AMQP reply, so a TLS, Redis or Kafka port never gets "Plaintext AMQP listener detected". Source:
  `261208-amqp-plaintext-probe-accepts-any-reply` (found live in 257-06, 2026-12-08; 257-CONTEXT A-03).

### One calibration profile (CAL, SCORE)

- [x] **CAL-01**: The dashboard headline score applies the scan's `calibration_overrides` and the profile
  stored with that scan, not the newest run's profile. Source:
  `261013-doc224-dashboard-score-ignores-calibration-overrides-and-scan-profile`.
- [x] **CAL-02**: Trends, Compare, merged per-segment and overall scores, and notifications compute every
  score with the scan's stored profile and overrides, so one scan has one number on every surface. Sources:
  `BACK-60`, `261102-calibration-profile-ignored-on-trend-compare-merge-notify`.
- [x] **CAL-03**: A merged sensor score honours each sensor's connector coverage skips. Source:
  `261106-merged-sensor-score-ignores-connector-coverage-skips`.
- [x] **CAL-04**: The report's Key Reuse section counts endpoints within the reported scan, so a rescanned
  endpoint never forms a reuse cluster; any cross-scan view is a separately labelled section, per the
  decision recorded in 258-CONTEXT.md. Source: `261013-doc224-report-key-reuse-counts-endpoints-once-per-scan`.
- [x] **CAL-05**: The CLI technical report renders the burndown and the closure refusal, and the dashboard
  Roadmap shows the closure refusal instead of a burndown table when closure is refused. Sources:
  `261013-doc224-cli-technical-report-never-renders-burndown`,
  `261013-doc224-dashboard-burndown-hides-closure-refusal`.
- [x] **CAL-06**: `quirk.validate` accepts every intelligence file QU.I.R.K. writes, including the roadmap
  dict. Source: `261012-quirk-validate-rejects-its-own-intelligence-roadmap`.
- [x] **SCORE-23**: Before Phase 261 starts, one recorded measurement re-runs the score ladder and the
  pinned-score fixtures over the 255–258 changes, names every score that moved and why, and records a
  `SCORING_VERSION` decision (bumped, or unchanged with a written reason); the CHANGELOG `[Unreleased]`
  notes each movement. Source: the 212 §8 rule (re-scoring inside a tag freezes an unmeasured number).

### Firmware CVE reach (HWCVE)

- [x] **HWCVE-01**: Firmware CVE correlation reads a version from SNMP `sysDescr` and from HTTP and SSH
  banners for at least Cisco IOS, FortiOS, PAN-OS and JunOS, compares it with a train-aware comparator
  (`15.2(4)M3` is not a dotted version), and the hwcompat lab's Cisco IOS 15.2(4)M3 agent gets its catalog
  CVE matches; where SSH banners carry no version, the reach is documented as partial rather than claimed.
  Source: `261206-hw-cve-version-ranges-unreachable-for-snmp-ssh-http-devices` (P2).
- [x] **HWCVE-02**: A `hw_cve` catalog entry can hold several affected branches, each with its own fixed
  release, and every Junos branch of CVE-2021-0283 matches correctly. Source:
  `261206-hw-cve-single-boundary-cannot-express-multi-branch`.
- [x] **HWCVE-03**: The bulk SNMP sweep applies the `HARDWARE_MATRIX` PQC lookup that fingerprint Step 3
  applies, so a device the sweep identifies carries a PQC status. Source:
  `261206-snmp-sweep-skips-catalog-pqc-lookup`.
- [x] **HWCVE-04**: The dashboard Export PDF (`/print`) carries a Hardware PQC Advisory section that agrees
  with the CLI report's. Source: `261206-dashboard-export-pdf-has-no-hardware-advisory` (v5.31 audit W-3).

### Security and gate integrity (SECG)

- [x] **SECG-01**: The three API-auth gates walk routes recursively, including FastAPI's included routers,
  assert a non-zero count of `/api/` routes under the FastAPI version CI resolves, and the stale AUTH-02 xfail
  is removed. Source: `261110-api-auth-route-gates-vacuous-under-fastapi-included-router` (P1).
- [x] **SECG-02**: `quirk sensor enroll` refuses a `sensor.yaml` with a repeated key (QRK-CONFIG-005)
  instead of swallowing the error and re-enrolling. Source: `261205-sensor-enroll-duplicate-key-reenrolls`.
- [x] **SECG-03**: `999.124` is resolved through its recommended spike, with a regression test; the public
  row keeps its generic title, and any detail the screening marks sensitive lives only in the private
  ledger. Source: `999.124`.
- [x] **SECG-04**: `safe_str` redacts AWS access key ids (`AKIA`/`ASIA` followed by 16 characters) in log
  and error text. Source: `261107-safe-str-misses-aws-access-key-ids`.
- [x] **SECG-05**: The UAT citation gate's child pytest runs with `-m ""`, so no cited slow node is
  deselected. Sources: `261201-uat-citation-child-pytest-deselects-slow` (canonical),
  `261118-uat-substitute-runner-runs-slow-citations` (DUPLICATE).
- [x] **SECG-06**: Every `999.136` member todo carries a recorded security-screening verdict (sensitive or
  not), sensitive detail is moved to the private ledger, and the v5.33 Detection Truth candidates can be
  planned without a further screening pass. Source: `261106-999-136-members-need-security-screening`.
- [x] **SECG-07**: One bad schedule cannot stop the scheduler daemon: a schedule whose config is partial or
  whose DB-path resolution exits is recorded as a failed run with a reason, and the daemon keeps dispatching the
  other schedules. Sources: `261203-scheduler-resolver-exit-stops-daemon`,
  `261204-scheduler-dispatch-keyerror-on-partial-scan-config` (operator added to Phase 260 at kickoff).

### Release 5.32.0 (REL)

- [x] **REL-21**: All six catalogs with a cadence of 90 days or less (`hw_cve`, QRAMM, CMVP, `snmp_meta`,
  `hardware_meta`, `pqc_deadlines`) are re-verified against their `source_url` and green at the release
  commit; if the release slips past about 2026-12-28, `hw_cve` and QRAMM are re-verified in a standalone
  `chore:` commit before 2027-01-05; a dated `hw_cve` recheck (about 30 days after the release) is recorded in
  STATE.md; and the CISA/NIST CBOM minimum-elements watch (due 2027-03-19) is re-checked, with ledger rows
  filed for any gap if the guidance has been published. Sources: CLAUDE.md staleness cadence,
  `cbom-cisa-minimum-elements-watch`.
- [x] **REL-22**: `v5.32.0` is tagged and published to PyPI and GitHub Releases, targeted for 2026-12-31 or
  earlier, and UAT-1-02 passes on the published wheel; the CHANGELOG and release notes name every score and
  CBOM output change with SCORE-23's measurement, and list the items still open (the cloud-init VM boot and the 258 HUMAN-UAT items). UAT-251-17 and UAT-251-18
  (PASS on the operator's 2026-12-07 walkthrough, D-08) and the 252 Part 3 SNMPv3 authNoPriv badge (checked live
  against a lab agent, D-07) are no longer on that list; this wording was changed at the Phase 261 close
  (261-CONTEXT D-07, D-08).
- [x] **REL-23**: The six stale UAT-SERIES results are re-run or re-dispositioned, `docs/release-process.md`
  no longer tells the releaser to run towncrier, and the 252 Part 3 authNoPriv badge has a recorded
  decision: an authNoPriv-only lab agent (with `lab.sh`, the lab README and the oracle updated in the same
  change) or formal acceptance of the automated coverage. Sources: `261106-uat-series-stale-results`,
  `261109-release-process-towncrier-step-stale`.

## Future Requirements (v5.33 and v5.34 candidates)

**Scope B, "Detection Truth" (v5.33 candidate):** scanners record what is on the wire, and the operator can
see what was and was not probed.
- Mail and broker detection: `261013-doc224-smtp-without-starttls-is-a-scan-error-not-an-assessment`,
  `email-scanner-host-derivation-is-invisible-to-operators`,
  `261015-xsurf-resume-path-email-filter-drops-five-of-six-labels`,
  `261110-plaintext-redis-reads-tls-handshake-blocked`, P3 `261110-redis-tls-row-never-recorded`.
- Identity detection: `261023-detect-kerberos-ip-literal-target-used-as-realm`,
  `261023-detect-kerberos-ldap-leg-and-input-hardening`, `261024-detect-kerberos-sweep-kernel-check-strength-and-comment`,
  `261110-adcs-minimal-key-size-attr-aborts-template-enumeration` (P3), `kerberos-udp-probe-times-out-falls-back-to-tcp`.
  A new `kerberos.realm` key needs dashboard parity.
- API and fuzzer detection: `261013-doc224-fuzz-url-spec-never-fuzzed`,
  `261023-detect-rest-fuzzer-attaches-no-auth-credential`, `261013-doc224-fuzz-budget-accepts-zero-and-negative`,
  `261013-doc224-http-creds-finding-not-tested` (screened not sensitive by SECG-06: a finding-accuracy gap).
- Ops logging and closure evidence: `261013-doc224-otics-suppression-log-line-never-printed`,
  `261016-closure-evidence-shape-residue`, `999.138` (fast-mode TLS closure, an operator decision).
- The rest of the `999.136` umbrella.

**Scope C, "Lab & Operator Surfaces" (v5.34 candidate):** the chaos lab comes up clean and matches its
oracles, and the dashboard's secondary surfaces tell the truth.
- Chaos-lab bring-up and oracle re-measure: `999.119` members, `261105-chaos-lab-full-bringup-defects`
  (defects 3–4), `261111-chaos-lab-fixtures-diverge-from-oracles`, `261109-multihost-oracle-remeasure-39-targets`,
  `261023-chaos-lab-kerberos-profile-healthcheck-and-port-88`, `261110-reg-distributed-e2e-non-uuid-ids-and-shared-token`,
  `261012-doc224-chaos-lab-scanner-cannot-reach-fixtures`.
- Dashboard state truth: `999.137` members, `261013-doc224-exposure-map-tab-ignores-unavailable-reason`,
  `a1-copy-conflates-no-theme-with-cannot-determine`, `261116-compare-shows-incomplete-scan-numbers`, `999.111`.
- Export PDF truth: `261120-export-pdf-unresolved-scan-id-reports-dashboard-012`,
  `261120-export-pdf-latest-not-pinned-to-displayed-scan`, `261116-print-coverage-raw-reasons-and-disabled-count`.
  The review suggests this phase as an optional add-on to v5.32 if Phase 258 finishes early.
- Notifications, ticketing and sensors: `999.135`, `999.134`, `261012-doc224-ticket-create-exits-0-when-every-dispatch-failed`,
  and the v5.31 audit P3s `261206-sensor-ingest-lifecycle-alerts-ignore-admin-notifications`,
  `261206-clone-drops-single-value-credentials-silently`.
- Accessibility design calls: `999.118` (operator colour decisions).

**Open P2 rows not in any scope yet (named so they are not lost):** `finding-item-id-not-unique-per-finding`,
`999.133`, `261105-report-sections-per-enabled-connector` (feature),
`261201-cloud-init-venv-vm-boot-unverified` (human UAT, needs a real Ubuntu VM).

## Out of Scope

| Item | Reason |
|------|--------|
| A social announcement for 5.32.0 | Not part of this milestone; the release ships without a launch post |
| Any score-formula change inside Phase 261 | 212 §8: re-scoring inside a tag freezes an unmeasured number; score changes end at SCORE-23 |
| Scopes B and C | v5.33 and v5.34 candidates (see Future Requirements) |
| `docs/api-reference.md` | Already ledgered (`261205-api-reference-doc-missing`, P3) |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| CLASS-01 | Phase 255 | Complete |
| CLASS-02 | Phase 255 | Complete |
| CLASS-03 | Phase 255 | Complete |
| CLASS-04 | Phase 255 | Complete |
| CLASS-05 | Phase 255 | Complete |
| CLASS-06 | Phase 255 | Complete |
| CLASS-07 | Phase 255 | Complete |
| CBOM-05 | Phase 255 | Complete |
| DOCS-06 | Phase 255 | Complete |
| DOCS-07 | Phase 255 | Complete |
| DOCS-08 | Phase 255 | Complete |
| AGREE-01 | Phase 256 | Complete |
| AGREE-02 | Phase 256 | Complete |
| AGREE-03 | Phase 256 | Complete |
| AGREE-04 | Phase 256 | Complete |
| AGREE-05 | Phase 256 | Complete |
| AGREE-06 | Phase 256 | Complete |
| AGREE-07 | Phase 256 | Complete |
| SCORE-15 | Phase 257 | Complete |
| SCORE-16 | Phase 257 | Complete |
| SCORE-17 | Phase 257 | Complete |
| SCORE-18 | Phase 257 | Complete |
| SCORE-19 | Phase 257 | Complete |
| SCORE-20 | Phase 257 | Complete |
| SCORE-21 | Phase 257 | Complete |
| SCORE-22 | Phase 257 | Complete |
| SCORE-24 | Phase 257 | Complete |
| SCORE-25 | Phase 257 | Complete |
| SCORE-26 | Phase 257 | Complete |
| SCORE-27 | Phase 257 | Complete |
| CAL-01 | Phase 258 | Complete |
| CAL-02 | Phase 258 | Complete |
| CAL-03 | Phase 258 | Complete |
| CAL-04 | Phase 258 | Complete |
| CAL-05 | Phase 258 | Complete |
| CAL-06 | Phase 258 | Complete |
| SCORE-23 | Phase 258 | Complete |
| HWCVE-01 | Phase 259 | Complete |
| HWCVE-02 | Phase 259 | Complete |
| HWCVE-03 | Phase 259 | Complete |
| HWCVE-04 | Phase 259 | Complete |
| SECG-01 | Phase 260 | Complete |
| SECG-02 | Phase 260 | Complete |
| SECG-03 | Phase 260 | Complete |
| SECG-04 | Phase 260 | Complete |
| SECG-05 | Phase 260 | Complete |
| SECG-06 | Phase 260 | Complete |
| SECG-07 | Phase 260 | Complete |
| REL-21 | Phase 261 | Complete |
| REL-22 | Phase 261 | Complete |
| REL-23 | Phase 261 | Complete |

**Coverage:** 51 requirements, 51 mapped, 0 unmapped.
