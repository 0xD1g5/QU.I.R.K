"""Pinned-IP HTTP adapter for QUIRK — Phase 123 SSRF-05 / D-03.

Provides PinnedIPAdapter, a requests.HTTPAdapter subclass that connects to a
pre-resolved IP address while keeping the original hostname for TLS and HTTP.
This closes the TOCTOU / DNS-rebinding window on the requests/httpx path: the
caller resolves once via validate_external_url (which returns resolved_ip),
then mounts this adapter on the session so the connect-time DNS lookup never
re-resolves the hostname to a different (attacker-controlled) address.

Usage::

    result = validate_external_url(url, allow_internal=allow_internal)
    if not result.ok:
        raise ValueError(result.reason)
    session = requests.Session()
    if result.resolved_ip:
        session.mount(url, PinnedIPAdapter(result.resolved_ip))
    resp = session.get(url, timeout=10)

Note on SNI and certificate verification (Phase 266-02): the netloc is
rewritten to the pinned IP at send time, so urllib3 opens the TCP connection
to that IP and never resolves the name. The original hostname is carried on
the PreparedRequest and handed to urllib3 as ``server_hostname`` (TLS SNI)
and, when verification is on, ``assert_hostname`` (the certificate is checked
against the original name, not the pinned IP). ``verify=False`` callers get
SNI for the original name and no new verification. Before 266-02 SNI and the
hostname check followed the pinned IP, so every pinned request to a server
whose certificate carries only a DNS SAN failed CERTIFICATE_VERIFY_FAILED.

Host header: requests does not set ``Host`` at prepare time; http.client
derives it from the connection host, which after the rewrite is the pinned IP
(measured in 266-02: the server saw ``127.0.0.1:<port>``). ``send`` therefore
sets ``Host`` to the original host[:port] for the wire unless the caller set
one, so HTTP virtual hosting works, and removes it again after the send so a
redirect copy of the request cannot carry it to another origin.

Public surface:
    PinnedIPAdapter(pinned_ip: str)
"""
from __future__ import annotations

import ipaddress
from urllib.parse import urlparse, urlunparse

from requests.adapters import HTTPAdapter

# Per-request attribute carrying the original hostname (never adapter state:
# one adapter may serve concurrent requests).
_TLS_HOSTNAME_ATTR = "_quirk_tls_hostname"


class PinnedIPAdapter(HTTPAdapter):
    """HTTPAdapter that connects to *pinned_ip* but speaks to the original host.

    The original URL is rewritten at send time to replace the netloc with the
    pre-resolved IP. The original hostname is used for TLS SNI, certificate
    hostname verification and the ``Host`` header.

    Args:
        pinned_ip: The numeric IP address string (IPv4 or IPv6) returned by
            validate_external_url's resolved_ip field.
    """

    def __init__(self, pinned_ip: str, *args, **kwargs):
        self._pinned_ip = pinned_ip
        super().__init__(*args, **kwargs)

    def send(self, request, **kwargs):
        parsed = urlparse(request.url)
        port = parsed.port
        original_host = parsed.hostname
        injected_host = False
        if original_host and getattr(request, _TLS_HOSTNAME_ATTR, None) is None:
            setattr(request, _TLS_HOSTNAME_ATTR, original_host)
            if "Host" not in request.headers:
                host_value = f"[{original_host}]" if ":" in original_host else original_host
                request.headers["Host"] = f"{host_value}:{port}" if port else host_value
                injected_host = True
        # Build the replacement netloc: [ip]:port or ip:port.
        # IPv6 addresses require bracket notation in URLs.
        try:
            addr = ipaddress.ip_address(self._pinned_ip)
            ip_str = f"[{addr}]" if addr.version == 6 else str(addr)
        except ValueError:
            ip_str = self._pinned_ip
        netloc = f"{ip_str}:{port}" if port else ip_str
        request.url = urlunparse(parsed._replace(netloc=netloc))
        try:
            return super().send(request, **kwargs)
        finally:
            # A redirect re-prepares from this object (resp.request.copy());
            # the injected Host must not follow it to another origin.
            if injected_host:
                request.headers.pop("Host", None)

    def build_connection_pool_key_attributes(self, request, verify, cert=None):
        host_params, pool_kwargs = super().build_connection_pool_key_attributes(
            request, verify, cert
        )
        tls_hostname = getattr(request, _TLS_HOSTNAME_ATTR, None)
        if tls_hostname and host_params.get("scheme") == "https":
            # SNI for the original name; part of the pool key, so pools for
            # different names on the same pinned IP never share a connection.
            pool_kwargs["server_hostname"] = tls_hostname
            if verify is not False:
                pool_kwargs["assert_hostname"] = tls_hostname
        return host_params, pool_kwargs
