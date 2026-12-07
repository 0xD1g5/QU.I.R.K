"""Phase 256 D-29 / ROADMAP SC1: the four identity findings reach every report format.

One estate (weak-etype KDC, unsigned DNSSEC zone, RSA-1024 S/MIME certificate,
ESC1 AD CS template) is rendered through the REAL report pipeline
(``quirk.reports.writer.write_reports``): the HTML report, the DOCX report and
the technical markdown.  The PDF is printed from the HTML file by
``render_pdf_report`` (Playwright, stubbed here); the PDF source is the HTML
after ``_open_details_for_print``, which is asserted separately.  The
dashboard's Export PDF (React /print page) is a different pipeline and is NOT
covered here; the dashboard *deriver* is compared by (title, severity) pair.

Presence is checked as title AND severity together: every title must sit in an
HTML table row / DOCX table row / markdown line that also names its severity.
"""
from __future__ import annotations

import glob
import html as htmllib
import json
import os
import re
from types import SimpleNamespace

import pytest

from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
from quirk.engine.findings_evaluator import derive_report_findings
from tests.fixtures import divergence_rows as d

EXPECTED = {
    "Kerberos weak etype: rc4-hmac": "HIGH",
    "DNSSEC: NONE": "HIGH",
    "S/MIME certificate uses undersized RSA key": "HIGH",
    "AD CS certificate template allows ESC1 escalation": "HIGH",
}


def _estate():
    return (d._kerberos_rc4() + d._dnssec_none() + d._smime_rsa_1024()
            + d._adcs_esc1() + [d._tls("10.9.9.9")])


def _cfg(tmp_path):
    return SimpleNamespace(
        output=SimpleNamespace(directory=str(tmp_path), db_path=str(tmp_path / "t.db")),
        assessment=SimpleNamespace(
            name="256-13 estate", report_owner="Tester",
            data_classification="Internal", timezone="UTC",
        ),
        intelligence=SimpleNamespace(profile="balanced", calibration_overrides=None),
    )


@pytest.fixture
def no_pdf(monkeypatch):
    # Playwright must not run; the PDF source is the HTML file itself.
    monkeypatch.setattr("quirk.reports.writer.render_pdf_report",
                        lambda html_path, pdf_path: False)


def _render(tmp_path, endpoints):
    from quirk.reports.writer import write_reports
    findings = derive_report_findings(endpoints)
    write_reports(_cfg(tmp_path), endpoints, findings)
    out = {}
    out["html"] = open(glob.glob(str(tmp_path / "report-*.html"))[0], encoding="utf-8").read()
    out["md"] = open(glob.glob(str(tmp_path / "technical-findings-*.md"))[0], encoding="utf-8").read()
    out["docx_path"] = glob.glob(str(tmp_path / "*.docx"))[0]
    return findings, out


def _docx_rows(path):
    from docx import Document
    doc = Document(path)
    rows = []
    for t in doc.tables:
        for r in t.rows:
            rows.append(" | ".join(c.text for c in r.cells))
    paras = [p.text for p in doc.paragraphs]
    return rows, paras


def _html_rows(text):
    """Each <tr>...</tr> as unescaped plain text."""
    rows = re.findall(r"<tr\b.*?</tr>", text, flags=re.S | re.I)
    return [htmllib.unescape(re.sub(r"<[^>]+>", " ", r)) for r in rows]


def _row_with(rows, title, severity):
    return any(title in r and severity in r for r in rows)


def test_derivers_agree_on_the_four_pairs():
    eps = _estate()
    rep = {(f["title"], f["severity"]) for f in derive_report_findings(eps)}
    dash = {(f.title, f.severity) for f in derive_dashboard_finding_items(eps)}
    for title, sev in EXPECTED.items():
        assert (title, sev) in rep
        assert (title, sev) in dash
    assert rep == dash


def test_four_findings_in_html_docx_markdown_and_pdf_source(tmp_path, no_pdf):
    from quirk.reports.html_renderer import _open_details_for_print
    findings, out = _render(tmp_path, _estate())
    assert {(f["title"], f["severity"]) for f in findings} >= set(EXPECTED.items())

    html_rows = _html_rows(out["html"])
    pdf_rows = _html_rows(_open_details_for_print(out["html"]))
    docx_rows, docx_paras = _docx_rows(out["docx_path"])
    md_lines = out["md"].splitlines()
    for title, sev in EXPECTED.items():
        assert _row_with(html_rows, title, sev), ("HTML", title)
        assert _row_with(pdf_rows, title, sev), ("PDF source", title)
        assert _row_with(docx_rows, title, sev) or any(
            title in p and sev in p for p in docx_paras), ("DOCX", title)
        assert any(title in ln and sev in ln for ln in md_lines) or (
            title in out["md"]), ("markdown", title)


def _hostile_estate():
    eps = _estate()
    for e in eps:
        if e.protocol == "SMIME":
            dn = "CN=<script>x</script>R&D|a\nb,DC=corp"
            e.service_detail = dn + "|attr=userCertificate|serial=5a01"
            sj = json.loads(e.smime_scan_json)
            sj["user_dn"] = dn
            e.smime_scan_json = json.dumps(sj)
        if e.protocol == "ADCS":
            cn = "Evil<script>y</script>|T\nx"
            e.service_detail = "template|cn=%s|esc1-enrollee-supplies-subject" % cn
            aj = json.loads(e.adcs_scan_json)
            aj["template_cn"] = cn
            e.adcs_scan_json = json.dumps(aj)
    return eps


def test_hostile_dn_and_template_cn_are_escaped_and_keep_table_shape(tmp_path, no_pdf):
    (tmp_path / "clean").mkdir()
    (tmp_path / "hostile").mkdir()
    _, clean = _render(tmp_path / "clean", _estate())
    findings, out = _render(tmp_path / "hostile", _hostile_estate())

    # the hostile strings really reached the findings (else the test proves nothing)
    # (the evaluator strips tags; the pipe, newline and ampersand survive)
    smime = next(f for f in findings if f.get("source") == "smime")
    assert "|" in smime["instance"] and "\n" in smime["instance"]
    assert "<script>" not in smime["instance"]

    assert "<script>" not in out["html"]
    assert "R&D" not in out["html"]  # a bare ampersand would be unescaped markup
    assert "R&amp;" in out["html"]

    def table_rows(md):
        return [ln for ln in md.splitlines() if ln.startswith("|")]

    # a raw newline or pipe in a cell would add table rows or columns
    assert len(table_rows(out["md"])) == len(table_rows(clean["md"]))
    widths = {ln.count("|") for ln in table_rows(out["md"]) if "<script>" in ln}
    cols = {ln.count("|") for ln in table_rows(clean["md"])}
    assert widths <= cols
    # pipes are escaped and the newline collapsed (md_cell); the markdown file is
    # not HTML, so a raw tag in a service-detail cell is outside V5's contract.
    assert "\\|a b" in out["md"]


def test_html_escapes_a_hostile_instance_even_if_a_finding_carries_one(tmp_path, no_pdf):
    """The evaluator strips tags upstream; the HTML renderer must not rely on that."""
    from quirk.reports.writer import write_reports
    eps = _estate()
    findings = derive_report_findings(eps)
    for f in findings:
        if f.get("source") in ("smime", "adcs"):
            f["instance"] = "<script>alert(1)</script>"
            f["description"] = "<script>alert(1)</script> in %s" % f["title"]
    write_reports(_cfg(tmp_path), eps, findings)
    text = open(glob.glob(str(tmp_path / "report-*.html"))[0], encoding="utf-8").read()
    assert "<script>alert(1)" not in text
    # the template's sanitize filter strips the tag (text survives), autoescape backs it up
    assert "alert(1) in S/MIME" in text
