"""URL allowlist validator for QUIRK — Phase 57 / CR-04, CR-06; Phase 120 SSRF cluster fix.

Decision enforcement:
  D-01 (Phase 57): shared validator used by SAML scanner (CR-04) and broker mgmt API (CR-06).
  D-03 (Phase 57): ValidationResult shape (ok, reason, redacted_preview).
  D-08 (Phase 57): redacted_preview strips control chars, truncates to 32 chars.

Phase 120 hardening (SP-01 / AC-01 / AC-02 / CD-01 / CD-02):
  - Use ``socket.getaddrinfo(host, None, family=AF_UNSPEC)`` so IPv6-only / dual-stack
    hosts are checked against the IPv6 blocklist (loopback, link-local, ULA). The old
    the previous ``gethost*``-based resolver was IPv4-only and silently allowed
    IPv6 AAAA bypasses.
  - Iterate EVERY address returned by getaddrinfo; if any single address is blocked,
    the URL is rejected. (Previously only the first resolved address was checked.)
  - On ``socket.gaierror`` / ``OSError`` / ``UnicodeError`` we now fail-CLOSED
    (``RC_DNS_FAILURE``). The previous implementation fail-OPENED, allowing the
    caller's downstream HTTP client to perform the dangerous resolution itself.
  - Metadata HOSTNAME aliases (``metadata.google.internal``, ``metadata``,
    ``metadata.goog``) are matched BEFORE DNS resolution and cannot be bypassed by
    ``allow_internal=True``.

Residual risk — TOCTOU / DNS rebinding (accepted, Phase 120 T-120-04):
  This validator resolves the host once; the downstream HTTP client (httpx / requests)
  re-resolves at connect time, opening a TOCTOU window where a malicious authoritative
  nameserver could return a public IP to this resolver and a blocked IP to the connect
  resolver. Acceptable for QUIRK's on-prem deployment threat model. The defense-in-depth
  fix is "resolve-then-connect-to-IP with explicit SNI"; that is deferred to a future
  phase. See SECURITY.md for the formal acceptance.

  CWE-367 (TOCTOU — Time-of-check Time-of-use Race Condition) — ACCEPTED RISK (AUDIT-09):
  The gap between validate_external_url's resolution check and the downstream connect is
  formally acknowledged here and accepted for the following reasons:
    (1) On-prem threat model: QUIRK targets operator-controlled networks; the operator
        administers both the network and the set of scan targets, reducing DNS-rebind
        attack surface compared to a multi-tenant SaaS deployment.
    (2) Phase 123 SSRF-05 (PinnedIPAdapter): only the callers listed below pin their
        connection to the validated address (``ValidationResult.resolved_ip``), which
        closes the requests TOCTOU window for them. The list is checked against the
        source by tests/test_url_allowlist_ssrf.py, so it cannot drift silently.
        Pinned callers:
          quirk/scanner/rest_fuzzer.py
        Every other ``validate_external_url`` caller connects by hostname and re-resolves
        at connect time, so it is NOT pinned and carries the residual risk in (1):
        Not pinned:
          quirk/scanner/openapi_scanner.py
          quirk/scanner/saml_scanner.py
          quirk/scanner/jwt_scanner.py
          quirk/cli/sensor_cmd.py
          quirk/notify/channels/webhook.py
          quirk/notify/channels/slack.py
          quirk/siem/transport.py
          quirk/ticketing/jira.py
          quirk/ticketing/servicenow.py
    (3) smtplib compensating control: the SMTP notification path is operator-configured
        and protected by TLS certificate verification, which provides a compensating
        control against connect-time redirect to an attacker-controlled host.
  No logic change — this comment documents the accepted-risk posture only.

Public surface:
  validate_external_url(url, *, allow_internal=False) -> ValidationResult
"""
from __future__ import annotations

import ipaddress
import re
import socket
from dataclasses import dataclass
from typing import Final
from urllib.parse import urlparse


# ---------------------------------------------------------------------------
# ValidationResult
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ValidationResult:
    """Frozen result returned by validation functions.

    Attributes:
        ok: True when the input passed all checks.
        reason: Empty string when ok=True; a reason-code constant otherwise.
        redacted_preview: Empty string when ok=True; a <= 32-char, control-char-
            stripped preview of the rejected input otherwise.
        resolved_ip: The validated IP the caller should connect to (the first
            resolved address, or the IP literal). Empty string on rejection.
            Callers pin to this to close the DNS-rebinding TOCTOU window (SSRF-05).
    """

    ok: bool
    reason: str            # "" when ok=True; reason-code constant otherwise
    redacted_preview: str  # "" when ok=True; <=32-char preview otherwise
    resolved_ip: str = ""  # validated IP for caller pinning (SSRF-05); "" on reject


# ---------------------------------------------------------------------------
# Reason-code constants (D-03 — fixed enum, NOT free-form strings)
# ---------------------------------------------------------------------------

RC_INTERNAL_IP: Final[str] = "internal_ip"
RC_LOOPBACK: Final[str] = "loopback"
RC_LINK_LOCAL: Final[str] = "link_local"
RC_METADATA_SERVICE_IP: Final[str] = "metadata_service_ip"
RC_SCHEME_PREFIX: Final[str] = "scheme_prefix"
RC_DNS_FAILURE: Final[str] = "dns_failure"  # Phase 120: fail-closed on resolver error
RC_CONSOLE_ENDPOINT: Final[str] = "console_endpoint"  # SSRF-04 / D-01: reflective self-SSRF onto the console's own bind addr:port


# ---------------------------------------------------------------------------
# Internal constants
# ---------------------------------------------------------------------------

# Cloud metadata service IPs — always blocked, even with allow_internal=True
# (per CR-04 threat model: cloud SSRF cred-theft chain).
_METADATA_IPS: frozenset[ipaddress.IPv4Address | ipaddress.IPv6Address] = frozenset({
    ipaddress.ip_address("169.254.169.254"),  # AWS / Azure IMDS, GCP
    ipaddress.ip_address("fd00:ec2::254"),    # AWS IMDS IPv6
    ipaddress.ip_address("100.100.100.200"),  # Alibaba Cloud ECS instance metadata: https://www.alibabacloud.com/help/en/ecs/user-guide/view-instance-metadata
    # 270 review WR-03: container / pod credential endpoints.
    ipaddress.ip_address("169.254.170.2"),    # AWS ECS task metadata / credentials
    ipaddress.ip_address("169.254.170.23"),   # AWS EKS Pod Identity agent
    ipaddress.ip_address("fd00:ec2::23"),     # AWS EKS Pod Identity agent IPv6
    ipaddress.ip_address("192.0.0.192"),      # OCI legacy instance metadata
})

# 270 review WR-03: AWS reserves fd00:ec2::/32 for its link-scoped services
# (IMDS, DNS, NTP, Pod Identity). Every address in it is treated as metadata.
_METADATA_NETS: Final = (ipaddress.ip_network("fd00:ec2::/32"),)

# RFC 6052 well-known NAT64 prefix; the low 32 bits carry an IPv4 address.
_NAT64_WKP: Final = ipaddress.ip_network("64:ff9b::/96")
# RFC 8215 local-use NAT64 prefix. Operators carve /48../96 sub-prefixes out
# of it, so the IPv4 address sits at any RFC 6052 section 2.2 position.
_NAT64_LOCAL: Final = ipaddress.ip_network("64:ff9b:1::/48")
# IPv4-compatible (::/96, deprecated by RFC 4291) and IPv4-translated
# (::ffff:0:0:0/96, RFC 2765) forms carry the IPv4 address in the low 32 bits.
_V4_COMPATIBLE: Final = ipaddress.ip_network("::/96")
_V4_TRANSLATED: Final = ipaddress.ip_network("::ffff:0:0:0/96")
# RFC 6052 section 2.2 layouts: (prefix length, [(first bit, bit count), ...])
# of the IPv4 address inside the 128-bit value; bits 64-71 are the u octet.
_RFC6052_LAYOUTS: Final = (
    (48, ((48, 16), (72, 16))),
    (56, ((56, 8), (72, 24))),
    (64, ((72, 32),)),
    (96, ((96, 32),)),
)

# Cloud metadata service HOSTNAME aliases (Phase 120 SP-01).
# Matched BEFORE DNS resolution so a hostile DNS can't return a non-metadata IP
# and still serve the GCP metadata API (which honours Host: metadata.google.internal).
_METADATA_HOSTS: Final[frozenset[str]] = frozenset({
    "metadata.google.internal",
    "metadata",
    "metadata.goog",
})

# Only http and https are safe fetch schemes; everything else is rejected.
_ALLOWED_SCHEMES: frozenset[str] = frozenset({"http", "https"})

# Pattern for stripping ASCII control characters (D-08).
_CTRL_RE: re.Pattern[str] = re.compile(r"[\x00-\x1f\x7f]")


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _redact_url_preview(raw: str, max_len: int = 32) -> str:
    """Strip control characters AND credential-bearing URL components from *raw*.

    Phase 172 D-03: a preview built by truncation alone only hides secrets that
    happen to fall past the truncation window — the genuine disclosure risk in a
    URL is credentials in userinfo (``http://user:pass@host``) and tokens in a
    query string, not the hostname (which is the value the operator themselves
    supplied and is required for the message to be actionable).

    Behaviour:
      1. Strip ASCII control characters (``_CTRL_RE``, D-08) — unchanged from the
         prior implementation; this defends against terminal-escape injection.
      2. Parse with ``urlparse`` and drop userinfo, query and fragment. Reassemble
         scheme + host (+ port if present) + path.
      3. Truncate the result to *max_len* chars.

    D-03 deliberately does NOT redact the host — see Phase 172 CONTEXT.md D-03/D-04.

    If *raw* is not URL-shaped (no scheme, or unparseable), this falls back to a
    userinfo-stripped truncation rather than raising, because several
    ``validate_external_url`` rejection branches feed it deliberately malformed
    values.

    Phase 172 CR-01: the fallback must be at least as safe as the success path,
    never less — malformed input is exactly when an attacker-influenced URL
    arrives. Two shapes defeat ``urlparse``-based component stripping outright
    (userinfo with an empty/missing host, e.g. ``http://user:pass@/x``; and
    userinfo with an out-of-range port, e.g. ``http://user:pass@host:99999/x``,
    where reading ``.port`` raises). Both used to fall through to the raw
    control-stripped string, leaking credentials verbatim. A cheap regex strip
    of any ``//...@`` userinfo-looking prefix is therefore applied to *every*
    return path, including both fallback branches, BEFORE any parsing is
    attempted — so a malformed URL that defeats ``urlparse`` still cannot leak
    credentials.

    Args:
        raw: The raw input string (expected to be URL-shaped).
        max_len: Maximum length of the returned string (default 32 per D-08).

    Returns:
        A sanitised, credential-stripped, truncated preview of *raw*.
    """
    cleaned = _CTRL_RE.sub("", raw)
    # Fail-closed pre-pass: strip anything that looks like "//userinfo@" before
    # any parsing is attempted, so every return path below — success or
    # fallback — is guaranteed userinfo-free. Non-greedy up to the first '/'
    # or '@' after the authority-marking "//" covers both malformed shapes
    # named in CR-01 (empty host, invalid port) without depending on urlparse
    # succeeding at all.
    cleaned_no_userinfo = re.sub(r"//[^/@]*@", "//", cleaned)
    try:
        parsed = urlparse(cleaned_no_userinfo)
        if not parsed.scheme or not parsed.hostname:
            # Not URL-shaped (e.g. a bare malformed string) — fall back to a
            # userinfo-stripped truncation rather than mangling non-URL input.
            return cleaned_no_userinfo[:max_len]
        netloc = parsed.hostname
        if parsed.port is not None:
            netloc = f"{netloc}:{parsed.port}"
        rebuilt = f"{parsed.scheme}://{netloc}{parsed.path}"
    except (ValueError, AttributeError):
        return cleaned_no_userinfo[:max_len]
    return rebuilt[:max_len]


def _strip_zone_id(addr: str) -> str:
    """Strip IPv6 zone-id suffix (e.g. ``fe80::1%eth0`` → ``fe80::1``).

    ``ipaddress.ip_address`` rejects zone-id-suffixed strings, but
    ``getaddrinfo`` can return them for scoped IPv6 addresses.
    """
    pct = addr.find("%")
    return addr[:pct] if pct >= 0 else addr


def _get_console_endpoint() -> tuple[str | None, int | None]:
    """Return the dashboard/console's own bind ``(host, port)`` for self-SSRF blocking.

    Sourced from the ``QUIRK_SERVE_HOST`` / ``QUIRK_SERVE_PORT`` env vars that
    ``quirk/dashboard/server.py`` sets when it starts serving (SSRF-04 / D-02).
    Returns ``(None, None)`` — a graceful no-op — when either var is unset or the
    port is non-integer, so standalone CLI scans and the chaos lab's loopback
    targets are unaffected when no console is running.
    """
    import os

    host = os.environ.get("QUIRK_SERVE_HOST", "").strip()
    port_raw = os.environ.get("QUIRK_SERVE_PORT", "").strip()
    if not host or not port_raw:
        return (None, None)
    try:
        return (host, int(port_raw))
    except ValueError:
        return (None, None)


def _is_local_address(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """True when *ip* is assigned to this host: a UDP socket can be opened on it.

    No DNS and nothing is sent; the OS refuses the request for an address it
    does not own. Any other error is treated as "not local".
    """
    family = socket.AF_INET6 if ip.version == 6 else socket.AF_INET
    try:
        sock = socket.socket(family, socket.SOCK_DGRAM)
    except OSError:
        return False
    try:
        sock.bind((str(ip), 0))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def _bits(value: int, first: int, count: int) -> int:
    return (value >> (128 - first - count)) & ((1 << count) - 1)


def _embedded_ipv4s(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> list[ipaddress.IPv4Address]:
    """Return every IPv4 address an IPv6 address may carry.

    Covers IPv4-mapped (``::ffff:a.b.c.d``), IPv4-compatible (``::a.b.c.d``),
    IPv4-translated (``::ffff:0:a.b.c.d``), 6to4 (``2002::/16``), Teredo
    (server and client), the NAT64 well-known prefix (``64:ff9b::/96``) and
    the NAT64 local-use prefix (``64:ff9b:1::/48``, every RFC 6052 layout).
    Computed explicitly rather than via the stdlib's property delegation,
    which varies by patch release.
    """
    if not isinstance(ip, ipaddress.IPv6Address):
        return []
    value = int(ip)
    out: list[ipaddress.IPv4Address] = []
    if ip.ipv4_mapped is not None:
        out.append(ip.ipv4_mapped)
    if ip.sixtofour is not None:
        out.append(ip.sixtofour)
    if ip.teredo is not None:
        out.extend(ip.teredo)
    if ip in _NAT64_WKP or ip in _V4_TRANSLATED:
        out.append(ipaddress.IPv4Address(value & 0xFFFFFFFF))
    if ip in _V4_COMPATIBLE and value > 1:
        out.append(ipaddress.IPv4Address(value & 0xFFFFFFFF))
    if ip in _NAT64_LOCAL:
        for _plen, parts in _RFC6052_LAYOUTS:
            v4 = 0
            for first, count in parts:
                v4 = (v4 << count) | _bits(value, first, count)
            out.append(ipaddress.IPv4Address(v4))
    return list(dict.fromkeys(out))


def _classify_ip(
    ip: ipaddress.IPv4Address | ipaddress.IPv6Address,
    url: str,
    *,
    allow_internal: bool,
    url_port: int | None = None,
) -> ValidationResult | None:
    """Apply the IP-class blocklist to one address.

    Returns a rejecting ``ValidationResult`` on hit, or ``None`` on pass-through.
    Metadata IPs and the console's own endpoint are ALWAYS rejected —
    ``allow_internal`` cannot bypass them.
    """
    # The checks below look at the address itself and at any IPv4 address it
    # carries; a hit on any candidate rejects. The raw address is never replaced.
    candidates = [ip, *_embedded_ipv4s(ip)]

    # Metadata — always blocked.
    if any(
        c in _METADATA_IPS or any(c in net for net in _METADATA_NETS)
        for c in candidates
    ):
        return ValidationResult(False, RC_METADATA_SERVICE_IP, _redact_url_preview(url))

    # Console self-SSRF — always blocked (SSRF-04 / D-01), BEFORE the
    # allow_internal early-return. Blocks ONLY the console's own addr:port, not
    # loopback in general, so the chaos lab's --allow-internal-targets loopback
    # scanning keeps working. Cheap short-circuit on port before any resolution.
    console_host, console_port = _get_console_endpoint()
    if console_host is not None and url_port is not None and url_port == console_port:
        try:
            console_ips = {
                ipaddress.ip_address(_strip_zone_id(entry[4][0]))
                for entry in socket.getaddrinfo(console_host, None, family=socket.AF_UNSPEC)
                if entry[4] and isinstance(entry[4][0], str)
            }
        except (socket.gaierror, OSError, UnicodeError, ValueError):
            console_ips = set()
        try:
            console_ips.add(ipaddress.ip_address(console_host))
        except ValueError:
            pass
        if any(c.is_unspecified for c in console_ips):
            # An all-address console: every local address counts as its own.
            hit = any(
                c.is_loopback or c.is_unspecified or c.is_link_local
                or c in console_ips or _is_local_address(c)
                for c in candidates
            )
        else:
            # The unspecified address reaches this host whatever the console's
            # own address is.
            hit = any(c in console_ips or c.is_unspecified for c in candidates)
        if hit:
            # Mirrors the metadata block's no-log, redacted-return style.
            return ValidationResult(False, RC_CONSOLE_ENDPOINT, _redact_url_preview(url))

    # 270 review WR-03: link-local (169.254.0.0/16, fe80::/10, and their
    # IPv4-mapped forms via ``candidates``) hosts cloud credential and metadata
    # services beyond the named IPs above, so allow_internal does not admit it.
    # With allow_internal=False the same RC_LINK_LOCAL rejection runs below.
    if allow_internal and any(c.is_link_local for c in candidates):
        return ValidationResult(False, RC_LINK_LOCAL, _redact_url_preview(url))

    # allow_internal suppresses loopback / private / reserved only.
    if allow_internal:
        return None

    if any(c.is_loopback for c in candidates):
        return ValidationResult(False, RC_LOOPBACK, _redact_url_preview(url))
    if any(c.is_link_local for c in candidates):
        return ValidationResult(False, RC_LINK_LOCAL, _redact_url_preview(url))
    if any(c.is_private or c.is_reserved for c in candidates):
        return ValidationResult(False, RC_INTERNAL_IP, _redact_url_preview(url))
    return None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def validate_external_url(url: str, *, allow_internal: bool = False) -> ValidationResult:
    """Validate *url* is safe to fetch externally (CR-04 / CR-06; Phase 120 SSRF).

    Rejects:
    - Non-http/https schemes (``file://``, ``gopher://``, etc.) → RC_SCHEME_PREFIX.
    - Metadata HOSTNAME aliases (``metadata.google.internal`` and family) →
      RC_METADATA_SERVICE_IP. Matched before DNS, even with ``allow_internal=True``.
    - Cloud metadata service IPs (``169.254.169.254``, ``fd00:ec2::/32``, the
      ECS/EKS credential endpoints, OCI ``192.0.0.192``, Alibaba) →
      RC_METADATA_SERVICE_IP — **always**, even when ``allow_internal=True``.
    - RFC1918 / private / reserved IPs → RC_INTERNAL_IP (unless ``allow_internal``).
    - Loopback addresses (``127.0.0.1``, ``::1``) → RC_LOOPBACK (unless ``allow_internal``).
    - Link-local addresses (IPv4 ``169.254.x.x`` non-metadata, IPv6 ``fe80::/10``) →
      RC_LINK_LOCAL — always, even when ``allow_internal=True`` (270 review WR-03).
    - DNS resolution failure → RC_DNS_FAILURE (fail-closed; Phase 120 AC-02).

    Hostname targets (non-IP) are resolved via ``socket.getaddrinfo(host, None,
    family=AF_UNSPEC)`` and EVERY returned address is checked against the blocklist.
    Any single blocked address rejects the URL.

    Args:
        url: The URL string to validate.
        allow_internal: If True, RFC1918, loopback and reserved addresses are
            accepted. Metadata-service IPs, metadata hostnames and link-local
            addresses are ALWAYS rejected regardless.

    Returns:
        ``ValidationResult(ok=True, reason="", redacted_preview="")`` on success.
        ``ValidationResult(ok=False, reason=<reason_code>, redacted_preview=<snippet>)``
        on rejection.
    """
    parsed = urlparse(url)

    # 1. Scheme check — must be http or https.
    if parsed.scheme not in _ALLOWED_SCHEMES:
        return ValidationResult(False, RC_SCHEME_PREFIX, _redact_url_preview(url))

    host = (parsed.hostname or "").lower()

    # 2. Metadata hostname alias gate — runs BEFORE resolution. Cannot be bypassed
    # by allow_internal because cloud metadata APIs honour Host: header even when
    # the IP looks innocuous (a hostile resolver can answer the alias with a
    # non-metadata IP while the metadata service still serves the alias).
    if host in _METADATA_HOSTS:
        return ValidationResult(False, RC_METADATA_SERVICE_IP, _redact_url_preview(url))

    # 3. Build the address set to check.
    addresses: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    try:
        addresses.append(ipaddress.ip_address(host))
    except ValueError:
        # Hostname — resolve. AF_UNSPEC covers both A and AAAA records.
        try:
            results = socket.getaddrinfo(host, None, family=socket.AF_UNSPEC)
        except (socket.gaierror, OSError, UnicodeError):
            # Phase 120 AC-02: fail-CLOSED on resolver error. Previously fail-open.
            return ValidationResult(False, RC_DNS_FAILURE, _redact_url_preview(url))

        for entry in results:
            sockaddr = entry[4] if len(entry) >= 5 else None
            if not sockaddr:
                continue
            raw_ip = sockaddr[0]
            if not isinstance(raw_ip, str):
                continue
            try:
                addresses.append(ipaddress.ip_address(_strip_zone_id(raw_ip)))
            except ValueError:
                # Defensive: an unparseable address from the resolver is itself a
                # red flag. Treat as fail-closed.
                return ValidationResult(False, RC_DNS_FAILURE, _redact_url_preview(url))

        if not addresses:
            # getaddrinfo returned an empty list — treat as resolver failure.
            return ValidationResult(False, RC_DNS_FAILURE, _redact_url_preview(url))

    # 4. Apply blocklist to EVERY resolved address. Any single hit rejects.
    # url_port (scheme default when absent) feeds the console self-SSRF check.
    # Phase 172 CR-02: ``.port`` raises ValueError for a syntactically present
    # but out-of-range port literal (e.g. ``:99999``). Reading it unguarded
    # turned a handled rejection into an unhandled crash with a raw traceback
    # on the same class of malformed, attacker-controlled URL that CR-01
    # fixes redaction for. Map it to the same coded rejection path instead.
    try:
        url_port = parsed.port if parsed.port is not None else (
            443 if parsed.scheme == "https" else 80
        )
    except ValueError:
        return ValidationResult(False, RC_SCHEME_PREFIX, _redact_url_preview(url))
    for ip in addresses:
        rejection = _classify_ip(
            ip, url, allow_internal=allow_internal, url_port=url_port
        )
        if rejection is not None:
            return rejection

    # SSRF-05: return the validated IP so callers pin to it (close DNS-rebind TOCTOU).
    first_ip = str(addresses[0]) if addresses else ""
    return ValidationResult(True, "", "", resolved_ip=first_ip)
