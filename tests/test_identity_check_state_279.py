"""Phase 279 plan 03, DASH-17 (D-03, D-04, D-17, D-31, D-32, D-33): ``identity_checks``.

``GET /api/scan/latest`` carries one additive list, ``identity_checks``: per identity protocol
(KERBEROS, SAML, JWT, DNSSEC, SMIME, ADCS) how many checks did not finish, from row facts
(``scan_error``, ``service_detail`` of a Kerberos row, an ERROR row's scanner), never from a
finding title. Counts and fixed protocol names only: row text can come from a pushed sensor
payload and can hold credentials (T-279-06).

The rows are built by the real scanner and ``run_scan`` functions wherever one exists
(``_rows_for_result``, ``_classify_connector_outcomes``, ``_wrapped_phase``, the DNSSEC
``_not_checked_row``), so a change to what a scanner writes turns a test here red. The one pair
that no scanner writes today (a target recorded by its own protocol row and by an ERROR row) is
built by hand and says so.

How a check is counted (pinned by the ``twice`` tests): one count per (sensor, protocol, host,
area). ``area`` is the ``service_detail`` for AD CS (each failed area of one directory is its own
check) and empty for the other five (a target is one check, however many of its rows carry the
error). An ERROR row of a (sensor, protocol, host) that already has a failed protocol row is the
same failure and is not added.

Names are read as ``finding_derivation.<name>`` inside the tests so that, before the change, the
file collects and fails on an attribute error, not on an import error.
"""
from __future__ import annotations

import ast
import json
import logging
import pathlib
import re
from datetime import datetime, timedelta

import pytest

import run_scan
from quirk.dashboard.api import finding_derivation
from quirk.dashboard.api import schemas
from quirk.dashboard.api.finding_derivation import _derive_identity_findings, derive_dashboard_finding_items
from quirk.models import CryptoEndpoint
from quirk.scanner import dnssec_scanner
from quirk.scanner import kerberos_scanner as K
from quirk.scanner.target_outcome import TargetOutcomes
from tests.fixtures import divergence_rows as drows

NOW = datetime(2026, 12, 28)
LOG = logging.getLogger("t279_03")
LDAP = {"ldap_status": "skipped", "ldap_error": "not probed (test)", "default_naming_context": ""}
CARD_ORDER = ["KERBEROS", "SAML", "JWT", "DNSSEC", "SMIME", "ADCS"]
FAM = drows.FAMILY_ROWS


def _fn():
    return finding_derivation.derive_identity_check_states


def _counts(rows):
    out = _fn()(list(rows))
    return {s.protocol: s.incomplete_count for s in out}


def _krows(kind, **kw):
    res = K._KdcResult(kind=kind, **kw)
    return K._rows_for_result("kdc.example", "EXAMPLE.COM", res, 3, LOG, "probe@EXAMPLE.COM", NOW,
                              lambda *a, **k: None, ldap_result=dict(LDAP))


def _classified(label, outcomes_spec):
    """Rows the real classifier appends to ``error_endpoints`` for a phase with these targets.

    ``outcomes_spec``: list of (target, kind-or-None, detail); None means the target answered.
    """
    o = TargetOutcomes([t for t, _k, _d in outcomes_spec])
    for target, kind, detail in outcomes_spec:
        if kind is None:
            o.answered(target)
        else:
            o.record(target, kind, detail)
    eps: list = []
    pr = run_scan._PhaseRecorder()
    run_scan._classify_connector_outcomes(label, o, [], eps, pr)
    return eps, pr


# ---------------------------------------------------------------------------
# the field and its shape
# ---------------------------------------------------------------------------

def test_schema_item_carries_only_a_protocol_and_a_count():
    item = schemas.IdentityCheckState(protocol="KERBEROS", incomplete_count=2)
    assert set(item.model_dump()) == {"protocol", "incomplete_count"}
    assert schemas.ScanLatestResponse.model_fields["identity_checks"].default == []


# ---------------------------------------------------------------------------
# KERBEROS: rows whose encryption types were not read (D-17)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("kind,kw", [
    ("preauth_no_etypes", {}),
    ("principal_unknown", {}),
    ("unrecognised_reply", {"exc": ValueError("reply is not a KRB_ERROR")}),
    ("krb_error", {"exc": ValueError("KDC_ERR_WRONG_REALM")}),
    ("unreachable", {"tcp_error": OSError("connection refused")}),
    ("unreachable", {}),
    ("not_built", {"exc": ValueError("invalid target")}),
])
def test_kerberos_rows_not_read_count_once(kind, kw):
    rows = _krows(kind, **kw)
    assert _counts(rows) == {"KERBEROS": 1}


def test_kerberos_no_scan_error_groups_are_counted_from_the_detail():
    """The two groups the plan 01 measurement named: with and without a scan_error."""
    no_error = [_krows("preauth_no_etypes")[0], _krows("principal_unknown")[0], _krows("unreachable")[0]]
    assert all(not r.scan_error for r in no_error)
    assert _counts(no_error) == {"KERBEROS": 1}  # one host, three rows: one target, one check
    with_error = _krows("unrecognised_reply", exc=ValueError("x")) + _krows("krb_error", exc=ValueError("y"))
    assert all(r.scan_error for r in with_error)
    assert _counts(with_error) == {"KERBEROS": 1}


def test_kerberos_realm_unknown_and_kdc_no_reply_rows_count():
    assert _counts([K._realm_unknown_row("10.0.0.9", NOW, ["a"], dict(LDAP))]) == {"KERBEROS": 1}
    assert _counts([K._kdc_no_reply_row("10.0.0.9", NOW, ["a"], dict(LDAP))]) == {"KERBEROS": 1}


def test_kerberos_two_targets_are_two_checks():
    a = _krows("principal_unknown")
    b = K._rows_for_result("kdc2.example", "EXAMPLE.COM", K._KdcResult(kind="principal_unknown"), 3, LOG,
                           "probe@EXAMPLE.COM", NOW, lambda *a_, **k: None, ldap_result=dict(LDAP))
    assert _counts(a + b) == {"KERBEROS": 2}


def test_kerberos_results_are_not_failures():
    """kerberos-no-preauth and etype rows are results (a read of the KDC), not a check that failed."""
    nopre = _krows("etypes", etypes=[])
    assert [r.service_detail for r in nopre] == ["kerberos-no-preauth"]
    etypes = _krows("etypes", etypes=[18, 23])
    assert _counts(nopre + etypes) == {}


def test_kerberos_every_service_detail_literal_is_decided():
    """Run-time harvest of the scanner source: a new ``kerberos-...`` detail must be either a
    check not completed or a named result, so a written list of details cannot drift."""
    src = pathlib.Path(K.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    literals = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "service_detail":
            v = node.value
            if isinstance(v, ast.Constant) and isinstance(v.value, str) and v.value.startswith("kerberos-"):
                literals.add(v.value)
    assert literals, "the harvest found nothing: the scanner changed shape"
    results = {"kerberos-no-preauth"}
    for lit in sorted(literals):
        row = CryptoEndpoint(host="h.example", port=88, protocol="KERBEROS", service_detail=lit)
        if lit in results:
            assert _counts([row]) == {}, lit
        else:
            assert _counts([row]) == {"KERBEROS": 1}, lit


# ---------------------------------------------------------------------------
# SAML and JWT: per-target ERROR rows (D-17, D-32)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("label,proto", [("saml_scanner", "SAML"), ("jwt_scanner", "JWT")])
def test_saml_jwt_failed_target_of_a_running_phase_counts_for_its_protocol(label, proto):
    eps, pr = _classified(label, [("https://a.example/x", None, ""), ("https://b.example/x", "unreachable", "timed out")])
    assert [e.protocol for e in eps] == ["ERROR"]
    assert pr._pending_reason is None  # the phase ran
    assert _counts(eps) == {proto: 1}


@pytest.mark.parametrize("label,proto", [("saml_scanner", "SAML"), ("jwt_scanner", "JWT")])
def test_saml_jwt_three_failed_targets_are_three_checks(label, proto):
    eps, _pr = _classified(label, [
        ("https://ok.example/x", None, ""),
        ("https://b.example/x", "unreachable", "timed out"),
        ("https://c.example/x", "auth_failed", "401"),
        ("https://d.example/x", "unexpected_response", "html"),
    ])
    assert _counts(eps) == {proto: 3}


@pytest.mark.parametrize("label,proto", [("saml_scanner", "SAML"), ("jwt_scanner", "JWT")])
def test_saml_jwt_one_refused_target_of_a_phase_that_ran_counts_as_one_check(label, proto):
    """D-31/D-33: a single refused target of a phase that ran is one check not completed."""
    eps, _pr = _classified(label, [("https://ok.example/x", None, ""), ("https://b.example/x", "refused", "loopback")])
    assert _counts(eps) == {proto: 1}
    eps, _pr = _classified(label, [("https://ok.example/x", None, ""), ("bad entry", "invalid_config", "not a URL")])
    assert [e.scan_error_category for e in eps] == ["invalid_input"]
    assert _counts(eps) == {proto: 1}


@pytest.mark.parametrize("label", ["saml_scanner", "jwt_scanner"])
def test_saml_jwt_a_phase_nobody_answered_leaves_only_an_advisory_and_counts_nothing(label):
    eps, pr = _classified(label, [("https://a.example/x", "unreachable", "t"), ("https://b.example/x", "unreachable", "t")])
    assert pr._pending_reason == "failed"
    assert {e.protocol for e in eps} == {"ADVISORY"}
    assert _counts(eps) == {}


@pytest.mark.parametrize("label", ["saml_scanner", "jwt_scanner"])
def test_saml_jwt_a_phase_refused_as_a_whole_counts_nothing(label):
    """D-31: refused for its configuration is Skipped with its reason, not a count."""
    eps, pr = _classified(label, [("https://a.example/x", "refused", "loopback")])
    assert pr._pending_reason == "internal-target-refused"
    assert _counts(eps) == {}


def test_saml_jwt_healthy_rows_count_nothing():
    for fam in ("saml", "saml_weak_encryption", "saml_sha1", "saml_oidc_rs256", "jwks_alg_none",
                "jwks_rsa_1024", "jwks_verify_disabled"):
        assert _counts(FAM[fam]()) == {}, fam


# ---------------------------------------------------------------------------
# DNSSEC, SMIME, ADCS
# ---------------------------------------------------------------------------

def test_dnssec_not_checked_row_from_the_real_builder_counts():
    row = dnssec_scanner._not_checked_row(
        "zone.example", 53, {"zone": "zone.example"},
        [{"check": "ds-chain", "reason": "timed out"}], NOW)
    assert row.scan_error
    assert _counts([row]) == {"DNSSEC": 1}


def test_dnssec_fixture_families_with_errors_count_and_healthy_do_not():
    assert _counts(FAM["dnssec_scan_error"]()) == {"DNSSEC": 1}
    # a zone with a checked result row and a not-checked row: one zone, one check
    assert _counts(FAM["dnssec_not_checked"]()) == {"DNSSEC": 1}
    for fam in ("dnssec_none", "dnssec_nsec", "dnssec_rsasha1", "dnssec_rsasha256", "dnssec_ds_mismatch"):
        assert _counts(FAM[fam]()) == {}, fam


def test_dnssec_per_target_error_row_counts_for_dnssec():
    eps, _pr = _classified("dnssec_scanner", [("zone.example", None, ""), ("other.example", "unreachable", "no ns")])
    assert _counts(eps) == {"DNSSEC": 1}


def test_smime_unreachable_and_per_target_error_rows_count():
    assert _counts(FAM["smime_scan_error"]()) == {"SMIME": 1}
    eps, _pr = _classified("smime_scanner", [("ok.example", None, ""), ("ldap.example", "auth_failed", "bind rejected")])
    assert _counts(eps) == {"SMIME": 1}
    for fam in ("smime_rsa_1024", "smime_expired_only", "smime_ec256_healthy", "smime_two_attrs_same_serial"):
        assert _counts(FAM[fam]()) == {}, fam


def test_adcs_each_failed_area_of_one_directory_is_its_own_check():
    assert _counts(FAM["adcs_scan_error"]()) == {"ADCS": 1}
    assert _counts(FAM["adcs_two_errored_rows"]()) == {"ADCS": 2}
    assert _counts(FAM["adcs_two_cas_not_assessed"]()) == {"ADCS": 2}
    assert _counts(FAM["adcs_ca_not_assessed"]()) == {"ADCS": 1}
    assert _counts(FAM["adcs_schema_gap"]()) == {"ADCS": 1}
    assert _counts(FAM["adcs_container_not_found"]()) == {"ADCS": 1}


def test_adcs_coverage_gap_rows_are_not_failed_checks():
    """A healthy AD CS scan always carries four coverage-gap rows; they have no scan_error."""
    rows = FAM["adcs_coverage_gap"]()
    assert len(rows) == 4 and not any(r.scan_error for r in rows)
    assert _counts(rows) == {}
    mixed = rows + FAM["adcs_scan_error"]()
    assert _counts(mixed) == {"ADCS": 1}


# ---------------------------------------------------------------------------
# healthy, advisory, crashed, twice
# ---------------------------------------------------------------------------

def test_healthy_targets_of_all_six_protocols_give_an_empty_list():
    rows = []
    for fam in ("kerberos_rc4", "kerberos_aes256_only", "kerberos_mixed", "dnssec_nsec", "dnssec_rsasha256",
                "saml", "saml_sha1", "jwks_rsa_1024", "smime_rsa_1024", "smime_ec256_healthy",
                "adcs_esc1", "adcs_ca_weak_sig", "adcs_coverage_gap"):
        rows += FAM[fam]()
    assert {r.protocol for r in rows} == set(CARD_ORDER)
    assert _fn()(rows) == []


def test_healthy_every_fixture_family_without_a_failure_fact_is_empty():
    for name, build in FAM.items():
        rows = build()
        has_fact = any(
            getattr(r, "scan_error", None) or
            (r.protocol == "KERBEROS" and (r.service_detail or "").startswith(("kerberos-etypes-unavailable", "kerberos-unreachable")))
            for r in rows
        )
        if not has_fact:
            assert _fn()(rows) == [], name


def test_advisory_rows_never_count():
    """D-33: an ADVISORY row, whatever its category or text, is not a check that failed.

    The reason is D-33, not that an ADVISORY describes a phase that did not run (that is untrue
    for the SAML internal-target and the JWKS advisories)."""
    rows = []
    for name, build in FAM.items():
        if name.startswith("advisory_"):
            rows += build()
    assert rows and {r.protocol for r in rows} == {"ADVISORY"}
    assert _counts(rows) == {}
    for scanner in ("saml_scanner", "kerberos_scanner", "adcs_scanner"):
        rows.append(CryptoEndpoint(host=scanner, port=0, protocol="ADVISORY", scan_error="x",
                                   scan_error_category="targets_unreachable"))
    rows += FAM["jwks_verify_disabled"]()
    assert _counts(rows) == {}


def test_advisory_missing_extra_row_from_the_real_emitter_is_not_counted(capsys):
    eps: list = []
    run_scan._emit_missing_extra_advisory("saml_scanner", "saml", eps)
    capsys.readouterr()
    assert eps and eps[0].protocol == "ADVISORY"
    assert _counts(eps) == {}


@pytest.mark.parametrize("phase,label,proto", [
    ("kerberos_scanning", "kerberos_scanner", "KERBEROS"),
    ("saml_scanning", "saml_scanner", "SAML"),
    ("jwt_scanning", "jwt_scanner", "JWT"),
    ("dnssec_scanning", "dnssec_scanner", "DNSSEC"),
    ("smime_scanning", "smime_scanner", "SMIME"),
    ("adcs_scanning", "adcs_scanner", "ADCS"),
])
def test_crashed_phase_counts_for_its_protocol(phase, label, proto):
    """A phase that raised is stored by ``_wrapped_phase`` as ERROR with host = the scanner label."""
    stats = {"phase_records": run_scan._PhaseRecorder(), "timings_sec": {}}
    eps: list = []

    def boom():
        raise RuntimeError("boom")

    run_scan._wrapped_phase(stats, phase, label, boom, eps, logging.getLogger("t279_03_crash"))
    assert [e.protocol for e in eps] == ["ERROR"] and eps[0].host == label
    assert _counts(eps) == {proto: 1}


def test_crashed_phase_of_a_scanner_outside_the_six_counts_for_none():
    stats = {"phase_records": run_scan._PhaseRecorder(), "timings_sec": {}}
    eps: list = []

    def boom():
        raise RuntimeError("boom")

    for label in ("tls_scanner", "container_scanner", "aws_connector"):
        run_scan._wrapped_phase(stats, "x", label, boom, eps, logging.getLogger("t279_03_crash"))
    assert len(eps) == 3
    assert _counts(eps) == {}


def test_twice_the_same_failure_of_one_target_stored_twice_is_one():
    """NO scanner path writes this pair today: the rows are built by hand to pin the rule.

    A target recorded by its own protocol row and by an ERROR row (same sensor, protocol, host)
    is one check."""
    own = CryptoEndpoint(host="dc1.example", port=88, protocol="KERBEROS", service_detail="kerberos-unreachable",
                         scan_error="connection refused", scan_error_category="exception")
    err = CryptoEndpoint(host="dc1.example", port=0, protocol="ERROR",
                         scan_error="kerberos_scanner: unreachable: connection refused",
                         scan_error_category="target_unanswered")
    assert _counts([own, err]) == {"KERBEROS": 1}
    assert _counts([err, own]) == {"KERBEROS": 1}
    # the ERROR row alone is still one
    assert _counts([err]) == {"KERBEROS": 1}
    # the same protocol row stored twice is one
    assert _counts([own, own]) == {"KERBEROS": 1}


def test_twice_adcs_pair_and_area_rules():
    area = CryptoEndpoint(host="ca.example", port=389, protocol="ADCS", service_detail="adcs-unreachable|base=A",
                          scan_error="x", scan_error_category="exception")
    area_again = CryptoEndpoint(host="ca.example", port=389, protocol="ADCS", service_detail="adcs-unreachable|base=A",
                                scan_error="x", scan_error_category="exception")
    other = CryptoEndpoint(host="ca.example", port=389, protocol="ADCS", service_detail="adcs-unreachable|base=B",
                           scan_error="x", scan_error_category="exception")
    err = CryptoEndpoint(host="ca.example", port=0, protocol="ERROR", scan_error="adcs_scanner: unreachable: x",
                         scan_error_category="target_unanswered")
    assert _counts([area, area_again]) == {"ADCS": 1}
    assert _counts([area, other]) == {"ADCS": 2}
    assert _counts([area, other, err]) == {"ADCS": 2}  # the ERROR row of a failed host adds nothing


def test_twice_two_sensors_are_two_checks():
    a = CryptoEndpoint(host="dc1.example", port=88, protocol="KERBEROS", service_detail="kerberos-unreachable",
                       scan_error="x", scan_error_category="exception", sensor_id="s1")
    b = CryptoEndpoint(host="dc1.example", port=88, protocol="KERBEROS", service_detail="kerberos-unreachable",
                       scan_error="x", scan_error_category="exception", sensor_id="s2")
    assert _counts([a, b]) == {"KERBEROS": 2}


def test_card_order_and_only_nonzero_protocols():
    rows = (FAM["adcs_scan_error"]() + FAM["smime_scan_error"]() + FAM["kerberos_scan_error"]()
            + FAM["dnssec_scan_error"]() + FAM["saml"]())
    out = _fn()(rows)
    assert [s.protocol for s in out] == ["KERBEROS", "DNSSEC", "SMIME", "ADCS"]
    assert all(s.incomplete_count >= 1 for s in out)


def test_function_never_touches_findings_or_rows():
    rows = (FAM["kerberos_scan_error"]() + FAM["adcs_scan_error"]() + FAM["adcs_coverage_gap"]()
            + FAM["dnssec_not_checked"]() + FAM["smime_scan_error"]())
    before_f = [i.model_dump() for i in derive_dashboard_finding_items(list(rows))]
    before_i = [i.model_dump() for i in _derive_identity_findings(list(rows))]
    before_rows = [(r.protocol, r.host, r.scan_error, r.service_detail) for r in rows]
    assert _fn()(list(rows))
    assert [i.model_dump() for i in derive_dashboard_finding_items(list(rows))] == before_f
    assert [i.model_dump() for i in _derive_identity_findings(list(rows))] == before_i
    assert [(r.protocol, r.host, r.scan_error, r.service_detail) for r in rows] == before_rows


def test_hostile_row_text_is_never_echoed():
    """T-279-06: counts and fixed protocol names only, whatever the row text says."""
    secret = "password=hunter2 <script>alert(1)</script>"
    rows = [
        CryptoEndpoint(host=secret, port=88, protocol="KERBEROS", service_detail=secret, scan_error=secret),
        CryptoEndpoint(host=secret, port=0, protocol="ERROR", scan_error="saml_scanner: " + secret),
        CryptoEndpoint(host="jwt_scanner", port=0, protocol="ERROR", scan_error=secret),
        CryptoEndpoint(host=secret, port=389, protocol="ADCS", service_detail=secret, scan_error=secret),
        CryptoEndpoint(host=secret, port=0, protocol=secret, scan_error=secret),
        CryptoEndpoint(host=secret, port=0, protocol="ERROR", scan_error=secret),
    ]
    out = _fn()(rows)
    dumped = json.dumps([s.model_dump() for s in out])
    assert "hunter2" not in dumped and "script" not in dumped
    assert {s.protocol for s in out} <= set(CARD_ORDER)
    assert {s.protocol: s.incomplete_count for s in out} == {"KERBEROS": 1, "SAML": 1, "JWT": 1, "ADCS": 1}
    for s in out:
        assert type(s.incomplete_count) is int


# ---------------------------------------------------------------------------
# through the API: segment filter, pushed rows, merged union, resumed scan
# ---------------------------------------------------------------------------

def _seed(client, rows):
    from sqlalchemy.orm import sessionmaker

    S = sessionmaker(bind=client.quirk_engine, autoflush=False, autocommit=False)
    with S() as s:
        s.add_all(rows)
        s.commit()


def _tls(host="10.0.0.5", **kw):
    base = dict(host=host, port=443, protocol="TLS", tls_version="TLSv1.3", scanned_at=NOW)
    base.update(kw)
    return CryptoEndpoint(**base)


def _stamp(rows, **kw):
    for r in rows:
        for k, v in kw.items():
            setattr(r, k, v)
        if r.scanned_at is None:
            r.scanned_at = NOW
    return rows


def test_api_field_is_present_and_empty_for_a_healthy_estate(dashboard_client):
    _seed(dashboard_client, [_tls(scan_run_id="r1")] + _stamp(FAM["kerberos_rc4"](), scan_run_id="r1"))
    body = dashboard_client.get("/api/scan/latest").json()
    assert body["identity_checks"] == []


def test_api_field_counts_failed_checks_and_leaves_findings_alone(dashboard_client):
    rows = _stamp(FAM["adcs_two_errored_rows"]() + FAM["kerberos_scan_error"]() + FAM["adcs_coverage_gap"](), scan_run_id="r1")
    _seed(dashboard_client, [_tls(scan_run_id="r1")] + rows)
    body = dashboard_client.get("/api/scan/latest").json()
    assert body["identity_checks"] == [
        {"protocol": "KERBEROS", "incomplete_count": 1},
        {"protocol": "ADCS", "incomplete_count": 2},
    ]
    # nothing was added to the finding lists: they are what the derivers give
    expect_f = [f.model_dump(mode="json") for f in derive_dashboard_finding_items(
        [_tls()] + FAM["adcs_two_errored_rows"]() + FAM["kerberos_scan_error"]() + FAM["adcs_coverage_gap"]())]
    assert body["meta"]["total_findings"] == len(body["findings"]) == len(expect_f)
    assert all(set(i) >= {"protocol", "severity", "title"} for i in body["identity_findings"])
    assert "incomplete_count" not in json.dumps(body["findings"] + body["identity_findings"])


def test_segment_filter_narrows_identity_checks_to_the_segment(dashboard_client):
    a = _stamp(FAM["kerberos_scan_error"]() + FAM["adcs_scan_error"](), scan_run_id="r1", segment="dmz")
    b = _stamp(FAM["smime_scan_error"]() + FAM["kerberos_rc4"](), scan_run_id="r1", segment="lan")
    _seed(dashboard_client, [_tls(scan_run_id="r1", segment="dmz")] + a + b)
    allv = dashboard_client.get("/api/scan/latest").json()["identity_checks"]
    dmz = dashboard_client.get("/api/scan/latest", params={"segment": "dmz"}).json()["identity_checks"]
    lan = dashboard_client.get("/api/scan/latest", params={"segment": "lan"}).json()["identity_checks"]
    assert {c["protocol"] for c in allv} == {"KERBEROS", "SMIME", "ADCS"}
    assert dmz == [{"protocol": "KERBEROS", "incomplete_count": 1}, {"protocol": "ADCS", "incomplete_count": 1}]
    assert lan == [{"protocol": "SMIME", "incomplete_count": 1}]


def test_pushed_rows_count_and_never_echo_their_text(dashboard_client):
    """Sensor-pushed rows: scan_run_id NULL, sensor_id and push_payload_id set, hostile text."""
    secret = "password=hunter2 <img src=x onerror=alert(1)>"
    rows = _stamp([
        CryptoEndpoint(host="dc.example", port=88, protocol="KERBEROS", service_detail="kerberos-etypes-unavailable-principal-unknown"),
        CryptoEndpoint(host="https://idp.example/x", port=0, protocol="ERROR", scan_error="saml_scanner: unreachable: " + secret),
        CryptoEndpoint(host=secret, port=389, protocol="ADCS", service_detail=secret, scan_error=secret, scan_error_category="exception"),
    ], sensor_id="sensor-1", push_payload_id="p1", segment="edge")
    _seed(dashboard_client, [_tls(sensor_id="sensor-1", push_payload_id="p1", segment="edge")] + rows)
    resp = dashboard_client.get("/api/scan/latest")
    assert resp.status_code == 200
    checks = resp.json()["identity_checks"]
    assert checks == [
        {"protocol": "KERBEROS", "incomplete_count": 1},
        {"protocol": "SAML", "incomplete_count": 1},
        {"protocol": "ADCS", "incomplete_count": 1},
    ]
    assert "hunter2" not in json.dumps(checks)
    assert resp.json()["coverage"] is None  # a pushed scan has no phase record: the count is the only fact


def test_merged_union_counts_per_sensor_and_the_merge_route_does_not_carry_the_field(dashboard_client):
    """The merged view (quirk.merge.scan._assemble_union over the latest push of each sensor)."""
    from sqlalchemy.orm import sessionmaker

    from quirk.merge.scan import _assemble_union

    k1 = _stamp(FAM["kerberos_scan_error"](), sensor_id="s1", push_payload_id="p1", segment="a")
    k2 = _stamp(FAM["kerberos_scan_error"](), sensor_id="s2", push_payload_id="p2", segment="b")
    from quirk.models import Sensor, SensorPush

    pushes = [Sensor(sensor_id="s1", segment="a", enrolled_at=NOW, expected_cadence_minutes=60),
              Sensor(sensor_id="s2", segment="b", enrolled_at=NOW, expected_cadence_minutes=60),
              SensorPush(payload_id="p1", sensor_id="s1", received_at=NOW, scanned_at=NOW),
              SensorPush(payload_id="p2", sensor_id="s2", received_at=NOW, scanned_at=NOW)]
    _seed(dashboard_client, k1 + k2 + [_tls(sensor_id="s1", push_payload_id="p1", segment="a")] + pushes)
    S = sessionmaker(bind=dashboard_client.quirk_engine, autoflush=False, autocommit=False)
    with S() as s:
        try:
            union = _assemble_union(s)
        except Exception as exc:  # pragma: no cover - reported, not hidden
            pytest.fail("could not assemble the union: %r" % (exc,))
    assert _counts(union) == {"KERBEROS": 2}
    body = dashboard_client.get("/api/merge/latest").json()
    assert "identity_checks" not in json.dumps(body)


def test_resumed_scan_rows_of_both_runs_count_once_each(dashboard_client):
    """A resumed scan keeps its scan_run_id: rows of the prior run and of the resumed run are one scan.

    The identity stage is skipped on resume, so the prior run's rows are the only ones; a row seen
    twice (restored and re-stored) is one check."""
    prior = _stamp(FAM["kerberos_scan_error"]() + FAM["adcs_scan_error"](), scan_run_id="r-resumed")
    again = _stamp(FAM["kerberos_scan_error"](), scan_run_id="r-resumed")
    for r in again:
        r.scanned_at = NOW + timedelta(hours=26)
    # the same target and failure, restored under the resumed run
    _seed(dashboard_client, [_tls(scan_run_id="r-resumed", scanned_at=NOW + timedelta(hours=26))] + prior + again)
    body = dashboard_client.get("/api/scan/latest").json()
    assert body["identity_checks"] == [
        {"protocol": "KERBEROS", "incomplete_count": 1},
        {"protocol": "ADCS", "incomplete_count": 1},
    ]


def test_old_payload_without_the_field_is_still_valid_for_the_model():
    base = schemas.ScanLatestResponse.model_fields
    assert not base["identity_checks"].is_required()
