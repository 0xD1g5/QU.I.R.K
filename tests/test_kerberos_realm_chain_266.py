"""266-07 D-17/D-18: an IP-literal Kerberos target is never used as the realm.

CI-visible: no impacket import at module level and no skip construct.  The
pure functions are tested directly; the chain tests monkeypatch the probe
legs (``_probe_kdc_placeholder``, ``_probe_kdc``, ``_probe_kdc_udp``,
``_probe_ldap_anon``) and set ``IMPACKET_AVAILABLE``, so nothing here needs
impacket or opens a connection to a non-loopback address.
"""
from __future__ import annotations

import pytest

import quirk.scanner.kerberos_scanner as ks
from quirk.scanner.kerberos_scanner import (
    REALM_PROBE_PLACEHOLDER,
    adopt_realm_from_krb_error,
    realm_from_naming_context,
    realm_is_valid,
)

PH = REALM_PROBE_PLACEHOLDER


# --- realm_is_valid ---------------------------------------------------------

@pytest.mark.parametrize("name", ["QUIRK.LAB", "quirk.lab", "QUIRK.LAB.", "CORP"])
def test_pure_realm_is_valid_accepts(name):
    assert realm_is_valid(name) is True


@pytest.mark.parametrize("name", [
    "QUIRK..LAB", "", ".", "10.0.0.1", "10.0.0.1.", "::1", "QUIRK.LÄB", None,
    "QUIRK.LAB..", 42, b"QUIRK.LAB", "QUIRK LAB", "QUIRK/LAB",
])
def test_pure_realm_is_valid_rejects(name):
    assert realm_is_valid(name) is False


# --- adopt_realm_from_krb_error ---------------------------------------------

def test_pure_adopt_wrong_realm_prefers_crealm():
    assert adopt_realm_from_krb_error(68, PH, "QUIRK.LAB", PH) == "QUIRK.LAB"


def test_pure_adopt_differing_realm_on_other_code():
    assert adopt_realm_from_krb_error(6, "QUIRK.LAB", None, PH) == "QUIRK.LAB"


def test_pure_adopt_result_uppercased():
    assert adopt_realm_from_krb_error(68, "quirk.lab", None, PH) == "QUIRK.LAB"


def test_pure_adopt_falls_back_to_realm_when_crealm_is_placeholder():
    assert adopt_realm_from_krb_error(68, "QUIRK.LAB", PH, PH) == "QUIRK.LAB"


@pytest.mark.parametrize("args", [
    (6, PH, None),                 # echo
    (6, PH.lower(), None),         # lower-case echo
    (68, PH, PH),                  # wrong-realm, but both fields echo
    (68, "10.0.0.1", None),        # IP literal
    (68, "QUIRK..LAB", None),      # empty label
    (68, "QUIRK.LÄB", None),       # non-ASCII
    (68, None, None),              # nothing
    (68, "", ""),                  # empty
    (None, None, None),
])
def test_pure_adopt_rejects(args):
    assert adopt_realm_from_krb_error(*args, PH) is None


def test_pure_adopt_never_raises_on_odd_types():
    assert adopt_realm_from_krb_error("x", object(), 3, PH) is None


# --- realm_from_naming_context ----------------------------------------------

@pytest.mark.parametrize("dn,expected", [
    ("DC=quirk,DC=lab", "QUIRK.LAB"),
    ("OU=x,DC=corp,DC=example,DC=com", "CORP.EXAMPLE.COM"),
    ("dc=Quirk,dc=Lab", "QUIRK.LAB"),
    (" DC = quirk , DC = lab ", "QUIRK.LAB"),
])
def test_pure_naming_context(dn, expected):
    assert realm_from_naming_context(dn) == expected


@pytest.mark.parametrize("dn", ["", "CN=foo", "DC=quïrk,DC=lab", None, "DC=,DC=lab",
                                "DC=10,DC=0,DC=0,DC=1", 7])
def test_pure_naming_context_rejects(dn):
    assert realm_from_naming_context(dn) is None


# --- _derive_realm (D-17) ---------------------------------------------------

@pytest.mark.parametrize("host", ["10.0.0.1", "10.0.0.1.", "::1", "2001:db8::5"])
def test_chain_derive_realm_ip_literal_is_none(host):
    assert ks._derive_realm(host) is None


def test_chain_derive_realm_fqdn_and_single_label_unchanged():
    assert ks._derive_realm("dc.quirk.lab") == "QUIRK.LAB"
    assert ks._derive_realm("dc.quirk.lab.") == "QUIRK.LAB"
    assert ks._derive_realm("server") == "SERVER"


# --- _probe_kdc_placeholder (D-17 step 1) -----------------------------------

def _stub_build_request(monkeypatch, calls):
    def fake_build(principal, realm, canonicalize=False):
        calls.append((principal, realm, canonicalize))
        return None, b"\x6a\x03\x02\x01\x05"  # bytes only; the peer ignores them
    monkeypatch.setattr(ks, "_build_request", fake_build)


def test_placeholder_probe_uses_kdc_port_seam_once_and_silent_peer_gives_none(monkeypatch):
    from tests.kerberos_wire_helpers import RawPeer, run_with_watchdog, silent

    accepted = []

    def handler(c, stop):
        accepted.append(c.getsockname()[1])
        silent(c, stop)

    peer = RawPeer(handler)
    try:
        monkeypatch.setattr(ks, "KDC_PORT", peer.port)
        calls = []
        _stub_build_request(monkeypatch, calls)
        result, exc, elapsed = run_with_watchdog(
            lambda: ks._probe_kdc_placeholder("127.0.0.1", 1, "Administrator"), 6)
    finally:
        peer.close()
    assert exc is None
    assert result is None
    assert accepted == [peer.port], "exactly one TCP attempt, on KDC_PORT read at call time"
    assert elapsed < 3
    assert calls == [("Administrator", PH, True)], "placeholder realm, canonicalize set"


def test_placeholder_probe_never_raises_on_refused_or_garbage(monkeypatch):
    # 276-04 D-14: a TCP reply that is not a KRB_ERROR is a reply, so it is the
    # all-None tuple, no longer None ("the KDC did not answer").
    from tests.kerberos_wire_helpers import RawPeer, framed, run_with_watchdog

    calls = []
    _stub_build_request(monkeypatch, calls)
    peer = RawPeer(framed(b"\x01\x02\x03garbage"))
    try:
        monkeypatch.setattr(ks, "KDC_PORT", peer.port)
        result, exc, _ = run_with_watchdog(
            lambda: ks._probe_kdc_placeholder("127.0.0.1", 1, "Administrator"), 6)
    finally:
        peer.close()
    assert exc is None and result == (None, None, None)


def test_placeholder_probe_build_failure_raises(monkeypatch):
    # 276-04 D-14: a request that cannot be built sent nothing, which is not
    # "no reply"; it is the one exception the placeholder probe raises.
    def boom(principal, realm, canonicalize=False):
        raise ks.KerberosRequestBuildError("cannot build")
    monkeypatch.setattr(ks, "_build_request", boom)
    with pytest.raises(ks.KerberosRequestBuildError):
        ks._probe_kdc_placeholder("127.0.0.1", 1, "Administrator")


# --- the chain inside scan_kerberos_targets ---------------------------------

LDAP_NO_NC = {"ldap_status": "skipped", "ldap_error": "x", "default_naming_context": ""}
LDAP_NC = {"ldap_status": "ok", "msDS-SupportedEncryptionTypes": None,
           "default_naming_context": "DC=quirk,DC=lab"}


class _Legs:
    """Records every leg call; each leg's behaviour is set per test."""

    def __init__(self, monkeypatch, *, placeholder=None, kdc=(23, 18), udp=OSError("udp"),
                 ldap=LDAP_NO_NC):
        self.placeholder_calls = []
        self.kdc_calls = []
        self.udp_calls = []
        self.ldap_calls = []
        self._placeholder = placeholder
        self._kdc = kdc
        self._udp = udp
        self._ldap = ldap
        monkeypatch.setattr(ks, "IMPACKET_AVAILABLE", True)
        monkeypatch.setattr(ks, "_probe_kdc_placeholder", self.placeholder_probe)
        monkeypatch.setattr(ks, "_probe_kdc", self.kdc)
        monkeypatch.setattr(ks, "_probe_kdc_udp", self.udp)
        monkeypatch.setattr(ks, "_probe_ldap_anon", self.ldap)

    def placeholder_probe(self, host, timeout, principal):
        self.placeholder_calls.append(host)
        return self._placeholder

    @staticmethod
    def _act(spec):
        if isinstance(spec, BaseException):
            raise spec
        return list(spec)

    # 276-04 D-25: the stand-in accepts the target deadline keyword.
    def kdc(self, host, realm, timeout, port=None, principal=None, deadline=None, peer=None,
            target_deadline=None):
        self.kdc_calls.append((host, realm))
        return self._act(self._kdc)

    def udp(self, host, realm, timeout, principal=None, port=None):
        self.udp_calls.append((host, realm))
        return self._act(self._udp)

    def ldap(self, host, timeout, logger=None, *, port=389):
        self.ldap_calls.append(host)
        return dict(self._ldap)


def _realms(rows):
    import json
    return [json.loads(r.kerberos_scan_json)["realm"] for r in rows if r.kerberos_scan_json]


def test_chain_step1_wrong_realm_reply_is_adopted_and_reprobed(monkeypatch):
    legs = _Legs(monkeypatch, placeholder=(68, PH, "QUIRK.LAB"))
    rows = ks.scan_kerberos_targets(["10.0.0.1"], timeout=1)
    assert legs.placeholder_calls == ["10.0.0.1"]
    assert legs.kdc_calls == [("10.0.0.1", "QUIRK.LAB")]
    assert _realms(rows) == ["QUIRK.LAB"]
    assert {r.service_detail for r in rows} == {
        "etype:23:rc4-hmac:HIGH", "etype:18:aes256-cts-hmac-sha1-96:SAFE"}
    # Step 1 named the realm, so the LDAP leg runs once, from the row builder.
    assert legs.ldap_calls == ["10.0.0.1"]


def test_chain_step1_echo_falls_to_rootdse_and_ldap_runs_once(monkeypatch):
    legs = _Legs(monkeypatch, placeholder=(6, PH, None), ldap=LDAP_NC)
    rows = ks.scan_kerberos_targets(["10.0.0.1"], timeout=1)
    assert legs.kdc_calls == [("10.0.0.1", "QUIRK.LAB")]
    assert legs.ldap_calls == ["10.0.0.1"], "one LDAP leg per target, result reused"
    assert _realms(rows) == ["QUIRK.LAB"]
    import json
    first = json.loads(rows[0].kerberos_scan_json)
    assert first["ldap"]["default_naming_context"] == "DC=quirk,DC=lab"


def test_chain_neither_gives_one_honest_row(monkeypatch):
    import json
    from quirk.scanner.target_outcome import OUTCOME_ANSWERED, TargetOutcomes

    # 276-04 D-14: a stubbed ``None`` now means "the KDC did not answer"
    # (the no-reply row, next test); this test is the KDC that REPLIED without
    # naming a realm: the all-None tuple.
    legs = _Legs(monkeypatch, placeholder=(None, None, None), ldap=LDAP_NO_NC)
    outcomes = TargetOutcomes(["10.0.0.1"])
    rows = ks.scan_kerberos_targets(["10.0.0.1"], timeout=1, outcomes=outcomes)
    assert legs.kdc_calls == [] and legs.udp_calls == []
    assert legs.ldap_calls == ["10.0.0.1"]
    assert len(rows) == 1
    row = rows[0]
    assert row.service_detail == "kerberos-unreachable"
    assert row.cert_pubkey_alg == "kerberos-unreachable"
    # 267-02 D-13: a counted probe failure, not the advisory-only invalid_input
    # (test_kerberos_realm_unknown_counted_267.py drives it end to end).
    assert row.scan_error_category == "exception"
    assert row.scan_error.startswith(
        "realm unknown: the target is an IP address, the KDC reply did not name a "
        "realm, and the directory did not expose one; use the KDC's host name")
    assert "KDC reply (placeholder realm)" in row.scan_error
    assert "LDAP rootDSE" in row.scan_error
    doc = json.loads(row.kerberos_scan_json)
    assert doc["realm"] is None
    assert PH not in row.kerberos_scan_json and PH not in row.scan_error
    assert outcomes.items["10.0.0.1"][0][0] == OUTCOME_ANSWERED


def test_chain_silent_kdc_gives_the_no_reply_row(monkeypatch):
    """276-04 D-14: the placeholder probe got nothing on TCP or UDP."""
    import json
    from quirk.scanner.target_outcome import OUTCOME_UNREACHABLE, TargetOutcomes

    legs = _Legs(monkeypatch, placeholder=None, ldap=LDAP_NO_NC)
    outcomes = TargetOutcomes(["10.0.0.1"])
    rows = ks.scan_kerberos_targets(["10.0.0.1"], timeout=1, outcomes=outcomes)
    assert legs.kdc_calls == [] and legs.udp_calls == []
    assert legs.ldap_calls == ["10.0.0.1"], "the directory is still asked"
    assert len(rows) == 1
    row = rows[0]
    assert row.service_detail == "kerberos-unreachable"
    assert row.scan_error_category == "exception"
    assert "did not answer" in row.scan_error
    assert "realm unknown" not in row.scan_error
    assert json.loads(row.kerberos_scan_json)["realm_discovery"][0] == ks._STEP_NO_REPLY
    assert PH not in row.kerberos_scan_json and PH not in row.scan_error
    assert outcomes.items["10.0.0.1"] == [(OUTCOME_UNREACHABLE, "kdc-no-reply", True)]


def test_chain_fqdn_target_runs_no_discovery(monkeypatch):
    legs = _Legs(monkeypatch)
    rows = ks.scan_kerberos_targets(["dc.quirk.lab"], timeout=1)
    assert legs.placeholder_calls == []
    assert legs.kdc_calls == [("dc.quirk.lab", "QUIRK.LAB")]
    assert legs.ldap_calls == ["dc.quirk.lab"]
    assert _realms(rows) == ["QUIRK.LAB"]


def _row_shape_cases():
    return {
        "etype": dict(kdc=(23,)),
        "no-preauth": dict(kdc=()),
        "principal-unknown": dict(kdc=ks.KerberosPrincipalUnknown("Administrator")),
        "preauth-no-etypes": dict(kdc=ks.KerberosPreauthNoEtypes()),
        "unrecognised": dict(kdc=ks.KerberosUnrecognisedReply("garbage")),
        "krb-error": dict(kdc=ks.KerberosError(error=24), udp=OSError("udp")),
        "unreachable": dict(kdc=OSError("refused"), udp=OSError("udp")),
        "not-probed": dict(kdc=ks.KerberosRequestBuildError("build")),
    }


@pytest.mark.parametrize("shape", sorted(_row_shape_cases()))
@pytest.mark.parametrize("discovery", ["step1", "step2", "neither"])
@pytest.mark.parametrize("target", ["10.0.0.1", "10.0.0.1.", "2001:db8::5"])
def test_sweep_no_row_ever_carries_ip_or_placeholder_realm(monkeypatch, shape, discovery, target):
    import ipaddress
    import json

    placeholder = {"step1": (68, PH, "QUIRK.LAB"), "step2": (6, PH, None),
                   "neither": None}[discovery]
    ldap = LDAP_NC if discovery == "step2" else LDAP_NO_NC
    _Legs(monkeypatch, placeholder=placeholder, ldap=ldap, **_row_shape_cases()[shape])
    rows = ks.scan_kerberos_targets([target], timeout=1)
    assert rows, "every IP target yields at least one row"
    for row in rows:
        if not row.kerberos_scan_json:
            continue
        realm = json.loads(row.kerberos_scan_json)["realm"]
        assert PH not in row.kerberos_scan_json
        if realm is None:
            assert discovery == "neither"
            continue
        try:
            ipaddress.ip_address(realm.rstrip("."))
            is_ip = True
        except ValueError:
            is_ip = False
        assert not is_ip, f"IP literal used as realm: {realm!r}"
        assert realm == "QUIRK.LAB"


def test_guard_unstubbed_ip_scan_sends_the_placeholder_probe_first(monkeypatch):
    """D-18 guard: without kwh.fixed_ip_realm a loopback IP scan really sends
    the placeholder-realm AS-REQ to KDC_PORT before the main probe, which is
    why every migrated IP-target wire test pins the realm."""
    from tests.kerberos_wire_helpers import RawPeer, framed, run_with_watchdog

    accepted = []

    def handler(c, stop):
        accepted.append(1)
        framed(b"\x01\x02\x03garbage")(c, stop)

    built = []
    _stub_build_request(monkeypatch, built)
    monkeypatch.setattr(ks, "IMPACKET_AVAILABLE", True)
    monkeypatch.setattr(ks, "_probe_kdc_udp", lambda *a, **k: pytest.fail("UDP reached"))
    monkeypatch.setattr(ks, "_probe_ldap_anon", lambda *a, **k: dict(LDAP_NC))
    peer = RawPeer(handler)
    try:
        monkeypatch.setattr(ks, "KDC_PORT", peer.port)
        rows, exc, _ = run_with_watchdog(
            lambda: ks.scan_kerberos_targets(["127.0.0.1"], timeout=1), 10)
    finally:
        peer.close()
    assert exc is None, repr(exc)
    assert [realm for _p, realm, _c in built] == [PH, "QUIRK.LAB"]
    assert len(accepted) == 2
    assert _realms(rows) == ["QUIRK.LAB"]
