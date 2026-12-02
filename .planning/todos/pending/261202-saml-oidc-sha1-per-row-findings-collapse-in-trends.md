---
type: todo
created: 2026-12-02
title: SAML OIDC RS-family and SHA-1 per-row findings collapse to one in Trends
source: "Phase 245 research, Open Questions"
priority: low
area: intelligence
status: pending
---

# SAML OIDC RS-family and SHA-1 per-row findings collapse to one in Trends

Kind: product-bug

## Problem

The SAML branch of `evaluate_identity_endpoints` emits "OIDC RS-family algorithm: <alg>" and
"SHA-1 algorithm URI detected in SAML metadata" once per endpoint row, with no dedupe and no
`instance` discriminator. Several such rows on one host:port therefore count N in History and
the report (one per derived finding) but 1 in Trends, Compare and notify, which key findings by
(host, port, canonical title, instance or "").

## Evidence

- `quirk/engine/findings_evaluator.py` SAML branch (~:1572-1605 at Phase 245 start): both
  `findings.append(...)` calls carry no `instance`.
- `quirk/intelligence/trends.py::finding_key` (4-tuple after Phase 245 COUNT-08).
- Phase 245 D-01 limits the `instance` field to JWKS keys and SAML weak certificates.

## Open question

Whether several rows with the same OIDC alg on one endpoint are really distinct findings (one
per metadata document / entity) or should be one finding everywhere (dedupe in the evaluator,
which would change History and the report instead). Decide that before coding.

## Feasibility & Effort

Small (1-2h) once the semantic question is decided: either set `instance` from the row's
entity id / service_detail, or dedupe on (host, port, alg) in the evaluator, plus a cross-surface
count test shaped like `tests/test_multi_key_finding_identity.py`.
