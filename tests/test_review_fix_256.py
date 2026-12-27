"""Phase 256 code-review fixes (256-REVIEW.md), one section per finding.

Every test runs the real derivers (``derive_report_findings`` and the
dashboard recipe) or the real routes; none reads source text.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta

import pytest

from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.models import CryptoEndpoint
from tests.test_dashboard_finding_storyline import _client_and_session, _seed_endpoint

_T0 = datetime(2026, 9, 12, 12, 0, 0)


def _ep(**kw) -> CryptoEndpoint:
    base = dict(id=kw.pop("id", None), host="10.256.1.1", port=443,
                protocol="TLS", scanned_at=_T0)
    base.update(kw)
    return CryptoEndpoint(**base)


def _pairs(findings):
    return Counter((f["host"], int(f.get("port") or 0), f["severity"], f["title"])
                   for f in findings)


def _both(rows):
    return (_pairs(derive_report_findings(rows)),
            _pairs(derive_dashboard_scoring_findings(rows)))


# ---------------------------------------------------------------------------
# CR-01: the HTTP rewrite does not depend on row order
# ---------------------------------------------------------------------------
def _http():
    return _ep(id=1, protocol="HTTP")


def _tls_post_handshake_mtls():
    return _ep(id=2, tls_blocker_reason="MTLS_REQUIRED")


@pytest.mark.parametrize("tls_first", [False, True], ids=["http_first", "tls_first"])
def test_cr01_http_mtls_pair_gives_one_info_in_either_order(tls_first):
    rows = [_http(), _tls_post_handshake_mtls()]
    if tls_first:
        rows.reverse()
    rep, dash = _both(rows)
    want = Counter({("10.256.1.1", 443, "INFO", "mTLS required"): 1})
    assert rep == want, rep
    assert dash == want, dash


def test_cr01_storyline_resolves_exactly_the_titles_the_list_renders_tls_first():
    """TLS row inserted first (SQLite rowid order is the list's order): the
    list and the storyline must agree on the HTTP row's titles."""
    client, Session = _client_and_session()
    _seed_endpoint(Session, host="10.256.2.1", port=443, protocol="TLS",
                   scanned_at=_T0, scan_run_id="run-cr01",
                   tls_blocker_reason="MTLS_REQUIRED")
    http_id = _seed_endpoint(Session, host="10.256.2.1", port=443, protocol="HTTP",
                             scanned_at=_T0, scan_run_id="run-cr01")
    resp = client.get("/api/scan/latest")
    assert resp.status_code == 200
    findings = resp.json()["findings"]
    listed = {f["title"] for f in findings if f["id"] == http_id}
    assert [f["title"] for f in findings if f["port"] == 443] == ["mTLS required"]
    for title in listed:
        assert client.get("/api/findings/%d/storyline" % http_id,
                          params={"title": title}).status_code == 200, title
    for title in ("HTTP on TLS-designated port", "TLS handshake blocked assessment"):
        assert client.get("/api/findings/%d/storyline" % http_id,
                          params={"title": title}).status_code == 404, title


def test_cr01_storyline_window_matches_the_list_window():
    """Legacy NULL scan_run_id rows: the list reads [anchor - bracket, anchor]
    with anchor the newest row. A TLS sibling 4 minutes before the HTTP row is
    outside that window when the newest row is 3 minutes after it, so the list
    shows the HIGH and the storyline must resolve the HIGH, not mTLS."""
    client, Session = _client_and_session()
    _seed_endpoint(Session, host="10.256.3.1", port=443, protocol="TLS",
                   scanned_at=_T0 - timedelta(minutes=4),
                   tls_blocker_reason="MTLS_REQUIRED")
    http_id = _seed_endpoint(Session, host="10.256.3.1", port=443,
                             protocol="HTTP", scanned_at=_T0)
    _seed_endpoint(Session, host="10.256.3.2", port=22, protocol="SSH",
                   scanned_at=_T0 + timedelta(minutes=3))
    resp = client.get("/api/scan/latest")
    assert resp.status_code == 200
    listed = {f["title"] for f in resp.json()["findings"] if f["id"] == http_id}
    assert listed == {"HTTP on TLS-designated port"}, listed
    assert client.get("/api/findings/%d/storyline" % http_id,
                      params={"title": "HTTP on TLS-designated port"}).status_code == 200
    assert client.get("/api/findings/%d/storyline" % http_id,
                      params={"title": "mTLS required"}).status_code == 404


# ---------------------------------------------------------------------------
# CR-02: coverage-gap ADVISORY rows yield no dashboard finding (D-16)
# ---------------------------------------------------------------------------
def test_cr02_fixture_covers_every_coverage_advisory_category():
    from quirk.scanner.target_outcome import COVERAGE_SKIP_ADVISORY_CATEGORIES
    from tests.fixtures.divergence_rows import _COVERAGE_ADVISORY_CATEGORIES

    assert {c for c, _e in _COVERAGE_ADVISORY_CATEGORIES} == set(
        COVERAGE_SKIP_ADVISORY_CATEGORIES)


def _coverage_categories():
    from quirk.scanner.target_outcome import COVERAGE_SKIP_ADVISORY_CATEGORIES
    return sorted(COVERAGE_SKIP_ADVISORY_CATEGORIES)


@pytest.mark.parametrize("category", _coverage_categories())
def test_cr02_coverage_advisory_row_has_no_dashboard_finding(category):
    row = _ep(id=10, host="scanner:x", port=0, protocol="ADVISORY",
              scan_error="skipped", scan_error_category=category)
    assert derive_dashboard_scoring_findings([row]) == []
    rep = derive_report_findings([row])
    assert [f.get("category") for f in rep] == ["coverage_gap"], rep


def test_cr02_other_advisory_scan_error_still_agrees():
    """An ADVISORY row whose category is not a coverage skip keeps the shared
    observation INFO on both surfaces."""
    row = _ep(id=11, host="scanner:y", port=0, protocol="ADVISORY",
              scan_error="coverage_gap: host OpenSSL < 3.5",
              scan_error_category="coverage_gap")
    rep, dash = _both([row])
    assert rep == dash == Counter(
        {("scanner:y", 0, "INFO", "Informational protocol observation"): 1})


# ---------------------------------------------------------------------------
# WR-01: one "mTLS required" per host:port on both surfaces
# ---------------------------------------------------------------------------
def _tls_handshake_mtls():
    return _ep(id=3, scan_error="MTLS_REQUIRED: tlsv13 alert certificate required",
               tls_blocker_reason="MTLS_REQUIRED")


@pytest.mark.parametrize("tls_first", [False, True], ids=["http_first", "tls_first"])
@pytest.mark.parametrize("tls_row", [_tls_handshake_mtls, _tls_post_handshake_mtls],
                         ids=["handshake", "post_handshake"])
def test_wr01_http_mtls_pair_gives_one_info_on_both_surfaces(tls_row, tls_first):
    rows = [_http(), tls_row()]
    if tls_first:
        rows.reverse()
    rep, dash = _both(rows)
    want = Counter({("10.256.1.1", 443, "INFO", "mTLS required"): 1})
    assert rep == want, rep
    assert dash == want, dash


def test_wr01_surviving_report_mtls_info_is_the_tls_rows_own():
    """The kept INFO is the TLS row's, so it describes the handshake, never
    plaintext HTTP."""
    rep = [f for f in derive_report_findings([_http(), _tls_handshake_mtls()])
           if f["title"] == "mTLS required"]
    assert len(rep) == 1
    assert "plaintext" not in rep[0]["description"].lower()
    assert "client certificate" in rep[0]["description"]


def test_wr01_rewrite_has_no_one_sided_flag():
    import inspect

    from quirk.engine.findings_evaluator import rewrite_http_findings
    assert "drop_duplicate_mtls" not in inspect.signature(rewrite_http_findings).parameters


# ---------------------------------------------------------------------------
# WR-02: the dashboard collapses same-address duplicates like the report
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("family", ["tls_two_timeout_rows",
                                    "rsa_2048_two_rows", "ssh_two_rows"])
def test_wr02_duplicate_rows_give_one_finding_on_both_surfaces(family):
    from tests.fixtures.divergence_rows import FAMILY_ROWS

    rep, dash = _both(FAMILY_ROWS[family]())
    assert rep == dash, (rep, dash)
    assert rep and all(n == 1 for n in rep.values()), rep


def test_wr02_adcs_two_errored_rows_give_two_findings_on_both_surfaces():
    """Phase 276 D-24 (changes WR-02 on purpose): the two AD CS error rows at
    one host:port are a lost CA search and a lost template search. They used
    to collapse into one generic finding, hiding one lost area. The builder's
    recommendation now names the lost check, so both surfaces keep two."""
    from tests.fixtures.divergence_rows import FAMILY_ROWS

    rep, dash = _both(FAMILY_ROWS["adcs_two_errored_rows"]())
    assert rep == dash, (rep, dash)
    assert list(rep.values()) == [2], rep


def test_wr02_kept_item_resolves_in_the_storyline():
    """The surviving item's id is a row that yields that title."""
    from quirk.dashboard.api.finding_derivation import (
        derive_dashboard_finding_items,
        findings_for_endpoint,
    )
    from tests.fixtures.divergence_rows import FAMILY_ROWS

    # Phase 276 D-24: the AD CS pair no longer collapses; the TLS pair does.
    rows = FAMILY_ROWS["tls_two_timeout_rows"]()
    items = derive_dashboard_finding_items(rows)
    by_id = {r.id: r for r in rows}
    assert len(items) == 1
    assert items[0].title in {f.title for f in findings_for_endpoint(by_id[items[0].id])}


def test_wr02_dedupe_never_collapses_what_the_report_keeps():
    """Same title, different evidence at one host:port: a SHA-1 leaf that is
    CA-issued (HIGH) beside a self-signed one (LOW), and two expired leaves
    with different dates. The report keeps both of each; so must the
    dashboard (its remediation text is constant, so a title+remediation key
    alone would over-collapse)."""
    from datetime import datetime as _dt

    rows = [
        _ep(id=20, host="10.256.4.1", cert_sig_alg="sha1", tls_version="TLSv1.3",
            cert_subject="CN=a", cert_issuer="CN=a"),
        _ep(id=21, host="10.256.4.1", cert_sig_alg="sha1", tls_version="TLSv1.3",
            cert_subject="CN=b", cert_issuer="CN=ca"),
        _ep(id=22, host="10.256.4.2", tls_version="TLSv1.3",
            cert_not_after=_dt(2020, 1, 1)),
        _ep(id=23, host="10.256.4.2", tls_version="TLSv1.3",
            cert_not_after=_dt(2021, 6, 1)),
    ]
    from quirk.dashboard.api.finding_title_bridge import canonical_cli_title

    rep, dash = _both(rows)
    canon = Counter()
    for (h, p, sev, t), n in dash.items():
        canon[(h, p, sev, canonical_cli_title(t) or t)] += n
    assert rep == canon, (rep, canon)
    assert rep[("10.256.4.2", 443, "CRITICAL", "TLS certificate expired")] == 2


# ---------------------------------------------------------------------------
# Iteration 2 WR-01: the dashboard dedupes on the report's own key
# ---------------------------------------------------------------------------
def _canon(findings):
    from quirk.dashboard.api.finding_title_bridge import canonical_cli_title

    return Counter((f["host"], int(f.get("port") or 0), f["severity"],
                    canonical_cli_title(f["title"]) or f["title"]) for f in findings)


@pytest.mark.parametrize("family,collapses", [
    ("rsa_undersized_two_sizes_one_address", True),
    ("ecdsa_undersized_two_sizes_one_address", True),
    ("legacy_tls_two_versions_one_address", True),
    ("weak_sig_hash_ca_and_self_signed_one_address", False),
    ("expired_two_dates_one_address", False),
])
def test_r2_wr01_dashboard_dedupes_exactly_where_the_report_does(family, collapses):
    """Rows at one host:port whose dashboard text differs only by a per-row
    value: one finding on both surfaces when the report's recommendation is
    the same, two on both when it differs. Every row order."""
    import itertools
    from tests.fixtures.divergence_rows import FAMILY_ROWS

    base = FAMILY_ROWS[family]()
    for rows in itertools.permutations(base):
        rows = list(rows)
        rep = _canon(derive_report_findings(rows))
        dash = _canon(derive_dashboard_scoring_findings(rows))
        assert rep == dash, (rep, dash)
        hc = [n for (_, _, sev, _), n in rep.items() if sev in ("HIGH", "CRITICAL")]
        if collapses:
            assert hc == [1], rep
        else:
            assert sum(rep.values()) >= 3, rep


def test_r2_wr01_dashboard_uses_the_report_dedupe_key():
    """The report's key function is the one both surfaces call."""
    from quirk.dashboard.api import finding_derivation
    from quirk.engine import findings_evaluator

    assert finding_derivation.report_dedupe_key is findings_evaluator.report_dedupe_key


# ---------------------------------------------------------------------------
# Iteration 2 IN-01: the HTTP rewrite's "blocked" verdict reads the same
# predicate as the TLS row's own "TLS handshake blocked assessment"
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("scan_error", ["TIMEOUT: timed out",
                                        "TLS_HANDSHAKE_FAILED: handshake failure"])
@pytest.mark.parametrize("tls_first", [False, True], ids=["http_first", "tls_first"])
def test_r2_in01_http_beside_scan_error_blocked_row_is_one_blocked_finding(
        scan_error, tls_first):
    rows = [_ep(id=40, host="10.256.6.1", protocol="HTTP"),
            _ep(id=41, host="10.256.6.1", scan_error=scan_error)]
    if tls_first:
        rows.reverse()
    rep, dash = _both(rows)
    assert rep == dash, (rep, dash)
    assert rep == Counter({("10.256.6.1", 443, "MEDIUM", "TLS handshake blocked assessment"): 1}), rep


def test_r2_in01_post_handshake_failure_sibling_stays_tls():
    """A row that completed the handshake is not blocked, with or without the
    stored blocker (Phase 256 A-05)."""
    from quirk.engine.findings_evaluator import _http_sibling_verdict

    for blocker in (None, "TIMEOUT"):
        row = _ep(id=42, tls_version="TLSv1.2", scan_error="TIMEOUT: timed out",
                  tls_blocker_reason=blocker)
        assert _http_sibling_verdict(row) == "tls"


# ---------------------------------------------------------------------------
# Iteration 2 IN-04: one severity rank, and the "higher severity wins" branch
# ---------------------------------------------------------------------------
def test_r2_in04_one_severity_rank_shared_by_both_dedupes():
    from quirk.dashboard.api import finding_derivation
    from quirk.engine import findings_evaluator

    assert not hasattr(finding_derivation, "_SEVERITY_RANK")
    assert finding_derivation.severity_outranks is findings_evaluator.severity_outranks


def test_r2_in04_report_dedupe_keeps_the_later_higher_severity():
    from quirk.engine.findings_evaluator import _dedupe_findings

    base = dict(host="h", port=443, title="T", recommendation="R", description="d")
    out = _dedupe_findings([dict(base, severity="LOW"), dict(base, severity="HIGH")])
    assert [f["severity"] for f in out] == ["HIGH"]


def test_r2_in04_dashboard_dedupe_keeps_the_later_higher_severity():
    """No fixture input reaches this branch on the dashboard (its items are
    sorted by severity before the dedupe), so the items are built directly."""
    from quirk.dashboard.api.finding_derivation import _rewrite_and_dedupe
    from quirk.dashboard.api.schemas import FindingItem

    rows = [_ep(id=50, host="10.256.7.1"), _ep(id=51, host="10.256.7.1")]
    items = [FindingItem(id=r.id, host=r.host, port=443, severity=sev, title="T",
                         protocol="TLS", description="d", remediation="R")
             for r, sev in zip(rows, ("LOW", "HIGH"))]
    out = _rewrite_and_dedupe(rows, list(zip(items, rows)))
    assert [(f.severity, f.id) for f in out] == [("HIGH", 51)]


# ---------------------------------------------------------------------------
# WR-05: a rewritten HTTP finding describes what its title says
# ---------------------------------------------------------------------------
_BLOCKED = "TLS handshake blocked assessment"


def _plaintext_claim(text: str) -> bool:
    """The two HTTP findings' claims that the service itself is plaintext."""
    t = (text or "").lower()
    return ("responds to plaintext http" in t or "transit unencrypted" in t
            or "accessible over plaintext http" in t)


@pytest.mark.parametrize("tls_first", [False, True], ids=["http_first", "tls_first"])
def test_wr05_http_beside_blocked_tls_row_is_one_blocked_finding(tls_first):
    from tests.fixtures.divergence_rows import FAMILY_ROWS

    rows = FAMILY_ROWS["http_on_tls_port_with_blocked_pair"]()
    if tls_first:
        rows.reverse()
    rep = [f for f in derive_report_findings(rows) if f["title"] == _BLOCKED]
    dash = [f for f in derive_dashboard_scoring_findings(rows) if f["title"] == _BLOCKED]
    assert len(rep) == 1 and len(dash) == 1, (rep, dash)
    assert not _plaintext_claim(rep[0]["description"])
    assert not _plaintext_claim(dash[0]["description"])
    assert dash[0]["protocol"] == "TLS"


def test_wr05_rewritten_blocked_finding_alone_has_tls_text():
    from tests.fixtures.divergence_rows import FAMILY_ROWS

    rows = FAMILY_ROWS["http_on_tls_port_with_blocker_only_sibling"]()
    rep = [f for f in derive_report_findings(rows) if f["title"] == _BLOCKED]
    dash = [f for f in derive_dashboard_scoring_findings(rows) if f["title"] == _BLOCKED]
    assert len(rep) == 1 and len(dash) == 1
    assert not _plaintext_claim(rep[0]["description"]), rep[0]["description"]
    assert not _plaintext_claim(dash[0]["description"]), dash[0]["description"]
    assert dash[0]["protocol"] == "TLS"
    assert "protocol" not in rep[0]  # report dicts never carried one


def test_wr05_rewritten_mtls_finding_alone_has_tls_text():
    """Two HTTP rows and an mTLS blocker whose row also errored after the
    handshake (no mTLS INFO of its own): the rewritten INFO is kept and must
    not describe plaintext HTTP."""
    rows = [_ep(id=30, host="10.256.5.1", protocol="HTTP"),
            _ep(id=31, host="10.256.5.1", tls_version="TLSv1.2",
                scan_error="TLS_ERROR: late failure",
                tls_blocker_reason="MTLS_REQUIRED")]
    rep = [f for f in derive_report_findings(rows) if f["title"] == "mTLS required"]
    dash = [f for f in derive_dashboard_scoring_findings(rows)
            if f["title"] == "mTLS required"]
    assert len(rep) == 1 and len(dash) == 1, (rep, dash)
    assert not _plaintext_claim(rep[0]["description"]), rep[0]["description"]
    assert not _plaintext_claim(dash[0]["description"]), dash[0]["description"]
    assert dash[0]["protocol"] == "TLS"
    assert "client certificate" in rep[0]["description"]
    assert "client certificate" in dash[0]["description"]


# ---------------------------------------------------------------------------
# WR-06: one undersized-ECDSA predicate; size 0 is unknown, not undersized
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("alg,size,want", [
    ("ECDSA", 224, True), ("ecdsa", 192, True), (" ECDSA ", 255, True),
    ("ECDSA", 256, False), ("ECDSA", 384, False),
    ("ECDSA", 0, False), ("ECDSA", None, False), ("ECDSA", True, False),
    ("ECDSA", "224", False), ("RSA", 224, False), (None, 224, False),
])
def test_wr06_is_undersized_ecdsa_truth_table(alg, size, want):
    from quirk.util.weak_crypto import is_undersized_ecdsa
    assert is_undersized_ecdsa(alg, size) is want


def test_wr06_ecdsa_size_0_is_the_quantum_vulnerable_medium_on_both_surfaces():
    from tests.fixtures.divergence_rows import FAMILY_ROWS

    rep, dash = _both(FAMILY_ROWS["ecdsa_size_0"]())
    for got in (rep, dash):
        titles = {(sev, t) for (_h, _p, sev, t) in got}
        assert ("HIGH", "TLS certificate uses undersized ECDSA key") not in titles, got
        assert ("MEDIUM", "TLS certificate uses quantum-vulnerable ECDSA key") in titles, got


def test_wr06_ecdsa_224_stays_high_on_both_surfaces():
    rows = [_ep(id=40, host="10.256.6.1", cert_pubkey_alg="ECDSA", cert_pubkey_size=224,
                tls_version="TLSv1.3")]
    rep, dash = _both(rows)
    key = ("10.256.6.1", 443, "HIGH", "TLS certificate uses undersized ECDSA key")
    assert rep[key] == 1 and dash[key] == 1
    assert not any(k[3] == "TLS certificate uses quantum-vulnerable ECDSA key"
                   for k in list(rep) + list(dash))


# ---------------------------------------------------------------------------
# WR-03: post-handshake classification is honest about what it observed
# ---------------------------------------------------------------------------
_ENUM = "TLS capability enumeration incomplete"


def test_wr03_http_beside_d18_mtls_row_is_one_info():
    """An mTLS rejection recorded as a scan error with no blocker (the D-18
    shape) is still mTLS to the HTTP rewrite, as a stored row with the
    blocker is."""
    from tests.fixtures.divergence_rows import FAMILY_ROWS

    rows = FAMILY_ROWS["http_on_tls_port_with_mtls_no_blocker"]()
    host = rows[0].host
    want = Counter({(host, 443, "INFO", "mTLS required"): 1})
    rep, dash = _both(rows)
    assert rep == want, rep
    assert dash == want, dash


def test_wr03_enumeration_incomplete_text_claims_only_what_every_path_observed():
    """The finding is reached from the scanner's outer except too (malformed
    certificate after the handshake), where the certificate was not recorded
    and enumeration never ran: the text must not claim either."""
    row = _ep(id=50, host="10.256.7.1", tls_version="TLSv1.2",
              scan_error="TLS_ERROR: error parsing asn1 value",
              tls_blocker_reason="TLS_ERROR")
    rep = [f for f in derive_report_findings([row]) if f["title"] == _ENUM]
    dash = [f for f in derive_dashboard_scoring_findings([row]) if f["title"] == _ENUM]
    assert len(rep) == 1 and len(dash) == 1
    for text in (rep[0]["description"], dash[0]["description"]):
        low = text.lower()
        assert "certificate and negotiated version were observed" not in low
        assert "enumeration of supported versions and cipher suites failed" not in low
        assert "negotiated version" in low and "may not have been recorded" in low


# ---------------------------------------------------------------------------
# Iteration 3 WR-02: the equal-severity survivor describes the WEAKEST row
# ---------------------------------------------------------------------------
_R3_CASES = (
    # (kind, the rows' differing values, family title prefix, expected text)
    ("rsa", (512, 1024, 768), "TLS certificate uses undersized RSA key",
     "Certificate uses a 512-bit RSA key"),
    ("ecdsa", (192, 224), "TLS certificate uses undersized ECDSA key",
     "Certificate uses a 192-bit ECDSA key"),
    ("tls", ("TLSv1", "TLSv1.1"), "Legacy TLS version",
     "Legacy TLS version: TLSv1 |"),
)


def _r3_rows(kind, values):
    from tests.fixtures.divergence_rows import _tls
    if kind == "rsa":
        return [_tls("h", cert_pubkey_alg="RSA", cert_pubkey_size=v) for v in values]
    if kind == "ecdsa":
        return [_tls("h", cert_pubkey_alg="ECDSA", cert_pubkey_size=v) for v in values]
    return [_tls("h", tls_version=v, tls_supported_versions=v) for v in values]


@pytest.mark.parametrize("kind,values,family,want", _R3_CASES,
                         ids=[c[0] for c in _R3_CASES])
def test_r3_wr02_equal_severity_survivor_is_the_weakest_row(kind, values, family, want):
    """One item per address (unchanged), and in every row order it describes
    the weakest row: 512 of RSA 512/1024/768, 192 of ECDSA 192/224, TLSv1 of
    TLSv1/TLSv1.1 (a string compare showed the 1024-bit key)."""
    import itertools
    from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
    for perm in itertools.permutations(values):
        items = derive_dashboard_finding_items(_r3_rows(kind, perm))
        fam = [f"{f.title} | {f.description}" for f in items
               if f.title.startswith(family)]
        assert len(fam) == 1, (perm, fam)
        assert want in fam[0], (perm, fam)
