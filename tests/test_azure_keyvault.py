"""Phase 241 / CONN-01: Azure Key Vault keys read through the real SDK models.

The pre-241 tests fed the connector MagicMock keys carrying ``key_type`` / ``n``
/ ``crv`` attributes that the real ``KeyProperties`` never has, so they passed
while the connector silently produced zero rows against a real vault. These
tests build keys with ``KeyProperties._from_key_item`` and
``KeyVaultKey._from_key_bundle`` (the SDK's own constructors), so the shape of
the objects handed to the connector is the shape the SDK returns.
"""
from __future__ import annotations

import base64
import json
from unittest.mock import MagicMock, patch

import pytest

pytest.importorskip("azure.keyvault.keys")

from azure.core.exceptions import HttpResponseError, ResourceNotFoundError  # noqa: E402
from azure.keyvault.keys import KeyProperties, KeyVaultKey  # noqa: E402
from azure.keyvault.keys._generated.models import KeyBundle, KeyItem  # noqa: E402

V = "https://vault.azure.net"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _item(name: str, enabled: bool = True) -> KeyProperties:
    return KeyProperties._from_key_item(
        KeyItem({"kid": f"{V}/keys/{name}", "attributes": {"enabled": enabled}})
    )


def _bundle(name: str, **jwk) -> KeyVaultKey:
    for field in ("n", "e", "x", "y"):
        if isinstance(jwk.get(field), bytes):
            jwk[field] = _b64(jwk[field])
    return KeyVaultKey._from_key_bundle(
        KeyBundle(
            {
                "key": {"kid": f"{V}/keys/{name}/v1", **jwk},
                "attributes": {"enabled": True},
            }
        )
    )


def _modulus(bits: int, width: int | None = None) -> bytes:
    """Big-endian modulus of exactly ``bits`` bits, left-padded to ``width`` bytes."""
    n = (1 << (bits - 1)) | 1
    return n.to_bytes(width or (bits + 7) // 8, "big")


def _rsa(name: str, bits: int = 2048, width: int | None = None) -> KeyVaultKey:
    return _bundle(name, kty="RSA", n=_modulus(bits, width), e=b"\x01\x00\x01")


class _Resp:
    """Minimal response object azure-core accepts when building an HttpResponseError."""

    def __init__(self, status_code: int) -> None:
        self.status_code = status_code
        self.reason = "Forbidden"
        self.headers: dict = {}
        self._body = json.dumps(
            {"error": {"code": "Forbidden", "message": "Caller is not authorized"}}
        )

    def text(self, encoding=None):
        return self._body

    def body(self):
        return self._body.encode()


def _forbidden() -> HttpResponseError:
    return HttpResponseError(response=_Resp(403))


def _scan(items, table=None, outcomes=None, list_exc=None):
    """Run _scan_keyvault_keys with a stub client; returns (rows, client)."""
    from quirk.scanner import azure_connector

    client = MagicMock()
    if list_exc is not None:
        client.list_properties_of_keys.side_effect = list_exc
    else:
        client.list_properties_of_keys.return_value = iter(items)
    table = table or {}

    def _get_key(name, **kw):
        val = table[name]
        if isinstance(val, Exception):
            raise val
        return val

    client.get_key.side_effect = _get_key
    with patch.object(azure_connector, "KeyClient", return_value=client):
        rows = azure_connector._scan_keyvault_keys(
            MagicMock(), V, None, outcomes=outcomes
        )
    return rows, client


def _cloud(row) -> dict:
    return json.loads(row.cloud_scan_json)


def test_keyvault_n_keys_yield_n_rows_with_alg_and_size():
    items = [_item("rsa1"), _item("ec1"), _item("ec2")]
    table = {
        "rsa1": _rsa("rsa1", 3072),
        "ec1": _bundle("ec1", kty="EC-HSM", crv="P-256K", x=b"\x01", y=b"\x02"),
        "ec2": _bundle("ec2", kty="EC", crv="P-384", x=b"\x01", y=b"\x02"),
    }
    sink = TargetOutcomes([V])
    rows, client = _scan(items, table, sink)
    assert len(rows) == 3
    assert [r.cert_pubkey_alg for r in rows] == ["RSA", "ECDSA", "ECDSA"]
    assert [r.cert_pubkey_size for r in rows] == [3072, 256, 384]
    assert [_cloud(r)["key_type"] for r in rows] == ["RSA", "EC-HSM", "EC"]
    assert [c.args[0] for c in client.get_key.call_args_list] == ["rsa1", "ec1", "ec2"]
    assert sink.resolved()[0].kind == "answered"


def test_keyvault_rsa_size_from_modulus_bits_not_bytes():
    rows, _ = _scan(
        [_item("a"), _item("b")],
        {"a": _rsa("a", 2048), "b": _rsa("b", 2047, width=256)},
    )
    assert [r.cert_pubkey_size for r in rows] == [2048, 2047]


def test_keyvault_oct_hsm_has_aes_and_no_size():
    rows, _ = _scan(
        [_item("o")], {"o": _bundle("o", kty="oct-HSM")}
    )
    assert rows[0].cert_pubkey_alg == "AES"
    assert rows[0].cert_pubkey_size is None


def test_keyvault_disabled_key_noted_and_never_fetched():
    rows, client = _scan(
        [_item("off", enabled=False), _item("on")], {"on": _rsa("on", 2048)}
    )
    assert len(rows) == 2
    off = rows[0]
    assert not off.cert_pubkey_alg
    assert _cloud(off)["note"] == "disabled"
    assert _cloud(off)["enabled"] is False
    assert [c.args[0] for c in client.get_key.call_args_list] == ["on"]


def test_keyvault_per_key_failure_isolated():
    sink = TargetOutcomes([V])
    rows, _ = _scan(
        [_item("bad"), _item("good")],
        {"bad": ResourceNotFoundError("gone"), "good": _rsa("good", 2048)},
        sink,
    )
    assert len(rows) == 2
    assert rows[0].scan_error.startswith("keyvault-get-key-error:")
    assert rows[1].cert_pubkey_alg == "RSA" and rows[1].cert_pubkey_size == 2048
    assert sink.resolved()[0].kind == "answered"


def test_keyvault_row_host_is_unversioned_listing_id():
    """WR-01: rotation must not create a new endpoint (host != versioned kid)."""
    rows, _ = _scan([_item("rsa1")], {"rsa1": _rsa("rsa1", 2048)})
    assert rows[0].host == f"{V}/keys/rsa1"
    assert _cloud(rows[0])["version"] == "v1"


def test_keyvault_listing_403_is_auth_failed():
    sink = TargetOutcomes([V])
    rows, _ = _scan([], outcomes=sink, list_exc=_forbidden())
    assert rows == []
    assert sink.resolved()[0].kind == "auth_failed"


def test_keyvault_every_get_key_403_is_auth_failed():
    sink = TargetOutcomes([V])
    rows, _ = _scan(
        [_item("a"), _item("b")],
        {"a": _forbidden(), "b": _forbidden()},
        sink,
    )
    assert len(rows) == 2
    assert all(r.scan_error.startswith("keyvault-get-key-error:") for r in rows)
    assert sink.resolved()[0].kind == "auth_failed"


def test_keyvault_all_403_vault_adds_no_duplicate_error_row():
    """WR-02: in-band per-key rows exist, so classification adds none for the vault."""
    from run_scan import _classify_connector_outcomes

    other = "https://other.vault.azure.net"
    sink = TargetOutcomes([V, other])
    rows, _ = _scan([_item("a"), _item("b")], {"a": _forbidden(), "b": _forbidden()}, sink)
    sink.answered(other)
    errors = []
    out = _classify_connector_outcomes("azure", sink, rows, errors, MagicMock())
    assert out is rows
    assert errors == []


def test_keyvault_rows_reach_cbom_as_algorithm_components():
    from tests.test_cbom_coverage import _algorithm_components
    from quirk.cbom.builder import build_cbom

    rows, _ = _scan(
        [_item("r"), _item("e")],
        {
            "r": _rsa("r", 3072),
            "e": _bundle("e", kty="EC-HSM", crv="P-256K", x=b"\x01", y=b"\x02"),
        },
    )
    comps = _algorithm_components(build_cbom(rows))
    got = {
        (c.name, c.crypto_properties.algorithm_properties.parameter_set_identifier)
        for c in comps
    }
    assert ("RSA", "3072") in got
    assert "ECDSA" in {n for n, _ in got}


def test_certificate_client_import_removed():
    from quirk.scanner import azure_connector

    assert not hasattr(azure_connector, "CertificateClient")


# ---------------------------------------------------------------------------
# Phase 235.3 (COVTRUTH-01): per-target outcome recording
# ---------------------------------------------------------------------------

from quirk.scanner.target_outcome import (  # noqa: E402
    TargetOutcomeContractError,
    TargetOutcomes,
)

_VAULT = V


# Stubs carry the exact class names the classifier matches by (no azure import).
class CredentialUnavailableError(Exception):
    pass


class ClientAuthenticationError(Exception):
    pass


class ServiceRequestError(Exception):
    pass


def _kv_with(effect_or_keys, outcomes, vault_url=_VAULT):
    from quirk.scanner import azure_connector
    client = MagicMock()
    if isinstance(effect_or_keys, Exception):
        client.list_properties_of_keys.side_effect = effect_or_keys
    else:
        client.list_properties_of_keys.return_value = iter(effect_or_keys)
        client.get_key.side_effect = lambda name, **kw: _rsa(name, 2048)
    with patch.object(azure_connector, "KeyClient", return_value=client):
        return azure_connector._scan_keyvault_keys(
            MagicMock(), vault_url, None, outcomes=outcomes
        )


@pytest.mark.parametrize(
    "exc, kind",
    [
        (CredentialUnavailableError("no cred"), "missing_credentials"),
        (ClientAuthenticationError("bad token"), "auth_failed"),
        (ServiceRequestError("conn refused"), "unreachable"),
    ],
)
def test_keyvault_outcome_failure_kinds(exc, kind):
    sink = TargetOutcomes([_VAULT])
    assert _kv_with(exc, sink) == []
    (o,) = sink.resolved()
    assert o.kind == kind


def test_keyvault_outcome_zero_keys_answered():
    sink = TargetOutcomes([_VAULT])
    _kv_with([], sink)
    (o,) = sink.resolved()
    assert o.kind == "answered"


def test_keyvault_outcome_none_sink_unchanged():
    results = _kv_with([_item("k")], None)
    assert len(results) == 1


def test_keyvault_outcome_contract_violation_propagates():
    sink = TargetOutcomes(["not-this-target"])
    with pytest.raises(TargetOutcomeContractError):
        _kv_with([], sink)
    sink2 = TargetOutcomes(["not-this-target"])
    with pytest.raises(TargetOutcomeContractError):
        _kv_with(ServiceRequestError("x"), sink2)


def test_scan_azure_targets_outcome_labels_exact_and_hermetic(monkeypatch):
    """One answered per configured target (vault URLs + subscription), no extras;
    DefaultAzureCredential is stubbed so no real credential chain runs."""
    from quirk.scanner import azure_connector
    sub = "sub-0000"
    sink = TargetOutcomes([_VAULT, sub])
    client = MagicMock()
    client.list_properties_of_keys.return_value = iter([])
    net = MagicMock()
    net.application_gateways.list_all.return_value = []
    fake_net_mod = MagicMock()
    fake_net_mod.NetworkManagementClient.return_value = net
    monkeypatch.setitem(__import__("sys").modules, "azure.mgmt.network", fake_net_mod)
    with patch.object(azure_connector, "AZURE_AVAILABLE", True), \
         patch.object(azure_connector, "DefaultAzureCredential", return_value=MagicMock()), \
         patch.object(azure_connector, "KeyClient", return_value=client):
        azure_connector.scan_azure_targets(sub, [_VAULT], None, outcomes=sink)
    out = sink.resolved()
    assert len(out) == 2
    assert all(o.kind == "answered" for o in out)


def test_scan_azure_targets_credential_construction_failure_recorded():
    from quirk.scanner import azure_connector
    sink = TargetOutcomes([_VAULT])
    with patch.object(azure_connector, "AZURE_AVAILABLE", True), \
         patch.object(
             azure_connector, "DefaultAzureCredential",
             side_effect=CredentialUnavailableError("none"),
         ):
        assert azure_connector.scan_azure_targets("", [_VAULT], None, outcomes=sink) == []
    assert sink.resolved()[0].kind == "missing_credentials"


def test_app_gateway_outcome_zero_gateways_answered_and_failure(monkeypatch):
    from quirk.scanner import azure_connector
    net = MagicMock()
    net.application_gateways.list_all.return_value = []
    mod = MagicMock()
    mod.NetworkManagementClient.return_value = net
    monkeypatch.setitem(__import__("sys").modules, "azure.mgmt.network", mod)
    sink = TargetOutcomes(["sub-1"])
    azure_connector._scan_app_gateways(MagicMock(), "sub-1", None, outcomes=sink)
    assert sink.resolved()[0].kind == "answered"

    net.application_gateways.list_all.side_effect = ClientAuthenticationError("401")
    sink2 = TargetOutcomes(["sub-1"])
    azure_connector._scan_app_gateways(MagicMock(), "sub-1", None, outcomes=sink2)
    assert sink2.resolved()[0].kind == "auth_failed"
