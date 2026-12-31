# Requirements: QU.I.R.K. — v5.36 Lab Truth

**Defined:** 2026-12-30
**Core Value:** A consulting-grade cryptographic inventory whose findings a consultant can hand to a
client without qualification. That includes every number the tool shows being correct on every
surface that shows it.

**Milestone goal:** every chaos-lab profile comes up clean on a fresh checkout and produces what its oracle promises,
measured live, so lab evidence can back the scanner's claims.

**Operator scoping decisions (2026-12-30, after the PM review of `.planning/LEDGER.md`):**
- Scope: "Lab Truth" (`.planning/research/v5.36-PM-REVIEW.md`), over Launch Truth, Launch + Lab, and Dashboard Parity.
  The launch go/no-go is not this milestone's goal.
- Breadth: every open lab-area ledger row, P2 and P3, plus the CI and test rows that drive the lab.
- One private-ledger P2 item is added (SECI-01). Its detail stays in `.planning/security-embargo/` and untracked phase
  files; nothing public names it.
- Close: cut 5.36.0 only if a file that ships in the wheel changed; re-verify `hw_cve` either way.
- Research was skipped: the items are ledger defects. Per-phase research still runs in `/gsd-plan-phase`.
- Every fixture change updates `lab.sh`, the lab README and the matching `expected_results_*.md` oracle together
  (CLAUDE.md § Chaos Lab Maintenance). A fixture is fixed only when a live run shows its oracle row.

## v5.36 Requirements

### Lab bring-up (LAB)

- [x] **LAB-09**: An operator running `./lab.sh all` on a fresh checkout sees postgres-tls report healthy, because its
  healthcheck names a database that exists (`261105-chaos-lab-full-bringup-defects` defect 3)
- [x] **LAB-10**: An operator sees the pki `mtls-stepca-gateway` start on a fresh `./lab.sh all` and under the pki profile
  alone, with its upstream reachable and no DNS start race (`261105` defect 4, `261202-lab-mtls-stepca-gateway-whoami-dns-race`)
- [x] **LAB-11**: An operator on macOS can bring up the kerberos profile: samba-dc reports healthy with a check its image
  can run, and the profile does not collide on host port 88 (`261023-chaos-lab-kerberos-profile-healthcheck-and-port-88`)
- [x] **LAB-12**: Plain `./lab.sh up` starts the documented core and nothing more; README, oracle and tracked `.env` agree
  (`261110-lab-env-makes-plain-up-start-35-services`)
- [x] **LAB-13**: `./lab.sh up <profile>` either starts that profile or refuses with a message naming the supported form,
  and every UAT step uses the supported form (`261206-uat-lab-sh-up-positional-profile-is-a-service-name`)
- [x] **LAB-14**: postgres-tls starts on a Linux Docker host as well as Docker Desktop, with its key readable by the
  container's postgres user (`261202-lab-postgres-tls-key-0600-linux-uid`)
- [x] **LAB-15**: Running the test suite on a fresh checkout leaves no Docker-created certificate stub directories
  (`261110-pytest-suite-creates-lab-cert-stub-dirs`)

### Fixtures and oracles (ORACLE)

- [ ] **ORACLE-01**: The kafka-tls fixture serves TLS on the ports its oracle names (`261110-kafka-tls-fixtures-serve-no-tls`)
- [ ] **ORACLE-02**: The tls-modern fixture refuses RSA-CBC suites and its oracle's `MODERN_TLS` tag holds
  (`261110-tls-modern-fixture-accepts-rsa-cbc`)
- [ ] **ORACLE-03**: The step-ca fixture is re-measured on a fresh checkout and after `down -v`, and its oracle row
  (17443 `MTLS_STEPCA`) holds or is corrected (`261111-pki-stepca-fixture-certs-expired-and-detached`)
- [ ] **ORACLE-04**: The Redis lab configs list only cipher suites the pinned image offers
  (`261228-lab-redis-conf-lists-3des-the-image-does-not-offer`)
- [ ] **ORACLE-05**: Each fixture the scanner cannot reach today (hwcompat-http, email, fuzz-target, DNSSEC) is reached by
  a documented scan, or its oracle states the exact config that reaches it (`261012-doc224-chaos-lab-scanner-cannot-reach-fixtures`)
- [ ] **ORACLE-06**: The fuzz-target fixture rejects bad bearer tokens, so the alg_confusion probe is exercised, and serves
  a TLS listener so `cipher_weak` and `tls_downgrade_accepted` have an oracle row
  (`261224-fuzz-target-lab-probe-accepts-every-token`, `261224-fuzz-target-lab-has-no-tls-listener`)
- [ ] **ORACLE-07**: The DNSSEC fixture serves the parent and child zones from separate servers, so a live scan shows DS
  read from the parent (`261227-dnssec-lab-live-scan-cannot-prove-parent-ds`)
- [ ] **ORACLE-08**: Oracle, README, compose comments and `docs/chaos-lab.md` agree with the code; the S/MIME profile is
  re-run live; the LDAPS/code-signing config example loads (`261012-doc224-chaos-lab-oracle-readme-comment-drift`,
  `261227-chaos-lab-doc-smime-profile-unverified-live`, `261206-chaos-lab-ldaps-codesign-config-example-fails-load`)
- [ ] **ORACLE-09**: The S3 services carry S3 names, hostnames and credentials instead of MinIO-era ones, across compose,
  `lab.sh`, oracles and docs (`261001-rename-chaos-lab-minio-services-to-s3`)
- [ ] **ORACLE-10**: The gRPC TLS lab module's Go dependencies are current and its Dependabot alerts are closed
  (`261106-grpc-lab-go-dependabot-alerts`)
- [ ] **ORACLE-11**: Every member of `261111-chaos-lab-fixtures-diverge-from-oracles` is re-measured live and either
  matches its oracle or has the oracle corrected, so the umbrella row can close

### Multihost and distributed (DIST)

- [ ] **DIST-01**: The multihost oracle is re-measured live over every target, its tables regenerated with
  `gen_multihost_oracle_table.py`, the `ports_tls` count corrected and rows added for the mh-jwt targets
  (`261109-multihost-oracle-remeasure-39-targets`, `261222-expected-results-v4-ports-tls-count-stale`, `261116-oracle-missing-mh-jwt-rows`)
- [ ] **DIST-02**: The segnet-dead gateway does not answer with host-published ports during a sweep, and the discovery
  comparison treats the gateway correctly (`261110-segnet-dead-gateway-leaks-host-published-ports`)
- [ ] **DIST-03**: The multihost verifier's footer counts endpoint and finding severity separately, and `lab.sh` warns
  about a stale segnet-prober image as it does for mh-prober
  (`verify-multihost-footer-conflates-endpoint-and-finding-severity`, `261109-segnet-prober-stale-image-unwarned`)
- [ ] **DIST-04**: The mh-kdc UDP 88 listener is re-measured live (`kerberos-udp-probe-times-out-falls-back-to-tcp`, lab half)
- [ ] **DIST-05**: `scripts/distributed-e2e.sh` passes end to end with UUID sensor ids and per-sensor enrollment tokens,
  and the compose comments describe per-sensor auth as built (`261110-reg-distributed-e2e-non-uuid-ids-and-shared-token`)
- [ ] **DIST-06**: The 8 auto-merge acceptance tests run as real passing tests, not xfails
  (`261013-doc224-auto-merge-tests-quarantined-by-stale-fixture-ids`)
- [ ] **DIST-07**: The live segment filter on the Findings and CBOM pages is walked through by the operator against a
  weak-crypto distributed target (`HUAT:v5.4-7`)

### CI and hygiene (CIH, SECI)

- [ ] **CIH-01**: A chaos-lab port bind that recovers on retry leaves a trace in CI, and the idempotency port-bind flake
  has a recorded root cause or fix (`261227-port-holder-snapshot-lost-on-recovered-retry`, `261118-chaos-idempotency-port-bind-flake`)
- [ ] **CIH-02**: The CI semgrep step pins its transitive dependencies, and its `--test` step and the pytest gate exercise
  the same fixture path (`261201-ci-semgrep-step-pins-no-transitive-deps`, `261201-ci-semgrep-test-and-pytest-gate-use-different-paths`)
- [ ] **CIH-03**: Every remaining `999.119` member is closed with evidence on main or re-homed with a recorded reason, so
  the umbrella row can close
- [ ] **SECI-01**: One P2 item from the private security ledger is fixed (detail only in `.planning/security-embargo/`)

### Close (REL)

- [ ] **REL-33**: `hw_cve` is re-verified against its source before 2027-01-28, and the CBOM minimum-elements watch is
  re-checked
- [ ] **REL-34**: 5.36.0 is published, with UAT-1-02 PASS on the published wheel, if and only if a wheel-shipped file
  changed in this milestone; the decision is recorded with the diff that decided it
- [ ] **REL-35**: Every row this milestone fixes is closed in `.planning/LEDGER.md` with evidence on main, and the
  `999.119`, `261105` and `261111` umbrellas are recounted

## Future Requirements (v5.37+ candidates)

- "Launch Truth": the launch plan's fix-first list, the Azure AD lab run, a mixed-server truth lab, clean installs and
  the go/no-go (`.planning/research/v5.36-LAUNCH-READINESS-PLAN.md`).
- "Dashboard Parity": CLI-only features in the GUI (`261205-*-dashboard` rows).
- `999.134` sensor cluster, `999.123` full scope, the cloud-init VM boot, fuzz auto-closure.
- Scanner P2s outside the lab: `261228-adcs-search-with-zero-entries-leaves-no-trace`,
  `261228-listed-plaintext-redis-port-reads-did-not-respond`.

## Out of Scope

| Item | Reason |
|---|---|
| Scanner behaviour changes to reach lab fixtures | Prefer moving the fixture; a scanner change only where the fixture cannot model a real deployment |
| `999.110` multi-host topology expansion | DEFERRED by an earlier decision; this milestone measures the topology that exists |
| Scoring-rule changes | No `SCORING_VERSION` bump in a lab milestone |
| Launch posts and go/no-go | Launch Truth, next milestone candidate |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| LAB-09 | Phase 281 | Complete |
| LAB-10 | Phase 281 | Complete |
| LAB-11 | Phase 281 | Complete |
| LAB-12 | Phase 281 | Complete |
| LAB-13 | Phase 281 | Complete |
| LAB-14 | Phase 281 | Complete |
| LAB-15 | Phase 281 | Complete |
| ORACLE-01 | Phase 282 | Pending |
| ORACLE-02 | Phase 282 | Pending |
| ORACLE-03 | Phase 282 | Pending |
| ORACLE-04 | Phase 282 | Pending |
| ORACLE-05 | Phase 282 | Pending |
| ORACLE-06 | Phase 282 | Pending |
| ORACLE-07 | Phase 282 | Pending |
| ORACLE-08 | Phase 282 | Pending |
| ORACLE-09 | Phase 282 | Pending |
| ORACLE-10 | Phase 282 | Pending |
| ORACLE-11 | Phase 282 | Pending |
| DIST-01 | Phase 283 | Pending |
| DIST-02 | Phase 283 | Pending |
| DIST-03 | Phase 283 | Pending |
| DIST-04 | Phase 283 | Pending |
| DIST-05 | Phase 283 | Pending |
| DIST-06 | Phase 283 | Pending |
| DIST-07 | Phase 283 | Pending |
| CIH-01 | Phase 284 | Pending |
| CIH-02 | Phase 284 | Pending |
| CIH-03 | Phase 284 | Pending |
| SECI-01 | Phase 284 | Pending |
| REL-33 | Phase 285 | Pending |
| REL-34 | Phase 285 | Pending |
| REL-35 | Phase 285 | Pending |
