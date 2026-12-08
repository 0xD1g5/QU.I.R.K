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
    build_exec_content,
    format_rollup_sum,
    rollup_computed_score,
    rollup_sum_of,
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
    # importorskip maps to the declared `docx` extra (skip registry auto-allow, Phase 184 D-05).
    # Once python-docx imports, a False from the renderer is a failure, never a skip.
    Document = pytest.importorskip("docx").Document
    from quirk.reports.docx_renderer import render_docx_report

    path = os.path.join(str(tmp_path), "r.docx")
    rendered = render_docx_report(path=path, cfg=_cfg(), findings=[], exec_content=exec_content)
    assert rendered is not False, "render_docx_report returned False with python-docx installed"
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


# ---------------------------------------------------------------------------
# Task 2: structured rollup keys (SCORE-24 prep, F2, Q2)
# ---------------------------------------------------------------------------

_SUBS_100 = {
    "hygiene": 20, "modern_tls": 20, "identity_trust": 20,
    "agility_signals": 20, "data_at_rest": 20, "data_in_motion": 0,
}


def _score_raw(**extra):
    base = {
        "score": 71,
        "rating": "GOOD",
        "subscores": dict(_SUBS_100),
        "drivers": [],
        "domains_assessed": 6,
        "domains_total": 6,
        "score_divisor": 4.0,
        "coverage_disclosure": "6 of 6 domains assessed.",
        "scoring_version": "4.0",
    }
    base.update(extra)
    return base


def test_rollup_helpers_contract():
    assert rollup_sum_of({"rollup_sum": 284.0}, 100) == 284.0
    assert rollup_sum_of({"subscores": _SUBS_100}, 100) == 100
    assert rollup_sum_of({"rollup_sum": None}, 100) == 100
    assert rollup_sum_of({"rollup_sum": True}, 100) == 100
    assert format_rollup_sum(284.0) == "284"
    assert format_rollup_sum(284) == "284"
    assert format_rollup_sum(76.44) == "76.4"
    assert rollup_computed_score(100, 4.0, computed_score=71) == 71
    assert rollup_computed_score(100, 4.0) == 25
    assert rollup_computed_score(100, None, computed_score=71) is None


def test_build_exec_content_reads_structured_keys():
    ec = build_exec_content(_score_raw(computed_score=71, rollup_sum=284.0), [], [])
    assert ec.raw_sum == 284.0
    assert ec.computed_score == 71
    legacy = build_exec_content(_score_raw(), [], [])
    assert legacy.raw_sum == 100
    assert legacy.computed_score is None


def _uncapped():
    return _score_raw(computed_score=71, rollup_sum=284.0)


def _capped():
    return _score_raw(score=64, computed_score=71, rollup_sum=284.0,
                      rating="FAIR", rating_cap_reason="capped to FAIR (computed 71)")


def test_structured_rollup_markdown_exec_uncapped():
    md = _markdown(build_exec_content(_uncapped(), [], []), _uncapped())
    assert "**Rollup:** 284 ÷ 4 = **71 / 100**" in md
    assert "100 ÷ 4" not in md


def test_structured_rollup_markdown_exec_capped():
    md = _markdown(build_exec_content(_capped(), [], []), _capped())
    assert "**Rollup:** 284 ÷ 4 = **71**, capped to **64 / 100**" in md
    assert "100 ÷ 4" not in md


@pytest.mark.parametrize("score_raw,expected", [
    (_uncapped(), "**Rollup:** 284 ÷ 4 = **71 / 100**"),
    (_capped(), "**Rollup:** 284 ÷ 4 = **71**, capped to **64 / 100**"),
])
def test_structured_rollup_markdown_legacy_path(monkeypatch, score_raw, expected):
    """exec_content=None: executive.py derives score_raw itself; inject the dict."""
    import quirk.reports.executive as executive

    monkeypatch.setattr(executive, "compute_readiness_score", lambda *a, **k: dict(score_raw))
    md = executive.build_exec_markdown(cfg=_cfg(), endpoints=[], findings=[],
                                       exec_content=None)
    assert expected in md
    assert "100 ÷ 4" not in md


@pytest.mark.parametrize("score_raw,expected", [
    (_uncapped(), "**Rollup:** 284 ÷ 4 = **71 / 100**"),
    (_capped(), "**Rollup:** 284 ÷ 4 = **71**, capped to **64 / 100**"),
])
def test_structured_rollup_scorecard(score_raw, expected):
    from quirk.reports.writer import _scorecard_markdown

    md = _scorecard_markdown(_cfg(), {**score_raw, "total": score_raw["score"]},
                             {"confidence": 64}, [], [])
    assert expected in md
    assert "100 ÷ 4" not in md


@pytest.mark.parametrize("score_raw,expected", [
    (_uncapped(), "284 ÷ 4 = 71 / 100"),
    (_capped(), "284 ÷ 4 = 71, capped to 64 / 100"),
])
def test_structured_rollup_docx(tmp_path, score_raw, expected):
    text = _docx(tmp_path, build_exec_content(score_raw, [], []))
    assert expected in text
    assert "100 ÷ 4" not in text


@pytest.mark.parametrize("score_raw,expected", [
    (_uncapped(), "284 &divide; 4.0 = <strong>71 / 100</strong>"),
    (_capped(), "284 &divide; 4.0 = <strong>71</strong>, capped to <strong>64 / 100</strong>"),
])
def test_structured_rollup_html(tmp_path, score_raw, expected):
    ec = build_exec_content(score_raw, [], [])
    html = _html(tmp_path, ec, score={**score_raw, "total": score_raw["score"]})
    assert expected in html
    assert "100 &divide;" not in html


@pytest.mark.parametrize("score_raw,expected", [
    (_uncapped(), "284 &divide; 4.0 = <strong>71 / 100</strong>"),
    (_capped(), "284 &divide; 4.0 = <strong>71</strong>, capped to <strong>64 / 100</strong>"),
])
def test_structured_rollup_html_compat_path(tmp_path, score_raw, expected):
    """No exec_content: the HTML compat path reads the score dict's keys."""
    from quirk.reports.html_renderer import render_html_report

    path = os.path.join(str(tmp_path), "compat.html")
    render_html_report(
        path=path, cfg=_cfg(), endpoints=[], findings=[],
        score=score_raw, conf={"confidence": 60, "confidence_factors": {}},
        roadmap_items=[], exec_content=None,
    )
    with open(path, encoding="utf-8") as fh:
        html = fh.read()
    assert expected in html
    assert "100 &divide;" not in html


def test_fractional_rollup_sum_prints_one_decimal():
    sr = _score_raw(computed_score=71, rollup_sum=284.2)
    md = _markdown(build_exec_content(sr, [], []), sr)
    assert "**Rollup:** 284.2 ÷ 4 = **71 / 100**" in md


def test_without_keys_rollup_is_subscore_arithmetic():
    """Fallback: a score dict saved before Phase 257 keeps today's equation."""
    sr = _score_raw(score=25)
    md = _markdown(build_exec_content(sr, [], []), sr)
    assert "**Rollup:** 100 ÷ 4 = **25 / 100**" in md


def test_structured_rollup_through_write_reports(tmp_path, monkeypatch):
    """Production seam: write_reports threads the keys into the scorecard and
    executive Markdown (compat dict + shared model), not only the unit renderers."""
    import glob

    import quirk.reports.writer as writer

    real = writer.compute_readiness_score

    def _with_keys(*a, **k):
        result = real(*a, **k)
        return {**result, "computed_score": result["score"], "rollup_sum": 999.5}

    monkeypatch.setattr(writer, "compute_readiness_score", _with_keys)
    _write_reports_exec_md(tmp_path, [])
    for pattern in ("executive-summary-*.md", "scorecard-*.md"):
        (path,) = glob.glob(str(tmp_path / pattern))
        with open(path, encoding="utf-8") as fh:
            assert "**Rollup:** 999.5 ÷ " in fh.read(), pattern
