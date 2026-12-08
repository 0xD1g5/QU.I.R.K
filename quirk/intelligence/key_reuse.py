"""Phase 191 (SPKI-02): read-time key-reuse derivation.

Key reuse — two or more TLS endpoints presenting the same public key
(the same SPKI SHA-256 fingerprint) — is derived HERE, at read time, by a
``GROUP BY cert_spki_fingerprint HAVING COUNT(*) >= 2`` aggregate query.
There is no denormalized ``is_shared_key`` boolean column and no stored
``key_reuse_clusters`` table anywhere in this codebase (D-03, ROADMAP
success criterion 2) — the persisted fingerprint on ``CryptoEndpoint`` is
the only source of truth, and this module derives clusters from it fresh
on every call rather than caching a second copy that could drift.

Mirroring ``quirk/intelligence/burndown.py``'s conventions:

- All three top-level return keys (``clusters``, ``fingerprinted``,
  ``total``) are ALWAYS present, never sparse, even when there is zero
  reuse (D-06/D-12 honest-absence support) — a caller can distinguish
  "no shared keys were found" from "this data was never computed".
- Clusters are ordered by ``member_count`` descending, biggest
  remediation-leverage cluster first (D-04), with a stable fingerprint
  ascending tiebreaker so output is deterministic across runs.
- Endpoints with a NULL ``cert_spki_fingerprint`` are excluded from
  reuse analysis entirely (D-12) — they never appear in a cluster and
  never form a cluster of their own, no matter how many share NULL.
- This module is READ-ONLY: it never writes, never commits, and is never
  called from the scan pipeline — only from the report loader (191-04).
- This module never imports the quantum-readiness weighting module and the
  data it returns never reaches the quantum-readiness score (D-02) —
  enforced permanently by ``tests/test_key_reuse_score_guard.py``. The
  return shape deliberately carries no top-level ``severity``, ``host``,
  or ``port`` key, which is what structurally keeps it out of
  ``_build_finding()``'s findings chokepoint even via an indirect path.
"""
from __future__ import annotations

from typing import Any, Dict

from sqlalchemy import func, or_

from quirk.models import CryptoEndpoint
from quirk.util.tls_rows import PQC_PROBE_SERVICE_DETAIL_PREFIX


def _not_pqc_probe_row(query):
    """Drop the PQC probe's extra TLS row from ``query`` (Phase 257 D-20, SCORE-20).

    The SQL form of ``quirk.util.tls_rows.is_pqc_probe_row``, built from the
    same constant. NULL-safe: ``NOT LIKE`` on a NULL ``service_detail`` is
    NULL, so the ``IS NULL`` branch keeps real rows with no service detail.
    Every TLS query in ``compute_key_reuse_clusters`` applies it, for the same
    reason ``_in_scope`` exists: a partly-filtered derivation would let the
    probe row back into ``total`` (M) through one query but not another.
    """
    return query.filter(
        or_(
            CryptoEndpoint.service_detail.is_(None),
            ~CryptoEndpoint.service_detail.like(PQC_PROBE_SERVICE_DETAIL_PREFIX + "%"),
        )
    )


def compute_key_reuse_clusters(session: Any, scan_run_id: Any = None) -> dict:
    """Derive key-reuse clusters from persisted SPKI fingerprints.

    ``scan_run_id`` is OPT-IN scoping, added 2026-09-14. When ``None`` (the
    default) this aggregates across every scan in the database — D-03's
    deliberate choice, which ``quirk/reports/writer.py::_load_key_reuse``
    depends on ("key reuse [is] a global, cross-scan query rather than a
    scan-scoped one"). When a ``scan_run_id`` is supplied, every query below is
    filtered to that run.

    The exposure map opts in; the report surface does not. That asymmetry is
    deliberate, because the two answer different questions: a report asks "has
    this key ever been seen reused", the map draws "the estate as this scan
    found it". Rendering the cross-scan answer on the map drew endpoints the
    displayed scan never touched, and manufactured self-edges when one endpoint
    appeared once per run and was all-paired against itself. See
    ``tests/test_exposure_map_scan_scoping.py`` for the measured shape.

    Returns, with ALL THREE keys ALWAYS present (never sparse):
        {
            "clusters": [...],    # ordered by member_count DESC (D-04),
                                   # fingerprint ASC tiebreaker; [] when
                                   # no reuse exists
            "fingerprinted": int, # TLS endpoints with a non-NULL fingerprint
            "total": int,         # TLS endpoints in total
        }

    Each cluster element:
        {
            "fingerprint": str,        # full 64-char hex digest
            "member_count": int,       # >= 2
            "cert_subject": str | None,
            "cert_pubkey_alg": str | None,
            "cert_pubkey_size": int | None,
            "members": [{"host": str, "port": int}, ...],
        }

    Read-only: this function persists nothing and performs no writes.
    """
    # One place that decides what "in scope" means, so the four queries below
    # cannot drift apart (Phase 257 D-20: each also goes through
    # _not_pqc_probe_row for the same reason) — a partially-scoped derivation (clusters filtered but
    # members not, say) would silently reintroduce the cross-scan members this
    # parameter exists to exclude.
    def _in_scope(query):
        if scan_run_id is None:
            return query
        return query.filter(CryptoEndpoint.scan_run_id == scan_run_id)

    total = (
        _in_scope(_not_pqc_probe_row(
            session.query(func.count(CryptoEndpoint.id))
            .filter(CryptoEndpoint.protocol == "TLS")
        ))
        .scalar()
        or 0
    )
    fingerprinted = (
        _in_scope(_not_pqc_probe_row(
            session.query(func.count(CryptoEndpoint.id))
            .filter(
                CryptoEndpoint.protocol == "TLS",
                CryptoEndpoint.cert_spki_fingerprint.isnot(None),
            )
        ))
        .scalar()
        or 0
    )

    dupe_fingerprints = (
        _in_scope(_not_pqc_probe_row(
            session.query(
                CryptoEndpoint.cert_spki_fingerprint,
                func.count(CryptoEndpoint.id).label("member_count"),
            )
            .filter(
                CryptoEndpoint.protocol == "TLS",
                CryptoEndpoint.cert_spki_fingerprint.isnot(None),  # D-12: exclude NULL
            )
        ))
        .group_by(CryptoEndpoint.cert_spki_fingerprint)
        .having(func.count(CryptoEndpoint.id) >= 2)
        .order_by(
            func.count(CryptoEndpoint.id).desc(),  # D-04: biggest leverage first
            CryptoEndpoint.cert_spki_fingerprint.asc(),  # deterministic tiebreaker
        )
        .all()
    )

    clusters = []
    for fingerprint, member_count in dupe_fingerprints:
        members = (
            _in_scope(_not_pqc_probe_row(
                session.query(CryptoEndpoint)
                .filter(
                    CryptoEndpoint.protocol == "TLS",
                    CryptoEndpoint.cert_spki_fingerprint == fingerprint,
                )
            ))
            .order_by(CryptoEndpoint.host.asc(), CryptoEndpoint.port.asc())
            .all()
        )
        identity = members[0]
        clusters.append(
            {
                "fingerprint": fingerprint,
                "member_count": member_count,
                "cert_subject": identity.cert_subject,
                "cert_pubkey_alg": identity.cert_pubkey_alg,
                "cert_pubkey_size": identity.cert_pubkey_size,
                "members": [{"host": m.host, "port": m.port} for m in members],
            }
        )

    result: Dict[str, Any] = {
        "clusters": clusters,
        "fingerprinted": fingerprinted,
        "total": total,
    }
    return result
