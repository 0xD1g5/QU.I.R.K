"""Phase 257 plan 08: privilege-fallback disclosure line and structured rollup keys.

Two report-renderer requirements that touch the same surfaces:

* SCORE-15 / D-13 / RESEARCH F8. A `privilege_fallback` ADVISORY row (the liveness
  pre-pass ran without raw-socket privilege) no longer becomes a finding (257-01), so
  the report must say so on HTML, DOCX and executive Markdown, or the limitation would
  be console-only (T-145-05). The row's host is the sentinel `liveness-prepass`, so it
  is a separate flag (`ExecContent.liveness_privilege_fallback`), never a third key of
  the undetermined-host breakdown.

* SCORE-24 prep / RESEARCH F2 / Open Questions (RESOLVED) Q2. Every rollup surface
  prints `<sum> ÷ <divisor> = <score>`. Once the scorer stops computing the pre-cap
  score as `sum(subscores) ÷ divisor` (257-11), the equation is only true if the
  surfaces read the scorer's own `rollup_sum` and `computed_score`. Score dicts
  without those keys (saved before Phase 257) keep today's arithmetic.
"""
from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from quirk.reports.content_model import (
    LIVENESS_PRIVILEGE_FALLBACK_LINE,
    ExecContent,
)

_LINE = "Liveness pre-pass ran as a TCP connect sweep: no raw-socket privilege"


def _cfg():
    return SimpleNamespace(
        assessment=SimpleNamespace(
            name="257-08 Test Org",
            report_owner="Tester",
            data_classification="CONFIDENTIAL",
            timezone="UTC",
            logo_path=None,
        ),
        output=SimpleNamespace(directory="/tmp/quirk_test_257_08"),
        intelligence=SimpleNamespace(profile="balanced", calibration_overrides=None),
    )


def _privilege_row():
    # Shape of run_scan.py's _emit_privilege_fallback_advisory row.
    return SimpleNamespace(
        host="liveness-prepass",
        port=0,
        protocol="ADVISORY",
        scan_error="liveness pre-pass SYN probe may have degraded to TCP connect",
        scan_error_category="privilege_fallback",
    )


def _liveness_skip_row(host):
    return SimpleNamespace(
        host=host, port=0, protocol="ADVISORY",
        scan_error="no response to liveness pre-pass",
        scan_error_category="liveness_skip",
    )


def _exec_content(**overrides) -> ExecContent:
    kwargs = dict(
        narrative_lead="Lead.",
        narrative_drivers=[],
        top_risks=[],
        roadmap_items=[],
        score_total=70,
        score_band="FAIR",
        subscores={},
        raw_sum=0,
        sev_counts={},
    )
    kwargs.update(overrides)
    return ExecContent(**kwargs)


def _markdown(exec_content, score_raw=None):
    from quirk.reports.executive import build_exec_markdown

    return build_exec_markdown(
        cfg=_cfg(), endpoints=[], findings=[], exec_content=exec_content,
    )


def _html(tmp_path, exec_content, score=None):
    from quirk.reports.html_renderer import render_html_report

    path = os.path.join(str(tmp_path), "r.html")
    render_html_report(
        path=path, cfg=_cfg(), endpoints=[], findings=[],
        score=score or {"total": 70, "subscores": {}, "drivers": []},
        conf={"confidence": 60, "confidence_factors": {}},
        roadmap_items=[], exec_content=exec_content,
    )
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _docx(tmp_path, exec_content):
    try:
        from docx import Document
    except ImportError:
        pytest.skip("python-docx not installed")
    from quirk.reports.docx_renderer import render_docx_report

    path = os.path.join(str(tmp_path), "r.docx")
    if render_docx_report(path=path, cfg=_cfg(), findings=[], exec_content=exec_content) is False:
        pytest.skip("python-docx not installed")
    return "\n".join(p.text for p in Document(path).paragraphs)


# ---------------------------------------------------------------------------
# Task 1: privilege-fallback disclosure (SCORE-15, D-13, F8)
# ---------------------------------------------------------------------------


def test_privilege_line_wording_is_the_planned_sentence():
    assert LIVENESS_PRIVILEGE_FALLBACK_LINE == _LINE


def test_privilege_flag_true_only_with_the_row():
    from quirk.reports.writer import _compute_liveness_privilege_fallback

    assert _compute_liveness_privilege_fallback([_privilege_row()]) is True
    assert _compute_liveness_privilege_fallback([_liveness_skip_row("10.0.0.1")]) is False
    assert _compute_liveness_privilege_fallback([]) is False
    assert _compute_liveness_privilege_fallback(None) is False
    # Same category on a non-ADVISORY row is not the pre-pass advisory.
    other = SimpleNamespace(host="x", port=443, protocol="TLS",
                            scan_error_category="privilege_fallback")
    assert _compute_liveness_privilege_fallback([other]) is False


def test_privilege_row_is_not_an_undetermined_host():
    """F8: the row's host is a sentinel; the breakdown keys and count do not move."""
    from quirk.reports.writer import _compute_undetermined_hosts

    count, breakdown = _compute_undetermined_hosts([_privilege_row()])
    assert count == 0
    assert breakdown == {"discovery_exception": 0, "liveness_skip": 0}

    count, breakdown = _compute_undetermined_hosts(
        [_privilege_row(), _liveness_skip_row("10.0.0.1"), _liveness_skip_row("10.0.0.2")]
    )
    assert count == 2
    assert breakdown == {"discovery_exception": 0, "liveness_skip": 2}


def test_privilege_line_on_markdown():
    md = _markdown(_exec_content(liveness_privilege_fallback=True))
    assert _LINE in md
    assert "**Hosts undetermined (unreachable/filtered):** 0" in md


def test_privilege_line_on_html(tmp_path):
    html = _html(tmp_path, _exec_content(liveness_privilege_fallback=True))
    assert _LINE in html
    assert "<tr><td>Hosts undetermined</td><td>0</td></tr>" in html


def test_privilege_line_on_docx(tmp_path):
    text = _docx(tmp_path, _exec_content(liveness_privilege_fallback=True))
    assert _LINE in text
    assert "Hosts undetermined (unreachable/filtered): 0" in text


def test_no_privilege_line_without_the_row(tmp_path):
    ec = _exec_content()
    assert ec.liveness_privilege_fallback is False
    assert _LINE not in _markdown(ec)
    assert _LINE not in _html(tmp_path, ec)
    assert _LINE not in _docx(tmp_path, ec)


def test_privilege_line_beside_liveness_skip_breakdown(tmp_path):
    ec = _exec_content(
        liveness_privilege_fallback=True,
        undetermined_hosts_count=2,
        undetermined_hosts_breakdown={"discovery_exception": 0, "liveness_skip": 2},
    )
    md = _markdown(ec)
    assert _LINE in md
    assert "no response to liveness pre-pass: 2" in md
    html = _html(tmp_path, ec)
    assert _LINE in html
    assert "no response to liveness pre-pass: 2" in html
    text = _docx(tmp_path, ec)
    assert _LINE in text
    assert "no response to liveness pre-pass: 2" in text


def _write_reports_exec_md(tmp_path, extra_rows):
    """Real write_reports() pipeline: the flag is computed from the endpoint rows."""
    import glob

    from quirk.models import CryptoEndpoint
    from quirk.reports.writer import write_reports

    cfg = SimpleNamespace(
        output=SimpleNamespace(directory=str(tmp_path)),
        assessment=SimpleNamespace(name="257-08", report_owner="T",
                                   data_classification="Internal", timezone="UTC"),
        intelligence=SimpleNamespace(profile="balanced", calibration_overrides=None),
    )
    endpoints = [
        CryptoEndpoint(host="host1.example.com", port=443, protocol="TLS",
                       tls_version="TLSv1.3", tls_supported_versions="TLSv1.2,TLSv1.3",
                       cert_pubkey_alg="RSA", cert_pubkey_size=2048),
    ] + extra_rows
    write_reports(cfg, endpoints, [])
    (path,) = glob.glob(str(tmp_path / "executive-summary-*.md"))
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def test_privilege_line_through_write_reports(tmp_path):
    from quirk.models import CryptoEndpoint

    row = CryptoEndpoint(
        host="liveness-prepass", port=0, protocol="ADVISORY",
        scan_error="liveness pre-pass SYN probe may have degraded to TCP connect "
                   "(no raw-socket privileges)",
        scan_error_category="privilege_fallback",
    )
    md = _write_reports_exec_md(tmp_path, [row])
    assert _LINE in md
    assert "**Hosts undetermined (unreachable/filtered):** 0" in md


def test_no_privilege_line_through_write_reports(tmp_path):
    md = _write_reports_exec_md(tmp_path, [])
    assert _LINE not in md
