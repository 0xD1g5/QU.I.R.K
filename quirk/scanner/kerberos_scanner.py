"""Kerberos scanner module -- sends unauthenticated AS-REQ to enumerate KDC encryption types."""

try:
    from impacket.krb5.asn1 import AS_REQ, AS_REP, KRB_ERROR, ETYPE_INFO2, ETYPE_INFO
    from impacket.krb5.asn1 import seq_set, seq_set_iter
    try:
        # impacket>=0.13.0 (current pin) renamed MethodData -> METHOD_DATA.
        # Phase 149-11 reconciliation: the un-guarded name broke the whole
        # try/except import block, silently disabling IMPACKET_AVAILABLE and
        # every Kerberos scan even with a correctly-pinned impacket installed.
        from impacket.krb5.asn1 import METHOD_DATA as MethodData
    except ImportError:
        from impacket.krb5.asn1 import MethodData  # impacket <0.13.0 fallback
    # 230-REVIEW-R2 CR-01: sendReceive is no longer called (it sets no socket
    # timeout and spins forever on a short read); QUIRK frames TCP itself.
    from impacket.krb5.kerberosv5 import KerberosError
    from impacket.krb5 import constants
    from impacket.krb5.types import KerberosException, KerberosTime, Principal
    from pyasn1.codec.ber import encoder, decoder
    from pyasn1.error import PyAsn1Error
    IMPACKET_AVAILABLE = True
except ImportError:
    IMPACKET_AVAILABLE = False

    # 230-REVIEW-R11 IN-02: sentinels that nothing raises, never ``Exception``,
    # so an ``except (PyAsn1Error, KerberosException)`` stays narrow without
    # impacket, the configuration CI runs.
    class PyAsn1Error(Exception):  # type: ignore[no-redef]
        """Stand-in so ``except PyAsn1Error`` resolves without pyasn1."""

    class KerberosException(Exception):  # type: ignore[no-redef]
        """Stand-in so ``except KerberosException`` resolves without impacket."""

    class KerberosError(Exception):  # type: ignore[no-redef]
        """Stand-in so ``except KerberosError`` resolves without impacket."""

        def __init__(self, error=0, packet=0):
            super().__init__()
            self.error = error
            self.packet = packet

import ipaddress  # Phase 77 D-06 — closes scanners-protocol/IN-06
import unicodedata
import json
import math
import logging
import re
import secrets
import socket
import struct
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from quirk.errors import format_error

from quirk.models import CryptoEndpoint
from quirk.util.target_trust import CONNECTOR_FIELD_TARGET_SHAPE, AmbiguousTargetError, parse_target  # 230-REVIEW-R15 CR-02
from quirk.scanner.target_outcome import (
    OUTCOME_ANSWERED,
    OUTCOME_INVALID_CONFIG,
    OUTCOME_UNREACHABLE,
)
from quirk.util.safe_exc import safe_str  # IN-01: sanitize tcp_error onto unreachable endpoint

# Module-level logger
logger = logging.getLogger(__name__)

# Phase 230 D-24: client principal named in the probe AS-REQ.  "Administrator"
# exists by default on AD and Samba AD DC, so the KDC answers
# KDC_ERR_PREAUTH_REQUIRED (25) with PA-ETYPE-INFO2 instead of
# KDC_ERR_C_PRINCIPAL_UNKNOWN (6, no etype data).  An AS-REQ carrying no
# pre-auth data is not a failed logon and does not count toward lockout.
# Defined outside the impacket try-block so the module imports without
# impacket; config.py keeps its own literal (drift-guarded by a test).
DEFAULT_PROBE_PRINCIPAL = "Administrator"

# KDC port for both the TCP probe and the UDP fallback.  A module constant so
# the wire tests can point the real transport at a loopback peer.
KDC_PORT = 88

# 249-01 D-02/A-08: worst-case wall time for ONE target, as a multiple of
# ``scan.timeouts.kerberos_seconds``.  Each leg gets one slice of the
# configured timeout: (1) the TCP deadline covering send + reply, including
# the one retry; (2) the UDP fallback send + recv; (3) the anonymous LDAP
# leg, which since 266-06 D-19 is ONE hard deadline covering connect, bind
# and both searches (a worker thread joined against a monotonic deadline;
# before that, ldap3's per-recv ``receive_timeout`` let a slow-drip peer
# stretch it without bound).  That is three slices in the FQDN worst case;
# the fourth is the IP-target placeholder-realm probe (266-07 D-17), whose TCP
# and UDP attempts (276-04 D-15) share ONE slice; its LDAP fallback is the
# same leg (3), shared with the rows, not a second one.  276-08 D-12: a host
# name whose first realm is wrong runs the same candidate legs (placeholder
# probe, LDAP, further realm probes) inside the same one deadline, so the
# count of legs grows but the 4 x timeout wall time does not.
#
# 276-04 D-25: the multiple is no longer only a sum of slices, it is enforced.
# ``scan_kerberos_targets`` sets ONE ``time.monotonic()`` deadline per target at
# this multiple of the timeout.  Every connect attempt over every resolved
# address, every send and every reply is capped by it (``target_deadline`` in
# ``_kdc_tcp_exchange``), the TCP leg stops early enough to leave the UDP leg
# its slice, and each later leg gets min(timeout, time left).  The operating
# system's name lookup cannot be interrupted and stays outside the deadline,
# as it always did.  Recorded rather than tightened: the transport code carries
# 15 review rounds of history.
KERBEROS_TARGET_TIMEOUT_MULTIPLIER = 4

# 230-REVIEW-R2 CR-01: largest framed TCP reply the probe will read.  The
# probe's replies (KRB_ERROR with ETYPE-INFO2, or a bare AS-REP) are a few KiB;
# 64 KiB leaves wide headroom and matches the UDP probe's 65535-byte read.  A
# larger declared length (e.g. "HTTP" read as 1,213,486,160) is rejected on
# the prefix alone, without reading.
MAX_KDC_TCP_REPLY = 64 * 1024

# 230-REVIEW-R4 WR-01: the one TCP retry after a zero-byte drop shares the
# first attempt's reply deadline.  With less than this many seconds of it left,
# the retry is skipped and the probe goes straight to UDP: a retry that short
# could not complete a connect plus a KDC round trip on a real network.
MIN_TCP_RETRY_S = 0.25


class KerberosTransportError(Exception):
    """The framed TCP exchange with the KDC port failed (230-REVIEW-R2 CR-01).

    ``answered`` is True when the peer sent at least one reply byte (a short
    read, an implausible length prefix, or a stall mid-reply).  Something
    answered on the port but not as a KDC, so the caller must not treat it as a
    plain transport failure.  ``answered`` is False when no reply byte arrived
    (silent peer, or closed or reset before replying).

    ``kind`` says how it failed (230-REVIEW-R3 IN-01/IN-02): ``"eof"`` (peer
    closed), ``"reset"`` (connection reset or aborted), ``"error"`` (another
    socket error mid-read), ``"timeout"`` (deadline passed), ``"framing"``
    (implausible length prefix) or ``"send"`` (the request could not be sent).

    ``deadline`` is the ``time.monotonic()`` reply deadline of the attempt that
    failed, or None when unknown.  The one TCP retry may use only the time left
    before it (230-REVIEW-R4 WR-01).

    ``peer`` is the socket address the failed attempt was connected to (its
    ``getpeername()``), or None when unknown.  The one TCP retry connects to
    exactly that address and no other (230-REVIEW-R5 WR-01/WR-02).
    """

    def __init__(self, message: str, answered: bool, kind=None, deadline=None,
                 peer=None):
        super().__init__(message)
        self.answered = answered
        self.kind = kind
        self.deadline = deadline
        self.peer = peer


class KerberosPrincipalUnknown(Exception):
    """The KDC answered KDC_ERR_C_PRINCIPAL_UNKNOWN (6): reachable, but it
    returned no etype information for the probe principal (Phase 230 D-25)."""

    def __init__(self, principal: str, error_code: int = 6, packet=None):
        super().__init__(
            f"KDC does not know principal {principal!r} (error {error_code})"
        )
        self.principal = principal
        self.error_code = error_code
        # 276-04: the decoded KRB_ERROR, so its realm fields are not dropped.
        self.packet = packet


# 266-06 D-22: reason for a reply with bytes after the decoded message.
_TRAILING_BYTES_REASON = "KDC reply has trailing bytes after the message"


class KerberosUnrecognisedReply(Exception):
    """The KDC port answered with bytes that decode as neither KRB_ERROR nor
    AS-REP (garbage, a truncated reply, or a non-Kerberos service).

    Only a reply that positively decodes as an AS-REP may be read as "no
    pre-auth required" (230-REVIEW WR-01); anything else takes the existing
    probe-failure path.
    """


class KerberosPreauthNoEtypes(Exception):
    """The KDC answered KDC_ERR_PREAUTH_REQUIRED (25) but its e-data is absent,
    undecodable, or carries no PA-ETYPE-INFO2/PA-ETYPE-INFO entry.

    A code-25 reply proves pre-auth IS required, so this must never be read as
    "no pre-auth" (230-REVIEW CR-02).  Raised instead of returning ``[]``,
    because ``[]`` means "AS-REP, no pre-auth required" to the caller.
    """

    def __init__(self, principal: str = "", error_code: int = 25, packet=None):
        super().__init__(
            "KDC requires pre-auth (error 25) but advertised no parsable etype info"
        )
        self.principal = principal
        self.error_code = error_code
        # 276-04: the decoded KRB_ERROR, so its realm fields are not dropped.
        self.packet = packet


class KerberosRequestBuildError(Exception):
    """The AS-REQ for this target could not be encoded, so nothing was sent.

    230-REVIEW-R10 WR-02/WR-03: deliberately NOT an OSError.  An OSError reads
    as "no KDC answered" and triggers the UDP fallback and the LDAP probe; a
    request that cannot be built would fail the same way on UDP, and no network
    leg ran, so the target is reported as not probed.
    """


# KERBEROS etype severity map (D-08 through D-12)
# Maps etype int -> (name, severity)
# CRITICAL: DES-based etypes (RFC 6649 deprecated)
# HIGH:     RC4-HMAC (classical weak)
# SAFE:     AES etypes. AES-128 is NIST PQC category 1 and the Microsoft-
#           recommended AD default, so it is not a weak etype (Phase 256 A-01);
#           the CBOM classifier rating is a separate policy tracked on
#           261206-classifier-symmetric-hash-level-inconsistencies.
KERBEROS_ETYPE_MAP: dict = {
    1:  ("des-cbc-crc",                "CRITICAL"),   # D-08: DES deprecated
    2:  ("des-cbc-md4",                "CRITICAL"),   # D-08: DES deprecated
    3:  ("des-cbc-md5",                "CRITICAL"),   # D-08: DES deprecated
    17: ("aes128-cts-hmac-sha1-96",    "SAFE"),       # A-01: not weak (was D-11)
    18: ("aes256-cts-hmac-sha1-96",    "SAFE"),       # D-10: quantum-safe
    20: ("aes256-cts-hmac-sha384-192", "SAFE"),       # D-10: RFC 8009
    23: ("rc4-hmac",                   "HIGH"),       # D-09: RC4 weak
}

# Advertise all known etypes in AS-REQ to maximize KDC response completeness (D-03)
ALL_ETYPES = [17, 18, 20, 23, 1, 3]


def _derive_realm(host: str) -> Optional[str]:
    """Derive Kerberos realm from FQDN by uppercasing domain portion (per D-06).

    For IP addresses (IPv4 or IPv6), returns None (266-07 D-17): an IP literal
    is never a realm, so a KDC asked for ``krbtgt/10.0.0.1`` answered
    principal-unknown every time and hid its etypes.  The scan loop discovers
    the realm instead (``_discover_realm_for_ip``).
    For single-label hostnames, returns uppercased hostname.
    For FQDNs with >= 2 labels, returns the last two labels uppercased.

    Phase 77 D-06 — closes scanners-protocol/IN-06: the previous
    ``parts.isdigit()`` quad-form heuristic mis-classified IPv6 literals
    like ``"::1"`` and any host whose label happened to be all-numeric.
    Replaced with the stdlib ``ipaddress.ip_address`` strict parser
    (RESEARCH Pattern 4).
    """
    # 230-REVIEW-R10 WR-05 / R11 IN-05: a trailing dot marks an absolute name;
    # it is not part of the realm, and goes before the IP-literal check so
    # "10.0.0.1." is recognised as an IP literal too.
    stripped = host.strip().rstrip(".")
    try:
        ipaddress.ip_address(stripped)
        return None
    except ValueError:
        pass
    # 230-REVIEW-R9 WR-01: RFC 4120 §5.2.1 KerberosString should hold IA5
    # characters only, so an internationalised name's realm is its IDNA
    # A-label; the U-label could not be encoded into the AS-REQ.
    try:
        # The scan loop passes the wire name, already an A-label; direct
        # callers may pass a U-label.  IDNA's other full stops become "." here.
        stripped = stripped.encode("idna").decode("ascii").rstrip(".")
    except UnicodeError:
        # Keep the name.  scan_kerberos_targets never gets here: such a
        # target is rejected by _invalid_target_reason (R11 IN-03).
        pass
    parts = stripped.split(".")
    if len(parts) >= 2:
        return ".".join(parts[-2:]).upper()
    return stripped.upper()


# 266-07 D-17: realm named in the one AS-REQ sent to an IP-literal target to
# learn its real realm.  ".invalid" is reserved by RFC 6761, so no real realm
# can collide with it.  Never reported, stored, or used as a row's realm.
REALM_PROBE_PLACEHOLDER = "QUIRK-REALM-PROBE.INVALID"

# A realm label: ASCII letters, digits, "-" and "_" (AD NetBIOS-style names
# can carry "_").  Anything else (space, "/", "@", "\\") is not adopted.
_REALM_LABEL = re.compile(r"^[A-Za-z0-9_-]+$")

# Upper bound on an adopted realm, which comes from an untrusted peer.
_MAX_REALM_LEN = 255


def realm_is_valid(name) -> bool:
    """True when ``name`` may be used as a Kerberos realm (266-07 D-17).

    ASCII only, no empty label, not an IP literal.  One trailing dot (an
    absolute DNS name) is tolerated.  Never raises.
    """
    if not isinstance(name, str):
        return False
    stripped = name[:-1] if name.endswith(".") else name
    if not stripped or len(stripped) > _MAX_REALM_LEN or not stripped.isascii():
        return False
    try:
        ipaddress.ip_address(stripped)
        return False
    except ValueError:
        pass
    # fullmatch, not match: ``$`` also matches before a final newline (276 IN-01)
    return all(_REALM_LABEL.fullmatch(label) for label in stripped.split("."))


def _normalise_realm(name):
    """``name`` uppercased without a trailing dot when valid, else None."""
    if not realm_is_valid(name):
        return None
    return (name[:-1] if name.endswith(".") else name).upper()


def adopt_realm_from_krb_error(error_code, realm_field, crealm_field,
                               placeholder) -> Optional[str]:
    """The realm a KRB_ERROR names for an IP-literal target, or None (D-17).

    ``crealm`` is preferred, then ``realm``.  A field is adopted only when it is
    a valid realm (``realm_is_valid``) that differs from ``placeholder``
    case-insensitively; a reply that only echoes the placeholder adopts
    nothing.  Applies to KDC_ERR_WRONG_REALM (68) and to any other code that
    names a differing valid realm.  Returned uppercased.  Never raises: every
    input comes from an untrusted peer.
    """
    try:
        del error_code  # either qualifying case reduces to "names a differing realm"
        ph = str(placeholder).rstrip(".").upper()
        for field in (crealm_field, realm_field):
            adopted = _normalise_realm(field)
            if adopted is not None and adopted != ph:
                return adopted
    except Exception:  # noqa: BLE001 - untrusted input, never raises
        return None
    return None


def realm_from_naming_context(dn) -> Optional[str]:
    """Realm from an LDAP ``defaultNamingContext`` DN, or None (D-17 step 2).

    The ``DC=`` components, in order, joined with "." and uppercased:
    ``DC=quirk,DC=lab`` gives ``QUIRK.LAB`` (AD and Samba realms are the
    uppercased DNS domain).  Attribute names are case-insensitive; other RDNs
    (``OU=``, ``CN=``) are skipped.  The result must pass ``realm_is_valid``.
    Never raises.
    """
    if not isinstance(dn, str) or not dn:
        return None
    labels = []
    for rdn in dn.split(","):
        attr, sep, value = rdn.partition("=")
        if sep and attr.strip().lower() == "dc":
            labels.append(value.strip())
    if not labels:
        return None
    return _normalise_realm(".".join(labels))


# 230-REVIEW-R19/R20: address blocks a KDC target may not be in, by explicit
# network membership (see _invalid_target_reason).
_V4_THIS_NETWORK = ipaddress.ip_network("0.0.0.0/8")
_V6_LINK_LOCAL = ipaddress.ip_network("fe80::/10")
_V4_MULTICAST = ipaddress.ip_network("224.0.0.0/4")
_V6_MULTICAST = ipaddress.ip_network("ff00::/8")
_V4_BROADCAST = ipaddress.ip_address("255.255.255.255")


def _wire_name(target: str) -> str:
    """The exact name the resolver is asked for: what the scanner probes and
    reports.

    230-REVIEW-R15 CR-01: the trusted-targets gate resolves the configured
    string with ``getaddrinfo``, which IDNA-encodes it with the stdlib codec.
    Rounds R12-R14 rewrote the name with look-alike folding (dots, NFKC) that
    only approximated that codec, so some names were probed as a different
    host than the gate checked.  The scanner now probes the codec's own
    output: an IP literal as written (parsed from the raw string, as the gate
    parses it, R15 CR-02; ASCII and without a zone id, so the resolver parses
    it as a number, R16-R18), otherwise the A-label of the stripped string.  A
    trailing dot is kept: the name stays absolute, as the gate resolved it
    (R15 WR-01).  Raises UnicodeError for a name IDNA cannot encode.
    """
    raw = target.strip()
    try:
        ipaddress.ip_address(raw)
        return raw
    except ValueError:
        pass
    return raw.encode("idna").decode("ascii")


# 266-06 D-20: one label of a name the resolver would read as a short-form
# IPv4 address (decimal, octal-looking, or 0x hex).  Matched with fullmatch
# semantics via the anchors; case-insensitive for "0X7F".
_SHORT_FORM_IPV4_LABEL = re.compile(r"^(0x[0-9a-f]*|[0-9]+)$", re.IGNORECASE)


def _is_full_dotted_ipv4(name: str) -> bool:
    """True when ``name`` is a strict four-octet dotted IPv4 address."""
    try:
        ipaddress.IPv4Address(name)
    except ValueError:
        return False
    return True


def _invalid_target_reason(target):
    """Why ``target`` is not a usable KDC host name, or None if it is.

    230-REVIEW-R9 WR-02/WR-03/IN-03: a non-str target used to abort the whole
    Kerberos loop; a NUL truncates the name inside ``getaddrinfo``, so a
    different host would be probed under this target's name; and "" resolves
    to the local host.  None of these is probed.
    """
    if not isinstance(target, str):
        return f"KDC target is not a host name string ({type(target).__name__})"
    raw = target.strip()
    if not raw.rstrip("."):
        return "KDC target is empty"
    if "\x00" in raw:
        return "KDC target contains a NUL character"
    # 230-REVIEW-R11 CR-01/IN-04: a lone surrogate (YAML can load one) breaks
    # the AS-REQ build and the SQLite insert; control characters are never
    # part of a host name.
    if any(unicodedata.category(c) in ("Cc", "Cs") for c in raw):
        return "KDC target contains a control or surrogate character"
    if any(c.isspace() for c in raw):
        return "KDC target contains whitespace"
    # 230-REVIEW-R15 CR-02: the trusted-targets gate reads kerberos_targets with
    # parse_target (host:port, [v6] and URL forms).  A target it parses into
    # another host is refused, so the gate and the scanner always start from
    # the same string.
    try:
        gate_host = parse_target(raw, CONNECTOR_FIELD_TARGET_SHAPE["kerberos_targets"]).host
    except AmbiguousTargetError:
        return ("KDC target must be a bare host name or IP address; the trusted-targets "
                "gate does not read it as one host (the port is always 88)")
    if gate_host != raw:
        return (f"KDC target must be a bare host name or IP address; the trusted-targets "
                f"gate reads it as {gate_host!r} (the port is always 88)")
    try:
        ipaddress.ip_address(raw)
        is_ip = True
    except ValueError:
        is_ip = False
    if is_ip:
        # 230-REVIEW-R16..R18: an IPv6 zone id is refused outright.  Each
        # narrower rule broke on a platform difference: ipaddress accepts any
        # zone, getaddrinfo IDNA-encodes a non-ASCII one into a name lookup
        # (R16), glibc accepts only an existing interface name or a number
        # while macOS maps an unknown zone to scope 0 (R17) and truncates a
        # numeric zone to 16 bits (R18, "%65537" probed lo0).  A KDC is
        # reached by host name or a global address; with no zone the
        # resolver parses the literal as a number on every platform.
        if "%" in raw:
            return ("KDC target is an IPv6 address with a zone id; use the KDC's "
                    "host name or a global address")
        if not raw.isascii():
            # Defence in depth: ipaddress accepts only ASCII outside a zone id,
            # and every zone id is refused above (R19 IN-01).
            return "KDC target is an IP address with non-ASCII characters"
        addr = ipaddress.ip_address(raw)
        # 230-REVIEW-R20 WR-02: one rule set for the effective address.  An
        # IPv4-mapped address is unwrapped here, so the rules below never see a
        # mapped address and the result does not depend on whether this
        # CPython's ipaddress delegates is_* properties for mapped addresses.
        eff = (addr.ipv4_mapped or addr) if addr.version == 6 else addr
        # R20 CR-01: connect() rewrites an unspecified destination to this
        # host's loopback, so "0.0.0.0" or "::" would probe the scanning host
        # under a name the gate checked as something else.
        if eff.is_unspecified:
            return ("KDC target is the unspecified address (0.0.0.0 or ::); the "
                    "kernel would probe this host instead")
        # R21 WR-01: the rest of 0.0.0.0/8 ("this network") is never a valid
        # destination; macOS sends it out unchanged and Linux refuses it.
        if eff in _V4_THIS_NETWORK:
            return ("KDC target is in 0.0.0.0/8 (\"this network\"), which is never "
                    "a valid destination")
        # R19 CR-01/WR-02: macOS reads the second 16-bit group of an fe80::/10
        # address as an embedded zone id ("fe80:1::1" is probed as fe80::1 on
        # lo0), and a zone-free link-local address is unreachable everywhere.
        if eff in _V6_LINK_LOCAL:
            return ("KDC target is a link-local IPv6 address; use the KDC's "
                    "host name or a global address")
        # A KDC is a unicast host (R19; R20 IN-01 adds limited broadcast).
        if eff in _V4_MULTICAST or eff in _V6_MULTICAST or eff == _V4_BROADCAST:
            return "KDC target is a multicast or broadcast address; a KDC is a unicast host"
        return None
    # 230-REVIEW-R11 IN-03: a name IDNA cannot encode can neither resolve nor
    # yield an ASCII realm, so it is rejected here, before any probe.
    try:
        wire = _wire_name(raw)
    except UnicodeError as exc:
        return f"KDC target is not a valid host name ({exc})"
    # Checked on the wire name, after IDNA's own folding (R13 WR-01, R15
    # CR-01): the port is always 88, so ":" "[" "]" "/" "%" name no host.
    if any(c in wire for c in ":[]/%") or any(c.isspace() or ord(c) < 0x21 for c in wire):
        return "KDC target must be a bare host name or IP address (the port is always 88)"
    # R16 WR-01: one trailing dot (an absolute name) is allowed, not more.
    name = wire[:-1] if wire.endswith(".") else wire
    # 266-06 D-20 (RESEARCH M6, Pitfall 11): ipaddress refused it, but the
    # resolver's inet_aton still reads an all-numeric name as an IPv4 address
    # ("0" -> 0.0.0.0, "127.1" -> 127.0.0.1, "0x7f000001" -> 127.0.0.1, and
    # "010.0.0.1" octal on glibc, decimal on macOS).  Refused before any probe.
    # A full dotted address written as an absolute name ("10.0.0.1.") is not
    # short-form and stays accepted (R18/R19 pin it).
    labels = name.split(".")
    if (all(_SHORT_FORM_IPV4_LABEL.match(label) for label in labels)
            and not _is_full_dotted_ipv4(name)):
        return ("KDC target looks like a short-form IPv4 address; write the full "
                "dotted address or the host name")
    if any(not label for label in labels):
        return "KDC target has an empty label"
    return None


# 266-07: the "no canonicalize option" DEBUG line is logged once per process.
_CANONICALIZE_MISSING_LOGGED = False


def _build_request(principal: str, realm: str, canonicalize: bool = False):
    """``(client_name, encoded AS-REQ)`` for one probe (230-REVIEW-R9 WR-01).

    ``canonicalize`` sets the canonicalize KDC option; only the 266-07
    placeholder-realm probe asks for it.

    230-REVIEW-R11 CR-01: every build step is covered, not only the encode.
    ``Principal()`` raises KerberosException for a principal impacket rejects
    (config accepts any non-blank string), and the realm can fail inside
    ``_build_as_req``.  Only those library failures are caught (R10 WR-03); a
    programming error still surfaces.  The message names the exception class
    only: pyasn1's text is a dump of the whole request, about 32 KB (R10 WR-02).
    """
    try:
        client_name = Principal(
            principal, type=constants.PrincipalNameType.NT_PRINCIPAL.value)
        server_name = Principal(
            f"krbtgt/{realm}", type=constants.PrincipalNameType.NT_SRV_INST.value
        )
        return client_name, encoder.encode(
            _build_as_req(client_name, server_name, realm,
                          canonicalize=canonicalize))
    except (PyAsn1Error, UnicodeError, KerberosException) as exc:
        raise KerberosRequestBuildError(
            f"cannot build AS-REQ for principal {principal[:80]!r} in realm "
            f"{realm[:80]!r}: {type(exc).__name__}"
        ) from exc


def _resolve_udp(host: str, port: int):
    """``(family, sockaddr)`` for the UDP probe; an A record is preferred over
    an AAAA record, as the AF_INET-only probe did (230-08 D-30).

    Raises OSError for a name that does not resolve or cannot be IDNA-encoded
    (230-REVIEW-R8 WR-03).  Split out so it is testable without impacket
    (230-REVIEW-R9 IN-01).
    """
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_DGRAM)
    except UnicodeError as exc:
        raise OSError(f"KDC host name cannot be encoded: {exc}") from exc
    if not infos:
        raise OSError(f"no UDP address for {host!r}")
    # Stable sort: IPv4 records first.
    infos = sorted(infos, key=lambda i: i[0] != socket.AF_INET)
    return infos[0][0], infos[0][4]


def _build_as_req(client_name, server_name, realm: str, canonicalize: bool = False):
    """Build an unauthenticated AS-REQ advertising all known etypes.

    Returns an AS_REQ ASN.1 object ready for encoding and transmission.
    Per D-01, D-03: advertises ALL_ETYPES so the KDC returns its full support list.

    266-07 D-17: ``canonicalize`` adds the canonicalize KDC option (asks the
    KDC to name its own realm), only when impacket exposes it; otherwise it is
    left out with one DEBUG log and the request is still built.
    """
    global _CANONICALIZE_MISSING_LOGGED
    can_canon = canonicalize and hasattr(constants.KDCOptions, "canonicalize")
    if canonicalize and not can_canon and not _CANONICALIZE_MISSING_LOGGED:
        _CANONICALIZE_MISSING_LOGGED = True
        logger.debug("impacket exposes no canonicalize KDC option; the realm "
                     "probe is sent without it")
    as_req = AS_REQ()
    as_req['pvno'] = 5
    as_req['msg-type'] = int(constants.ApplicationTagNumbers.AS_REQ.value)

    req_body = as_req['req-body']
    # Phase 150 D-05: impacket 0.13.0 changed constants.KDCOptions from a
    # bit-flag helper class to a plain enum.Enum, so calling it as a
    # constructor (constants.KDCOptions(constants.KDCOptions.forwardable))
    # now raises pyasn1 KeyError('Bad BitString initializer type'). Detect
    # the new shape via constants.encodeFlags (impacket's own idiom for
    # turning KDCOption enum members into the bit-list a pyasn1 BitString
    # expects) and fall back to the legacy bit-flag constructor call when
    # encodeFlags is absent (impacket <0.13.0).
    if hasattr(constants, "encodeFlags"):
        flags = [constants.KDCOptions.forwardable.value]
        if can_canon:
            flags.append(constants.KDCOptions.canonicalize.value)
        req_body['kdc-options'] = constants.encodeFlags(flags)
    else:
        req_body['kdc-options'] = constants.KDCOptions(  # impacket <0.13.0 fallback
            constants.KDCOptions.forwardable
        )
    seq_set(req_body, 'sname', server_name.components_to_asn1)
    seq_set(req_body, 'cname', client_name.components_to_asn1)
    req_body['realm'] = realm
    req_body['till'] = KerberosTime.to_asn1(
        datetime(2037, 12, 31, 0, 0, tzinfo=timezone.utc)
    )
    # Cryptographic RNG per audit WR-09 (Phase 71) and CONTEXT D-09: full
    # 32-bit unsigned nonce per RFC 4120 §5.4.1. pyasn1 handles DER signed-int
    # encoding (leading-zero byte expansion when the high bit is set) on its
    # own — the caller does not need to mask.
    req_body['nonce'] = secrets.randbits(32)
    seq_set_iter(req_body, 'etype', ALL_ETYPES)
    return as_req


def _parse_preauth_etypes(error_pkt) -> list:
    """Parse etypes from the PA-ETYPE-INFO2 / PA-ETYPE-INFO e-data of a KRB_ERROR.

    One parser shared by the returned-reply and raised-error shapes of
    KDC_ERR_PREAUTH_REQUIRED, and the UDP probe (Phase 230 D-05/D-06).
    Per Pitfall 3: handles both PA_ETYPE_INFO2 (type 19) and PA_ETYPE_INFO (type 11).

    Never returns ``[]``: absent/undecodable e-data, or e-data with no
    ETYPE-INFO(2) entry, raises KerberosPreauthNoEtypes (230-REVIEW CR-02).
    """
    try:
        method_data_raw = bytes(error_pkt['e-data'])
        # 266-06 D-22: the same remainder rule inside the e-data.  Raised in
        # this try on purpose: any undecodable e-data is the no-etype-info
        # case (KerberosPreauthNoEtypes), never an etype list.
        method_data, rest = decoder.decode(method_data_raw, asn1Spec=MethodData())
        if rest:
            raise ValueError("METHOD-DATA has trailing bytes")
        etypes = []
        for method in method_data:
            ptype = int(method['padata-type'])
            if ptype == int(constants.PreAuthenticationDataTypes.PA_ETYPE_INFO2.value):
                info2, rest = decoder.decode(
                    bytes(method['padata-value']),
                    asn1Spec=ETYPE_INFO2()
                )
                if rest:
                    raise ValueError("ETYPE-INFO2 has trailing bytes")
                for entry in info2:
                    etypes.append(int(entry['etype']))
            elif ptype == int(constants.PreAuthenticationDataTypes.PA_ETYPE_INFO.value):
                info1, rest = decoder.decode(
                    bytes(method['padata-value']),
                    asn1Spec=ETYPE_INFO()
                )
                if rest:
                    raise ValueError("ETYPE-INFO has trailing bytes")
                for entry in info1:
                    etypes.append(int(entry['etype']))
    except Exception as exc:  # noqa: BLE001 - untrusted bytes (230-REVIEW-R3 WR-01)
        raise KerberosPreauthNoEtypes(packet=error_pkt) from exc
    if not etypes:
        raise KerberosPreauthNoEtypes(packet=error_pkt)
    return etypes


def _recv_exact(sock, n: int, deadline: float, received_before: int) -> bytes:
    """Read exactly ``n`` bytes before ``deadline`` or raise KerberosTransportError.

    An empty ``recv`` (peer closed) is an error, never a retry; that retry is
    the impacket ``sendReceive`` busy-loop this replaces (230-REVIEW-R2 CR-01).
    """
    buf = b""
    while len(buf) < n:
        remaining = deadline - time.monotonic()
        answered = (received_before + len(buf)) > 0
        if remaining <= 0:
            raise KerberosTransportError("KDC reply timed out", answered, "timeout")
        sock.settimeout(remaining)
        try:
            chunk = sock.recv(n - len(buf))
        except socket.timeout as exc:
            raise KerberosTransportError(
                "KDC reply timed out", answered, "timeout"
            ) from exc
        except OSError as exc:
            kind = ("reset" if isinstance(exc, (ConnectionResetError,
                                                ConnectionAbortedError))
                    else "error")
            # 230-REVIEW-R4 IN-05: "mid-reply" only if a reply byte arrived.
            where = "mid-reply" if answered else "before any reply byte"
            raise KerberosTransportError(
                f"KDC connection failed {where}: {exc}", answered, kind
            ) from exc
        if not chunk:
            raise KerberosTransportError(
                f"KDC closed the connection after {received_before + len(buf)} "
                f"of {received_before + n} reply bytes", answered, "eof",
            )
        buf += chunk
    return buf


def _connect_within(host: str, port: int, timeout: float, target_deadline: float):
    """Connect to ``host``:``port``, trying its resolved addresses in order as
    ``socket.create_connection`` does, but with every attempt capped by the
    target deadline (276-04 D-25).

    Each attempt gets min(``timeout``, time left before ``target_deadline``).
    A family whose socket cannot be created falls through to the next address,
    the last error is raised when every address failed, and a name IDNA cannot
    encode is an ``OSError`` (230-REVIEW-R8 WR-03).  When no time is left a
    ``socket.timeout`` is raised.  The name lookup itself cannot be interrupted
    and is outside the deadline.
    """
    try:
        infos = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
    except UnicodeError as exc:
        raise OSError(f"KDC host name cannot be encoded: {exc}") from exc
    last_error = None
    for family, socktype, proto, _canon, sockaddr in infos:
        remaining = target_deadline - time.monotonic()
        if remaining <= 0:
            raise socket.timeout(
                "no time left before the Kerberos target deadline to connect")
        sock = None
        try:
            sock = socket.socket(family, socktype, proto)
            sock.settimeout(min(timeout, remaining))
            sock.connect(sockaddr)
            return sock
        except OSError as exc:
            last_error = exc
            if sock is not None:
                sock.close()
    if last_error is not None:
        raise last_error
    raise OSError(f"getaddrinfo returned no address for {host!r}")


def _kdc_tcp_exchange(host: str, port: int, message: bytes, timeout: float,
                      deadline=None, peer=None, target_deadline=None) -> bytes:
    """Send one length-prefixed Kerberos message over TCP; return the reply body.

    RFC 4120 §7.2.2 framing: a 4-byte big-endian length, then the message.
    ``timeout`` bounds the connect, and separately bounds the whole send plus
    reply (a deadline, so a peer dripping one byte at a time cannot stretch
    it).  Connect failures propagate as ``OSError``; failures after connect
    raise KerberosTransportError, which says whether the peer sent anything
    and carries the reply deadline and the connected peer address.

    The one retry (230-REVIEW-R4 WR-01, R5 WR-01/WR-02) passes ``deadline``
    (a ``time.monotonic()`` value) and ``peer`` (the address the failed
    attempt was connected to).  It connects to that single address only, so
    its connect timeout applies once, and its connect, send and reply must
    all finish before ``deadline``: the retry cannot extend the first
    attempt's budget.  ``host`` and ``port`` are then unused.

    276-04 D-25: ``target_deadline`` is an absolute ``time.monotonic()`` value
    that nothing in the exchange may pass.  It is separate from ``deadline``
    and ``peer``, which keep meaning "the retry".  Given it, the host is
    resolved once and each address's connect gets min(timeout, time left); the
    reply deadline becomes the earlier of now + ``timeout`` and
    ``target_deadline`` (and that is the ``deadline`` a transport error
    carries, so the retry is bounded by it too).  Without it the function
    behaves as before.
    """
    if deadline is None:
        if target_deadline is None:
            try:
                sock = socket.create_connection((host, port), timeout=timeout)
            except UnicodeError as exc:
                # 230-REVIEW-R8 WR-03: a name IDNA cannot encode never resolved;
                # that is a connect failure, not a reply that failed to decode.
                raise OSError(f"KDC host name cannot be encoded: {exc}") from exc
        else:
            sock = _connect_within(host, port, timeout, target_deadline)
        deadline = time.monotonic() + timeout
        if target_deadline is not None:
            deadline = min(deadline, target_deadline)
    else:
        if peer is None:
            raise OSError("no recorded KDC peer address to retry")
        if target_deadline is not None:
            deadline = min(deadline, target_deadline)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise socket.timeout("no time left before the Kerberos deadline to connect")
        # 230-REVIEW-R6 WR-01: connect to the FULL recorded sockaddr in its own
        # family. An IPv6 getpeername() is a 4-tuple whose host string has no
        # "%scope", so re-resolving peer[:2] would drop scope_id and could
        # never reach a link-local KDC.
        family = socket.AF_INET6 if len(peer) == 4 else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            sock.settimeout(remaining)
            sock.connect(tuple(peer))
        except BaseException:
            sock.close()
            raise
    with sock:
        if peer is None:
            try:
                peer = sock.getpeername()
            except OSError:
                peer = None  # already reset; the retry is then skipped
        try:
            # 230-REVIEW-R5 IN-01: the send gets only what is left before the
            # deadline, not the timeout that was set before the connect.
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise KerberosTransportError(
                    "no time left before the Kerberos deadline to send", False,
                    "timeout",
                )
            sock.settimeout(remaining)
            try:
                sock.sendall(struct.pack("!I", len(message)) + message)
            except OSError as exc:
                raise KerberosTransportError(
                    f"KDC send failed: {exc}", False, "send"
                ) from exc
            (length,) = struct.unpack("!I", _recv_exact(sock, 4, deadline, 0))
            if length == 0 or length > MAX_KDC_TCP_REPLY:
                raise KerberosTransportError(
                    f"implausible KDC reply length {length} "
                    f"(limit {MAX_KDC_TCP_REPLY}); not a Kerberos TCP reply", True,
                    "framing",
                )
            return _recv_exact(sock, length, deadline, 4)
        except KerberosTransportError as exc:
            exc.deadline = deadline
            exc.peer = peer
            raise


def _fmt_peer(peer) -> str:
    """Render a recorded sockaddr for logs, keeping an IPv6 scope id
    (230-REVIEW-R7 IN-02): ``fe80::1%3`` rather than a bare ``fe80::1``."""
    if len(peer) == 4 and peer[3]:
        return f"{peer[0]}%{peer[3]}"
    return str(peer[0])


def _probe_kdc(host: str, realm: str, timeout: int, port=None,
               principal: str = DEFAULT_PROBE_PRINCIPAL, deadline=None,
               peer=None, target_deadline=None) -> list:
    """Probe a KDC over TCP and parse etypes from PA-ETYPE-INFO2 in KDC_ERR_PREAUTH_REQUIRED.

    Returns list of etype integers advertised by the KDC.
    Returns [] only if the reply decodes as an AS-REP whose crealm and cname
    match the probe (no preauth required); any other reply that is not a
    KRB_ERROR raises KerberosUnrecognisedReply.
    Raises KerberosPrincipalUnknown for KDC_ERR_C_PRINCIPAL_UNKNOWN (6),
    KerberosPreauthNoEtypes for a code-25 reply with no usable etype info,
    KerberosError for any other error code, KerberosTransportError for a failed
    or malformed exchange after connect, and OSError for a failed connect.

    The TCP exchange is QUIRK's own (230-REVIEW-R2 CR-01), with a timeout and an
    EOF check; impacket's ``sendReceive`` set neither.  Every reply, including
    KRB_ERROR 25, comes back as bytes and is decoded here (Phase 230 D-05).
    D-06's raise shape existed only because older impacket's ``sendReceive``
    raised KerberosError for code 25; with sendReceive gone, no impacket call
    on this path raises it, so that branch is retired.

    ``deadline`` and ``peer`` are passed to ``_kdc_tcp_exchange`` (the retry,
    230-REVIEW-R4 WR-01 and R5 WR-01/WR-02); so is ``target_deadline`` (276-04
    D-25), the absolute monotonic time nothing in the exchange may pass.
    """
    if port is None:
        port = KDC_PORT
    client_name, message = _build_request(principal, realm)

    r = _kdc_tcp_exchange(host, port, message, timeout, deadline=deadline,
                          peer=peer, target_deadline=target_deadline)
    return _classify_kdc_reply(r, realm, client_name, principal)


def _classify_kdc_reply(reply: bytes, realm: str, client_name, principal: str) -> list:
    """Classify one KDC reply; the single rule set for the TCP and UDP legs.

    230-08 D-29: ``_probe_kdc`` (TCP) and ``_probe_kdc_udp`` both hand the
    reply bytes here, so no transport can read a reply differently.

    Returns the etype list of a KDC_ERR_PREAUTH_REQUIRED (25) reply.  Returns
    ``[]`` ONLY when the reply decodes as an AS-REP whose crealm and cname
    match the probe (no pre-auth required): ``[]`` is the one value the caller
    turns into ``kerberos-no-preauth``.  Raises KerberosUnrecognisedReply for
    anything else that is not a KRB_ERROR (garbage, an empty datagram, a
    mismatched AS-REP), KerberosPreauthNoEtypes for a code-25 reply with no
    usable etype info, KerberosPrincipalUnknown for code 6, and KerberosError
    for any other KRB_ERROR code.
    """
    preauth_required = constants.ErrorCodes.KDC_ERR_PREAUTH_REQUIRED.value
    principal_unknown = constants.ErrorCodes.KDC_ERR_C_PRINCIPAL_UNKNOWN.value
    r = reply

    # 230-REVIEW-R3 WR-01: ``r`` is untrusted bytes.  ANY exception while
    # decoding it (pyasn1 raises IndexError, not only PyAsn1Error, on some
    # malformed indefinite-length input) means "not a KRB_ERROR"; the exception
    # types are deliberately not enumerated.
    #
    # 266-06 D-22 (RESEARCH M9): pyasn1 returns any bytes after the message as
    # a silent remainder.  The remainder is kept, and a non-empty one is
    # rejected AFTER the decode ``try`` (Pitfall 10: raised inside it, the bare
    # ``except`` would swallow it and fall through to the AS-REP branch).
    try:
        err, rest = decoder.decode(r, asn1Spec=KRB_ERROR())
        code = int(err['error-code'])
    except Exception:  # noqa: BLE001 - untrusted bytes
        # Not a KRB_ERROR.  Conclude "no pre-auth required" only if the reply
        # positively decodes as an AS-REP (230-REVIEW WR-01); garbage, a
        # truncated reply or a non-Kerberos service raises instead.
        try:
            rep, rep_rest = decoder.decode(r, asn1Spec=AS_REP())
            rep_realm = str(rep['crealm'])
            rep_cname = [str(c) for c in rep['cname']['name-string']]
        except Exception as exc:  # noqa: BLE001 - untrusted bytes
            raise KerberosUnrecognisedReply(
                "KDC reply decodes as neither KRB_ERROR nor AS-REP"
            ) from exc
        if rep_rest:
            raise KerberosUnrecognisedReply(_TRAILING_BYTES_REASON)
        # 230-REVIEW-R2 IN-04: only an AS-REP that answers THIS probe proves
        # "no pre-auth required".  Case-insensitive on both: realms are
        # conventionally upper-case, and AD matches principal names without
        # regard to case.
        expected_cname = [str(c) for c in client_name.components]
        if (rep_realm.upper() != realm.upper()
                or [c.lower() for c in rep_cname] != [c.lower() for c in expected_cname]):
            raise KerberosUnrecognisedReply(
                "AS-REP does not answer the probe (realm or principal mismatch)"
            )
        return []
    if rest:
        raise KerberosUnrecognisedReply(_TRAILING_BYTES_REASON)
    if code == preauth_required:
        return _parse_preauth_etypes(err)
    if code == principal_unknown:
        raise KerberosPrincipalUnknown(principal, code, packet=err)
    raise KerberosError(packet=err)


def _is_retryable_tcp_drop(exc) -> bool:
    """True for a TCP probe the peer dropped before sending any reply byte.

    230-REVIEW-R3 IN-01 retry rule: retry the TCP probe exactly once, and only
    for KerberosTransportError(answered=False) whose kind is ``"eof"`` (closed
    with zero bytes) or ``"reset"`` (reset with zero bytes); the live Samba lab
    drops about half of TCP connections this way.  Connect refused, connect
    timeout, a silent peer's reply timeout, a send failure and any other
    socket error are NOT retried.

    A drop is NOT always fast: a peer can stay silent for most of the deadline
    and then close (230-REVIEW-R4 WR-01).  So the retry is given only the time
    left before the first attempt's reply deadline (its connect, send and
    reply must all finish by then), and is skipped when less than
    ``MIN_TCP_RETRY_S`` remains.  It connects only to the address the first
    attempt reached (230-REVIEW-R5 WR-01/WR-02), and is skipped when that
    address is unknown.  Retrying therefore never makes the TCP leg longer
    than one attempt's connect-plus-reply budget.  This predicate only
    classifies the failure; the caller checks the time left and the peer.
    """
    return (isinstance(exc, KerberosTransportError) and not exc.answered
            and exc.kind in ("eof", "reset"))


def _kdc_udp_exchange(host: str, port: int, message: bytes, timeout: float) -> bytes:
    """Send one raw datagram to the KDC and return the one reply (276-04).

    The socket part of the UDP leg, shared by ``_probe_kdc_udp`` and the
    IP-target placeholder probe so no transport reads a reply differently.
    ``message`` is the bare AS-REQ (no length prefix; only TCP frames).  The
    address family and sockaddr come from ``getaddrinfo`` (230-08 D-30), an A
    record preferred over AAAA; the socket is ``connect()``ed to it, so the
    kernel discards a reply from any other source and an ICMP
    port-unreachable surfaces as ConnectionRefusedError.  Bounded by
    ``settimeout(timeout)``: one send and one recv.  Every failure (timeout,
    refusal, send error, a name that does not resolve or cannot be
    IDNA-encoded) raises OSError; the reply bytes are returned undecoded.
    """
    family, sockaddr = _resolve_udp(host, port)
    sock = socket.socket(family, socket.SOCK_DGRAM)
    try:
        sock.settimeout(timeout)
        sock.connect(sockaddr)
        sock.send(message)
        return sock.recv(65535)
    finally:
        sock.close()


def _probe_kdc_udp(host: str, realm: str, timeout: int,
                   principal: str = DEFAULT_PROBE_PRINCIPAL, port=None) -> list:
    """UDP fallback for KDC probing; follows the same rule as the TCP probe.

    Sends the raw AS-REQ (no length prefix, per Pitfall 1: only TCP frames) to
    the KDC port and hands the one reply to ``_classify_kdc_reply``, the same
    classifier ``_probe_kdc`` uses (230-08 D-29).  Returns the etype list of a
    code-25 reply, or ``[]`` only for an AS-REP that answers the probe.

    Every other outcome raises, because a swallowed UDP failure used to come
    back as ``[]``, which the caller reads as "no pre-auth": a timeout, a
    refusal, a send failure or a name that does not resolve (or cannot be
    IDNA-encoded) raises OSError;
    an empty datagram, garbage or a mismatched AS-REP raises
    KerberosUnrecognisedReply; code 6 raises KerberosPrincipalUnknown; code 25
    without etypes raises KerberosPreauthNoEtypes; any other KRB_ERROR code
    raises KerberosError.

    The address family and sockaddr come from ``getaddrinfo`` (230-08 D-30), so
    an IPv6 KDC is reachable; an A record is preferred over an AAAA record, as
    the AF_INET-only probe did.  The socket is ``connect()``ed to that sockaddr,
    so the kernel discards a reply from any other source and an ICMP
    port-unreachable surfaces as ConnectionRefusedError.  Bounded by
    ``settimeout(timeout)``: one send and one recv.
    """
    if port is None:
        port = KDC_PORT
    client_name, message = _build_request(principal, realm)

    try:
        data = _kdc_udp_exchange(host, port, message, timeout)
    except OSError as e:
        # socket.timeout, ConnectionRefusedError (ICMP unreachable), send
        # errors, a name that does not resolve.
        logger.warning("KDC UDP probe transport failed for %r: %s", host, e)
        raise

    try:
        return _classify_kdc_reply(data, realm, client_name, principal)
    except KerberosUnrecognisedReply as e:
        logger.warning("KDC UDP probe decode failed for %r: %s", host, e)
        raise
    except KerberosPrincipalUnknown:
        logger.warning(
            "KDC UDP probe: principal %r unknown to the KDC at %r "
            "(KDC_ERR_C_PRINCIPAL_UNKNOWN 6)", principal, host)
        raise


def _enc_types_int(value):
    """``msDS-SupportedEncryptionTypes`` as an int, or None.

    230-REVIEW-R12 CR-02: the value is peer-supplied.  ldap3 hands back raw
    bytes for an undecodable value, and the result reaches ``json.dumps``, so
    anything that is not an integer (or a decimal string) becomes None.
    """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return None
    return None


def _ldap_scalar(value):
    """One attribute value, whether ldap3 formatted it or not (266-06 D-19).

    With ``get_info`` set to ``ldap3.NONE`` ldap3 has no schema, so it returns every
    attribute as a list of raw values; a schema-formatted single value is a
    scalar.  A one-element list is unwrapped; anything else is returned as is.
    """
    if isinstance(value, (list, tuple)):
        return value[0] if len(value) == 1 else None
    return value


def _read_naming_context(conn) -> str:
    """The rootDSE ``defaultNamingContext`` as a str, or "" when absent.

    The rootDSE is the empty DN read with BASE scope (RFC 4512 5.1).  ldap3's
    default scope is SUBTREE, which Samba AD answers with operationsError and
    no entry, so a real DC looked like one that exposes no naming context
    (UAT-266-11, ledger 261222-kerberos-rootdse-read-subtree-scope).
    """
    import ldap3
    conn.search('', '(objectClass=*)', search_scope=ldap3.BASE,
                attributes=['defaultNamingContext'])
    if conn.entries:
        entry = conn.entries[0]
        if hasattr(entry, 'defaultNamingContext'):
            value = _ldap_scalar(entry.defaultNamingContext.value)
            if isinstance(value, bytes):
                value = value.decode("utf-8", "replace")
            if isinstance(value, str):
                # Peer-supplied text, bounded (230-REVIEW-R12 IN-03).
                return value[:512]
    return ""


def _ldap_anon_body(host: str, timeout: int, logger, port: int, box: dict) -> None:
    """The anonymous LDAP probe itself; runs in ``_probe_ldap_anon``'s worker.

    Stores the live connection in ``box["conn"]`` as soon as it exists, so the
    caller can close its socket at the deadline, and the result in
    ``box["result"]``.  Never raises.
    """
    conn = None
    try:
        import ldap3
        # 230-REVIEW-R15 CR-03: follow no referral.  ldap3 defaults to
        # following one to any host, which the trusted-targets gate never
        # checked.  266-06 D-19: get_info=NONE drops ldap3's schema/DSA-info
        # round trips; the rootDSE read below is an explicit search.
        server = ldap3.Server(host, port=port, connect_timeout=timeout,
                              allowed_referral_hosts=[], get_info=ldap3.NONE)
        conn = ldap3.Connection(
            server, authentication=ldap3.ANONYMOUS,
            # 276-04: ldap3 packs this as whole seconds, and the leg may get a
            # fraction (what is left of the target deadline). Rounded up; the
            # caller's join on the exact deadline still bounds the leg.
            receive_timeout=math.ceil(timeout),
            auto_referrals=False,
        )
        box["conn"] = conn
        if not conn.bind():
            result = {
                "ldap_status": "anonymous-bind-rejected",
                # 230-REVIEW-R12 IN-03: peer-supplied text, bounded.
                "ldap_error": str(conn.last_error)[:200],
                "default_naming_context": "",
            }
            # 266-06 D-19 (RESEARCH A4): a server that refuses the anonymous
            # bind may still answer a rootDSE read; tried inside the same
            # deadline, and a failure keeps the honest "".
            try:
                result["default_naming_context"] = _read_naming_context(conn)
            except Exception:  # noqa: BLE001 - untrusted peer, best effort
                pass
            box["result"] = result
            return

        base_dn = _read_naming_context(conn)
        enc_types_val = None
        if base_dn:
            # The domain NC head itself, so BASE scope (261222 rootDSE fix):
            # a SUBTREE walk of the whole directory is unbounded work for
            # one attribute of one entry.
            conn.search(
                base_dn,
                '(objectClass=domain)',
                search_scope=ldap3.BASE,
                attributes=['msDS-SupportedEncryptionTypes'],
            )
            if conn.entries and 'msDS-SupportedEncryptionTypes' in conn.entries[0]:
                enc_types_val = _enc_types_int(_ldap_scalar(
                    conn.entries[0]['msDS-SupportedEncryptionTypes'].value))
        box["result"] = {
            "ldap_status": "ok",
            "msDS-SupportedEncryptionTypes": enc_types_val,
            "default_naming_context": base_dn,
        }
    except ImportError:
        if logger and not box.get("expired"):
            logger.warning("ldap3 not available; skipping LDAP probe for %s", host)
        box["result"] = {"ldap_status": "skipped", "ldap_error": "ldap3 not installed",
                         "default_naming_context": ""}
    except Exception as exc:  # noqa: BLE001 - untrusted peer, never raises
        if logger and not box.get("expired"):
            logger.warning(
                "Kerberos LDAP probe failed for %s: %s (skipped)", host,
                safe_str(exc)[:200],
            )
        box["result"] = {"ldap_status": "skipped", "ldap_error": safe_str(exc)[:200],
                         "default_naming_context": ""}
    finally:
        if conn is not None:
            try:
                conn.unbind()
            except Exception:  # noqa: BLE001 - best-effort close
                pass


def _close_ldap_from_caller(conn) -> None:
    """Best-effort close of a timed-out LDAP connection (266-06 D-19).

    Shutting the socket down unblocks the worker's ``recv``; each step is
    separate and none raises.  The worker thread is a daemon and ends on its
    own once its socket errors (Pitfall 9): wall time, not thread exit, is
    the guarantee.
    """
    if conn is None:
        return
    try:
        sock = getattr(conn, "socket", None)
        if sock is not None:
            sock.shutdown(socket.SHUT_RDWR)
    except Exception:  # noqa: BLE001 - best effort
        pass
    try:
        strategy = getattr(conn, "strategy", None)
        if strategy is not None:
            strategy.close()
    except Exception:  # noqa: BLE001 - best effort
        pass


def _probe_ldap_anon(host: str, timeout: int, logger=None, *, port: int = 389) -> dict:
    """Attempt anonymous LDAP bind on ``port`` (389) to read msDS-SupportedEncryptionTypes.

    Returns dict with 'ldap_status' key. Always succeeds (never raises), and
    every value is JSON-serialisable (230-REVIEW-R12 CR-02).
    Per KERB-03: gracefully degrades if unreachable or auth required.
    The connection is unbound on every path (R12 WR-02).

    266-06 D-19: ldap3's ``receive_timeout`` bounds each ``recv``, not the
    leg, so a peer answering one byte every 0.4 s stretched a 1 s timeout to
    71.8 s (RESEARCH M4).  The probe body now runs in a daemon worker thread
    joined against ONE monotonic deadline of ``timeout`` seconds from leg
    start, covering connect, bind and both searches.  On expiry the caller
    closes the socket best-effort and returns a ``skipped`` result.

    The result also carries ``default_naming_context`` (the rootDSE value, ""
    when absent) for the realm chain (266-07 D-17).
    """
    deadline = time.monotonic() + timeout
    box: dict = {}
    worker = threading.Thread(
        target=_ldap_anon_body, args=(host, timeout, logger, port, box),
        name=f"quirk-kerberos-ldap-{host}", daemon=True,
    )
    worker.start()
    worker.join(max(0.0, deadline - time.monotonic()))
    if worker.is_alive():
        box["expired"] = True
        _close_ldap_from_caller(box.get("conn"))
        if logger:
            logger.warning("Kerberos LDAP probe for %s exceeded its %s s deadline "
                           "(skipped)", host, timeout)
        return {
            "ldap_status": "skipped",
            "ldap_error": f"LDAP probe exceeded its {timeout} s deadline",
            "default_naming_context": "",
        }
    result = box.get("result")
    if result is None:  # pragma: no cover - the body always stores one
        result = {"ldap_status": "skipped", "ldap_error": "LDAP probe returned no result",
                  "default_naming_context": ""}
    return result


def _preauth_no_etypes_row(target: str, realm: str, timeout: int, logger,
                           principal: str, now, *,
                           ldap_result: Optional[dict] = None) -> CryptoEndpoint:
    """Build the honest row for a code-25 reply that named no etypes (CR-02)."""
    row = CryptoEndpoint(
        host=target,
        port=88,
        protocol="KERBEROS",
        cert_pubkey_alg=None,
        service_detail="kerberos-etypes-unavailable-preauth-no-etype-info",
        scanned_at=now,
    )
    if ldap_result is None:
        ldap_result = _probe_ldap_anon(target, timeout, logger)
    row.kerberos_scan_json = json.dumps({
        "realm": realm,
        "etypes": [],
        "etype_details": [],
        "ldap": ldap_result,
        "ldap_status": ldap_result.get("ldap_status", "skipped"),
        "probe_principal": principal,
        "etypes_unavailable_reason": (
            "KDC_ERR_PREAUTH_REQUIRED (25) with no ETYPE-INFO/ETYPE-INFO2 e-data"
        ),
    })
    return row


def _unrecognised_reply_reason(exc) -> str:
    """Name the actual cause on the honest row (230-REVIEW-R3 IN-02).

    A reply cut off or stalled partway through is not proof that the peer
    "is not a KDC", so it is not described as one.  Carries no reply bytes,
    principal or secret; the exception text stays in ``scan_error``.
    """
    if isinstance(exc, KerberosUnrecognisedReply):
        return ("port 88 sent a complete reply that does not parse as a "
                "Kerberos KRB_ERROR or AS-REP for this probe")
    if isinstance(exc, KerberosTransportError):
        if exc.kind == "timeout":
            return ("port 88 started a TCP reply but did not finish it before "
                    "the Kerberos timeout")
        if exc.kind == "framing":
            return ("port 88 replied with a length prefix that is not Kerberos "
                    "TCP framing")
        return ("port 88 started a TCP reply, then the connection closed or "
                "failed partway through it (truncated reply)")
    return "the TCP probe failed with an unexpected error; etypes not assessed"


def _unrecognised_reply_row(target: str, realm: str, timeout: int, logger,
                            principal: str, now, exc, *,
                            ldap_result: Optional[dict] = None) -> CryptoEndpoint:
    """Honest row for a port-88 peer that answered, but not as a KDC.

    230-REVIEW-R2 WR-01: the reply decoded as neither KRB_ERROR nor AS-REP, or
    broke the TCP framing after sending bytes.  Something answered, so this is
    not a transport failure: no UDP fallback after a TCP answer, never
    ``kerberos-no-preauth``.  Also the row for a UDP reply that does not parse
    (230-08 D-29).  Carries the error, so it is visibly a failed assessment
    rather than a clean result.
    """
    row = CryptoEndpoint(
        host=target,
        port=88,
        protocol="KERBEROS",
        cert_pubkey_alg=None,
        service_detail="kerberos-etypes-unavailable-unrecognised-reply",
        scanned_at=now,
        scan_error=safe_str(exc),
        scan_error_category="exception",
    )
    if ldap_result is None:
        ldap_result = _probe_ldap_anon(target, timeout, logger)
    row.kerberos_scan_json = json.dumps({
        "realm": realm,
        "etypes": [],
        "etype_details": [],
        "ldap": ldap_result,
        "ldap_status": ldap_result.get("ldap_status", "skipped"),
        "probe_principal": principal,
        "etypes_unavailable_reason": _unrecognised_reply_reason(exc),
    })
    return row


def _not_probed_row(host: str, realm, now, reason: str) -> CryptoEndpoint:
    """Row for a target that was never probed: an invalid name
    (230-REVIEW-R9 WR-02/WR-03) or an AS-REQ that cannot be built (R10 WR-02).
    No Kerberos or LDAP traffic was sent for it.
    """
    row = CryptoEndpoint(
        host=host,
        port=88,
        protocol="KERBEROS",
        cert_pubkey_alg="kerberos-unreachable",
        service_detail="kerberos-unreachable",
        scanned_at=now,
        scan_error=reason,
        scan_error_category="invalid_input",
    )
    row.kerberos_scan_json = json.dumps({
        "realm": realm, "etypes": [], "etype_details": [],
        "ldap": {}, "ldap_status": "skipped",
    })
    return row


def _principal_unknown_row(target: str, realm: str, timeout: int, logger,
                           principal: str, now, *,
                           ldap_result: Optional[dict] = None) -> CryptoEndpoint:
    """Honest row for KDC_ERR_C_PRINCIPAL_UNKNOWN (6), on either transport.

    Phase 230 D-25: the KDC answered but returns no etype data for this
    principal.  An assessment gap, not a transport failure: no scan_error, and
    never "kerberos-no-preauth".
    """
    gap_ep = CryptoEndpoint(
        host=target,
        port=88,
        protocol="KERBEROS",
        cert_pubkey_alg=None,
        service_detail="kerberos-etypes-unavailable-principal-unknown",
        scanned_at=now,
    )
    if ldap_result is None:
        ldap_result = _probe_ldap_anon(target, timeout, logger)
    gap_ep.kerberos_scan_json = json.dumps({
        "realm": realm,
        "etypes": [],
        "etype_details": [],
        "ldap": ldap_result,
        "ldap_status": ldap_result.get("ldap_status", "skipped"),
        "probe_principal": principal,
        "etypes_unavailable_reason": "KDC_ERR_C_PRINCIPAL_UNKNOWN (6)",
    })
    return gap_ep


def _krb_error_code(exc):
    """The KRB_ERROR code carried by a KerberosError, or None.  Never raises."""
    try:
        code = int(exc.error)
        packet = getattr(exc, "packet", 0)
        if code == 0 and not isinstance(packet, int):
            code = int(packet["error-code"])
        return code
    except Exception:  # noqa: BLE001 - diagnostics only
        return None


def _krb_error_reason(exc) -> str:
    """Name the KRB_ERROR code on the honest row (no reply bytes, no secrets)."""
    code = _krb_error_code(exc)
    if code is None:
        return "KDC answered a KRB_ERROR (unknown code); etypes not assessed"
    name = ""
    try:
        name = f" {constants.ErrorCodes(code).name}"
    except Exception:  # noqa: BLE001 - name lookup is best-effort
        pass
    return (f"KDC answered KRB_ERROR code {code}{name}; "
            "it advertised no etype information for this probe")


def _krb_error_row(target: str, realm: str, timeout: int, logger,
                   principal: str, now, exc, *,
                   ldap_result: Optional[dict] = None) -> CryptoEndpoint:
    """Honest row for a KRB_ERROR other than 25 and 6 (230-08 D-29).

    The KDC answered, so "kerberos-unreachable" would be false, and an error
    reply is not an AS-REP, so it is never "kerberos-no-preauth".  Derives no
    finding and adds no weak-etype count; ``scan_error`` carries the error.
    """
    row = CryptoEndpoint(
        host=target,
        port=88,
        protocol="KERBEROS",
        cert_pubkey_alg=None,
        service_detail="kerberos-etypes-unavailable-krb-error",
        scanned_at=now,
        scan_error=safe_str(exc),
        scan_error_category="exception",
    )
    if ldap_result is None:
        ldap_result = _probe_ldap_anon(target, timeout, logger)
    row.kerberos_scan_json = json.dumps({
        "realm": realm,
        "etypes": [],
        "etype_details": [],
        "ldap": ldap_result,
        "ldap_status": ldap_result.get("ldap_status", "skipped"),
        "probe_principal": principal,
        "etypes_unavailable_reason": _krb_error_reason(exc),
    })
    return row


def _krb_error_field(err, name):
    """A KRB_ERROR string field (``realm``/``crealm``) or None when absent."""
    try:
        value = err.getComponentByName(name, instantiate=False)
        if value is None or not value.hasValue():
            return None
        return str(value)
    except Exception:  # noqa: BLE001 - untrusted bytes
        return None


def _probe_kdc_placeholder(host: str, timeout, principal: str) -> Optional[tuple]:
    """One AS-REQ under ``REALM_PROBE_PLACEHOLDER`` to learn an IP target's realm.

    266-07 D-17 step 1, with the 276-04 D-14/D-15 three-way answer.  One
    request is built, with the canonicalize KDC option, and sent to
    ``KDC_PORT`` (read at call time, the wire tests' seam) inside ONE slice of
    ``timeout`` seconds: TCP first, with half the slice for connect, send and
    reply together and no retry; when TCP gave no reply, one UDP attempt with
    exactly what is left of the slice (skipped when none is, never granted a
    minimum past it), so a UDP-only KDC addressed by IP is assessed.

    Returns None when neither transport replied (the KDC did not answer),
    ``(error_code, realm_field, crealm_field)`` for a KRB_ERROR reply, and
    ``(None, None, None)`` for a reply that is not a whole KRB_ERROR (garbage,
    an empty datagram, a framing violation, or bytes after the message: the
    266-06 D-22 remainder rule).  Raises only KerberosRequestBuildError: a
    request that cannot be built sends nothing and is not "no reply".
    """
    try:
        _client, message = _build_request(principal, REALM_PROBE_PLACEHOLDER,
                                          canonicalize=True)
    except KerberosRequestBuildError:
        raise
    except Exception as exc:  # noqa: BLE001 - best effort
        logger.debug("Kerberos realm probe to %r gave no realm: %s", host,
                     safe_str(exc)[:200])
        return None
    started = time.monotonic()
    slice_end = started + timeout
    reply = None
    try:
        reply = _kdc_tcp_exchange(host, KDC_PORT, message, timeout,
                                  target_deadline=started + timeout / 2)
    except KerberosTransportError as exc:
        if exc.answered:
            # Bytes arrived but broke the framing: something replied.
            return (None, None, None)
    except OSError:
        pass  # connect refused or timed out: no TCP reply
    except Exception as exc:  # noqa: BLE001 - best effort, never raises
        logger.debug("Kerberos realm probe to %r gave no realm: %s", host,
                     safe_str(exc)[:200])
        return None
    if reply is None:
        left = slice_end - time.monotonic()
        if left <= 0:
            return None
        try:
            reply = _kdc_udp_exchange(host, KDC_PORT, message, left)
        except OSError as exc:
            logger.debug("Kerberos realm probe to %r: no UDP reply: %s", host,
                         safe_str(exc)[:200])
            return None
        except Exception as exc:  # noqa: BLE001 - best effort, never raises
            logger.debug("Kerberos realm probe to %r gave no realm: %s", host,
                         safe_str(exc)[:200])
            return None
    try:
        err, rest = decoder.decode(reply, asn1Spec=KRB_ERROR())
        if rest:
            return (None, None, None)
        return (int(err['error-code']), _krb_error_field(err, 'realm'),
                _krb_error_field(err, 'crealm'))
    except Exception as exc:  # noqa: BLE001 - untrusted bytes
        logger.debug("Kerberos realm probe to %r: reply is not a KRB_ERROR: %s",
                     host, safe_str(exc)[:200])
        return (None, None, None)


# 266-07 D-17 step 3: the cause, named on the honest row.
_REALM_UNKNOWN_REASON = (
    "realm unknown: the target is an IP address, the KDC reply did not name a "
    "realm, and the directory did not expose one; use the KDC's host name"
)

# 276-04 D-14: the cause when the KDC did not answer at all.
_KDC_NO_REPLY_REASON = (
    "the KDC did not answer: the target is an IP address, nothing replied on "
    "TCP or UDP port 88, and the directory did not expose a realm; check that "
    "the host runs a KDC and is reachable, or use the KDC's host name"
)


# 276-04 D-14: the first step when the KDC sent nothing on TCP or UDP.  A
# module constant, so the caller tells silence from "replied without a realm"
# without parsing text.
_STEP_NO_REPLY = ("KDC reply (placeholder realm): the KDC did not answer on "
                  "TCP or UDP")


def _realm_from_placeholder(target: str, timeout, logger, principal: str) -> tuple:
    """One placeholder-realm probe of ``target``: ``(realm or None, step)``.

    The shared step 1 of the IP discovery (266-07 D-17) and of the host-name
    candidate chain (276-08 D-12).  ``step`` is the text the realm-unknown row
    lists (``_STEP_NO_REPLY`` when nothing answered).  The realm is only ever
    the realm of the next probe to this SAME host.  Raises
    KerberosRequestBuildError when the request cannot be built.
    """
    reply = _probe_kdc_placeholder(target, timeout, principal)
    if reply is None:
        return None, _STEP_NO_REPLY
    if reply[0] is None:
        return None, ("KDC reply (placeholder realm): reply was not a Kerberos "
                      "error")
    code, realm_field, crealm_field = reply
    adopted = adopt_realm_from_krb_error(code, realm_field, crealm_field,
                                         REALM_PROBE_PLACEHOLDER)
    if adopted is not None:
        return adopted, "KDC reply (placeholder realm): realm named"
    return None, f"KDC reply (placeholder realm): error {code}, no realm named"


def _realm_from_rootdse(ldap_result: dict) -> tuple:
    """``(realm or None, step)`` from an LDAP result's ``defaultNamingContext``
    (the shared step 2 of 266-07 D-17 and 276-08 D-12)."""
    adopted = realm_from_naming_context(ldap_result.get("default_naming_context"))
    if adopted is not None:
        return adopted, "LDAP rootDSE: realm named"
    return None, (f"LDAP rootDSE: no usable defaultNamingContext "
                  f"(ldap_status {ldap_result.get('ldap_status', 'skipped')})")


def _discover_realm_for_ip(target: str, timeout, logger, principal: str) -> tuple:
    """Find the realm of an IP-literal KDC target (266-07 D-17).

    Returns ``(realm or None, ldap_result or None, steps_tried)``.  Step 1:
    the KDC's reply to one placeholder-realm AS-REQ
    (``adopt_realm_from_krb_error``).  Step 2, only when step 1 adopts
    nothing: the LDAP rootDSE ``defaultNamingContext`` from the bounded LDAP
    leg (``realm_from_naming_context``); that LDAP result is returned so the
    target's rows reuse it (one LDAP leg per target).  ``steps_tried`` names
    each step and its outcome for the realm-unknown row.  An adopted realm
    only selects the realm of the next probe to the SAME target.

    276-04 D-14: a KDC that sent nothing on TCP or UDP puts ``_STEP_NO_REPLY``
    first in ``steps_tried``; a reply that is not a KRB_ERROR says so; LDAP
    runs in both cases.  Raises KerberosRequestBuildError when the request
    cannot be built (nothing was sent, so nothing else is asked either).
    """
    adopted, step = _realm_from_placeholder(target, timeout, logger, principal)
    if adopted is not None:
        if logger:
            logger.info("Kerberos target %s: realm %s named by the KDC reply",
                        target, adopted)
        return adopted, None, [step]
    steps = [step]
    ldap_result = _probe_ldap_anon(target, timeout, logger)
    adopted, step = _realm_from_rootdse(ldap_result)
    steps.append(step)
    if adopted is not None:
        if logger:
            logger.info("Kerberos target %s: realm %s from the LDAP rootDSE",
                        target, adopted)
        return adopted, ldap_result, steps
    return None, ldap_result, steps


def _realm_unknown_row(host: str, now, steps_tried, ldap_result) -> CryptoEndpoint:
    """Honest coverage row for an IP target whose realm was not found (D-17).

    A sibling of ``_not_probed_row``, not a use of it: Kerberos and LDAP
    traffic WAS sent here (the placeholder AS-REQ and the LDAP leg), so that
    row's "no traffic was sent" contract would be false.  Same
    kerberos-unreachable shape, ``realm`` null, and the reason names the
    steps tried.  The placeholder realm is never written.

    276-04 D-14: this is the row for a KDC that REPLIED (a KRB_ERROR with no
    realm, or bytes that are not a KRB_ERROR) and so is recorded as
    OUTCOME_ANSWERED.  A KDC that sent nothing on TCP or UDP gets
    ``_kdc_no_reply_row`` and OUTCOME_UNREACHABLE instead.

    267-02 D-13: ``scan_error_category`` is ``exception``, the counted
    category of the other probed-but-unassessable Kerberos rows
    (``_krb_error_row``, ``_unrecognised_reply_row``), never the
    advisory-only ``invalid_input``: every other writer of that category is a
    never-probed config refusal, and it made this probed target read as
    "refused as invalid configuration (never probed)".
    """
    ldap_result = ldap_result or {}
    row = CryptoEndpoint(
        host=host,
        port=88,
        protocol="KERBEROS",
        cert_pubkey_alg="kerberos-unreachable",
        service_detail="kerberos-unreachable",
        scanned_at=now,
        scan_error=(f"{_REALM_UNKNOWN_REASON}. Steps tried: KDC reply "
                    f"(placeholder realm), LDAP rootDSE."),
        scan_error_category="exception",
    )
    row.kerberos_scan_json = json.dumps({
        "realm": None, "etypes": [], "etype_details": [],
        "ldap": ldap_result,
        "ldap_status": ldap_result.get("ldap_status", "skipped"),
        "realm_discovery": list(steps_tried),
    })
    return row


def _kdc_no_reply_row(host: str, now, steps_tried, ldap_result) -> CryptoEndpoint:
    """Honest row for an IP target whose KDC sent nothing on TCP or UDP (D-14).

    Same shape as ``_realm_unknown_row`` (kerberos-unreachable, ``realm`` null,
    the steps in ``realm_discovery``, category ``exception``, a counted row),
    with its own reason: the KDC did not answer, which is a different thing
    from a KDC that answered without naming a realm.  The placeholder realm is
    never written.
    """
    ldap_result = ldap_result or {}
    row = CryptoEndpoint(
        host=host,
        port=88,
        protocol="KERBEROS",
        cert_pubkey_alg="kerberos-unreachable",
        service_detail="kerberos-unreachable",
        scanned_at=now,
        scan_error=(f"{_KDC_NO_REPLY_REASON}. Steps tried: KDC reply "
                    f"(placeholder realm, TCP and UDP), LDAP rootDSE."),
        scan_error_category="exception",
    )
    row.kerberos_scan_json = json.dumps({
        "realm": None, "etypes": [], "etype_details": [],
        "ldap": ldap_result,
        "ldap_status": ldap_result.get("ldap_status", "skipped"),
        "realm_discovery": list(steps_tried),
    })
    return row


@dataclass
class _KdcResult:
    """What probing one KDC target under one realm found (276-04, D-13).

    Probing returns this and builds no row, records no outcome and calls no
    LDAP, so a caller can try more than one realm and still report once
    (``_rows_for_result`` turns the chosen result into rows).

    ``kind``: ``etypes`` (``etypes`` is the list; ``[]`` only for a matching
    AS-REP), ``preauth_no_etypes``, ``principal_unknown``, ``unrecognised_reply``,
    ``krb_error`` (``exc`` is the KerberosError), ``not_built`` (nothing was
    sent) or ``unreachable`` (no reply on either transport).  ``tcp_error`` and
    ``udp_error`` are the transport failures seen; ``replies`` lists
    ``(error_code, realm_field, crealm_field)`` for every KRB_ERROR the KDC
    sent on either transport, in order.
    """

    kind: str
    etypes: Optional[list] = None
    exc: Optional[BaseException] = None
    tcp_error: Optional[BaseException] = None
    udp_error: Optional[BaseException] = None
    replies: list = field(default_factory=list)


def _reply_from_exc(exc) -> tuple:
    """``(error_code, realm, crealm)`` of the KRB_ERROR an exception carries;
    fields are None when the packet is absent (as in test stand-ins)."""
    if isinstance(exc, KerberosError):
        code = _krb_error_code(exc)
    else:
        code = getattr(exc, "error_code", None)
    packet = getattr(exc, "packet", None)
    if packet is None or isinstance(packet, int):
        return (code, None, None)
    return (code, _krb_error_field(packet, "realm"),
            _krb_error_field(packet, "crealm"))


def _run_kdc_probe(target: str, realm: str, timeout, logger, principal: str,
                   deadline) -> _KdcResult:
    """Probe one KDC target under ``realm``: TCP, then UDP (276-04).

    The TCP-then-UDP ladder, unchanged in what it concludes from each failure,
    moved out of ``scan_kerberos_targets`` (266-07) and then split from row
    building (276-04 D-13).  Returns a ``_KdcResult``; it neither records an
    outcome nor calls LDAP.

    ``deadline`` is the target's one ``time.monotonic()`` deadline (D-25).  The
    TCP leg may not pass it minus the UDP leg's slice (min(timeout, half the
    time left)), so a name with many dead addresses cannot use the UDP leg up;
    the UDP leg gets min(timeout, time left) and is skipped when none is left.
    """
    result = _KdcResult(kind="unreachable")
    # 230-08 D-29: None, never [].  Every path below assigns it; a path
    # that does not must read as unreachable.  [] means "matching AS-REP"
    # and nothing else.
    etypes = None
    left = max(deadline - time.monotonic(), 0.0)
    tcp_limit = deadline - min(timeout, left / 2)

    def finish(kind, exc=None):
        result.kind = kind
        result.exc = exc
        return result

    # TCP primary (per D-01; QUIRK-framed TCP since 230-REVIEW-R2 CR-01).
    # AUDIT-03: If the TCP probe raises (connection refused, timeout, or any
    # transport failure), control falls through to _probe_kdc_udp below.  This
    # TCP→UDP downgrade is intentional standard Kerberos behaviour per
    # RFC 4120 §7.2.1 ("Kerberos clients SHOULD support both UDP and TCP; a
    # client MAY retry over TCP/UDP on failure") — it is NOT a defect.  The
    # UDP answer goes through the same classifier as TCP (230-08 D-29).
    try:
        try:
            etypes = _probe_kdc(target, realm, timeout, principal=principal,
                                target_deadline=tcp_limit)
        except KerberosTransportError as exc:
            if not _is_retryable_tcp_drop(exc):
                raise
            # 230-REVIEW-R3 IN-01: one TCP retry after a zero-byte drop,
            # inside the first attempt's deadline (230-REVIEW-R4 WR-01),
            # to the one address that answered (230-REVIEW-R5 WR-01/WR-02).
            left = (exc.deadline - time.monotonic()
                    if exc.deadline is not None else 0.0)
            if exc.peer is None:
                if logger:
                    logger.info("Kerberos TCP probe to %s dropped (%s) and "
                                "the peer address is unknown; not retrying",
                                target, exc)
                raise
            if left < MIN_TCP_RETRY_S:
                if logger:
                    logger.info("Kerberos TCP probe to %s dropped (%s) with "
                                "%.2fs of its deadline left; not retrying",
                                target, exc, max(left, 0.0))
                raise
            if logger:
                logger.info("Kerberos TCP probe to %s dropped (%s); retrying "
                            "once to %s within the remaining %.2fs",
                            target, exc, _fmt_peer(exc.peer), left)
            etypes = _probe_kdc(target, realm, timeout, principal=principal,
                                deadline=exc.deadline, peer=exc.peer,
                                target_deadline=tcp_limit)
    except KerberosPreauthNoEtypes as exc:
        # 230-REVIEW CR-02: code 25 proves pre-auth IS required, but the
        # KDC named no etypes.  Honest gap row like D-25: no UDP fallback,
        # no scan_error, no finding, never "kerberos-no-preauth".
        result.replies.append(_reply_from_exc(exc))
        return finish("preauth_no_etypes", exc)
    except KerberosRequestBuildError as exc:
        # 230-REVIEW-R10 WR-02/WR-03: nothing was sent; UDP would fail to
        # build the same request.  Not probed: no UDP, no LDAP.
        return finish("not_built", exc)
    except KerberosPrincipalUnknown as exc:
        # Phase 230 D-25: the KDC answered (code 6) but returns no etype data
        # for this principal.  An assessment gap, not a transport failure:
        # no UDP fallback, no scan_error, and never "kerberos-no-preauth".
        result.replies.append(_reply_from_exc(exc))
        return finish("principal_unknown", exc)
    except KerberosUnrecognisedReply as exc:
        # 230-REVIEW-R2 WR-01: the peer answered with non-Kerberos bytes.
        # A positive answer, not a transport failure: no UDP fallback.
        return finish("unrecognised_reply", exc)
    except (OSError, KerberosError, KerberosTransportError) as exc:
        if isinstance(exc, KerberosTransportError) and exc.answered:
            # WR-01: bytes arrived but broke the framing (short read,
            # implausible length prefix such as unframed HTTP, a stall or
            # reset mid-reply).  Same honest row, no UDP fallback.
            return finish("unrecognised_reply", exc)
        result.tcp_error = exc
        if isinstance(exc, KerberosError):
            result.replies.append(_reply_from_exc(exc))
        # 230-REVIEW-R3 WR-01: UDP fallback ONLY for these three: OSError
        # (connect refused, timed out or unreachable, the name does not
        # resolve, or the retry's connect failed or ran out of time),
        # KerberosTransportError with no reply byte (kind "timeout":
        # silent peer, including a retry that ran out of the remaining
        # deadline; "send"; "error": any other socket error before the
        # first reply byte; "eof"/"reset": a zero-byte close/reset after
        # the one retry, or with too little time left or no known peer
        # address to retry), and
        # KerberosError for KRB_ERROR codes other than 25/6.  The guide
        # and the lab oracle list exactly this set (230-REVIEW-R4 WR-02)
        # (RFC 4120 §7.2.1).
        #
        # 230-08 D-29: the UDP reply is classified exactly as a TCP reply
        # is.  No UDP failure reads as "no pre-auth": only a matching AS-REP
        # returns [].
        try:
            udp_left = deadline - time.monotonic()
            if udp_left <= 0:
                # 276-04 D-25: no slice is left; the leg is skipped and reads
                # as a UDP failure (the TCP error stays the row's cause).
                raise socket.timeout(
                    "no time left before the Kerberos target deadline for UDP")
            etypes = _probe_kdc_udp(target, realm, min(timeout, udp_left),
                                    principal=principal)
        except KerberosRequestBuildError as udp_exc:
            # 230-REVIEW-R11 IN-01: nothing was sent on this leg either.
            return finish("not_built", udp_exc)
        except KerberosPreauthNoEtypes as udp_exc:
            result.replies.append(_reply_from_exc(udp_exc))
            return finish("preauth_no_etypes", udp_exc)
        except KerberosPrincipalUnknown as udp_exc:
            result.replies.append(_reply_from_exc(udp_exc))
            return finish("principal_unknown", udp_exc)
        except KerberosUnrecognisedReply as udp_exc:
            return finish("unrecognised_reply", udp_exc)
        except KerberosError as udp_exc:
            result.replies.append(_reply_from_exc(udp_exc))
            return finish("krb_error", udp_exc)
        except OSError as udp_exc:
            if isinstance(result.tcp_error, KerberosError):
                # The KDC answered over TCP with a KRB_ERROR; a dead UDP leg
                # does not make it unreachable.
                return finish("krb_error", result.tcp_error)
            etypes = None  # both paths failed
            result.udp_error = udp_exc
        except Exception as udp_exc:  # noqa: BLE001 - not a reply we can read
            etypes = None
            result.udp_error = udp_exc
    except Exception as exc:  # noqa: BLE001 - see below
        # 230-REVIEW-R3 WR-01: anything else the TCP probe raises is not a
        # transport failure (a decoder failure on untrusted reply bytes),
        # so this gets the honest row instead of a UDP retry.
        return finish("unrecognised_reply", exc)

    if etypes is None:
        # Graceful failure: both TCP and UDP failed.
        return finish("unreachable")
    result.etypes = etypes
    return finish("etypes")


def _rows_for_result(target: str, realm, result: _KdcResult, timeout, logger,
                     principal: str, now, _rec,
                     ldap_result: Optional[dict] = None) -> list:
    """Record ONE outcome and build the rows for one probe result (276-04).

    Every service_detail, category, JSON key, outcome kind and detail string is
    what ``_probe_target`` produced before the split.  ``ldap_result`` is the
    target's one LDAP result (the caller runs the leg once, inside the target
    deadline); a row builder falls back to its own leg only when it is None.
    """
    kind = result.kind
    if kind == "preauth_no_etypes":
        _rec(OUTCOME_ANSWERED, "preauth_no_etypes")
        return [_preauth_no_etypes_row(target, realm, timeout, logger,
                                       principal, now, ldap_result=ldap_result)]
    if kind == "not_built":
        # Phase 247 D-20 (SCORE-14): configured input refused, nothing sent.
        _rec(OUTCOME_INVALID_CONFIG, "not-probed", True)
        return [_not_probed_row(target, realm, now, safe_str(result.exc))]
    if kind == "principal_unknown":
        _rec(OUTCOME_ANSWERED, "principal_unknown")
        return [_principal_unknown_row(target, realm, timeout, logger,
                                       principal, now, ldap_result=ldap_result)]
    if kind == "unrecognised_reply":
        _rec(OUTCOME_ANSWERED, "unrecognised_reply")
        return [_unrecognised_reply_row(target, realm, timeout, logger,
                                        principal, now, result.exc,
                                        ldap_result=ldap_result)]
    if kind == "krb_error":
        _rec(OUTCOME_ANSWERED, "krb_error")
        return [_krb_error_row(target, realm, timeout, logger, principal, now,
                               result.exc, ldap_result=ldap_result)]

    tcp_error, udp_error = result.tcp_error, result.udp_error
    if kind == "unreachable":
        _rec(OUTCOME_UNREACHABLE,
             safe_str(tcp_error if tcp_error is not None else udp_error)
             if (tcp_error is not None or udp_error is not None) else "kerberos-unreachable",
             True)
        unreachable_ep = CryptoEndpoint(
            host=target,
            port=88,
            protocol="KERBEROS",
            cert_pubkey_alg="kerberos-unreachable",
            service_detail="kerberos-unreachable",
            scanned_at=now,
            # IN-01: thread the TCP failure into the endpoint for operator
            # diagnostics instead of leaving tcp_error as dead state.
            scan_error=safe_str(tcp_error) if tcp_error is not None else None,
            scan_error_category="exception" if tcp_error is not None else None,
        )
        if ldap_result is None:
            ldap_result = _probe_ldap_anon(target, timeout, logger)
        unreachable_doc = {
            "realm": realm,
            "etypes": [],
            "etype_details": [],
            "ldap": ldap_result,
            "ldap_status": ldap_result.get("ldap_status", "skipped"),
        }
        if udp_error is not None:
            unreachable_doc["udp_error"] = safe_str(udp_error)
        unreachable_ep.kerberos_scan_json = json.dumps(unreachable_doc)
        return [unreachable_ep]

    _rec(OUTCOME_ANSWERED)
    etypes = result.etypes

    # Build per-etype CryptoEndpoints
    target_endpoints = []
    etype_details = []
    # 230-REVIEW-R12 WR-03: e-data with both PA-ETYPE-INFO2 and PA-ETYPE-INFO
    # names an etype twice; one row each, so the weak count is not doubled.
    etypes = list(dict.fromkeys(etypes))
    for etype in etypes:
        name, severity = KERBEROS_ETYPE_MAP.get(
            etype, (f"unknown-etype-{etype}", "MEDIUM")
        )
        etype_details.append({"etype": etype, "name": name, "severity": severity})
        ep = CryptoEndpoint(
            host=target,
            port=88,
            protocol="KERBEROS",
            cert_pubkey_alg=name,
            service_detail=f"etype:{etype}:{name}:{severity}",
            scanned_at=now,
        )
        target_endpoints.append(ep)

    # LDAP probe (KERB-03: always runs, never aborts scan on failure).
    # 266-07 D-17: an IP target's discovery leg already ran it; reused.
    if ldap_result is None:
        ldap_result = _probe_ldap_anon(target, timeout, logger)

    # Build kerberos_scan_json and attach to the first endpoint for this target
    scan_json = json.dumps({
        "realm": realm,
        "etypes": etypes,
        "etype_details": etype_details,
        "ldap": ldap_result,
        "ldap_status": ldap_result.get("ldap_status", "skipped"),
    })

    if target_endpoints:
        target_endpoints[0].kerberos_scan_json = scan_json
    else:
        # No etypes discovered (AS-REP without preauth) -- create a placeholder
        placeholder = CryptoEndpoint(
            host=target,
            port=88,
            protocol="KERBEROS",
            cert_pubkey_alg=None,
            service_detail="kerberos-no-preauth",
            scanned_at=now,
        )
        placeholder.kerberos_scan_json = scan_json
        target_endpoints.append(placeholder)

    return target_endpoints


def _probe_ldap_within(host: str, timeout, logger, deadline) -> dict:
    """The LDAP leg with min(timeout, time left before the target deadline)
    (276-04 D-25); a ``skipped`` result in ``_probe_ldap_anon``'s shape when
    none is left, so no row builder starts a full-length leg late."""
    left = deadline - time.monotonic()
    if left <= 0:
        return {
            "ldap_status": "skipped",
            "ldap_error": "no time left before the Kerberos target deadline "
                          "for the LDAP probe",
            "default_naming_context": "",
        }
    return _probe_ldap_anon(host, min(timeout, left), logger)


def _parent_domain_realm(host: str) -> Optional[str]:
    """The realm of a host's own parent domain (``dc.ad.corp.com`` gives
    ``AD.CORP.COM``), or None for an IP literal or a name with fewer than two
    labels left after the first.  A guess (276-08 D-12), never a fact."""
    stripped = host.strip().rstrip(".")
    try:
        ipaddress.ip_address(stripped)
        return None
    except ValueError:
        pass
    try:
        stripped = stripped.encode("idna").decode("ascii").rstrip(".")
    except UnicodeError:
        pass
    labels = stripped.split(".")
    if len(labels) < 3:
        return None
    return _normalise_realm(".".join(labels[1:]))


_WRONG_REALM_CODES = (6, 7, 68)


def _wrong_realm_signal(result: _KdcResult, realm: str) -> bool:
    """True when the first probe's replies say the realm may be wrong (D-12):
    code 6, 7 or 68, or any KRB_ERROR naming another valid realm."""
    if result.kind in ("etypes", "not_built"):
        return False
    for code, realm_field, crealm_field in result.replies:
        if code in _WRONG_REALM_CODES:
            return True
        if adopt_realm_from_krb_error(code, realm_field, crealm_field,
                                      realm) is not None:
            return True
    return False


def _realm_candidates(target: str, first_realm: str, first: _KdcResult, timeout,
                      logger, principal: str, deadline, seen: set, ctx: dict):
    """Yield ``(realm, source)`` in the D-12 order, lazily, so a later leg runs
    only when every earlier candidate failed.  ``seen`` holds the realms
    already tried or queued (never asked twice); ``ctx["ldap"]`` is the one
    LDAP result of the target and ``ctx["steps"]`` names the legs that named no
    realm.  A candidate's own reply is never a source.  Every realm comes from
    an untrusted peer: only a valid, new one is yielded, and it only selects
    the realm of the next probe to the SAME host."""
    def fresh(name):
        realm = _normalise_realm(name)
        if realm is None or realm in seen:
            return None
        seen.add(realm)
        return realm

    # 1. the realm a KRB_ERROR of the first probe names.
    for code, realm_field, crealm_field in first.replies:
        named = fresh(adopt_realm_from_krb_error(code, realm_field, crealm_field,
                                                 first_realm))
        if named is not None:
            yield named, "kdc-reply"

    # 2. the placeholder probe's reply.
    left = deadline - time.monotonic()
    if left < MIN_TCP_RETRY_S:
        ctx["steps"].append("KDC reply (placeholder realm): not tried, no time "
                            "left before the target deadline")
    else:
        try:
            adopted, step = _realm_from_placeholder(target, min(timeout, left),
                                                    logger, principal)
        except KerberosRequestBuildError as exc:
            adopted, step = None, ("KDC reply (placeholder realm): not tried, "
                                   "request cannot be built")
            if logger:
                logger.debug("Kerberos realm probe to %s: %s", target,
                             safe_str(exc)[:200])
        ctx["steps"].append(step)
        named = fresh(adopted)
        if named is not None:
            yield named, "placeholder-reply"

    # 3. the LDAP rootDSE; the leg runs once and the rows reuse its result.
    if ctx["ldap"] is None:
        ctx["ldap"] = _probe_ldap_within(target, timeout, logger, deadline)
    adopted, step = _realm_from_rootdse(ctx["ldap"])
    ctx["steps"].append(step)
    named = fresh(adopted)
    if named is not None:
        yield named, "ldap-rootdse"

    # 4. the host's own parent domain: a guess.
    named = fresh(_parent_domain_realm(target))
    if named is not None:
        yield named, "parent-domain-guess"


def _try_realm_candidates(target: str, first_realm: str, first: _KdcResult, timeout,
                          logger, principal: str, deadline,
                          ldap_result: Optional[dict]) -> tuple:
    """Run the D-12 candidate chain for a host name whose first realm looks wrong.

    Returns ``(realm, result, ldap_result, tried, steps, adopted)``.  ``tried``
    is the list of ``{"realm", "source", "result"}`` for every realm asked, the
    first included.  When a candidate answered, ``adopted`` is True and
    ``realm`` and ``result`` are its own; else they are the FIRST probe's (D-13:
    its honest row stays).  D-35: when a realm the host named (not the
    parent-domain guess) answered principal unknown, or pre-auth required with
    no etypes, that answer replaces the first probe's row.  Every probe goes to ``target``; no reply selects
    a host.  A candidate that no longer fits the target deadline is not probed
    and reads ``not-tried-deadline``.  The parent-domain guess is adopted only
    when its probe yields etypes.
    """
    tried = [{"realm": first_realm, "source": "last-two-labels",
              "result": first.kind}]
    seen = {first_realm}
    ctx = {"ldap": ldap_result, "steps": []}
    stopped = False
    own_answer = None
    for cand, source in _realm_candidates(target, first_realm, first, timeout,
                                          logger, principal, deadline, seen, ctx):
        left = deadline - time.monotonic()
        if left < MIN_TCP_RETRY_S:
            tried.append({"realm": cand, "source": source,
                          "result": "not-tried-deadline"})
            stopped = True
            break
        result = _run_kdc_probe(target, cand, min(timeout, left), logger,
                                principal, deadline)
        if result.kind == "etypes" and (source != "parent-domain-guess"
                                        or result.etypes):
            if logger:
                logger.info("Kerberos target %s: realm %s adopted from %s "
                            "(first try %s)", target, cand, source, first_realm)
            tried.append({"realm": cand, "source": source,
                          "result": "etypes" if result.etypes else "no_preauth"})
            return cand, result, ctx["ldap"], tried, ctx["steps"], True
        # 276 IN-02: ``etypes`` with an empty list is an AS-REP with no
        # pre-authentication, not a realm that gave etypes.
        outcome = ("no_preauth" if result.kind == "etypes" and not result.etypes
                   else result.kind)
        tried.append({"realm": cand, "source": source, "result": outcome})
        if (own_answer is None and source != "parent-domain-guess"
                and result.kind in ("principal_unknown", "preauth_no_etypes")):
            own_answer = (cand, result)
    if stopped:
        # The parent-domain guess is known without a leg; name it too.
        guess = _parent_domain_realm(target)
        if guess is not None and guess not in seen:
            tried.append({"realm": guess, "source": "parent-domain-guess",
                          "result": "not-tried-deadline"})
    # D-35: a realm the host itself named, answered there without etypes, tells
    # the real cause (the probe account); the wrong-realm row would hide it.
    realm, result = own_answer or (first_realm, first)
    return realm, result, ctx["ldap"], tried, ctx["steps"], False


def _name_realms_tried(rows: list, tried: list, steps: list) -> None:
    """Add ``realms_tried`` (and the legs that named no realm) to the JSON of
    the reported row when no realm gave etypes (276-08 D-13, D-35)."""
    for row in rows:
        if not row.kerberos_scan_json:
            continue
        doc = json.loads(row.kerberos_scan_json)
        doc["realms_tried"] = tried
        if steps:
            doc["realm_discovery"] = list(steps)
        row.kerberos_scan_json = json.dumps(doc)


# 276 D-38(b): the realms the host itself named. A realm taken from the host
# name's parent domain is a guess and never counts as lost.
_HOST_NAMED_SOURCES = ("kdc-reply", "placeholder-reply", "ldap-rootdse")


def _unreached_named_realms(tried: list) -> Optional[str]:
    """The scan-error text for realms the host itself named that were not
    reached (no reply, or no time left before the target deadline), else None."""
    lost = []
    for entry in tried:
        if entry.get("source") not in _HOST_NAMED_SOURCES:
            continue
        realm = re.sub(r"[^\x20-\x7e]", "?", str(entry.get("realm")))[:_MAX_REALM_LEN]
        if entry.get("result") == "unreachable":
            lost.append(f"{realm} (named by {entry['source']}): no reply")
        elif entry.get("result") == "not-tried-deadline":
            lost.append(f"{realm} (named by {entry['source']}): no time left "
                        "before the target deadline")
    if not lost:
        return None
    return ("Kerberos realm search cut short, realm not reached: "
            + "; ".join(lost) + ".")


def _lost_realm_row(host: str, now, tried: list, text: str) -> CryptoEndpoint:
    """The extra row beside another realm's etypes (276 D-43).

    The etype rows belong to the realm that answered and stay as they are. This
    row has the ``kerberos-unreachable`` shape and a scan error, so a weak etype
    of the lost realm is not read as fixed.
    """
    row = CryptoEndpoint(
        host=host,
        port=88,
        protocol="KERBEROS",
        cert_pubkey_alg="kerberos-unreachable",
        service_detail="kerberos-unreachable",
        scanned_at=now,
        scan_error=(f"{text} The etypes of another realm on this host were "
                    "assessed; those of the realm named here were not.")[:1000],
        scan_error_category="exception",
    )
    row.kerberos_scan_json = json.dumps({
        "realm": None, "etypes": [], "etype_details": [], "ldap": {},
        "ldap_status": "skipped", "realms_tried": tried,
    })
    return row


def _mark_unreached_named_realms(rows: list, tried: list) -> None:
    """Make a cut-short realm search visible on the reported row (276 D-38b).

    When no realm gave etypes and a realm the host itself named was not reached
    (no reply, or no time left before the target deadline), the row reports a
    scan error naming it, category ``exception``: closure refuses and the row is
    counted. The outcome and ``service_detail`` stay as they are. Phase 230 D-25
    stands for a completed answer: principal unknown alone is no scan error, and
    neither is a silent LDAP port. A row that already has an error keeps it and
    gains the sentence.
    """
    lost = _unreached_named_realms(tried)
    if lost is None:
        return
    text = lost + " Etypes were not assessed."
    for row in rows:
        if not row.kerberos_scan_json:
            continue
        row.scan_error = (f"{row.scan_error}; {text}" if row.scan_error else text)[:1000]
        row.scan_error_category = "exception"


def scan_kerberos_targets(targets: list, timeout: int = 10, logger=None, session_start=None,
                          principal: str = DEFAULT_PROBE_PRINCIPAL, *, outcomes=None) -> list:
    """Scan Kerberos KDCs for supported encryption types via unauthenticated AS-REQ probe.

    Entry point for the Kerberos scanner. Returns list[CryptoEndpoint] -- one endpoint
    per etype discovered per host.

    Degrades gracefully if impacket is not installed (returns empty list).
    """
    if not IMPACKET_AVAILABLE:
        print(format_error("INSTALL-001"), file=sys.stderr)
        if logger:
            logger.warning("impacket not installed -- Kerberos scanning disabled")
        return []

    now = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)
    # 230-REVIEW-R12 CR-01 / R13 CR-01/CR-02: anything that is not a list is
    # one target (a str is never a sequence of one-character targets, a dict
    # never a set of key targets); a non-str target then gets the not-probed
    # row.
    if not isinstance(targets, (list, tuple, set, frozenset)):
        targets = [targets]
    results = []
    for target in targets:
        # 235.3 D-05 label contract: outcomes are keyed by the RAW configured
        # value, captured before _wire_name() rewrites ``target``.
        raw_target = target

        def _rec(kind, detail="", row_emitted=False, _raw=raw_target):
            if outcomes is not None:
                outcomes.record(_raw, kind, detail, row_emitted=row_emitted)

        invalid = _invalid_target_reason(target)
        if invalid is not None:
            # Phase 247 D-20 (SCORE-14): configured input refused, nothing sent.
            _rec(OUTCOME_INVALID_CONFIG, "not-probed", True)
            # 230-REVIEW-R9 WR-02/WR-03: never probed (no Kerberos, no LDAP).
            results.append(_not_probed_row(
                target if isinstance(target, str) else repr(target), None, now,
                invalid))
            continue
        # 230-REVIEW-R10 WR-01 / R15 CR-01: probe and report the exact name
        # the trusted-targets gate resolved.
        target = _wire_name(target)
        realm = _derive_realm(target)
        # 276-04 D-25: ONE monotonic deadline per target covers every leg.
        target_deadline = (time.monotonic()
                           + KERBEROS_TARGET_TIMEOUT_MULTIPLIER * timeout)
        # 266-07 D-17: an IP literal is never the realm.  Discover it from
        # the KDC reply or the directory; when neither names one, emit the
        # honest realm-unknown row and send nothing more.
        ldap_result = None
        # 276-08 D-12: only a realm guessed from the host name can be wrong in
        # the way the candidate chain repairs; a discovered IP realm is not.
        host_named = realm is not None
        if realm is None:
            try:
                realm, ldap_result, steps_tried = _discover_realm_for_ip(
                    target, timeout, logger, principal)
            except KerberosRequestBuildError as exc:
                # 276-04: the placeholder AS-REQ cannot be built, so nothing
                # was sent and nothing more is asked (no LDAP): the not-probed
                # row, as for an unbuildable request on a host name.
                _rec(OUTCOME_INVALID_CONFIG, "not-probed", True)
                results.append(_not_probed_row(target, None, now, safe_str(exc)))
                continue
            if realm is None:
                if steps_tried and steps_tried[0] == _STEP_NO_REPLY:
                    # 276-04 D-14 (amends 266 D-17, 267-02 D-13): the KDC sent
                    # nothing on TCP or UDP.  Unreachable, and it says so;
                    # the row is a counted one (category ``exception``).
                    _rec(OUTCOME_UNREACHABLE, "kdc-no-reply", True)
                    results.append(_kdc_no_reply_row(target, now, steps_tried,
                                                     ldap_result))
                    continue
                # 267-02 D-13: a probed target that REPLIED but whose result
                # could not be assessed, recorded like a KRB_ERROR or
                # unrecognised reply (the phase ran; its counted row carries
                # the reason).  Not OUTCOME_INVALID_CONFIG: that kind means
                # "refused before any probe", which is false here and hid the
                # scan error.
                _rec(OUTCOME_ANSWERED, "realm-unknown")
                results.append(_realm_unknown_row(target, now, steps_tried,
                                                  ldap_result))
                continue
        probe = _run_kdc_probe(target, realm, timeout, logger, principal,
                               target_deadline)
        tried = steps = None
        adopted = False
        if host_named and _wrong_realm_signal(probe, realm):
            # 276-08 D-12/D-13/D-25: the SAME host, further realms, one
            # outcome, one LDAP leg, inside the one target deadline.
            realm, probe, ldap_result, tried, steps, adopted = _try_realm_candidates(
                target, realm, probe, timeout, logger, principal,
                target_deadline, ldap_result)
        if probe.kind != "not_built" and ldap_result is None:
            ldap_result = _probe_ldap_within(target, timeout, logger,
                                             target_deadline)
        rows = _rows_for_result(target, realm, probe, timeout, logger,
                                principal, now, _rec, ldap_result=ldap_result)
        if adopted:
            lost = _unreached_named_realms(tried)
            if lost:
                rows.append(_lost_realm_row(target, now, tried, lost))
        elif tried is not None:
            _name_realms_tried(rows, tried, steps)
            _mark_unreached_named_realms(rows, tried)
        results.extend(rows)

    return results
