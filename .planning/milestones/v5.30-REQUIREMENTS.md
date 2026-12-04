# Requirements: QU.I.R.K. — v5.30 Operator Path Truth

**Defined:** 2026-11-30
**Core Value:** A consulting-grade cryptographic inventory whose findings a consultant can hand to a
client without qualification. That includes every number the tool shows being correct on every
surface that shows it.

**Milestone goal:** what the docs, hints, installers and connectors tell an operator to do actually
works: every connector scans what it is pointed at, every install path and hint names something real,
and the release tooling cannot report a false pass. It also closes the v5.29 audit carry-forward and
ships 5.30.0 with its dependency and lab-key hygiene done.

**Operator scoping decisions (2026-11-30 kickoff, after the PM review of `.planning/LEDGER.md`):**
- Scope: "deferred P1 drain + audit carry-forward" — the four P1 clusters v5.29 deferred here
  (`999.126`–`999.129`), the v5.29 audit's W1/W2 and the chaos-lab flake, and security, dependency and
  release work (Phases 241–246).
- Every cluster member was re-verified against `main` at `da5fc57f` before scoping (six read-only
  checks, 2026-11-30). Already fixed and closed rather than scheduled: `261103-container-scanner-syft-run-failure-returns-empty`
  (7c49b328, 190b3759), `261104-scan-latest-partial-failures-empty-for-cli-scans` (fcf7c54b), the
  INSTALL-005 hint, and the attestation item's two named residuals. `261012-doc224-missing-credentials-skip-reason-covers-vault-only`
  is superseded by Phase 235.3's per-target outcomes.
- Locked defaults (operator approved the recommendations):
  - W2: the confidence error rate excludes the categories Trends already weights 0
    (`internal_target_refused`, `missing_extra`, `missing_binary`) and does not count `MTLS_REQUIRED`
    TLS rows as errors; outage categories still count. `unexpected_response` stays counted.
  - Lab keys: tree-only removal and generation at bring-up; git history is not rewritten.
  - Chaos flake: retry once, then skip with a named reason; fail if more than two profiles skip in one
    run; a failure on the second `up` is never classified.
  - MySQL: the source comments are corrected to say there is no defaults-file fallback; no
    `~/.my.cnf` fallback is added.
  - A security item found during re-verification ships in Phase 242 (not a 5.29.x hotfix).
- Deferred to v5.31: `261105-dashboard-parity-for-operator-yaml-settings` (P1, with the `999.121`
  GUI-first gaps) and `hardware-matrix-doc-id-decouple-url-from-identity` (P1; open design questions
  need a discuss pass first).
- Research was skipped: every item is a re-verified defect with file:line evidence and a fix shape.
  Per-phase research still runs in `/gsd-plan-phase`.
- The milestone-boundary version-drift audit was clean (all surfaces read 5.29.3).

**Public-repo note:** ROADMAP.md, PROJECT.md, STATE.md and LEDGER.md are tracked in a public repo.
SRCSCAN-05's public wording stays generic; its detail lives only in
`.planning/security-embargo/LEDGER-PRIVATE.md`. Nothing from `.planning/security-embargo/` may be
copied into a tracked file.

---

## v5.30 Requirements

### Connectors (CONN)

- [x] **CONN-01**: An Azure Key Vault scan emits one endpoint per key with its key type and size (read
  through `get_key`, not `list_properties_of_keys`), proven by tests built on the real SDK model
  classes. Source: `261012-doc224-azure-keyvault-keys-never-emit-endpoints` (P1).
- [x] **CONN-02**: The CBOM records Azure Blob containers with customer-managed or platform-managed keys
  as AES-256 encrypted, and an unknown posture as unknown, from the strings the connector actually
  writes. Source: `261013-doc224-cbom-azure-blob-always-unencrypted`.
- [x] **CONN-03**: A malformed Kubernetes cluster entry (for example a bare string) is refused for that
  entry with a named reason, and every other configured cluster is still scanned. Source:
  `261013-doc224-k8s-bare-string-cluster-aborts-provider`.
- [x] **CONN-04**: The MySQL client-library crash is reproduced against the chaos-lab MySQL and fixed,
  and a client-library error is recorded as a named outcome, never as "unreachable". Source:
  `261107-mysql-auth-switch-crash`.
- [x] **CONN-05**: An operator can set the PostgreSQL database name in config and in the dashboard, and
  the connector connects to that database. Source: `261110-db-connector-cannot-set-pg-dbname`.
- [x] **CONN-06**: Connector source comments (GCP role, Vault CA endpoints, MySQL credentials) and the
  dashboard's Azure Key Vault placeholder describe what the code does. Sources:
  `261012-doc224-connector-source-comments-misstate-permissions-and-defaults`,
  `261013-doc224-mysql-connector-no-defaults-file-fallback`,
  `261012-doc224-connectors-panel-azure-keyvault-placeholder-is-not-an-azure-url`.

### Source and container scanning (SRCSCAN, INSTALL)

- [x] **SRCSCAN-04**: Source scanning runs a crypto ruleset bundled with the package, with `semgrep
  --test` fixtures, so it no longer depends on a registry ruleset that can disappear. Source:
  `261012-doc224-source-scanner-p-cryptography-ruleset-404` (P1).
- [x] **SRCSCAN-05**: A source target written as a URL is refused with a named "URLs are not supported,
  clone first" reason, the wizard no longer invites Git URLs, and source-scan rows and logs handle
  target values the same way as every other connector. Sources:
  `261013-doc224-source-scanner-rejects-repo-urls` and a private-ledger item.
- [x] **SRCSCAN-06**: A source target whose only output is error entries reads as failed, not ran.
  Source: `261104-phase-2351-review-deferred-warnings-and-info` (WR-02 residual).
- [x] **INSTALL-08**: Every install hint and skip reason names a command that installs the missing tool
  (syft, semgrep, real extras), and the `[hw]` extra has a missing-extra advisory and a dashboard install
  hint. Sources: `261012-doc224-container-source-hints-and-skip-reasons-name-nonexistent-extras`,
  `261013-doc224-hw-extra-no-missing-extra-advisory`, `261027-dashboard-hw-connectors-show-no-install-hint`.
- [x] **INSTALL-09**: A missing-extra advisory fires only for a scanner that did not run (per-scanner
  cloud entries; database drivers with OR semantics). Source:
  `261013-doc224-missing-extra-advisory-fires-for-scanners-that-ran`.

### Operator guidance (GUIDE)

- [x] **GUIDE-01**: Every error-registry hint and `quirk doctor` remediation names a header, command,
  config block or document that exists, and none recommends `quirk compliance cmvp refresh`;
  `docs/error-codes.md` is regenerated. Sources: `261012-doc224-error-hints-recommend-cmvp-refresh`
  (P1), `261012-doc224-error-hints-reference-things-that-do-not-exist`,
  `261012-doc224-dashboard-001-hint-names-nonexistent-header`,
  `261012-doc224-doctor-suggests-nonexistent-dashboard-up`.
- [x] **GUIDE-02**: The compliance title-join gate runs strict: every finding title is mapped or
  explicitly dispositioned (10 orphans at 2026-11-30), and the xfail is removed. Source:
  `261013-doc224-compliance-title-join-gate-xfailed-seven-orphans`.
- [x] **GUIDE-03**: `quirk compliance status` honours the staleness override date like the other
  catalog commands. Source: `261013-doc224-compliance-status-ignores-staleness-override`.
- [x] **GUIDE-04**: The `--targets-file` help states exactly which config targets it replaces. Source:
  `261013-doc224-targets-file-help-says-replaces-entirely`.

### Packaging, install and release tooling (PKG)

- [x] **PKG-02**: `quirk db migrate` defaults to the canonical database (the dashboard's resolution),
  refuses a path that does not exist and says what creates one (a first scan or `quirk serve`; it never
  creates an empty database), runs `--dry-run` on an older database without crashing, and fails
  loudly when a given `--config` cannot be loaded. *(Wording corrected 2026-12-01 at the Phase 244 close:
  it said "unless asked to create it", but locked decision D-02 ruled out a `--create` flag and D-02a
  keeps database creation out of `quirk init`; see 244-VERIFICATION.md.)* Sources:
  `261012-doc224-db-migrate-default-path-creates-empty-db`,
  `261012-doc224-db-migrate-dry-run-crashes-on-older-database`,
  `261012-doc224-db-migrate-unloadable-config-silently-uses-default-db`.
- [x] **PKG-03**: A contributor can commit in a fresh public clone (the phase-close hook is a no-op
  without `.planning/phases/`, and a missing PyYAML does not block). Source:
  `261012-doc224-precommit-hook-rejects-every-commit-in-fresh-clone`.
- [x] **PKG-04**: The Windows installer takes a sensor id and a scan config and passes them through, and
  `sensor push` exits non-zero instead of pushing an empty envelope when the local scan fails, proven
  in the Windows CI jobs. Source: `261012-doc224-windows-install-ps1-no-sensor-id-or-scan-config` (P1).
- [x] **PKG-05**: The cloud-init deployment installs QU.I.R.K. into a virtual environment, with no
  `--break-system-packages`, and the deployment guide matches. Source:
  `261012-doc224-cloud-init-pip-break-system-packages-fails-on-ubuntu-2204`.
- [x] **PKG-06**: Release and contributor tooling cannot report a false pass: tag hygiene counts only
  tag-push release runs, the build stamp never reads an unrelated parent repository, the brand
  guidelines cite only shipped evidence, UAT-85-11's attestation step uses the working command, and the
  Phase 235.1 release-smoke review leftovers are closed. Sources:
  `261012-doc224-tag-hygiene-guard-counts-dispatch-dry-runs`,
  `261013-doc224-build-stamp-reads-unrelated-parent-git`,
  `261012-doc224-brand-guidelines-cite-gitignored-sketches`,
  `261012-doc224-readme-getting-started-gh-attestation-verify-does-not-work` (P1, residual),
  `261104-phase-2351-review-deferred-warnings-and-info`.

### v5.29 audit carry-forward (COUNT, SCORE, SUITE)

- [x] **COUNT-08**: Several weak keys on one JWKS URL, and weak SAML certificates with distinct serials on
  one endpoint, each count as their own finding in Trends, Compare and notify, matching History and the
  report. Source: `261130-trends-collapse-weak-jwks-keys-on-one-url` (audit W1).
- [x] **SCORE-12**: The scan-confidence error rate counts probe failures, not coverage skips, using the
  locked category set shared with Trends, and the confidence formula version is bumped. Source:
  `261130-confidence-ceiling-counts-connector-skip-rows-as-errors` (audit W2).
- [x] **SUITE-04**: The chaos-lab idempotency test recognises a registry throttle and an apt-mirror
  outage, retries once, then skips with a named reason, and never classifies a failure on the second
  `up`. Source: `261108-chaos-idempotency-throttle-unclassified`.

### Security, dependencies and release (SECH, DEP, TLSENG, REL)

- [x] **SECH-06**: No chaos-lab private key is tracked in the repository; the lab generates every key it
  needs at bring-up, and the lab tests, oracles and README match. Source: `A0527:PUBREPO-LAB-KEYS` (P1).
- [x] **DEP-04**: The open Dependabot alerts on the shipped dashboard bundle are cleared (lockfile
  refresh and bundle rebuild), the vitest major bump is done, alerts with no fixed version are dismissed
  with a recorded reason, and the lab Go dependencies are bumped. Source:
  `261106-dashboard-npm-dependabot-alerts` (P1).
- [x] **TLSENG-01**: The TLS scanner works with sslyze 6.x and 7.x (`sslyze>=6.2,<8`) and records the
  supported groups sslyze 7 reports, including post-quantum groups. Source:
  `261129-tls-scanner-sslyze-7-supported-groups`.
- [x] **TLSENG-02**: An sslyze API error is never silent: the TLS, email and broker scanners warn and
  record that the endpoint fell back to the built-in check. Source:
  `261129-sslyze-api-error-falls-back-silently`.
- [x] **REL-16**: Every date-gated catalog is green at release, each re-verified against its
  `source_url`, with `hw_cve` re-verified before it goes stale on 2026-12-19.
- [x] **REL-17**: `v5.30.0` is tagged and published to PyPI and GitHub Releases, and UAT-1-02 passes on
  the published wheel.

### v5.30 audit cleanup (Phase 247, added 2026-12-03)

From `.planning/milestones/v5.30-MILESTONE-AUDIT.md` (integration warnings W1-W5).

- [x] **PKG-07**: `quirk schedule`, `scheduler`, `export` and `ticket` resolve the database like
  `db migrate` and the dashboard, and never create `./quirk.db` beside the canonical DB. Source:
  `261203-cli-commands-default-to-dot-quirk-db` (W1, P2).
- [x] **TLSENG-03**: A broken sslyze (unimportable, or an API error at scan time) follows one rule in
  the TLS, email and broker scanners: unassessed target → `scanner_error` row, fallback-assessed target →
  `api_error` marker only, and import-time == scan-time per scanner (Phase 247 D-19). Source:
  `261203-broken-sslyze-classified-three-ways` (W2).
- [x] **SCORE-13**: A broker sslyze API error counts once in `probe_error` and in the Trends weight, not
  once per row plus once for the connector advisory. Source:
  `261203-broker-api-error-counted-twice-in-confidence` (W3).
- [x] **SCORE-14**: A malformed K8s cluster entry and a refused source URL count as configuration
  refusals, not unreachable targets, in confidence and Trends. Source:
  `261203-config-refusals-counted-as-unreachable` (W4).
- [x] **CONN-07**: A DB connector row with outcome `unexpected_response` names that outcome in its
  `scan_error` text, not `connection-error`. Source: `261203-db-row-scan-error-says-connection-error` (W5).

## Future Requirements (v5.31 candidates)

- `261105-dashboard-parity-for-operator-yaml-settings` (P1) with `999.121` GUI-first transition gaps.
- `hardware-matrix-doc-id-decouple-url-from-identity` (P1), after a discuss pass on its design questions.
- Pre-built chaos-lab images on a registry, which removes the apt-mirror failure class entirely.
- The remaining P2 clusters (`999.130`–`999.139`) and the dashboard text/state truth cluster.

## Out of Scope

- Rewriting git history to remove the lab keys from past commits (operator decision: tree-only).
- Cloning remote Git URLs in the source scanner (SRCSCAN-05 only refuses them honestly).
- A `~/.my.cnf` fallback for the MySQL connector (comments corrected instead).
- A content-reading link checker for the hardware catalog sources (browser-only sources).

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| CONN-01 | Phase 241 | Complete |
| CONN-02 | Phase 241 | Complete |
| CONN-03 | Phase 241 | Complete |
| CONN-04 | Phase 241 | Complete |
| CONN-05 | Phase 241 | Complete |
| CONN-06 | Phase 241 | Complete |
| SRCSCAN-04 | Phase 242 | Complete |
| SRCSCAN-05 | Phase 242 | Complete |
| SRCSCAN-06 | Phase 242 | Complete |
| INSTALL-08 | Phase 242 | Complete |
| INSTALL-09 | Phase 242 | Complete |
| GUIDE-01 | Phase 243 | Complete |
| GUIDE-02 | Phase 243 | Complete |
| GUIDE-03 | Phase 243 | Complete |
| GUIDE-04 | Phase 243 | Complete |
| PKG-02 | Phase 244 | Complete |
| PKG-03 | Phase 244 | Complete |
| PKG-04 | Phase 244 | Complete |
| PKG-05 | Phase 244 | Complete |
| PKG-06 | Phase 244 | Complete |
| COUNT-08 | Phase 245 | Complete |
| SCORE-12 | Phase 245 | Complete |
| SUITE-04 | Phase 245 | Complete |
| SECH-06 | Phase 246 | Complete |
| DEP-04 | Phase 246 | Complete |
| TLSENG-01 | Phase 246 | Complete |
| TLSENG-02 | Phase 246 | Complete |
| REL-16 | Phase 246 | Complete |
| REL-17 | Phase 246 | Complete |
| PKG-07 | Phase 247 | Complete |
| TLSENG-03 | Phase 247 | Complete |
| SCORE-13 | Phase 247 | Complete |
| SCORE-14 | Phase 247 | Complete |
| CONN-07 | Phase 247 | Complete |

**Coverage:** 34 requirements, 34 mapped, 0 unmapped (29 original + 5 from the v5.30 audit, Phase 247).
