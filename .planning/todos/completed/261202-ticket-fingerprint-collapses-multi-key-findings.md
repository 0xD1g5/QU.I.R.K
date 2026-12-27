---
type: todo
created: 2026-12-02
title: Ticket fingerprint still merges several weak JWKS keys / SAML certs on one endpoint into one ticket
source: "Phase 245 research, Open Questions"
priority: low
area: ticketing
status: completed
resolves_phase: 270
---

# Ticket fingerprint still merges several weak JWKS keys / SAML certs on one endpoint into one ticket

Kind: product-bug

## Problem

Phase 245 (COUNT-08) gives weak JWKS keys and weak SAML certificates an optional `instance`
discriminator, so Trends, Compare and notify count each key or certificate on one endpoint as
its own finding. The ticketing fingerprint does not read that field: it is
`sha256(host:port::normalized title)`, so three weak keys on one JWKS URL still open (or match)
exactly one ticket.

## Evidence

- `quirk/ticketing/base.py:111-117`: `raw = f"{host}:{port}::{title}"`, then `hashlib.sha256(raw...)`.
- `quirk/engine/findings_evaluator.py::_evaluate_jwks_key` and the SAML weak-cert branch now set
  `instance` (Phase 245 plan 245-01); the fingerprint ignores it.

## Why it was not fixed in Phase 245

Adding `instance` to the fingerprint changes the fingerprint of every already-issued JWKS / SAML
weak-cert ticket, so the next sync would open duplicates of existing tickets. That needs a
migration decision first (accept duplicates, map old fingerprints, or only append the instance
for findings that carry one and accept a one-time duplicate for those).

## Feasibility & Effort

Small code change (append `::{instance}` when present), medium decision: about 2-3h including
a test pinning old fingerprints for instance-less findings and a doc note on the one-time
duplicate for multi-key endpoints. Blocked on the migration decision, not on code.

## Resolution (Phase 270, 2026-12-24)

- [x] Fixed by 270-02 `5b0ba2cc`: `TicketingChannel.compute_ticket_fingerprint` carries `instance`, and the instance-less fallback is byte-identical (seven pinned digests); review `e7425287` makes the input unambiguous (`json.dumps([host:port, title, instance])`). One-time duplicate tickets for instance-bearing findings are the accepted cost (D-17). Evidence: `tests/test_ticketing_base.py`, `tests/test_ticketing_fingerprint_stability.py`. Closure/remediation fingerprints are Phase 272's ledger row `261224-closure-fingerprint-collapses-multi-instance-findings`. Phase 270 VERIFICATION and branch CI at the close sha (6175db83) are recorded in 270-VERIFICATION.md. Ledger rows stay OPEN with branch evidence until the v5.34 milestone PR merges to main.
