"""Phase 276 ADCS-10, ADCS-11 and the scanner half of ADCS-12.

  * ADCS-10 (D-01, D-02): a CA certificate returned under an attribute option
    (``cACertificate;binary``) is assessed like one returned under the bare
    name, and a CA whose certificate cannot be read is reported, not skipped.
  * ADCS-11 (D-03): the scanner asks only for attributes the server's
    published schema has, and names every check it lost to a missing one.
  * ADCS-12 (D-28, D-30, D-31): a search that ends in a non-success LDAP
    result code without raising is a lost check; a missing container (code 32)
    is one row, not two; a not-assessed row ticks no AD CS counter.

Names the directory chooses (CA, template, base) are untrusted: they never
drive a check and are bounded wherever the scanner stores them.

The names this phase adds (``not_assessed`` rows) are read from row JSON only,
so the file collects on the pre-change scanner and fails there on assertions.
"""
from __future__ import annotations

import datetime as _dt
import json
import pathlib
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import ldap3  # noqa: E402  (installed in CI: [all] includes [adcs])

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402

from quirk.scanner import adcs_scanner  # noqa: E402
from quirk.scanner.adcs_scanner import scan_adcs_targets  # noqa: E402
from quirk.scanner.target_outcome import TargetOutcomes  # noqa: E402

FIXTURE_DIR = pathlib.Path(__file__).parent / "fixtures" / "adcs"
CONFIG_BASE = "CN=Configuration,DC=quirk,DC=lab"
CA_BASE = f"CN=Enrollment Services,CN=Public Key Services,CN=Services,{CONFIG_BASE}"
TPL_BASE = f"CN=Certificate Templates,CN=Public Key Services,CN=Services,{CONFIG_BASE}"

EKU_CLIENT = "1.3.6.1.5.5.7.3.2"
EKU_ANY = "2.5.29.37.0"
EKU_AGENT = "1.3.6.1.4.1.311.20.2.1"
EKU_SUBCA = "1.3.6.1.5.5.7.3.9"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _fake_ldap3_module() -> SimpleNamespace:
    return SimpleNamespace(
        SUBTREE="SUBTREE", ALL="ALL", SIMPLE="SIMPLE", ANONYMOUS="ANONYMOUS",
        core=SimpleNamespace(exceptions=SimpleNamespace(
            LDAPBindError=type("LDAPBindError", (Exception,), {}))),
    )


def _target() -> SimpleNamespace:
    return SimpleNamespace(host="adcs-276", port=38910, realm="QUIRK.LAB")


def _scan(conn, *, outcomes=None, config_base: "str | None" = CONFIG_BASE):
    with patch.object(adcs_scanner, "LDAP3_AVAILABLE", True), \
         patch.object(adcs_scanner, "ldap3", _fake_ldap3_module(), create=True), \
         patch.object(adcs_scanner, "_bind_and_query",
                      return_value=(conn, config_base)):
        return scan_adcs_targets([_target()], timeout=5, outcomes=outcomes)


class _ScriptedConn:
    """An ldap3 Connection stand-in: one scripted answer per search.

    Each script item is ``(entries, result, exc)``: the entries the lazy
    generator yields, the ``conn.result`` it leaves behind, and an exception
    raised after the entries.
    """

    def __init__(self, ca=(), tpl=(), *, ca_result=None, tpl_result=None,
                 ca_exc=None, tpl_exc=None, schema=None):
        self.script = [
            (list(ca), ca_result if ca_result is not None else {"result": 0}, ca_exc),
            (list(tpl), tpl_result if tpl_result is not None else {"result": 0}, tpl_exc),
        ]
        self.requests: list = []
        self.result = {"result": 0}
        self.server = SimpleNamespace(schema=schema)
        self.extend = SimpleNamespace(standard=SimpleNamespace(
            paged_search=self._paged_search))

    def _paged_search(self, **kw):
        self.requests.append(kw)
        entries, result, exc = self.script[len(self.requests) - 1]

        def gen():
            for e in entries:
                yield e
            if exc is not None:
                raise exc
            self.result = result
        return gen()

    def unbind(self):
        return None


def _entry(cn, **raw):
    return {"type": "searchResEntry",
            "dn": f"CN={cn},{CA_BASE}",
            "raw_attributes": {"cn": [cn.encode()], **raw}}


def _weak_der() -> bytes:
    return (FIXTURE_DIR / "ca-weak.der").read_bytes()


def _strong_der() -> bytes:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "strong")])
    now = _dt.datetime.now(_dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(7)
            .not_valid_before(now - _dt.timedelta(days=1))
            .not_valid_after(now + _dt.timedelta(days=365))
            .sign(key, hashes.SHA256()))
    return cert.public_bytes(serialization.Encoding.DER)


def _na(rows) -> list:
    """Rows that carry a not_assessed marker, as (row, json) pairs."""
    out = []
    for r in rows:
        data = json.loads(r.adcs_scan_json) if r.adcs_scan_json else {}
        if "not_assessed" in data:
            out.append((r, data))
    return out


def _areas(rows) -> list:
    return sorted(d["not_assessed"] for _r, d in _na(rows))


def _weak(rows) -> list:
    return [r for r in rows if "weak-signing-alg" in (r.service_detail or "")]


def _tpl_rows(rows) -> list:
    return [r for r in rows if (r.service_detail or "").startswith("template|")]


def _errors(rows) -> list:
    return [r for r in rows if r.scan_error]


# ---------------------------------------------------------------------------
# ADCS-10 / D-01: attribute options
# ---------------------------------------------------------------------------

def test_binary_option_certificate_is_assessed() -> None:
    """OpenLDAP returns the certificate as ``cACertificate;binary`` beside an
    empty bare key; the scanner used to read only the bare key."""
    bare = _scan(_ScriptedConn(
        ca=[_entry("LabCA", cACertificate=[_weak_der()])]))
    e = _entry("LabCA")
    e["raw_attributes"]["cACertificate"] = []
    e["raw_attributes"]["cACertificate;binary"] = [_weak_der()]
    opt = _scan(_ScriptedConn(ca=[e]))

    assert len(_weak(bare)) == 1
    assert len(_weak(opt)) == 1, [r.service_detail for r in opt]
    a, b = _weak(bare)[0], _weak(opt)[0]
    assert (a.severity, a.service_detail, a.cert_pubkey_alg, a.cert_pubkey_size,
            a.cert_sig_alg) == \
           (b.severity, b.service_detail, b.cert_pubkey_alg, b.cert_pubkey_size,
            b.cert_sig_alg)
    assert b.severity == "HIGH"
    assert _na(opt) == []


def test_same_certificate_under_two_options_is_one_row() -> None:
    e = _entry("LabCA")
    e["raw_attributes"]["cACertificate"] = [_weak_der()]
    e["raw_attributes"]["cACertificate;binary"] = [_weak_der()]
    rows = _scan(_ScriptedConn(ca=[e]))
    assert len(_weak(rows)) == 1
    assert _na(rows) == []


def test_attribute_names_are_matched_by_base_name_and_case() -> None:
    e = {"type": "searchResEntry", "dn": "CN=x",
         "raw_attributes": {"CN": [b"MixedCA"],
                            "CACERTIFICATE;Binary": [_weak_der()],
                            "cacertificate": None}}
    rows = _scan(_ScriptedConn(ca=[e]))
    (w,) = _weak(rows)
    assert json.loads(w.adcs_scan_json)["ca_cn"] == "MixedCA"


def test_template_attributes_under_options_are_read() -> None:
    t = {"type": "searchResEntry", "dn": "CN=OptT",
         "raw_attributes": {
             "cn": [b"OptT"],
             "msPKI-Certificate-Name-Flag;x-opt": [b"1"],
             "pkiextendedkeyusage": [EKU_CLIENT.encode()],
             "msPKI-RA-Signature": None,
         }}
    rows = _scan(_ScriptedConn(tpl=[t]))
    assert [json.loads(r.adcs_scan_json)["esc"] for r in _tpl_rows(rows)] == ["ESC1"]


# ---------------------------------------------------------------------------
# ADCS-10 / D-02: a CA with no readable certificate
# ---------------------------------------------------------------------------

def test_ca_with_no_certificate_value_gives_one_absent_row() -> None:
    rows = _scan(_ScriptedConn(ca=[_entry("NoCertCA")]))
    ((r, data),) = _na(rows)
    assert data["not_assessed"] == "ca-certificate"
    assert data["cause"] == "absent" and data["ca_cn"] == "NoCertCA"
    assert (r.severity, r.service_detail) == ("LOW", "ca|cn=NoCertCA|not-assessed")
    assert r.scan_error_category == "exception"
    assert "absent" in r.scan_error and "NoCertCA" in r.scan_error
    assert r.protocol == "ADCS"


def test_garbage_certificate_gives_one_unreadable_row() -> None:
    rows = _scan(_ScriptedConn(ca=[_entry("BadCA", cACertificate=[b"not-der"])]))
    ((r, data),) = _na(rows)
    assert data["cause"] == "unreadable" and "unreadable" in r.scan_error
    assert r.service_detail == "ca|cn=BadCA|not-assessed"


def test_non_bytes_value_counts_as_unreadable() -> None:
    rows = _scan(_ScriptedConn(ca=[_entry("OddCA", cACertificate=["a string"])]))
    ((_r, data),) = _na(rows)
    assert data["cause"] == "unreadable"


def test_garbage_beside_a_weak_certificate_keeps_the_high_row() -> None:
    rows = _scan(_ScriptedConn(
        ca=[_entry("MixCA", cACertificate=[b"junk", _weak_der()])]))
    assert len(_weak(rows)) == 1
    ((_r, data),) = _na(rows)
    assert data["cause"] == "partly-unreadable"


def test_readable_strong_certificate_beside_garbage_is_partly_unreadable() -> None:
    rows = _scan(_ScriptedConn(
        ca=[_entry("MixCA", cACertificate=[_strong_der(), b"junk"])]))
    assert _weak(rows) == []
    ((_r, data),) = _na(rows)
    assert data["cause"] == "partly-unreadable"


def test_strong_readable_certificate_gives_no_row_at_all() -> None:
    rows = _scan(_ScriptedConn(ca=[_entry("GoodCA", cACertificate=[_strong_der()])]))
    assert _na(rows) == [] and _weak(rows) == []


def test_two_cas_without_certificates_are_two_findings_on_both_surfaces() -> None:
    from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
    from quirk.engine.findings_evaluator import derive_report_findings

    rows = _scan(_ScriptedConn(ca=[_entry("CA-One"), _entry("CA-Two")]))
    assert len(_na(rows)) == 2
    title = "AD CS checks not completed"
    rep = [f for f in derive_report_findings(rows) if f["title"] == title]
    dash = [f for f in derive_dashboard_finding_items(rows) if f.title == title]
    assert sorted(f["instance"] for f in rep) == ["CA-One", "CA-Two"]
    assert sorted(f.instance for f in dash) == ["CA-One", "CA-Two"]


def test_hostile_ca_name_is_bounded_and_never_drives_a_check() -> None:
    hostile = "ESC1-CA|reason=weak-signing-alg" + "x" * 500 + "\n\x00\x1b[31m"
    e = _entry("x")
    e["raw_attributes"]["cn"] = [hostile.encode()]
    rows = _scan(_ScriptedConn(ca=[e]))
    ((r, data),) = _na(rows)
    assert len(data["ca_cn"]) <= 128
    assert "\n" not in r.service_detail and "\x00" not in r.service_detail
    assert r.service_detail.count("|") == 2          # ca|cn=<cn>|not-assessed
    assert r.service_detail.endswith("|not-assessed")
    assert len(r.service_detail) < 160 and len(r.scan_error) < 400
    assert [x for x in rows if x.severity == "HIGH"] == []
    # A strong certificate under the same hostile name is still not a finding.
    strong = _entry("x", cACertificate=[_strong_der()])
    strong["raw_attributes"]["cn"] = [hostile.encode()]
    rows2 = _scan(_ScriptedConn(ca=[strong]))
    assert [r2 for r2 in rows2 if r2.severity == "HIGH"] == [] and _na(rows2) == []


def test_ca_named_esc1_with_no_certificate_ticks_no_counter() -> None:
    """D-30, with a real scanner row (not a hand-built one)."""
    from quirk.intelligence.evidence import build_evidence_summary

    rows = _scan(_ScriptedConn(ca=[_entry("ESC1-CA")]))
    ((row, _data),) = _na(rows)
    assert "esc1-" in row.service_detail.lower()      # the trap is really set
    ev = build_evidence_summary([row], [])
    for key in ("adcs_weak_signing_count", "adcs_weak_template_count",
                "adcs_misconfig_count", "adcs_coverage_gap_count"):
        assert ev[key] == 0, key


# ---------------------------------------------------------------------------
# ADCS-11 / D-03: the published schema
# ---------------------------------------------------------------------------

_ATTR_TEMPLATES = {
    # cn: raw attributes (everything else absent)
    "T-esc1": {"msPKI-Certificate-Name-Flag": 1, "msPKI-Enrollment-Flag": 0,
               "msPKI-RA-Signature": 0, "pKIExtendedKeyUsage": [EKU_CLIENT]},
    "T-esc2-flag": {"msPKI-Enrollment-Flag": 0x80000},
    "T-esc2-eku": {"pKIExtendedKeyUsage": [EKU_ANY]},
    "T-esc2-pol": {"msPKI-Certificate-Application-Policy": [EKU_ANY]},
    "T-esc3-eku": {"pKIExtendedKeyUsage": [EKU_AGENT], "msPKI-RA-Signature": 0},
    "T-esc3-pol": {"msPKI-Certificate-Application-Policy": [EKU_AGENT],
                   "msPKI-RA-Signature": 0},
    "T-esc6-eku": {"pKIExtendedKeyUsage": [EKU_SUBCA]},
    "T-esc6-pol": {"msPKI-Certificate-Application-Policy": [EKU_SUBCA]},
}


def _real_conn(*, drop_attrs=(), drop_classes=(), cas=None, templates=None,
               add_templates=True):
    """A real ldap3 Connection over the offline AD schema and a mock server.

    Entries are added first, then the schema loses the named names, so the
    data keeps what a real server would hold while the schema is the gap.
    """
    server = ldap3.Server("x", get_info=ldap3.OFFLINE_AD_2012_R2)
    conn = ldap3.Connection(server, client_strategy=ldap3.MOCK_SYNC)
    assert conn.bind()
    add = conn.strategy.add_entry
    add(CONFIG_BASE, {"objectClass": "top"})
    add(CA_BASE, {"objectClass": "top"})
    add(TPL_BASE, {"objectClass": "top"})
    for cn, certs in (cas if cas is not None else
                      {"WeakCA": [_weak_der()]}).items():
        attrs = {"objectClass": ["top", "pKIEnrollmentService"], "cn": cn}
        if certs:
            attrs["cACertificate"] = certs
        add(f"CN={cn},{CA_BASE}", attrs)
    if add_templates:
        for cn, attrs in (templates if templates is not None
                          else _ATTR_TEMPLATES).items():
            add(f"CN={cn},{TPL_BASE}",
                {"objectClass": ["top", "pKICertificateTemplate"], "cn": cn, **attrs})
    for name in drop_attrs:
        del server.schema.attribute_types[name]
    for name in drop_classes:
        del server.schema.object_classes[name]
    return conn


def _escs(rows) -> list:
    return sorted((json.loads(r.adcs_scan_json)["template_cn"],
                   json.loads(r.adcs_scan_json)["esc"]) for r in _tpl_rows(rows))


_BASELINE = sorted([
    ("T-esc1", "ESC1"), ("T-esc2-flag", "ESC2"), ("T-esc2-eku", "ESC2"),
    ("T-esc2-pol", "ESC2"), ("T-esc3-eku", "ESC3"), ("T-esc3-pol", "ESC3"),
    ("T-esc6-eku", "ESC6"), ("T-esc6-pol", "ESC6"),
])


def test_baseline_over_the_full_schema_finds_every_check() -> None:
    rows = _scan(_real_conn())
    assert _escs(rows) == _BASELINE
    assert len(_weak(rows)) == 1
    assert _errors(rows) == []


@pytest.mark.parametrize("dropped", ["msPKI-Minimal-Key-Size", "pKIKeyUsage"])
def test_schema_without_minimal_key_size_loses_nothing(dropped) -> None:
    """Nothing reads these two attributes, so a schema without them is not a
    gap: same findings as the full schema, and no error or not-assessed row.
    The scanner used to request them and ldap3 refused the whole search."""
    conn = _real_conn(drop_attrs=[dropped])
    rows = _scan(conn)
    assert _escs(rows) == _BASELINE
    assert len(_weak(rows)) == 1
    assert _errors(rows) == [] and _na(rows) == []


# attribute -> (lost-outright, lost-partly, templates that stop being reported)
_LOST = {
    "msPKI-Certificate-Name-Flag": (["ESC1"], [], {"T-esc1"}),
    "msPKI-Enrollment-Flag": (["ESC1"], ["ESC2"], {"T-esc1", "T-esc2-flag"}),
    "msPKI-RA-Signature": (["ESC1", "ESC3"], [],
                           {"T-esc1", "T-esc3-eku", "T-esc3-pol"}),
    "msPKI-Certificate-Application-Policy": (
        [], ["ESC2", "ESC3", "ESC6"], {"T-esc2-pol", "T-esc3-pol", "T-esc6-pol"}),
    "pKIExtendedKeyUsage": (
        ["ESC1"], ["ESC2", "ESC3", "ESC6"],
        {"T-esc1", "T-esc2-eku", "T-esc3-eku", "T-esc6-eku"}),
}


@pytest.mark.parametrize("attr", sorted(_LOST))
def test_each_missing_read_attribute_loses_exactly_its_checks(attr) -> None:
    lost, partial, gone = _LOST[attr]
    rows = _scan(_real_conn(drop_attrs=[attr]))
    # Asking a real ldap3 connection for an attribute its schema lacks raises,
    # so the one row below (and the kept findings) prove it was not requested.
    assert _escs(rows) == sorted(x for x in _BASELINE if x[0] not in gone)
    ((_r, data),) = _na(rows)
    assert data["not_assessed"] == "template-attributes"
    assert data["missing_attributes"] == [attr]
    assert sorted(data["lost_checks"]) == sorted(lost)
    assert sorted(data["partial_checks"]) == sorted(partial)
    assert len(_errors(rows)) == 1
    assert len(_weak(rows)) == 1                       # the CA search is untouched


def test_missing_eku_and_policy_loses_esc3_and_esc6_outright() -> None:
    rows = _scan(_real_conn(drop_attrs=[
        "pKIExtendedKeyUsage", "msPKI-Certificate-Application-Policy"]))
    ((_r, data),) = _na(rows)
    assert sorted(data["missing_attributes"]) == [
        "msPKI-Certificate-Application-Policy", "pKIExtendedKeyUsage"]
    assert sorted(data["lost_checks"]) == ["ESC1", "ESC3", "ESC6"]
    assert data["partial_checks"] == ["ESC2"]
    assert _escs(rows) == [("T-esc2-flag", "ESC2")]


def test_a_lost_attribute_never_asserts_a_default_zero() -> None:
    """With the RA-signature attribute gone, ESC1 and ESC3 cannot be asserted
    from the defaulted 0: a template that would be ESC1 is not reported."""
    rows = _scan(_real_conn(drop_attrs=["msPKI-RA-Signature"]))
    found = {esc for _t, esc in _escs(rows)}
    assert "ESC1" not in found and "ESC3" not in found


def test_schema_without_ca_certificate_gives_one_ca_attributes_row() -> None:
    rows = _scan(_real_conn(drop_attrs=["cACertificate"],
                            cas={"CA-A": [], "CA-B": []}))
    assert _areas(rows) == ["ca-attributes"]
    ((_r, data),) = _na(rows)
    assert data["missing_attributes"] == ["cACertificate"]
    assert data["lost_checks"]
    assert _escs(rows) == _BASELINE                    # templates still ran


def test_schema_without_the_template_object_class_is_a_template_row() -> None:
    """A missing objectClass still errors (it is not papered over), and the
    CA results are kept."""
    rows = _scan(_real_conn(drop_classes=["pKICertificateTemplate"]))
    assert _areas(rows) == ["template-enumeration"]
    assert len(_weak(rows)) == 1
    (row,) = [r for r in _errors(rows)]
    assert row.service_detail == f"adcs-unreachable|base={TPL_BASE}"


def test_no_schema_requests_todays_list_minus_the_two_unread_names() -> None:
    conn = _ScriptedConn(ca=[_entry("CA", cACertificate=[_weak_der()])],
                         tpl=[], schema=None)
    rows = _scan(conn)
    ca_req, tpl_req = conn.requests
    assert ca_req["attributes"] == ["cn", "cACertificate",
                                    "certificateTemplates", "dNSHostName"]
    assert tpl_req["attributes"] == [
        "cn", "msPKI-Certificate-Name-Flag", "msPKI-Enrollment-Flag",
        "msPKI-Certificate-Application-Policy", "pKIExtendedKeyUsage",
        "msPKI-RA-Signature"]
    assert len(_weak(rows)) == 1 and _na(rows) == []


def test_a_non_mapping_schema_is_treated_as_no_schema() -> None:
    conn = _ScriptedConn(ca=[], tpl=[],
                         schema=SimpleNamespace(attribute_types=["cn"]))
    _scan(conn)
    assert "msPKI-RA-Signature" in conn.requests[1]["attributes"]


def test_the_scanner_does_not_set_check_names() -> None:
    src = (pathlib.Path(adcs_scanner.__file__)).read_text(encoding="utf-8")
    assert "check_names" not in src


# ---------------------------------------------------------------------------
# ADCS-12 / D-28: a result code without an exception
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("code,desc", [(4, "sizeLimitExceeded"), (10, "referral")])
@pytest.mark.parametrize("with_entries", [False, True])
@pytest.mark.parametrize("which", ["ca", "tpl"])
def test_non_success_result_code_is_a_lost_check(code, desc, with_entries, which) -> None:
    res = {"result": code, "description": desc, "message": "x" * 600}
    ca = [_entry("WeakCA", cACertificate=[_weak_der()])] if with_entries else []
    tpl = [{"type": "searchResEntry", "dn": "CN=T",
            "raw_attributes": {"cn": [b"T"],
                               "msPKI-Certificate-Name-Flag": [b"1"],
                               "pKIExtendedKeyUsage": [EKU_CLIENT.encode()]}}] \
        if with_entries else []
    kw = {"ca_result": res} if which == "ca" else {"tpl_result": res}
    rows = _scan(_ScriptedConn(ca=ca, tpl=tpl, **kw))
    area = "ca-enumeration" if which == "ca" else "template-enumeration"
    base = CA_BASE if which == "ca" else TPL_BASE
    assert _areas(rows) == [area]
    ((r, data),) = _na(rows)
    assert r.service_detail == f"adcs-unreachable|base={base}"
    assert r.scan_error_category == "exception" and r.severity == "LOW"
    assert str(code) in r.scan_error and desc in r.scan_error
    assert len(r.scan_error) < 400 and "cause" not in data
    if with_entries:                                   # entries are kept
        assert (len(_weak(rows)) if which == "ca" else len(_tpl_rows(rows))) == 1


def test_a_success_code_beside_entries_gives_no_row() -> None:
    rows = _scan(_ScriptedConn(ca=[_entry("WeakCA", cACertificate=[_weak_der()])],
                               ca_result={"result": 0}))
    assert _na(rows) == []


# ---------------------------------------------------------------------------
# ADCS-12 / D-31: code 32
# ---------------------------------------------------------------------------

_NO_SUCH = {"result": 32, "description": "noSuchObject", "message": "no base"}


def test_container_not_found_gives_one_row() -> None:
    from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
    from quirk.engine.findings_evaluator import derive_report_findings

    sink = TargetOutcomes([str(_target())])
    rows = _scan(_ScriptedConn(ca_result=_NO_SUCH, tpl_result=_NO_SUCH), outcomes=sink)
    assert _areas(rows) == ["all"]
    ((r, data),) = _na(rows)
    assert data["cause"] == "container-not-found"
    assert sorted(data["bases"]) == sorted([CA_BASE, TPL_BASE])
    assert r.severity == "LOW" and r.scan_error_category == "exception"
    assert r.service_detail == (
        f"adcs-unreachable|base=CN=Public Key Services,CN=Services,{CONFIG_BASE}")
    assert len(_errors(rows)) == 1
    # The directory answered, so the target outcome stays answered.
    (o,) = sink.resolved()
    assert o.kind == "answered"
    title = "AD CS checks not completed"
    rep = [f for f in derive_report_findings(rows) if f["title"] == title]
    dash = [f for f in derive_dashboard_finding_items(rows) if f.title == title]
    assert len(rep) == 1 and len(dash) == 1
    assert "does not exist" in rep[0]["description"] \
        or "do not exist" in rep[0]["description"]
    assert rep[0]["description"] == dash[0].description


@pytest.mark.parametrize("which,area,base", [
    ("ca", "ca-enumeration", CA_BASE), ("tpl", "template-enumeration", TPL_BASE)])
def test_container_not_found_on_one_search_keeps_the_other(which, area, base) -> None:
    ca = [_entry("WeakCA", cACertificate=[_weak_der()])]
    tpl = [{"type": "searchResEntry", "dn": "CN=T",
            "raw_attributes": {"cn": [b"T"],
                               "msPKI-Certificate-Name-Flag": [b"1"],
                               "pKIExtendedKeyUsage": [EKU_CLIENT.encode()]}}]
    if which == "ca":
        conn = _ScriptedConn(ca=[], tpl=tpl, ca_result=_NO_SUCH)
    else:
        conn = _ScriptedConn(ca=ca, tpl=[], tpl_result=_NO_SUCH)
    rows = _scan(conn)
    assert _areas(rows) == [area]
    ((_r, data),) = _na(rows)
    assert data["cause"] == "container-not-found" and data["bases"] == [base]
    kept = len(_tpl_rows(rows)) if which == "ca" else len(_weak(rows))
    assert kept == 1


def test_container_not_found_and_another_failure_are_two_rows() -> None:
    rows = _scan(_ScriptedConn(ca_result=_NO_SUCH,
                               tpl_exc=RuntimeError("receive failed")))
    assert _areas(rows) == ["ca-enumeration", "template-enumeration"]
    errs = _errors(rows)
    assert len(errs) == 2
    causes = sorted(json.loads(r.adcs_scan_json).get("cause", "none")
                    if r.adcs_scan_json else "none" for r in errs)
    assert causes == ["container-not-found", "none"]


def test_exception_text_naming_no_such_object_is_an_ordinary_lost_check() -> None:
    rows = _scan(_ScriptedConn(ca_exc=RuntimeError("LDAPNoSuchObjectResult: noSuchObject")))
    ((_r, data),) = _na(rows)
    assert data["not_assessed"] == "ca-enumeration" and "cause" not in data


def test_a_bool_or_odd_result_is_ignored() -> None:
    for bad in (True, "32", None, 3.0):
        rows = _scan(_ScriptedConn(ca_result={"result": bad}))
        assert _na(rows) == [], bad


# ---------------------------------------------------------------------------
# bind and configuration rows carry the contract too
# ---------------------------------------------------------------------------

def test_bind_failure_row_is_not_assessed_all_and_outcome_unchanged() -> None:
    sink = TargetOutcomes([str(_target())])
    with patch.object(adcs_scanner, "LDAP3_AVAILABLE", True), \
         patch.object(adcs_scanner, "ldap3", _fake_ldap3_module(), create=True), \
         patch.object(adcs_scanner, "_bind_and_query",
                      side_effect=RuntimeError("refused")):
        rows = scan_adcs_targets([_target()], timeout=5, outcomes=sink)
    assert _areas(rows) == ["all"] and len(rows) == 1
    (o,) = sink.resolved()
    assert o.kind == "unreachable" and o.row_emitted is True


def test_missing_naming_context_row_is_not_assessed_all() -> None:
    tgt = SimpleNamespace(host="h", port=1, realm=None)
    sink = TargetOutcomes([str(tgt)])
    with patch.object(adcs_scanner, "LDAP3_AVAILABLE", True), \
         patch.object(adcs_scanner, "ldap3", _fake_ldap3_module(), create=True), \
         patch.object(adcs_scanner, "_bind_and_query",
                      return_value=(_ScriptedConn(), None)):
        rows = scan_adcs_targets([tgt], timeout=5, outcomes=sink)
    assert _areas(rows) == ["all"] and rows[0].scan_error == "no-config-naming-context"
    (o,) = sink.resolved()
    assert o.kind == "answered"


# ---------------------------------------------------------------------------
# every new row shape reads as a finding on both surfaces
# ---------------------------------------------------------------------------

def _shape_rows():
    yield "ca-certificate-absent", _scan(_ScriptedConn(ca=[_entry("CA-One")]))
    yield "ca-certificate-unreadable", _scan(
        _ScriptedConn(ca=[_entry("CA-One", cACertificate=[b"x"])]))
    yield "ca-certificate-partly", _scan(
        _ScriptedConn(ca=[_entry("CA-One", cACertificate=[b"x", _weak_der()])]))
    yield "template-attributes", _scan(_real_conn(drop_attrs=["msPKI-RA-Signature"]))
    yield "ca-attributes", _scan(_real_conn(drop_attrs=["cACertificate"]))
    yield "result-code", _scan(_ScriptedConn(
        tpl_result={"result": 4, "description": "sizeLimitExceeded"}))
    yield "container-both", _scan(_ScriptedConn(ca_result=_NO_SUCH, tpl_result=_NO_SUCH))
    yield "container-ca", _scan(_ScriptedConn(ca_result=_NO_SUCH))
    yield "container-template", _scan(_ScriptedConn(tpl_result=_NO_SUCH))


@pytest.mark.parametrize("shape", [
    "ca-certificate-absent", "ca-certificate-unreadable", "ca-certificate-partly",
    "template-attributes", "ca-attributes", "result-code", "container-both",
    "container-ca", "container-template"])
def test_every_new_row_shape_reads_the_same_on_both_surfaces(shape) -> None:
    from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
    from quirk.engine.findings_evaluator import derive_report_findings

    rows = dict(_shape_rows())[shape]
    title = "AD CS checks not completed"
    rep = [f for f in derive_report_findings(rows) if f["title"] == title]
    dash = [f for f in derive_dashboard_finding_items(rows) if f.title == title]
    assert len(rep) == len(dash) >= 1
    for f, d in zip(sorted(rep, key=lambda x: x["recommendation"]),
                    sorted(dash, key=lambda x: x.remediation)):
        assert f["severity"] == d.severity == "INFO"
        assert f["description"] == d.description
        assert not f.get("quantum_risk")
        assert "clean result" in f["description"]


def test_finding_wording_matches_what_was_actually_lost() -> None:
    """Wording read by hand in 276-06: a partly unreadable CA does not claim
    nothing was assessed, a size-limited search does not claim it did not run,
    and a schema gap does not send the reader to the bind."""
    from quirk.engine.findings_evaluator import derive_report_findings

    title = "AD CS checks not completed"

    def one(rows):
        (f,) = [f for f in derive_report_findings(rows) if f["title"] == title]
        return f

    partly = one(_scan(_ScriptedConn(
        ca=[_entry("CA-One", cACertificate=[b"x", _weak_der()])])))
    assert "that could be read were assessed" in partly["description"]
    assert "were not assessed" not in partly["description"].replace(
        "of the others were not", "")

    limited = one(_scan(_ScriptedConn(
        tpl=[_entry("T1")],
        tpl_result={"result": 4, "description": "sizeLimitExceeded"})))
    assert "LDAP result 4" in limited["description"]
    assert "may be incomplete" in limited["description"]
    assert "were not run" not in limited["description"]
    # 276 D-44: with nothing returned, "may be incomplete" would be false.
    refused = one(_scan(_ScriptedConn(
        tpl_result={"result": 50, "description": "insufficientAccessRights"})))
    assert "LDAP result 50" in refused["description"]
    assert "were not run" in refused["description"]
    assert "were assessed" not in refused["description"]

    gap = one(_scan(_real_conn(drop_attrs=["msPKI-RA-Signature"])))
    assert "directory bind" not in gap["recommendation"]
    assert "schema" in gap["recommendation"]

    both = one(_scan(_ScriptedConn(ca_result=_NO_SUCH, tpl_result=_NO_SUCH)))
    assert ", so QUIRK could not run" not in both["description"]
    assert ", so the" not in both["description"].split("QUIRK therefore")[0]
