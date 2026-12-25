"""Phase 272-01 (FIND-14; D-01..D-05): every derived finding has a ``finding_key``.

The key is the ticket fingerprint (Phase 270, called, never re-implemented)
over the canonical title, with a deterministic ``-N`` suffix where two items in
one derived list share a base.  It is unique within the list and stable across
re-derivation (row order, wall-clock date).
"""
from __future__ import annotations

import itertools
import random
import re
from datetime import datetime, timezone

import pytest

from quirk.dashboard.api.finding_derivation import (
    FINDING_KEY_RE,
    assign_finding_keys,
    base_finding_key,
    derive_dashboard_finding_items,
)
from quirk.dashboard.api.finding_title_bridge import canonical_cli_title
from quirk.dashboard.api.schemas import FindingItem
from quirk.models import CryptoEndpoint
from quirk.ticketing.base import TicketingChannel
from tests.fixtures.divergence_rows import FAMILY_ROWS

_KEY = re.compile(r"^[0-9a-f]{64}(-[1-9][0-9]*)?\Z")


def _rows(name: str) -> list:
    r = FAMILY_ROWS[name]
    return list(r() if callable(r) else r)


def _all_rows() -> list:
    out: list = []
    for name in sorted(FAMILY_ROWS):
        out.extend(_rows(name))
    return out


def _derive(rows):
    return derive_dashboard_finding_items(list(rows))


@pytest.mark.parametrize("family", sorted(FAMILY_ROWS))
def test_every_item_has_a_well_formed_key(family):
    for f in _derive(_rows(family)):
        assert isinstance(f.finding_key, str), (family, f.title)
        assert _KEY.match(f.finding_key), (family, f.finding_key)


@pytest.mark.parametrize("family", sorted(FAMILY_ROWS))
def test_keys_unique_within_list(family):
    items = _derive(_rows(family))
    keys = [f.finding_key for f in items]
    assert len(set(keys)) == len(items), (family, keys)


def test_union_keys_unique():
    items = _derive(_all_rows())
    keys = [f.finding_key for f in items]
    assert len(items) > 100
    assert all(_KEY.match(k) for k in keys)
    assert len(set(keys)) == len(keys)


def test_key_pattern_constant_matches_contract():
    assert FINDING_KEY_RE.pattern == _KEY.pattern


def test_key_pattern_rejects_trailing_newline_under_match():
    """IN-04 (272 review): ``$`` matches before a trailing newline, so a
    caller using ``.match`` would accept ``"<64hex>\\n"``. The end anchor is
    ``\\Z``, so ``.match``, ``.fullmatch`` and ``.search`` all reject it."""
    good = "a" * 64
    for key in (good, good + "-2"):
        assert FINDING_KEY_RE.match(key)
        assert FINDING_KEY_RE.fullmatch(key)
        for bad in (key + "\n", key + "\r\n", key + "\n\n"):
            assert FINDING_KEY_RE.match(bad) is None, repr(bad)
            assert FINDING_KEY_RE.fullmatch(bad) is None, repr(bad)
            assert FINDING_KEY_RE.search(bad) is None, repr(bad)


def test_instance_families_keyed():
    """JWKS, SAML, S/MIME and ADCS: the instance is part of the base key."""
    names = [
        "jwks_alg_none", "jwks_rsa_1024", "saml", "smime_rsa_1024",
        "adcs_esc1", "adcs_ca_weak_sig",
    ]
    seen_protocols = set()
    items = _derive(r for n in names for r in _rows(n))
    for f in items:
        if not f.instance:
            continue
        seen_protocols.add(f.protocol)
        want = TicketingChannel.compute_ticket_fingerprint({
            "host": f.host, "port": f.port,
            "title": canonical_cli_title(f.title) or f.title,
            "instance": f.instance,
        })
        assert f.finding_key.split("-")[0] == want
    assert {"JWT", "SAML", "SMIME", "ADCS"} <= seen_protocols


def test_two_instances_at_one_host_port_title_get_distinct_bare_keys():
    def mk(inst):
        return FindingItem(host="10.9.9.9", port=443, severity="HIGH",
                           title="Weak key", instance=inst)
    a, b = assign_finding_keys([mk("kid-1"), mk("kid-2")])
    assert a.finding_key != b.finding_key
    for f in (a, b):
        assert _KEY.match(f.finding_key) and "-" not in f.finding_key
        assert f.finding_key == base_finding_key(f.host, f.port, f.title, f.instance)


def test_base_equals_compute_fingerprint_when_no_instance():
    n = 0
    for f in _derive(_all_rows()):
        if f.instance:
            continue
        base = f.finding_key.split("-")[0]
        want = TicketingChannel.compute_fingerprint({
            "host": f.host, "port": f.port,
            "title": canonical_cli_title(f.title) or f.title,
        })
        assert base == want, f.title
        n += 1
    assert n > 50


def test_compute_fingerprint_pinned():
    """D-06: compute_fingerprint (closure identity) is unchanged by 272."""
    plain = {"host": "10.0.0.5", "port": 443, "title": "Weak cipher suite offered"}
    inst = dict(plain, instance="abc")
    pin = "81ddf57f0f2d94c4fee32f3f108a221071845c238a59170eeb7cb87ea0c2304b"
    assert TicketingChannel.compute_fingerprint(plain) == pin
    # compute_fingerprint ignores instance
    assert TicketingChannel.compute_fingerprint(inst) == pin
    # the ticket variant is the one that folds the instance in
    assert TicketingChannel.compute_ticket_fingerprint(plain) == pin
    assert TicketingChannel.compute_ticket_fingerprint(inst) != pin


def _mapping(items):
    # WR-02 (272 review): every field that tells two colliding members apart,
    # so a suffix swap between members that share (host, port, title,
    # severity) is visible. ``id`` is left out: a finding deduped across rows
    # carries the first input row's id (_rewrite_and_dedupe), which follows
    # row order by design of that dedupe and is not part of the key contract.
    return {
        f.finding_key: (f.host, f.port, f.title, f.severity, f.description,
                        f.remediation, f.segment, f.sensor_id, f.instance)
        for f in items
    }


@pytest.mark.parametrize("family", sorted(FAMILY_ROWS))
def test_shuffle_stable(family):
    rows = _rows(family)
    base = _mapping(_derive(rows))
    for seed in range(5):
        shuffled = rows[:]
        random.Random(seed).shuffle(shuffled)
        assert _mapping(_derive(shuffled)) == base, (family, seed)


def _frozen(at_utc: datetime):
    class _Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return at_utc.replace(tzinfo=None)
            return at_utc.astimezone(tz)

    return _Frozen


def test_frozen_date_stable(monkeypatch):
    import quirk.dashboard.api.finding_derivation as mod
    import quirk.engine.findings_evaluator as ev

    runs = []
    texts = []
    for day in (5, 19):
        frozen = _frozen(datetime(2027, 1, day, tzinfo=timezone.utc))
        monkeypatch.setattr(mod, "datetime", frozen)
        if hasattr(ev, "datetime"):
            monkeypatch.setattr(ev, "datetime", frozen)
        items = _derive(_rows("expired_two_dates_one_address"))
        runs.append([f.finding_key for f in items])
        texts.append([f.description for f in items])
    assert runs[0] == runs[1]
    assert len(runs[0]) == len(set(runs[0]))
    # the wall clock really did move the visible day-count text, the key did not
    assert texts[0] != texts[1]

    # WR-03 (272 review): two members that tie on id, segment, sensor_id and
    # severity, so the order reaches the day-count text. Member A reads
    # "9 days" then "10 days"; member B reads "10 days" then "11 days". A plain
    # string compare flips them across the digit-length boundary; the
    # numeric-aware order keeps A first on both days.
    def _pair(a_days, b_days):
        def mk(days):
            return FindingItem(host="10.272.3.3", port=443, severity="HIGH",
                               title="Certificate expires soon",
                               description=f"Certificate expires in {days} days.",
                               remediation="Renew the certificate.")
        return mk(a_days), mk(b_days)

    owners = []
    for a_days, b_days in ((9, 10), (10, 11)):
        for flip in (False, True):
            a, b = _pair(a_days, b_days)
            assign_finding_keys([b, a] if flip else [a, b])
            assert a.finding_key != b.finding_key
            owners.append((a.finding_key, b.finding_key))
    assert len(set(owners)) == 1, owners
    assert "-" not in owners[0][0] and owners[0][1].endswith("-2")


def _eol_rows():
    return [
        CryptoEndpoint(host="img:latest", port=0, protocol="CONTAINER",
                       cipher_suite=n, tls_version=v)
        for n, v in (("openssl", "1.0.2k"), ("openssl", "1.1.1w"),
                     ("openssl", "3.0.2"))
    ]


def test_eol_openssl_trio():
    items = _derive(_eol_rows())
    eol = [f for f in items if f.id is None and "End-of-life" in f.title]
    assert len(eol) == 3
    keys = [f.finding_key for f in eol]
    assert len(set(keys)) == 3
    base = keys[0].split("-")[0]
    assert sorted(keys) == sorted([base, base + "-2", base + "-3"])
    rev = _derive(list(reversed(_eol_rows())))
    assert _mapping(rev) == _mapping(items)
    rev_desc = {f.finding_key: f.description for f in rev}
    fwd_desc = {f.finding_key: f.description for f in items}
    assert rev_desc == fwd_desc


@pytest.mark.parametrize("family", [
    "weak_sig_hash_ca_and_self_signed_one_address",
    "expired_two_dates_one_address",
])
def test_colliding_families_suffix(family):
    keys = [f.finding_key for f in _derive(_rows(family))]
    suffixed = [k for k in keys if k.endswith("-2")]
    assert len(suffixed) == 1
    assert suffixed[0][:-2] in keys
    assert len(set(keys)) == len(keys)


# --- D-03: surfaces inherit the key; the report pipeline is untouched -------

_db_counter = itertools.count(7200)


def _client():
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db
    from quirk.models import Base

    engine = create_engine(
        f"sqlite:///file:key272_{next(_db_counter)}?mode=memory&cache=shared&uri=true",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override():
        db = session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override
    return TestClient(app, headers={"X-Quirk-Request": "1"}), session


def test_scan_latest_every_finding_has_key(tmp_path, monkeypatch):
    monkeypatch.setenv("QUIRK_DB_PATH", str(tmp_path / "q.db"))
    client, session = _client()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    rows = (
        _rows("legacy_max_tls10")
        + _rows("kerberos_rc4")
        + _rows("container_openssl_102")
    )
    db = session()
    for r in rows:
        r.scanned_at = now
        db.add(r)
    db.commit()
    db.close()

    resp = client.get("/api/scan/latest")
    assert resp.status_code == 200, resp.text
    findings = resp.json()["findings"]
    protocols = {f["protocol"] for f in findings}
    assert len(findings) >= 3
    assert {"KERBEROS", "CONTAINER"} <= protocols
    keys = [f["finding_key"] for f in findings]
    assert all(isinstance(k, str) and _KEY.match(k) for k in keys)
    assert len(set(keys)) == len(keys)


def test_report_findings_have_no_finding_key():
    from quirk.engine.findings_evaluator import derive_report_findings

    out = derive_report_findings(_all_rows())
    assert out
    assert all("finding_key" not in d for d in out)


# --- _natural is total over untrusted text (no int() digit-limit crash) -----

def test_natural_long_digit_run_does_not_raise_and_keeps_numeric_order():
    from quirk.dashboard.api.finding_derivation import _natural

    big = "9" * 5000
    assert _natural("v" + big) is not None
    assert _natural("v" + "9" * 4999) < _natural("v" + big)
    assert _natural("TLSv1") < _natural("TLSv1.1")
    assert _natural("512-bit") < _natural("1024-bit")


def test_long_digit_run_in_jwks_kid_and_container_version_derives():
    import json as _json

    from tests.fixtures.divergence_rows import _ep, _fam_host

    long_run = "7" * 5000
    jwks = _ep(_fam_host(901), port=443, protocol="JWT", cert_pubkey_alg="RSA",
               cert_pubkey_size=1024,
               jwt_scan_json=_json.dumps({"kty": "RSA", "alg": "RS256",
                                          "kid": long_run}),
               service_detail="/.well-known/jwks.json")
    cont = _ep("img:big", port=0, protocol="CONTAINER", cipher_suite="openssl",
               tls_version="1.0." + long_run)
    items = _derive([jwks, cont, _ep("img:big", port=0, protocol="CONTAINER",
                                     cipher_suite="openssl", tls_version="1.0.2k")])
    assert items
    assert all(_KEY.match(f.finding_key) for f in items)
    assert len({f.finding_key for f in items}) == len(items)
