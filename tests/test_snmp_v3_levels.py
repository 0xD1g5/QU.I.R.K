"""Phase 252-01: shared SNMP helpers (community resolver, SNMPv3 outcome map)."""
from types import SimpleNamespace

import pytest

from quirk.scanner.snmp_scanner import (
    SNMP_MODE_V3_AUTH_NO_PRIV,
    SNMP_MODE_V3_AUTH_PRIV,
    SNMP_MODE_V3_NO_AUTH_PRIV,
    SNMP_MODE_V3_NOAUTH,
    resolve_snmp_community,
    v3_success_outcome,
)

_CRED = SimpleNamespace(auth_protocol="SHA", priv_protocol="AES")


def test_v3_outcome_auth_priv():
    assert v3_success_outcome("authPriv", _CRED) == ("v3 auth+priv", "SHA", "AES")


def test_v3_outcome_auth_no_priv():
    assert v3_success_outcome("authNoPriv", _CRED) == ("v3 authNoPriv", "SHA", None)


def test_v3_outcome_no_auth_no_priv():
    assert v3_success_outcome("noAuthNoPriv", _CRED) == (
        "v3 noAuthNoPriv", None, None,
    )


@pytest.mark.parametrize("level", [None, "bogus"])
def test_v3_outcome_unknown_level_is_conservative(level):
    assert v3_success_outcome(level, _CRED) == ("v3 noAuthNoPriv", None, None)


def test_v3_outcome_cred_without_protocol_attrs():
    assert v3_success_outcome("authPriv", object()) == ("v3 auth+priv", None, None)


def test_auth_no_priv_constant_value():
    assert SNMP_MODE_V3_AUTH_NO_PRIV == "v3 authNoPriv"
    assert SNMP_MODE_V3_AUTH_PRIV == "v3 auth+priv"
    assert SNMP_MODE_V3_NO_AUTH_PRIV == "v3 noAuthNoPriv"
    assert SNMP_MODE_V3_NOAUTH == SNMP_MODE_V3_NO_AUTH_PRIV


def _conn(community, explicit):
    return SimpleNamespace(
        snmp_community=community,
        _user_set_fields=frozenset({"snmp_community"}) if explicit else frozenset(),
    )


def test_resolve_snmp_community_explicit_wins(monkeypatch):
    monkeypatch.setenv("QUIRK_SNMP_COMMUNITY", "fromenv")
    assert resolve_snmp_community(_conn("mine", True)) == "mine"


def test_resolve_snmp_community_env_beats_default(monkeypatch):
    monkeypatch.setenv("QUIRK_SNMP_COMMUNITY", "fromenv")
    assert resolve_snmp_community(_conn("public", False)) == "fromenv"


def test_resolve_snmp_community_default_public(monkeypatch):
    monkeypatch.delenv("QUIRK_SNMP_COMMUNITY", raising=False)
    assert resolve_snmp_community(_conn("public", False)) == "public"


def test_resolve_snmp_community_none_connectors(monkeypatch):
    monkeypatch.delenv("QUIRK_SNMP_COMMUNITY", raising=False)
    assert resolve_snmp_community(None) == "public"
    monkeypatch.setenv("QUIRK_SNMP_COMMUNITY", "fromenv")
    assert resolve_snmp_community(None) == "fromenv"


def test_resolve_snmp_community_empty_explicit_falls_to_env(monkeypatch):
    monkeypatch.setenv("QUIRK_SNMP_COMMUNITY", "fromenv")
    assert resolve_snmp_community(_conn("", True)) == "fromenv"
