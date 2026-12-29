"""The one list of scanner names and the protocol -> source table (Phase 279 D-09, D-19, D-32).

FastAPI-free: ``finding_derivation`` (which the notify dispatcher and the CLI scheduler import
without the ``[dashboard]`` extra) uses it, and plan 03's identity-check attribution shares
``SCANNER_SOURCES``.

``source_for_row(row)`` answers "which scanner produced the finding of this row?" with one code
of ``SOURCE_CODES``. A row may be a ``CryptoEndpoint``, a test double or a plain dict from the
evaluator. Row text can come from a pushed sensor payload, so only strings are read, only a
bounded slice of a text is looked at, and the result is never anything but a code from the fixed
set: no row text is echoed (T-279-04).

The rules, for a row whose protocol is ADVISORY or ERROR (D-32; the first that matches wins):

1. ``service_detail`` starts with ``BROKER/``                -> ``broker``
2. the row's host is a known scanner name                    -> that scanner's source
3. ERROR rows only: the text of ``scan_error`` before its first colon is a known scanner name
4. anything else                                             -> ``scan``

Every other protocol maps through ``PROTOCOL_SOURCES``; a protocol nobody knows gives ``scan``,
never a blank and never ``tls``. A source the finding's builder already set is not decided here:
callers write ``d.get("source") or source_for_row(row)``.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from quirk.engine.findings_evaluator import BROKER_PROTOCOLS, EMAIL_PROTOCOLS

# One fixed list of scanner names. ``-`` and ``_`` count as the same and the match is on the whole
# name (``normalise_scanner_name``). Keys use the underscore form.
SCANNER_SOURCES: Dict[str, str] = {
    "tls_scanner": "tls",
    "ssh_scanner": "ssh",
    "source_scanner": "source",
    "container_scanner": "container",
    "openapi_scanner": "openapi",
    "codesign_scanner": "codesign",
    "kerberos_scanner": "kerberos",
    "saml_scanner": "saml",
    "jwt_scanner": "jwt",
    "dnssec_scanner": "dnssec",
    "smime_scanner": "smime",
    "adcs_scanner": "adcs",
    "email_scanner": "email",
    "broker_scanner": "broker",
    "rest_fuzzer": "rest_fuzz",
    "aws_connector": "aws",
    "azure_connector": "azure",
    "gcp_connector": "gcp",
    "k8s_connector": "kubernetes",
    "vault_connector": "vault",
    "db_connector": "database",
    "s3_connector": "storage",
    "azure_blob_connector": "storage",
}

# Protocol value -> source, for a row whose protocol is not ADVISORY or ERROR.
PROTOCOL_SOURCES: Dict[str, str] = {
    "TLS": "tls",
    "SSH": "ssh",
    "HTTP": "service",
    "UNKNOWN": "service",
    "KERBEROS": "kerberos",
    "SAML": "saml",
    "JWT": "jwt",
    "BEARER_TOKEN": "bearer_token",
    "DNSSEC": "dnssec",
    "SMIME": "smime",
    "ADCS": "adcs",
    "OPENAPI": "openapi",
    "REST_FUZZ": "rest_fuzz",
    "CONTAINER": "container",
    "SOURCE": "source",
    "CODE_SIGNING": "codesign",
    "AWS": "aws",
    "AZURE": "azure",
    "GCP": "gcp",
    "KUBERNETES": "kubernetes",
    "VAULT": "vault",
    "POSTGRESQL": "database",
    "MYSQL": "database",
    "RDS": "database",
    "CLOUD_SQL": "database",
    "S3": "storage",
    "AZURE_BLOB": "storage",
}
PROTOCOL_SOURCES.update({p: "email" for p in EMAIL_PROTOCOLS})
PROTOCOL_SOURCES.update({p: "broker" for p in BROKER_PROTOCOLS})

SCAN_SOURCE = "scan"

# Every code this module can return (plan 04 checks the page's labels against it).
SOURCE_CODES = frozenset(set(SCANNER_SOURCES.values()) | set(PROTOCOL_SOURCES.values()) | {SCAN_SOURCE})

_NOTICE_PROTOCOLS = frozenset({"ADVISORY", "ERROR"})
_BROKER_DETAIL_PREFIX = "BROKER/"
# A scanner name is short. Text is read only up to here, so a pushed payload cannot make the
# match expensive.
_MAX_NAME_SLICE = 64


def normalise_scanner_name(name: Any) -> Optional[str]:
    """The underscore form of ``name`` when it is a known scanner name, else None.

    Whole-name match: ``saml_scanner`` and ``saml-scanner`` are known, ``saml_scanner_x`` and
    ``xsaml_scanner`` are not. Non-strings are never known.
    """
    if not isinstance(name, str) or len(name) > _MAX_NAME_SLICE:
        return None
    cand = name.lower().replace("-", "_")
    return cand if cand in SCANNER_SOURCES else None


def _get(row: Any, key: str) -> Any:
    value = row.get(key) if isinstance(row, dict) else getattr(row, key, None)
    return value if isinstance(value, str) else None


def source_for_row(row: Any) -> str:
    """The source code of the scanner that produced the finding of ``row`` (see the module text)."""
    raw = _get(row, "protocol") or ""
    protocol = raw.upper()
    if protocol in _NOTICE_PROTOCOLS:
        detail = _get(row, "service_detail")
        if detail and detail.startswith(_BROKER_DETAIL_PREFIX):
            return "broker"
        known = normalise_scanner_name(_get(row, "host"))
        if known:
            return SCANNER_SOURCES[known]
        if protocol == "ERROR":
            head = (_get(row, "scan_error") or "")[:_MAX_NAME_SLICE]
            if ":" in head:
                known = normalise_scanner_name(head.split(":", 1)[0])
                if known:
                    return SCANNER_SOURCES[known]
        return SCAN_SOURCE
    # Exact value first (``AMQPS/Azure-ServiceBus`` is mixed case), then the upper-cased one.
    return PROTOCOL_SOURCES.get(raw) or PROTOCOL_SOURCES.get(protocol) or SCAN_SOURCE


__all__ = [
    "PROTOCOL_SOURCES",
    "SCANNER_SOURCES",
    "SCAN_SOURCE",
    "SOURCE_CODES",
    "normalise_scanner_name",
    "source_for_row",
]
