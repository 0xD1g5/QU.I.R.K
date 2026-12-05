---
phase: 249-dead-setting-truth
plan: 01
subsystem: scanner-timeouts
tags: [CFG-01, timeouts, dnssec, saml, kerberos]
requirements: [CFG-01]
key-files:
  modified:
    - run_scan.py
    - quirk/scanner/dnssec_scanner.py
    - quirk/scanner/saml_scanner.py
    - quirk/scanner/kerberos_scanner.py
  created:
    - tests/test_scanner_timeout_wiring.py
    - tests/test_scanner_timeout_bounds.py
metrics:
  completed: 2026-12-04
---

# Phase 249 Plan 01: Scanner timeout slots Summary

DNSSEC, SAML and Kerberos now read `scan.timeouts.*_seconds`; DNSSEC and SAML enforce one per-target deadline, and Kerberos has a recorded, tested 4x per-target multiplier.

## Commits
- 13916ed73 fix(249-01): wire dnssec/saml/kerberos timeouts to scan.timeouts.*_seconds
- a28f92bac fix(249-01): per-target deadlines for DNSSEC and SAML scans
- 4f5d5291 test(249-01): record and test the Kerberos per-target timeout multiplier

## What changed
- run_scan.py: three `getattr(cfg.connectors, "*_timeout", 10)` reads replaced with `cfg.scan.timeouts.{dnssec,saml,kerberos}_seconds` (D-01). smime/adcs/codesign untouched.
- dnssec_scanner.py: `_remaining(deadline)` helper (raises `dns.exception.Timeout`); `_scan_domain` has one deadline over DNSKEY/NSEC/DS; `_resolve_ns` builds its own internal deadline from the `timeout` it is given and stops the per-NS A loop when the budget is gone.
- saml_scanner.py: `_fetch_metadata` shares one deadline across all redirect hops (`_hop_fetch`), raising `httpx.ReadTimeout` when exhausted. `fetch_validated` per-hop SSRF validation untouched.
- kerberos_scanner.py: `KERBEROS_TARGET_TIMEOUT_MULTIPLIER = 4` (9 added lines, no deletions); transport unchanged.

## Verification (real results)
- RED, Task 1: `tests/test_scanner_timeout_wiring.py` 6 failed before the run_scan.py edit; after: 355 passed with `test_kerberos_probe_principal_config.py` (exit 0).
- RED, Task 2 (scanners reverted to HEAD): `test_dnssec_ns_fanout_stops_at_deadline` failed (elapsed 9.1 s), `test_saml_redirect_chain_bounded` failed (elapsed 2.52 s); `test_dnssec_silent_resolver_bounded` and `test_saml_silent_peer_bounded` passed pre-change as characterization tests (non-vacuous via peer-received and 0.9 lower-bound assertions). After: 4 passed.
- Existing dnssec/saml scanner files + `test_connector_target_shape.py`: 1791 passed, 5 deselected, exit 0.
- RED, Task 3: both Kerberos tests failed (missing constant); after: `test_scanner_timeout_bounds.py` + wiring + `test_kerberos_preauth_wire.py` 80 passed, exit 0, no skips.
- `python -m compileall -q quirk/scanner run_scan.py` exit 0.
- Plan sweep `pytest tests -k "dnssec or saml or kerberos"`: 1006 passed, 1 xpassed, 11974 deselected (no failures).

## Deviations from Plan
- [Rule 3 - compat] `_resolve_ns` did NOT get a `deadline=` keyword. `tests/test_connector_target_shape.py` monkeypatches it with the fixed signature `(domain, timeout, resolver=None, diag=None)`, so a new kwarg would break it. Instead `_scan_domain` passes the full timeout and `_resolve_ns` computes its own deadline internally; same bound, no signature change.
- Kerberos bound test: `_probe_kdc_udp` accepts `port=`; it is wrapped by a function that forwards all args and overrides `port` with the UdpPeer port (KDC_PORT is pointed at the TCP RawPeer).

## Residuals for 249-13 LEDGER row / 249-12 docs
- SAML slow-drip peer: httpx read timeout restarts per chunk, so a drip-feeding peer is not bounded by the deadline (quirk/scanner/saml_scanner.py `_hop_fetch`, ~:100-112).
- SAML hostname resolution: `socket.getaddrinfo` in quirk/util/url_allowlist.py:406 (validate path) is unbounded by the deadline.
- Kerberos LDAP leg bound (research assumption A3) is not exercised in CI because ldap3 is absent there; the CI test covers TCP + UDP legs only. Per-target worst case is 4 x kerberos_seconds.

## Known Stubs
None.

## Self-Check: PASSED
Files exist (both test files, SUMMARY); commits 13916ed73, a28f92bac, 4f5d5291 present in `git log`.
