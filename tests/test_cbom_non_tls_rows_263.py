"""Phase 263 CBOM-07 (D-09/D-10/D-12/D-13): HTTP, UNKNOWN and ERROR rows are not TLS.

Before this phase the Pass-3 ``else`` in ``build_cbom`` (and the dashboard
``_derive_cbom``) defaulted every unlisted protocol to TLS, so a plaintext HTTP
row produced a ``crypto/protocol/tls/*`` component, a certificate component and
algorithm components, all false attestations.
"""
from __future__ import annotations

import pytest

from quirk.cbom.builder import (
    NON_TLS_TRANSPORT_PROTOCOLS,
    PLAINTEXT_HTTP_COVERAGE_NOTE,
    build_cbom,
)
from quirk.models import CryptoEndpoint
from tests.test_cbom_motion_endpoints import _tls_endpoint

NOTE_TEXT = (
    "plaintext endpoint — HTTP service uses no TLS; "
    "no cryptographic material observed"
)


def _refs(endpoints):
    bom = build_cbom(endpoints)
    out = []
    for c in bom.components:
        value = getattr(getattr(c, "bom_ref", None), "value", None)
        if value:
            out.append(value)
    return out


def _notes(endpoints):
    bom = build_cbom(endpoints)
    root = bom.metadata.component
    return [p.value for p in (root.properties or []) if p.name == "quirk:coverage-note"]


def _row(protocol, port=8080, full=True, host="h.example"):
    if protocol == "ERROR":
        return CryptoEndpoint(
            host="aws-scanner", port=0, protocol="ERROR",
            scan_error="boom", scan_error_category="exception",
        )
    if full:
        return _tls_endpoint(host=host, port=port, protocol=protocol)
    return CryptoEndpoint(host=host, port=port, protocol=protocol)


@pytest.mark.parametrize("protocol", ["HTTP", "UNKNOWN", "ERROR"])
def test_full_row_emits_no_component(protocol):
    assert _refs([_row(protocol)]) == []


@pytest.mark.parametrize("protocol", ["HTTP", "UNKNOWN", "ERROR"])
def test_bare_row_emits_no_component(protocol):
    assert _refs([_row(protocol, port=8081, full=False)]) == []


def test_constant_matches_contract():
    assert NON_TLS_TRANSPORT_PROTOCOLS == frozenset({"HTTP", "UNKNOWN", "ERROR"})
    assert PLAINTEXT_HTTP_COVERAGE_NOTE == NOTE_TEXT


def test_one_http_row_adds_exactly_one_note():
    assert _notes([_row("HTTP")]) == [NOTE_TEXT]


def test_two_http_rows_dedup_to_one_note():
    rows = [_row("HTTP", port=8080), _row("HTTP", port=8081, host="other.example")]
    assert _notes(rows) == [NOTE_TEXT]


@pytest.mark.parametrize("protocol", ["UNKNOWN", "ERROR"])
def test_unknown_and_error_add_no_note(protocol):
    assert _notes([_row(protocol)]) == []


def test_note_has_no_host_or_port():
    note = _notes([_row("HTTP", port=8080, host="secret-host.example")])[0]
    assert "secret-host" not in note
    assert "8080" not in note
    assert "example" not in note


def test_tls_row_alongside_http_row_still_emitted():
    refs = _refs([_tls_endpoint(host="t.example", port=443, protocol="TLS"), _row("HTTP")])
    assert "crypto/protocol/tls/t.example:443" in refs
    assert not [r for r in refs if "h.example" in r]


# --------------------------------------------------------------------------- #
# D-12: dashboard _derive_cbom                                                 #
# --------------------------------------------------------------------------- #

def _derive(endpoints):
    from quirk.dashboard.api.routes.scan import _derive_cbom

    return _derive_cbom(endpoints)


def _algs(result):
    out = []
    for entry in result:
        if isinstance(entry, dict):
            out.append(str(entry.get("algorithm", "")))
        else:
            out.append(str(getattr(entry, "algorithm", "")))
    return out


def test_derive_cbom_skips_http_and_unknown_probe_detail():
    http = CryptoEndpoint(host="h", port=80, protocol="HTTP", tls_version="HTTP/1.1 200")
    unk = CryptoEndpoint(host="u", port=81, protocol="UNKNOWN", tls_version="OPEN_NOT_TLS")
    assert not [a for a in _algs(_derive([http, unk])) if a.startswith("TLS-")]


def test_derive_cbom_skips_error_and_non_asset_rows():
    from quirk.intelligence.evidence import NON_ASSET_PROTOCOLS

    rows = [CryptoEndpoint(host="s", port=0, protocol="ERROR", tls_version="x")]
    for i, label in enumerate(sorted(NON_ASSET_PROTOCOLS)):
        rows.append(CryptoEndpoint(host=f"n{i}", port=1, protocol=label, tls_version="x"))
    assert not [a for a in _algs(_derive(rows)) if a.startswith("TLS-")]


def test_derive_cbom_keeps_real_tls_version():
    row = _tls_endpoint(host="t", port=443, protocol="TLS", tls_version="TLSv1.3")
    assert "TLS-TLSv1.3" in _algs(_derive([row]))


# --------------------------------------------------------------------------- #
# D-13: the HIGH plaintext-HTTP finding survives on both surfaces              #
# --------------------------------------------------------------------------- #

def test_http_row_keeps_high_finding_on_both_surfaces():
    from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
    from quirk.engine.findings_evaluator import derive_report_findings
    from tests.fixtures.divergence_rows import FAMILY_ROWS

    eps = FAMILY_ROWS["plaintext_http"]()
    assert not [r for r in _refs(eps) if r.startswith("crypto/protocol/tls/")]
    report = [f["severity"] for f in derive_report_findings(eps)
              if f["title"] == "Plaintext HTTP service detected"]
    dash = [f.severity for f in derive_dashboard_finding_items(eps)
            if f.title == "Unencrypted HTTP service"]
    assert report == ["HIGH"]
    assert dash == ["HIGH"]


def test_builder_attaches_the_note_once_not_relying_on_library_set(monkeypatch):
    """cyclonedx stores properties in a set, which would mask a missing builder dedup."""
    import quirk.cbom.builder as builder

    calls = []
    real = builder._emit_coverage_note
    monkeypatch.setattr(
        builder, "_emit_coverage_note",
        lambda comp, note: (calls.append(note), real(comp, note))[1],
    )
    build_cbom([_row("HTTP", port=8080), _row("HTTP", port=8081)])
    assert calls.count(NOTE_TEXT) == 1
