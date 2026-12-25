"""Phase 271 D-09(4): the five REST fuzz findings reach every report format.

One estate (a healthy TLS companion row plus the five post-fix fuzz rows, six
findings at most so nothing falls under the Executive top-10 cap) is rendered
through the REAL report pipeline (``quirk.reports.writer.write_reports``): the
Executive HTML, the Executive DOCX and the Technical markdown. The PDF is
printed from the HTML by ``render_pdf_report`` (Playwright, stubbed); the PDF
source is the HTML after ``_open_details_for_print``. The dashboard's React
/print page is a different pipeline, covered by
``print-rest-fuzz-findings-271.test.tsx``.

Presence is title AND severity on the same table row.
"""
from __future__ import annotations

import glob
import html as htmllib
import re
from types import SimpleNamespace

import pytest

from quirk.engine.findings_evaluator import derive_report_findings
from tests.fixtures import divergence_rows as d

EXPECTED = {
    "JWT algorithm confusion: server accepted a forged HS256 token": "CRITICAL",
    "Weak TLS cipher suites accepted": "HIGH",
    "Legacy TLS versions allowed (TLS 1.0/1.1)": "LOW",
    "HSTS header missing on HTTPS API": "MEDIUM",
    ("Spec sends authenticated requests to a plaintext HTTP server "
     "(declared in the spec, not tested)"): "MEDIUM",
}


def _estate():
    companion = d._tls("h.example", cert_not_after=d._FUTURE)
    return (
        [companion]
        + d._rest_fuzz_alg_confusion() + d._rest_fuzz_cipher_weak_observed()
        + d._rest_fuzz_tls_downgrade_observed()
        + d._rest_fuzz_hsts_missing_observed() + d._rest_fuzz_http_creds()
    )


def _cfg(tmp_path):
    return SimpleNamespace(
        output=SimpleNamespace(directory=str(tmp_path), db_path=str(tmp_path / "t.db")),
        assessment=SimpleNamespace(
            name="271-03 estate", report_owner="Tester",
            data_classification="Internal", timezone="UTC",
        ),
        intelligence=SimpleNamespace(profile="balanced", calibration_overrides=None),
    )


@pytest.fixture
def no_pdf(monkeypatch):
    monkeypatch.setattr("quirk.reports.writer.render_pdf_report",
                        lambda html_path, pdf_path: False)


@pytest.fixture
def rendered(tmp_path, no_pdf):
    from quirk.reports.writer import write_reports

    eps = _estate()
    findings = derive_report_findings(eps)
    write_reports(_cfg(tmp_path), eps, findings)
    return findings, {
        "html": open(glob.glob(str(tmp_path / "report-*.html"))[0], encoding="utf-8").read(),
        "md": open(glob.glob(str(tmp_path / "technical-findings-*.md"))[0], encoding="utf-8").read(),
        "docx_path": glob.glob(str(tmp_path / "*.docx"))[0],
    }


def _docx_rows(path):
    from docx import Document

    doc = Document(path)
    rows = [" | ".join(c.text for c in r.cells) for t in doc.tables for r in t.rows]
    return rows, [p.text for p in doc.paragraphs]


def _html_rows(text):
    rows = re.findall(r"<tr\b.*?</tr>", text, flags=re.S | re.I)
    return [htmllib.unescape(re.sub(r"<[^>]+>", " ", r)) for r in rows]


def _row_with(rows, title, severity):
    return any(title in r and severity in r for r in rows)


def test_derived_findings_are_exactly_the_five_d01_pairs(rendered):
    findings, _ = rendered
    # The companion row adds its own ECDSA finding (six in all, under the
    # Executive top-10 cap); the fuzz hosts carry exactly the five D-01 pairs.
    assert len(findings) == 6
    fuzz = {(f["title"], f["severity"]) for f in findings if f["host"] != "h.example"}
    assert fuzz == set(EXPECTED.items())


def test_executive_html_rows_carry_title_and_severity(rendered):
    _, out = rendered
    rows = _html_rows(out["html"])
    for title, sev in EXPECTED.items():
        assert _row_with(rows, title, sev), ("Executive HTML", title)


def test_pdf_source_rows_carry_title_and_severity(rendered):
    from quirk.reports.html_renderer import _open_details_for_print

    _, out = rendered
    rows = _html_rows(_open_details_for_print(out["html"]))
    for title, sev in EXPECTED.items():
        assert _row_with(rows, title, sev), ("PDF source", title)


def test_executive_docx_rows_carry_title_and_severity(rendered):
    _, out = rendered
    rows, paras = _docx_rows(out["docx_path"])
    for title, sev in EXPECTED.items():
        assert _row_with(rows, title, sev) or any(
            title in p and sev in p for p in paras), ("Executive DOCX", title)


def test_technical_markdown_lines_carry_title_and_severity(rendered):
    _, out = rendered
    lines = out["md"].splitlines()
    for title, sev in EXPECTED.items():
        assert any(title in ln and sev in ln for ln in lines), ("Technical md", title)


def test_fuzz_only_findings_carry_no_quantum_risk_class(rendered):
    """The three fuzz-only findings (JWT, HSTS, HTTP creds) map to no crypto
    class, so none lands in the Executive Top Risks as an RSA/ECC exposure."""
    from quirk.reports.content_model import _classify_finding

    findings, out = rendered
    fuzz_only = [f for f in findings if f["title"] in (
        next(t for t in EXPECTED if t.startswith("JWT")),
        "HSTS header missing on HTTPS API",
        next(t for t in EXPECTED if t.startswith("Spec sends")),
    )]
    assert len(fuzz_only) == 3
    for f in fuzz_only:
        assert not f.get("quantum_vulnerable"), f["title"]
        assert _classify_finding(f) is None, (f["title"], _classify_finding(f))
    jwt = next(t for t in EXPECTED if t.startswith("JWT"))
    assert not any(jwt in r and "RSA" in r for r in _html_rows(out["html"]))
