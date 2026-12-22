"""DETECT-10 (Phase 265 D-08, D-09, D-10): the email scanner probes every live
target host, and the operator is told which target hosts it did not probe.

Before Phase 265, ``_run_email_phase`` derived ``email_hosts`` from the TLS
candidates only (``list(dict.fromkeys(h for h, _ in tls_targets))``), so a host
that answered on a scanned port but offered no TLS (a mail server whose SMTP
banner fingerprints as UNKNOWN) was silently never probed for mail.

D-08: ``_derive_email_hosts(tls_targets, confirmed_open_ports, targets)`` takes
the TLS-candidate hosts in order, then every other target host the fingerprint
stage found open on any port, in target order. Dead hosts are not added. No
config key is added.

D-09: every target host left out gets named in one ADVISORY row (host
``email-scanner``, port 0, ``scan_error_category="email_hosts_not_probed"``).
265-03 turns that row into one INFO coverage_gap notice on both surfaces.

ROADMAP SC2 limit (CONTEXT Contradiction 4): a host with no open port in
``scan.ports_tls`` cannot be known to exist, so it is reported as "not probed",
never as safe or clean.

Mutation proof (recorded in 265-06-SUMMARY.md): making ``_derive_email_hosts``
return only the TLS-candidate hosts (the pre-265 rule) turns the three-host
cases red.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

import run_scan
from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.evidence import build_evidence_summary
from quirk.models import CryptoEndpoint

_RUN_SCAN_PATH = Path(__file__).resolve().parent.parent / "run_scan.py"

TITLE = "Email scanner did not probe some target hosts"
CATEGORY = "email_hosts_not_probed"
MAIL_PORTS_SENTENCE = (
    "To probe a mail-only host, add its mail ports 25, 465, 587, 143, 993, "
    "110 and 995 to scan.ports_tls."
)

# D-10 fixture: a is a TLS candidate, b is open only on 25 (UNKNOWN), c has no
# open port.
TLS_TARGETS = [("a", 443)]
OPEN_PORTS = {"a": {443}, "b": {25}}
TARGETS = [("a", 443), ("a", 25), ("b", 443), ("b", 25), ("c", 443), ("c", 25)]


def _companion():
    return CryptoEndpoint(
        id=26561, host="10.265.6.9", port=443, protocol="TLS",
        tls_version="TLSv1.3", tls_supported_versions="TLSv1.3",
        cert_subject="CN=ok.example", cert_issuer="CN=Real CA",
        cert_pubkey_alg="RSA", cert_pubkey_size=2048, chain_verified=True,
    )


# ---------------------------------------------------------------------------
# D-08 derivation
# ---------------------------------------------------------------------------

def test_three_host_fixture_probes_a_and_b_and_names_c():
    assert run_scan._derive_email_hosts(TLS_TARGETS, OPEN_PORTS, TARGETS) == (
        ["a", "b"], ["c"],
    )


def test_tls_candidates_first_then_open_hosts_in_target_order():
    tls = [("z", 443), ("y", 8443), ("z", 993)]
    open_ports = {"z": {443}, "y": {8443}, "m": {22}, "n": {25}, "x": {80}}
    targets = [("n", 25), ("x", 80), ("y", 8443), ("m", 22), ("z", 443), ("d", 25)]
    hosts, not_probed = run_scan._derive_email_hosts(tls, open_ports, targets)
    assert hosts == ["z", "y", "n", "x", "m"]
    assert not_probed == ["d"]


def test_no_tls_candidates_but_an_open_host_is_probed():
    hosts, not_probed = run_scan._derive_email_hosts(
        [], {"b": {25}}, [("b", 25), ("c", 25)],
    )
    assert hosts == ["b"]
    assert not_probed == ["c"]


def test_no_open_host_probes_nothing_and_names_every_target_host():
    hosts, not_probed = run_scan._derive_email_hosts(
        [], {}, [("c", 25), ("d", 25), ("c", 443)],
    )
    assert hosts == []
    assert not_probed == ["c", "d"]


def test_empty_port_set_is_not_open():
    hosts, not_probed = run_scan._derive_email_hosts([], {"c": set()}, [("c", 25)])
    assert hosts == []
    assert not_probed == ["c"]


# ---------------------------------------------------------------------------
# D-09 advisory row
# ---------------------------------------------------------------------------

def test_advisory_row_shape_and_text():
    row = run_scan._build_email_not_probed_advisory(["c"])
    assert row.host == "email-scanner"
    assert row.port == 0
    assert row.protocol == "ADVISORY"
    assert row.scan_error_category == CATEGORY
    assert row.scan_error.startswith("1 target host(s) were not probed for mail: c.")
    assert "None of their scanned ports answered" in row.scan_error
    assert row.scan_error.endswith(MAIL_PORTS_SENTENCE)


def test_advisory_lists_ten_then_and_m_more():
    hosts = [f"10.0.0.{i}" for i in range(1, 13)]
    row = run_scan._build_email_not_probed_advisory(hosts)
    assert row.scan_error.startswith(
        "12 target host(s) were not probed for mail: "
        + ", ".join(hosts[:10]) + " and 2 more."
    )
    assert "10.0.0.11" not in row.scan_error
    assert "10.0.0.12" not in row.scan_error


def test_advisory_with_exactly_ten_has_no_more_clause():
    hosts = [f"h{i}" for i in range(10)]
    row = run_scan._build_email_not_probed_advisory(hosts)
    assert "more" not in row.scan_error


def test_no_unprobed_hosts_gives_no_row():
    assert run_scan._build_email_not_probed_advisory([]) is None


@pytest.mark.parametrize("word", ["safe", "clean", "passed", "no mail service"])
def test_advisory_never_calls_unprobed_hosts_safe(word):
    row = run_scan._build_email_not_probed_advisory(["c"])
    assert word not in row.scan_error.lower()


def test_advisory_adds_no_probe_error():
    row = run_scan._build_email_not_probed_advisory(["c"])
    summary = build_evidence_summary([row, _companion()], [])
    assert summary["probe_error"]["count"] == 0


def test_advisory_yields_one_info_notice_on_both_surfaces():
    row = run_scan._build_email_not_probed_advisory(["c"])
    rows = [row, _companion()]
    rep = [f for f in derive_report_findings(rows) if f["title"] == TITLE]
    dash = [f for f in derive_dashboard_finding_items(rows) if f.title == TITLE]
    assert [f["severity"] for f in rep] == ["INFO"]
    assert [f.severity for f in dash] == ["INFO"]
    assert rep[0]["description"] == row.scan_error
    assert dash[0].description == row.scan_error
    for text in (rep[0]["description"], rep[0]["title"], rep[0]["recommendation"]):
        low = text.lower()
        assert "safe" not in low and "clean" not in low
        assert "no mail service" not in low


# ---------------------------------------------------------------------------
# D-10 resume variant
# ---------------------------------------------------------------------------

def _resumed_rows():
    return [
        CryptoEndpoint(host="b", port=25, protocol="UNKNOWN"),
        CryptoEndpoint(host="a", port=443, protocol="TLS", tls_version="TLSv1.3"),
        CryptoEndpoint(host="c", port=25, protocol="CLOSED"),
    ]


def test_resume_rebuild_gives_the_same_derivation():
    rebuilt = run_scan._confirmed_open_ports_from_resumed(_resumed_rows())
    assert rebuilt == {"b": {25}, "a": {443}}
    assert run_scan._derive_email_hosts(TLS_TARGETS, rebuilt, TARGETS) == (
        ["a", "b"], ["c"],
    )


def test_resume_rebuild_is_the_one_main_uses():
    src = _RUN_SCAN_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src)
    main_fn = next(n for n in tree.body
                   if isinstance(n, ast.FunctionDef) and n.name == "main")
    calls = [n for n in ast.walk(main_fn)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
             and n.func.id == "_confirmed_open_ports_from_resumed"]
    assert len(calls) == 1


def test_advisory_is_restored_on_resume_into_the_email_list():
    row = run_scan._build_email_not_probed_advisory(["c"])
    other_advisory = CryptoEndpoint(
        host="liveness-prepass", port=0, protocol="ADVISORY",
        scan_error="x", scan_error_category="privilege_fallback",
    )
    smtp = CryptoEndpoint(host="b", port=25, protocol="SMTP-STARTTLS")
    email, kafka, rabbit, redis = run_scan._restore_broker_email_rows(
        [smtp, row, other_advisory],
    )
    assert email == [smtp, row]
    assert kafka == [] and rabbit == [] and redis == []
