---
type: todo
created: 2026-12-02
title: Compare's CompareFinding has no instance, so several added weak keys show as identical rows
source: "Phase 245 research, Open Questions"
priority: low
area: dashboard
status: pending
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
