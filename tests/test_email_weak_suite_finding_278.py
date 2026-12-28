"""Phase 278 plan 06 Task 2 (D-19, D-35, D-40): the email weak-suite finding, its two counters, its text.

An email TLS row (STARTTLS or implicit) whose complete check found a weak accepted suite raises "Weak cipher
suite on email TLS endpoint" also when the stored suite is better; the finding and both email counters use the
row predicate of the broker (``weak_crypto.has_weak_tls_suite``); the text comes from the broker's text function
and says "server", never "broker"; the MEDIUM "Non-PFS cipher suite" looks at the stored suite only and never fires
beside, or instead of, the HIGH for the same suite.
"""
from __future__ import annotations

from datetime import datetime

import pytest

from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import derive_report_findings, evaluate_email_endpoints
from quirk.intelligence.evidence import build_evidence_summary
from quirk.models import CryptoEndpoint
from quirk.util import weak_crypto as wc

HIGH = "Weak cipher suite on email TLS endpoint"
MEDIUM = "Non-PFS cipher suite on email TLS endpoint"
REF = datetime(2026, 12, 28)
GOOD = "TLS_AES_256_GCM_SHA384"
GOOD12 = "TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256"
RSA_KX = "TLS_RSA_WITH_AES_128_CBC_SHA"
HOST = "mail.example.test"
STARTTLS = ("SMTP-STARTTLS", 25)
IMPLICIT = ("SMTPS", 465)
KINDS = {"starttls": STARTTLS, "implicit": IMPLICIT}


def _row(kind="starttls", *, version="TLSv1.3", suite=GOOD, check=None, names=None, pfs=True, **kw):
    label, port = KINDS[kind]
    return CryptoEndpoint(host=HOST, port=port, protocol=label, service_detail=f"{label}:{port}",
                          tls_version=version, cipher_suite=suite, tls_suite_check=check, tls_weak_suites=names,
                          tls_pfs_supported=pfs, scanned_at=REF, **kw)


def _rec(f):
    return f.get("recommendation") or f.get("remediation") or ""


def _titles(findings, title):
    return [f for f in findings if f.get("title") == title]


def _both(rows_fn, title=HIGH):
    return (_titles(derive_report_findings(rows_fn()), title),
            _titles(derive_dashboard_scoring_findings(rows_fn()), title))


def _ev(rows):
    return build_evidence_summary(rows, [], reference_utc=REF)


def _counts(row):
    ev = _ev([row])
    return (ev["motion_email_weak_cipher_count"], ev["motion_email_plaintext_count"],
            ev["motion_email_starttls_missing_count"])


# ---------------------------------------------------------------- the finding, one row per kind
KIND_ROWS = {
    "rsa_key_exchange": ("TLS_RSA_WITH_AES_128_CBC_SHA", ["RSA key exchange", "no forward secrecy"], []),
    "null": ("TLS_ECDHE_RSA_WITH_NULL_SHA", ["NULL suites do not encrypt"], ["RSA key exchange", "forward secrecy"]),
    "anonymous": ("TLS_DH_anon_WITH_AES_128_CBC_SHA", ["do not authenticate the server"], ["RSA key exchange", "NULL"]),
    "export": ("TLS_DHE_RSA_EXPORT_WITH_DES40_CBC_SHA", ["Export-grade"], ["RSA key exchange"]),
    "3des": ("TLS_ECDHE_RSA_WITH_3DES_EDE_CBC_SHA", ["3DES is broken"], ["RSA key exchange", "forward secrecy"]),
    "rc4": ("TLS_ECDHE_RSA_WITH_RC4_128_SHA", ["RC4 is broken"], ["RSA key exchange", "forward secrecy"]),
}


@pytest.mark.parametrize("kind", sorted(KINDS))
@pytest.mark.parametrize("name", sorted(KIND_ROWS))
def test_a_weak_suite_that_is_accepted_but_not_stored_raises_one_high_on_both_derivers(kind, name):
    suite, must, must_not = KIND_ROWS[name]
    assert wc.is_weak_tls_suite(suite)
    rep, dash = _both(lambda: [_row(kind, check="weak", names=suite)])
    assert len(rep) == len(dash) == 1
    for f in rep + dash:
        assert f["severity"] == "HIGH" and f["host"] == HOST and f["port"] == KINDS[kind][1]
        text = f["description"] + " " + _rec(f) + " " + f["quantum_risk"]
        for frag in must:
            assert frag in f["description"], (frag, f["description"])
        for frag in must_not:
            assert frag not in text, (frag, text)
        assert suite in f["description"] and "stronger suite is also offered" in f["description"]
        assert GOOD not in text
    assert rep[0]["description"] == dash[0]["description"]
    assert _rec(rep[0]) == _rec(dash[0]) and rep[0]["quantum_risk"] == dash[0]["quantum_risk"]
    # no MEDIUM beside it: the stored suite is a good one (TLS 1.3), and for a weak stored suite see below
    assert _both(lambda: [_row(kind, check="weak", names=suite)], MEDIUM) == ([], [])


@pytest.mark.parametrize("kind", sorted(KINDS))
@pytest.mark.parametrize("name", sorted(KIND_ROWS))
def test_the_email_texts_say_server_and_never_broker(kind, name):
    suite = KIND_ROWS[name][0]
    for stored in (False, True):
        rows = (lambda: [_row(kind, version="TLSv1.2", suite=suite, pfs=False)]) if stored else \
               (lambda: [_row(kind, check="weak", names=suite)])
        rep, dash = _both(rows)
        assert len(rep) == len(dash) == 1
        for f in rep + dash:
            text = " ".join(str(f.get(k, "")) for k in ("title", "description", "recommendation", "remediation", "quantum_risk"))
            assert "broker" not in text.lower(), text
            assert "email" in f["title"]
    # the unconfirmed-type sentence of a broker row never reaches an email row
    (f,) = _both(lambda: [_row(kind, check="weak", names=KIND_ROWS[name][0])])[0]
    assert "Kafka" not in f["description"] and "AMQP" not in f["description"] and "Redis" not in f["description"]


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_a_stored_flagged_suite_raises_the_high_and_never_the_medium_beside_it(kind):
    """Every kind of flagged stored suite: exactly one HIGH, no MEDIUM for that suite, on both derivers."""
    for name, (suite, _, _) in sorted(KIND_ROWS.items()):
        rows = lambda: [_row(kind, version="TLSv1.2", suite=suite, pfs=False)]
        assert tuple(len(x) for x in _both(rows)) == (1, 1), name
        assert _both(rows, MEDIUM) == ([], []), name


def test_a_null_or_anonymous_stored_suite_is_not_called_an_ecdhe_suite_any_more():
    """Before this phase a NULL or anonymous stored suite with pfs False fell into the MEDIUM 'advertises ECDHE'."""
    for suite in ("TLS_ECDHE_RSA_WITH_NULL_SHA", "TLS_DH_anon_WITH_AES_128_CBC_SHA", "TLS_ECDH_anon_WITH_NULL_SHA"):
        rows = lambda: [_row("implicit", version="TLSv1.2", suite=suite, pfs=False)]
        assert tuple(len(x) for x in _both(rows)) == (1, 1), suite
        assert _both(rows, MEDIUM) == ([], []), suite
        assert _counts(rows()[0])[0] == 1, suite


def test_the_medium_still_fires_for_a_sound_but_not_forward_secret_stored_suite():
    rows = lambda: [_row("starttls", version="TLSv1.2", suite=GOOD12, pfs=False)]
    assert _both(rows) == ([], [])
    assert tuple(len(x) for x in _both(rows, MEDIUM)) == (1, 1)


def test_a_sound_stored_suite_and_another_weak_suite_gives_both_findings_about_two_suites():
    rows = lambda: [_row("implicit", version="TLSv1.2", suite=GOOD12, pfs=False, check="weak", names=RSA_KX)]
    rep, dash = _both(rows)
    med_rep, med_dash = _both(rows, MEDIUM)
    assert len(rep) == len(dash) == len(med_rep) == len(med_dash) == 1
    # the HIGH names the weak suite only, never the sound stored one
    for f in rep + dash:
        assert RSA_KX in f["description"] and GOOD12 not in f["description"]
    assert _counts(rows()[0])[0] == 1


def test_the_high_text_for_a_flagged_stored_suite_names_it_and_is_the_text_of_the_shared_function():
    (rep,), (dash,) = _both(lambda: [_row("starttls", version="TLSv1.2", suite=RSA_KX, pfs=False)])
    assert rep["description"].startswith("Accepts weak TLS suites: RSA key exchange (no forward secrecy).")
    assert f"Accepted: {RSA_KX}." in rep["description"]
    assert "stronger suite is also offered" not in rep["description"]  # nothing better is stored
    assert rep["description"] == dash["description"] and "Shor" in rep["quantum_risk"]
    assert "non-PFS RSA key-exchange" not in rep["description"]  # the old text, gone


def test_the_important_fact_is_in_the_first_120_characters_for_every_kind():
    for kind in KINDS:
        for name, (suite, _, _) in KIND_ROWS.items():
            (f,) = _both(lambda: [_row(kind, check="weak", names=suite)])[0]
            first = f["description"][:120]
            assert first.startswith("Accepts weak TLS suites:"), (name, first)
            assert len(f["description"].split(". ")[0]) <= 120, (name, f["description"])


# ---------------------------------------------------------------- D-40: weak without a version
@pytest.mark.parametrize("kind", sorted(KINDS))
def test_a_weak_verdict_without_a_version_raises_the_finding_and_is_never_plaintext_or_starttls_missing(kind):
    rows = lambda: [_row(kind, version=None, suite=None, pfs=None, check="weak", names=RSA_KX)]
    rep, dash = _both(rows)
    assert len(rep) == len(dash) == 1 and rep[0]["description"] == dash[0]["description"]
    assert "stronger suite" not in rep[0]["description"]  # nothing is stored, so nothing is called stronger
    assert RSA_KX in rep[0]["description"]
    assert _counts(rows()[0]) == (1, 0, 0)
    # and the Data in Motion page's own finding for a missing STARTTLS is not raised for it
    assert _titles(derive_report_findings(rows()), "Mail service does not offer STARTTLS") == []


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_a_clean_verdict_without_a_version_keeps_being_counted_as_before(kind):
    """D-40 does not name it: unchanged and ledgered (a TLS 1.0/1.1-only server with sound suites)."""
    row = _row(kind, version=None, suite=None, pfs=None, check="clean")
    expected = (0, 0, 1) if kind == "starttls" else (0, 1, 0)
    assert _counts(row) == expected
    assert _both(lambda: [_row(kind, version=None, suite=None, pfs=None, check="clean")]) == ([], [])


@pytest.mark.parametrize("kind", sorted(KINDS))
def test_a_row_without_verdict_and_version_is_counted_as_before(kind):
    row = _row(kind, version=None, suite=None, pfs=None)
    assert _counts(row) == ((0, 0, 1) if kind == "starttls" else (0, 1, 0))


# ---------------------------------------------------------------- the counters follow the finding
def _old_finding(cipher_suite, tls_version="TLSv1.2"):
    """The rule of ``_email_pairs`` before Phase 278 (copied for the superset check; the old HIGH condition)."""
    cipher = (cipher_suite or "").upper()
    is_rsa_kex = (
        cipher.startswith("TLS_RSA_WITH_") or "AES128-SHA" in cipher or "AES256-SHA" in cipher
        or "3DES" in cipher or "RC4" in cipher
    ) and "ECDHE" not in cipher and "DHE-" not in cipher
    return bool(is_rsa_kex and tls_version)


def _old_starttls_counter(cipher_suite):
    cipher = (cipher_suite or "").upper()
    return bool(cipher and (cipher.startswith("TLS_RSA_WITH_") or wc.is_weak_cipher(cipher)))


def _old_implicit_counter(cipher_suite):
    cipher = (cipher_suite or "").upper()
    return bool(cipher and (cipher.startswith("TLS_RSA_WITH_") or any(s in cipher for s in ("3DES", "RC4"))))


def _all_names():
    from sslyze.plugins.openssl_cipher_suites import cipher_suites as cs

    names = set()
    for m in (cs._SSLV2_OPENSSL_TO_RFC_NAMES_MAPPING, cs._TLS_OPENSSL_TO_RFC_NAMES_MAPPING):
        names |= set(m) | set(m.values())
    names |= {"DES-CBC3-SHA", "EDH-RSA-DES-CBC3-SHA", "AES128-SHA", "AES256-SHA", "ECDHE-RSA-AES128-SHA",
              "ECDHE-RSA-AES256-SHA", "DHE-RSA-AES128-SHA", "ECDHE-RSA-AES128-GCM-SHA256", "AES128-GCM-SHA256",
              "ECDHE-RSA-DES-CBC3-SHA", "RC4-SHA", "ECDHE-RSA-RC4-SHA", GOOD, "TLS_CHACHA20_POLY1305_SHA256",
              "TLS_ECDHE_RSA_WITH_NULL_SHA", "TLS_DH_anon_WITH_AES_128_CBC_SHA"}
    return sorted(names)


def test_over_every_suite_name_the_finding_and_both_counters_agree_and_no_old_charge_is_lost():
    names = _all_names()
    assert len(names) > 300
    lost, disagree = [], []
    for n in names:
        found = {}
        for kind in KINDS:
            row = _row(kind, version="TLSv1.2", suite=n, pfs=False)
            high = len(_titles(evaluate_email_endpoints([row]), HIGH))
            found[kind] = (high, _counts(row)[0])
        (h1, c1), (h2, c2) = found["starttls"], found["implicit"]
        if not (h1 == h2 == c1 == c2):
            disagree.append((n, found))
        if (_old_finding(n) and not h1) or (_old_starttls_counter(n) and not c1) or (_old_implicit_counter(n) and not c2):
            lost.append(n)
    assert not disagree, disagree[:5]
    assert not lost, lost


def test_the_old_finding_and_the_old_counters_are_subsets_of_the_shared_predicate():
    for n in _all_names():
        if _old_finding(n) or _old_starttls_counter(n) or _old_implicit_counter(n):
            assert wc.is_weak_tls_suite(n), n


def test_a_verdict_weak_row_is_one_weak_cipher_charge_and_the_finding_agrees_on_every_surface():
    for kind in KINDS:
        rows = lambda: [_row(kind, check="weak", names=RSA_KX)]
        assert _counts(rows()[0])[0] == 1
        assert len(_titles(derive_report_findings(rows()), HIGH)) == 1
        assert len(_titles(derive_dashboard_scoring_findings(rows()), HIGH)) == 1


def test_a_clean_verdict_or_an_unflagged_stored_suite_raises_nothing_and_counts_nothing():
    for kind in KINDS:
        for check in (None, "clean"):
            row = _row(kind, version="TLSv1.3", suite=GOOD, check=check)
            assert _counts(row)[0] == 0
            assert _both(lambda: [_row(kind, check=check)]) == ([], [])


def test_rows_of_one_host_port_name_every_weak_suite_each_recorded():
    """Two rows at one host:port (a re-scan merged into one estate) each record a different weak suite; the text
    names both, so no suite goes unnamed whichever row the finding is paired with."""
    null = "TLS_ECDHE_RSA_WITH_NULL_SHA"
    rows = lambda: [_row("implicit", check="weak", names=RSA_KX), _row("implicit", check="weak", names=null)]
    for finds in (derive_report_findings(rows()), derive_dashboard_scoring_findings(rows())):
        highs = _titles(finds, HIGH)
        assert highs
        for f in highs:
            assert RSA_KX in f["description"] and null in f["description"], f["description"]
