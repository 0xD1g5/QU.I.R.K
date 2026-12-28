import hashlib
import json
import socket
import ssl
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import List, Tuple, Optional, Callable

from cryptography import x509
from cryptography.hazmat.primitives.asymmetric import rsa, ec, ed25519, ed448
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from cryptography.hazmat.backends import default_backend

from quirk.models import CryptoEndpoint
from quirk.logging_util import Logger
from quirk.scanner.tls_capabilities import enumerate_tls_capabilities
from quirk.util.safe_exc import safe_str
from quirk.util.weak_crypto import (  # Phase 77 D-05 — closes scanners-protocol/IN-05
    is_pfs_cipher,
    is_weak_cipher_classification,
)

# ---------------------------------------------------------------------------
# sslyze optional import
# ---------------------------------------------------------------------------
_SSLYZE_IMPORT_ERROR: Optional[ImportError] = None
try:
    from sslyze import (
        Scanner as SslyzeScanner,
        ServerScanRequest,
        ServerNetworkLocation,
        ScanCommand,
        ServerNetworkConfiguration,
        ScanCommandAttemptStatusEnum,
        ServerScanStatusEnum,
    )
    import sslyze as _sslyze_module
    SSLYZE_AVAILABLE = True
except ImportError as _exc:
    SSLYZE_AVAILABLE = False
    _SSLYZE_IMPORT_ERROR = _exc  # Phase 246 review WR-02: classified below

from quirk.scanner.sslyze_compat import (
    FALLBACK_ERROR,
    FALLBACK_NO_CONNECTIVITY,
    FALLBACK_API_ERROR,
    classify_sslyze_import_error,
    SslyzeOutcome,
    classify_sslyze_exception,
    extract_groups,
    groups_scan_command,
)

# Warn once per process when sslyze is absent
_sslyze_warned = False
# Phase 246 code review WR-02: an sslyze that is installed but fails to
# import is api_error (marker + once-per-scan warning), not a silent
# "unavailable".
_SSLYZE_IMPORT_REASON, _SSLYZE_IMPORT_EXC_TYPE = classify_sslyze_import_error(
    _SSLYZE_IMPORT_ERROR
)


# ---------------------------------------------------------------------------
# Phase 255 CLASS-03 (D-13/D-14): algorithm names by AlgorithmIdentifier OID
# ---------------------------------------------------------------------------
# Source: NIST CSOR algorithm registration, sigAlgs arc { nistAlgorithms 3 }
# (re-read 2026-12-06), RFC 9881 (ML-DSA in X.509), RFC 9909 (SLH-DSA in
# X.509). Only registry-confirmed OIDs are listed; anything else stays
# unnamed rather than guessed.
_SIGALGS_ARC = "2.16.840.1.101.3.4.3."
_PQC_SIG_OIDS = {
    _SIGALGS_ARC + "17": "ML-DSA-44",
    _SIGALGS_ARC + "18": "ML-DSA-65",
    _SIGALGS_ARC + "19": "ML-DSA-87",
    _SIGALGS_ARC + "20": "SLH-DSA-SHA2-128s",
    _SIGALGS_ARC + "21": "SLH-DSA-SHA2-128f",
    _SIGALGS_ARC + "22": "SLH-DSA-SHA2-192s",
    _SIGALGS_ARC + "23": "SLH-DSA-SHA2-192f",
    _SIGALGS_ARC + "24": "SLH-DSA-SHA2-256s",
    _SIGALGS_ARC + "25": "SLH-DSA-SHA2-256f",
    _SIGALGS_ARC + "26": "SLH-DSA-SHAKE-128s",
    _SIGALGS_ARC + "27": "SLH-DSA-SHAKE-128f",
    _SIGALGS_ARC + "28": "SLH-DSA-SHAKE-192s",
    _SIGALGS_ARC + "29": "SLH-DSA-SHAKE-192f",
    _SIGALGS_ARC + "30": "SLH-DSA-SHAKE-256s",
    _SIGALGS_ARC + "31": "SLH-DSA-SHAKE-256f",
    _SIGALGS_ARC + "32": "HashML-DSA-44",
    _SIGALGS_ARC + "33": "HashML-DSA-65",
    _SIGALGS_ARC + "34": "HashML-DSA-87",
    _SIGALGS_ARC + "35": "HashSLH-DSA-SHA2-128s",
    _SIGALGS_ARC + "36": "HashSLH-DSA-SHA2-128f",
    _SIGALGS_ARC + "37": "HashSLH-DSA-SHA2-192s",
    _SIGALGS_ARC + "38": "HashSLH-DSA-SHA2-192f",
    _SIGALGS_ARC + "39": "HashSLH-DSA-SHA2-256s",
    _SIGALGS_ARC + "40": "HashSLH-DSA-SHA2-256f",
    _SIGALGS_ARC + "41": "HashSLH-DSA-SHAKE-128s",
    _SIGALGS_ARC + "42": "HashSLH-DSA-SHAKE-128f",
    _SIGALGS_ARC + "43": "HashSLH-DSA-SHAKE-192s",
    _SIGALGS_ARC + "44": "HashSLH-DSA-SHAKE-192f",
    _SIGALGS_ARC + "45": "HashSLH-DSA-SHAKE-256s",
    _SIGALGS_ARC + "46": "HashSLH-DSA-SHAKE-256f",
}
# One AlgorithmIdentifier OID names both the key and the signature for these
# algorithms (RFC 9881 / RFC 9909), so the key table is the same table.
_PQC_KEY_OIDS = _PQC_SIG_OIDS
# Signatures with no separate hash, or a hash `cryptography` does not support.
# md2/md4 keep the hash-name shape so is_weak_signature_hash() fires.
_SIG_OID_NAMES = {
    "1.2.840.113549.1.1.2": "md2",      # md2WithRSAEncryption
    "1.2.840.113549.1.1.3": "md4",      # md4WithRSAEncryption
    "1.3.101.112": "Ed25519",           # RFC 8410
    "1.3.101.113": "Ed448",             # RFC 8410
    **_PQC_SIG_OIDS,
}


def _pubkey_info(pubkey):
    if isinstance(pubkey, rsa.RSAPublicKey):
        return ("RSA", pubkey.key_size)
    if isinstance(pubkey, ec.EllipticCurvePublicKey):
        return ("ECDSA", pubkey.key_size)
    if isinstance(pubkey, ed25519.Ed25519PublicKey):
        return ("Ed25519", 256)
    if isinstance(pubkey, ed448.Ed448PublicKey):
        return ("Ed448", 456)
    return ("Unknown", None)


def _spki_sha256(cert) -> Optional[str]:
    """Phase 191 SPKI-01: SHA-256 hex digest of a leaf certificate's
    DER-encoded subject public key info block (RFC 7469 pin-sha256
    convention).

    The DER + SubjectPublicKeyInfo serialization below is mandatory and
    non-negotiable: any other encoding/format combination produces a
    valid-looking but wrong digest that would not detect key reuse across
    certificate/key-type boundaries.

    Returns None (rather than raising) for exotic key types that reject
    this serialization — T-191-01: never abort the scan over a
    fingerprinting failure.
    """
    try:
        spki_der = cert.public_key().public_bytes(
            Encoding.DER, PublicFormat.SubjectPublicKeyInfo
        )
        return hashlib.sha256(spki_der).hexdigest()
    except Exception:
        pass
    # Phase 255 D-15: keys `cryptography` cannot serialise (ML-DSA on 46,
    # SLH-DSA on 50) -- read the SPKI DER straight out of the TBS bytes.
    try:
        spki_der = _spki_der_from_tbs(cert.tbs_certificate_bytes)
    except Exception:
        return None
    if spki_der is None:
        return None
    return hashlib.sha256(spki_der).hexdigest()


def _tlv(buf: bytes, off: int) -> Tuple[int, int, int]:
    """Phase 255 D-15: read one DER TLV at ``off``.

    Returns (tag, value_start, value_end). Raises ValueError on anything it
    will not walk: truncation, the high-tag-number form, an indefinite or
    over-4-byte length, or a value running past the buffer (T-255-13).
    """
    if off + 2 > len(buf):
        raise ValueError("truncated")
    tag = buf[off]
    if tag & 0x1F == 0x1F:
        raise ValueError("high-tag-number form")
    first = buf[off + 1]
    off += 2
    if first < 0x80:
        length = first
    else:
        n = first & 0x7F
        if n == 0 or n > 4 or off + n > len(buf):
            raise ValueError("bad length")
        length = int.from_bytes(buf[off:off + n], "big")
        off += n
    end = off + length
    if end > len(buf):
        raise ValueError("truncated value")
    return tag, off, end


def _spki_der_from_tbs(tbs) -> Optional[bytes]:
    """Phase 255 D-15: the SubjectPublicKeyInfo DER inside a TBSCertificate.

    TBSCertificate ::= SEQUENCE { [0] version OPTIONAL, serialNumber,
    signature, issuer, validity, subject, subjectPublicKeyInfo, ... }.
    Returns None for anything that is not well-formed DER of that shape,
    including non-bytes input (MagicMock leaves in tests). Never raises.
    """
    if not isinstance(tbs, (bytes, bytearray)):
        return None
    try:
        tag, start, end = _tlv(tbs, 0)
        if tag != 0x30:
            return None
        off = start
        tag, _, e = _tlv(tbs, off)
        if tag == 0xA0:  # [0] EXPLICIT version
            off = e
        for _ in range(5):  # serial, signature, issuer, validity, subject
            _, _, off = _tlv(tbs, off)
        tag, _, e = _tlv(tbs, off)
        if tag != 0x30 or e > end:
            return None
        return bytes(tbs[off:e])
    except (ValueError, IndexError):
        return None


def _eku_oids(cert) -> Optional[str]:
    """Phase 230 DETECT-01: comma-separated dotted EKU OIDs of a leaf certificate.

    Returns None when the certificate has no ExtendedKeyUsage extension, or when
    the extension cannot be parsed. Same never-raise contract as
    ``_spki_sha256`` (T-191-01): a malformed extension must never abort the
    sslyze path or turn the fallback row into a scan_error.
    """
    try:
        ext = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage)
        oids = ",".join(o.dotted_string for o in ext.value)
        return oids or None
    except x509.ExtensionNotFound:
        return None
    except Exception:
        return None


def _extract_sans(cert: x509.Certificate) -> str:
    try:
        ext = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName)
        names = ext.value.get_values_for_type(x509.DNSName)
        ips = [str(i) for i in ext.value.get_values_for_type(x509.IPAddress)]
        return ",".join(names + ips)
    except Exception:
        return ""


def _oid_dotted(cert, attr: str) -> Optional[str]:
    """The dotted string of ``cert.<attr>`` (an ObjectIdentifier), or None.

    Only a real ``str`` is returned: a MagicMock leaf auto-vivifies every
    attribute, and its repr must never be recorded as an algorithm.
    """
    try:
        dotted = getattr(cert, attr).dotted_string
    except Exception:
        return None
    return dotted if isinstance(dotted, str) else None


# id-RSASSA-PSS (RFC 4055): the SubjectPublicKeyInfo algorithm of a key that may
# only be used with RSASSA-PSS. ``cryptography`` hands back an ``RSAPublicKey``
# for it, so the key object cannot tell it from rsaEncryption (1.2.840.113549.1.1.1).
_OID_RSASSA_PSS = "1.2.840.113549.1.1.10"


def _spki_algorithm_oid(spki) -> Optional[str]:
    """Phase 277 D-12: the dotted algorithm OID inside a SubjectPublicKeyInfo DER.

    SubjectPublicKeyInfo ::= SEQUENCE { AlgorithmIdentifier SEQUENCE { OID, ... },
    BIT STRING }. Returns None for anything that is not that shape. Never raises.
    """
    if not isinstance(spki, (bytes, bytearray)):
        return None
    try:
        tag, start, _end = _tlv(spki, 0)
        if tag != 0x30:
            return None
        tag, start, _end = _tlv(spki, start)  # AlgorithmIdentifier
        if tag != 0x30:
            return None
        tag, start, end = _tlv(spki, start)  # its OID
        if tag != 0x06 or end <= start:
            return None
        arcs: List[int] = []
        value = 0
        for byte in spki[start:end]:
            value = (value << 7) | (byte & 0x7F)
            if not byte & 0x80:
                arcs.append(value)
                value = 0
        if not arcs or spki[end - 1] & 0x80:
            return None
        first = min(arcs[0] // 40, 2)
        return ".".join(str(n) for n in (first, arcs[0] - 40 * first, *arcs[1:]))
    except (ValueError, IndexError):
        return None


def _key_algorithm_oid(cert) -> Optional[str]:
    """Phase 277 D-12: the dotted OID of the certificate's public-key algorithm.

    ``Certificate.public_key_algorithm_oid`` answers on every ``cryptography``
    this project allows (44 to 50); a build without it is read from the
    certificate's own TBS bytes instead of silently keeping the RSA label. A
    MagicMock leaf answers None on both routes (only a real ``str`` or real
    bytes count).
    """
    dotted = _oid_dotted(cert, "public_key_algorithm_oid")
    if dotted:
        return dotted
    try:
        return _spki_algorithm_oid(_spki_der_from_tbs(cert.tbs_certificate_bytes))
    except Exception:
        return None


def _relabel_rsa_pss(cert, alg):
    """Phase 277 D-12/D-33: ``RSA-PSS`` for an id-RSASSA-PSS key, else ``alg``.

    Applied by the TLS, email and broker scanners right after their own key call.
    It changes exactly one thing: an ``RSA`` answer for a certificate whose key
    OID is id-RSASSA-PSS becomes ``RSA-PSS``. Every other name (ECDSA, Ed25519,
    Unknown, an unreadable key) comes back untouched, and a PSS *signature* on a
    plain RSA key stays ``RSA`` because the key OID is rsaEncryption. Never raises.
    """
    if alg == "RSA" and _key_algorithm_oid(cert) == _OID_RSASSA_PSS:
        return "RSA-PSS"
    return alg


def _leaf_key_info(cert) -> Tuple[str, Optional[int]]:
    """Phase 255 D-13: (algorithm, size) of a leaf's public key.

    The key class answers first. When ``public_key()`` raises (no key class in
    the installed ``cryptography``) or the class is not one QU.I.R.K. knows,
    the key's AlgorithmIdentifier OID names it, with size None (the security
    category is in the name). An OID outside the table stays ("Unknown", None).
    """
    try:
        alg, size = _pubkey_info(cert.public_key())
        alg = _relabel_rsa_pss(cert, alg)  # Phase 277 D-12
    except Exception:
        alg, size = "Unknown", None
    if alg != "Unknown":
        return alg, size
    name = _PQC_KEY_OIDS.get(_oid_dotted(cert, "public_key_algorithm_oid") or "")
    if name:
        return name, None
    return "Unknown", None


def _leaf_sig_alg(cert) -> Optional[str]:
    """Phase 255 D-14: the leaf's signature algorithm as recorded in cert_sig_alg.

    The hash name (``sha256``, ``sha1``, ...) when ``signature_hash_algorithm``
    names one; otherwise the signature OID table (md2, md4, Ed25519, Ed448, the
    PQC names); otherwise the dotted OID itself. None only when even the OID
    cannot be read. Never the literal "unknown", never raises.
    """
    try:
        hash_alg = cert.signature_hash_algorithm
    except Exception:
        hash_alg = None
    if hash_alg is not None:
        name = getattr(hash_alg, "name", None)
        if isinstance(name, str) and name:
            return name
    dotted = _oid_dotted(cert, "signature_algorithm_oid")
    if dotted is None:
        return None
    return _SIG_OID_NAMES.get(dotted, dotted)


def _record_leaf_cert(ep: CryptoEndpoint, cert) -> None:
    """Phase 255 D-12: record a leaf certificate's fields on ``ep``.

    Shared by the sslyze path and the stdlib-ssl fallback. Order: subject,
    issuer, SANs, not_before/not_after, EKU, then the key, the signature and
    the SPKI fingerprint. Every read is guarded on its own, so one field the
    installed ``cryptography`` cannot parse (an ML-DSA key, an MD2 signature)
    leaves every other field recorded.

    Contract: never raises and never sets ``scan_error`` (T-191-01,
    T-255-15). A certificate the scanner cannot fully describe is still a
    certificate the scan observed.
    """
    try:
        ep.cert_subject = cert.subject.rfc4514_string()
    except Exception:
        pass
    try:
        ep.cert_issuer = cert.issuer.rfc4514_string()
    except Exception:
        pass
    ep.cert_sans = _extract_sans(cert)
    # Date handling: use the *_utc variants when available.
    try:
        if hasattr(cert, "not_valid_before_utc") and hasattr(cert, "not_valid_after_utc"):
            nb = cert.not_valid_before_utc
            na = cert.not_valid_after_utc
        else:
            nb = cert.not_valid_before
            na = cert.not_valid_after
        ep.cert_not_before = nb.replace(tzinfo=None)
        ep.cert_not_after = na.replace(tzinfo=None)
    except Exception:
        pass
    ep.cert_eku_oids = _eku_oids(cert)

    try:
        alg, size = _leaf_key_info(cert)
    except Exception:
        alg, size = "Unknown", None
    ep.cert_pubkey_alg = alg
    ep.cert_pubkey_size = size

    try:
        ep.cert_sig_alg = _leaf_sig_alg(cert)
    except Exception:
        pass

    try:
        ep.cert_spki_fingerprint = _spki_sha256(cert)
    except Exception:
        ep.cert_spki_fingerprint = None


def _categorize_tls_error(e: Exception) -> str:
    msg = str(e)
    if isinstance(e, ConnectionRefusedError):
        return "CONNECTION_REFUSED"
    if isinstance(e, TimeoutError):
        return "TIMEOUT"
    if "WRONG_VERSION_NUMBER" in msg or "wrong version number" in msg:
        return "NOT_TLS_ON_PORT"
    if "UNKNOWN_PROTOCOL" in msg or "unknown protocol" in msg:
        return "NOT_TLS_ON_PORT"
    if "certificate required" in msg.lower():
        return "MTLS_REQUIRED"
    if "handshake failure" in msg.lower():
        if "certificate" in msg.lower():
            return "MTLS_REQUIRED"
        return "TLS_HANDSHAKE_FAILED"
    if "certificate verify failed" in msg.lower():
        return "CERT_VERIFY_FAILED"
    if "reset by peer" in msg.lower():
        return "RESET_BY_PEER"
    return "TLS_ERROR"


def _as_csv(items: List[str]) -> str:
    return ",".join([x for x in items if x])


# ---------------------------------------------------------------------------
# Phase 238 DETECT-06: post-handshake mTLS probe (D-13)
# ---------------------------------------------------------------------------

# HTTP statuses a server uses to reject a client that sent no certificate.
# 400 / 495 / 496: nginx (``ssl_verify_client on``; 495 "SSL Certificate
# Error", 496 "SSL Certificate Required" are nginx-internal codes usually
# rewritten to 400). 403: IIS 403.7 and generic proxies.
_MTLS_HTTP_STATUSES = frozenset({400, 403, 495, 496})

# Closed list of "client certificate missing" texts (lowercase). A response
# counts only when its status is in _MTLS_HTTP_STATUSES AND it contains one of
# these, so a wrong or missing phrase can only ever cause a false negative.
_MTLS_HTTP_PHRASES = (
    # nginx 400 / 496 page body ("400 No required SSL certificate was sent").
    "no required ssl certificate was sent",
    # nginx 496 reason phrase and common proxy texts ("SSL Certificate Required").
    "ssl certificate required",
    # Generic gateway / application text ("Client certificate required").
    "client certificate required",
    # IIS 403.7 page ("The page you are attempting to access requires your
    # browser to have a Secure Sockets Layer (SSL) client certificate ...").
    "requires your browser to have a secure sockets layer (ssl) client certificate",
)

_MTLS_PROBE_READ_CAP = 8192

# D-39: how long the probe listens before sending anything. A TLS 1.3
# ``certificate required`` alert arrives unprompted inside this window, and a
# server-speaks-first service (SMTP/IMAP/POP3/FTP/XMPP/IRC banner) answers in it.
_MTLS_PROBE_LISTEN_SECONDS = 0.5

# D-39: well-known implicit-TLS ports whose service is not HTTP. The probe never
# sends ``GET /`` to these unless ALPN negotiated an HTTP protocol, so mail,
# directory and other services never see protocol-inappropriate bytes.
_NON_HTTP_TLS_PORTS = frozenset({
    465,   # SMTPS / submissions
    563,   # NNTPS
    636,   # LDAPS
    853,   # DNS over TLS
    989,   # FTPS data
    990,   # FTPS control
    992,   # telnet over TLS
    993,   # IMAPS
    994,   # IRC over TLS (legacy)
    995,   # POP3S
    3269,  # LDAPS global catalog
    5061,  # SIP over TLS
    5223,  # XMPP over TLS (legacy)
    5671,  # AMQPS
    6514,  # syslog over TLS
    6697,  # IRC over TLS
    8883,  # MQTT over TLS
})

# ALPN protocols that mean "this connection speaks HTTP". Only http/1.1 is
# offered, so a server never selects h2 and then receives HTTP/1.1 bytes.
_HTTP_ALPN = frozenset({"http/1.1", "h2"})


def _probe_host_header(host: str, port: int) -> bytes:
    """D-39 (WR-02): the probe's Host header value.

    IPv6 literals are bracketed (a zone id is percent-encoded per RFC 6874),
    ``:port`` is appended when the port is not 443, and a hostname is
    IDNA-encoded. A name the IDNA codec rejects falls back to its ASCII part.
    """
    import ipaddress

    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        addr = None
    if addr is not None:
        text = f"[{host.replace('%', '%25')}]" if addr.version == 6 else host
        value = text.encode("ascii", errors="ignore")
    else:
        try:
            value = host.encode("idna")
        except UnicodeError:
            value = host.encode("ascii", errors="ignore")
    if int(port) != 443:
        value += b":" + str(int(port)).encode("ascii")
    return value


def _post_handshake_mtls_probe(
    host: str,
    port: int,
    timeout: int,
    include_sni: bool,
) -> Optional[str]:
    """Phase 238 D-13, narrowed by D-39: look for an mTLS rejection after the handshake.

    TLS 1.3 servers that require a client certificate complete the handshake and
    reject the client afterwards, so the rejection is only visible on the first
    read. The probe:

    1. listens for ``_MTLS_PROBE_LISTEN_SECONDS`` without sending anything. An
       ``ssl.SSLError`` that ``_categorize_tls_error`` maps to ``MTLS_REQUIRED``
       (the TLS 1.3 ``certificate required`` alert) returns ``"MTLS_REQUIRED"``;
       any server-sent bytes (a banner) or a closed connection returns None;
    2. only then sends one ``GET /`` request, and only when the port is not in
       ``_NON_HTTP_TLS_PORTS`` or ALPN negotiated an HTTP protocol, and returns
       ``"MTLS_REQUIRED"`` when the server answers with an alert as above, or a
       status in ``_MTLS_HTTP_STATUSES`` whose response contains a phrase from
       ``_MTLS_HTTP_PHRASES``.

    Otherwise returns None. Never raises, never retries, reads at most 8 KiB
    with a read timeout of ``min(timeout, 3)`` seconds. The caller only ever
    sets ``tls_blocker_reason`` from the result, never ``scan_error`` (D-14).
    """
    try:
        if "\r" in host or "\n" in host:
            return None
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        try:
            ctx.set_alpn_protocols(["http/1.1"])
        except (NotImplementedError, ssl.SSLError):
            pass

        is_ip = False
        try:
            import ipaddress
            ipaddress.ip_address(host)
            is_ip = True
        except Exception:
            is_ip = False
        server_hostname = host if (include_sni and not is_ip) else None

        data = b""
        with socket.create_connection((host, port), timeout=timeout) as sock:
            try:
                with ctx.wrap_socket(sock, server_hostname=server_hostname) as ssock:
                    # Step 1 (D-39): listen first, send nothing.
                    ssock.settimeout(min(float(timeout), _MTLS_PROBE_LISTEN_SECONDS))
                    try:
                        unprompted = ssock.recv(_MTLS_PROBE_READ_CAP)
                    except ssl.SSLError:
                        raise
                    except (socket.timeout, TimeoutError):
                        unprompted = None
                    if unprompted is not None:
                        # A banner, or the server closed the connection.
                        return None

                    # Step 2 (D-39): GET only to HTTP-shaped services.
                    alpn = None
                    try:
                        alpn = ssock.selected_alpn_protocol()
                    except Exception:
                        alpn = None
                    if int(port) in _NON_HTTP_TLS_PORTS and alpn not in _HTTP_ALPN:
                        return None

                    ssock.settimeout(min(timeout, 3))
                    ssock.sendall(
                        b"GET / HTTP/1.1\r\nHost: "
                        + _probe_host_header(host, port)
                        + b"\r\nConnection: close\r\n\r\n"
                    )
                    while len(data) < _MTLS_PROBE_READ_CAP:
                        chunk = ssock.recv(_MTLS_PROBE_READ_CAP - len(data))
                        if not chunk:
                            break
                        data += chunk
            except ssl.SSLError as e:
                if _categorize_tls_error(e) == "MTLS_REQUIRED":
                    return "MTLS_REQUIRED"
                if not data:
                    return None
            except OSError:
                # Read timeout or reset after a partial response (a server that
                # ignores "Connection: close"): judge whatever was received.
                if not data:
                    return None

        first_line = data.split(b"\r\n", 1)[0].decode("latin-1")
        parts = first_line.split()
        if len(parts) < 2 or not parts[0].startswith("HTTP/"):
            return None
        try:
            status = int(parts[1])
        except ValueError:
            return None
        if status not in _MTLS_HTTP_STATUSES:
            return None
        text = data.decode("latin-1").lower()
        if any(phrase in text for phrase in _MTLS_HTTP_PHRASES):
            return "MTLS_REQUIRED"
        return None
    except Exception:
        return None


# ---------------------------------------------------------------------------
# sslyze primary scanner
# ---------------------------------------------------------------------------

# Protocol label map: scan_result attribute → (display_name, version_priority)
# Higher priority = more preferred; used to pick ep.tls_version
_PROTO_MAP = [
    ("tls_1_3_cipher_suites", "TLSv1.3", 4),
    ("tls_1_2_cipher_suites", "TLSv1.2", 3),
    ("tls_1_1_cipher_suites", "TLSv1.1", 2),
    ("tls_1_0_cipher_suites", "TLSv1", 1),
    ("ssl_3_0_cipher_suites", "SSLv3", 0),
    ("ssl_2_0_cipher_suites", "SSLv2", -1),
]


def _scan_one_sslyze(
    host: str,
    port: int,
    timeout: int,
    include_sni: bool,
    logger: Optional[Logger] = None,
    *,
    outcome: Optional[SslyzeOutcome] = None,
) -> Optional[CryptoEndpoint]:
    """
    Attempt TLS scan using sslyze.  Returns a populated CryptoEndpoint on success,
    or None if sslyze fails/is unavailable (triggers fallback to _scan_one_fallback).
    """
    global _sslyze_warned

    if not SSLYZE_AVAILABLE:
        if not _sslyze_warned:
            if logger:
                logger.v("sslyze failed to import (a core dependency; reinstall quirk-scanner) — falling back to ssl+cryptography scanner")
            _sslyze_warned = True
        if outcome is not None:
            outcome.reason = _SSLYZE_IMPORT_REASON
            outcome.exc_type = _SSLYZE_IMPORT_EXC_TYPE
        return None

    try:
        # Determine SNI hostname
        is_ip = False
        try:
            import ipaddress
            ipaddress.ip_address(host)
            is_ip = True
        except ValueError:
            pass

        # nassl.set_tlsext_host_name requires str, not None (Python 3.14+).
        # For IP targets / include_sni=False, pass host as placeholder; ep.sni_used tracks intent.
        sni_hostname = host if (include_sni and not is_ip) else host

        # D-09: SUPPORTED_GROUPS (sslyze 7) vs ELLIPTIC_CURVES (6.x), by feature.
        groups_cmd, groups_attr = groups_scan_command(ScanCommand)

        scan_request = ServerScanRequest(
            server_location=ServerNetworkLocation(hostname=host, port=port),
            network_configuration=ServerNetworkConfiguration(
                tls_server_name_indication=sni_hostname,
                network_timeout=timeout,
            ),
            scan_commands={
                ScanCommand.CERTIFICATE_INFO,
                ScanCommand.SSL_2_0_CIPHER_SUITES,
                ScanCommand.SSL_3_0_CIPHER_SUITES,
                ScanCommand.TLS_1_0_CIPHER_SUITES,
                ScanCommand.TLS_1_1_CIPHER_SUITES,
                ScanCommand.TLS_1_2_CIPHER_SUITES,
                ScanCommand.TLS_1_3_CIPHER_SUITES,
                groups_cmd,
            },
        )

        # BLOCK-01 / CR-07 (Phase 69, D-05): wrap Scanner lifecycle in
        # try/finally so the sslyze Scanner — which owns an internal nassl
        # thread/process pool released only at GC — is dropped on every exit
        # path, including when get_results() raises mid-scan. sslyze.Scanner
        # exposes no public close()/__exit__ (verified against sslyze 6.2.0):
        # only `del` + gc.collect() reliably releases it.
        scanner = SslyzeScanner(per_server_concurrent_connections_limit=2)
        try:
            scanner.queue_scans([scan_request])
            results = list(scanner.get_results())
        finally:
            try:
                del scanner
            except Exception:
                pass
            import gc
            gc.collect()
        if not results:
            if outcome is not None:
                outcome.reason = FALLBACK_ERROR
            return None

        server_result = results[0]
        if server_result.scan_status != ServerScanStatusEnum.COMPLETED:
            if logger:
                logger.v(f"sslyze ERROR_NO_CONNECTIVITY for {host}:{port} — using fallback")
            if outcome is not None:
                outcome.reason = FALLBACK_NO_CONNECTIVITY
            return None

        scan = server_result.scan_result

        ep = CryptoEndpoint(
            host=host,
            port=port,
            protocol="TLS",
            scanned_at=datetime.now(timezone.utc).replace(tzinfo=None),
            sni_used=bool(include_sni and not is_ip),
        )

        # Phase 238 D-13 signal 1 (and the OPTIONAL probe trigger). Exact
        # equality on a str-checked value only (D-32): a MagicMock result must
        # never look REQUIRED/OPTIONAL and open a real probe socket.
        req = getattr(
            getattr(server_result, "connectivity_result", None),
            "client_auth_requirement",
            None,
        )
        req = getattr(req, "value", req)
        if isinstance(req, str) and req == "REQUIRED":
            ep.tls_blocker_reason = "MTLS_REQUIRED"
        elif isinstance(req, str) and req == "OPTIONAL":
            if _post_handshake_mtls_probe(host, port, timeout, include_sni) == "MTLS_REQUIRED":
                ep.tls_blocker_reason = "MTLS_REQUIRED"

        # ----------------------------------------------------------------
        # Certificate info
        # ----------------------------------------------------------------
        cert_attempt = scan.certificate_info
        if cert_attempt.status == ScanCommandAttemptStatusEnum.COMPLETED:
            deployment = cert_attempt.result.certificate_deployments[0]
            leaf = deployment.received_certificate_chain[0]

            # Phase 255 D-12: one never-raise recorder for both paths.
            _record_leaf_cert(ep, leaf)

            chain_depth = len(deployment.received_certificate_chain)
            chain_verified = deployment.verified_certificate_chain is not None
        else:
            chain_depth = 0
            chain_verified = False

        # Phase 46 TLS-FIND-06: persist chain verification result to column
        ep.chain_verified = chain_verified

        # ----------------------------------------------------------------
        # Cipher suites per protocol
        # ----------------------------------------------------------------
        accepted_by_version: dict = {}
        ssl_versions_with_suites = set()
        legacy_versions_with_suites = set()  # TLS 1.0/1.1

        highest_version: Optional[str] = None
        highest_priority = -999

        all_accepted_ciphers: List[str] = []
        pfs_supported = False
        weak_present = False
        legacy_suites = False

        def _is_legacy_suite(name: str) -> bool:
            upper = name.upper()
            if upper in {"AES128-SHA", "AES256-SHA"}:
                return True
            if "CBC" in upper and not is_pfs_cipher(upper):
                return True
            return False

        for attr, version_label, priority in _PROTO_MAP:
            attempt = getattr(scan, attr, None)
            if attempt is None:
                continue
            if attempt.status != ScanCommandAttemptStatusEnum.COMPLETED:
                continue
            names = [s.cipher_suite.name for s in attempt.result.accepted_cipher_suites]
            if names:
                accepted_by_version[version_label] = names
                all_accepted_ciphers.extend(names)

                if version_label in ("SSLv2", "SSLv3"):
                    ssl_versions_with_suites.add(version_label)
                elif version_label in ("TLSv1", "TLSv1.1"):
                    legacy_versions_with_suites.add(version_label)

                if priority > highest_priority:
                    highest_priority = priority
                    highest_version = version_label

                for cipher_name in names:
                    if is_pfs_cipher(cipher_name):
                        pfs_supported = True
                    if is_weak_cipher_classification(cipher_name):
                        weak_present = True
                    if _is_legacy_suite(cipher_name):
                        legacy_suites = True

        ep.tls_version = highest_version
        ep.cipher_suite = (
            accepted_by_version[highest_version][0] if highest_version else None
        )
        ep.tls_supported_versions = ",".join(
            label for _, label, _ in sorted(_PROTO_MAP, key=lambda x: -x[2])
            if label in accepted_by_version
        )
        ep.tls_supported_ciphers_sample = ",".join(all_accepted_ciphers[:10])
        ep.tls_weak_ciphers_present = bool(ssl_versions_with_suites) or weak_present
        ep.tls_legacy_suites_present = bool(legacy_versions_with_suites) or legacy_suites
        ep.tls_pfs_supported = pfs_supported
        ep.tls_enum_mode = "sslyze"

        # ----------------------------------------------------------------
        # Elliptic curves
        # ----------------------------------------------------------------
        curve_names: List[str] = []
        supported_groups: List[str] = []
        ec_attempt = getattr(scan, groups_attr, None)
        if ec_attempt is not None and ec_attempt.status == ScanCommandAttemptStatusEnum.COMPLETED:
            # Phase 238 D-32: sslyze reports supported_curves=None against a TLS 1.2
            # server that requires a client certificate; guard so the row survives.
            # sslyze 7 reports None lists likewise; extract_groups guards each.
            curve_names, supported_groups = extract_groups(ec_attempt.result, groups_attr)

        # ----------------------------------------------------------------
        # tls_capabilities_json
        # ----------------------------------------------------------------
        # sslyze >=6.3 replaced the module-level `__version__` string constant
        # with a `sslyze/__version__.py` submodule exposing its own nested
        # `__version__` string attribute; sslyze <6.3 kept a plain string.
        # Normalize both shapes so tls_capabilities_json stays JSON-serializable
        # (Phase 149-11 reconciliation: a bare module object here raised
        # `TypeError: Object of type module is not JSON serializable`, silently
        # discarding every sslyze scan result via this function's broad except).
        _raw_sslyze_version = getattr(_sslyze_module, "__version__", "unknown")
        sslyze_version = (
            getattr(_raw_sslyze_version, "__version__", None)
            if not isinstance(_raw_sslyze_version, str)
            else _raw_sslyze_version
        ) or "unknown"
        caps = {
            "source": "sslyze",
            "sslyze_version": sslyze_version,
            "accepted_by_version": accepted_by_version,
            "chain_depth": chain_depth,
            "chain_verified": chain_verified,
            "elliptic_curves": curve_names,
            # D-10: evidence only (incl. post-quantum groups on sslyze 7); no scoring reads it.
            "supported_groups": supported_groups,
        }
        ep.tls_capabilities_json = json.dumps(caps)

        if logger:
            logger.v(
                f"sslyze TLS {host}:{port} version={ep.tls_version} "
                f"versions=[{ep.tls_supported_versions}] weak={ep.tls_weak_ciphers_present} "
                f"pfs={ep.tls_pfs_supported}"
            )

        return ep

    except Exception as e:
        if logger:
            logger.v(f"sslyze exception for {host}:{port}: {e} — using fallback")
        if outcome is not None:
            outcome.reason = classify_sslyze_exception(e)
            outcome.exc_type = type(e).__name__
        return None


# ---------------------------------------------------------------------------
# Fallback scanner (original scan_one, renamed)
# ---------------------------------------------------------------------------

def _scan_one_fallback(
    host: str,
    port: int,
    timeout: int,
    include_sni: bool,
    logger: Optional[Logger] = None,
    tls_enum_mode: str = "fast",
    mtls_probe: bool = True,
) -> CryptoEndpoint:
    ep = CryptoEndpoint(
        host=host,
        port=port,
        protocol="TLS",
        scanned_at=datetime.now(timezone.utc).replace(tzinfo=None),
        sni_used=bool(include_sni),
    )

    # Phase 46 D-01: chain verification pre-pass.
    # CERT_REQUIRED against system trust store. SSLCertVerificationError → False.
    # Any other exception (timeout, connection refused) → None (indeterminate).
    # Per Pitfall 1: network errors must NOT produce false untrusted-CA findings.
    try:
        verify_ctx = ssl.create_default_context()
        verify_ctx.verify_mode = ssl.CERT_REQUIRED
        is_ip_for_verify = False
        try:
            import ipaddress
            ipaddress.ip_address(host)
            is_ip_for_verify = True
        except Exception:
            pass
        verify_hostname = host if (include_sni and not is_ip_for_verify) else None
        # Phase 46 fix: ssl requires server_hostname when check_hostname=True. When
        # we have no hostname to use (SNI off, or host is a literal IP), disable
        # the hostname check so the chain-verification pre-pass can still run —
        # chain validation against the system trust store is independent of the
        # hostname check, and a hostname mismatch is a separate concern from
        # untrusted-CA. Without this, verify_ctx.wrap_socket raises ValueError,
        # which the broad except below would swallow as chain_verified=None,
        # leaving the untrusted-CA branch structurally dead.
        if verify_hostname is None:
            verify_ctx.check_hostname = False
        else:
            verify_ctx.check_hostname = True
        with socket.create_connection((host, port), timeout=timeout) as vsock:
            with verify_ctx.wrap_socket(vsock, server_hostname=verify_hostname) as vssock:
                ep.chain_verified = True
    except ssl.SSLCertVerificationError:
        ep.chain_verified = False
    except Exception:
        ep.chain_verified = None

    try:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE

        with socket.create_connection((host, port), timeout=timeout) as sock:
            # If host is an IP, server_hostname should be None for SNI
            is_ip = False
            try:
                import ipaddress
                ipaddress.ip_address(host)
                is_ip = True
            except Exception:
                is_ip = False

            server_hostname = host if (include_sni and not is_ip) else None

            with ctx.wrap_socket(sock, server_hostname=server_hostname) as ssock:
                ep.tls_version = ssock.version()
                cipher = ssock.cipher()
                ep.cipher_suite = cipher[0] if cipher else None

                der = ssock.getpeercert(binary_form=True)
                cert = x509.load_der_x509_certificate(der, default_backend())

                # Phase 255 D-12: one never-raise recorder for both paths; an
                # ML-DSA key or MD2 signature no longer becomes a scan_error.
                _record_leaf_cert(ep, cert)

        # ==========================
        # TLS capability enumeration
        # ==========================
        # Only run after a successful TLS handshake
        mode = tls_enum_mode if tls_enum_mode in ("fast", "deep") else "fast"
        # Phase 256 D-18: the handshake completed, so a failure here is not a
        # blocker. Record scan_error (format unchanged), leave
        # tls_blocker_reason unset, and return the row with what it observed.
        try:
            caps = enumerate_tls_capabilities(host, port, timeout=max(2, min(timeout, 5)), include_sni=include_sni, mode=mode)
        except Exception as enum_exc:
            enum_cat = _categorize_tls_error(enum_exc)
            ep.scan_error = f"{enum_cat}: {safe_str(enum_exc)}"
            if logger:
                logger.v(f"TLS {host}:{port} {enum_cat} during enumeration ({enum_exc})")
            return ep

        ep.tls_supported_versions = _as_csv(caps.supported_versions)
        ep.tls_supported_ciphers_sample = _as_csv(caps.supported_ciphers_sample)
        ep.tls_weak_ciphers_present = bool(caps.weak_ciphers_present)
        ep.tls_legacy_suites_present = bool(caps.legacy_suites_present)
        ep.tls_pfs_supported = bool(caps.pfs_supported)
        ep.tls_enum_mode = mode
        ep.tls_enum_notes = caps.notes

        if logger:
            logger.v(
                f"TLS {host}:{port} {ep.tls_version} "
                f"versions=[{ep.tls_supported_versions}] weak={ep.tls_weak_ciphers_present} "
                f"legacy={ep.tls_legacy_suites_present} pfs={ep.tls_pfs_supported}"
            )

    except Exception as e:
        cat = _categorize_tls_error(e)
        ep.tls_blocker_reason = cat
        ep.scan_error = f"{cat}: {safe_str(e)}"
        if logger:
            logger.v(f"TLS {host}:{port} {cat} ({e})")

    # Phase 238 D-13: the fallback cannot see a CertificateRequest, so after any
    # successful handshake it probes once for a post-handshake mTLS rejection.
    # Outside the try above, so a probe failure can never become a scan_error
    # (D-14); the probe only ever sets tls_blocker_reason.
    # ``mtls_probe=False`` is the scan_one merge path when sslyze already set
    # MTLS_REQUIRED, so the same target is not probed twice (WR-03).
    if mtls_probe and ep.tls_version and ep.scan_error is None:
        try:
            if _post_handshake_mtls_probe(host, port, timeout, include_sni) == "MTLS_REQUIRED":
                ep.tls_blocker_reason = "MTLS_REQUIRED"
        except Exception:
            pass

    return ep


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def scan_one(
    host: str,
    port: int,
    timeout: int,
    include_sni: bool,
    logger: Optional[Logger] = None,
    tls_enum_mode: str = "fast",
) -> CryptoEndpoint:
    """
    Primary TLS scan entry point.

    Tries sslyze first (if installed).  If sslyze is unavailable or fails for
    this target, falls back to the ssl+cryptography scanner (_scan_one_fallback).
    """
    outcome = SslyzeOutcome()
    if SSLYZE_AVAILABLE:
        # Phase 246 code review WR-03: only the sslyze call is classified as an
        # sslyze API error. The merge below is QUIRK code (plus a fallback
        # call); an error there is not a broken sslyze install.
        ep = None
        try:
            ep = _scan_one_sslyze(host, port, timeout, include_sni, logger, outcome=outcome)
        except Exception as e:
            if logger:
                logger.v(f"sslyze failed for {host}:{port}, falling back: {e}")
            outcome.reason = classify_sslyze_exception(e)
            outcome.exc_type = type(e).__name__
        if ep is not None:
            fb = None
            try:
                # Phase 46 D-01: validation gate — half-populated ep => merge with fallback.
                # If sslyze omitted critical certificate metadata, run the fallback and
                # merge any missing fields (chain_verified included) so the row that
                # reaches the DB is never half-populated.
                if ep.cert_not_after is None or not (ep.cert_subject or "").strip():
                    fb = _scan_one_fallback(
                        host, port, timeout, include_sni, logger, tls_enum_mode,
                        mtls_probe=ep.tls_blocker_reason != "MTLS_REQUIRED",
                    )
                    if ep.cert_not_after is None:
                        ep.cert_not_after = fb.cert_not_after
                    if not (ep.cert_subject or "").strip():
                        ep.cert_subject = fb.cert_subject
                    if not (ep.cert_issuer or "").strip():
                        ep.cert_issuer = fb.cert_issuer
                    # Phase 255 + code review WR-02: merge the key algorithm
                    # and size as one pair, and only when sslyze named no
                    # algorithm. A PQC key has size None by design, so a named
                    # algorithm with no size is a complete record; and a
                    # dual-certificate server can hand the fallback handshake
                    # a different leaf, whose size must not be paired with
                    # sslyze's algorithm.
                    if not ep.cert_pubkey_alg or ep.cert_pubkey_alg == "Unknown":
                        if fb.cert_pubkey_alg and fb.cert_pubkey_alg != "Unknown":
                            ep.cert_pubkey_alg = fb.cert_pubkey_alg
                            ep.cert_pubkey_size = fb.cert_pubkey_size
                        elif not ep.cert_pubkey_alg:
                            ep.cert_pubkey_alg = fb.cert_pubkey_alg
                    if ep.chain_verified is None:
                        ep.chain_verified = fb.chain_verified
                    if ep.cert_eku_oids is None:
                        ep.cert_eku_oids = fb.cert_eku_oids
                    # Phase 238 WR-03: keep the fallback's post-handshake mTLS
                    # verdict (D-13/D-14) when sslyze set no blocker of its own.
                    if (
                        not ep.tls_blocker_reason
                        and fb.scan_error is None
                        and fb.tls_blocker_reason == "MTLS_REQUIRED"
                    ):
                        ep.tls_blocker_reason = "MTLS_REQUIRED"
            except Exception as e:
                # Phase 246 code review WR-05 (review iteration 2): never
                # persist a partly merged row (Phase 46 D-01). When the
                # fallback row exists, discard the half-populated sslyze row
                # and return the full fallback row, marked "error" because
                # sslyze gave no usable result for it. When the fallback call
                # itself raised there is no full row, so the sslyze row is
                # kept unmarked (the built-in check did not produce it). Either
                # way sslyze is not blamed ("Reinstall quirk-scanner") for a
                # QUIRK bug, the fallback is not run a second time, and
                # scan_tls_targets warns ONCE per scan with a count.
                if logger:
                    logger.v(
                        f"internal error merging fallback certificate metadata "
                        f"for {host}:{port}: {e}"
                    )
                row = ep
                if fb is not None:
                    fb.sslyze_fallback = FALLBACK_ERROR
                    # The fallback skipped its own mTLS probe when sslyze had
                    # already found MTLS_REQUIRED; keep that verdict.
                    if (ep.tls_blocker_reason == "MTLS_REQUIRED"
                            and not fb.tls_blocker_reason):
                        fb.tls_blocker_reason = "MTLS_REQUIRED"
                    row = fb
                row._sslyze_merge_exc_type = type(e).__name__  # transient
                return row
            return ep
    else:
        outcome.reason = _SSLYZE_IMPORT_REASON
        outcome.exc_type = _SSLYZE_IMPORT_EXC_TYPE
    fb_ep = _scan_one_fallback(host, port, timeout, include_sni, logger, tls_enum_mode)
    # Phase 246 TLSENG-02 D-12/D-19: persist why the built-in check ran. Own column;
    # never written into tls_capabilities_json.
    fb_ep.sslyze_fallback = outcome.reason or FALLBACK_ERROR
    if fb_ep.sslyze_fallback == FALLBACK_API_ERROR:
        fb_ep._sslyze_exc_type = outcome.exc_type  # transient, not a mapped column
    return fb_ep


def scan_tls_targets(
    cfg,
    targets: List[Tuple[str, int]],
    logger: Optional[Logger] = None,
    progress_cb: Optional[Callable[[int], None]] = None
) -> List[CryptoEndpoint]:
    results: List[CryptoEndpoint] = []

    # default enum mode
    tls_enum_mode = getattr(getattr(cfg, "scan", cfg), "tls_enum_mode", "fast")
    # Phase 41 / D-08: read per-scanner timeout + concurrency from canonical sub-table /
    # dedicated flat field. No more cfg.scan.timeout_seconds / cfg.scan.concurrency mutation.
    if hasattr(cfg.scan, "timeouts"):
        tls_timeout = cfg.scan.timeouts.tls_seconds
    else:
        tls_timeout = cfg.scan.timeout_seconds
    tls_workers = getattr(cfg.scan, "tls_concurrency", cfg.scan.concurrency)
    if logger:
        logger.stamp(f"Starting TLS scans: {len(targets)} targets (workers={tls_workers}, enum={tls_enum_mode})")

    with ThreadPoolExecutor(max_workers=tls_workers) as ex:
        futures = [
            ex.submit(scan_one, host, port, tls_timeout, cfg.scan.include_sni, logger, tls_enum_mode)
            for (host, port) in targets
        ]
        for f in as_completed(futures):
            results.append(f.result())
            if progress_cb:
                progress_cb(1)

    if logger:
        api_errs = [e for e in results if getattr(e, "sslyze_fallback", None) == FALLBACK_API_ERROR]
        if api_errs:
            names = sorted({
                str(getattr(e, "_sslyze_exc_type", None) or "unknown") for e in api_errs
            })
            logger.warning(
                f"sslyze API error on {len(api_errs)} of {len(results)} TLS endpoints "
                f"({', '.join(names)}); they were scanned with the built-in check "
                f"instead. Reinstall quirk-scanner or report this."
            )
        # Phase 246 code review WR-05: QUIRK-side merge errors, once per scan.
        merge_errs = [e for e in results if getattr(e, "_sslyze_merge_exc_type", None)]
        if merge_errs:
            names = sorted({str(e._sslyze_merge_exc_type) for e in merge_errs})
            logger.warning(
                f"Internal error while completing certificate metadata on "
                f"{len(merge_errs)} of {len(results)} TLS endpoints "
                f"({', '.join(names)}); the built-in check's result was used "
                f"where it was available. Please report this."
            )
        ok = len([e for e in results if not e.scan_error])
        logger.stamp(f"TLS scans complete: {ok}/{len(results)} successful")
    return results
