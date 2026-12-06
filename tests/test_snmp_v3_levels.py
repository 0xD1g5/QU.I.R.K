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


def _mode_values():
    from quirk.scanner import snmp_scanner

    return {
        getattr(snmp_scanner, n)
        for n in dir(snmp_scanner)
        if n.startswith("SNMP_MODE_")
    }


def test_label_map_key_set_parity():
    import re
    from pathlib import Path

    from quirk.reports import docx_renderer, html_renderer

    ts = Path("src/dashboard/src/pages/hardware-badge-labels.ts").read_text(
        encoding="utf-8"
    )
    start = ts.index("export function snmpLabel")
    body = ts[start:].split("\n}\n", 1)[0]
    ts_keys = set(re.findall(r'case "([^"]+)"', body))
    modes = _mode_values()
    assert set(html_renderer._SNMP_LABEL_MAP) == modes
    assert set(docx_renderer._SNMP_LABEL_MAP) == modes
    assert ts_keys == modes


def test_auth_no_priv_renders_in_html_and_docx():
    from quirk.reports import docx_renderer, html_renderer

    for mod in (html_renderer, docx_renderer):
        assert mod._snmp_badge_label({"snmp_version": "v3 authNoPriv"}) == "v3 authNoPriv"
        assert mod._snmp_badge_label({"snmp_version": None}) == "—"
        assert mod._snmp_badge_label({"snmp_version": ""}) == "—"
