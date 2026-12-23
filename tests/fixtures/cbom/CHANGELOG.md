# CBOM Golden Fixture Changelog

Per D-09 (Phase 42) — one entry per intentional snapshot change.

## 2026-04-30 — Phase 42: shape-coverage expansion

**Reason:** Added three goldens to cover the curated CBOM output shapes
per D-07 (Phase 42 — CBOM Correctness Audit):

- `expected_pki_cbom.json` — TLS-with-cert shape (mTLS step-CA, port 17443)
- `expected_vault_cbom.json` — Data-at-rest shape (VAULT protocol; Pass 2/3 skipped, Pass 1 emits algorithm components only)
- `expected_saml_cbom.json` — Identity shape (SAML IdP signing cert; no TLS protocol component)

**Files touched:** new files only — no diff in `expected_email_cbom.json` or `expected_broker_cbom.json`.

**Regen:** `REGEN_CBOM_FIXTURES=1 pytest tests/test_cbom_motion_golden.py::test_generate_fixtures -s -m ""`

## 2026-12-21 — Phase 263: FIPS status from the approved-algorithm table (CBOM-06) and no TLS components for HTTP/UNKNOWN/ERROR rows (CBOM-07)

**Reason:** CBOM-06 — each component row now records `fips_status`, the
`quirk:fips140-3-status` property (null for non-algorithm components), sourced
from the approved-algorithm table and independent of the NIST level. CBOM-07 —
`_build_pki_lab_endpoints` gained one HTTP, one UNKNOWN and one ERROR input; the
goldens prove by absence that they emit no protocol/tls component. The
normaliser deliberately records no `quirk:cmvp-*` property.

**Files touched:** `expected_email_cbom.json`, `expected_broker_cbom.json`,
`expected_pki_cbom.json`, `expected_vault_cbom.json`, `expected_saml_cbom.json`
(one added `fips_status` key per row; 41 rows in total). `cbom_vault_golden.json`
is unchanged.

**Regen:** `REGEN_CBOM_FIXTURES=1 .venv/bin/python -m pytest tests/test_cbom_motion_golden.py::test_generate_fixtures -s -m slow -p no:cacheprovider`
(run once).

**Audit totals:** 41 rows gained `fips_status`; 0 other keys changed; 0 rows
added or removed (pki stays at 8 despite 3 new inputs); every algorithm row
equals `fips_status(name)` from `quirk.compliance.fips_approved`.
