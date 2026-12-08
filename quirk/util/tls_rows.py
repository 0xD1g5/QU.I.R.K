"""Shared TLS-row predicates — Phase 228 D-05, Phase 238 D-14 / WR-07.

One implementation for the report evaluator
(``quirk.engine.findings_evaluator``), the dashboard deriver
(``quirk.dashboard.api.finding_derivation``) and closure
(``quirk.intelligence.closure``), so a row shape that gets findings is also a
row shape that can close them. No inline copies at any call site.

Public surface:
  runs_tls_certificate_checks(ep) -> bool   # Phase 228 D-05
  mtls_required_variant(ep) -> str | None   # Phase 238 D-14
  is_observed_mtls(ep) -> bool              # Phase 238 WR-07
  is_post_handshake_failure(ep) -> bool     # Phase 256 D-17
  is_pqc_probe_row(ep) -> bool              # Phase 257 D-20
  PQC_PROBE_SERVICE_DETAIL_PREFIX           # Phase 257 D-20 (SQL form)
"""
from __future__ import annotations

from typing import Any, Optional

MTLS_REQUIRED = "MTLS_REQUIRED"

# Phase 257 D-20: the service_detail sentinel the PQC probe writes on its extra
# TLS row (run_scan.py, genuine-detection path). SQL consumers build their
# ``like(PREFIX + "%")`` filter from this constant, never a literal copy.
PQC_PROBE_SERVICE_DETAIL_PREFIX = "pqc-hybrid-detected"


def runs_tls_certificate_checks(ep: Any) -> bool:
    """True when ``ep`` is a row that gets TLS/certificate checks (Phase 228 D-05).

    Exact-case ``== "TLS"`` on purpose: a case-variant protocol from a sensor
    import must not widen the checks, and the report stays byte-identical.
    Both pipelines must call this, never an inline ``== "TLS"`` copy.
    """
    return getattr(ep, "protocol", None) == "TLS"


def _scan_error_category(ep: Any) -> str:
    desc = getattr(ep, "scan_error", "") or ""
    if ":" in desc:
        return desc.split(":", 1)[0].strip()
    return desc.strip()


def is_observed_mtls(ep: Any) -> bool:
    """True for the post-handshake mTLS shape (Phase 238 D-14 / WR-07).

    The handshake completed and the server then rejected the client, so the
    row is a TLS row with ``tls_blocker_reason == "MTLS_REQUIRED"`` and no
    ``scan_error`` (``None`` or ``""``). Its observed fields are assessed and
    its findings can close. ``tls_version`` is not required: the evaluator
    assesses such a row either way, so closure must too.
    """
    return (
        runs_tls_certificate_checks(ep)
        and not getattr(ep, "scan_error", None)
        and getattr(ep, "tls_blocker_reason", None) == MTLS_REQUIRED
    )


def mtls_required_variant(ep: Any) -> Optional[str]:
    """Which stored mTLS shape ``ep`` is, or None (Phase 238 D-14).

    ``"handshake"``: the handshake failed for lack of a client certificate,
    so ``scan_error`` carries the ``MTLS_REQUIRED`` category and nothing was
    observed. ``"post_handshake"``: ``is_observed_mtls(ep)``; the observed
    fields are kept. Both pipelines call this, never an inline copy.
    """
    if not runs_tls_certificate_checks(ep):
        return None
    if _scan_error_category(ep) == MTLS_REQUIRED:
        return "handshake"
    if is_observed_mtls(ep):
        return "post_handshake"
    return None


def is_post_handshake_failure(ep: Any) -> bool:
    """True for a TLS row that failed AFTER a completed handshake (Phase 256 D-17).

    A TLS row with a truthy ``scan_error``, a truthy ``tls_version`` (set only
    inside the completed-handshake block of the scanner) and a scan-error
    category other than ``MTLS_REQUIRED``. Column-based on purpose, so stored
    scans re-derive at query time. Both finding pipelines call this, never an
    inline copy; the row keeps its observed-field findings and carries one
    MEDIUM "TLS capability enumeration incomplete" beside them.
    """
    return (
        runs_tls_certificate_checks(ep)
        and bool(getattr(ep, "scan_error", None))
        and bool(getattr(ep, "tls_version", None))
        and _scan_error_category(ep) != MTLS_REQUIRED
    )


def is_pqc_probe_row(ep: Any) -> bool:
    """True for the PQC probe's extra TLS row (Phase 257 D-20, SCORE-20).

    When the probe detects a hybrid post-quantum group it writes a second
    ``protocol="TLS"`` row at the same host:port as the real TLS row, with
    ``service_detail`` starting ``"pqc-hybrid-detected"``, no certificate
    fields and no ``scan_error``. That row is not a failed handshake, not a
    key-reuse member and not a burndown stand-in for the real row.
    Column-based on purpose, so stored scans re-derive at query time; the
    row's protocol is not changed. Every consumer calls this (or builds its
    SQL filter from ``PQC_PROBE_SERVICE_DETAIL_PREFIX``), never an inline
    copy. The old-OpenSSL advisory row carries the same sentinel but is
    ``protocol="ADVISORY"``, so it is not a probe row; evidence handles it
    under D-23.
    """
    if not runs_tls_certificate_checks(ep):
        return False
    detail = getattr(ep, "service_detail", None)
    return isinstance(detail, str) and detail.startswith(PQC_PROBE_SERVICE_DETAIL_PREFIX)
