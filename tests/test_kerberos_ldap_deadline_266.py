"""266-06 D-19: the Kerberos scanner's anonymous LDAP leg has one hard deadline.

ldap3's ``receive_timeout`` is per ``recv``, so a peer that answers one byte at
a time stretched a 1 s timeout to 71.8 s (RESEARCH M4).  ``_probe_ldap_anon``
now runs its body in a daemon worker thread joined against one monotonic
deadline that covers connect, bind and both searches.

The real-socket tests use loopback peers and the real ldap3 (installed in the
Linux Full Suite via ``[all]`` -> ``[adcs]``); ``run_with_watchdog`` makes a
regression fail rather than hang.  The parsing tests use a stand-in ldap3
module that emulates ``get_info=NONE`` (NO_INFO) list-valued attributes.
"""
import json
import sys
import types

import pytest

from quirk.scanner import kerberos_scanner as ks
from tests import kerberos_wire_helpers as kwh


def _assert_skipped_within(result, exc, elapsed, bound=2.5):
    assert exc is None, exc
    assert result["ldap_status"] == "skipped", result
    assert elapsed < bound, elapsed
    assert result["default_naming_context"] == ""
    json.dumps(result)


def test_slow_drip_ldap_peer_is_cut_at_the_deadline():
    peer = kwh.RawPeer(kwh.ldap_slow_drip)
    try:
        result, exc, elapsed = kwh.run_with_watchdog(
            lambda: ks._probe_ldap_anon("127.0.0.1", 1, port=peer.port), 10)
    finally:
        peer.close()
    print(f"slow-drip elapsed {elapsed:.3f}s")
    _assert_skipped_within(result, exc, elapsed)
    assert "deadline" in result["ldap_error"], result
    assert result["ldap_error"] == "LDAP probe exceeded its 1 s deadline"


def test_silent_ldap_peer_returns_within_the_deadline():
    peer = kwh.RawPeer(kwh.silent)
    try:
        result, exc, elapsed = kwh.run_with_watchdog(
            lambda: ks._probe_ldap_anon("127.0.0.1", 1, port=peer.port), 10)
    finally:
        peer.close()
    _assert_skipped_within(result, exc, elapsed)


def test_refused_ldap_port_is_skipped_and_never_raises():
    port = kwh.closed_udp_port()  # nothing listens on TCP at this port either
    result, exc, elapsed = kwh.run_with_watchdog(
        lambda: ks._probe_ldap_anon("127.0.0.1", 1, port=port), 10)
    _assert_skipped_within(result, exc, elapsed)


# --- stand-in ldap3 (NO_INFO shapes) ----------------------------------------


class _Attr:
    def __init__(self, value):
        self.value = value


class _Entry(dict):
    """ldap3 entries answer both ``entry.attr`` and ``entry['attr']``."""

    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


def _install_no_info_ldap3(monkeypatch, *, bind_ok=True, root=None, enc=None):
    calls = {"unbind": 0, "searches": []}

    class Connection:
        def __init__(self, server, **k):
            calls["connection_kwargs"] = k
            self.entries = []
            self.last_error = "anonymous bind rejected"

        def bind(self):
            return bind_ok

        def search(self, base, flt, search_scope="SUBTREE", attributes=()):
            calls["searches"].append(base)
            calls.setdefault("scopes", []).append(search_scope)
            if search_scope != "BASE":
                # Samba AD answers a SUBTREE search operationsError, no entry
                # (UAT-266-11, ledger 261222-kerberos-rootdse-read-subtree-scope).
                self.entries = []
                return False
            if base == "":
                self.entries = [_Entry(defaultNamingContext=_Attr(root))] if root is not None else []
            else:
                self.entries = [_Entry({"msDS-SupportedEncryptionTypes": _Attr(enc)})]

        def unbind(self):
            calls["unbind"] += 1

    def Server(host, **k):
        calls["server_host"] = host
        calls["server_kwargs"] = k
        return object()

    mod = types.SimpleNamespace(Server=Server, Connection=Connection,
                                ANONYMOUS="ANONYMOUS", NONE="NONE-SENTINEL",
                                BASE="BASE", SUBTREE="SUBTREE")
    monkeypatch.setitem(sys.modules, "ldap3", mod)
    return calls


def test_server_gets_get_info_none_and_the_port(monkeypatch):
    calls = _install_no_info_ldap3(monkeypatch, root=["DC=quirk,DC=lab"], enc=["24"])
    ks._probe_ldap_anon("dc01.quirk.lab", 1, port=3389)
    assert calls["server_kwargs"]["get_info"] == "NONE-SENTINEL"
    assert calls["server_kwargs"]["port"] == 3389
    assert calls["server_kwargs"]["allowed_referral_hosts"] == []
    assert calls["unbind"] == 1


def test_default_port_is_389(monkeypatch):
    calls = _install_no_info_ldap3(monkeypatch, root=["DC=quirk,DC=lab"], enc=["24"])
    ks._probe_ldap_anon("dc01.quirk.lab", 1)
    assert calls["server_kwargs"]["port"] == 389


def test_no_info_list_values_are_parsed(monkeypatch):
    _install_no_info_ldap3(monkeypatch, root=["DC=quirk,DC=lab"], enc=["24"])
    result = ks._probe_ldap_anon("dc01.quirk.lab", 1)
    json.dumps(result)
    assert result["ldap_status"] == "ok"
    assert result["default_naming_context"] == "DC=quirk,DC=lab"
    assert result["msDS-SupportedEncryptionTypes"] == 24


def test_scalar_values_still_parse(monkeypatch):
    _install_no_info_ldap3(monkeypatch, root="DC=corp,DC=local", enc=24)
    result = ks._probe_ldap_anon("dc01.corp.local", 1)
    assert result["default_naming_context"] == "DC=corp,DC=local"
    assert result["msDS-SupportedEncryptionTypes"] == 24


def test_absent_naming_context_is_empty_string(monkeypatch):
    _install_no_info_ldap3(monkeypatch, root=None)
    result = ks._probe_ldap_anon("dc01.corp.local", 1)
    assert result == {"ldap_status": "ok", "msDS-SupportedEncryptionTypes": None,
                      "default_naming_context": ""}


@pytest.mark.parametrize("root, expected", [
    (["DC=quirk,DC=lab"], "DC=quirk,DC=lab"), (None, ""),
])
def test_bind_rejected_result_carries_the_naming_context(monkeypatch, root, expected):
    calls = _install_no_info_ldap3(monkeypatch, bind_ok=False, root=root)
    result = ks._probe_ldap_anon("dc01.quirk.lab", 1)
    json.dumps(result)
    assert result["ldap_status"] == "anonymous-bind-rejected"
    assert result["default_naming_context"] == expected
    assert calls["unbind"] == 1
