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
