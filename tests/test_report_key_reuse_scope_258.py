"""Phase 258 Plan 06 (CAL-04, D-07 / D-08 / A-02) — a report's key-reuse
section counts only the reported scan.

Before 258, ``writer._load_key_reuse(db_path)`` called
``compute_key_reuse_clusters(session)`` with no ``scan_run_id`` (191 D-03's
cross-scan rationale), so a client report could list endpoints from earlier
scans, including other engagements' hosts in the shared ``quirk.db``. D-07
scopes it to the reported scan; D-08 says no client report carries a
cross-scan key-reuse view at all, so ``_load_key_reuse(db, None)`` is ``{}``.

The CLI markdown is checked directly; HTML/DOCX/PDF render from
``exec_content.key_reuse``, which is checked too. Scratch DB under tmp_path.
"""
from __future__ import annotations

import glob
import os
from unittest.mock import patch

from quirk.models import CryptoEndpoint
from tests.test_burndown_writer_load import _e2e_cfg, _e2e_endpoint, _run_write_reports

S0 = "2026-12-01T00:00:00+00:00"
S1 = "2026-12-08T00:00:00+00:00"
FP = "f" * 64


def _ep(host, scan_run_id, port=443, fingerprint=FP) -> CryptoEndpoint:
    ep = _e2e_endpoint(scan_run_id, host=host, port=port)
    ep.cert_spki_fingerprint = fingerprint
    return ep


def _seed(db_path, rows):
    from quirk.db import get_session, init_db

    init_db(db_path)
    with get_session(db_path) as session:
        session.add_all(rows)
        session.commit()


def _report(tmp_path, db_rows, scan_endpoints):
    """Seed the DB, run write_reports for the S1 endpoints, return
    (technical markdown, exec_content)."""
    from quirk.reports import content_model as _cm

    db_path = str(tmp_path / "quirk.db")
    _seed(db_path, db_rows)
    cfg = _e2e_cfg(tmp_path, db_path)

    captured = {}
    real = _cm.build_exec_content

    def _spy(*a, **kw):
        captured["ec"] = real(*a, **kw)
        return captured["ec"]

    with patch("quirk.reports.writer.build_exec_content", side_effect=_spy):
        _run_write_reports(cfg, scan_endpoints, closure_counters={})

    (md_path,) = glob.glob(os.path.join(str(tmp_path), "technical-findings-*.md"))
    with open(md_path, encoding="utf-8") as fh:
        md = fh.read()
    return md, captured["ec"]


def _key_reuse_section(md: str) -> str:
    start = md.index("## Key Reuse")
    nxt = md.find("\n## ", start + 1)
    return md[start:] if nxt == -1 else md[start:nxt]


def test_rescanned_endpoint_forms_no_cluster(tmp_path):
    md, ec = _report(
        tmp_path,
        [_ep("a.example.com", S0), _ep("a.example.com", S1)],
        [_ep("a.example.com", S1)],
    )
    section = _key_reuse_section(md)
    assert "remediates" not in section
    assert "No shared keys detected across 1 fingerprinted endpoints." in section
    assert ec.key_reuse["clusters"] == []
    assert ec.key_reuse["fingerprinted"] == 1


def test_earlier_scans_endpoint_sharing_the_key_is_not_listed(tmp_path):
    """b.example.com was only in S0 (another engagement, say). Unscoped, it and
    S1's a.example.com form a 2-member cluster; the S1 report must not list
    it."""
    md, ec = _report(
        tmp_path,
        [_ep("b.example.com", S0), _ep("a.example.com", S1)],
        [_ep("a.example.com", S1)],
    )
    section = _key_reuse_section(md)
    assert "b.example.com" not in section
    assert "remediates" not in section
    assert ec.key_reuse["clusters"] == []
    assert ec.key_reuse["total"] == 1


def test_two_endpoints_in_this_scan_sharing_a_key_form_one_cluster(tmp_path):
    md, ec = _report(
        tmp_path,
        [
            _ep("old.example.com", S0),
            _ep("a.example.com", S1),
            _ep("b.example.com", S1),
        ],
        [_ep("a.example.com", S1), _ep("b.example.com", S1)],
    )
    section = _key_reuse_section(md)
    assert "remediates 2 endpoints" in section
    assert "a.example.com:443" in section and "b.example.com:443" in section
    assert "old.example.com" not in section

    clusters = ec.key_reuse["clusters"]
    assert len(clusters) == 1
    assert clusters[0]["member_count"] == 2
    assert {m["host"] for m in clusters[0]["members"]} == {"a.example.com", "b.example.com"}


def test_load_key_reuse_without_scan_run_id_is_empty(tmp_path):
    from quirk.reports.writer import _load_key_reuse

    db_path = str(tmp_path / "quirk.db")
    _seed(db_path, [_ep("a.example.com", S0), _ep("b.example.com", S0)])
    assert _load_key_reuse(db_path, None) == {}
    assert _load_key_reuse(None, S0) == {}
    # Sanity: the same DB scoped to S0 does have a cluster.
    assert len(_load_key_reuse(db_path, S0)["clusters"]) == 1
