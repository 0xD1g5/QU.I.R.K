"""Phase 276 D-47 (276-VERIFICATION gap): a weak Kerberos encryption type closes only
when every realm it was found in was read again. Real scanner rows and the real
``compute_closure``; stand-ins for the network only.
"""
from __future__ import annotations

import json

import pytest

from quirk.db import get_session, init_db
from quirk.intelligence.closure import compute_closure
from quirk.intelligence.scope_signature import kerberos_etype_realm
from quirk.models import CryptoEndpoint
from quirk.models import RemediationItemFingerprint as Fingerprint
from tests.test_kerberos_truth_276 import CHILD, FIRST, LDAP_CHILD, _Chain, _krb_error
from tests.test_review_fix_276 import _KRAW, _UNKNOWN, HOST, _krb_closure, _persist

_OTHER = json.loads(json.dumps(LDAP_CHILD).replace("DC=ad,DC=corp,DC=com", "DC=other,DC=lab"))
_NO_LDAP = {"ldap_status": "error", "error": "timeout"}


def _rows(monkeypatch, *, first=_UNKNOWN, other=None, ldap=_OTHER):
    """FIRST, then OTHER.LAB when the rootDSE names it, then the guess CHILD (AES only)."""
    kdc = {FIRST: first, CHILD: [18]}
    if other is not None:
        kdc["OTHER.LAB"] = other
    rows, _ = _Chain(monkeypatch, kdc=kdc, ldap=ldap).scan()
    return rows


def _etypes(rows):
    return {(json.loads(r.kerberos_scan_json)["realm"], tuple(json.loads(r.kerberos_scan_json)["etypes"]))
            for r in rows if r.kerberos_scan_json}


def _row(realm, etypes, **kw):
    name = {23: "rc4-hmac", 18: "aes256-cts-hmac-sha1-96"}
    sev = {23: "HIGH", 18: "SAFE"}
    rows = [CryptoEndpoint(host=HOST, port=88, protocol="KERBEROS", cert_pubkey_alg=name[e],
                           service_detail=f"etype:{e}:{name[e]}:{sev[e]}", **kw) for e in etypes]
    doc = {"etypes": etypes}
    if realm is not None:
        doc["realm"] = realm
    rows[0].kerberos_scan_json = json.dumps(doc)
    return rows


@pytest.mark.parametrize("answer", [_krb_error(29), _krb_error(68), _UNKNOWN],
                         ids=["krb-error-29", "krb-error-68", "principal-unknown"])
def test_another_realms_etypes_do_not_close_the_finding(monkeypatch, tmp_path, answer):
    first = _rows(monkeypatch, other=[23, 18])
    second = _rows(monkeypatch, other=answer)
    assert _etypes(first) == {("OTHER.LAB", (23, 18))} and _etypes(second) == {(CHILD, (18,))}
    assert all(r.scan_error is None for r in second)
    result = _krb_closure(tmp_path, first, second)
    assert "closed" not in result and result["refused_probe"] >= 1, result


def test_a_realm_no_longer_named_by_a_silent_directory_does_not_close(monkeypatch, tmp_path):
    first = _rows(monkeypatch, other=[23, 18])
    second = _rows(monkeypatch, ldap=_NO_LDAP)
    assert _etypes(second) == {(CHILD, (18,))}
    assert "closed" not in _krb_closure(tmp_path, first, second)


def test_the_first_realm_losing_its_probe_account_does_not_close(monkeypatch, tmp_path):
    first = _rows(monkeypatch, first=[23, 18])
    second = _rows(monkeypatch, ldap=_NO_LDAP)
    assert _etypes(first) == {(FIRST, (23, 18))} and _etypes(second) == {(CHILD, (18,))}
    assert "closed" not in _krb_closure(tmp_path, first, second)


def test_the_same_realm_without_the_weak_etype_still_closes(monkeypatch, tmp_path):
    result = _krb_closure(tmp_path, _rows(monkeypatch, other=[23, 18]), _rows(monkeypatch, other=[18]))
    assert result.get("closed") == 1, result


def test_realm_case_is_not_a_difference(tmp_path):
    assert _krb_closure(tmp_path, _row("Corp.Example", [23, 18]),
                        _row("CORP.EXAMPLE", [18])).get("closed") == 1


def test_a_stored_scan_without_a_realm_keeps_the_old_rule(tmp_path):
    assert _krb_closure(tmp_path, _row(None, [23, 18]), _row("CORP.EXAMPLE", [18])).get("closed") == 1


def test_a_current_row_without_a_realm_does_not_stand_in_for_a_known_one(tmp_path):
    assert "closed" not in _krb_closure(tmp_path, _row("CORP.EXAMPLE", [23, 18]), _row(None, [18]))


def _closed_per_scan(tmp_path, *scans):
    """``closed`` + ``reclosed`` after each scan from the second on."""
    db = str(tmp_path / "history.db")
    init_db(db)
    out = []
    for n, rows in enumerate(scans, 1):
        _persist(db, f"s{n}", rows, raw=_KRAW, family="kerberos_scanning")
        if n > 1:
            c = compute_closure(db, f"s{n}")
            out.append(c["closed"] + c["reclosed"])
    return out


WEAK, CLEAN = [23, 18], [18]


def _scans(text):
    """"A! B" is: A.LAB with the weak type, then B.LAB without it. "A+B" is one scan of both."""
    out = []
    for scan in text.split():
        rows = []
        for part in scan.split("+"):
            rows += _row(f"{part[0]}.LAB", WEAK if part.endswith("!") else CLEAN)
        out.append(rows)
    return out


@pytest.mark.parametrize("history, closed", [
    ("A! B B A", [0, 0, 1]),            # carried: compared with the scan that found it
    ("A! B! B", [0, 0]),                # B clean says nothing about A
    ("A! B! B A", [0, 0, 1]),           # each realm read clean, in turn
    ("A! B! A B", [0, 0, 1]),
    ("A! B! A A", [0, 0, 0]),           # B was never read again
    ("A! B! A+B", [0, 1]),
    ("A! B! A! B", [0, 0, 0]),          # A is weak again
    ("A! B! B A! A", [0, 0, 0, 1]),     # B was read clean before A came back
    ("A! A B! B", [1, 0, 1]),           # a closure ends A's history
    ("A! B! B A B! B", [0, 0, 1, 0, 1]),
], ids=lambda v: v.replace("!", "weak").replace(" ", "-") if isinstance(v, str) else "")
def test_every_realm_the_finding_was_seen_in_must_be_read_clean(tmp_path, history, closed):
    assert _closed_per_scan(tmp_path, *_scans(history)) == closed


def test_a_renamed_host_keeps_its_realm_history(tmp_path):
    """Old name: A weak, B weak. New name (alias): B clean stays open, then A clean closes."""
    db = str(tmp_path / "alias.db")
    init_db(db)
    got = []
    for n, rows in enumerate(_scans("A! B! B A"), 1):
        if n > 2:
            for r in rows:
                r.host = "new-" + HOST
        _persist(db, f"s{n}", rows, raw=_KRAW, family="kerberos_scanning")
        if n > 1:
            got.append(compute_closure(db, f"s{n}", aliases={HOST: "new-" + HOST})["closed"])
    assert got == [0, 0, 1]


def _states(db, scan_id):
    with get_session(db) as s:
        return {r.finding_title: r.state for r in s.query(Fingerprint).filter(
            Fingerprint.scan_run_id == scan_id)}


def test_the_lost_realm_notice_is_never_a_tracked_finding(monkeypatch, tmp_path):
    """The INFO row naming a lost realm has nothing for closure to hold open."""
    first = _rows(monkeypatch, other=OSError("dropped"))
    assert any(r.scan_error for r in first)
    db = str(tmp_path / "notice.db")
    init_db(db)
    findings = _persist(db, "s1", first, raw=_KRAW, family="kerberos_scanning")
    assert any(f["title"] == "Informational protocol observation" for f in findings)
    assert _states(db, "s1") == {}


def test_another_kind_of_finding_on_port_88_ignores_the_realm(tmp_path):
    """A different finding at the same host:port is judged by the older rules only."""
    db = str(tmp_path / "other.db")
    init_db(db)
    for n, rows in enumerate((_row("A.LAB", WEAK), _row("B.LAB", CLEAN)), 1):
        _persist(db, f"s{n}", rows, raw=_KRAW, family="kerberos_scanning")
    with get_session(db) as s:
        [weak] = s.query(Fingerprint).filter(Fingerprint.scan_run_id == "s1",
                                             Fingerprint.host == HOST).all()
        s.add(Fingerprint(remediation_item_id=weak.remediation_item_id, slug=weak.slug,
                          scan_run_id="s1", finding_fingerprint="f" * 16, host=HOST, port=88,
                          finding_title="Some other finding", state="open",
                          observed_at=weak.observed_at))
        s.commit()
    result = compute_closure(db, "s2")
    assert (result["closed"], result["refused_probe"]) == (1, 1), result
    assert _states(db, "s2")["Some other finding"] == "closed"


@pytest.mark.parametrize("value, realm", [
    ('{"realm": "a.lab", "etypes": [18]}', "A.LAB"),
    ({"realm": " A.LAB ", "etypes": [18]}, "A.LAB"),
    ('{"realm": "A.LAB", "etypes": []}', None),
    ('{"realm": 5, "etypes": [18]}', None),
    ('{"etypes": [18]}', None), ("not json", None), (None, None)])
def test_realm_reader(value, realm):
    assert kerberos_etype_realm(value) == realm
