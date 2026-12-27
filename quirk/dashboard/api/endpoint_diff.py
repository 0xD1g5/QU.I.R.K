"""Phase 275 (HIST-06): the endpoint-change rule behind ``GET /api/compare``.

A change is reported only when both scans observed the same service (host, port,
protocol) and the observed values differ. "Not observed" is never a change: a
failed handshake, an empty column, or a port only one scan covered says nothing
about posture.

``tls_version``, ``cipher_suite`` and ``cert_pubkey_alg`` are generic columns
that several scanners reuse (an HTTP row keeps its banner in ``tls_version``, a
container row a package version, a JWT row its signing algorithm). ``_COMPARED``
is therefore an allowlist of the protocols whose columns mean what the reason
text says. Differences in everything else show in Compare's Findings tab.
"""
from __future__ import annotations

from typing import Any, Dict, FrozenSet, Iterable, List, Set, Tuple

from quirk.cbom.builder import MOTION_PLAINTEXT_PROTOCOLS, TLS_FAMILY_PROTOCOLS

_ATTRS = ("tls_version", "cipher_suite", "cert_pubkey_alg")

_TLS: FrozenSet[str] = frozenset(p.upper() for p in TLS_FAMILY_PROTOCOLS)
_PLAINTEXT: FrozenSet[str] = MOTION_PLAINTEXT_PROTOCOLS | {"HTTP"}

_COMPARED: Dict[str, Tuple[str, ...]] = {
    **{p: _ATTRS for p in _TLS},
    # Cloud load balancers and distributions store the minimum TLS version.
    "AWS": ("tls_version", "cert_pubkey_alg"),
    "AZURE": ("tls_version", "cert_pubkey_alg"),
    "GCP": ("cert_pubkey_alg",),
    "ADCS": ("cert_pubkey_alg",),
    "SMIME": ("cert_pubkey_alg",),
    "CODE_SIGNING": ("cert_pubkey_alg",),
}

# The PQC probe adds a second TLS row whose cipher_suite is a key-exchange
# group. Whether it exists depends on the scanning host's OpenSSL.
_PQC_PROBE_MARKER = "pqc-hybrid-detected"

_Service = Tuple[int, str]


def _index(rows: Iterable[Any]) -> Tuple[
    Dict[str, Dict[_Service, Dict[str, Set[str]]]],
    Dict[str, Dict[int, Set[str]]],
]:
    """(observed values, protocols seen) by host.

    Protocols seen include failed rows, so a failed TLS row still counts as a TLS
    service and never reads as "plaintext only". Observed values do not.
    """
    observed: Dict[str, Dict[_Service, Dict[str, Set[str]]]] = {}
    seen: Dict[str, Dict[int, Set[str]]] = {}
    for ep in rows:
        if not ep.host:
            continue
        port = ep.port or 0
        protocol = (ep.protocol or "").upper()
        seen.setdefault(ep.host, {}).setdefault(port, set()).add(protocol)
        services = observed.setdefault(ep.host, {})
        if ep.scan_error is not None or protocol not in _COMPARED:
            continue
        if (ep.service_detail or "").startswith(_PQC_PROBE_MARKER):
            continue
        values = services.setdefault((port, protocol), {})
        for attr in _COMPARED[protocol]:
            value = getattr(ep, attr)
            if value:
                values.setdefault(attr, set()).add(value)
    return observed, seen


def _negotiated_tls(services: Dict[_Service, Dict[str, Set[str]]], port: int) -> bool:
    return any(
        p == port and protocol in _TLS and "tls_version" in values
        for (p, protocol), values in services.items()
    )


def _plaintext_only(protocols: Set[str]) -> bool:
    return bool(protocols & _PLAINTEXT) and not protocols & _TLS


def changed_endpoint_reasons(
    rows_a: Iterable[Any], rows_b: Iterable[Any]
) -> List[Tuple[str, str]]:
    """``(host, reason)`` for every host whose posture differs, sorted by host."""
    obs_a, seen_a = _index(rows_a)
    obs_b, seen_b = _index(rows_b)
    out: List[Tuple[str, str]] = []
    for host in sorted(obs_a.keys() & obs_b.keys()):
        by_port: Dict[int, List[str]] = {}

        def _add(port: int, reason: str) -> None:
            reasons = by_port.setdefault(port, [])
            if reason not in reasons:
                reasons.append(reason)

        for port in seen_a[host].keys() & seen_b[host].keys():
            if (
                _negotiated_tls(obs_a[host], port) and _plaintext_only(seen_b[host][port])
            ) or (
                _negotiated_tls(obs_b[host], port) and _plaintext_only(seen_a[host][port])
            ):
                _add(port, "TLS in one scan, plaintext in the other")
        for service in sorted(obs_a[host].keys() & obs_b[host].keys()):
            values_a, values_b = obs_a[host][service], obs_b[host][service]
            for attr in _ATTRS:
                va, vb = values_a.get(attr), values_b.get(attr)
                if va and vb and va != vb:
                    _add(service[0], f"{attr} changed")
        if by_port:
            out.append((host, "; ".join(
                (f"port {port}: " if port else "") + ", ".join(by_port[port])
                for port in sorted(by_port)
            )))
    return out
