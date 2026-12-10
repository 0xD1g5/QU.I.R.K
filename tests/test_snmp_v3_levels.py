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


# ---------------------------------------------------------------------------
# Phase 261 A-05: an SNMPv3 agent refusal is a failed probe, never a session.
# A VACM refusal (a priv-required user asked without priv) comes back as a
# PDU errorStatus with errorIndication=None on every OID. Found live by the
# 261-06 hwcompat negative control, which was labelled `v3 authNoPriv`.
# ---------------------------------------------------------------------------


class _ErrStatus:
    """Stand-in for pysnmp's errorStatus Integer (truthy, named prettyPrint)."""

    def __init__(self, name, value):
        self._name, self._value = name, value

    def __bool__(self):
        return self._value != 0

    def prettyPrint(self):
        return self._name


def _run_v3_probe(monkeypatch, responses):
    """Run _async_probe_v3 against scripted get_cmd_v3 responses, no network."""
    import asyncio

    from quirk.scanner import snmp_scanner as s

    class _Engine:
        def close_dispatcher(self):
            pass

    class _Target:
        @staticmethod
        async def create(*_a, **_k):
            return object()

    it = iter(responses)

    async def _get_cmd(*_a, **_k):
        return next(it)

    monkeypatch.setattr(s, "SnmpEngine", _Engine, raising=False)
    monkeypatch.setattr(s, "UsmUserData", lambda *a, **k: object(), raising=False)
    monkeypatch.setattr(s, "UdpTransportTargetV3", _Target, raising=False)
    monkeypatch.setattr(s, "ContextData", lambda *a, **k: object(), raising=False)
    monkeypatch.setattr(s, "ObjectTypeV3", lambda *a, **k: object(), raising=False)
    monkeypatch.setattr(s, "ObjectIdentityV3", lambda *a, **k: object(), raising=False)
    monkeypatch.setattr(s, "get_cmd_v3", _get_cmd, raising=False)
    monkeypatch.setattr(s, "_SNMP_V3_AUTH_PROTO_MAP", {"SHA": object()})
    monkeypatch.setattr(s, "_SNMP_V3_PRIV_PROTO_MAP", {"AES": object()})
    monkeypatch.setenv("QUIRK_TEST_V3_AUTH", "lab-auth-pass")
    cred = SimpleNamespace(
        username="quirkv3user", auth_protocol="SHA", auth_key_env="QUIRK_TEST_V3_AUTH",
        priv_protocol="AES", priv_key_env="",
    )
    return asyncio.run(s._async_probe_v3("127.0.0.1", cred, 3))


def test_v3_agent_refusal_on_every_oid_is_a_failure_not_a_session(monkeypatch):
    refused = (None, _ErrStatus("authorizationError", 16), 0, [("oid", None)])
    result = _run_v3_probe(monkeypatch, [refused] * 3)
    assert result["snmp_version_used"] is None
    assert result["snmp_security_level"] is None
    assert result["snmp_v3_failure_kind"] == "auth-failed"
    assert not any(result[k] for k in ("snmp_sysdescr", "snmp_sysname", "snmp_sysobjectid"))


def test_v3_answered_get_still_reports_auth_no_priv(monkeypatch):
    ok = (None, _ErrStatus("noError", 0), 0, [("oid", "Cisco IOS Software")])
    result = _run_v3_probe(monkeypatch, [ok] * 3)
    assert result["snmp_version_used"] == "v3"
    assert result["snmp_security_level"] == "authNoPriv"
    assert result["snmp_v3_failure_kind"] is None


def test_v3_protocol_mismatch_survives_later_refusals(monkeypatch):
    # Phase 261 WR-02: a later errorStatus must not overwrite the more
    # specific D-02 protocol-mismatch state recorded on an earlier OID.
    mismatch = ("unsupportedSecurityLevel", _ErrStatus("noError", 0), 0, [])
    refused = (None, _ErrStatus("authorizationError", 16), 0, [("oid", None)])
    result = _run_v3_probe(monkeypatch, [mismatch, refused, refused])
    assert result["snmp_version_used"] is None
    assert result["snmp_v3_failure_kind"] == "protocol-mismatch"


def test_v3_all_no_such_object_is_a_failure_not_a_session(monkeypatch):
    # Phase 261 WR-03: a VACM notInView refusal comes back as noSuchObject
    # varbinds with errorStatus noError. Nothing usable came back, so the
    # probe fails (and the scanner falls back) instead of claiming v3.
    # pysnmp is an opt-in extra that CI does not install (it is excluded from
    # [all]), so use the real object when present and otherwise a stand-in of
    # the same class name whose str() is '' like pysnmp 7's, which reaches the
    # same class-name branch of _is_v3_no_such.
    try:
        from pysnmp.proto.rfc1905 import noSuchObject
    except ImportError:
        class NoSuchObject:
            def __str__(self):
                return ""

        noSuchObject = NoSuchObject()

    no_such = (None, _ErrStatus("noError", 0), 0, [("oid", noSuchObject)])
    result = _run_v3_probe(monkeypatch, [no_such] * 3)
    assert result["snmp_version_used"] is None
    assert result["snmp_security_level"] is None
    assert result["snmp_v3_failure_kind"] == "auth-failed"


def test_v3_all_no_such_strings_is_a_failure_not_a_session(monkeypatch):
    no_such = (None, _ErrStatus("noError", 0), 0, [("oid", "noSuchInstance")])
    result = _run_v3_probe(monkeypatch, [no_such] * 3)
    assert result["snmp_version_used"] is None
    assert result["snmp_v3_failure_kind"] == "auth-failed"


@pytest.mark.parametrize(
    "miss",
    [
        (None, _ErrStatus("noSuchName", 2), 1, [("oid", None)]),
        (None, _ErrStatus("noError", 0), 0, [("oid", "noSuchObject")]),
    ],
    ids=["error-status", "no-such-object"],
)
def test_v3_partial_answer_is_still_a_session(monkeypatch, miss):
    # Phase 261 WR-04: one answered OID is a real v3 session even when the
    # other OIDs are refused or missing. No failure kind, no v2c fallback.
    ok = (None, _ErrStatus("noError", 0), 0, [("oid", "Cisco IOS Software")])
    result = _run_v3_probe(monkeypatch, [ok, miss, miss])
    assert result["snmp_version_used"] == "v3"
    assert result["snmp_security_level"] == "authNoPriv"
    assert result["snmp_v3_failure_kind"] is None
    assert result["snmp_sysdescr"] == "Cisco IOS Software"
