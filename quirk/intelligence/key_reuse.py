"""Phase 191 (SPKI-02): read-time key-reuse derivation.

Key reuse — two or more TLS endpoints presenting the same public key
(the same SPKI SHA-256 fingerprint) — is derived HERE, at read time, by a
``GROUP BY cert_spki_fingerprint HAVING COUNT(*) >= 2`` aggregate query over
the DISTINCT (fingerprint, host, port) set (Phase 258 D-07: endpoints, not
rows).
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

    ``scan_run_id`` scopes every query below to that run. Every report
    surface passes it (Phase 258 D-08, wired in 258-06), as the exposure map
    already did: a report shows key reuse for the reported scan only, never a
    cross-scan list, because the shared ``quirk.db`` holds other engagements
    and a cross-scan list could disclose another client's hosts. ``None`` is
    the cross-scan aggregate over every scan in the database, kept only for
    non-report callers; any surface that shows it must say it is not limited
    to one scan. Before 2026-09-14 ``None`` was the only behaviour, and the
    exposure map drew endpoints the displayed scan never touched (see
    ``tests/test_exposure_map_scan_scoping.py``).

    Counting unit (Phase 258 D-07): one endpoint is one distinct
    ``(host, port)``. ``member_count``, the HAVING/ORDER BY count, ``total``
    and ``fingerprinted`` all count distinct ``(host, port)`` pairs, and
    ``members`` lists each pair once, so an endpoint recorded twice in one
    scan (or, when ``scan_run_id`` is ``None``, scanned in several runs) can
    never form a cluster with itself.

    Known limit (Phase 258 A-02): ``CryptoEndpoint`` stores ``host`` and
    ``port`` only and has no resolved-IP column, so a row recorded by IP and a
    row recorded by hostname for the same server are two distinct
    ``(host, port)`` pairs and can still form a cluster. Tracked as ledger row
    ``261208-key-reuse-ip-and-hostname-rows-count-as-two-endpoints``;
    ``tests/test_key_reuse_query.py::test_ip_and_hostname_rows_still_cluster_known_limit``
    pins the current behaviour.

    Returns, with ALL THREE keys ALWAYS present (never sparse):
        {
            "clusters": [...],    # ordered by member_count DESC (D-04),
                                   # fingerprint ASC tiebreaker; [] when
                                   # no reuse exists
            "fingerprinted": int, # distinct TLS (host, port) with a
                                   # non-NULL fingerprint
            "total": int,         # distinct TLS (host, port) in total
        }

    Each cluster element:
        {
            "fingerprint": str,        # full 64-char hex digest
            "member_count": int,       # distinct (host, port), >= 2
            "cert_subject": str | None,
            "cert_pubkey_alg": str | None,
            "cert_pubkey_size": int | None,
            "members": [{"host": str, "port": int}, ...],
        }

    Read-only: this function persists nothing and performs no writes.
    """
    # One place that decides what "in scope" means, so the queries below
    # cannot drift apart (Phase 257 D-20: each also goes through
    # _not_pqc_probe_row for the same reason) — a partially-scoped derivation (clusters filtered but
    # members not, say) would silently reintroduce the cross-scan members this
    # parameter exists to exclude.
    def _in_scope(query):
        if scan_run_id is None:
            return query
        return query.filter(CryptoEndpoint.scan_run_id == scan_run_id)

    # Phase 258 D-07: every count is over DISTINCT (host, port) endpoints,
    # never over rows. One endpoint recorded twice (a double row inside one
    # scan, or the same host:port in an earlier run when unscoped) is one
    # endpoint, so it can never form a cluster with itself.
    def _distinct_tls_endpoints(*extra_columns, fingerprinted_only=False):
        query = session.query(
            *extra_columns, CryptoEndpoint.host, CryptoEndpoint.port
        ).filter(CryptoEndpoint.protocol == "TLS")
        if fingerprinted_only:
            query = query.filter(
                CryptoEndpoint.cert_spki_fingerprint.isnot(None)  # D-12: exclude NULL
            )
        return _in_scope(_not_pqc_probe_row(query)).distinct().subquery()

    total_set = _distinct_tls_endpoints()
    total = session.query(func.count()).select_from(total_set).scalar() or 0

    fingerprinted_set = _distinct_tls_endpoints(fingerprinted_only=True)
    fingerprinted = (
        session.query(func.count()).select_from(fingerprinted_set).scalar() or 0
    )

    # (fingerprint, host, port) triples, distinct, then grouped per fingerprint.
    pairs = _distinct_tls_endpoints(
        CryptoEndpoint.cert_spki_fingerprint, fingerprinted_only=True
    )
    endpoint_count = func.count().label("member_count")
    dupe_fingerprints = (
        session.query(pairs.c.cert_spki_fingerprint, endpoint_count)
        .group_by(pairs.c.cert_spki_fingerprint)
        .having(func.count() >= 2)
        .order_by(
            func.count().desc(),  # D-04: biggest leverage first
            pairs.c.cert_spki_fingerprint.asc(),  # deterministic tiebreaker
        )
        .all()
    )

    clusters = []
    for fingerprint, member_count in dupe_fingerprints:
        rows = (
            _in_scope(_not_pqc_probe_row(
                session.query(CryptoEndpoint)
                .filter(
                    CryptoEndpoint.protocol == "TLS",
                    CryptoEndpoint.cert_spki_fingerprint == fingerprint,
                )
            ))
            .order_by(
                CryptoEndpoint.host.asc(),
                CryptoEndpoint.port.asc(),
                CryptoEndpoint.id.asc(),
            )
            .all()
        )
        # Dedupe by (host, port): each endpoint is listed once (D-07).
        members = []
        seen = set()
        for row in rows:
            key = (row.host, row.port)
            if key in seen:
                continue
            seen.add(key)
            members.append(row)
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
