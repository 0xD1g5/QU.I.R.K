# Requirements: QU.I.R.K. — v5.31 Settings Truth

**Defined:** 2026-12-04
**Core Value:** A consulting-grade cryptographic inventory whose findings a consultant can hand to a
client without qualification. That includes every number the tool shows being correct on every
surface that shows it.

**Milestone goal:** every setting an operator is told to set is read, honoured and settable from the
dashboard (or carries a recorded server-policy reason), every hardware and SNMP opt-out is respected,
and Phase 247 plus the N1 sensor fix reach users early as 5.30.1, with 5.31.0 closing the milestone.

**Operator scoping decisions (2026-12-04 kickoff, after the PM review of `.planning/LEDGER.md`):**
- Scope: "Settings Truth" (Phases 248–254), as recommended: release 5.30.1 first, then dead-setting
  truth, dashboard settings parity, per-scan reports and GUI-first defaults, SNMP and fingerprint truth,
  hardware surfaces and catalog identity, and the 5.31.0 release.
- 5.30.1 ships early (Phase 248): since Phase 247, sensors push error-only rows that the console counts
  as clean endpoints (N1), so the fix should not wait for 5.31.0.
- Server-wide settings get an admin settings page behind the existing API token; per-scan settings go
  on New Scan.
- `hardware-matrix-doc-id-decouple-url-from-identity` is demoted P1 → P2 (no runtime consequence: the
  catalog's `source_url` fields are read only by `tests/test_hardware_staleness.py`); it is still built
  in Phase 253 after a discuss pass.
- Every candidate was re-verified against `main` at `48a504b2` before scoping (three read-only checks,
  2026-12-04): 84 items, 82 still open with live `file:line`, 2 already fixed and closed rather than
  scheduled (`999.126` via PR #101, `261013-doc224-resume-checkpoints-need-db-path` via `b745c49c`).
  `261025-cve-status-json-verdict-ignores-date-override` is a duplicate of
  `261012-doc224-cve-status-json-verdict-ignores-override-date`.
- Measured parity baseline (2026-12-04): 149 documented config keys; 101 dashboard-settable, of which
  about 9 do nothing; 48 YAML-only, 7 with a server-policy reason and 41 without one. The dashboard
  hardcodes `targets.include_ips`/`exclude_ips` to `[]` (`quirk/dashboard/jobs.py:296-297`).
- Research was skipped: every item is a re-verified defect with file:line evidence and a fix shape.
  Per-phase research still runs in `/gsd-plan-phase`.
- The milestone-boundary version-drift audit was clean (README, UAT-SERIES, CHANGELOG and pyproject all
  read 5.30.0).

**Decisions owed to discuss passes (not decided here):** wire or retire `scan.retry` and
`remediation_aliases` (249); what bare `quirk` launches (251); relabel or source the CNSA 2030/2033
dates (253); the `doc_id` design questions (253); whether the confidence formula version moves for
Phase 247 (248).

**Public-repo note:** ROADMAP.md, PROJECT.md, STATE.md and LEDGER.md are tracked in a public repo. The
re-verification flagged two `999.136` items as security-sensitive; they are deferred and named here
only by ID in the Future section. Nothing from `.planning/security-embargo/` may be copied into a
tracked file.

---

## v5.31 Requirements

### Release 5.30.1 (SENSOR, REL, LEDGER)

- [x] **SENSOR-07**: A sensor push carries each endpoint's `scan_error`, `scan_error_category`,
  `service_detail` and `sslyze_fallback`; the console stores them; and an error-only pushed row is
  counted as an error, never as a clean endpoint, on every console surface. Older sensors that omit the
  fields still ingest. Source: `261203-sensor-push-drops-error-fields` (N1, P2).
- [x] **SENSOR-08**: A sensor push carries every `CryptoEndpoint` data column (protocol JSON payloads,
  `severity`, `chain_verified`, `cert_eku_oids`, `sni_used`, `tls_blocker_reason`, the `tls_supported_*` /
  `tls_enum_*` fields), so a sensor-pushed endpoint reaches the console with the same data a local scan
  stores. Only console-assigned columns (`id`, `push_payload_id`, `scan_run_id`) are excluded, and a
  run-time gate fails if a column is neither pushed nor excluded with a reason. A measured realistic push
  stays inside the console's body and decompress caps. Source: `261204-sensor-push-drops-protocol-data-columns`
  (P2; added to Phase 248 by operator decision 2026-12-04).
- [x] **REL-18**: `v5.30.1` is tagged and published to PyPI and GitHub Releases carrying Phase 247 and
  SENSOR-07, with CHANGELOG notes for the Trends weight shift, broker sslyze errors as `scanner_error`
  (gray Skipped), the CLI canonical DB default and the sensor push; the confidence formula version is
  either bumped or recorded as unchanged with a written reason; UAT-1-02 passes on the published wheel.
  Sources: `261203-changelog-unreleased-empty-for-247` (P2),
  `261203-confidence-version-not-bumped-for-247` (P3).
- [x] **LEDGER-02**: `999.128`'s five open lab-doc members (ledger-only rows today, so no todo carries
  `owner: 999.128` and the cluster looks empty) get todo files owned by the cluster, and every ledger row
  v5.31 touches cites evidence on `main`. Closed at kickoff, not scheduled: `999.126`, the resume-checkpoint
  row and the duplicate CVE-status row; the hardware doc-id row was demoted to P2.

### Dead-setting truth (CFG)

- [x] **CFG-01**: The DNSSEC, SAML and Kerberos timeout settings bound their scanners (today
  `run_scan.py` reads a `cfg.connectors` field that does not exist). Source:
  `261012-doc224-dnssec-saml-kerberos-timeout-slots-inert`.
- [x] **CFG-02**: `scan.retry` and `remediation_aliases` each either take effect or are retired from the
  config, docs and dashboard with a named warning when set; no documented setting stays silently inert.
  Sources: `261012-doc224-scan-retry-policy-never-read`, `261012-doc224-remediation-aliases-never-applied`.
- [x] **CFG-03**: A scan profile never overwrites a scan value the operator set explicitly, including a
  value equal to the baseline default. Source: `261012-doc224-apply-profile-overrides-explicit-scan-values`.
- [x] **CFG-04**: A config file with a repeated top-level key is reported with the key's name instead of
  silently keeping the last block. Source: `261119-config-loader-silent-duplicate-keys` (P2).
- [x] **CFG-05**: A CIDR entry in `targets.exclude_ips` excludes every address in that range. Source:
  `261201-exclude-ips-ignores-cidr-entries` (P2).
- [x] **CFG-06**: Hardware lifecycle notifications use the configuration of the scan that produced them,
  and a custom port scope scans only the ports the operator listed. Sources:
  `261013-doc224-lifecycle-notifications-ignore-scan-config`,
  `261012-doc224-custom-port-scope-nmap-adds-extra-ports`.

### Dashboard settings parity (PARITY, ADMIN)

- [x] **PARITY-10**: An operator can set every documented per-scan key from New Scan, including
  `targets.include_ips`/`exclude_ips`, the assessment fields, `connectors.kerberos_probe_principal`,
  the code-signing keys and `openapi_spec_path`. Sources: `261105-dashboard-parity-for-operator-yaml-settings`
  (P1), `261023-detect-kerberos-probe-principal-dashboard-parity`.
- [x] **PARITY-11**: No dashboard control does nothing: the `enable_nmap`, `enable_codesign` and
  `enable_recurring_otics` toggles take effect or are removed, and every Advanced field reaches the
  scan. Source: `261013-doc224-dashboard-noop-connector-toggles`.
- [x] **PARITY-12**: Scan History's Clone recreates the full scan configuration (ports, connectors,
  advanced settings), and New Scan keeps a Custom port scope between scans. Sources:
  `261105-dashboard-scan-history-clone-drops-ports-and-connectors`, `261108-newscan-port-scope-reset`.
- [x] **ADMIN-04**: An admin settings page, behind the existing API token, sets the server-wide keys
  (internal and trusted targets, cleartext broker probe, insecure JWKS, notifications, hardware
  retention); keys that stay YAML-only are listed in the docs with their server-policy reason.
- [x] **PARITY-13**: A gate test enumerates every config key from the config model and fails when a
  documented key has neither a dashboard control nor a recorded YAML-only reason.

### Per-scan reports and GUI-first defaults (RPT, GUIFIRST)

- [x] **RPT-06**: Reports from dashboard-started scans are downloadable from the dashboard. Source:
  `261012-doc224-dashboard-job-reports-not-downloadable`.
- [x] **RPT-07**: An operator can download the reports of any scan, not only the latest, and the reports
  route's docstring describes what it does. Sources: `261012-gui-first-per-scan-report-download`,
  `261013-doc224-reports-route-latest-only-premise-is-false`.
- [x] **GUIFIRST-01**: Bare `quirk` follows the dashboard-first positioning chosen in the Phase 251
  discuss pass, and the CLI wizard stays reachable. Source: `261012-gui-first-bare-quirk-launches-cli-wizard`.
- [x] **GUIFIRST-02**: Every CLI subcommand has a dashboard surface or a recorded reason
  to stay CLI-only. Source: `261012-gui-first-cli-only-admin-commands-triage`. (Corrected at the Phase 251
  close: the premise "12 CLI-only subcommands" was stale; the live CLI had 18 subcommands, and
  `tests/test_cli_triage_gate.py` enumerates them at run time.)

### SNMP and fingerprint truth (SNMP, HWFP)

- [x] **SNMP-06**: Hardware fingerprinting sends no SNMP probe when `enable_snmp` is false, and uses
  the configured community string (never logged) when it is true. Sources:
  `261013-doc224-fingerprint-snmp-probe-ignores-enable-snmp`,
  `261013-doc224-fingerprint-snmp-probe-ignores-configured-community`.
- [x] **SNMP-07**: The bulk SNMP sweep stores no row for a host that never answered, persists its
  results for devices already fingerprinted, assigns a remediation tier to every device it stores, and
  records its phase in `scan_phase_records`. Sources:
  `261013-doc224-snmp-sweep-records-rows-for-silent-hosts`,
  `261013-doc224-bulk-snmp-sweep-drops-results-for-fingerprinted-devices`,
  `261013-doc224-snmp-only-hardware-devices-skip-assign-tier`, `261106-snmp-phase-writes-no-scan-phase-record`.
- [x] **SNMP-08**: An SNMPv3 result names its real security level (noAuthNoPriv, authNoPriv, authPriv)
  and records only the protocols actually negotiated. Source:
  `261013-doc224-snmpv3-authnopriv-labelled-noauthnopriv`.
- [x] **HWFP-01**: Check-in re-probe rows get a remediation tier like full-scan rows. Source:
  `261013-doc224-check-in-rows-skip-assign-tier`.
- [x] **HWFP-02**: OT/ICS (Modbus, BACnet) probes are serialised per host. Source:
  `261013-doc224-ot-probes-not-serialised-per-host`.

### Hardware surfaces and catalog identity (HWSURF, HWCAT)

- [x] **HWSURF-01**: Reports and the CBOM name hardware states truthfully: no "no correlation attempted"
  label after a CVE lookup ran, a readable Modbus error-response state, no literal `None` model, and the
  Hardware PQC Advisory printed open in the PDF. Sources:
  `261012-doc224-cve-no-correlation-attempted-label-after-a-lookup`,
  `261012-doc224-modbus-error-response-state-renders-raw`, `261013-doc224-cbom-hardware-null-model-rendered-as-none`,
  `261013-doc224-html-report-hardware-advisory-collapsed-in-pdf`.
- [x] **HWSURF-02**: The dashboard hardware table marks check-in rows, and the hardware page survives an
  unknown lifecycle event type. Sources: `261013-doc224-dashboard-hardware-table-has-no-checkin-marker`,
  `lifecycle-event-row-unknown-event-type-crash` (P2).
- [x] **HWSURF-03**: `quirk cve status --format json` reports the same verdict as its exit code under a
  date override. Source: `261012-doc224-cve-status-json-verdict-ignores-override-date`.
- [x] **HWSURF-04**: No report, API or dashboard surface presents the CNSA 2.0 2030/2033 years as verified
  deadlines unless they are sourced the way `pqc_deadlines.py` requires. Source:
  `261012-doc224-cnsa-2030-2033-dates-hardcoded-in-hardware-advisory`.
- [x] **HWCAT-01**: Every `HARDWARE_MATRIX` entry carries a stable document identity independent of its
  URL, enforced by the hardware staleness gate. Source: `hardware-matrix-doc-id-decouple-url-from-identity` (P2).

### Release 5.31.0 (LAB, REL)

- [x] **LAB-07**: The chaos-lab docs match the lab: the core scan config lists every oracle port, no doc
  cites a nonexistent CLI flag, the README profile count is right, the compare_discovery path is real,
  and the distributed oracle names the real project. Sources: the five `261110-*` members of `999.128`.
- [x] **REL-19**: Every date-gated catalog is green at release, each re-verified against its
  `source_url` (`hw_cve` goes stale 2027-01-02), and the CISA/NIST CBOM minimum-elements guidance is
  checked, with ledger rows filed for any gap if it has been published.
- [x] **REL-20**: `v5.31.0` is tagged and published to PyPI and GitHub Releases, and UAT-1-02 passes on
  the published wheel.

## Future Requirements (v5.32 candidates)

- Detection-quality `999.136` members: Kerberos IP-literal realm and kernel sweep, REST fuzzer auth and
  budget, URL OpenAPI spec, xsurf deriver and resume filter, liveness cache, OT/ICS log line; plus
  `261013-doc224-http-creds-finding-not-tested` and `261023-detect-kerberos-ldap-leg-and-input-hardening`
  (both flagged security-sensitive at re-verification; screen per `261106-999-136-members-need-security-screening`).
- The remaining P2 clusters `999.131`–`999.135` and `999.137`–`999.139`.
- Human UAT: cloud-init boot in a real Ubuntu VM (`261201-cloud-init-venv-vm-boot-unverified`).

## Out of Scope

- Server-side editing of `config.yaml` from the dashboard (a new security surface; the admin page writes
  server settings through the API, not the file).
- Dashboard controls for `api_token`, `cors_origins`, `output.directory`, `output.db_path` and
  `intelligence_version` (server policy; documented as YAML-only).
- A content-reading link checker for the hardware catalog sources (browser-only sources).

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| SENSOR-07 | Phase 248 | Complete |
| SENSOR-08 | Phase 248 | Complete |
| REL-18 | Phase 248 | Complete |
| LEDGER-02 | Phase 248 | Complete |
| CFG-01 | Phase 249 | Complete |
| CFG-02 | Phase 249 | Complete |
| CFG-03 | Phase 249 | Complete |
| CFG-04 | Phase 249 | Complete |
| CFG-05 | Phase 249 | Complete |
| CFG-06 | Phase 249 | Complete |
| PARITY-10 | Phase 250 | Complete |
| PARITY-11 | Phase 250 | Complete |
| PARITY-12 | Phase 250 | Complete |
| ADMIN-04 | Phase 250 | Complete |
| PARITY-13 | Phase 250 | Complete |
| RPT-06 | Phase 251 | Complete |
| RPT-07 | Phase 251 | Complete |
| GUIFIRST-01 | Phase 251 | Complete |
| GUIFIRST-02 | Phase 251 | Complete |
| SNMP-06 | Phase 252 | Complete |
| SNMP-07 | Phase 252 | Complete |
| SNMP-08 | Phase 252 | Complete |
| HWFP-01 | Phase 252 | Complete |
| HWFP-02 | Phase 252 | Complete |
| HWSURF-01 | Phase 253 | Complete |
| HWSURF-02 | Phase 253 | Complete |
| HWSURF-03 | Phase 253 | Complete |
| HWSURF-04 | Phase 253 | Complete |
| HWCAT-01 | Phase 253 | Complete |
| LAB-07 | Phase 254 | Complete |
| REL-19 | Phase 254 | Complete |
| REL-20 | Phase 254 | Complete |

**Coverage:** 32 requirements, 32 mapped, 0 unmapped.
