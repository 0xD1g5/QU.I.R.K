---
type: todo
created: 2026-10-23
source: Phase 230 review round R12 (CR-01), the 230-REVIEW-R12.md finding
priority: high
area: quirk/config.py (connector *_targets coercion), quirk/util/target_trust.py (_field_values), every scanner that iterates a *_targets list
status: pending
resolves_phase: 239
owner: "999.136"
security_screening: sensitive
screened: 2026-12-09
screening_reason: Trust-control defect, P1 when found; fixed and disclosed, no further priority action.
---

# A scalar `*_targets` value can reach a scanner as a str while the trust gate checks the whole string

R12 CR-01 was measured for `kerberos_targets`.
- `kerberos_targets: dc01.corp.local` (a YAML scalar) loaded as a `str`.
- `enforce_trusted_targets` wraps a scalar as `[raw]` (`quirk/util/target_trust.py:239-248`), so it checked `"dc01.corp.local"`.
- `scan_kerberos_targets` then iterated the str one character at a time. `"0"` resolves to `0.0.0.0`, so the local host was probed, and the real KDC was never scanned.

Phase 230 fixed only `kerberos_targets`: config wraps a scalar, and the scanner treats a bare str as one target.

Enumerated from source on 2026-10-23 (`dataclasses.fields(ConnectorsCfg)` plus a grep for `conn_raw["<name>"] =`). These **11** `*_targets` fields have no load-time scalar coercion:
- `jwt_targets`, `container_targets`, `source_targets`;
- `saml_targets`, `dnssec_targets`, `smime_targets`, `adcs_targets`;
- `codesign_targets`, `pg_targets`, `mysql_targets`.

Only `kerberos_targets` and `broker_targets` are coerced.

**UNVERIFIED per consumer:** whether each scanner iterates the value directly. Some may wrap it themselves. Measure each one; do not assume.

- [ ] For each of the 11 fields, load a scalar YAML value and record what reaches the scanner and what the trust gate checked.
- [ ] Coerce at load time, in one place: a loop over every `*_targets` field derived from `ConnectorsCfg`, not a hand list.
  - Wrap **every** value that is not a list, not only strings, because R13 measured two more shapes on `kerberos_targets`:
    - a number raised `TypeError` in the scan;
    - a mapping such as `{dc01.evil.example: 1}` passed `enforce_trusted_targets` (no host found in it) while its keys were probed.
  - Keep list elements as they are, because `_as_str_list` turns `None` into `"None"`.
  - Keep `""` meaning no targets.
  - Phase 230 did exactly this for `kerberos_targets` (`quirk/config.py`).
- [ ] Add a run-time test that enumerates the `*_targets` fields and asserts that a scalar loads as a one-element list for each.

## Feasibility & Effort

- **CONFIRMED** for `kerberos_targets` (R12 evidence, fixed in Phase 230). **LIKELY** for some of the 11 others.
- **LIKELY** effort **S**: one loop in `config.py` plus one parametrised test. Dashboard-built configs write lists, so GUI parity is unaffected.

## Resolution (2026-11-19)

Fixed by Phase 239 (TRUST-01): every list-typed ConnectorsCfg field (enumerated at run time) and security.trusted_targets load a scalar as one target through as_target_list, and null or an empty string as no targets; a target element with no readable host is refused, naming the field, while trusted_targets is set. Commits main 9bb6c072 (merge of PR #88; fixes 7939462e, 867447b3). Tests: tests/test_connector_target_shape.py, the unreadable-element nodes in tests/test_target_trust.py, tests/test_security_config.py::test_scalar_trusted_targets_loads_as_one_entry. Behaviour change: malformed target values are now refused while trusted_targets is set; null shows as [].
