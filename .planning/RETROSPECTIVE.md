# Project Retrospective

*A living document updated after each milestone. Lessons feed forward into future planning.*

## Milestone: v3.9 — Gap Closure

**Shipped:** 2026-04-04
**Phases:** 11 | **Plans:** 40+ | **Commits:** 263

### What Was Built

- **Full cryptographic scanner surface:** sslyze TLS deep scan, ssh-audit KEX/hostkey/MAC enumeration, API/JWT scanner with JWKS fetch, Syft container scanner, semgrep source code scanner, AWS + Azure cloud connectors — all wired to a single SQLite persistence layer
- **CycloneDX CBOM pipeline:** classifier (50+ NIST PQC entries), builder, writer producing JSON+XML per scan run; dashboard CBOM viewer renders bipartite component graph with quantum-safety labels
- **FastAPI + React dashboard:** executive summary with 4-subscore gauges, findings table, certificate inventory, CBOM viewer, PDF export via Playwright — all served from `quirk serve` with correct db_path and port propagation
- **6-profile chaos lab expansion:** jwt, registry, source, storage, ssh-weak, ldaps — full Docker Compose lab for validating every new scanner surface against realistic targets
- **7-guide documentation suite:** getting started, installation, configuration, connector setup, report interpretation, CBOM compliance guide, chaos lab operator guide
- **v4.0.0 packaging and polish:** pip-installable wheel with bundled React static assets, `quirk init` wizard, HTML/PDF report templates, QU.I.R.K. visual identity, `quirk banner` rich CLI UX
- **E2E dashboard wiring fixes (Phase 11):** closed GAP-INT-01 (db_path default mismatch), GAP-INT-02 (PDF port env var not propagated), GAP-INT-03 (SSH algorithms missing from CBOM viewer)

### What Worked

- **Phase-gated verification:** Every phase produced a VERIFICATION.md with observable truths and behavioral spot-checks before marking complete. This caught the packaging gap (PACKAGE-01) and quantum safety label type confusion (MISMATCH-01) before they shipped.
- **Gap closure phases (10 + 11):** Explicitly scheduling gap-closure phases at the end of the milestone — rather than trying to fix defects inline — kept primary phases clean and gave defects first-class planning treatment.
- **Integration audit before milestone close:** The `audit-milestone` workflow running the `gsd-integration-checker` agent as a final gate found INT-01 and INT-02 after all phase verifications passed. Without this, the dashboard scoring profile gap and orphaned `scorecard.py` would have shipped silently.
- **3-source requirements cross-reference:** Mapping REQ-IDs across VERIFICATION.md + REQUIREMENTS.md traceability + SUMMARY.md frontmatter identified 7 requirements with incomplete SUMMARY coverage — surfaced as Nyquist debt rather than silent gaps.
- **Tech debt backlog (BACK-xx):** Tracking found-but-deferred issues (BACK-60, BACK-61, BACK-62) as first-class backlog entries with phase directory stubs means they won't be forgotten between milestones.

### What Was Inefficient

- **Nyquist VALIDATION.md hygiene:** 9 of 11 phases have stale VALIDATION.md files (`nyquist_compliant: false`); 2 phases (02, 08) are missing VALIDATION.md entirely. These were never updated post-execution. Updating them should be a required exit step for every plan execution, not a backlog item.
- **Phase 1 not structured as sub-plans:** Phase 1 (Foundation Fixes) appears to have no discoverable `01-xx-PLAN.md` files (the plan glob returned only phases 02–11). Large phases benefit from the same sub-plan breakdown structure used in later phases.
- **SUMMARY.md frontmatter inconsistency:** 7 SUMMARY.md files were missing `requirements-completed` frontmatter fields (SCAN-01, LAB-04, DOC-05, DOC-07, BRAND-01, BRAND-02, BRAND-03). The gsd-tools `summary-extract` command returned empty output for all files because of this. Frontmatter field completeness should be validated at plan-complete time.
- **Documentation + Obsidian sync deferred:** Guide syncs to the Obsidian vault were skipped in most phase executions. This creates drift between the planning system and the knowledge base. Per memory: all phase plans must include explicit docs update and Obsidian sync tasks.

### Patterns Established

- **GAP closure phase naming:** `NN-v{version}-gap-closure` and `NN-{feature}-wiring-fixes` as dedicated end-of-milestone phases for closing audit findings
- **3-source requirements cross-reference table** in milestone audit as standard coverage gate
- **BACK-xx backlog entries with phase directory stubs** for tech debt that can't be closed in the current milestone
- **`<details>` collapse in ROADMAP.md** for archived milestone phase lists — keeps the roadmap scannable as phases accumulate
- **Milestone archival to `.planning/milestones/`** as authoritative historical record, with ROADMAP.md/REQUIREMENTS.md kept clean for next milestone

### Key Lessons

1. **Verification without integration testing is incomplete.** All 11 phases passed individual VERIFICATION.md checks, but the integration audit still found 2 wiring gaps (INT-01, INT-02). Unit-level verification and cross-phase integration are separate quality gates — both are necessary.
2. **Packaging is easy to forget and hard to notice.** PACKAGE-01 (React static assets missing from pip wheel) would have been invisible until someone ran `pip install` in a fresh virtualenv. Packaging verification must be part of phase exit criteria whenever pyproject.toml or build artifacts change.
3. **Documentation debt compounds.** 9 stale VALIDATION.md files + 7 incomplete SUMMARY.md files + deferred Obsidian syncs = a documentation state that drifts far from the code. Treating docs as a first-class task in every plan execution (not a post-milestone cleanup) prevents this accumulation.
4. **Type confusion bugs survive code review.** MISMATCH-01 (passing a string directly to `quantum_safety_label()` instead of the NIST level it expects) was a semantic type mismatch that Python's dynamic typing couldn't catch. The regression tests in `test_gap_closure.py` are the right fix — ensure classifiers have unit tests that assert output types, not just no-exception execution.

### Cost Observations

- Model mix: Sonnet 4.6 primary throughout milestone
- Sessions: Multiple multi-hour sessions; 263 commits across the milestone
- Notable: Gap closure phases (10, 11) required approximately the same planning and execution effort as primary phases despite targeting only 3 defects — defects in integration wiring are not cheaper to fix than features

---

## Milestone: v4.1 — Foundation Polish

**Shipped:** 2026-04-08
**Phases:** 5 (12–16) | **Plans:** 10 | **Files changed:** 80 (+10,261 / -638)

### What Was Built

- **CLI correctness sweep:** Fixed generated config field names, replaced `[owner]` placeholder with dev-install workflow, bumped all 5 version string locations to 4.1.0 including pyproject.toml (caught by gap-closure phase)
- **Interactive mode rewrite:** Fully replaced interactive_config() — auto-detected timezone, hardcoded 17-port consulting TLS defaults, profile selection menu (quick/standard/deep), JWT/container/source scanner prompts, targets-first prompt order, unified data classification menu
- **Scoring end-to-end correctness:** Calibration profile (strict/balanced/lenient) now correctly applied in compute_readiness_score(); dashboard reads calibration.profile from intelligence JSON; validate.py no longer flags non-existent artifacts; migration_advisor pattern strings now match risk_engine finding titles
- **Dead code elimination:** Legacy connector stubs (aws_stub.py, azure_stub.py, windows_adcs_stub.py) deleted; orphaned scorecard.py + test removed; SSH cfg.scan mutations moved inside try block; 14 VALIDATION.md files updated to nyquist_compliant: true
- **Flow C closure (Phase 16):** Two one-line fixes that audit found — pyproject.toml version and interactive.py output dir default — closed the E2E gap from interactive wizard to dashboard profile display

### What Worked

- **Audit-then-gap-closure pattern established in v3.9 paid off immediately.** The v4.1 audit found CLI-04 and SCORE-04 as two precise, actionable gaps (not ambiguous issues). Phase 16 closed both in a single plan with 4 targeted edits. The pattern of audit → gap-closure phase → milestone close is now validated across two milestones.
- **TDD RED-first discipline caught real bugs.** Every plan pair (N-01 scaffold, N-02 implementation) proved the bug existed before fixing it. Phase 16 specifically used importlib.metadata.version() inspection to distinguish the installed egg-info version from the runtime __version__ — a gap that code inspection alone would have missed.
- **Phase 15 (VALIDATION.md hygiene)** closing 14 stale files in a single plan means the next milestone starts with an accurate Nyquist baseline — the v3.9 retrospective specifically called this out as debt. Fixed and won't compound.

### What Was Inefficient

- **Two SUMMARY.md files missing `one_liner` frontmatter:** The `summary-extract` CLI returned empty for all 10 SUMMARY.md files — the field isn't being written by the execute-phase workflow. This means MILESTONES.md auto-generation falls back to verbose description strings rather than crisp one-liners. The frontmatter contract needs enforcement at plan-complete time.
- **Interactive mode tech debt (DEFAULT_TIMEZONE, _prompt_ports) deferred twice:** Deferred in Phase 13 to Phase 15; Phase 15 didn't address. Zero runtime impact but the dead code accumulates. These should have been deleted in Phase 15 alongside the scorecard cleanup — they're adjacent hygiene items.
- **Phase 16 could have been avoided:** CLI-04 (pyproject.toml version) and SCORE-04 (output dir default) were both identified by the milestone audit, meaning they slipped through all 4 phases of verification. Had test_packaging.py included `importlib.metadata.version()` verification from Phase 12, CLI-04 would have been caught immediately.

### Patterns Established

- **Two-edit gap-closure pattern:** A gap-closure phase targeting only 2 files with 2 targeted edits is valid and fast — avoid over-engineering the fix just because it has a phase to itself
- **importlib.metadata.version() vs __version__:** When testing package version consistency, inspect the installed package manifest (importlib.metadata) not just the module attribute — they can diverge with editable installs if pyproject.toml isn't updated
- **output dir alignment as integration contract:** Dashboard QUIRK_OUTPUT_DIR default and interactive_config() output dir default are a cross-component contract — both must agree for E2E profile passthrough to work; this should be a formal integration test

### Key Lessons

1. **GAP-closure phases scale down cleanly.** v4.1's gap-closure was 2 files / 4 lines vs v3.9's 3-defect Phase 11. The same planning structure (audit → gap-closure → milestone close) works at both scales — don't skip it for "small" gaps.
2. **Version consistency needs manifest-level verification.** Runtime __version__ and installed package version (importlib.metadata) are independent until pip install -e . is run. Test both, not just the module attribute.
3. **Deferred dead code has a shelf life.** DEFAULT_TIMEZONE and _prompt_ports() were deferred twice before this retrospective. They should have been deleted in Phase 15 — dead code that survives two milestones becomes permanent fixture.
4. **SUMMARY.md `one_liner` field needs enforced.** Auto-extraction from SUMMARY.md frontmatter is only useful if the field is actually populated. This is a workflow enforcement gap, not a content gap.

### Cost Observations

- Model mix: Sonnet 4.6 primary throughout milestone
- Sessions: Intensive 2-day execution (2026-04-06 → 2026-04-08)
- Notable: Correctness-only milestone with no new features — lowest code churn of any milestone; highest precision (22/22 requirements satisfied, 2/2 audit gaps closed)

---

## Milestone: v4.2 — Identity Crypto

**Shipped:** 2026-04-24
**Phases:** 8 (17–24; Phase 25 deferred) | **Plans:** 14 | **Tests at ship:** 352

### What Was Built

- **Three identity protocol scanners:** DNSSEC (RFC 8624/9905 3-tier classification via dnspython authoritative query), SAML/OIDC (defusedxml XXE-safe lxml parsing, RSA-1024/SHA-1 detection, OIDC discovery), Kerberos (impacket AS-REQ unauthenticated probe, 7-etype severity map) — the first major scanner expansion since Phase 3
- **Three Docker chaos lab profiles:** BIND9 with 4 pre-signed DNSSEC zones, SimpleSAMLphp with RSA-1024 signing cert, Samba DC with RC4-enabled realm — complete testbeds for all three identity scanners
- **Full identity CBOM pipeline:** all three protocols produce CycloneDX components; Pass 2/3 skip lists prevent hollow X.509 artifacts; DNSSEC required a separate gap-closure phase (23) to add it to Pass 2 cert skip list
- **Identity surface in dashboard:** React Identity tab with per-protocol summary cards, FastAPI IdentityFinding Pydantic model, identity_findings[] in /api/scan/latest, Findings table protocol filter — identity findings fully wired end-to-end
- **Three-phase gap closure sweep:** Phase 22 (NameError + CBOM skip lists), Phase 23 (DNSSEC Pass 2 certificate skip), Phase 24 (scan-window timing ISSUE-3 HIGH) — milestone audit found 4 gaps; all severity HIGH and above closed before ship

### What Worked

- **Audit-at-v3 pattern proved its value.** The v3 milestone audit after Phase 23 completion found ISSUE-3 (HIGH scan-window timing defect) that would have been invisible in production — Kerberos timeouts silently excluding DNSSEC/SAML endpoints from the API response. Without the audit, the Identity tab would have appeared empty under realistic network conditions.
- **TDD RED-first caught domain-specific edge cases.** The SAML_NS constant requirement (lxml XPath returns empty without explicit namespace dict) and the kerberos _derive_realm IPv4 detection gap were both caught by RED tests before implementation, not after. The discipline of writing failing assertions first surfaces silent bugs that code review misses.
- **Impacket isolation decision paid off.** Keeping impacket in [identity] extras only (not core deps) prevented a pyOpenSSL transitive conflict from blocking all users. The KERB-03 graceful-degradation path means the scanner always works; ldap3 absence is a capability gap, not a crash.
- **Gap-closure phases scale to single-file fixes.** Phase 23 was a one-line addition to a skip tuple (`"DNSSEC"` to builder.py Pass 2). Phase 24 was a two-line change (session_start wired from run_scan.py). These tiny fixes still got their own planned phases with TDD scaffolds — that rigor confirmed the fix was correct and protected against regressions.

### What Was Inefficient

- **DNSSEC-04 required three gap-closure phases to fully close.** The CBOM skip list was initially missed in Phase 22 (which handled SAML/Kerberos but not DNSSEC), caught in Phase 23, then the scan-window timing defect was found in Phase 24. A more complete Phase 22 spec would have covered all three protocols equally — the gap existed because DNSSEC was structurally different (no X.509 cert components at all) and wasn't treated the same way in the builder audit.
- **Phase 25 deferred at ship.** ISSUE-2 (ldap3) and NEW-ISSUE-1 (OIDC RS256 identity routing) were identified by the v3 audit but not closed before milestone. Both are small fixes (one dependency line + one if-branch in scan.py). They should have been Phase 25 candidates from the audit's first pass, not discovered at v3.
- **expected_results_v3.md missing identity chaos lab entries.** CLAUDE.md explicitly requires updating expected_results.md when detection logic changes. This was flagged as NEW-ISSUE-3 in the audit but not fixed during the milestone. One of the clearest CLAUDE.md rule violations in this milestone's execution.

### Patterns Established

- **Per-protocol CBOM elif branches + skip lists:** Each new protocol scanner requires both an addition to builder.py (elif branch for algorithm registration) AND an entry in the Pass 2 cert skip tuple AND the Pass 3 protocol-component skip tuple. Checklist item for all future identity-class scanners.
- **Shared session_start as scan session contract:** All scanners that run sequentially from run_scan.py must accept a `session_start` parameter and use it rather than calling `datetime.now()` internally. This is now an established interface contract — future scanners should follow it from Phase 1, not as a gap closure.
- **Direct authoritative NS query for DNSSEC:** System resolver always strips the DO bit. Any DNSSEC scanner must use `dns.resolver.resolve()` against the authoritative NS directly, not the system stub resolver. Documented once here so the next DNSSEC-adjacent feature doesn't rediscover it.

### Key Lessons

1. **The scan-window query is a systemic integration test.** GET /api/scan/latest's 1-second window around MAX(scanned_at) is fragile by design — any sequential scanner that can timeout will skew the anchor. The shared session_start pattern (Phase 24) fixes this, but the API query itself should be reviewed for future scanner additions.
2. **CBOM skip list coverage must be audited symmetrically.** Phase 22 added SAML + KERBEROS to skip lists but missed DNSSEC (different shape — no X.509 components, needs a different skip path). Future builder.py changes should audit all 3 identity protocols plus TLS/SSH in the same pass.
3. **expected_results.md updates are not optional.** CLAUDE.md makes this an explicit requirement when detection logic changes. All three identity chaos lab profiles (bind9-dnssec, simplesamlphp, samba-dc) are missing entries. This compounds: the longer it's deferred, the harder it is to write accurate expected results from memory.
4. **Graceful degradation must be installable too.** KERB-03's ldap3 path gracefully degrades — but graceful degradation is only useful if the happy path is achievable. A dependency that can never be installed (ldap3 absent from pyproject.toml) is not a graceful degradation; it's a permanently broken feature. The fix is trivial (one line); the lesson is to verify every import-guarded dependency exists in some installable group.

### Cost Observations

- Model mix: Sonnet 4.6 primary throughout milestone
- Sessions: Extended execution across 2026-04-08 → 2026-04-24 (16 days including research and gap-closure cycles)
- Notable: Three gap-closure phases after primary feature work — audit-driven rigor caught ISSUE-3 HIGH that would have caused silent data loss in the Identity tab under realistic conditions; cost justified by correctness guarantee

---

## Milestone: v4.3 — Data at Rest

**Shipped:** 2026-04-26
**Phases:** 7 (25–31) | **Plans:** 24 | **Tests at ship:** 504 collected

### What Was Built

- **Identity Findings Accuracy carry-over (Phase 25):** OIDC RS-family routing fixed in `_derive_identity_findings()`, TLS-bleed guard in `_derive_findings()`, `ldap3>=2.9.1` added to `[identity]` extras, and full chaos lab expected results oracle written for all three v4.2 identity scanner profiles — the first milestone where a prior-milestone audit finding arrived pre-packaged as Phase 1 of the new milestone
- **GCP Connector (Phase 26):** 47-entry KMS algorithm map including PQC key types, Cloud SQL TLS enforcement detection, GCS CMEK detection — GCS enumeration data stored and forwarded to Phase 28, eliminating duplicate API calls
- **Database Encryption Detection (Phase 27):** PostgreSQL 3-tier SSL probe using `pg_has_role()` privilege check, MySQL `Ssl_cipher` session scanner, RDS `StorageEncrypted`+`KmsKeyId` via existing boto3 session; `dat_scan_json` ORM column established as shared dependency; `dar_` 5th subscore prefix introduced; Docker chaos lab for database targets
- **Object Storage Audit (Phase 28):** S3 per-bucket severity ladder via `ThreadPoolExecutor(max_workers=10)`, Azure Blob `keySource` classification, GCS CMEK sentinel reuse confirming zero duplicate storage API calls; MinIO chaos lab; dar_storage evidence counters with SCORE_WEIGHTS 12.0/4.0
- **Kubernetes Secrets Inspection (Phase 29):** EKS/GKE/AKS managed cluster encryption APIs, secret type enumeration without reading values, RBAC-403 degradation, `encryption-config-inaccessible` invariant; gap closure plan 29-04 closed three VERIFICATION gaps after primary implementation
- **HashiCorp Vault Connector (Phase 30):** Transit keys with PQC positive findings (`ml-dsa`/`slh-dsa` → quantum-safe), PKI CA cert algorithm detection, auth method risk tiering; dedicated chaos lab at port 28200; conftest.py SHA-1 shim required for cryptography 46.x compatibility
- **Trend Analysis (Phase 31):** `compute_trend_report()` using `scanned_at`-based session grouping (no new SQLite table), score delta, net-new/resolved findings by severity, `GET /api/trends` FastAPI route, React `TrendsPage` with `useTrendsData` hook — first cross-session intelligence feature

### What Worked

- **CRITICAL PATH designation for Phase 27 paid off.** Marking Phase 27 as the explicit critical path dependency (`_ensure_v43_columns()` and `dat_scan_json` shared by Phases 28, 29, 30) allowed Phases 28/29/30 to be planned and executed in logical parallel with full confidence that the schema was stable. No rework required from schema drift.
- **GCS sentinel reuse design (STOR-03).** The decision to have Phase 26 store GCS bucket data in `gcs_scan_json` and Phase 28 read from it — rather than each making independent `storage.buckets.list` API calls — required upfront API boundary agreement. That contract worked as designed: zero duplicate GCS calls in a single scan run.
- **dar_ prefix as 5th parallel subscore.** Introducing `dar_` as a parallel prefix to `identity_` (rather than extending an existing subscore) kept the scoring infrastructure separable. This architectural choice, made at roadmap-creation time, meant all 6 dar_ scanner contributions (db, storage, k8s, vault) could be added independently without touching each other.
- **Phase 25 carry-over pattern.** Treating the v4.2 audit's NEW-ISSUE-1 and ISSUE-2 as the literal Phase 25 of v4.3 — rather than shoehorning them into v4.2's close — produced a cleaner milestone with explicit traceability. The carry-over was pre-planned at roadmap creation, not discovered mid-execution.
- **Gap closure plan 29-04.** After primary K8s implementation, VERIFICATION.md surfaced CR-01/02/03 (RBAC counter, AKS per-cluster inaccessible, service_detail alignment). Plan 29-04 closed all three in one targeted plan — the audit-then-gap-closure pattern validating at 3-gap scale again.

### What Was Inefficient

- **W-2: `dat_scan_json` always NULL.** The evidence counters were wired via `service_detail` parsing, which works for scoring, but the `dat_scan_json` column itself is never populated by any DB scanner. This was a structural gap — the column was introduced in Phase 27-01 as part of the ORM schema but no Phase 27 plan wrote to it. It should have been a Phase 27 exit criterion: "`dat_scan_json` is non-null after a DB scan."
- **W-1: Vault CBOM Pass 1 fragile.** The decision to leave Vault endpoints registering algorithms through the default `else` clause (D-14) is architecturally fragile — a future `VAULT` addition to the Pass 1 skip list would silently break transit key registration. This was a known trade-off (documented in SUMMARY.md) but should have been resolved with an explicit `elif ep.protocol == 'VAULT'` guard in the same plan that introduced the skip entries.
- **`__init__.py` version skew.** `quirk/__init__.py` still read `4.2.0` at milestone close despite `pyproject.toml` being `4.3.0`. This was caught during milestone archive and fixed, but it repeated the v4.1 lesson (importlib.metadata vs module attribute). The version bump should be a required milestone execution step, not a milestone-close finding.
- **TREND-04 visual render deferred from Plan 03.** The React `/trends` page code was committed in Plan 31-03 but the human verification checkpoint was accepted without running the dashboard in a browser. Visual rendering confirmation should be a blocking checkpoint, not an acknowledged deferral — a blank /trends page in production is a user-visible regression even if the API is wired.

### Patterns Established

- **CRITICAL PATH annotation in roadmap:** When a phase establishes shared schema or infrastructure that multiple downstream phases depend on, mark it explicitly in the roadmap as `(CRITICAL PATH)`. This makes dependency sequencing unambiguous for any executor.
- **GCS sentinel reuse contract:** Scanner A stores API enumeration results in a JSON column; Scanner B reads from that column rather than re-fetching. This pattern eliminates duplicate cloud API calls for any two scanners that share a common enumeration step. Document the producer-consumer contract in both SUMMARY.md files.
- **dar_ prefix as independent subscore slot:** New scanner surface areas that score independently of each other should introduce their own prefix in `evidence.py`/`scoring.py`, not share an existing prefix. Keeps surface scoring separable for future per-surface dashboard breakdowns.
- **conftest.py shim for upstream library breaks:** When a transitive dependency changes behavior across versions (cryptography 46.x SHA-1 deprecation), add the shim to `conftest.py` rather than patching individual test files. One location, visible to all tests.

### Key Lessons

1. **Column-level exit criteria.** A new ORM column that is always NULL is not "implemented" — it's a stub. Exit criteria for any plan that introduces a new DB column must include: "column is non-null after a successful scan run." Otherwise the column exists in the schema but fails the JSON contract it was designed to serve.
2. **CBOM skip list symmetry is still not automatic.** This lesson appeared in v4.2 (DNSSEC missed in Pass 2). In v4.3, the Vault `elif` guard was skipped intentionally (D-14) — but the fragility was acknowledged rather than resolved. A future audit that catches a transit key registration regression will trace back to this decision. The correct fix is an explicit `elif ep.protocol == 'VAULT'` in Pass 1.
3. **Version bump is a milestone phase task, not a milestone-close finding.** `__init__.py` and `pyproject.toml` version consistency should be a required exit step for the milestone's final phase (or a dedicated gap-closure plan), not discovered at archive time. Add to the phase exit checklist.
4. **Visual rendering is a blocking checkpoint.** Frontend code that is committed but never rendered in a browser is in an unknown state. The `/trends` page deferred from Plan 03 is the canonical example. Human checkpoint at Plan 31-03 should have been `blocked` (not `accepted`) until browser confirmation was obtained.

### Cost Observations

- Model mix: Sonnet 4.6 primary throughout milestone
- Sessions: 2-day execution (2026-04-24 → 2026-04-26); ~208 commits
- Notable: Heaviest infrastructure milestone to date — 6 new scanner surfaces, 16 chaos lab profiles total at ship. Fastest per-phase execution of any milestone (24 plans in 2 days). Critical path discipline and pre-planned carry-over phase kept rework near zero.

---

## Milestone: v4.5 — Reliability & Gap Closure

**Shipped:** 2026-05-03
**Phases:** 7 (38–44) | **Plans:** 40

### What Was Built

- Phase 38: 5-min SESSION_BRACKET fix for `/api/scan/latest` implicit-latest branch + wave_0_complete flip — closed both v4.4 carry-over defects
- Phase 39: Data at Rest React tab — DarFinding Pydantic model + 4 category tables (DB/ObjectStorage/K8s/Vault) — shipped deferred DASH-05
- Phase 40: `_derive_all_profiles()` runtime parser for lab.sh + `expected_results_v4.md` 13-profile oracle + chaos-lab.md 8 profile sections
- Phase 41: TimeoutsCfg/RetryCfg sub-tables, `_wrapped_phase` BaseException helper, scan_error_category column, zero code-reason skips, < 60s default suite
- Phase 42: CycloneDX 1.6 schema gate across 18 profiles; classifier coverage gate; MOTION_PLAINTEXT_PROTOCOLS / DAR_SKIP_PROTOCOLS constants; parametrized skip-list tests
- Phase 43: Zero browser console errors; EmptyStateCard/PageSpinner; axe-core GHA workflow; WCAG AA focus rings; DOM-sentinel PDF gate
- Phase 44: DB/Vault/identity UAT chaos lab integration tests; Phase 31 seeded-DB /api/trends test; 7 of 14 STATE.md carry-over gaps closed

### What Worked

- **Structural drift elimination over discipline** — `_derive_all_profiles()` reading docker-compose.yml at runtime is a permanent fix to a recurring 3x drift problem; better than asking humans to keep a list in sync
- **Parametrized test coverage of skip lists** — extracting MOTION_PLAINTEXT_PROTOCOLS and DAR_SKIP_PROTOCOLS as constants and testing them parametrically caught previously invisible edge cases
- **DOM sentinel for PDF** — waiting for `body[data-ready]` attribute instead of a fixed sleep is the correct asynchronous handshake pattern; discovered organically
- **UAT automation via chaos lab** — closing 7 carry-over items by wiring existing chaos lab profiles to pytest integration tests (rather than one-off scripts) was high-leverage

### What Was Inefficient

- REQUIREMENTS.md checkboxes for GAP-03, GAP-04, CBOM-03 were not updated when the work landed in their respective phases — discovered at milestone close; cost minor cleanup time
- Progress table in ROADMAP.md drifted (phases 38/40/41/42 showed wrong plan counts) — could be fixed automatically when plans complete
- v4.4 RETROSPECTIVE.md entry was never written — skipped gap carried to v4.5 close

### Patterns Established

- `_wrapped_phase` pattern: every scanner phase in run_scan.py should use the BaseException helper — mandatory for all future scanner additions
- Chaos lab UAT automation: when a manual UAT item exists and a chaos lab profile covers it, write an integration pytest test against the profile rather than leaving it as human-UAT
- CycloneDX validation gate: schema validation is now part of CI; new CBOM additions must not introduce schema violations
- DOM-sentinel pattern for async UI/PDF testing: set `body[data-ready]` in React after data loads; wait for it in Playwright

### Key Lessons

1. **Drift is structural, not discipline** — any list that humans must keep in sync with a system file will drift; generate it from the system file at runtime instead
2. **UAT debt accumulates into a milestone-scale task** — 14 carry-over items from v4.2/v4.3 required a full phase (44) to address; keep UAT debt under 5 open items per milestone
3. **Parametrize what you test, not what you eyeball** — skip lists and protocol labels are logic that can be wrong silently without parametrized coverage
4. **Schema validation in CI, not just "it looks right"** — CBOM output was spec-valid but this was only verified locally until Phase 42; gate it from the start of any schema-producing feature

### Cost Observations

- Sessions: ~212 commits across 5 days
- Model: Claude Sonnet 4.x (mixed)
- Notable: Phase 41 (7 plans) was the heaviest single phase; systematic robustness work benefits from tight plan decomposition

---

## Milestone: v4.6 — Enterprise Readiness

**Shipped:** 2026-05-05
**Phases:** 6 (45–50) | **Plans:** 24 | **Commits:** 105 | **Timeline:** 3 days

### What Was Built

- Phase 45: `[all]` meta-extra + `quirk.util.optional_extra` probe registry + coverage-gap advisory findings — zero ImportError crashes on `pip install quirk`
- Phase 46: 5 new TLS certificate-defect finding types (expired/self-signed/untrusted-CA/weak-RSA/weak-EC); `chain_verified` DB column with sslyze + fallback plumbing; `tls-cert-defects` chaos lab profile (4 nginx services on 13444–13447)
- Phase 47: `quirk.util.targets` module — comma/`@file`/CIDR multi-target parsing; `--targets-file` CLI flag; nmap pre-scan discovery with `--max-parallelism 100` and 10,000-probe budget TTY guard; CBOM json-validation optional-extra advisory
- Phase 48: `_build_finding` chokepoint enforcing non-empty description/remediation; `NIST_IR_8547_DEPRECATION` constant; FIPS 203/204/205 terminology throughout; CI grep gate (`test_pqc_terminology_gate.py`)
- Phase 49: `quirk/compliance/` module with 24-entry `COMPLIANCE_MAP` (PCI-DSS 4.0.1/HIPAA/FIPS 140-3); `_normalize_for_compliance` longest-prefix-first matcher; staleness CI gate; `quirk compliance status` CLI; Compliance Summary Jinja2 block in reports
- Phase 50: `docs/architecture.md` (3 Mermaid diagrams, connector credential matrix) + `docs/operators-guide.md` (compliance runbook, quarterly cadence); both synced to Obsidian vault `Reference/`

### What Worked

- **Chokepoint-enforced contracts** — `_build_finding` as the single finding emitter made the "non-empty description" invariant trivially testable without touching 20+ call sites individually; the CI grep gate acts as a second enforcement layer
- **3-day execution velocity** — tight milestone scope (7 backlog items, 36 requirements, zero new pip deps in core path) enabled fast execution without context overhead
- **TDD RED-before-GREEN discipline** — Phase 49 Plan 01 spent a full plan writing 5 RED-state tests before any implementation; by Plan 05 all 5 tests were GREEN with zero rework
- **Milestone audit at v4.5 close pre-positioned v4.6** — because requirements, scope, and integration gaps were clarified before execution started, phases 45–50 had no ambiguity at execution time
- **`_normalize_for_compliance` longest-prefix-first** — category normalization using a sorted-by-length descending map cleanly handled f-string title variants without runtime regex

### What Was Inefficient

- Phase 47 ROADMAP.md plan references accidentally listed Phase 45 plan names (copy-paste from template) — discovered at milestone audit; minor cleanup
- Phase 46 VERIFICATION.md was never authored; the milestone closed with a `passed_with_followup` status rather than a clean pass — artifact discipline should match code discipline
- BACK-87 (lab.sh PROFILE_ARGS override bug) was discovered during Phase 46 live-fire verification, introduced workaround friction for that phase and all future chaos lab work until fixed

### Patterns Established

- **Advisory finding pattern** — `ADVISORY`-category CryptoEndpoints + coverage-gap findings are the standard way to surface "configuration missing" without a scan crash; any new optional scanner should follow Phase 45 patterns
- **`_build_finding` chokepoint pattern** — all new finding types should go through `_build_finding()`; no direct dict construction in risk_engine branches
- **Compliance module `UNMAPPED_TITLES` allow-list** — intentionally unmapped finding categories (non-cryptographic advisories) are documented in `UNMAPPED_TITLES` with inline justification; new finding categories need an explicit entry or an UNMAPPED_TITLES annotation
- **Staleness infrastructure for regulatory mappings** — any compliance or regulatory mapping needs `last_verified` + `source_url` + staleness CI gate; this pattern from Phase 49 is the template for future compliance work

### Key Lessons

1. **Scope discipline pays off** — tight scope (zero infra, zero new dependencies in core path, 7 backlog items → 36 requirements) enabled 3-day execution; feature creep and scope drift are the primary execution velocity killers
2. **Chokepoints beat convention** — a single enforced entry point (`_build_finding`) with an assertion is more durable than a convention ("remember to set description") documented in a comment
3. **Regulatory mappings rot without maintenance infrastructure** — shipping a compliance mapping without a staleness CI gate and operator visibility is tech debt from day one; Phase 49 built the infrastructure correctly
4. **Artifact completeness is a first-class deliverable** — Phase 46's missing VERIFICATION.md meant the audit had to work around it; VERIFICATION.md should be authored atomically with the last plan, not deferred

### Cost Observations

- Sessions: 105 commits, 3 days (2026-05-03 → 2026-05-05)
- Model: Claude Sonnet 4.6
- Notable: Phase 49 (5 plans) was the heaviest; compliance module design benefited from the RED-state scaffold phase buying time to think about normalization edge cases before implementation

---

## Milestone: v4.8 — Pre-Primetime Hardening + Operating Model

**Shipped:** 2026-05-14
**Phases:** 13 (57–68, including 64.1) | **Plans:** 53 | **Tasks:** 122

### What Was Built

- Wave A (Phases 57–62): All 15 audit blockers closed — JWT TLS verification, SAML SSRF allowlist, argument-injection guards, bearer auth + CSRF, CORS lockdown, rate-limit middleware, `safe_str` credential scrubbing, score arithmetic clamps, CBOM Pass-1 coverage expansion, React hook cancellation pattern
- Wave B (Phases 63–68): Scheduled scanning, multi-scan trend timeline with regression chips, dashboard-initiated scan with live stage polling, scan history/clone/compare, resumable partial-failure scans, stable operator error-code registry
- Phase 64.1 (audit residual): 5 code fixes for remaining BLOCKERs + 14 structured dispositions (13 deferred-v4.9, 1 wont-fix); AUDIT-TASKS.md zero bare-open BLOCKERs at v4.8 close

### What Worked

- Wave A / Wave B split made the primetime cutover rationale self-documenting; every executor knew exactly what was gating
- Parallel Wave A execution (6 phases on disjoint code paths) compressed the hardening sprint to 2 days
- Pre-phase audit (2026-05-08) with an explicit `AUDIT-TASKS.md` ledger meant zero ambiguity about what "done" looked like at every step
- UAT walkthroughs for browser-visual behaviors completed in the same session as milestone close (no carry-over)

### What Was Inefficient

- REQUIREMENTS.md checkbox tracking fell behind — 15 requirements implemented but never ticked; caught at milestone close pre-flight
- Phase 62 SUMMARY.md files for Plans 01–03 missing (worktree cherry-pick gap); documentation artifact, not code gap, but adds friction at close
- `status: pass` in HUMAN-UAT.md is not recognized by the SDK — only `status: complete` passes the audit gate; discovered at close instead of at execution time

### Patterns Established

- Audit-ledger-as-milestone-input: AUDIT-TASKS.md maps directly to phase requirements with traceability IDs; this pattern should be reused for v4.9 which consumes the same ledger
- Error registry (`quirk/errors.py`): INSTALL-xxx / DASHBOARD-xxx / SCAN-xxx stable codes with cause+remediation is now the mandatory format for all operator-facing errors
- `_wrapped_phase()` + `ScanCheckpoint`: all 12 scanners now use uniform error capture + resumability; new scanners added in v4.9 must adopt the same pattern from day 1

### Key Lessons

- Wave gating requires a CI-enforced check, not just documentation — two phases tried to start Wave B before Wave A was fully closed; caught by executor state checks, not by automation
- `human_needed` VERIFICATION.md status must be resolved before milestone close — carrying it forward creates pre-flight noise; build a "UAT day" into the milestone timeline
- Browser-visual contracts (chart rendering, chip placement, FIFO state) are genuinely untestable by pytest and should be explicitly UAT-budgeted rather than treated as optional

### Cost Observations

- Model mix: Sonnet 4.x primary; Opus for planning agents
- Sessions: ~9 across 6 days (2026-05-09 → 2026-05-14)
- Notable: Wave A subagent parallelism was the most cost-efficient execution pattern in any milestone to date — 6 phases in 2 days with clear code-path isolation

---

## Milestone: v4.10.1 — Scoring Correctness Hotfix

**Shipped:** 2026-05-22
**Phases:** 1 (86) | **Plans:** 3 | **Tasks:** 6

> Note: v4.9 (Audit Depth) and v4.10 (Launch Readiness) retrospective sections were not authored at their closes — a documentation gap in the retrospective ledger. Their records live in `MILESTONES.md` and the `milestones/v4.9-*` / `milestones/v4.10-*` archives.

### What Was Built

- Single-phase vertical MVP slice fixing the marquee overall-readiness score that always rendered `100 / EXCELLENT`. Backend aggregator `_clamp(sum, 0, 100)` → `int(round(sum / 1.5))`; `ScoreGauge.tsx` `maxValue` prop + normalized fraction-based `_gaugeColor()`; six executive subscore radials + Data at Rest tab gauge wired to `maxValue={25}`; version 4.10.0 → 4.10.1 with operator-language changelog.

### What Worked

- Diagnosing the bug as a *triple-layer scale collision* before planning meant the fix scope was correctly bounded — backend + frontend coupled, render-side deferred. The "fixing one half displays a different wrong number" framing justified the single-phase atomic shape and held up through UAT.
- Pre-locking the deferred work (EVIDENCE-TALLY-01, RENDER-CLI-01/PDF-01) as v5.0 Future Requirements at milestone-open time meant the hotfix stayed surgical without losing the follow-up trail.
- TDD boundary tests (100 only at all-25, 0 only at all-zero) gave the aggregation change a precise correctness contract.

### What Was Inefficient

- **Recurrence of the v4.8 lesson:** HUMAN-UAT.md closed with `Result: PASS` but the `audit-open` parser still flagged Phase 86 as `[unknown]` at close — the same status-string recognition gap noted in the v4.8 retrospective (line 325) that was never fixed in the SDK. Cost a manual false-positive verification at close.
- `gsd-sdk query milestone.complete` produced a poor archive: it dumped a raw 1541-line copy of the live ROADMAP into `v4.10.1-ROADMAP.md` and emitted garbled accomplishments (`"One-liner:"`, `"Phase:"`) because the SUMMARY one-liner format didn't match its extractor. Both required full manual rewrite to match the curated archive convention established since v4.10.
- STATE.md prose body carried stale mid-phase content ("86-02 and 86-03 pending") long after the frontmatter said `completed` — resume relied on HANDOFF.json + git to disambiguate.

### Patterns Established

- **Aggregation-fix vs penalty-model-change distinction:** when a score is wrong, first determine whether the *inputs* (penalties) or the *aggregation* is broken. v4.10.1 was purely aggregation — leaving `SCORE_WEIGHTS` untouched kept the diff surgical and the regression surface tiny.
- **Physics-coupled MVP slicing:** when a bug spans layers such that a partial fix produces a *different* wrong output, treat the layers as one indivisible phase rather than separate ones.

### Key Lessons

- The HUMAN-UAT `status:` parser gap is now a *repeat* offender across two milestones — it should be filed as an SDK fix (accept `PASS` / `Result: PASS`) rather than re-litigated by hand at every close.
- Don't trust `milestone.complete`'s ROADMAP archive or accomplishment extraction blindly — always inspect and curate against the established archive format.

### Cost Observations

- Model mix: Opus for the resume + close orchestration; prior phase execution Sonnet-primary
- Sessions: ~2 (phase execution 2026-05-22 AM; milestone close 2026-05-22 PM)
- Notable: smallest milestone to date (1 phase) — overhead was dominated by close ceremony, not implementation

---

## Milestone: v5.0 — Stabilization + Tech Debt Sweep

**Shipped:** 2026-05-22
**Phases:** 6 (87–92) | **Plans:** 16

### What Was Built
Dependency hygiene (Node 20→24, defusedxml→hardened lxml); scoring correctness + six-subscore /25 transparency across CLI/HTML/PDF + 5 zero-algo CBOM profiles fixed; 5 new weak-TLS chaos-lab profiles + identity evidence verified; a digest-pinned OQS-nginx X25519MLKEM768 PQC-hybrid profile with a raw-openssl probe feeding a genuine quantum-safe CBOM component + agility bonus (the post-quantum scoring ceiling); vulture-confirmed dead-code cleanup + a permanent conftest DB-isolation fix; v5.0.0 release.

### What Worked
- **Research-shaped-by-phase:** skipping research on Phase 90 (a live spike had already answered every unknown) and running it on Phase 91 (which explicitly deferred file-resolution to a vulture pass) — research earned its place where uncertainty was real, and the 91 researcher *shrank the phase* by finding most BACK items already deleted.
- **Goal-backward verification caught a real seam break:** Phase 90's verifier found that the classifier alias + agility scoring were green while the probe→CBOM-builder integration was silently severed (no genuine quantum-safe component emitted). Three layers of passing tests had masked it. A one-line `_KEX_MAP` gap-closure fixed it.
- **The cleanup phase paid down the milestone's own bookkeeping debt:** Phase 91's CLEAN-03 retroactively closed Phase 89's `gaps_found` (unflipped LAB REQUIREMENTS rows).

### What Was Inefficient
- **Recurring REQUIREMENTS.md row-flip omission:** executors repeatedly left traceability rows `pending` after completing work (89 LAB rows, 90 PQC rows, 92 REL-01) — each needed a manual or gap-closure fix. A standing executor checklist item or a closeout sweep would remove the recurring toil.
- **Premature tag creation:** the 92-01 executor created the `v5.0.0` tag mid-phase (wrong commit); caught and deleted, recreated correctly at the final close-out HEAD via the human-verify checkpoint. Tag creation belongs only at the gated final step.
- **milestone.complete raw-dump + garbled accomplishments** required full hand-curation of MILESTONES.md (known issue).

### Patterns Established
- A demoable capability anchor inside a stabilization milestone (OQS-nginx PQC ceiling) gives an otherwise-internal cycle a customer-facing headline.
- Sequential-on-main execution (not worktree-parallel) is the right choice for Docker-coupled, human-verify-checkpoint-heavy phases.

### Key Lessons
- Verify the *integration seam*, not just the unit: passing classifier/scoring/evidence tests did not prove the probe→CBOM path was wired.
- Reconcile audit-open's literal status-string grep against the milestone audit's content-level judgment — VERIFICATION status strings (88 human_needed, 89 gaps_found) lagged reality.

### Cost Observations
- Model mix: planning/verification on opus + sonnet; executors + checkers on sonnet.
- Notable: a true stabilization cycle — bounded ≤6 phases per HORIZON; the value was in paid-down debt + one demoable anchor, not new surface.

---

## Milestone: v5.2 — Consulting-Grade Reporting

**Shipped:** 2026-05-24
**Phases:** 4 (97–100) | **Plans:** 12

### What Was Built
The output layer the detection engine never had: a shared `ExecContent` content model driving a CISO-readable executive narrative + transparent scoring (98), per-finding quantum-risk "so what" + weakness-specific remediation + code-signing expiry findings (99), and a branded PDF + editable DOCX export (100) — identical story across CLI/HTML/PDF/DOCX. Preceded by a focused v5.1 tech-debt cleanup phase (97).

### What Worked
- **One content model, many surfaces.** Building `build_exec_content` once and feeding all renderers made cross-surface parity structural rather than manual — the DOCX (a brand-new surface) inherited the exec narrative and findings for free, gated by a single parity test.
- **Research + pattern-mapper caught integration seams pre-plan.** The Phase 99 researcher found that CODE_SIGNING endpoints produced *zero* findings (so CTX-03 was "wire it in," not "tweak severity"); the pattern-mapper surfaced the optional-extra import trap for the DOCX renderer before a line was written.
- **Sequential-on-main execution for dependency chains.** With one plan per wave and strict data dependencies (catalog → enrichment → render), running executors sequentially on `main` (no worktree isolation) let each wave see the prior's commits — sidestepping this project's documented stale-base worktree-integration hazard with zero downside (no parallelism to lose).

### What Was Inefficient
- **Render tests assert presence, not appearance.** A column-order regression (99) and a header mid-word-wrap defect (100, FMT-02) both passed green render-parity tests and were only caught by human UAT / the locked UI-SPEC. Presence-not-position/appearance assertions are a recurring blind spot for report surfaces.
- **The portrait→landscape DOCX fix took two passes.** Pinning column widths can't conjure space a portrait page doesn't have; the structural fix (landscape) should have been the first move for a 7-column data table.

### Patterns Established
- **Per-surface design contracts can legitimately differ.** The v5.2 UI-SPEC locked *different* findings-table column orders for HTML (after Recommendation) vs CLI markdown (between Description and Recommendation) — an automated reviewer conflated them; the locked spec was the authority.
- **Code review ≠ goal verification.** The verifier confirmed happy-path success; code review caught the failure-path contract gaps (unbounded logo read, unguarded `doc.save`) that would have aborted a scan. Both gates are load-bearing.
- **Optional output formats follow the graceful-skip pattern.** python-docx mirrors Playwright: lazy import inside the function, advisory + return False on absence, never abort the scan.

### Key Lessons
- For report/document phases, gate visual fidelity (column order, wrapping, pagination) on human UAT or add order/appearance assertions — green parity tests are necessary but not sufficient.
- Wire-in gaps (a scanner that computes a value but never emits a finding) hide behind "passed" unit tests; the integration/research pass is what surfaces them.

### Cost Observations
- Model mix: planning on opus; research/pattern-mapping/execution/review/verification on sonnet.
- Notable: two human-UAT round-trips on the report surfaces (99, 100) were the highest-value feedback of the milestone — both caught real client-facing defects automated gates missed.

---

## Milestone: v5.5 — Distributed Hardening + Stabilization

**Shipped:** 2026-05-27
**Phases:** 4 (113–116) | **Plans:** 11

### What Was Built
Per-sensor Bearer-token auth + revocation (113); failure-isolated auto-merge on full sensor check-in (114); live-UAT stabilization sweep — idempotent enroll, importlib.resources cmvp packaging, scheduler arg fix with target preservation, phantom-row elimination + weak-TLS segment-b lab target (115); GO-conditional PyInstaller Windows packaging spike (116).

### What Worked
- **The review→fix→re-verify chain earned its keep.** Code review and the phase verifier caught three real defects that passed their own green tests: 114's inverted revoked-sensor filter (would mis-fire auto-merge and break the re-key flow), 115's malformed-cron scheduler-loop crash, and 116's overbroad Phase-108 hardgate test. Verification confirms must-haves; review catches what the tests don't assert.
- **Retroactive secure-phase + integration check before close** surfaced 113's missing SECURITY.md (threats_open 0 once verified) and proved the 113→114 auth/revocation seam end-to-end.
- **Deferring the version bump to milestone close** (rather than mid-115) avoided thrashing the version-string UAT tests; the bump touched only pyproject + two stale hardcoded literals.

### What Was Inefficient
- A stray uncommitted dashboard rebuild caused a `git stash`-pop conflict on build artifacts mid-execution — had to resolve to committed HEAD. Build artifacts with local drift are a recurring hazard.
- STAB-03 needed two passes: a NameError fix exposed a deeper target-orphaning gap (removing `--target` orphaned `schedule.target`), closed by generating a per-schedule config.

### Patterns Established
- Generated per-schedule scan config preserves `schedule.target` while conforming to run_scan's actual arg surface (no `--target`/`--output`).
- Downstream advisory-row filtering with a mandatory `IS NULL` clause (SQLite three-valued logic) keeps local trends data intact while cleaning merged output.

### Key Lessons
- A guardrail can be *too broad*: Phase 108's file-wide `continue-on-error` ban blocked a legitimately non-blocking spike job. Scope guardrails to the entity they protect.
- "Redundant" findings deserve a control-flow second look (the spike build's `continue-on-error` was load-bearing for the report step until `if: always()` was added).

### Cost Observations
- Model mix: orchestration on Opus; researcher/planner/executor/reviewer/verifier subagents on Sonnet.
- Notable: empty `requirements_completed` SUMMARY frontmatter recurred again (10/11 plans) — a standing executor-hygiene gap, non-blocking since traceability + VERIFICATION cover it.

---

## Milestone: v5.6 — Distributed Completion + Public Launch

**Shipped:** 2026-06-12
**Phases:** 6 (117–122) | **Plans:** 20

### What Was Built
Production Windows `--onedir` frozen sensor with live windows-latest CI smoke (117); zip + PowerShell Scheduled-Task installer, frozen-sensor E2E per-sensor auth, GitHub Release asset `quirk-windows-5.6.0.zip` (118); public-repo cutover — gitleaks full-history sweep, 3-pass git-filter-repo rewrite, repo PUBLIC, branch protection with required `Windows Sensor Smoke` check (119–120); SSRF guard rebuilt fail-closed + Actions SHA-pinning (120); port-scope discovery control with zero-result completion signal (121); 11-item audit tech-debt sweep + v5.6.0 ship (122).

### What Worked
- **Live CI as the truth source for Windows.** The v5.5 spike built but never RAN the exe; Phase 117's live run surfaced three Windows-only defects (repo trailing-dot, missing `.lark` data file, cp1252 encoding) that no amount of local verification would have caught.
- **Audit → cleanup-phase loop closed same-day.** The 13:30Z milestone audit recommended a cleanup phase; Phase 122 was inserted, executed (4 plans, 3 waves), and the audit updated with an addendum — all on 2026-06-12.
- **Human checkpoints around irreversible actions.** The history rewrite, visibility flip, and tag push each ran behind explicit human gates with full evidence presented (e.g., the tag checkpoint disclosed the pre-existing Dashboard Quality redness before asking).
- **Worktree executors adapted to the gitignored-`.planning/` reality**: absolute main-repo paths for plan files + SUMMARY.md written directly to the main repo, uncommitted — both Wave-1 agents ran clean in parallel.

### What Was Inefficient
- **Cross-session plans left no paper trail.** 119-02, 120-04, 120-05 executed across sessions with human gates but never wrote SUMMARYs/VERIFICATIONs — the milestone audit had to re-verify live state (gh api, gitleaks, check-runs) instead of reading documents.
- **The branch-protection context was wrong on first application** (YAML job key vs check-run display name) — caught only by a verification pass; would have blocked every PR silently.
- **filter-repo pass-2 ran on still-tracked paths** and wiped 86 working-tree files (recovered from the mirror). The corrected two-step pattern (rm --cached + commit, THEN filter-repo) is now a Key Decision.
- **gsd-tools commit falsely reports `skipped_gitignored`** in this repo even for tracked single files — plain git required.

### Patterns Established
- Two-step history-strip pattern: untrack + commit first, filter-repo second.
- Required-status contexts must use GitHub check-run display names.
- Release gating contract: the named required check gates the tag; unrelated red workflows are disclosed, not blocking.
- Public-repo GSD adaptation: `.planning/` is disk-only — absolute paths into the main repo for subagents, no docs commits, milestone archives maintained by hand.

### Key Lessons
- Run the artifact, not just the build, on the target OS before declaring feasibility.
- An irreversible flip (history rewrite, visibility) deserves its own phase with checkpoints — bundling it into autonomous execution would have removed the human gates that caught the context-name bug.
- Verification debt compounds: phases closed "live-verified" without documents forced the audit to re-derive evidence; budget the 10 minutes for SUMMARY.md even in human-gated sessions.

### Cost Observations
- Executor model: sonnet for all 122 subagents (2 worktree + 1 sequential + verifier + integration checker); orchestrator on the default model.
- Sessions: milestone spanned ~6 working sessions across 16 days (2026-05-27 → 2026-06-12), with the audit→cleanup→ship loop closing in one final session.
- Notable: wave-parallel worktree execution kept Phase 122's two fix-plans fully concurrent with zero merge conflicts (disjoint files_modified verified pre-dispatch).

## Milestone: v5.8 — Audit Closeout + SNMP Fingerprinting

**Shipped:** 2026-06-18
**Phases:** 5 (130–134) | **Plans:** 21 | **Commits:** 73 | **Timeline:** 4 days (2026-06-14 → 2026-06-18)

### What Was Built

- **15-row audit drain (Wave A, Phases 130–132):** Closed all remaining 2026-05-27 audit deferred rows — codesign column rename with additive migration, REST fuzzer per-scan dedup, Kerberos TCP→UDP RFC comment, DOCX exception logging with stack trace, SOURCE algo-hint RSA/AES variant granularity, rate-limit idle-bucket eviction, job target 422 validation, sensor-push UUID re-validation, SSRF TOCTOU accepted-risk doc, sensor CLI UUID guard, SIEM SSRF guard + CEF space escaping, console enroll single-session (no race window), auth token localStorage → sessionStorage + CSP header, HTML cover-page layout fix.
- **SNMP hardware fingerprinting (Phase 133):** Third hardware-detection signal via pysnmp 7 sync HLAPI; opt-in `[hw]` extras (pysnmp + sysdescrparser); dual-path vendor parsing; 4 nullable HardwareDevice ORM columns with additive migration; Cisco IOS Net-SNMP chaos lab container (alpine, port 20223/udp); CBOM Pass 4 quirk:hw-snmp-oid conditional property; snmp_meta.py 90-day CI staleness gate.
- **CBOM DEVICE/FIRMWARE hierarchy (Phase 134):** DEVICE parent component + FIRMWARE children via Component.components; HardwareComponent Pydantic schema on /api/scan/latest; React HardwareInventory two-row table (DEVICE row + FIRMWARE detail row) with distinct Badge labels in CBOM tab.
- **B-01 post-audit fix:** merge/scan.py hw_devices_for_cbom dict now projects all 4 SNMP fields via getattr; quirk:hw-snmp-oid now emitted on the distributed/merge path (was silently absent).

### What Worked

- **Wave gating worked cleanly:** Wave A (audit drain) hard-gating Wave B (SNMP + CBOM) prevented feature work from landing before the security technical debt was cleared. Zero temptation to skip the audit rows.
- **Structured HANDOFF.json from prior session** preserved the B-01 bug description precisely enough to fix in 2 minutes at session start — the `file`, `lines`, and `fix` fields in the JSON were immediately actionable.
- **Audit-then-close before tagging** caught B-01 in the milestone audit rather than post-ship. The pattern of running `/gsd-audit-milestone` before `/gsd-complete-milestone` continues to pay off.
- **getattr defensive projection pattern** for the B-01 fix was backward-compatible: older sensor DB schemas without SNMP columns don't break the merge path.

### What Was Inefficient

- **Phase Details duplication in ROADMAP.md:** The active phase section maintained both a `### Phases` list AND a full `### Phase Details` block with success criteria. At archive time, only the list is needed; the details are already in PLAN.md files. Consider dropping `### Phase Details` from active ROADMAP sections in v5.9.
- **VERIFICATION.md stale artifact (B-01 context):** Phase 133 VERIFICATION.md truth #7 recorded the staleness CI gate as FAILED when the live workflow already had the fix. The verifier ran before the workflow was updated. A post-execution re-check step would catch this.
- **21 plans but only 5 phases:** Wave A had many small plans (3–5 per phase) covering audit rows. Future audit-drain milestones could batch these differently — one plan per audit category rather than one plan per audit row.

### Patterns Established

- `[hw]` extras isolation: SNMP deps isolated from `[all]` with advisory import guard — pattern now established for future optional-dep hardware features.
- Dual-path vendor parsing (sysdescrparser primary, stdlib re fallback) — robust pattern for any text-based fingerprinting feature.
- B-01 class of bug: dict projection gaps in merge path vs ORM object path. Any new ORM column added to HardwareDevice must be manually added to the hw_devices_for_cbom dict in merge/scan.py.

### Key Lessons

- Dict projection gaps are invisible to unit tests that only test the single-node path. Cross-path integration tests (or a cross-reference audit in the milestone audit checklist) are needed to catch merge path regressions.
- The milestone audit's `integration` section (`cross-phase integration checker`) is where this class of bug surfaces. Don't skip it even when phases look clean individually.
- 4-day milestone cadence is achievable for audit-drain + incremental feature work on a well-established codebase. No research was needed; context was tight.

### Cost Observations

- Model: Claude Sonnet 4.6 throughout
- Sessions: 2 sessions (one for phases, one for audit + close)
- Notable: B-01 fix was 4 lines + structured handoff made it a 5-minute session start

---

## Milestone: v5.9 — Documentation Audit & Living Docs System

**Shipped:** 2026-07-30
**Phases:** 6 (135–138 + gap-closure 138.1, 138.2) | **Plans:** 10 | **Timeline:** 2026-06-18 → 2026-07-30

### What Was Built

- **Core docs refresh (Phase 135):** README bumped to v5.8.0 with hardware/CNSA 2.0/CBOM What's New content; CHANGELOG [5.7.0]/[5.8.0] entries; getting-started.md `[hw]` extras section; architecture.md §12 Hardware Scanning (signal chain, SNMP, CBOM hierarchy).
- **Operators guide expansion (Phase 136):** `docs/operators-guide.md` §9 (SNMP enable, CNSA 2.0 tiers, crypto-bridge) with every config default and severity value cross-checked verbatim against `hardware_tier.py`/`scan.py` source constants.
- **Report interpretation + admin guide (Phase 137):** `docs/report-interpretation.md` §10 Hardware Inventory; brand-new `docs/admin-guide.md` (console deploy, sensor enrollment, auth lifecycle, SNMP setup) — closed the admin-facing doc gap the v5.4+ distributed architecture had left open for three milestones.
- **Chaos lab docs + living docs system (Phase 138):** `docs/chaos-lab.md` §3.22 hwcompat SNMP profile; `CLAUDE.md` gained a Per-Phase Documentation Checklist + Milestone-Boundary Doc Review Template — permanent structural enforcement, not a one-time sweep.
- **Gap closures (138.1, 138.2):** the milestone's own audit caught 2 real defects the phases had shipped — CORE-04 (architecture.md §12 CNSA 2.0 tier severity inverted vs. the shipping code and operators-guide.md) and LIVE-03 (2 Obsidian vault guides gone stale despite passing an existence+mtime check). Both closed by inserted phases and independently re-verified by a follow-up re-audit.

### What Worked

- **The audit caught a real content defect, not just process gaps.** CORE-04 was a genuine "the docs say the opposite of what the code does" bug — the kind that erodes consultant trust with a client mid-engagement. Phase 135's verifier had only checked the tier section *existed*, not that its content agreed with source; the milestone audit's 3-source cross-reference is what surfaced it.
- **The living-docs machinery proved itself within the same milestone that introduced it.** Phase 138 added the CLAUDE.md checklist; phases 138.1 and 138.2 (which ran after) both followed it correctly (UAT-SERIES.md updates, Obsidian vault re-sync) — verified independently by re-reading git log and vault frontmatter dates rather than trusting the phases' own claims.
- **Re-auditing after gap closure caught a second-order staleness the first audit couldn't have known about:** `/gsd:validate-phase 136` and `137` were run between the first re-audit and this session's audit, closing Nyquist gaps the audit itself had recommended — comparing file mtimes (not just content) surfaced that the audit's own report was already out of date by the time milestone-close ran.

### What Was Inefficient

- **`.planning/REQUIREMENTS.md` checkbox drift recurred multiple times in one milestone** — CORE-01..04 stayed `[ ] Pending` after Phase 135 despite being implemented, then ADMIN-01..03 repeated the same pattern after Phase 137. This is the same class of issue Phase 135's own VERIFICATION.md flagged as a "process observation" but it wasn't fixed structurally — it kept recurring until a re-audit manually corrected it.
- **A stray `.planning/` file (`138-01-SUMMARY.md`) got force-tracked into git on 2026-07-05**, almost two months after the Phase 120 public-repo-exclusion policy was established — the `git add -f` guard rail that caught this class of mistake for `REQUIREMENTS.md` in Phase 138.1 didn't catch this one. Cleaned up at milestone close.
- **Inserted gap-closure phases (138.1, 138.2) landed in the wrong position in ROADMAP.md** — appended after the `## Backlog` section instead of within the phase-detail block, likely a side effect of how `/gsd:phase --insert` appends. Cosmetic only (didn't affect execution), but required manual cleanup at archive time.

### Patterns Established

- **3-source cross-reference (REQUIREMENTS.md checklist + traceability table + VERIFICATION.md) is what catches content-inversion bugs** that a presence-only "does the section exist" check misses. This is now the standard audit-milestone check, not an enhancement.
- **Vault sync must be verified by content diff, not existence + mtime.** LIVE-03 passed an existence+mtime check while actually being stale; 138.2 and the subsequent re-audit both switched to byte-for-byte diffing vault body vs. `docs/` source.
- **A milestone audit report is itself a snapshot that can go stale.** If gap-closure work or `/gsd:validate-phase` runs happen between the audit and `/gsd:complete-milestone`, re-check file mtimes against the audit's own write time before trusting its "action needed" list.

### Key Lessons

- Doc phases need the same rigor as code phases: "the section exists" is not "the section is correct." Any doc phase that transcribes values from source code (tier tables, config defaults, port numbers) should have its VERIFICATION.md cross-reference those values against the actual source, not just check for section headings.
- Governance/process machinery (like a CLAUDE.md checklist) isn't proven by being written — it's proven by the next phase actually following it. Treat the first 1-2 phases after introducing new process machinery as an implicit test of that machinery.
- `.planning/` exclusion-policy drift (accidental `git add -f`) is a recurring failure mode across this project (now caught 3 times: REQUIREMENTS.md in 138.1, again implicitly in the re-audit, and 138-01-SUMMARY.md here). Worth a structural guard (pre-commit hook or CI check that fails on any `.planning/*` path in a diff) rather than relying on each session to catch it by hand.

### Cost Observations

- Sessions: 2+ (phase execution, first audit + gap closures, this session's re-audit + close)
- Notable: the milestone was reopened for audit at least twice (the file mtimes show a first audit at 13:11, Nyquist validations added 13:30–13:36, and this session's audit + close running after both) — a docs-only milestone still took multiple audit passes to fully close, underscoring that "docs-only" doesn't mean "low-rigor."

---

## Milestone: v5.11 — Discovery at Scale + Backlog Drain

**Shipped:** 2026-08-11
**Phases:** 4 (144–147) | **Plans:** 16 | **Tasks:** 35 | **Requirements:** 11/11
**Audit:** `passed` (after closing all six findings) | **Version:** 5.10.0 → 5.11.0

### What Was Built

Chunked, partial-result-tolerant nmap discovery, reachable end-to-end from the dashboard for the
first time: batches derived from a deduplicated flat host list, per-batch failure isolation, a
`-sn -PS` TCP liveness pre-pass with explicit privilege-fallback detection, per-batch progress on
the dashboard, batch-size-scaled timeout and `-T` timing, one shared CLI/dashboard call site, and
undetermined-host disclosure across all four report surfaces. Plus a debt drain: the
`--resume-scan-id` OT-only skip bug, a curated BACnet vendor catalog making a dead CVE entry
reachable, a port-aware CORS default, and full audit-ledger reconciliation.

### What Worked

- **Bundling the gate relaxation with the chunking core.** Research explicitly flagged the Phase
  141 bug shape (feature built, fully tested, never reachable behind an outer gate). Phase 144
  relaxed `_MAX_HOSTS_PER_CIDR` and the `jobs.py` 422 stopgap in the *same* phase as the chunking
  that replaces them. Every unit test would have passed either way; only the bundling made the
  feature real.
- **Human-verify gates earned their cost twice.** Phase 145's D-06 non-root gate found the liveness
  pre-pass filtering *zero* hosts on every real subnet sweep. Phase 146's UAT found a stale
  post-completion "Discovery" stage label. Both had passed automated verification.
- **Code review caught what CI structurally could not.** CR-01's undetermined-host miscount passed
  the phase's own regression test because that test asserted the wrong exclusion case.
- **Root-causing a live failure instead of tuning around it.** Phase 144's live run reported 0 open
  ports; rather than adding `-T4` to make the check pass, the executor read the raw `-oX` XML,
  proved nmap never issued the probes, and scoped the fix out with a signed override.

### What Was Inefficient

- **Verification artifacts drifted from the work.** Phase 145 shipped with no VERIFICATION.md at
  all; Phase 147's VALIDATION.md was written pre-execution and never updated, leaving all four task
  rows `pending` and `nyquist_compliant: false` on a phase that was fully done. Phase 144 shipped
  with no UAT series entry despite being the anchor phase. All three were caught by the milestone
  audit — meaning the audit worked, but four phases' worth of paperwork needed retroactive repair.
- **A re-triage rested on facts that decayed within a day.** Phase 147's DRAIN-04 pass justified a
  STILL BLOCKED disposition with "origin/main has no push since 2026-06-18." By audit time
  `origin/main` equalled local HEAD with green CI. The conclusion held; the reasoning did not.
- **Five of six audit findings were process, not defects.** Only WR-02 needed code. The engineering
  held up under source-level scrutiny; the bookkeeping around it did not.

### Patterns Established

- **Dedicated error categories over generic ones at report boundaries.** Any count presented to a
  client as a physical-world quantity ("hosts unreachable") must filter on a category that only
  that condition can produce.
- **Fail open when an external tool's accounting doesn't reconcile.** Trust nmap's `<runstats>`
  only when `exit=success` AND `total == len(targets)`; otherwise sweep everyone.
- **Fourth instance of the curated-catalog + staleness-gate triad** (`compliance/__init__.py`,
  `qramm/model_meta.py`, `hw_cve.py`, now `bacnet_vendors.py`) — this is now a house pattern.

### Key Lessons

1. **A disposition can be correct while its evidence is stale** — and reviewers check verdicts, not
   reasoning, so decayed rationale survives indefinitely. Re-triage should re-derive, not re-read.
2. **A phase is not complete when its plans are complete** — VERIFICATION.md, VALIDATION.md
   post-execution status, and the UAT series entry are part of the deliverable. Three of four
   phases in this milestone shipped missing at least one.
3. **Green tests over a false premise are worse than no tests** — they actively suppress review
   attention. Assert the real failure shape, not a convenient adjacent one.
4. **Bundle the gate with the feature it gates.** Two milestones in a row (141, 144) turned on this.
5. **Environment-shaped failures deserve root-cause, not workaround** — a synthetic worst case
   should never drive a default that affects every production scan.

### Cost Observations

- 71 commits over 8 days (2026-08-03 → 2026-08-11), ~81 files, +9,070 / −2,556 lines
- Notable: the milestone audit and its closeout accounted for a meaningful share of total effort —
  a signal to enforce phase-completion artifacts at phase close rather than repairing them in bulk
  at milestone close

---

## Milestone: v5.13 — Continuous Hardware Lifecycle Monitoring

**Shipped:** 2026-08-15
**Phases:** 3 (154–156) | **Plans:** 17

### What Was Built

Extended v5.10's point-in-time hardware fingerprinting into ongoing lifecycle tracking. Phase 154
built the identity/data-model foundation: SSH host-key-fingerprint secondary match key with
explicit low-confidence fallback, `probe_status`-safe writes so a failed re-probe never erases
last-known-good device state, and a configurable retention purge. Phase 155 built a pure-function
drift-reconciliation engine — N-of-M-confirmed diffing across CNSA 2.0 tier, PQC/bridge-mitigation
status, EOL/EOS proximity, and CVE set, persisted as four distinct event types — plus a fourth
curated staleness-gated catalog (`hardware_eol.py`) finally populating the dormant `eol_date`
column. Phase 156 surfaced "what changed since last scan" on the dashboard and in reports as
structurally distinct advisory content, and added a hardcoded, non-configurable 168-hour cadence
floor gating recurring OT/ICS re-probing, closed by an independent `/gsd-secure-phase` review
(19/19 threats, 0 high-severity).

### What Worked

- **The drift engine consumed the identity phase's projection instead of reinventing it.** Phase
  155's `reconcile_device_history()` reads through Phase 154's `recent_successful_hardware_rows()`
  — the same `probe_status`-filtered last-known-good query every other surface uses. A drift engine
  built against a raw scan-window query instead would have silently reintroduced the exact
  flaky-probe bug Phase 154 closed. Confirmed by an independent integration-checker agent, not
  just each phase's own VERIFICATION.md.
- **The OT/ICS safety floor was designed as a single non-bypassable chokepoint from the start.**
  `enable_recurring_otics` and the 168h floor are enforced once, at scheduler dispatch time, by
  stripping config keys before they ever reach the scan process — not duplicated as a second check
  inside the scan engine. A dedicated test asserts only the scheduler module imports the cadence
  gate, so a future second enforcement site can't silently drift out of sync with the first.
  `T-156-01..18` closed with cited evidence, not blanket assertions.
- **Code review caught a real silent-data-loss bug before ship.** Phase 154's CR-01: the SNMP-only
  bulk-fingerprint path never set `probe_status`, which would have made every SNMP-only device
  permanently invisible across all four projection sites. Fixed with a regression test in the same
  phase, and the same CR-01 pattern (an alternate code path missing a terminal call) recurred and
  was independently caught again in Phase 155 (`apply_eol_date()` missing on the SNMP-only path).
- **A hardcoded, non-configurable safety floor for a fragile-device risk.** `OTICS_MIN_INTERVAL_HOURS`
  is a module constant, never read from config — so no operator misconfiguration can silently
  reintroduce unbounded recurring probing against production Modbus/BACnet devices.

### What Was Inefficient

- **The same "alternate code path skips a terminal call" bug shape shipped twice in two
  consecutive phases.** Phase 154's CR-01 (SNMP-only path missing `probe_status`) and Phase 155's
  CR-01 (SNMP-only path missing `apply_eol_date()`) are structurally the same defect — a second,
  less-obvious device-creation branch that the "single terminal convergence point" design assumed
  was the only one. Both were caught by code review, not by design, meaning the underlying
  two-commit-sites shape of `run_scan.py` is worth flagging explicitly in future plans that touch it.
- **Phase 155 closed as `human_needed`, not `passed`,** solely for a pending prose-quality read of
  new documentation and a missing Obsidian phase note — both non-functional, both since resolved,
  but the phase's own status field understated a functionally complete phase for a process gap.
- **The known `260611-g0b` quick-task false-positive resurfaced at this milestone's pre-close
  audit** exactly as it did at v5.11 close — the `audit-open` bookkeeping scanner still can't see
  it despite both PLAN and SUMMARY existing on disk and the merge commit being in history. Third
  consecutive milestone acknowledging the same row rather than fixing the scanner.

### Patterns Established

- **Drift/diff features must consume the identity layer's read-side projection, never a raw query
  against the underlying table.** Generalizes beyond hardware lifecycle: any feature computing
  "change over time" is only as correct as the current-state projection it diffs against.
- **Fourth instance of the curated-catalog + staleness-gate triad** (`compliance/__init__.py`,
  `qramm/model_meta.py`, `hw_cve.py`, now `hardware_eol.py`) — firmly a house pattern at this point.
- **Safety-relevant rate/cadence floors as hardcoded constants, not config**, when the failure mode
  of a permissive override is a real-world outage risk (fragile OT/ICS devices) rather than a
  correctness nuisance.

### Key Lessons

1. **A repeated bug shape across consecutive phases is a signal to fix the shape, not just the two
   instances.** Two SNMP-only-path omissions in two phases in a row means the next phase touching
   device-creation branches should treat "list every commit site, not just the primary one" as a
   checklist item, not something code review re-derives from scratch each time.
2. **Independent cross-phase integration verification is not redundant with phase-level
   verification.** Each phase's own VERIFICATION.md can only see its own diff; only a dedicated
   integration pass reading the actual current-state code confirmed Phase 155 reads Phase 154's
   real projection and Phase 156 reads Phase 155's real table, rather than trusting the plan's
   stated intent.
3. **A phase's status field can understate real completion.** `human_needed` from one pending
   prose-quality doc read is a different risk class than `human_needed` from an unverified
   functional claim — worth distinguishing at the audit layer, not just deferring both identically.

### Cost Observations

- 65 commits over ~1 day (2026-08-14 → 2026-08-15), 66 files, +7,386 / −184 lines — the tightest
  plan-to-commit ratio of any recent milestone, consistent with the milestone's own framing
  (a scheduling/diffing/reporting layer over data already collected, not a new scanner surface)
- Notable: zero net-new pip dependencies, zero new chaos-lab profiles — this milestone shipped
  entirely on top of infrastructure v5.7–v5.10 already built

---

## Milestone: v5.14 — Hardware Lifecycle Tail — Fleet Coverage & Forecasting

**Shipped:** 2026-08-19
**Phases:** 4 (157–160) | **Plans:** 16

### What Was Built

Closed the sensor-fleet drift gap left open by v5.13 and rounded out lifecycle monitoring. Phase
157 bounded `hardware_drift_events` growth with a table-wide calendar-cutoff retention sweep
(structurally distinct from Phase 154's scan-scoped device purge) and added a hedged,
catalog-cited 12-month EOL/tier forecast narrative to every report format. Phase 158 extracted a
new shared `persist_and_reconcile()` chokepoint and wired sensor-scanned segments into it so they
reach the console's drift history exactly like console-direct scans. Phase 159 added a lightweight
`--check-in` re-probe mode for already-known devices, badged (never filtered) on drift surfaces
and structurally excluded from scoring. Phase 160 built the milestone's most novel piece — a
vendor-scoped, cross-device event-sourced table tracking catalog-level PQC status changes, with no
existing precedent in the codebase to draw from.

### What Worked

- **A shared chokepoint extracted in Phase 158 absorbed two more phases cleanly.** Phase 159 and
  Phase 160 both hooked into `persist_and_reconcile()` without needing new call sites or signature
  changes (beyond the review-driven `owns_session` addition). The integration audit traced all 4
  eventual call sites end-to-end and found correct ordering and fault isolation at every stage —
  the chokepoint held up exactly as designed across three consecutive phases extending it.
- **Research caught two real design flaws before implementation ever touched them, not after.**
  Phase 158's research flagged that a naive synthetic endpoint would use `port=0`, corrupting the
  `(host,port)` drift-identity key; Phase 160's research found that a naive raw-history N-of-M
  query would let one repeatedly-rescanned host (especially under Phase 159's own check-in
  cadence) dominate a vendor's confirmation gate. Both were locked as explicit plan decisions with
  named regression tests, never shipped and later fixed.
- **Code review caught two BLOCKER-severity bugs that phase-level testing missed.** Phase 158: an
  unconditional `session.rollback()` in the shared helper that would have silently wiped a
  caller's already-flushed rows on the HTTPS sensor-push route. Phase 159: the React dashboard's
  TypeScript type and renderer silently omitted a field the backend already serialized — the
  live dashboard, arguably the most-used surface for this milestone's features, would have shown
  zero indication of partial-scan provenance. Both fixed within the same phase via a 3-iteration
  review→fix→re-review cycle that also added regression coverage for the fix itself, not just the
  original bug.
- **Provenance-at-insert-time beat provenance-by-join, twice.** Phase 159's own code review caught
  a current-state join that could let a later scan flip an older event's badge, fixed by capturing
  `is_partial_scan` on `HardwareDriftEvent` at insert time instead. The same shape — capture state
  when it happens, don't re-derive it later from a mutable source — is now established across two
  phases in this milestone (`detected_at`/`is_partial_scan` on drift events).

### What Was Inefficient

- **The VALIDATION.md row-status gap blocked commits on three separate phases in the same
  milestone.** The planner/`phase.complete` flow reliably flips `nyquist_compliant: true` in
  frontmatter but leaves the Per-Task Verification Map's row-level Status column at `⬜ pending`
  — and the pre-commit hook blocks on that exact literal text, independent of the frontmatter
  flag. This recurred on Phases 157, 158, and 159 before being caught and worked around
  proactively for Phase 160 (using a `🔵 planned` marker instead of `⬜ pending` in the initial
  plan, avoiding the trap rather than fixing it after the fact). Worth fixing upstream in the GSD
  planner/phase.complete tooling rather than re-discovering per phase.
- **The `260611-g0b` healthcare-vertical quick-task false positive resurfaced for a fourth
  consecutive milestone.** Same row, same root cause (a scanner bug, not real incomplete work),
  acknowledged again rather than fixed. Three milestones of "acknowledge and move on" is past the
  point where re-triaging costs more than fixing the scanner would.
- **The ROADMAP.md checkbox for a verified-passed phase requires a manual flip that isn't part of
  `phase.complete`'s automated output.** All three of 157/158/159 needed a follow-up commit to
  flip `[ ]` → `[x]` after the phase was already fully verified — a small but repeated
  bookkeeping tax that Phase 160 also needed despite the row-status lesson being learned.

### Patterns Established

- **A milestone-spanning shared chokepoint, extracted in an early phase, is the right shape when
  3+ later phases in the same milestone need to hook into the same persistence path.** Confirmed
  working across Phase 158 (create) → 159 (extend) → 160 (extend again) with zero duplicated
  purge/commit/reconcile logic anywhere in the final state.
- **Badge, never filter, is the house convention for partial/provenance-marked data on advisory
  surfaces.** Established explicitly in Phase 159 (check-in-sourced drift events) and reaffirmed
  in Phase 160's design ("real information a consultant would want to see; hiding it risks
  under-reporting").
- **Capture provenance/state at the moment of insert, not by joining against current mutable
  state at read time.** Two independent instances in this milestone (Phase 159's `is_partial_scan`
  fix, and the general drift-event `detected_at` convention it extended) — worth stating as an
  explicit principle for any future event-sourced table design in this codebase.

### Key Lessons

1. **A gate that blocks on literal text in a document, not just a structured frontmatter flag, is
   easy to satisfy accidentally and easy to trip accidentally.** Phase 160's fix — pick a status
   marker that's neither the "done" state nor the specific blocking literal — is a reasonable
   workaround, but the deeper fix belongs in the tooling that writes the frontmatter flag: it
   should write the row statuses to match, in the same pass.
2. **A recurring false-positive that's been "resolved and removed" once and reappeared anyway is
   not a documentation problem — acknowledging it a fourth time is a symptom of accepting
   growing bookkeeping debt as normal.** Worth breaking the cycle rather than extending the
   acknowledgment table again next milestone.
3. **When a phase extracts a shared chokepoint specifically anticipating future extension (Phase
   158's docstring literally named Phase 159/160 as future callers), that anticipation paid off
   exactly as planned** — both later phases wired in without needing to modify the chokepoint's
   core contract, only add narrowly-scoped optional behavior (`owns_session`, the vendor loop).
   Worth deliberately designing for named future callers when a phase's own scope already implies
   who they'll be.

### Cost Observations

- 81 commits over 3 days (2026-08-16 → 2026-08-18/19), 49 files, +5,832 / −153 lines
- Every phase in this milestone closed via at least one code-review→fix cycle; two phases
  (158, 159) needed the full 3-iteration cap before reaching a clean re-review — the highest
  review-iteration density of any milestone in this retrospective log so far
- Notable: zero net-new pip dependencies, zero new chaos-lab profiles — like v5.13, this milestone
  shipped entirely on infrastructure already in place, this time specifically the Phase 154–156
  hardware-lifecycle foundation from the immediately preceding milestone

---

## Milestone: v5.15 — Lifecycle Tail Drain

**Shipped:** 2026-08-26 (tag `v5.15.0`) | **Phases:** 3 (161–163) | **Plans:** 11

*(Section authored retroactively 2026-09-01 from the v5.15 archives — it was not written at close.
Where the record is silent, this says so rather than reconstructing.)*

### What Was Built

Closed the hardware-lifecycle backlog tail and the discovery-checkpoint gap, and cut the first
published release since 5.12.0. Phase 161 added opt-in tier-crossing / EOL notifications through the
Phase 101 fan-out and gave v5.14's consumer-less `GET /api/hardware/vendor-trends` its first homes
across dashboard, CLI, HTML, and DOCX. Phase 162 put HWLC-13's check-in re-probe on a cadence via
`quirk schedule add --check-in`. Phase 163 built per-batch discovery checkpointing — a layer the
roadmap had assumed already existed.

### What Worked

- **Wiring the hook into the chokepoint, not the call sites.** `161-PATTERNS.md` claimed two call
  sites; a grep found four. That discrepancy is precisely why the notification hook went inside
  `persist_and_reconcile()`. Checking the pattern doc instead of trusting it changed the design.

- **Goal-backward verification caught a complete-but-unreachable feature.** Plan 161-01 built the
  dispatcher and nothing called it — "the exact Phase 141 failure shape." Task completion alone
  would have passed. The gap was closed by 161-04 and locked by a test that fails against the
  161-01-only tree.

- **Guards proven by negative proof, not by a green run.** Phase 161 injected a `SCORE_WEIGHTS`
  violation and a scoring import, recorded the exact failure output of each, then reverted. Phase
  162 did the same for SCHED-02. A guard nobody has watched fail is a guard nobody has tested.

- **Fixing the blocker first, separately, before building on it.** SCHED-02 was fixed in its own
  commit (`ac219e4`) because Phase 162's acceptance criterion was otherwise unverifiable — the
  feature it was meant to schedule could not run at all.

- **Scope correction landed before the build, not after.** The DISC-08 mismatch was caught during
  `/gsd-discuss-phase 163` and the roadmap entry rewritten in place. The wasted premise cost a
  discussion, not an implementation.

- **Live-fire evidence over simulation.** Resume was proven on a real /20 — 4094 hosts, 4 batches,
  `--cache` never passed — with cached batches replaying in under two seconds against 46s/189s/44s
  live.

### What Was Inefficient

- **A requirement was written against a system that did not exist, and stayed wrong for six days.**
  DISC-08 asked to tighten a per-batch checkpoint layer. There was none. Caught at discuss time
  (2026-08-25), six days after the requirement was authored (2026-08-19).

- **An entire unplanned plan (163-04) was needed after UAT** — it did not exist when Phase 163 was
  planned. The bug it fixed had been introduced by 163-02 within the same phase.

- **The original DISC-08 acceptance criterion was structurally incapable of catching that bug.** The
  endpoint count was correct throughout; only coverage was wrong. A criterion naming the wrong
  number cannot fail on the right one.

- **Four consecutive correction commits to a UAT document that had never been dry-run** (`53e85e7`,
  `00c77c9`, `e3d4d9c`, `ba010c8`) — invalid `run_scan.py` invocations, a missing required
  `--config`, a `--db-path` silent no-op, and a /22 that is one batch and therefore cannot
  demonstrate resume. One step was outright unexecutable: it told the operator to read a
  `scan_run_id` an interrupted scan never prints.

- **A feature sat committed, complete, and unreachable for four days** (161-01 on 2026-08-20 →
  161-04 wiring on 2026-08-24).

- **Two plan acceptance criteria were unsatisfiable as written** — a `grep -c` that counts lines
  rather than occurrences, and a `pytest -x -q exits 0` criterion the repo does not meet in any
  state.

- **Phase 162 left no PLAN or SUMMARY artifacts**, having been executed inline at the user's
  direction. Deliberate and recorded, but it makes the milestone's plan accounting for 162 a
  placeholder.

- **Vault hygiene failed at close** and was repaired the next day at the v5.16 boundary review, not
  by the milestone that broke it.

### Patterns Established

- **Chokepoint hooks over per-call-site wiring** — put the trigger inside the shared helper so a
  future call site cannot silently skip it.
- **Advisory side effects must never be able to fail a scan** — wrapped in a helper that never
  raises and never mutates its input, called as a terminal step. The broad `except` deliberately
  absorbs `ImportError` so an uninstalled optional extra degrades to a logged warning.
- **One named module tuple is the whole firewall**, rather than per-surface guard tests that can be
  forgotten. Phase 161 collapsed Phase 160's separately-handled dashboard-route exclusion into it:
  "a firewall split across places is a firewall with gaps."
- **Testability is the root cause, not the symptom.** SCHED-02 survived three months because its
  argv was reachable only through `Popen`.

### Key Lessons

1. **A human-UAT gate pays for itself when the automated criteria measure the wrong number.** Phase
   163's checkpoint caught a coverage under-report that every green criterion passed over, and that
   moved a client-facing score.
2. **Verify goal-backward, not task-forward** — "the question is not 'did the plans execute' but 'is
   the stated outcome now true'." Phase 161's dispatcher was complete and unreachable.
3. **Dry-run a UAT document before an operator does.** Four correction commits for steps that could
   not be executed as written.
4. **A roadmap's description of existing code is a claim, not a fact** — verify it against the tree
   before scoping work that depends on it.

### Cost Observations

63 commits in range over 7 days across 3 phases. Task counts were recorded for only 5 of 11 plans,
and no milestone task total exists — one reason this section could not be authored from counts
alone. No code-review artifacts exist for any v5.15 phase, so review-iteration density is
**not measurable** for this milestone.

## Milestone: v5.16 — Review Drain & Gate Integrity

**Development complete:** 2026-08-28 (untagged) | **Phases:** 8 (164–171) | **Plans:** 47

*(Section authored retroactively 2026-09-01 from the v5.16 archives — it was not written at close.
Where the record disagrees with itself, this says so rather than picking a number.)*

### What Was Built

Closed every open finding from the 2026-08-24 third-party functional review. Phase 164 fixed
first-run correctness — `allow_abbrev=False` on all 10 parsers, because `--targets` was
prefix-matching `--targets-file` into an uncaught `FileNotFoundError` — and registered a `TARGET`
error domain. Phase 165 replaced axe's CSS-selector-path baseline key with a per-route/per-rule
count-budget schema carrying a ratchet. Phase 166 got E2E smoke passing (3.1s against a 180s
budget), moved `uat_runner.py` onto the hardened `xml_safe.parse_safely()` chokepoint, and closed a
suite-wide macOS `fork()`-after-`Network.framework` SIGSEGV class. Phases 167–169 normalized the UAT
corpus to one canonical result format, then drained **377 unrecorded cases to zero undispositioned
across all 666**, behind a standing CI gate. Phase 170 backfilled CHANGELOG v5.9–v5.14 and repaired
cross-phase references; Phase 171 closed the resume UX tail.

### What Worked

- **Guards were proven to discriminate, not merely to pass.** The zero-undispositioned gate was
  verified by mutating a scratch corpus and confirming it names the offending case by ID and line;
  `tests/test_uat_series_format.py` was proven to FAIL against the pre-normalization document. This
  is now the project's standing bar for a new gate.

- **Guard independence was structural, not assumed.** The three UAT guard modules each carry their
  own from-scratch parsing and import nothing from `scripts/` or from each other — so a shared
  parser bug cannot make all four agree while all four are wrong.

- **Independent recount as standing practice.** UATREC-03's totals were re-confirmed by a
  from-scratch recount sharing zero code with the tool that produced them. `170-CONTEXT.md` states
  the rule outright: "Every count this phase asserts should be measured, not inherited."

- **Honest negative results were recorded rather than padded.** Phase 169's vitest dialect found
  **zero** genuine substitutes among Phase 168's 31 series-7 dashboard GAPs — recorded as the
  correct outcome, because the checking work was the deliverable, not a target conversion count.

- **A requirement written from a backwards premise was corrected mid-flight.** GATE-02 instructed a
  migration *to* `defusedxml`; Phase 166 established that Phase 87/DEP-02 had migrated *away* from
  it and two CI gates forbid reintroducing it. The requirement was amended rather than obeyed.

- **Phase ordering was validated by outcome** — 167 (format) had to precede 168/169 (drain), because
  a normalized format is what makes drain completeness verifiable at all.

### What Was Inefficient

- **A CRITICAL security defect shipped in Phase 168's own tooling and survived a phase.**
  `scripts/uat_disposition_apply.py` was authored in 168-01; `168-REVIEW.md` explicitly declined to
  line-review it because it "carries no diff in this range." Phase 169's deep review caught CR-01 —
  a JSON-escaped newline in an `evidence` field that splices a fabricated fully-PASS case past all
  three guards at once. One phase of latency on a critical finding, caused by a review scoping rule
  that skipped a file it had already seen.

- **Three successive hand-enumerated slug lists each silently omitted work (Phase 170, TRACE-05).**
  170-06 shipped 68 fixes; the closeout found it had missed the entire `38-identity-api-regression-fix`
  family (28 references across 6 files, one not even in its declared `files_modified`); the verifier
  then found 6 more across 3 files and returned `gaps_found` at 4/5. Only a derivation-based sweep
  closed it — and that sweep found **174 further stale references across 90 files** that a fourth
  enumeration would likely have kept missing. **Phase 170 is the only phase in the milestone that
  required re-verification.**

- **The GATE-03 fix was re-broken by a later phase in the same milestone.**
  `test_uat_disposition_integrity.py` (168-02) used a raw spawn and reintroduced the exact macOS
  fork SIGSEGV that Phase 166 had just eliminated — invisible until 168-09's mandatory full-suite
  baseline run.

- **An executor under-ran its own validation.** 170-07's coordinator independently ran all 11
  automated `170-VALIDATION.md` rows — the executor had run 2 — and found row `170-06-01` genuinely
  FAILED.

- **Requirement bookkeeping was wrong in both directions.** `state.requirements.mark-complete` has no
  per-phase granularity and **falsely flipped UATREC-03 to Complete twice mid-milestone** (both
  caught and reverted); UATREC-01/02's traceability rows read `Pending` against checked `[x]` boxes
  until the audit fixed them.

- **A live AA-contrast failure escaped the automated a11y sweep entirely**, because
  `tests/a11y/routes.json` covers 11 routes but not `/hardware` or `/compare`. The unit-level guard
  added in response does not close the general blind spot — and that same route gap is still open
  two milestones later.

- **GATE-03 needed an unplanned mid-phase scope amendment** (166-05, user-directed) to generalize
  `run_cli()` into `run_fork_safe()` across 6 more files.

### Patterns Established

- **Enumeration loses entries; derivation does not.** Established three times over in Phase 170, then
  immediately found again in GATE-03's own 11-file allowlist. Any list a human must keep in sync with
  a system file will drift — generate it from the file instead.
- **A deferral must name a specific test, not infer coverage from a requirement-ID annotation** —
  the review's own re-verification found annotation an unreliable proxy in both directions.
- **Any test file that spawns a `pytest` subprocess must use `run_fork_safe` from the start**, now
  enforced by an AST gate requiring `close_fds=False`.

### Key Lessons

1. **The review's symptoms held up; its counts failed re-measurement every single time.** 5→3
   duplicate IDs, 4→2 missing tests, 16→230 stale references, ~325→377 unrecorded cases, 291→81→1
   a11y violations. A symptom is an observation; a count is a measurement someone may not have made.
2. **Enumeration loses entries where derivation does not** — the milestone's most-repeated failure,
   and the one it then found in its own new gate.
3. **A guard must be shown to discriminate, not merely to pass.**
4. **The real deliverable is the honest record, not the green gate.** 57 named coverage GAPs and 32
   FAILs were the outcome; a corpus reading 100% PASS would have been worth nothing.
5. **A code review that skips a file because it "carries no diff in this range" can miss a critical
   defect in tooling that range depends on.** CR-01 cost a phase of latency for exactly that reason.

### Cost Observations

**187 commits in two days across 8 phases and 47 plans** — by far the densest milestone in the
project's history, and it shows in the failure modes: a critical defect in its own tooling, a
regression of a fix made four phases earlier, and three enumeration misses in a single phase. Test
suite ended at **3,684 passed / 4 failed, zero fatal signals**.

### Two Claims This Record Does Not Support

Authoring this section surfaced two figures the archives repeat but do not substantiate. Both are
noted here so a future reader does not inherit them the way this milestone inherited the review's:

- **"230 stale cross-phase references repaired"** appears in ROADMAP.md, PROJECT.md, and HORIZON.md,
  but no file derives it. TRACE-05 records 68 broken lines across 25 files;
  `170-VERIFICATION.md:110` gives `68 + 28 + 6 + 174`. The components do not sum to 230.
- **"3 screen-reader blockers fixed"** is looser than `165-VERIFICATION.md`, which records 2 of the 3
  `button-name` violations as **confirmed phantoms** — stale baselines predating existing
  `aria-label`s. One (`ScanSelector.tsx:33`) was genuine and was fixed on structural merit rather
  than live axe evidence.

## Milestone: v5.17 — Defect Drain

**Development complete:** 2026-09-01 (untagged) | **Phases:** 5 (172–176) | **Plans:** 28 + 2 addenda

### What Was Built

A drain of the defects v5.16's UAT corpus drain had surfaced, plus a proper re-run of the 13 cases
that had failed only because the chaos lab was down. Phase 172 moved `--fuzz` safety to
argparse-time refusal (non-TTY stdin, budget over 500) and replaced a truncation-only
`_redact_preview` with real URL-component redaction. Phase 173 added a `_PHASE_SKIPPED` sentinel so
`timings_sec` carries no key for phases that never ran, and gave broker/smime/adcs their
missing-extra advisory wiring. Phase 174 fixed per-session calibration scoring on `GET /api/scans`,
guarded the empty-DB contract, and locked the 14-item sidebar order bidirectionally to its docs.
Phase 175 corrected twelve UAT case-text defects with **zero product code changed**. Phase 176
brought the lab up (33 containers, 18 ports verified) and re-executed all 13 cases.

### What Worked

- **Re-measuring the inherited scope before opening.** v5.16 handed over "32 product FAILs" — a
  ledger tally, not a defect count. Re-derivation from the ledger found 18 genuine defects, 13
  lab-down artifacts, and 1 spurious. Scoping five phases against the unchecked number would have
  committed the milestone to work that did not exist.

- **Reverting a shipped fix the same day rather than defending it.** `SCOPE-01`'s literal
  implementation was built, shipped, and live-verified — then shown to regress every real CLI
  config (`ports_tls` is a required YAML key, so its "user narrowed the scan" precondition was
  unconditionally true). It was reverted the same day and the requirement closed as
  satisfied-by-override, with the real operator-facing gap closed in the docs instead.

- **Treating the phase's own success criteria as falsifiable.** Phase 176's SC3 asserted "no such
  literal exists in `uat_runner.py`". A `git show` proved it did:
  `'4.2.0' in ver or 'quirk' in ver.lower()`, both disjuncts unsatisfiable against
  `QU.I.R.K. v5.15.0` because the dots defeat the substring check. The phase corrected the premise
  with evidence instead of inheriting it, and the independent verifier reproduced the correction
  rather than accepting the summary.

- **Re-running an investigation that already had an answer.** Plan 176-07 attributed two GAPs to a
  missing `ssh-audit` binary and stopped. Installing it exposed `TRIAGE-176-03`:
  `quirk/scanner/ssh_scanner.py` passed two positionals to a tool taking one `host:port`, so every
  SSH scan since that integration shipped had silently degraded to a banner grab with
  `ssh_audit_json` NULL. **The milestone's most valuable finding came from doubting its own
  closed conclusion.**

- **Verifying case defects by live execution before editing case text.** Phase 175 re-confirmed all
  twelve pre-labelled case defects against a current checkout before touching a character, and
  proved its new detector falsifiable by running it against a neutered module and watching it flip
  RED. Correcting a UAT corpus is exactly where fabrication is cheapest and least visible.

### What Was Inefficient

- **A phantom command was followed for ten phases.** `.planning/STATE.md` had been instructing
  `/gsd-verify-phase NN` since Phase 150. No such GSD skill exists — `NN-VERIFICATION.md` is
  produced by the `gsd-verifier` subagent that `/gsd-execute-phase` spawns at its
  `verify_phase_goal` step. Phase 176 consequently closed with no verification artifact, which then
  blocked the milestone audit with two gaps that were both just the missing file. Cost: one blocked
  audit plus a full close-time backfill. Corrected across 14 references at this close.

- **Two phases (176-07, 176-08) were spent on what one should have been**, because Docker Desktop's
  daemon was unresponsive when 176-07 tried the re-run. That was environmental, not planning —
  but it did mean the ROADMAP carried a superseded tally (`9/13 PASS, 2 BACKLOG, 2 GAP`) and no
  176-08 bullet at all until the milestone audit's DRIFT-01 caught it.

- **`gsd-sdk query milestone.complete`'s auto-extracted accomplishments were unusable** — 29
  entries including truncated fragments, a bare `"Waived:"`, and a stale
  `"LABRUN-01 verdict: PARTIALLY MET"` that 176-08 had already superseded. The MILESTONES.md entry
  had to be written by hand. This is a known, recurring cost of this command.

### Patterns Established

- **A misleadingly-named helper is a defect vector, not a style issue.** `_redact_preview` only
  truncated; its byte-identical non-URL twin shared the name. That pairing is what let the original
  disclosure bug survive review. The fix renamed the twin to `_truncate_preview` with zero body
  change.

- **Requirement text is falsifiable too.** `SCOPE-01` is now the reference case for closing a
  requirement as satisfied-by-override, with an explicit `RECORD-01`-style warning against a future
  cleanup pass "fixing" the unchecked box.

- **Backfilling verification is legitimate; skipping it is not.** Dispatching `gsd-verifier`
  directly against an already-executed phase produced a real 15/15 pass that re-derived every claim
  independently.

### Key Lessons

1. **Never inherit a count.** Four for four now: 5→3 duplicate IDs, 16→230 stale references, 4→2
   missing tests, and 32→18 defects. Every headline number on this project has failed
   re-measurement. Re-derive before scoping.
2. **A closed root cause is a hypothesis until something independent confirms it.** 176-07's
   "missing binary" answer was correct *and* incomplete; accepting it would have shipped a live
   scanner bug indefinitely.
3. **A tool name that appears in your own planning docs is not evidence the tool exists.** Ten
   phases of STATE.md entries propagated `/gsd-verify-phase` without anyone running it.
4. **Correcting test/case documentation is the highest-fabrication-risk work there is** — it must
   be gated on live re-execution and falsifiability proofs, not on reading.

### Cost Observations

107 commits over 5 days across 5 phases — a defect-drain cadence, not a feature cadence. Phase 175
changed zero product code across 7 plans; Phase 176 needed 8 execution units for 2 requirements,
almost entirely due to environment (Docker daemon) rather than complexity. Test suite ended at
**3,802 passed / 1 failed** (the pre-existing `DEFER-172-01` node).

## Milestone: v5.21 — Dashboard Parity & Exposure Capability

**Shipped:** 2026-09-10 (development complete; no git tag by design — release hazard)
**Phases:** 5 (191–195) | **Plans:** 42 (40 executed, 2 Tier B spike-gated skipped)

### What Was Built

SPKI fingerprint persistence + GROUP BY key-reuse detection across every scan path (191);
effective-config visibility with fail-closed redaction + per-phase ran/skip observability on
dashboard and all report formats (192); all 25 connectors enable/configure/credential from the
dashboard with in-memory-only credential injection (193); advanced scan-field overlays, Executive
Verdict default-on, phantom-cert filter (194); zero-fabrication Quantum Exposure Map with
machine-enforced score firewall, Tier B reachability deferred by spike decision (195).

### What Worked

- **Spike-as-gate before rendering work (MAP-01):** resolving the reachability-source question as
  a hard go/no-go BEFORE planning Tier B avoided building a persistence surface with zero live
  data to exercise it. The DEFERRED decision was made on measured evidence (7 dev DBs inspected,
  zero populated `bridge_evidence_json` rows), not vibes.
- **One shared plumbing seam, reused three times:** the delta-only YAML-overlay path built in 193
  (connectors) carried 194's advanced fields and 192's preview with preview ≡ submit guaranteed
  by construction — the integration audit found all 6 cross-phase seams wired with zero rework.
- **Code-review → fix chains caught delivery-breaking defects pre-close:** 193's review found 3
  criticals (dead SNMP env fallback, loader-discarded broker creds, never-matching default host)
  that would have silently broken "credential parity" while every test stayed green.
- **Operator walkthroughs earned their keep:** 195-06's human pass caught the Cytoscape
  CSS-var()-in-canvas defect (edges rendering default gray) that no automated test could see.

### What Was Inefficient

- Phase 192 closed with 2 human browser checks deferred rather than scheduled — they're now
  milestone tech debt instead of a 10-minute walkthrough during the phase.
- The ROADMAP Progress table and one plan checkbox (194-08) were stale at close and needed
  hand-correction during archival — the VALIDATION-row/checkbox staleness class again.

### Patterns Established

- Hand-written milestone close under pre-image + signature-diff is now the settled protocol
  (second consecutive close; scripted signature check on STATE.md, byte-identical Backlog diff
  on ROADMAP rewrite).
- Two-component milestone git tags are permanently retired (release.yml fires on `v[0-9]*`).
- Zero-fabrication evidence gating (every map edge carries queryable evidence; honest empty
  states over inferred chains) extends the honest-absence line from v5.20's scoring work.

### Key Lessons

- A deliberate deferral recorded as a decision (Tier B → 999.107) costs nothing at audit time;
  an undocumented one would have read as a gap. Record the no-go, not just the go.
- Cross-phase seams stayed cheap because later phases reused earlier phases' exact code paths
  (import, not copy; same builder function, not a parallel one) — the integration audit could
  verify wiring by reading import statements.

## Milestone: v5.24 — UAT Coverage Drain

**Shipped:** 2026-09-27 (development complete; untagged by design)
**Phases:** 8 (203–209, incl. the mid-milestone insert 207.1) | **Plans:** 53
**Audit:** `tech_debt` — 17/18 requirements + 1 PARTIAL, integration 4/4 WIRED, Nyquist 8/8
**Scale:** 358 commits, 197 files, +35,835 / −1,565, 15 days

> **Gap note:** v5.22 and v5.23 have no retrospective section in this file. Not backfilled here —
> flagged so the omission is visible rather than compounding silently. This file's last entry before
> v5.24 is v5.21.

### What Was Built

A gap worklist that derives itself instead of being hand-maintained; guards proven non-vacuous rather
than assumed; a real Playwright browser tier where jsdom structurally cannot reach, in a deliberately
non-gating CI job; vendor catalogs re-verified by hand against primary sources; and the
consulting-grade report artifacts finally made reachable from the dashboard through an auth-gated route
whose containment guard never joins client input into a path at all.

### What Worked

- **Red-proving every conversion.** Each browser case shipped with a paired control that omits the
  triggering interaction and asserts nothing moved. This turned "the test passes" into "the test can
  fail", which is the only version of the claim worth having. It caught a genuine tautology in
  `UAT-7-29` criterion 5, where `post != pre` was *entailed* by two other criteria and could never fail
  independently.
- **Recording shortfalls instead of shrinking denominators.** COV-04 closed at 27 of 28 with SC#1
  marked NOT MET AS WRITTEN, rather than redefining the target as 25 and reporting 25/25. Phase 208 did
  the same for COV-07's PDF leg — costed and handed onward rather than faked. Phase 206 kept `UAT-7-12`
  in the denominator knowing it would never pass.
- **Routing an unmechanizable claim to a human instead of dropping or faking it.** `UAT-7-23`
  criterion 6 had no mechanical referent. D-11 sent it to HUMAN-UAT; the operator ran it and it passed.
  Dropping it would have left a silent hole; mechanizing it into a proxy assertion would have
  manufactured the verdict.
- **Run-time source scans replacing hand-derived lists.** Where a defect class had to be enumerated,
  the guard regenerated its own occurrence set from installed source at test time. Every time a
  hand-derived list was trusted instead, it was short.

### What Was Inefficient

- **Counts were wrong in both directions, repeatedly, and always cost a detour.** `completed_plans` was
  stale at 44 (real: 51). A predicted 6 defect sites turned out to be 29 needing 21 patches. A citation
  guard reported 74 of 140 when it should have checked all. The close gate reported 5 todos against 33.
  Phases 206 and 207 were reported as having open human items when all six were discharged.
- **Stale records that read as authoritative.** CLAUDE.md's "CI never installs Node" claim outlived its
  own closure by two milestones — and was *already flagged* by Phase 207's context scout, then
  outlived the flag too. v5.23 was archived without a MILESTONES.md entry, so the historical record
  skipped a version for two weeks.
- **`Self-Check: PASSED` was wrong twice in one phase**, both times caught by an orchestrator reading
  the produced artifacts rather than the summary describing them.

### Patterns Established

- **A count is a hypothesis until re-derived with a different instrument.** Disagreement between two
  measurements *is* the finding, not an inconvenience.
- **A gate can err in both directions, so it is authority in neither.** One `audit-open` run
  simultaneously invented two blockers from stale frontmatter and hid 28 todos behind a display slice.
- **"Pushed" and "merged" are different questions needing different commands.** Neither is answered by
  the presence of an upstream: `rev-list --left-right --count @{u}...HEAD` and
  `rev-list --count origin/main..HEAD`.
- **Annotate stale records forward; do not delete them.** The record of what was *believed* is itself
  load-bearing evidence.
- **A tautological criterion is worse than a missing one.** A missing criterion fails a count; a
  tautological one passes the count, the test, and every gate while adding zero falsifiability.

### Key Lessons

1. **The middle audit status exists for a reason.** `tech_debt` was the honest verdict: `passed` would
   have hidden two shipped product defects, and `gaps_found` would have manufactured a phase to build a
   feature nobody asked for, to satisfy a checkbox, to close a milestone.
2. **Merge before closing a milestone.** `main` carried 6 of 8 phases at close time. The archive would
   have described a state that existed nowhere on the default branch.
3. **Measurement artifacts masquerade as defects.** Three "findings" this milestone were a legend line
   counted as data, unmaintained frontmatter, and a regex that saw 7 of 9 catalogs. A fourth nearly
   became a false BLOCKER when `timeout` — which does not exist on macOS — silently produced an empty
   file that diffed as 71 missing lines.
4. **Coverage and enforcement are different properties.** The browser tier is real coverage that
   *cannot fail a PR*, and 18 of 24 qualified PASSes have no gate policing their qualification text.
   Both are honestly disclosed, and both would read as enforced to someone skimming the PASS lines.

### Cost Observations

- Sessions: the close spanned one long session that resumed a paused phase, took an operator verdict,
  merged, audited, and archived.
- Subagents: 3 (one re-verifier, one integration checker, one earlier phase verifier). Each corrected at
  least one orchestrator claim — the strongest argument for spawning them rather than self-reviewing.
- Notable: the integration checker independently reproduced the same `timeout`-on-macOS failure the
  orchestrator hit, which suggests the trap is environmental and worth a standing note rather than a
  per-session rediscovery.

## Milestone: v5.27 — Launch Readiness

**Shipped:** 2026-10-15 — tag `v5.27.0`, on PyPI and GitHub Releases
**Phases:** 7 (222–226, with 222.1 and 225.1 inserted) | **Plans:** 75
**Audit:** `tech_debt` — 20/20 requirements (DOC-04 as scoped), integration 13/15, flows 3/3, Nyquist 7/7
**Scale:** 185 commits, 449 files, +36,246 / −5,686, 14 days

> **Gap note:** v5.25 and v5.26 have no retrospective section in this file. They are not backfilled
> here; their records live in MILESTONES.md and the archived audits.

### What Was Built
- The brand on every served surface (README, report colophon, sidebar, favicon), regenerated from
  source and byte-gated, with brand guidelines v2 and an Ink-violet UI accent.
- An 8,927-row doc-claim ledger, each row verified by an independent method and gated in CI. The
  master guide was regenerated, the vault sync is scripted, and the README hero was retaken.
- Pre-release security hardening (225.1): six findings fixed and published as advisories.
- `v5.27.0` released, with a release body composed from the CHANGELOG and a PyPI install verified in
  a clean venv.

### What Worked
- **Sketching before deciding.** Palette C, picked from a description, would have reopened the
  contrast ratchets. Viewing the sketches flipped the call to B the same day.
- **Measuring the residual instead of claiming zero.** DOC-04 reports 4.0% (8/201, with a Wilson
  interval) rather than "every claim verified", and the remainder has an owner.
- **Inserting 225.1 before the tag** instead of shipping known findings and patching afterwards.

### What Was Inefficient
- **The claim review produced more work than it closed.** Pending todos rose from 44 to 169. 117 of
  the 118 `doc224` todos have no owner field, so the gate built at the v5.26 close cannot see them.
- **Embargo leaks through joins and plan text** forced a history rewrite of two public branches
  (Phase 226). Greps run per diff missed them, and a whole-tree grep with a control caught them.
- **Ledger code cites drifted** as soon as 225.1 edited 62 files. The ledger gate checks doc anchors,
  not code cites.

### Patterns Established
- A claim ledger with a method column: every public claim carries how it was checked.
- `scripts/sync_vault_guides.py --check` as the vault-sync instrument, in place of hand copying.
- README images pinned to the release tag, with gates that derive the tag from `pyproject.toml`.

### Key Lessons
- Counts drift even inside the close itself. Three were wrong here (open debug sessions, STATE's
  `total_plans` 58 vs 75, and a drafted debt count of 12 vs 15). All three were caught by recounting
  from disk, none by reading.
- A review that surfaces defects needs an owner for its output, or it moves debt from invisible to
  unowned, which is barely better.

### Cost Observations
- Not measured for this milestone (no per-model session data was recorded).

## Milestone: v5.28 — Score & Finding Truth

**Shipped:** 2026-10-30. Tag `v5.28.0`, on PyPI and GitHub Releases. Launch gate GO. Closed
2026-11-03.
**Phases:** 9 (227–235) | **Plans:** 88
**Audit:** `tech_debt`. 29/29 requirements, integration 24/28, flows 9/12, Nyquist 9/9.
**Scale:** 355 commits, 391 files, +32,533 / −2,649, 19 days

### What Was Built
- **Scoring 4.0.** The score no longer rises when a scan observes more healthy endpoints. The model
  was chosen by a third independent instrument, not by the candidate list it started from.
- **Dashboard/report parity** on near-expiry certificates, TLS-only certificate checks, ceilings in
  every derived score, and closed mail ports.
- **Correct closure, drift and merge state.**
- **Five detection paths that now fire in real scans:** code-signing EKU, Kerberos etype, JWKS
  credentials, `--auth-basic` and `alg: none`.
- **QRAMM surfaces that say what was assessed.**
- **Four post-launch visible fixes.**
- **A todo → owner gate for `doc224` todos.**
- **`v5.28.0`,** with a clean-install smoke from PyPI on every leg and an operator GO for the public
  announcement.

### What Worked
- **Measure before choosing a fix.** Phase 233 was measure-only, and its verdict ruled out every
  shape that had been planned. A fix chosen beforehand would have been fitted to a falsified
  hypothesis.
- **Ordering score-moving work before the re-measurement and the tag.** The ladder re-measured in
  Phase 234 is the model that shipped.
- **Disclosing known defects in the CHANGELOG and README.** The launch went ahead without
  overclaiming. The D-30 attributed-gap rule made "GO with known divergences" a decision on the
  record, not a hidden one.

### What Was Inefficient
- **CR-01 and CR-02 were found by the post-GO review, after the tag.** Both are install-time or
  doctor-time truth defects, and the pre-tag smoke did not exercise either. CR-01 needs Python 3.15
  with an unpinned install. CR-02 needs semgrep absent while `source_targets` is set. Both now
  need 5.28.1.
- **The SC4 override exists because PyPI descriptions are immutable.** A claim corrected in the
  README after publish cannot be corrected on PyPI until the next release.
- **The Kerberos path took review rounds R8–R22** in Phase 230 before it reached 0 blockers.
- **"PR checks passed" hid an unobserved required workflow on a `.planning`-only PR.** Dashboard
  Quality is path-filtered. `branch_ci_state.py` caught it; the PR page did not.

### Patterns Established
- A measurement-only phase ahead of any scoring change, with its verdict recorded as a decision
  file (`.planning/decisions/233-*.md`, `234-*.md`).
- `target_release` as a separate todo key, so the owner gate stays strict while the release scope
  remains machine-findable.
- Known-defect sections in the CHANGELOG, pinned by a test (`tests/test_changelog_5280_section.py`).

### Key Lessons
- Counts drift inside the close again. The handoff carried 2 open debug sessions, and both read
  `resolved`. A drafted debt count of "about 20 in 8 groups" was really 22 in 9. `audit-open` said
  5 todos, and there are 195. All three were caught by recounting from disk.
- An ownership gate scoped to one filename pattern (`*doc224*`) leaves the rest of the pool
  unpoliced. 45 of 195 pending todos have no owner.
- Substring anchors in planning files are unsafe. `status: executing` and `## Deferred Items` each
  appear more than once in STATE.md. Anchored, single-occurrence-asserted edits caught both before
  they could write the wrong place. That is the same defect class as the GSD verb bugs.

### Cost Observations
- Not measured for this milestone (no per-model session data was recorded).

## Milestone: v5.28.1 + v5.28.2 — Install & Source-Scan Truth / Connector Coverage Truth (patch releases)

**Shipped:** 5.28.1 on 2026-11-05 (tag `v5.28.1`, announcement NO-GO); 5.28.2 on 2026-11-08 (tag
`v5.28.2`, announcement GO). Both closed 2026-11-09, together, because they shared one
`REQUIREMENTS.md`.
**Phases:** 4 (235.1–235.4) | **Plans:** 45 (15 + 30; 235.2 was a hand-run runbook)
**Audit:** v5.28.2 `tech_debt`, 10/10 requirements, integration 15/17, flows 2/4. v5.28.1: none.
**Scale:** 174 commits, 2026-11-03 → 2026-11-09 (65 for 5.28.1, 109 for 5.28.2)

### What Was Built
- **5.28.1:** Python 3.15 installs fail loudly instead of backtracking; a missing semgrep/syft reads
  as not assessed; `doctor` tells the truth; release-evidence scripts cannot pass falsely.
- **5.28.2:** a connector reads `ran` only if a target answered, otherwise `skipped` with a named
  reason that counts as a scan error and shows on every surface; a source-enumerated backstop.

### What Worked
- **The go/no-go held.** The operator said NO-GO on 5.28.1 after a live chaos-lab GUI walkthrough
  showed connectors reading `ran` with nothing scanned. Unit tests had been green the whole time.
- **Walking through the exact candidate before the tag.** 5.28.2's wheel on PyPI matched the
  walked-through wheel member for member.
- **The operator added a disclosure at the GO** (SAML non-metadata answers), which the plans had not
  covered because the lab only had well-formed SAML targets.

### What Was Inefficient
- **Requirements guessed the yank set wrong.** They ruled out yanking 5.25.0/5.27.0; on real 3.15,
  pip picked 5.27.0 anyway, and both had to be yanked during the release.
- **A fix created a regression that no walkthrough could see (F1).** Forwarding in-band connector
  rows broke the Executive Skipped badge only when a row has no category, a path neither
  walkthrough pass produced. The milestone audit's integration check found it.
- **A ledger migration missed one gate.** PR #74 repointed the Python gates at `LEDGER.md` but not
  a dashboard vitest gate, so Dashboard Quality was red on `main` for four merges. Required checks
  on the PR page did not show it; `branch_ci_state.py` against `main` did.
- **Two sessions shared one checkout,** and an executor commit landed on the wrong branch. Release
  and close work moved to separate worktrees.

### Patterns Established
- Patch releases as inserted decimal phases (235.1–235.4), keeping Phase 236 as the next candidate.
- A run-time, source-enumerated backstop for every connector, instead of a hand list.
- A worktree for any close or release when another session may be active, with the gitignored
  `.planning/phases` and each missing `.planning/milestones` entry symlinked in.

### Key Lessons
- A walkthrough proves the paths it exercises. Record which error shapes it produced, so an
  audit knows what it did not cover.
- Two patch milestones opened back to back need their own close, or a joint one. v5.28.1 was
  never closed and was archived three days later with v5.28.2.
- Counts drifted again: `audit-open` said 5 todos (208 real), and the staleness list in STATE.md
  named two upcoming trips when there were four.

### Cost Observations
- Not measured for these milestones (no per-model session data was recorded).

## Milestone: v5.29 — Surface Agreement

**Shipped:** 5.29.0 on 2026-11-19, the 5.29.1 hotfix on 2026-11-20, 5.29.2 on 2026-11-29 and 5.29.3 on
2026-11-30 (tags `v5.29.0`–`v5.29.3`). Closed 2026-11-30.
**Phases:** 5 (236–240) | **Plans:** 59 (239 alone took 18, across four gap-closure rounds)
**Audit:** `gaps_found` on B1 at `0343f57b`, then `tech_debt` after 5.29.3: 25/25 requirements,
integration 16/18, flows 5/7, Nyquist 5/5.
**Scale:** 324 commits (297 non-merge), 2026-11-09 → 2026-11-30, PRs #82–#98 (range includes the
between-milestone PRs #77–#81).

### What Was Built
- Dashboard and report agree on severities and the headline score, and a new divergence fails CI (236).
- History, Trends, Compare, the Executive Skipped badge, Export PDF and notify count every finding, skip and
  outage (237).
- Weak JWKS keys, SHA-1 leaf certificates, TLS 1.3 mTLS and non-metadata SAML answers produce the right finding
  or skip (238).
- The trust gate checks exactly the targets each connector scans (239).
- Confidence reflects a high probe error rate, and every date-gated catalog was re-verified against its source
  before release (240).

### What Worked
- **The milestone audit earned its run.** 384 targeted tests were green and every phase verified `passed`,
  yet the integration check found B1: a second code path of the same credential-exposure class as a published
  advisory whose text said "fully patched". It was fixed, published and the advisory corrected within a day.
- **Re-verifying instead of overriding.** REL-15 first failed because two catalogs had never been re-read. The
  operator chose browser reads of the bot-blocked vendor sources over an override, and the SNMP catalog's Cisco
  rating changed as a result.
- **Fail-before / pass-after regression tests on every security fix,** including the trust-gate case, which
  showed the gate had been passing a ref it should have checked.

### What Was Inefficient
- **239 took four gap-closure rounds.** Each re-verification found another field whose gate parse and scanner
  parse disagreed (kubeconfig servers, container registries, then syft's own reference model). The agreement
  test only covered the fields someone had thought to add, until it was driven from the scanner's real argv.
- **An unbounded dependency broke published releases silently.** sslyze 7.0.0 shipped after 5.29.1 and removed
  a scan command, so every fresh install fell back to the built-in TLS check with no warning. CI kept passing on
  cached resolutions; only a fresh install showed it.
- **The same user-part parsing bug lived in three places.** 5.29.2 fixed one (image-ref digest detection); the
  audit found the outcome label and the trust gate still split on the first `/`. A fix to a parsing rule did
  not trigger a search for other parsers of the same shape.
- **The chaos-lab idempotency flake cost two CI reruns on PR #97**, both on an Ubuntu apt-mirror outage inside
  the lab image builds (PR #95 had hit a registry throttle); its classifier recognises neither. *(Corrected
  2026-11-30 at the v5.30 boundary: the first diagnosis read the Docker Hub pull-token step as the failure,
  but that step had succeeded.)*
- **The close gate blocked on a missing `## Series 240` heading** in UAT-SERIES.md, because 240's UAT work had
  only edited older cases.

### Patterns Established
- After fixing a parser, grep for every other parser of the same input shape, and decide each by what reads
  the value downstream (a container image ref vs a URL field), not by "share one parser everywhere".
- Version every release-blocking dependency with an upper bound when its API is used by name, and test a
  fresh-resolution install, not only the cached CI environment.
- Patch releases on the milestone branch after the last phase (5.29.1–5.29.3), without inserting phases, when
  the fix is small and the audit or a post-release check names it.

### Key Lessons
- Phase verification proves each phase's criteria; it does not prove that two phases (or a phase and a later
  patch) agree on a shared rule. The milestone audit is where that shows up.
- A published advisory's "fully patched" is a claim about every code path in the class, not the one that was
  fixed. Re-check it when a sibling path turns up.
- Counts drifted again: `audit-open` said 5 todos (202 real).

### Cost Observations
- Not measured for this milestone (no per-model session data was recorded).

## Milestone: v5.30 — Operator Path Truth

**Shipped:** 5.30.0 on 2026-12-03 (tag `v5.30.0`). Phase 247 merged to `main` the same day, unreleased.
Closed 2026-12-03.
**Phases:** 7 (241–247) | **Plans:** 69
**Audit:** `tech_debt` at `fcce454f` with W1–W5, then `tech_debt` again after Phase 247 closed them: 34/34
requirements, integration 25/26, flows 4/4, Nyquist 7/7.
**Scale:** 245 commits (229 non-merge), 2026-11-30 → 2026-12-03, PRs #100–#114.

### What Was Built
- Connectors that scan what they are pointed at and record honest outcomes (241).
- Source scanning on a bundled ruleset with true hints and advisories (242), and operator hints that all name
  something real (243).
- Install, upgrade and release paths that do what the docs say (244).
- The v5.29 carry-forward closed (245), and 5.30.0 shipped with no tracked lab key, 0 Dependabot alerts and sslyze
  6/7 support (246).
- One DB resolver for every CLI command and one count per scan failure (247).

### What Worked
- **Fixing the audit's warnings as a phase instead of carrying them.** W1 was a read-only command that created a
  second DB, which then blocked `db migrate` and the dashboard. Phase 247 closed all five the same day, and the
  re-audit confirmed each on the real code path.
- **Closing a phase on the next branch (from PR #109).** 245, 246 and 247 each closed as the first commit on top of
  the merge commit, recorded against `main`'s post-merge CI, with no planning-only close PR.
- **An integration check briefed for evidence.** The re-audit's checker gave `file:line` plus an in-memory
  reproduction for N1, so confirming it took one function read.

### What Was Inefficient
- **`main`'s push CI did not start for ~30 minutes after the PR #114 merge.** The close waited on it; both
  workflows were dispatched on `main`, then the delayed push runs arrived as well. `branch_ci_state.py` reported
  "unobserved", not green, which is what kept the close honest.
- **The close gate blocked on `⬜ pending` VALIDATION rows** for 247, though every row's command passed (378
  tests). The planner sets `nyquist_compliant` but nobody flips the rows; same class as earlier milestones.
- **A fix in one phase opened a seam in another.** 247's D-21 started pushing error-only rows to the console, and
  the sensor serialiser had never carried error fields (N1). Each side was right on its own tests.

### Patterns Established
- When a milestone audit finds cross-phase warnings, prefer one cleanup phase before completion, then re-audit only
  that phase's changes against the surfaces the earlier phases shipped.
- Record a post-merge close against the latest run at the exact merge sha, whatever its event (dispatch or push).

### Key Lessons
- A rule change that widens what flows across a boundary (here: which rows a sensor pushes) needs a check of the
  serialiser on that boundary, not only of the producer and consumer.
- "Push CI runs on merge" is an expectation, not a guarantee. Check for the run at the sha before waiting on it.

### Cost Observations
- Not measured for this milestone (no per-model session data was recorded).

## Milestone: v5.31 — Settings Truth

**Shipped:** 5.30.1 on 2026-12-04 (tag `v5.30.1`) and 5.31.0 on 2026-12-06 (tag `v5.31.0`). Closed 2026-12-06.
**Phases:** 7 (248–254) | **Plans:** 83
**Audit:** `tech_debt`, no blockers: 32/32 requirements, phases 7/7, integration 20/25, flows 8/10, Nyquist 7/7.
The operator accepted W-1..W-3 as P3 debt.
**Scale:** 262 commits (254 non-merge), 2026-12-04 → 2026-12-06, PRs #116–#123.

### What Was Built
- 5.30.1 on the milestone's first day: Phase 247 released, and a model-derived sensor wire codec that closes N1
  (248).
- Every documented setting takes effect or is retired with a named warning (249), and is settable from the
  dashboard or carries a recorded YAML-only reason, held by a run-time parity gate (250).
- Per-scan report downloads, a dashboard-first bare `quirk`, a Health Check page and a CLI triage gate (251).
- SNMP opt-outs and communities honoured, truthful hardware surfaces, CNSA dates relabelled, catalog `doc_ids`
  (252, 253), and 5.31.0 with every catalog re-verified (254).

### What Worked
- **Releasing the carried work first.** Shipping 247 and N1 as 5.30.1 before any new work kept unreleased fixes
  from piling up behind a seven-phase milestone.
- **Ordering by dependency of meaning.** 249 before 250 meant 250 never built a control for a setting no scanner
  read; `scan.retry` was retired instead of being given a dashboard home.
- **Run-time gates instead of lists.** The sensor column gate, the config parity registry, the CLI triage gate
  and the CNSA source-scan gate each enumerate from source at test time, and several were mutation-proven at
  verification (252: 15/15 mutations killed).
- **The plan checker kept catching real defects before execution** (253: two CNSA gate regex bugs and a
  red-by-construction verify; 254: an hw_cve check that skipped the affected-product comparison).

### What Was Inefficient
- **Roadmap premises went stale before their phase ran.** The CLI had 18 subcommands, not 12 (251), and the
  CISA/NIST CBOM guidance was due 2027-03-19, not 2026-12-19 (254). Both were caught by live checks, but each
  needed a reworded criterion.
- **Release text outran the code.** The 5.31.0 CHANGELOG and release notes said the Server Settings layer covered
  more than it does (W-4). The repo text is fixed; the published GitHub Release body is not.
- **A new layer missed a side door.** The admin settings layer reached dashboard jobs, previews and config-less
  schedules, but not hardware lifecycle alerts from sensor ingest or air-gap import (W-1).
- **HUMAN-UAT was deferred to milestone close and then carried past it** (UAT-251-17/18, 252 Part 3).

### Patterns Established
- Ship a milestone's carried work as an early patch release before the new phases start.
- When a criterion's premise is wrong at execution time, reword the criterion with the measured value and record
  it, rather than meeting the stale number.

### Key Lessons
- A catalog that is re-verified correct can still be unreachable: `hw_cve` version ranges only ever match
  Modbus/BACnet firmware, so re-verifying entries said nothing about whether SNMP/SSH/HTTP devices could match
  them (P2, carried).
- When a new configuration layer is added, enumerate every consumer of the old source, including ingest and
  import paths, not only the request paths the phase was about.
- Check release-note scope claims against the code before the tag; a published release body cannot be fixed by a
  later commit.

### Cost Observations
- Not measured for this milestone (no per-model session data was recorded).

## Milestone: v5.32 — Report Truth

**Shipped:** 5.32.0 on 2026-12-21 (tag `v5.32.0`). Opened 2026-12-06, closed 2026-12-21.
**Phases:** 7 (255–261) | **Plans:** 101
**Audit:** `tech_debt`, no blockers: 51/51 requirements, phases 7/7 (258 `human_needed`), integration 25/27,
flows 5/5, Nyquist 7/7. The operator accepted the five integration warnings as ledger rows and moved the 258
HUMAN-UAT items to v5.33.
**Scale:** 350 commits (342 non-merge), 2026-12-06 → 2026-12-21, PRs #125–#132.

### What Was Built
- Classification and CBOM fixes that remove false output from client deliverables: DNSSEC ECDSA, P-256 SAML,
  ML-DSA certificates, the SSH advisory, legacy-TLS tiers, phantom CBOM components (255).
- One finding population with one severity on the CLI report and the dashboard, held by a divergence gate that matches on
  canonical titles (256).
- Score inputs that count what they claim (257), and one calibration per scan read by every score surface, with
  `SCORING_VERSION` 4.1 measured before the tag (258).
- Firmware CVE correlation for SNMP/SSH/HTTP-identified devices and the Hardware PQC Advisory in Export PDF (259).
- API-auth gates that walk real routes on the FastAPI CI uses, plus sensor, scheduler and redaction fixes (260),
  and 5.32.0 with the short-cadence catalogs checked against their sources (261).

### What Worked
- **Sequencing the score path.** Running 255 → 256 → 257 → 258 in order, each with its own measured movement, let
  258 close with one consolidated measurement and a single `SCORING_VERSION` decision instead of an unmeasured
  number in a tag.
- **Run-time gates over hand lists, again.** The route walker found 49 `/api/` routes where the flat walk found 0
  under the newer FastAPI, and the score-call AST gate enumerates every score entry point at test time.
- **Moving the HUMAN-UAT walkthroughs into automation where the operator asked for it** (259, 260: Playwright plus
  axe-core), which closed those phases with no visual items left open.
- **Measuring every score change on identical inputs at fixed commits** (255-09, 256-14, 257-13, 258-13), so each
  CHANGELOG number names its harness.

### What Was Inefficient
- **A gate that checked nothing for a release.** The API-auth route gates inspected 0 routes under the FastAPI CI
  resolves until 260; green meant vacuous.
- **A live walkthrough found a scoping defect after the code was done.** Reports list hardware from other scans in
  a shared DB (259 HUMAN-UAT item 3); it shipped as a documented known defect because the fix needs a schema change.
- **HUMAN-UAT stayed open past close again,** this time 258's seven items.
- **Bookkeeping drift in SUMMARY frontmatter** (CLASS-01, CBOM-05, HWCVE-01..03 missing) and an unticked
  257-HUMAN-UAT file had to be reconciled by hand at audit time.

### Patterns Established
- When phases change score inputs, run them in sequence and close with one consolidated re-measurement before any
  tag.
- Publish a GHSA for a fixed private ledger item after the release that carries the fix, and cite it in public
  files by GHSA id and ledger id only.

### Key Lessons
- A gate that can pass with zero subjects is not a gate: every enumeration gate should assert it saw at least one
  thing, on the dependency versions CI actually installs.
- A per-scan artifact built from a table with no `scan_id` will mix scans as soon as two share a DB; check that
  every row type a report reads is tied to the scan.
- A merge or projection path needs the same field list as the per-scan path; W-3's merged CBOM missed the CVE ids
  that 259 added to the per-scan CBOM.

### Cost Observations
- Not measured for this milestone (no per-model session data was recorded).

## Milestone: v5.33 — Evidence Truth

**Shipped:** 5.33.0 on 2026-12-23 (tag `v5.33.0`). Opened 2026-12-21, closed 2026-12-23.
**Phases:** 6 (262–267) | **Plans:** 52
**Audit:** `tech_debt`, no blockers: 29/29 requirements, phases 6/6 (262/264/265 `human_needed`, all items since
PASS), integration 6/6, flows 7/8, Nyquist 6/6. The operator accepted the two integration warnings as ledger work.
**Scale:** 176 commits (173 non-merge), 2026-12-21 → 2026-12-23, PRs #134–#136.

### What Was Built
- Per-scan hardware scoping that ends the cross-engagement device disclosure in shared databases, with the merged
  sensor CBOM carrying firmware CVE ids (262).
- A cited, date-gated FIPS 140-3 table behind the CBOM's FIPS status, and no false TLS components (263).
- Per-session calibration for past sensor sessions and History/Trends that survive one bad session (264).
- Mail, broker, API and Kerberos scanners that report what they observed as assessed results: no-STARTTLS HIGH,
  plaintext Redis, a credentialed and redacted fuzzer, a real Kerberos realm (265, 266).
- 5.33.0 with the Phase 258 HUMAN-UAT finally run (267).

### What Worked
- **One stacked branch, one PR, each phase verified at its own HEAD.** Five code phases reached `main` in a
  single merge (#134) with branch CI recorded per phase, and each close commit sat first on the next phase.
- **Batching HUMAN-UAT to one operator checkpoint.** The batched live run found the Kerberos rootDSE subtree-scope
  bug (UAT-266-11 FAIL) before the PR, and it was fixed and re-measured live on the branch.
- **The release-phase walkthrough closed a carried debt:** the Phase 258 items open since v5.32 all passed.
- **The integration check probed a real merged CBOM** in a scratch DB instead of trusting phase verifications,
  which is how a fixed defect still recorded as OPEN was found.

### What Was Inefficient
- **Runner flakes cost CI rounds.** The chaos-lab port-443 flake hit six times and the storyline contrast flake
  twice; each needed a re-run before a phase could close.
- **GitHub API quota exhausted** by several `gh run watch` pollers at the 3-second default; one watcher at
  `--interval 60` fixed it.
- **SUMMARY frontmatter drift again:** 32 of 53 summaries omit `requirements:`, so 16 requirements needed manual
  three-source checks at audit time.
- **Ledger drift:** a row stayed OPEN with "unchanged by decision" after a review fix changed the code.
- **A documented title nobody rendered:** FUZZ-06 was verified on its letter while three docs described a finding
  title that no evaluator produces.

### Patterns Established
- Stacked-close recipe: CI green at HEAD → VALIDATION rows run → close commit first on the next branch → todos
  moved; ledger rows flip at the milestone merge.
- Verifiers do not poll CI; the orchestrator records `branch_ci_state.py` output and passes it in.
- Gate embargo checks on the hit count (`[ "$n" = 0 ] || exit 1`), never `| head -1`.

### Key Lessons
- Verify the user-facing promise, not only the requirement's wording: if docs name a title, test that a surface
  renders it.
- When a review fix changes behaviour a ledger row describes, update the row in the same commit.
- UAT Result annotations cannot contain parentheses; quoted UI strings with "(" break the ledger-match gate.

### Cost Observations
- Not measured for this milestone (no per-model session data was recorded).

## Milestone: v5.34 — Operator Surfaces Truth

**Shipped:** 5.34.0 and 5.34.1 on 2026-12-27. Opened 2026-12-24, closed 2026-12-27.
**Phases:** 8 (268–275) | **Plans:** 48, plus 274 and 275 inline
**Audit:** `tech_debt`, no blockers: requirements 41/41, phases 7/7 (271 and 272 `human_needed`, every human item since PASS),
integration 12/14 seams with two defects (W1, W2), flows 8/9, Nyquist 7/7. The operator had both defects fixed first, in
Phase 275 (5 more requirements, verified 5/5), and shipped them as 5.34.1.

### What Was Built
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

### What Worked
- **The milestone audit's integration check exercised real data end to end** and found two false statements that seven
  phase verifications had missed.
- **Fixing before archiving.** One short phase took both defects to a published release the same day.
- **Independent review after the fix.** It found eleven points in the first version of the Compare rule, and the final
  verifier found four more by feeding the function its own inputs.

### What Was Inefficient
- **The first Compare fix was too narrow.** It took two review rounds because the rule reads generic columns that several
  scanners reuse with different meanings.
- **Passed live walks were not written back.** Two UAT records stayed SKIP GAP after the operator's walk had passed.
- **Release notes stated two things that were not true,** and the changelog gates check terms, not truth.

### Key Lessons
- Before comparing or displaying a stored column, list every scanner that writes it and what it means there.
- A test that passes alone but fails in the full suite is an ordering problem: find what changed the shared state.
- PyPI's JSON API and the index pip reads update separately. Wait on the one the next step uses.

### Cost Observations
- Not measured for this milestone.

## Milestone: v5.35 — Detection Truth

**Shipped:** 5.35.0 on 2026-12-29 and 5.35.1 on 2026-12-30. Opened 2026-12-27, closed 2026-12-30.
**Phases:** 6 (276–280.1) | **Plans:** 41, plus 280 and 280.1 inline
**Audit:** Audit `tech_debt`, no blockers: requirements 30/30, phases 6/6, integration 7/7 seams wired (one warning,
W1, ledgered), no broken flow, Nyquist 6/6.

### What Was Built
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

### What Worked
- **Verifiers probed base and HEAD with their own scripts.** That is how 276's first pass found a wrong Kerberos closure
  and 280's first pass found that the 999.134 recount had missed a member.
- **One scoring change, measured once.** Only Phase 278 moved scores, so the 4.3 movement was measured over the final
  rows and named in the release notes in both directions.
- **A security defect went from report to published fix and advisory within the milestone** (280.1), with a wire check
  against both published wheels.

### What Was Inefficient
- **Three phases needed a second verification** (276, 278, 280); each first pass found a real gap.
- **SUMMARY metadata is inconsistent.** 277 and 279 SUMMARYs have no frontmatter, so the audit's three-source check had
  to read body text.
- **The `ldaps://` defect predates this milestone by seven minor versions** and was found by a lab run, not by a test.

### Key Lessons
- Count an umbrella's members from the ledger, not from todo files: a member can have no todo, and the gates do not
  check membership.
- A connector must take its transport from the target as written, proven on the wire with a marker credential.
- Closure history should clear per matched row, not per scan.

### Cost Observations
- Not measured for this milestone.

## Cross-Milestone Trends

### Process Evolution

| Milestone | Phases | Plans | Key Change |
|-----------|--------|-------|------------|
| v3.9 Gap Closure | 11 | 40+ | First milestone to use audit-milestone + integration checker gate before close; established BACK-xx backlog and milestones/ archival patterns |
| v4.1 Foundation Polish | 5 | 10 | Correctness-only milestone — no new features; 22/22 requirements satisfied; audit-gap-closure pattern validated at small scale |
| v4.2 Identity Crypto | 8 | 14 | First major scanner expansion since v3.9; 3-phase gap closure sweep; shared session_start contract established; audit caught HIGH-severity ISSUE-3 before ship |
| v4.3 Data at Rest | 7 | 24 | Heaviest infrastructure milestone — 6 scanner surfaces; CRITICAL PATH annotation pattern established; dar_ 5th subscore prefix; GCS sentinel reuse; carry-over phase pre-planned at roadmap creation |
| v4.4 Data in Motion | 6 | 33 | First motion-coverage milestone — email + broker TLS, 6th subscore, motion CBOM; meta-extra pattern `[motion]`; 18-test Nyquist coverage module; CHANGELOG.md introduced; retrospective entry skipped at close |
| v4.5 Reliability & Gap Closure | 7 | 40 | First reliability-only milestone — no new scanner surface; structural drift fixes (runtime profile parser, _wrapped_phase, schema gate); 7/14 UAT debt automated; test count: 662→718 |
| v4.6 Enterprise Readiness | 6 | 24 | Install-day UX, 5 TLS finding types, nmap/multi-target, rich finding context, compliance mapping to PCI-DSS/HIPAA/FIPS 140-3, enterprise docs |
| v4.7 Governance & Compliance Platform | 7 | 27 | QRAMM data model + evidence bridge, assessment UI, compliance mapping view, PDF governance section, staleness CI gate, `quirk doctor` health check |
| v4.8 Pre-Primetime Hardening + Operating Model | 13 | 53 | Audit-driven Wave A (15 blockers) + Wave B operating model (scheduled scans, trends, dashboard scan launch, history/compare, resumable scans, error registry); first milestone with subagent-parallel Wave execution |
| v4.9 Audit Depth | 9 (+69.1) | 38 | Closed the 2026-05-08 audit ledger entirely (166 closed / 2 deferred / 4 wont-fix); zero-bare-open invariant locked via CI gate (retrospective section not authored at close) |
| v4.10 Launch Readiness | 8 | 31 | S/MIME + AD CS coverage, CMVP feed, HTML/PDF injection hardening, full release engineering (Trusted Publishers + Sigstore + towncrier + multi-arch GHCR + Homebrew); 52/52 reqs (retrospective section not authored at close) |
| v4.10.1 Scoring Correctness Hotfix | 1 | 3 | Smallest milestone — single physics-coupled MVP slice fixing the overall-readiness clamp bug (backend `sum/1.5` + ScoreGauge `maxValue`); render-side + evidence-tally deferred to v5.0 Phase 01 |
| v5.6 Distributed Completion + Public Launch | 6 | 20 | Repo went PUBLIC (3-pass history rewrite, branch protection w/ required check); production Windows frozen sensor shipped as GitHub Release asset; first milestone executed partly under gitignored-`.planning/` constraints (absolute-path subagents, hand-curated archives). v5.0–v5.5 rows not authored at close — see MILESTONES.md |
| v5.9 Documentation Audit & Living Docs System | 6 (incl. 138.1/138.2) | 10 | Docs-only milestone; first to embed permanent doc-hygiene governance (`CLAUDE.md` Per-Phase Checklist + Milestone-Boundary Template) rather than a one-time sweep; audit caught a real content-inversion bug (CORE-04) and a vault-staleness gap (LIVE-03), both closed by inserted gap-closure phases and independently re-verified; v5.7 row not authored at close — see MILESTONES.md |
| v5.13 Continuous Hardware Lifecycle Monitoring | 3 | 17 | Tightest plan-to-commit ratio to date (65 commits/~1 day) — a scheduling/diffing/reporting layer over existing data, zero new deps, zero new lab profiles; same "alternate code path skips a terminal call" bug shape (CR-01) caught by code review in two consecutive phases (154, 155); v5.10/v5.12 rows not authored at close — see MILESTONES.md |
| v5.14 Hardware Lifecycle Tail — Fleet Coverage & Forecasting | 4 | 16 | Milestone-spanning shared chokepoint (`persist_and_reconcile()`, Phase 158) extended cleanly by two later phases with zero duplicated logic; highest code-review-iteration density to date (2 of 4 phases hit the 3-iteration cap); 2 BLOCKER-severity bugs closed same-phase; VALIDATION.md row-status/pre-commit-hook gap recurred on 3 phases before being proactively avoided on the 4th |
| v5.15 Lifecycle Tail Drain | 3 | 11 | First published release since 5.12.0 (tag `v5.15.0`, 3-component — v5.13/v5.14 had missed `release.yml`'s `v*.*.*` glob entirely); a blocking human-UAT gate caught a coverage under-report every automated criterion passed over; DISC-08's requirement was written against a checkpoint layer that did not exist, so the phase built it rather than tightening it; Phase 162 executed inline with no PLAN/SUMMARY artifacts (section authored retroactively 2026-09-01) |
| v5.16 Review Drain & Gate Integrity | 8 | 47 | **Densest milestone to date — 187 commits in two days.** 377 unrecorded UAT cases driven to zero undispositioned across all 666 behind a standing CI gate; a CRITICAL injection (CR-01) shipped in its own tooling and survived one phase before a deep review caught it; three successive hand-enumerated slug lists each silently omitted work in a single phase; every count the source review asserted failed re-measurement (5→3, 4→2, 16→230, ~325→377, 291→81) (section authored retroactively 2026-09-01) |
| v5.17 Defect Drain | 5 | 28 (+2 addenda) | First pure defect-drain milestone; scope re-measured from the ledger before opening (32 claimed FAILs → 18 genuine defects); Phase 175 changed ZERO product code across 7 plans; the milestone's most valuable finding (`TRIAGE-176-03`, every SSH scan silently degraded to a banner grab) came from re-running an investigation that already had a closed answer |
| v5.21 Dashboard Parity & Exposure Capability | 5 | 42 (40 executed, 2 spike-gated skipped) | First capability milestone with a spike-as-hard-gate (MAP-01 go/no-go resolved BEFORE rendering plans ran); one shared delta-overlay plumbing seam reused across three phases kept all 6 integration seams rework-free; second consecutive hand-written close under pre-image + signature-diff |

### Cumulative Quality

| Milestone | Tests | Notes |
|-----------|-------|-------|
| v3.9 | 199 | 199 tests green at ship; 9 stale Nyquist VALIDATION.md files (BACK-62) |
| v4.1 | 233 | 233 tests green at ship; all 14 VALIDATION.md files updated to nyquist_compliant: true; zero known tech debt |
| v4.2 | 352 | 352 tests green at ship; 7/7 Nyquist VALIDATION.md files compliant; 2 MEDIUM gaps deferred (Phase 25 in v4.3) |
| v4.3 | 504 | 504 tests collected at ship; tech_debt audit status (16 deferred items, all live-env or minor structural); __init__.py version skew fixed at archive time |
| v4.4 | 662 | 662 tests at ship; all Nyquist VALIDATION.md compliant except Phase 36 (DEF-v4.4-01, closed in v4.5) |
| v4.5 | 718 | 718 tests at ship; all Nyquist VALIDATION.md compliant; 7 carry-over UAT gaps remain (cloud-only or browser-only) |
| v4.6 | ~800 | Compliance mapping + enterprise docs added; test count estimated |
| v4.7 | ~850 | QRAMM 35-test suite added; staleness CI gates added |
| v4.8 | ~900+ | 31 pre-existing failures unrelated to v4.8 work remain; Wave A regression suites added (auth/CSRF/rate-limit: 16 tests, score arithmetic: 45 tests, credential scrubbing: 32 tests) |
| v5.6 | ~2,400 collected | 410 targeted tests green at Phase 122 post-merge gate; 5 pre-existing full-suite failures (chaos-lab drift, codesign title-join, qramm fixtures) verified identical at pre-122 base; v5.0–v5.5 rows not authored at close |
| v5.11 | ~2,600 collected | 95 targeted tests green across the milestone surface at close; ~102 pre-existing full-suite failures (version-locked assertions, Python 3.14 dev-env drift) confirmed unrelated and unchanged — aging since Phase 97, now carried as an explicit next-milestone stabilization candidate |
| v5.13 | 115/115 targeted (not full-suite re-counted) | 115/115 targeted cross-boundary tests green at milestone-audit time (drift engine, retention purge, cadence floor, score-guard, HTML/DOCX drift rendering, frontend lifecycle-advisory-guard); full-suite baseline was 3,087 passed / 0 failed as of v5.12's Phase 150 CI gate, held green since; v5.10/v5.12 rows not authored at close |
| v5.14 | 3,452 passed (full suite) | Full-suite re-run independently at every phase close and at milestone audit; grew from 3,369 (pre-milestone baseline) to 3,452 (+83 tests) across the milestone's 4 phases and their code-review fix cycles; 3 pre-existing failures (CMVP staleness, 2 macOS-local git-hook-integration ordering issues) confirmed unrelated and unchanged at every re-run, including the final milestone-audit pass |
| v5.15 | 3,593 passed / 2 failed (full suite) | Moved 3,520 → 3,569 → 3,593 across the three phases, the final delta accounting exactly for the 4 tests added; both failures are `test_verify_phase_gates.py::test_hook_integration_*`, order-dependent (44 passed in isolation) — a macOS subprocess SIGSEGV not root-caused until v5.16 Phase 166-05 |
| v5.16 | 3,684 passed / 4 failed, zero fatal signals (full suite, `-m ""`) | `test_skip_registry::test_no_unregistered_skips` plus 3 environmental `test_extras_install_matrix` failures (stale `__editable__.quirk-4.0.0.pth` breaks pip's build-backend locally; CI installs fresh), proven pre-existing by stash-and-reproduce. Fatal signals went 14 → 0 across 6 files via GATE-03 |
| v5.17 | 3,802 passed / 1 failed (full suite) | Grew from 3,766 (Phase 175 close) to 3,802 across the milestone; the single failure is the pre-existing `DEFER-172-01` `test_skip_registry` node, confirmed unchanged at every phase close. All 5 phases carry a VERIFICATION.md |

### Top Lessons (Verified Across Milestones)

1. Schedule gap-closure phases explicitly at the end of milestones — defects found late deserve first-class planning treatment, not inline patches
2. Integration audit (`gsd:audit-milestone`) must run before `gsd:complete-milestone` — phase-level verification alone is insufficient to confirm cross-phase wiring is correct
3. Test package manifest version (importlib.metadata) separately from runtime __version__ — editable installs can make them diverge invisibly
4. Dead code deferred across two milestones becomes permanent — enforce dead code deletion in the phase that discovers it, not later
5. Every import-guarded optional dependency must exist in an installable extras group — graceful degradation is only meaningful if the non-degraded path is reachable
6. Shared session_start is an integration contract, not a fix — future scanners added to run_scan.py must accept and use it from Phase 1
7. Column-level exit criteria: a new ORM column that is always NULL is not implemented — exit criteria must include non-null verification after a real scan run
8. Version bump (__init__.py) is a required milestone task, not a milestone-close finding — add to every final phase's exit checklist
9. Drift is structural, not discipline — any list humans must keep in sync with a system file will drift; generate it from the file at runtime instead
10. UAT debt under 5 open items per milestone — beyond that, it requires a dedicated closing phase to address systematically
11. Parametrize skip-list coverage from the first day — skip logic that isn't tested is invisible tech debt
12. Doc phases need content cross-reference, not just presence checks — a section that exists but contradicts the source it describes (CORE-04's inverted tier table) is a worse outcome than a missing section, because it looks authoritative
13. New governance/process machinery is only proven once the next phase actually follows it — treat the first phases after introducing a checklist as a live test, not a formality
14. `.planning/` exclusion-policy drift (accidental tracked files) recurs across sessions — worth a structural CI/pre-commit guard rather than relying on manual catch-and-revert each time it happens
15. Phase-completion artifacts (VERIFICATION.md, post-execution VALIDATION status, UAT series entry) drift when enforced only at milestone close — v5.11 had to repair three phases retroactively; gate them at phase close instead
16. Re-triage of deferred items must re-derive the evidence, not re-read the prior verdict — a correct conclusion resting on decayed facts (v5.11 / DRAIN-04) is invisible to every subsequent review
17. A gate that blocks on literal document text (not a structured flag) will be tripped repeatedly until the tool that writes the flag also writes the text — v5.14 hit the same VALIDATION.md row-status/pre-commit-hook gap on 3 of 4 phases before the pattern was recognized and proactively avoided
18. A milestone-spanning shared chokepoint pays for itself when 3+ phases in the same milestone need the same persistence path — design it for named future callers when the current phase's own scope already implies who they'll be (v5.14 Phase 158 → 159 → 160)
19. Never inherit a headline count across a milestone boundary — re-derive it from the source data before scoping. Four for four have failed re-measurement (5→3 duplicate IDs, 16→230 stale references, 4→2 missing tests, 32→18 defects)
20. A closed root cause is a hypothesis until something independent confirms it — v5.17's most valuable finding (`TRIAGE-176-03`, every SSH scan degraded to a banner grab) came from re-running an investigation that had already concluded
21. A requirement's own text is falsifiable — when the product deliberately contradicts it, close it as satisfied-by-override with an explicit do-not-"fix" warning rather than shipping a regression to satisfy the wording (v5.17 / SCOPE-01, built → shipped → reverted same day)
22. A command name appearing in your own planning docs is not evidence it exists — `/gsd-verify-phase` propagated through STATE.md for ten phases before anyone ran it, leaving Phase 176 with no verification artifact and blocking the milestone audit
23. Correcting test-case or UAT documentation is the highest-fabrication-risk work in the project — gate it on live re-execution and falsifiability proofs, never on reading (v5.17 Phase 175: all 12 case defects re-confirmed live before a character was edited)
24. A verification step that cannot be executed when it is written is a hypothesis, and archived measurements are not evidence about the present — v5.18 Phase 177 hit this shape six separate times in one phase (see "Phase 177: six frozen-measurement defects" below), the highest single-phase density of this failure mode recorded to date

### Phase 177: six frozen-measurement defects (v5.18 Migration Execution, in progress)

Phase 177 (Release Toolchain Repair) surfaced six defects that are all one species — a frozen
measurement outliving its accuracy — recorded together here because no single one of them would
have justified a pattern entry, but six in one phase does:

1. **RELEASE-01's root cause was falsified.** The requirement as originally written blamed a
   stale `__editable__.quirk-4.0.0.pth` for breaking pip's build backend. Re-measurement (177-01)
   found `tests/test_extras_install_matrix` uses `pip install --dry-run`, which never touches the
   build backend at all — the real defect was three competing distributions all claiming the
   `quirk` import package, invisible from `origin/main` because CI's clean checkout never
   accumulated repo-root residue the way a long-lived local clone does.
2. **A Homebrew-global orphan put a broken `quirk` first on `PATH`.** `/opt/homebrew/bin/quirk`
   silently shadowed the venv-installed command, and its finder's `MAPPING` pointed at
   `/Volumes/.../QuRisk/quirk` — a renamed/relocated predecessor project whose directory no longer
   existed. The shim itself crashed with `ModuleNotFoundError` on invocation; it was a broken
   shadow, not working functionality, and had gone unnoticed because nobody runs bare `python3`
   on this project day to day.
3. **v5.16's archived roadmap cited 325 undispositioned UAT cases; the true figure was 377**,
   remeasured during v5.16 itself but never back-propagated to the milestone's own archived
   summary — the fifth occurrence of a headline count failing re-measurement across this project
   (see Top Lesson 19).
4. **`hw_cve.py`'s firmware CVE catalog flipped STALE mid-phase** at its 30-day threshold boundary
   — a catalog that was fresh at milestone open went stale before Phase 177 closed, purely from
   elapsed wall-clock time. Re-verification (177-02) also caught one CVE's published date recorded
   wrong (`CVE-2017-12240`, `2017-09-28` → `2017-09-29`).
5. **All 33 accessibility baselines were generated on macOS but are enforced on Linux CI**, and
   31 of the 33 had never actually been checked against the Linux runner before this phase's first
   real push of v5.16/v5.17/Phase-177 content — three genuine (non-regression) baseline gaps
   surfaced on the very first execution. Follow-up logged:
   `.planning/todos/pending/a11y-baseline-environment-mismatch.md`.
6. **`UAT-177-02`'s verification command was wrong at authoring time because it could not be
   executed until the release existed.** The case instructed `gh attestation verify` against
   GitHub's attestation API, but `pypa/gh-action-pypi-publish` uploads Sigstore attestations to
   PyPI's own integrity store — a plausible-but-wrong incantation reached for by a research pass
   that read `release.yml`, saw Sigstore, and had no real artifact to test the command against.
   Corrected during 177-08 phase close-out once `v5.18.0` actually shipped and the command could
   finally be tried.

**The generalizable lesson (Top Lesson 24 above): a verification step that cannot be executed when
it is written is a hypothesis, and archived measurements are not evidence about the present.**
Every one of these six was written down once, believed, and carried forward unexamined until this
phase's own work forced a live re-check. None were discovered by looking harder at the same
document — each required running the actual command, re-deriving the actual date, or executing
against a Linux runner for the first time.
