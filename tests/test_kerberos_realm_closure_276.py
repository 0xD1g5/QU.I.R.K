"""Phase 276 D-47 (276-VERIFICATION gap): a weak Kerberos encryption type closes only
when the realm it was found in was read again. Real scanner rows and the real
``compute_closure``; stand-ins for the network only.
"""
from __future__ import annotations

import json

import pytest

from quirk.intelligence.scope_signature import kerberos_etype_realm
from quirk.models import CryptoEndpoint
from tests.test_kerberos_truth_276 import CHILD, FIRST, LDAP_CHILD, _Chain, _krb_error
from tests.test_review_fix_276 import _UNKNOWN, HOST, _krb_closure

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


def test_a_carried_finding_is_compared_with_the_scan_that_found_it(tmp_path):
    """Found in A, another realm twice (refused both times), then A clean: closes."""
    from quirk.db import init_db
    from quirk.intelligence.closure import compute_closure
    from tests.test_review_fix_276 import _KRAW, _persist

    db = str(tmp_path / "carried.db")
    init_db(db)
    results = []
    for n, rows in enumerate((_row("A.LAB", [23, 18]), _row("B.LAB", [18]),
                              _row("B.LAB", [18]), _row("A.LAB", [18])), 1):
        _persist(db, f"s{n}", rows, raw=_KRAW, family="kerberos_scanning")
        if n > 1:
            results.append(compute_closure(db, f"s{n}"))
    assert [r["closed"] for r in results] == [0, 0, 1], results


@pytest.mark.parametrize("value, realm", [
    ('{"realm": "a.lab", "etypes": [18]}', "A.LAB"),
    ({"realm": " A.LAB ", "etypes": [18]}, "A.LAB"),
    ('{"realm": "A.LAB", "etypes": []}', None),
    ('{"realm": 5, "etypes": [18]}', None),
    ('{"etypes": [18]}', None), ("not json", None), (None, None)])
def test_realm_reader(value, realm):
    assert kerberos_etype_realm(value) == realm
