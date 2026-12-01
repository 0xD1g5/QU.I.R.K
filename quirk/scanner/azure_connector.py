"""Azure cloud connector for cryptographic resource enumeration (SCAN-07).

Scans Key Vault keys and App Gateway TLS policies.
Uses DefaultAzureCredential for ambient auth — no credentials stored.
Degrades gracefully when azure SDK is not installed.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import List, Optional

from quirk.models import CryptoEndpoint
from quirk.scanner.target_outcome import (
    OUTCOME_AUTH_FAILED,
    TargetOutcomeContractError,
    outcome_for_cloud_exception,
)
from quirk.util.safe_exc import safe_str

# ---------------------------------------------------------------------------
# azure SDK optional import (D-16, D-18)
# Names must remain at module level (even as None) for test patching.
# ---------------------------------------------------------------------------
try:
    from azure.identity import DefaultAzureCredential
    from azure.keyvault.keys import KeyClient
    AZURE_AVAILABLE = True
except ImportError:
    AZURE_AVAILABLE = False
    DefaultAzureCredential = None  # type: ignore[assignment,misc]
    KeyClient = None  # type: ignore[assignment,misc]

# ---------------------------------------------------------------------------
# Azure Key Type -> (algorithm, key_size_hint) mapping
# Actual key_size comes from key properties when available.
# ---------------------------------------------------------------------------
AZURE_KEY_TYPE_MAP = {
    "RSA": ("RSA", None),
    "RSA-HSM": ("RSA", None),
    "EC": ("ECDSA", None),
    "EC-HSM": ("ECDSA", None),
    "oct": ("AES", None),
    "oct-HSM": ("AES", None),
}

# Phase 72 D-12 (WR-03): EC curve name -> key size (bits) for KeyVault EC keys.
_AZURE_EC_CURVE_SIZES = {
    "P-256": 256,
    "P-384": 384,
    "P-521": 521,
    "secp256k1": 256,
    "P-256K": 256,
}


def _note_failure(outcomes, target, exc, *, row_emitted: bool = False) -> None:
    """Record a swallowed Azure failure against ``target`` (no-op without a sink)."""
    if outcomes is not None:
        kind, detail = outcome_for_cloud_exception(exc)
        outcomes.record(target, kind, detail, row_emitted=row_emitted)


def _jwk_value(v) -> str:
    """Plain string for an SDK enum (or str). ``str()`` of the SDK's str-mixin
    enums is "JsonWebKeyType.RSA" on Python 3.11+, so read ``.value``."""
    if v is None:
        return ""
    return str(getattr(v, "value", v))


def _scan_keyvault_keys(
    credential, vault_url: str, logger, *, outcomes=None
) -> List[CryptoEndpoint]:
    """Enumerate Key Vault keys and map to CryptoEndpoint instances.

    The listing returns ``KeyProperties`` (no key type or material), so each
    enabled key is read through ``get_key`` (Phase 241 CONN-01).
    """
    results: List[CryptoEndpoint] = []
    try:
        client = KeyClient(vault_url, credential)
        attempted = 0
        succeeded = 0
        all_auth = True
        last_exc = None
        for props in client.list_properties_of_keys():
            host = props.id if props.id else vault_url
            if props.enabled is False:
                results.append(
                    CryptoEndpoint(
                        host=host,
                        port=0,
                        protocol="AZURE",
                        service_detail="KeyVault",
                        cloud_scan_json=json.dumps(
                            {
                                "name": props.name,
                                "vault_url": vault_url,
                                "enabled": False,
                                "note": "disabled",
                            },
                            default=str,
                        ),
                    )
                )
                continue
            attempted += 1
            try:
                key = client.get_key(props.name)
                kty = _jwk_value(key.key_type)
                alg_name, _ = AZURE_KEY_TYPE_MAP.get(kty, (kty, None))
                jwk = key.key
                key_size = None
                if "rsa" in kty.lower():
                    n_val = getattr(jwk, "n", None)
                    if n_val:
                        key_size = int.from_bytes(n_val, "big").bit_length()
                elif kty.lower().startswith("ec"):
                    key_size = _AZURE_EC_CURVE_SIZES.get(
                        _jwk_value(getattr(jwk, "crv", None))
                    )
                # oct: the service never returns k, so size stays None.
                results.append(
                    CryptoEndpoint(
                        host=host,  # props.id: stable across rotations and states
                        port=0,
                        protocol="AZURE",
                        cert_pubkey_alg=alg_name,
                        cert_pubkey_size=key_size,
                        cloud_scan_json=json.dumps(
                            {
                                "name": key.name,
                                "key_type": kty,
                                "key_size": key_size,
                                "vault_url": vault_url,
                                "version": getattr(key.properties, "version", None),
                            },
                            default=str,
                        ),
                        service_detail="KeyVault",
                    )
                )
                succeeded += 1
            except TargetOutcomeContractError:
                raise
            except Exception as exc:
                if logger:
                    logger.v(
                        f"KeyVault get_key error for {props.name} in "
                        f"{vault_url}: {safe_str(exc)}"
                    )
                last_exc = exc
                if outcome_for_cloud_exception(exc)[0] != OUTCOME_AUTH_FAILED:
                    all_auth = False
                results.append(
                    CryptoEndpoint(
                        host=host,
                        port=0,
                        protocol="AZURE",
                        service_detail="KeyVault",
                        scan_error=f"keyvault-get-key-error: {safe_str(exc)}",
                        cloud_scan_json=json.dumps(
                            {"name": props.name, "vault_url": vault_url},
                            default=str,
                        ),
                    )
                )
        if attempted and not succeeded and all_auth and last_exc is not None:
            # Per-key error rows already carry this failure (WR-02).
            _note_failure(outcomes, vault_url, last_exc, row_emitted=True)
        elif outcomes is not None:
            outcomes.answered(vault_url)
    except TargetOutcomeContractError:
        raise
    except Exception as exc:
        if logger:
            logger.v(f"KeyVault scan error for {vault_url}: {safe_str(exc)}")
        _note_failure(outcomes, vault_url, exc)
    return results


def _scan_app_gateways(
    credential, subscription_id: str, logger, *, outcomes=None
) -> List[CryptoEndpoint]:
    """Enumerate Azure Application Gateways and capture TLS policy info."""
    results: List[CryptoEndpoint] = []
    try:
        from azure.mgmt.network import NetworkManagementClient  # type: ignore[import-untyped]
        client = NetworkManagementClient(credential, subscription_id)
        for gateway in client.application_gateways.list_all():
            try:
                ssl_policy = getattr(gateway, "ssl_policy", None)
                if ssl_policy is None:
                    continue
                min_proto = getattr(ssl_policy, "min_protocol_version", None)
                cipher_suites = getattr(ssl_policy, "cipher_suites", None)
                policy_name = getattr(ssl_policy, "policy_name", None)
                ssl_policy_dict = {
                    "min_protocol_version": str(min_proto) if min_proto else None,
                    "cipher_suites": [str(c) for c in (cipher_suites or [])],
                    "policy_name": str(policy_name) if policy_name else None,
                }
                ep = CryptoEndpoint(
                    host=gateway.id,
                    port=443,
                    protocol="AZURE",
                    tls_version=str(min_proto) if min_proto else None,
                    cloud_scan_json=json.dumps(ssl_policy_dict, default=str),
                    service_detail="AppGateway",
                )
                results.append(ep)
            except Exception as exc:
                if logger:
                    logger.v(f"AppGateway policy scan error: {safe_str(exc)}")
        if outcomes is not None:
            outcomes.answered(subscription_id)
    except TargetOutcomeContractError:
        raise
    except ImportError:
        if logger:
            logger.v("azure-mgmt-network failed to import (a core dependency; reinstall quirk-scanner) — App Gateway scanning unavailable")
    except Exception as exc:
        if logger:
            logger.v(f"App Gateway scan error: {safe_str(exc)}")
        _note_failure(outcomes, subscription_id, exc)
    return results


def _scan_blob_encryption(
    credential,
    subscription_id: str,
    logger,
    session_start=None,
    *,
    outcomes=None,
) -> List[CryptoEndpoint]:
    """Detect Azure Blob container encryption posture (STOR-02).

    Azure encryption is at the storage account level, not per-container. This function
    enumerates every storage account in the subscription, reads encryption.key_source from
    the account, and creates one CryptoEndpoint per container with the parent account's
    encryption setting applied.

    keySource ladder per D-04 (lowercased comparison) — three-way branch:
      "microsoft.keyvault" → BLOB/cmk      (finding_id BLOB-CMK,      severity None)
      "microsoft.storage"  → BLOB/platform-managed (finding_id BLOB-PLATFORM, MEDIUM)
      absent / null / ""   → BLOB/unknown  (finding_id BLOB-UNKNOWN,  MEDIUM)
    BLOCK-04: BLOB-PLATFORM and BLOB-UNKNOWN share severity tier but are
    semantically distinct findings; differentiated via service_detail and
    dat_scan_json["finding_id"]. No new schema column.

    Uses inline import for azure-mgmt-storage (function-body scope, ImportError-guarded)
    following the _scan_app_gateways pattern. azure-mgmt-storage is in [cloud] extras only.

    Args:
        credential: DefaultAzureCredential (or MagicMock in tests).
        subscription_id: Azure subscription UUID.
        logger: optional logger with .v() method.
        session_start: timezone-aware datetime; falls back to now() when absent (ISSUE-3).
        outcomes: optional TargetOutcomes sink (Phase 235.3); records against
            ``outcomes.sole_target()`` (the subscription).
    """
    results: List[CryptoEndpoint] = []
    if not AZURE_AVAILABLE:
        if logger:
            logger.v("azure SDK failed to import (a core dependency; reinstall quirk-scanner) — Azure Blob scanning unavailable")
        return results

    ts = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)

    try:
        from azure.mgmt.storage import StorageManagementClient  # type: ignore[import-untyped]
    except ImportError:
        if logger:
            logger.v("azure-mgmt-storage not installed — Azure Blob scanning unavailable")
        return results

    try:
        client = StorageManagementClient(credential, subscription_id)
        blob_target = outcomes.sole_target() if outcomes is not None else None
        for account in client.storage_accounts.list():
            account_name = getattr(account, "name", None) or "unknown"
            try:
                enc = getattr(account, "encryption", None)
                if enc is None:
                    key_source_raw = ""
                else:
                    key_source_raw = str(getattr(enc, "key_source", "") or "")
                key_source = key_source_raw.lower()

                if key_source == "microsoft.keyvault":
                    service_detail = "BLOB/cmk"
                    finding_id = "BLOB-CMK"
                    description = "Customer-managed key (Azure Key Vault)"
                    severity = None
                elif key_source == "microsoft.storage":
                    service_detail = "BLOB/platform-managed"
                    finding_id = "BLOB-PLATFORM"
                    description = (
                        "Platform-managed AES-256 (Microsoft.Storage) — "
                        "not customer-managed"
                    )
                    severity = "MEDIUM"
                else:
                    # absent / null / "" / unrecognized → unknown (BLOCK-04, D-04)
                    service_detail = "BLOB/unknown"
                    finding_id = "BLOB-UNKNOWN"
                    description = (
                        "Encryption key source unavailable — could not "
                        "determine key management type"
                    )
                    severity = "MEDIUM"

                # Extract resource group from ARM resource ID per Pitfall 2:
                # /subscriptions/{sub}/resourceGroups/{rg}/providers/...
                account_id = getattr(account, "id", "") or ""
                try:
                    rg = account_id.split("/resourceGroups/")[1].split("/")[0]
                except (IndexError, AttributeError):
                    if logger:
                        logger.v(f"Azure Blob: cannot parse resource group from {account_id}")
                    continue

                # Enumerate containers — one CryptoEndpoint per container
                try:
                    containers = list(client.blob_containers.list(
                        resource_group_name=rg,
                        account_name=account_name,
                    ))
                except Exception as exc:
                    if logger:
                        logger.v(f"Azure Blob list containers error for {account_name}: {safe_str(exc)}")
                    continue

                for container in containers:
                    container_name = getattr(container, "name", "") or "default"
                    container_id = getattr(container, "id", "") or f"{account_id}/blobServices/default/containers/{container_name}"
                    ep = CryptoEndpoint(
                        host=container_id,
                        port=0,
                        protocol="AZURE_BLOB",
                        service_detail=service_detail,
                        dat_scan_json=json.dumps({
                            "account": account_name,
                            "container": container_name,
                            "key_source": key_source_raw or "absent",
                            "finding_id": finding_id,
                            "description": description,
                        }, default=str),
                        scanned_at=ts,
                    )
                    if severity:
                        ep.severity = severity
                    results.append(ep)
            except Exception as exc:
                if logger:
                    logger.v(f"Azure Blob account scan error for {account_name}: {safe_str(exc)}")
        if outcomes is not None:
            outcomes.answered(blob_target)
    except TargetOutcomeContractError:
        raise
    except Exception as exc:
        if logger:
            logger.v(f"Azure Blob scan error: {safe_str(exc)}")
        if outcomes is not None:
            _note_failure(outcomes, outcomes.sole_target(), exc)
    return results


def scan_azure_targets(
    subscription_id: str,
    keyvault_urls: Optional[List[str]] = None,
    logger=None,
    *,
    outcomes=None,
) -> List[CryptoEndpoint]:
    """Enumerate Azure cryptographic resources and return as CryptoEndpoint list.

    Scans: Key Vault keys, App Gateway TLS policies.

    Args:
        subscription_id: Azure subscription UUID string.
        keyvault_urls: List of Key Vault base URLs (e.g. "https://myvault.vault.azure.net").
        logger: Optional logger with .v() method.
        outcomes: Optional TargetOutcomes sink (Phase 235.3). Records against the
            raw configured strings: each ``keyvault_urls`` entry and the raw
            ``subscription_id`` (App Gateway). Labels are never recomputed here.

    Returns:
        List of CryptoEndpoint instances. Empty list if azure SDK not installed.
    """
    if not AZURE_AVAILABLE:
        if logger:
            logger.v("azure SDK failed to import (a core dependency; reinstall quirk-scanner) — Azure scanning unavailable")
        return []
    try:
        credential = DefaultAzureCredential()
    except TargetOutcomeContractError:
        raise
    except Exception as exc:
        if outcomes is None:
            raise
        if logger:
            logger.v(f"Azure credential construction failed: {safe_str(exc)}")
        for target in list(outcomes.expected):
            _note_failure(outcomes, target, exc)
        return []
    results: List[CryptoEndpoint] = []
    for vault_url in (keyvault_urls or []):
        results.extend(_scan_keyvault_keys(credential, vault_url, logger, outcomes=outcomes))
    if subscription_id:
        results.extend(_scan_app_gateways(credential, subscription_id, logger, outcomes=outcomes))
    return results
