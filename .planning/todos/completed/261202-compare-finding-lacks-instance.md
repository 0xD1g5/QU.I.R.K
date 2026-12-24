---
type: todo
created: 2026-12-02
title: Compare's CompareFinding has no instance, so several added weak keys show as identical rows
source: "Phase 245 research, Open Questions"
priority: low
area: dashboard
status: completed
resolves_phase: 268
---

# Compare's CompareFinding has no instance, so several added weak keys show as identical rows

Kind: product-ux

## Problem

After Phase 245 (COUNT-08), `GET /api/compare` counts each weak JWKS key / weak SAML certificate
on one endpoint as its own added or removed finding. But `CompareFinding` carries only host,
protocol, severity, port, title and description, so three keys added on one JWKS URL render as
three identical rows in the Compare "Added" table, and the operator cannot tell which key each
row is.

## Evidence

- `quirk/dashboard/api/schemas.py` `class CompareFinding` (~:832): no `instance` field.
- `quirk/dashboard/api/routes/scan.py` `_to_compare` inside `compare_scans` (~:1786) builds it
  from the finding dict and drops `instance`.
- The count itself is correct after COUNT-08 (tests/test_multi_key_finding_identity.py).

## Feasibility & Effort

Small (1-2h): add `instance: Optional[str] = None` to `CompareFinding`, copy it in
`_to_compare`, add it to `src/dashboard/src/types/api.ts`, and show a short key id (kid or the
instance prefix) in the Compare table; needs a dashboard rebuild and a vitest node.

## Resolution (Phase 268, 2026-12-24)

- [x] Fixed by 268-01 (`b4db30d1`: `CompareFinding.instance` on the wire, last in `_sort_key`) and 268-06 (`c97b5e5a`/`c1be1a85`: an `Instance:` line in the Finding cell and composite row keys; `b94b4959` uses a NUL duplicate-suffix separator). Two added findings that differ only by instance now render as two distinguishable rows. Evidence: `tests/test_compare_status_268.py::test_compare_instance_on_added_findings`, `compare-finding-identity.test.tsx` ("shows two findings that differ only by instance as two distinguishable rows"), `compare-row-keys-268.test.tsx`. Phase 268 VERIFICATION passed 5/5 with branch CI green at `ce1f9331`.
- Ledger rows stay OPEN with this branch evidence until the v5.34 milestone PR merges to main.
