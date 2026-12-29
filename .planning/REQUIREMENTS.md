# Requirements: QU.I.R.K. — v5.35 Detection Truth

**Defined:** 2026-12-27
**Core Value:** A consulting-grade cryptographic inventory whose findings a consultant can hand to a
client without qualification. That includes every number the tool shows being correct on every
surface that shows it.

**Milestone goal:** when a scan reaches a weakness, the finding appears, is named correctly and is scored once;
when a check could not run, the tool says so and never reads "Clean". 5.35.0 ships before the `hw_cve` catalog
goes stale after 2027-01-26.

**Operator scoping decisions (2026-12-27 kickoff, after the PM review of `.planning/LEDGER.md`):**
- Scope: "Detection Truth" (`.planning/research/v5.35-PM-REVIEW.md`, Phases 276–280), over Lab Truth and
  Dashboard Parity.
- OpenAPI plaintext servers (HIGH) and unauthenticated operations (MEDIUM) become findings on every surface,
  with `SCORING_VERSION` 4.3 and a measured before/after.
- Scoring 4.3 charges an OpenAPI or REST fuzz fact once, not through both the severity ceiling and the agility
  penalty. Some scores rise.
- `/print` labels QRAMM assessment state per practice area (decided 2026-12-26, carried into this milestone).
- Research was skipped: the items are ledger defects. Per-phase research still runs in `/gsd-plan-phase`.
- The main in-scope defects were re-checked in source at `245a732e`. Items marked *(reproduce first)* rest on
  ledger evidence and must be reproduced before they are fixed.

**Sequencing constraint:** Phase 278 is the only phase that changes scoring rules. It follows 276 and 277 so the
movement is measured once, over the rows those phases add. Phase 279 follows 278 so cards and filters cover the
final finding set. Phase 280 cuts the tag and changes no score code.

**Decisions owed to discuss passes:**
- 276: KERB-07 amends Phase 266 D-17 (a silent KDC addressed by IP reads `invalid_input` today); how a signed
  answer wins when nameservers disagree.
- 277: probe broker-only hosts, or only disclose that they were not probed; Redis finding titles per reply kind.
- 278: OpenAPI titles and grouping key; which finding wins when the REST fuzzer reports the same plaintext server;
  whether the agility terms are removed or gated on facts that raise no finding.
- 279: the identity card label and colour for MEDIUM (the label set is locked by UI-SPEC, so this amends it).

## v5.35 Requirements

### Identity scanners (ADCS, DNSSEC, KERB, LAB)

- [x] **ADCS-10**: A CA certificate returned under an attribute option (`cACertificate;binary`) is assessed like
  `cACertificate`, and a CA entry with no readable certificate yields a "not assessed" row instead of nothing
  (`261208-adcs-ca-certificate-binary-option-silently-dropped`).
- [x] **ADCS-11**: A directory schema that lacks an optional template attribute such as `msPKI-Minimal-Key-Size`
  does not stop the remaining template checks (`261110-adcs-minimal-key-size-attr-aborts-template-enumeration`).
- [x] **ADCS-12**: A failed AD CS enumeration reads as lost checks on the report and the dashboard, never as a
  harmless informational note, and carries no quantum-risk sentence
  (`261208-adcs-enumeration-failure-reads-as-harmless-info`).
- [x] **DNSSEC-08**: DS records are read from the parent zone, so a broken chain or a SHA-1 DS digest is reported
  (`261208-dnssec-ds-queried-at-child-nameserver`).
- [x] **DNSSEC-09**: The DNSSEC verdict does not depend on nameserver order when authoritative servers disagree,
  and a nameserver address shared by two names is queried and counted once
  (`261208-dnssec-verdict-depends-on-ns-order-when-servers-disagree`,
  `261208-dnssec-duplicate-ns-addresses-queried-twice`).
- [x] **DNSSEC-10**: A failed or timed-out DS or NSEC query is recorded as not checked, never as an absent record,
  and is never used as evidence that a finding is fixed (`261016-closure-evidence-shape-residue` item (a),
  remaining part: the DNSKEY half already records a failure).
- [x] **KERB-06**: For an FQDN target such as `dc.ad.corp.com`, a wrong-realm reply leads the scanner to the KDC's
  real realm instead of ending at the last-two-labels guess (`261222-kerberos-fqdn-realm-last-two-labels`).
- [x] **KERB-07**: A Kerberos target addressed by IP whose KDC does not answer reads as unreachable, not as
  invalid input (`261222-kerberos-ip-target-no-reply-reads-as-invalid-input`).
- [x] **LAB-08**: The lab's weak, safe and broken DNSSEC zones load and are signed, and a live scan of the DNSSEC
  and AD CS profiles yields the findings their oracles document (`261110-dnssec-lab-zone-files-never-load`).

### Broker, certificate key and API targets (DETECT, FUZZ)

- [x] **DETECT-15**: A host with an open broker port but no TLS port and no explicit broker target is probed, or
  the scan states that it was not (`261222-broker-scanner-skips-broker-only-hosts`).
- [x] **DETECT-16**: The plaintext Redis finding says "no auth" only when Redis answered without a password; the
  retitled finding keeps its remediation and compliance mappings (`261222-redis-no-auth-title-on-noauth-reply`).
- [x] **DETECT-17**: Redis over TLS on an override port is recorded as `REDIS-TLS`, not as Kafka or AMQPS
  *(reproduce first)* (`261110-redis-tls-row-never-recorded`).
- [x] **DETECT-18**: An RSA-PSS leaf key is identified as RSA-PSS and still raises every finding an RSA key of the
  same size raises, including "quantum-vulnerable RSA key" (`261117-rsa-pss-keys-reported-as-rsa`,
  `261117-rsa-pss-large-key-no-quantum-vulnerable-finding`). Both halves land together: the evaluator matches
  `"RSA"` exactly, so relabelling alone would remove a finding.
- [x] **FUZZ-12**: The REST fuzzer keeps the spec server's base path, so an API at `/v1` is tested under `/v1`
  (`261222-fuzzer-base-url-drops-server-path`).

### OpenAPI findings and scoring 4.3 (SPEC, SCORE)

- [x] **SPEC-04**: An OpenAPI plaintext server (HIGH) and unauthenticated operations (MEDIUM) are findings with
  documented titles on the CLI, reports, dashboard and /print. Unauthenticated operations are grouped per API
  with their count and paths, and a plaintext server the REST fuzzer also reports appears once
  (`261224-openapi-scanner-rows-reach-no-finding-surface`).
- [x] **SPEC-05**: OpenAPI rows store the declared server's host and port separately, with the scheme's default
  port only when none is declared (`261227-openapi-rows-store-wrong-host-port-and-one-row-per-operation`).
- [x] **SCORE-29**: One OpenAPI or REST fuzz fact costs points once, and a stored fuzz row that raises no finding
  costs none (`261224-fuzz-agility-term-double-charges-findings`,
  `261224-fuzz-finding-count-counts-unmarked-stored-rows`).
- [x] **SCORE-30**: Identity evidence counters match the findings they back: one S/MIME certificate counts once,
  and weak CA keys, NSEC and DS-mismatch rows are counted
  (`261207-identity-evidence-counters-disagree-with-findings`).
- [x] **SCORE-31**: When scoring or evidence building raises, `/api/scan/latest`, Executive and /print say "not
  computed" with a reason, never 0 / POOR (`261221-scan-latest-score-fallback-reports-zero`).
- [x] **SCORE-32**: `SCORING_VERSION` is 4.3, with the movement measured before and after on the fixture corpus,
  goldens regenerated once, and both directions of movement named in the 5.35.0 release notes.

### Identity cards, Findings filters and QRAMM (DASH, QRAMM)

- [x] **DASH-17**: An identity protocol card never reads "Clean" when it holds a MEDIUM finding or when its checks
  failed (`261207-identity-card-clean-label-over-medium-findings`, `261117-identity-card-medium-reads-clean`,
  `261208-adcs-identity-card-clean-when-enumeration-failed`).
- [x] **DASH-18**: The Findings protocol filter offers every protocol that can carry a finding, including JWT,
  container, email, code signing, REST fuzz and OpenAPI, pinned by a parity test
  (`261116-findings-page-protocol-filter-lacks-jwt`, `261207-findings-protocol-filter-has-no-container-option`,
  `261224-email-codesign-protocols-have-no-findings-filter-option`).
- [x] **DASH-19**: Findings built by the shared evaluator show their risk badge and their true source
  (`261207-evaluator-identity-findings-lose-vulnerable-badge`, `261207-adapted-dashboard-findings-all-source-tls`).
- [x] **QRAMM-23**: The Compliance Map and the /print framework tables label assessment state per practice area,
  so an area with no answers reads "Not assessed" even when its dimension has answers
  (`261226-qramm-print-unanswered-practice-self-assessed`).

### Release 5.35.0 (REL)

- [x] **REL-31**: `hw_cve` is re-verified against its sources before 2027-01-26 in a standalone `chore:` commit
  (never a bare date bump), every other catalog due within 30 days of the tag is re-verified, and the CBOM
  minimum-elements watch is re-checked.
- [x] **REL-32**: The umbrella ledger rows `999.131`, `999.132`, `999.134` and `999.136` are recounted against
  their members and closed, or narrowed to named remaining members, with evidence.
- [x] **REL-33**: 5.35.0 is tagged and published to PyPI (both attestations) and GitHub Releases, and UAT-1-02
  passes on the published wheel in a fresh venv.

### Release 5.35.1 (LDAP, REL)

- [ ] **LDAP-01**: The AD CS, S/MIME and code-signing connectors use TLS for an `ldaps://` target, with the
  settings a private CA needs available in config.yaml and on the dashboard.
- [ ] **LDAP-02**: The S/MIME and code-signing connectors read a certificate whatever attribute option the
  directory returns it under.
- [ ] **REL-34**: 5.35.1 is tagged and published to PyPI (both attestations) and GitHub Releases, and UAT-1-02
  passes on the published wheel in a fresh venv.

## Future Requirements (v5.36+ candidates)

- "Lab Truth": the remaining chaos-lab bring-up and oracle defects (`999.119`, 261012, 261023, 261105, 261109,
  261110-reg, 261111) and the auto-merge acceptance xfails. Docker-bound. Suggested next.
- "Dashboard Parity": CLI-only features in the GUI (`261205-ticket-dashboard`, `261205-export-dashboard`,
  `261205-schedule-create-dashboard`, `261205-sensor-enroll-dashboard` and siblings).
- `999.134` sensor cluster, including `261208-sensor-phase-record-push-and-merged-coverage-chips` (wire bump).
- `999.123` full scope (config reference, finding-title catalogue, UAT-224-10).
- `261226-fuzz-findings-never-auto-close` and items (b) and (c) of `261016-closure-evidence-shape-residue`.
- The cloud-init VM boot check (`261201-cloud-init-venv-vm-boot-unverified`).

## Out of Scope

| Item | Reason |
|---|---|
| `261226-alg-confusion-misses-400-422-control-refusals` | Loosening the control rule risks false CRITICAL findings (Phase 271 A-11) |
| OpenAPI findings that do not count in the score | Operator decision 2026-12-27: they count, under scoring 4.3 |
| `999.118` dashboard colour design calls | Operator design decisions across the design system |
| Scoring-rule changes outside Phase 278 | One version bump and one measured movement per milestone |
| One shared finding deriver (`261221-two-finding-derivers-parity-risk`) | Architectural change; the parity tests stay the guard |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| ADCS-10 | Phase 276 | Complete |
| ADCS-11 | Phase 276 | Complete |
| ADCS-12 | Phase 276 | Complete |
| DNSSEC-08 | Phase 276 | Complete |
| DNSSEC-09 | Phase 276 | Complete |
| DNSSEC-10 | Phase 276 | Complete |
| KERB-06 | Phase 276 | Complete |
| KERB-07 | Phase 276 | Complete |
| LAB-08 | Phase 276 | Complete |
| DETECT-15 | Phase 277 | Complete |
| DETECT-16 | Phase 277 | Complete |
| DETECT-17 | Phase 277 | Complete |
| DETECT-18 | Phase 277 | Complete |
| FUZZ-12 | Phase 277 | Complete |
| SPEC-04 | Phase 278 | Complete |
| SPEC-05 | Phase 278 | Complete |
| SCORE-29 | Phase 278 | Complete |
| SCORE-30 | Phase 278 | Complete |
| SCORE-31 | Phase 278 | Complete |
| SCORE-32 | Phase 278 | Complete |
| DASH-17 | Phase 279 | Complete |
| DASH-18 | Phase 279 | Complete |
| DASH-19 | Phase 279 | Complete |
| QRAMM-23 | Phase 279 | Complete |
| REL-31 | Phase 280 | Complete |
| REL-32 | Phase 280 | Complete |
| REL-33 | Phase 280 | Complete |
| LDAP-01 | Phase 280.1 | In progress |
| LDAP-02 | Phase 280.1 | In progress |
| REL-34 | Phase 280.1 | In progress |

**Coverage:** 30 requirements, 30 mapped, 0 unmapped.
