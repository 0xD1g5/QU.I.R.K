"""TLS for the LDAP connectors (AD CS, S/MIME, code signing), Phase 280.1.

``ldaps://`` (or a bare ``host:636`` / ``host:3269``) means TLS from the first
byte; there is no fallback to plaintext. A certificate is verified only when a
password will be sent: the anonymous connectors send no secret, and an
untrusted certificate is an ordinary thing to meet on a host being assessed.

``ldap3`` is an optional extra, so callers pass the module in.
"""
from __future__ import annotations

import ipaddress
import ssl

from quirk.util.target_trust import SHAPE_LDAP, parse_target

# LDAPS and the Active Directory global catalog over TLS.
_TLS_PORTS = frozenset({636, 3269})

CAUSE_INSECURE_TRANSPORT = "insecure-transport"
CAUSE_CERT_NOT_VERIFIED = "certificate-not-verified"
CAUSE_CA_FILE = "ca-file-unusable"


class LdapTransportRefused(Exception):
    """The bind was not attempted, to keep the password off the wire."""

    def __init__(self, cause: str, message: str):
        super().__init__(message)
        self.cause = cause


def target_uses_tls(target) -> bool:
    """True when *target* asks for TLS. An explicit scheme beats the port."""
    if hasattr(target, "host"):
        return bool(getattr(target, "use_ssl", False)) or (
            getattr(target, "port", None) in _TLS_PORTS)
    parsed = parse_target(str(target), SHAPE_LDAP)
    if parsed.scheme:
        return parsed.scheme == "ldaps"
    return parsed.port in _TLS_PORTS


def _context(verify: bool, ca_file: "str | None") -> ssl.SSLContext:
    ctx = ssl.create_default_context(cafile=ca_file or None)
    # Python 3.13+ turns this on by default; private CAs often lack the
    # extensions it demands. Chain and host name are still checked.
    ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
    if ca_file:
        # Default only from Python 3.13. Without it the issuing CA of a
        # two-tier PKI is refused as an anchor and only the root works.
        ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    if not verify:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def make_tls(ldap3, host: str, *, verify: bool, ca_file: "str | None" = None):
    """An ``ldap3.Tls`` whose host check is the standard library's.

    ldap3's own check compares DNS names only, so a target given as an IP
    address could never verify.
    """
    try:
        ctx = _context(verify, ca_file if verify else None)
    except (OSError, TypeError, ValueError) as exc:  # ssl.SSLError is an OSError
        raise LdapTransportRefused(
            CAUSE_CA_FILE,
            "connectors.adcs_ca_file could not be read as PEM certificates "
            f"({type(exc).__name__}); password not sent",
        ) from exc
    try:
        ipaddress.ip_address(host)
        sni = host if verify else None  # an IP is never sent as SNI
    except ValueError:
        sni = host

    class _Tls(ldap3.Tls):
        def wrap_socket(self, connection, do_handshake=False):
            connection.socket = ctx.wrap_socket(
                connection.socket, server_side=False,
                do_handshake_on_connect=do_handshake, server_hostname=sni,
            )

    return _Tls()


def is_certificate_failure(exc: BaseException) -> bool:
    """True when the TLS handshake stopped because the certificate did not verify.

    ldap3 re-raises the ssl error as its own class, so only the text survives.
    """
    return "certificate verify failed" in str(exc).lower().replace("_", " ")
