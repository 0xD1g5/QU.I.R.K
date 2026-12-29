"""Phase 278 plan 05 Task 3 (D-18, D-35, D-38, D-40, D-45, D-48): the broker weak-suite finding, its counter, its text.

A broker TLS row whose complete check found a weak accepted suite raises "Weak cipher suite on broker
TLS endpoint" also when the stored suite is better; the finding and the evidence counter use one row
predicate; the text is true for the kind of suite found; names are untrusted (pushed payloads).
"""
from __future__ import annotations

import itertools
import time
from datetime import datetime

import pytest

import run_scan
from quirk.dashboard.api.finding_derivation import derive_dashboard_scoring_findings
from quirk.engine.findings_evaluator import derive_report_findings, evaluate_broker_endpoints
from quirk.intelligence.evidence import build_evidence_summary
from quirk.models import CryptoEndpoint
from quirk.scanner import tls_suite_check as tsc
from quirk.util import weak_crypto as wc

TITLE = "Weak cipher suite on broker TLS endpoint"
REF = datetime(2026, 12, 28)
GOOD = "TLS_AES_256_GCM_SHA384"
GOOD12 = "TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256"
RSA_KX = "TLS_RSA_WITH_AES_128_CBC_SHA"
HOST = "10.9.8.7"


def _row(label="KAFKA-TLS", *, port=9093, version="TLSv1.3", suite=GOOD, check=None, names=None, rid=None, **kw):
    ep = CryptoEndpoint(host=HOST, port=port, protocol=label, tls_version=version, cipher_suite=suite,
                        tls_suite_check=check, tls_weak_suites=names, scanned_at=REF, **kw)
    if rid is not None:
        ep.id = rid
    return ep


def _finds(eps, deriver):
    return [f for f in deriver(eps) if f.get("title") == TITLE]


def _rec(f):
    """The recommendation: the report calls it ``recommendation``, the dashboard ``remediation``."""
    return f.get("recommendation") or f.get("remediation") or ""


def _both(eps_fn):
    """The finding list of the title from the report deriver and the dashboard deriver, on fresh rows."""
    return (_finds(eps_fn(), derive_report_findings), _finds(eps_fn(), derive_dashboard_scoring_findings))


def _counter(eps):
    return build_evidence_summary(eps, [], reference_utc=REF)


# ---------------------------------------------------------------- the row predicate
def test_the_row_predicate():
    f = wc.has_weak_tls_suite
    assert f(_row(check="weak", names=RSA_KX))
    assert f(_row(check="weak", version=None, suite=None, names=RSA_KX))          # D-40: no version needed for weak
    assert f(_row(suite=RSA_KX))                                                   # stored suite, with a version
    assert not f(_row(suite=RSA_KX, version=None))                                 # stored-suite leg needs a version
    assert not f(_row(check="clean")) and not f(_row(check=None))
    assert not f(_row(suite="TLS_ECDHE_RSA_WITH_AES_128_CBC_SHA"))
    assert not f(_row(suite="TLS_DHE_RSA_WITH_AES_128_CBC_SHA"))


# ---------------------------------------------------------------- the finding, one row per kind
KIND_ROWS = {
    "rsa_key_exchange": ("TLS_RSA_WITH_AES_128_CBC_SHA", ["RSA key exchange", "no forward secrecy", "quantum-vulnerable"], []),
    "null": ("TLS_ECDHE_RSA_WITH_NULL_SHA", ["NULL suites do not encrypt"], ["RSA key exchange", "forward secrecy", "quantum-vulnerable"]),
    "anonymous": ("TLS_DH_anon_WITH_AES_128_CBC_SHA", ["do not authenticate the server"], ["RSA key exchange", "forward secrecy", "quantum-vulnerable", "NULL"]),
    "export": ("TLS_DHE_RSA_EXPORT_WITH_DES40_CBC_SHA", ["Export-grade"], ["RSA key exchange", "forward secrecy"]),
    "des": ("TLS_DHE_RSA_WITH_DES_CBC_SHA", ["DES is broken"], ["RSA key exchange", "forward secrecy"]),
    "3des": ("TLS_ECDHE_RSA_WITH_3DES_EDE_CBC_SHA", ["3DES is broken"], ["RSA key exchange", "forward secrecy", "quantum-vulnerable"]),
    "rc4": ("TLS_ECDHE_RSA_WITH_RC4_128_SHA", ["RC4 is broken"], ["RSA key exchange", "forward secrecy"]),
    "rc2": ("TLS_DHE_RSA_EXPORT_WITH_RC2_CBC_40_MD5", ["RC2"], ["RSA key exchange", "forward secrecy"]),
    "idea": ("TLS_DHE_RSA_WITH_IDEA_CBC_SHA", ["IDEA is broken"], ["RSA key exchange", "forward secrecy"]),
    "md5": ("TLS_ECDHE_RSA_WITH_RC4_128_MD5", ["MD5"], ["RSA key exchange", "forward secrecy"]),
    "ecdhe_3des": ("TLS_ECDHE_RSA_WITH_3DES_EDE_CBC_SHA", ["3DES"], ["RSA key exchange", "non-PFS", "forward secrecy"]),
}


@pytest.mark.parametrize("kind", sorted(KIND_ROWS))
def test_one_high_with_its_own_true_sentences_on_both_derivers_for_a_better_stored_suite(kind):
    suite, must, must_not = KIND_ROWS[kind]
    assert wc.is_weak_tls_suite(suite), suite
    rep, dash = _both(lambda: [_row(check="weak", names=suite)])
    assert len(rep) == len(dash) == 1
    for f in rep + dash:
        assert f["severity"] == "HIGH" and (f["host"], f["port"]) == (HOST, 9093)
        text = f["description"] + " " + _rec(f) + " " + f["quantum_risk"]
        for frag in must:
            assert frag in f["description"], (frag, f["description"])
        for frag in must_not:
            assert frag not in text, (frag, text)
        assert suite in f["description"] and "stronger suite is also offered" in f["description"]
        assert GOOD not in text  # the unflagged stored suite is never named
    assert rep[0]["description"] == dash[0]["description"] and _rec(rep[0]) == _rec(dash[0])
    assert rep[0]["quantum_risk"] == dash[0]["quantum_risk"]


def test_the_most_important_fact_is_in_the_first_120_characters():
    for kind, (suite, must, _) in KIND_ROWS.items():
        (f,) = _finds([_row(check="weak", names=suite)], derive_report_findings)
        assert f["description"].startswith("Accepts weak TLS suites:"), kind
        assert len(f["description"].split(". ")[0]) <= 120, (kind, f["description"])
        assert "http://" not in f["description"] and "https://" not in f["description"]


def test_the_old_wording_is_gone_and_the_quantum_sentence_follows_the_kind():
    (rsa,) = _finds([_row(check="weak", names=RSA_KX)], derive_report_findings)
    (null,) = _finds([_row(check="weak", names="TLS_ECDHE_RSA_WITH_NULL_SHA")], derive_report_findings)
    assert "non-PFS RSA key-exchange" not in rsa["description"]
    assert "Shor" in rsa["quantum_risk"] and "Shor" not in null["quantum_risk"]
    assert "RSA" not in null["quantum_risk"] and "ML-KEM" not in _rec(null)
    assert "ML-KEM" in _rec(rsa)


def test_several_kinds_together_each_get_their_sentence():
    names = ",".join(sorted([RSA_KX, "TLS_ECDHE_RSA_WITH_NULL_SHA", "TLS_DH_anon_WITH_AES_128_CBC_SHA",
                             "TLS_RSA_EXPORT_WITH_RC4_40_MD5", "TLS_ECDHE_RSA_WITH_3DES_EDE_CBC_SHA"]))
    (f,) = _finds([_row(check="weak", names=names)], derive_report_findings)
    d = f["description"]
    for frag in ("NULL suites do not encrypt", "do not authenticate the server", "Export-grade", "RC4", "3DES",
                 "RSA key exchange gives no forward secrecy"):
        assert frag in d, frag


def test_stored_flagged_suite_is_named_and_no_stronger_note():
    (f,) = _finds([_row(version="TLSv1.2", suite=RSA_KX)], derive_report_findings)
    assert RSA_KX in f["description"] and "stronger suite" not in f["description"]


def test_verdict_null_clean_and_a_good_suite_raise_nothing_and_two_rows_one_port_give_one_finding():
    assert _finds([_row(check=None)], derive_report_findings) == []
    assert _finds([_row(check="clean")], derive_report_findings) == []
    rows = lambda: [_row("KAFKA-TLS", check="weak", names=RSA_KX), _row("AMQPS", check="weak", names=RSA_KX)]
    assert [len(x) for x in _both(rows)] == [1, 1]


def test_a_row_with_a_weak_verdict_and_no_version_is_a_finding_and_one_charge_and_not_plaintext():
    mk = lambda: [_row(version=None, suite=None, check="weak", names=RSA_KX)]
    assert [len(x) for x in _both(mk)] == [1, 1]
    ev = _counter(mk())
    assert ev["motion_broker_weak_cipher_count"] == 1
    assert ev["motion_broker_plaintext_count"] == 0 and ev["motion_email_starttls_missing_count"] == 0
    assert ev["motion_broker_weak_tls_count"] == 0


def test_the_counter_charges_a_better_stored_suite_with_a_weak_verdict_once_per_port():
    ev = _counter([_row("KAFKA-TLS", check="weak", names=RSA_KX), _row("AMQPS", check="weak", names=RSA_KX)])
    assert ev["motion_broker_weak_cipher_count"] == 1
    assert _counter([_row(check="clean")])["motion_broker_weak_cipher_count"] == 0


def test_finding_and_counter_agree_on_every_name():
    from tests.test_tls_suite_check_278 import _all_suite_names

    names = _all_suite_names()
    assert len(names) > 400
    for n in names:
        eps = [_row(version="TLSv1.2", suite=n)]
        found = bool(_finds(eps, derive_report_findings))
        charged = _counter(eps)["motion_broker_weak_cipher_count"] > 0
        assert found == charged == wc.is_weak_tls_suite(n), n


def test_every_plan_01_counter_charge_is_kept():
    """Every stored suite the old counter charged still is, and still raises a finding now."""
    from tests.test_tls_suite_check_278 import _all_suite_names, _old_counter

    lost = [n for n in _all_suite_names()
            if _old_counter(n) and not _counter([_row(version="TLSv1.2", suite=n)])["motion_broker_weak_cipher_count"]]
    assert lost == []


# ---------------------------------------------------------------- untrusted names (D-45)
HOSTILE = {
    "markup": "<script>alert(1)</script>,TLS_RSA_WITH_AES_128_CBC_SHA",
    "newline": "TLS_RSA_WITH_AES_128_CBC_SHA\nINJECT,TLS_RSA_WITH_NULL_SHA",
    "pipe": "TLS_RSA_WITH_AES_128_CBC_SHA|x,TLS_RSA_WITH_NULL_SHA",
    "control": "TLS_RSA_WITH_AES_128_CBC_SHA\x00\x1b[31m,TLS_RSA_WITH_NULL_SHA",
    "long_name": "A" * 5000 + ",TLS_RSA_WITH_NULL_SHA",
    "unflagged": "TLS_ECDHE_RSA_WITH_AES_128_GCM_SHA256,TLS_RSA_WITH_NULL_SHA",
    "five_hundred": ",".join("TLS_RSA_WITH_X%03d_CBC_SHA" % i for i in range(500)),
    "one_mb": "TLS_RSA_WITH_NULL_SHA," + "B" * 1_000_000,
    "ten_thousand": ",".join("TLS_RSA_WITH_Y%05d_CBC_SHA" % i for i in range(10_000)),
    "bad_more": "TLS_RSA_WITH_NULL_SHA,+99999999999 more,+<b> more",
    "empty_commas": ",,,,,",
    "http_url": "http://evil.example/TLS_RSA_WITH_NULL_SHA,TLS_RSA_WITH_NULL_SHA",
}


@pytest.mark.parametrize("key", sorted(HOSTILE))
def test_pushed_names_give_a_clean_bounded_text_within_a_time_bound(key):
    raw = HOSTILE[key]
    t0 = time.monotonic()
    rep = _finds([_row(check="weak", names=raw)], derive_report_findings)
    dash = _finds([_row(check="weak", names=raw)], derive_dashboard_scoring_findings)
    ev = _counter([_row(check="weak", names=raw)])
    assert time.monotonic() - t0 < 2.0, key
    assert len(rep) == len(dash) == 1 and ev["motion_broker_weak_cipher_count"] == 1
    for f in rep + dash:
        text = f["description"] + _rec(f) + f["quantum_risk"]
        assert len(text) < 3000, (key, len(text))
        assert not any(ch in text for ch in "<>\n\x00\x1b|"), key
        assert "http://" not in text and "https://" not in text and "INJECT" not in text and "alert" not in text
        assert "AAAA" not in text and "BBBB" not in text
        assert GOOD12 not in text
    if key in ("markup", "newline", "pipe", "control", "unflagged", "http_url"):
        assert "TLS_RSA_WITH_NULL_SHA" in rep[0]["description"] or "TLS_RSA_WITH_AES_128_CBC_SHA" in rep[0]["description"]


def test_names_with_nothing_valid_say_so_and_keep_the_finding():
    (f,) = _finds([_row(check="weak", names="<b>,xx")], derive_report_findings)
    assert "names were not recorded" in f["description"] and "Shor" not in f["quantum_risk"]
    (g,) = _finds([_row(check="weak", names=None)], derive_report_findings)
    assert "names were not recorded" in g["description"]


def test_the_reader_logs_nothing(caplog):
    with caplog.at_level("DEBUG"):
        _finds([_row(check="weak", names="<script>SECRETPAYLOAD</script>,TLS_RSA_WITH_NULL_SHA")], derive_report_findings)
        tsc.parse_weak_names("SECRETPAYLOAD" * 100)
    assert "SECRETPAYLOAD" not in caplog.text


def test_the_name_reader_has_no_quadratic_cost():
    for raw in ("," * 1_000_000, "_" * 1_000_000, ("TLS_RSA_WITH_X," * 100_000), "+1 more," * 100_000):
        t0 = time.monotonic()
        tsc.parse_weak_names(raw)
        assert time.monotonic() - t0 < 1.0


# ---------------------------------------------------------------- merged rows and the finding agree (review of b0c10def)
WEAK_KINDS = {
    "null": "TLS_ECDHE_RSA_WITH_NULL_SHA",
    "anon": "TLS_DH_anon_WITH_AES_128_CBC_SHA",
    "export": "TLS_DHE_RSA_EXPORT_WITH_DES40_CBC_SHA",
    "ecdhe_3des": "TLS_ECDHE_RSA_WITH_3DES_EDE_CBC_SHA",
    "rc4": "TLS_DHE_RSA_WITH_RC4_128_SHA",
    "md5": "TLS_ECDHE_RSA_WITH_RC4_128_MD5",
}


def _merged(k, r, rd):
    kk, rr, dd = run_scan._dedupe_broker_api_error_rows(list(k), list(r), list(rd))
    return kk + rr + dd


def _assert_one_high_with(rows_fn, names, absent=()):
    for deriver in (derive_report_findings, derive_dashboard_scoring_findings, None):
        eps = rows_fn()
        if deriver is None:
            found = evaluate_broker_endpoints(eps)
        else:
            found = _finds(eps, deriver)
        found = [f for f in found if f.get("title") == TITLE]
        assert len(found) == 1 and found[0]["severity"] == "HIGH", (deriver, found)
        for n in names:
            assert n in found[0]["description"], (n, found[0]["description"])
        for n in absent:
            assert n not in found[0]["description"], n
    assert _counter(rows_fn())["motion_broker_weak_cipher_count"] == 1


@pytest.mark.parametrize("kind", sorted(WEAK_KINDS))
@pytest.mark.parametrize("order", ["weak_first", "rsa_first"])
def test_a_weak_kind_beside_an_rsa_key_exchange_row_keeps_one_high_naming_both(kind, order):
    weak = WEAK_KINDS[kind]

    def rows():
        a = _row("KAFKA-TLS", version="TLSv1.2", suite=weak, check="weak", names=weak)
        b = _row("REDIS-TLS", version="TLSv1.2", suite=RSA_KX, check="weak", names=RSA_KX)
        pair = (a, b) if order == "weak_first" else (b, a)
        for i, e in enumerate(pair):
            e._family_confirmed = True if i == 0 else None
        return _merged([pair[0]], [], [pair[1]])

    _assert_one_high_with(rows, [weak, RSA_KX])


@pytest.mark.parametrize("kind", sorted(WEAK_KINDS))
def test_stored_suites_only_without_names_keep_one_high_naming_both(kind):
    weak = WEAK_KINDS[kind]
    for first, second in ((weak, RSA_KX), (RSA_KX, weak)):
        def rows():
            return _merged([_row("KAFKA-TLS", version="TLSv1.2", suite=first)], [],
                           [_row("REDIS-TLS", version="TLSv1.2", suite=second)])
        _assert_one_high_with(rows, [weak, RSA_KX])


def test_weak_plus_unflagged_names_only_the_weak_one():
    def rows():
        return _merged([_row("KAFKA-TLS", version="TLSv1.2", suite=RSA_KX, check="weak", names=RSA_KX)], [],
                       [_row("REDIS-TLS", version="TLSv1.2", suite=GOOD12, check="clean")])
    _assert_one_high_with(rows, [RSA_KX], absent=[GOOD12])


def test_a_verdict_only_row_beside_a_stored_suite_row():
    weak = WEAK_KINDS["null"]
    for slots in itertools.permutations(range(3), 2):
        def rows():
            d = [[], [], []]
            d[slots[0]].append(_row(("KAFKA-TLS", "AMQPS", "REDIS-TLS")[slots[0]], version=None, suite=None,
                                    check="weak", names=weak))
            d[slots[1]].append(_row(("KAFKA-TLS", "AMQPS", "REDIS-TLS")[slots[1]], version="TLSv1.2", suite=RSA_KX))
            return _merged(*d)
        _assert_one_high_with(rows, [weak, RSA_KX])


def test_a_redis_pair_one_row_weak_by_verdict_the_other_by_stored_suite():
    weak = WEAK_KINDS["anon"]

    def rows():
        redis = _row("REDIS-TLS", port=6380, version="TLSv1.3", suite=GOOD, check="weak", names=weak)
        kafka = _row("KAFKA-TLS", port=6380, version="TLSv1.2", suite=RSA_KX)
        redis._family_confirmed = True
        return _merged([kafka], [], [redis])
    _assert_one_high_with(rows, [weak, RSA_KX])


def test_no_user_of_the_narrow_finding_predicate_is_left():
    import pathlib
    import re

    root = pathlib.Path(__file__).resolve().parent.parent
    hits = []
    for p in list((root / "quirk").rglob("*.py")) + [root / "run_scan.py"]:
        if re.search(r"is_weak_broker_cipher|is_counted_weak_broker_cipher", p.read_text(encoding="utf-8", errors="replace")):
            hits.append(str(p.relative_to(root)))
    assert hits == []
    assert not hasattr(wc, "is_weak_broker_cipher")
    from quirk.engine import findings_evaluator as fe
    assert not hasattr(fe, "is_weak_broker_cipher")


def test_closure_function_takes_the_labels_to_look_at():
    from quirk.intelligence.scope_signature import tls_suite_check_allows_closure

    weak_email = CryptoEndpoint(host="m", port=25, protocol="SMTP-STARTTLS", tls_suite_check="weak")
    clean_email = CryptoEndpoint(host="m", port=25, protocol="SMTP-STARTTLS", tls_suite_check="clean")
    weak_broker = _row(check="weak")
    assert tls_suite_check_allows_closure([weak_broker]) is False            # brokers by default, as before
    assert tls_suite_check_allows_closure([weak_email]) is True               # an email row is not looked at by default
    assert tls_suite_check_allows_closure([weak_email], {"SMTP-STARTTLS"}) is False
    assert tls_suite_check_allows_closure([clean_email], {"SMTP-STARTTLS"}) is True
    assert tls_suite_check_allows_closure([], {"SMTP-STARTTLS"}) is True


def test_a_name_cut_short_by_the_length_bound_is_not_read_as_a_name():
    """The field is cut before it is split; the piece the cut may have shortened is dropped."""
    head = "TLS_RSA_WITH_NULL_SHA,"
    raw = head + "x" * (tsc.MAX_WEAK_FIELD_LEN - 14 - len(head)) + ",TLS_RSA_WITH_AES_128_CBC_SHA"
    assert raw[: tsc.MAX_WEAK_FIELD_LEN].endswith(",TLS_RSA_WITH_")  # the cut lands inside the last name
    names, more = tsc.parse_weak_names(raw)
    assert names == ("TLS_RSA_WITH_NULL_SHA",) and more == 0


@pytest.mark.parametrize("order", [0, 1])
def test_two_stored_rows_of_one_port_give_one_finding_naming_both_whatever_the_order(order):
    """Rows stored before the scan-time merge (or a merged dashboard view) can still be two."""
    other = "TLS_ECDHE_RSA_WITH_NULL_SHA"

    def rows():
        a = _row("KAFKA-TLS", check="weak", names=RSA_KX, rid=1)
        b = _row("AMQPS", check="weak", names=other, rid=2)
        return [a, b] if order == 0 else [b, a]
    texts = []
    for deriver in (derive_report_findings, derive_dashboard_scoring_findings):
        found = _finds(rows(), deriver)
        assert len(found) == 1
        assert RSA_KX in found[0]["description"] and other in found[0]["description"]
        texts.append(found[0]["description"])
    assert texts[0] == texts[1]
