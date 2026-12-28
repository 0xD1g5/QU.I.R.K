"""One place for the sslyze names that differ between 6.x and 7.x (Phase 278 D-63).

sslyze 6 keeps its OpenSSL-name to RFC-name tables private (``_TLS_OPENSSL_TO_RFC_NAMES_MAPPING``);
sslyze 7 publishes them (``TLS_OPENSSL_TO_RFC_NAMES_MAPPING``). A test that needs the tables asks
here, so no test file names a private sslyze attribute that only one of the two versions has.
"""
from __future__ import annotations

from typing import Dict, Tuple


def _table(module, public: str) -> Dict[str, str]:
    for name in (public, "_" + public):
        found = getattr(module, name, None)
        if found is not None:
            return found
    raise AttributeError(f"neither {public} nor _{public} exists in {module.__name__}")


def openssl_to_rfc_tables() -> Tuple[Dict[str, str], Dict[str, str]]:
    """``(SSL 2.0 table, TLS table)``, each mapping an OpenSSL suite name to its RFC name."""
    from sslyze.plugins.openssl_cipher_suites import cipher_suites as cs  # noqa: PLC0415

    return _table(cs, "SSLV2_OPENSSL_TO_RFC_NAMES_MAPPING"), _table(cs, "TLS_OPENSSL_TO_RFC_NAMES_MAPPING")


def tls_openssl_to_rfc() -> Dict[str, str]:
    return openssl_to_rfc_tables()[1]
