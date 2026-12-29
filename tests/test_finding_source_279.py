"""Phase 279-02 (DASH-19, D-09, D-19, D-32): every dashboard finding names the scanner of its row.

``source`` is set in the dashboard adapter only (``finding_derivation``), through
``quirk.dashboard.api.finding_source.source_for_row``; evaluator dicts and the findings JSON
file carry no new source. No fingerprint, ``finding_key`` or closure key may move because of it.
"""
from __future__ import annotations

import ast
import os
import time
from types import SimpleNamespace

import pytest

from quirk.dashboard.api import finding_derivation
from quirk.dashboard.api.finding_derivation import (
    _evaluator_item,
    derive_dashboard_finding_items,
)
from quirk.dashboard.api.finding_source import (
    PROTOCOL_SOURCES,
    SCANNER_SOURCES,
    SOURCE_CODES,
    normalise_scanner_name,
    source_for_row,
)
from quirk.engine.findings_evaluator import BROKER_PROTOCOLS, EMAIL_PROTOCOLS
from quirk.intelligence import trends
from quirk.models import CryptoEndpoint
from quirk.ticketing.base import TicketingChannel
from tests.fixtures.divergence_rows import FAMILY_ROWS

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# UI-SPEC S3 "Source column": the protocol to source table, errored or not.
EXPECTED_BY_PROTOCOL = {
    "TLS": "tls", "SSH": "ssh", "HTTP": "service", "UNKNOWN": "service",
    "KERBEROS": "kerberos", "SAML": "saml", "JWT": "jwt", "BEARER_TOKEN": "bearer_token",
    "DNSSEC": "dnssec", "SMIME": "smime", "ADCS": "adcs",
    "OPENAPI": "openapi", "REST_FUZZ": "rest_fuzz",
    "CONTAINER": "container", "SOURCE": "source", "CODE_SIGNING": "codesign",
    "AWS": "aws", "AZURE": "azure", "GCP": "gcp", "KUBERNETES": "kubernetes", "VAULT": "vault",
    "POSTGRESQL": "database", "MYSQL": "database", "RDS": "database", "CLOUD_SQL": "database",
    "S3": "storage", "AZURE_BLOB": "storage",
}
for _p in ("SMTP-STARTTLS", "SMTPS", "IMAP-STARTTLS", "IMAPS", "POP3-STARTTLS", "POP3S"):
    EXPECTED_BY_PROTOCOL[_p] = "email"
for _p in ("KAFKA-TLS", "KAFKA-PLAIN", "AMQPS", "AMQP-PLAIN", "AMQPS/Azure-ServiceBus",
           "HTTPS/AWS-SQS", "REDIS-TLS", "REDIS-PLAIN"):
    EXPECTED_BY_PROTOCOL[_p] = "broker"

EXPECTED_CODES = {
    "tls", "ssh", "service", "kerberos", "saml", "jwt", "dnssec", "smime", "adcs", "bearer_token",
    "email", "broker", "openapi", "rest_fuzz", "container", "source", "codesign",
    "aws", "azure", "gcp", "kubernetes", "vault", "database", "storage", "scan",
}


def _row(protocol=None, host="h.example", **kw):
    return SimpleNamespace(protocol=protocol, host=host, service_detail=kw.get("service_detail"),
                           scan_error=kw.get("scan_error"))


# ---------------------------------------------------------------------------
# The protocol table
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("protocol, code", sorted(EXPECTED_BY_PROTOCOL.items()))
def test_protocol_to_source_errored_or_not(protocol, code):
    assert source_for_row(_row(protocol)) == code
    assert source_for_row(_row(protocol, scan_error="boom: something")) == code
    assert source_for_row({"protocol": protocol, "host": "h"}) == code


def test_the_mail_and_broker_values_come_from_the_evaluator_sets():
    assert {p for p, c in PROTOCOL_SOURCES.items() if c == "email"} == set(EMAIL_PROTOCOLS)
    assert {p for p, c in PROTOCOL_SOURCES.items() if c == "broker"} == set(BROKER_PROTOCOLS)
    assert len(EMAIL_PROTOCOLS) == 6 and len(BROKER_PROTOCOLS) == 8


def test_the_codes_are_the_ui_spec_codes():
    assert SOURCE_CODES == EXPECTED_CODES


@pytest.mark.parametrize("protocol", [None, "", "NOT_A_PROTOCOL", "tls-ish", 7, b"TLS"])
def test_unknown_protocol_is_scan_never_blank_never_tls(protocol):
    got = source_for_row(_row(protocol))
    assert got == "scan"


# ---------------------------------------------------------------------------
# ADVISORY and ERROR rows (D-32)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("protocol", ["ADVISORY", "ERROR"])
def test_rule_1_broker_detail_wins_over_a_known_host(protocol):
    row = _row(protocol, host="saml_scanner", service_detail="BROKER/KAFKA")
    assert source_for_row(row) == "broker"


@pytest.mark.parametrize("protocol", ["ADVISORY", "ERROR"])
@pytest.mark.parametrize("host, code", [
    ("saml_scanner", "saml"), ("saml-scanner", "saml"), ("email-scanner", "email"),
    ("broker-scanner", "broker"), ("jwt_scanner", "jwt"), ("rest_fuzzer", "rest_fuzz"),
    ("db_connector", "database"), ("azure_blob_connector", "storage"),
])
def test_rule_2_host_is_a_known_scanner(protocol, host, code):
    assert source_for_row(_row(protocol, host=host)) == code


def test_rule_2_wins_over_rule_3_for_a_row_matching_both():
    row = _row("ERROR", host="saml_scanner", scan_error="jwt_scanner: unreachable: refused")
    assert source_for_row(row) == "saml"


def test_rule_3_error_text_prefix_names_the_scanner():
    row = _row("ERROR", host="discovery-batch-3", scan_error="jwt_scanner: x.example unreachable: timed out")
    assert source_for_row(row) == "jwt"
    assert source_for_row(_row("ERROR", host="203.0.113.9", scan_error="saml_scanner: refused")) == "saml"


def test_rule_3_is_for_error_rows_only():
    row = _row("ADVISORY", host="discovery-batch-3", scan_error="jwt_scanner: x")
    assert source_for_row(row) == "scan"


@pytest.mark.parametrize("protocol", ["ADVISORY", "ERROR"])
def test_rule_4_anything_else_is_scan(protocol):
    assert source_for_row(_row(protocol, host="discovery-batch-3")) == "scan"
    assert source_for_row(_row(protocol, host="203.0.113.9", scan_error="some free text: here")) == "scan"
    assert source_for_row(_row(protocol, host="liveness-prepass")) == "scan"


def test_row_text_is_never_trusted_or_echoed():
    huge = "x" * 5_000_000
    hostile = [
        _row("ERROR", host=huge, scan_error=huge),
        _row("ERROR", host=5, scan_error=b"saml_scanner: x"),
        _row("ADVISORY", host=["saml_scanner"], service_detail=object()),
        _row("ERROR", host="saml_scanner" + " " * 100, scan_error=("saml_scanner" + " " * 100) + ": x"),
        {"protocol": "ERROR", "host": None, "scan_error": 12},
        _row("ERROR", host="<script>alert(1)</script>", scan_error="<img src=x>: y"),
    ]
    start = time.perf_counter()
    for row in hostile:
        assert source_for_row(row) in SOURCE_CODES
    assert time.perf_counter() - start < 1.0
    assert source_for_row(hostile[3]) == "scan"  # padded past the name slice: not a known name


def test_normalise_scanner_name_is_a_whole_name_match():
    assert normalise_scanner_name("SAML-Scanner") == "saml_scanner"
    for bad in ("saml_scanner_x", "xsaml_scanner", "saml", "", None, 3):
        assert normalise_scanner_name(bad) is None


# ---------------------------------------------------------------------------
# The adapter
# ---------------------------------------------------------------------------

def test_builder_source_wins_in_the_evaluator_item():
    ep = CryptoEndpoint(id=9, host="h", port=0, protocol="ERROR", scan_error="saml_scanner: x")
    d = {"severity": "INFO", "title": "t", "recommendation": "r", "source": "adcs"}
    assert _evaluator_item(ep, d).source == "adcs"
    d.pop("source")
    assert _evaluator_item(ep, d).source == "saml"


def test_jwks_verification_finding_stays_jwt_and_is_a_notice_row():
    rows = FAMILY_ROWS["jwks_verify_disabled"]()
    items = [i for i in derive_dashboard_finding_items(rows) if i.protocol == "ADVISORY"]
    assert items and {i.source for i in items} == {"jwt"}


def test_notice_hosts_not_probed_findings_take_their_scanner():
    # run_scan.py stores these notices under the pseudo-hosts below (D-32 rule 2). The fixture
    # families use a plain address for the host, so the real host is set here; with the
    # fixture's address the rules give ``scan``, which is the rule-4 answer and not a defect.
    for fam, host, code in (("broker_hosts_not_probed", "broker-scanner", "broker"),
                            ("email_hosts_not_probed", "email-scanner", "email")):
        rows = FAMILY_ROWS[fam]()
        for r in rows:
            r.host = host
        items = [i for i in derive_dashboard_finding_items(rows) if i.protocol == "ADVISORY"]
        assert items, fam
        assert {i.source for i in items} == {code}, fam


def test_every_dashboard_finding_has_a_source_and_tls_is_only_tls():
    n = 0
    for name, build in sorted(FAMILY_ROWS.items()):
        for item in derive_dashboard_finding_items(build()):
            n += 1
            assert item.source, (name, item.title, item.protocol)
            assert item.source in SOURCE_CODES | {"tls"}, (name, item.source)
            if item.source == "tls":
                assert item.protocol == "TLS", (name, item.title, item.protocol)
            if item.protocol in EXPECTED_BY_PROTOCOL and item.protocol != "TLS":
                assert item.source == EXPECTED_BY_PROTOCOL[item.protocol], (name, item.title, item.protocol, item.source)
    assert n > 100


def test_evaluator_dicts_and_findings_json_carry_no_new_source():
    from quirk.engine.findings_evaluator import derive_report_findings

    for name in ("email_weak_null", "broker_weak_ecdhe_3des", "container_openssl_102", "codesign_weak_alg"):
        for f in derive_report_findings(FAMILY_ROWS[name]()):
            assert not f.get("source"), (name, f["title"], f.get("source"))


# ---------------------------------------------------------------------------
# Identities do not move (D-19, T-279-05)
# ---------------------------------------------------------------------------

def _identity_snapshot():
    out = {}
    for name, build in sorted(FAMILY_ROWS.items()):
        items = derive_dashboard_finding_items(build())
        out[name] = (
            [i.finding_key for i in items],
            [TicketingChannel.compute_fingerprint(i.model_dump()) for i in items],
            [TicketingChannel.compute_ticket_fingerprint(i.model_dump()) for i in items],
            [tuple(trends.finding_key(i.model_dump())) for i in items],
        )
    return out


@pytest.mark.parametrize("old", ["tls", None, ""])
def test_keys_are_equal_with_the_source_the_old_code_gave(monkeypatch, old):
    now = _identity_snapshot()
    monkeypatch.setattr(finding_derivation, "source_for_row", lambda row: old)
    before = _identity_snapshot()
    assert set(now) == set(before) and len(now) > 100
    for name in now:
        assert now[name] == before[name], name


# ---------------------------------------------------------------------------
# Every scanner label run_scan.py can write is in the list (or is on the scan list, with a reason)
# ---------------------------------------------------------------------------

# Names that mean ``scan``: phases and pseudo-hosts that are not a scanner of a finding family
# the page filters on. Each carries its reason; a new scanner goes red by name.
MEANS_SCAN = {
    "pqc_probe": "post-quantum probe phase; its findings are not a family of this page",
    "hardware_scanner": "hardware inventory phase; surfaces on the Hardware tab, not in Findings",
    "snmp_scanner": "SNMP phase; hardware inventory, not a Findings family",
    "modbus_scanner": "OT fingerprint metadata; hardware inventory, not a Findings family",
    "bacnet_scanner": "OT fingerprint metadata; hardware inventory, not a Findings family",
    "dashboard": "the console's own optional-extra notice",
    "nmap_discovery": "discovery notice; the row is a scan-run fact",
    "cbom_validator": "CBOM schema validation notice; a scan-run fact",
    "jira_ticketing": "ticketing notice; a scan-run fact",
    "liveness-prepass": "liveness pre-pass pseudo-host; a scan-run fact",
}


def _known(name):
    return normalise_scanner_name(name) is not None or name.replace("-", "_") in {
        k.replace("-", "_") for k in MEANS_SCAN}


def _harvest_run_scan():
    tree = ast.parse(open(os.path.join(REPO, "run_scan.py"), encoding="utf-8").read())
    labels = {}
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call):
            continue
        fn = getattr(n.func, "id", None) or getattr(n.func, "attr", None)
        if fn == "_wrapped_phase" and len(n.args) > 2 and isinstance(n.args[2], ast.Constant):
            labels.setdefault(n.args[2].value, f"_wrapped_phase:{n.lineno}")
        elif fn in ("_emit_missing_extra_advisory", "_emit_coverage_skip_advisory") and n.args \
                and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
            labels.setdefault(n.args[0].value, f"{fn}:{n.lineno}")
        elif fn == "CryptoEndpoint":
            for kw in n.keywords:
                if kw.arg == "host" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                    labels.setdefault(kw.value.value, f"CryptoEndpoint(host=):{n.lineno}")
    return labels


def test_every_label_run_scan_writes_is_known_or_means_scan():
    labels = _harvest_run_scan()
    assert len(labels) >= 25, labels
    missing = {k: v for k, v in labels.items() if not _known(k)}
    assert not missing, f"scanner labels with no source decision: {missing}"


def test_every_optional_extra_label_is_known_or_means_scan():
    from quirk.util.optional_extra import REGISTRY

    labels = {e.scanner_label for e in REGISTRY}
    assert len(labels) >= 8
    missing = sorted(x for x in labels if not _known(x))
    assert not missing, f"optional-extra labels with no source decision: {missing}"


def test_means_scan_names_really_give_scan_and_are_not_in_the_list():
    for name in MEANS_SCAN:
        assert normalise_scanner_name(name) is None, name
        assert source_for_row(_row("ADVISORY", host=name)) == "scan", name


def test_known_list_values_are_source_codes():
    assert set(SCANNER_SOURCES.values()) <= SOURCE_CODES
    assert all(k == k.lower() and "-" not in k for k in SCANNER_SOURCES)
