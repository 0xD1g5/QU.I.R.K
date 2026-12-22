---
type: todo
created: 2026-10-23
source: Phase 230 DETECT-03 (plan 230-03 observation; the original jwks-auth-hook todo's second sentence)
priority: medium
area: quirk/scanner/rest_fuzzer.py
status: pending
resolves_phase: 266
owner: "999.136"
security_screening: not-sensitive
screened: 2026-12-09
screening_reason: Coverage gap (the authenticated surface goes untested) with no untrusted actor; the fix handles operator credentials and must keep them redacted and in scope.
---

# The REST fuzzer never attaches the operator's `--auth-*` credential to its probes

DETECT-03 made `--auth-*` credentials reach the JWKS target. The REST fuzzer still attaches none to its ordinary
probes. Observed in plan 230-03: `scan_rest_fuzz` accepts `cred_ctx` (`quirk/scanner/rest_fuzzer.py:444`) but uses it
only for the bearer alg-confusion branch (`:521-526`) and the `http_creds` advisory presence check (`:702`);
`as_headers` is never called from this module, and the only request carrying an `Authorization` header (`:726`) holds a
forged JWT. So an API that requires authentication is fuzzed unauthenticated: every probe sees 401, and the
authenticated surface (the part an authenticated scan exists to reach) goes untested.

- [ ] Attach `cred_ctx.as_headers()` (and the query parameter for `api_key_query`) to ordinary fuzz probes, never to the forged-JWT probe, and never log it.
- [ ] Wire-level test with a local server that returns 401 without the credential and asserts the header on every non-forged probe.
- [ ] Re-check `tests/test_credential_leakage.py` and the DEBUG-log redaction filter pattern from `jwt_scanner.py`.

## Feasibility & Effort

- **CONFIRMED** by `grep -n "as_headers\|cred_ctx" quirk/scanner/rest_fuzzer.py`: 444, 463, 521-526, 702 only.
- **LIKELY** effort **M**: the fuzzer builds requests in several places; the 230-03 `tests/jwks_wire_helpers.py` server harness can be reused.
- **UNKNOWN**: whether fuzz findings change for an authenticated target (more 2xx bodies to analyse), and the fuzz request budget (`test_fuzz_budget_docs_agree`).
- **Spike**: no. Owner 999.136 (scan engine and config plumbing) is OPEN (read 2026-10-23).

## Resolution

Fixed in Phase 266 API and Identity Detection Truth on stacked branch `v533-open` (see .planning/phases/266-api-and-identity-detection-truth/ SUMMARYs for the plan commits); phase closed beead921 at CI-green f7e8dde5 (Python CI 51128524257), verification human_needed 5/5. The LEDGER.md row stays OPEN until the v5.33 milestone PR merges to `main` (LEDGER rule 3); this todo moved at the phase close because its `resolves_phase: 266` pointer would otherwise dangle (tests/test_backlog_reconciliation_gate.py).
