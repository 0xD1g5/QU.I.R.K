"""Phase 275 (COMPARE-03): the endpoint-change rule behind ``GET /api/compare``.

A change is reported only when both scans observed the same service (host, port,
protocol, segment) and the observed values differ. "Not observed" is never a
change: a failed handshake, an empty or "Unknown" value, or a port only one scan
covered says nothing about posture.

``tls_version``, ``cipher_suite`` and ``cert_pubkey_alg`` are generic columns
that several scanners reuse (an HTTP row keeps its banner in ``tls_version``, a
container row a package version, a JWT row its signing algorithm). ``_COMPARED``
is therefore an allowlist of the protocols whose columns mean what the reason
text says. S/MIME, AD CS and code-signing rows are left out because they are one
row per weak certificate at the directory server's address: a different set of
rows is a different population, not a changed service. Compare's Findings tab
covers everything left out.

A scan reads the cipher suite and certificate through sslyze or, when that
fails, a stdlib handshake. The two name suites differently, pick a different one
and can be served a different certificate, so those two values are compared only
between rows read the same way (``sslyze_fallback``).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, Iterable, List, Set, Tuple

from quirk.cbom.builder import MOTION_PLAINTEXT_PROTOCOLS, TLS_FAMILY_PROTOCOLS
from quirk.engine.findings_evaluator import is_starttls_not_offered_row
from quirk.util.tls_rows import is_post_handshake_failure, is_pqc_probe_row
from quirk.util.weak_crypto import is_rsa_key_alg

_ATTRS = ("tls_version", "cipher_suite", "cert_pubkey_alg")
_ENGINE_DEPENDENT = frozenset({"cipher_suite", "cert_pubkey_alg"})

_TLS: FrozenSet[str] = frozenset(p.upper() for p in TLS_FAMILY_PROTOCOLS)

_COMPARED: Dict[str, Tuple[str, ...]] = {
    **{p: _ATTRS for p in _TLS},
    # Cloud rows have one host per resource (ARN, key id, bucket). Load
    # balancers and distributions store the minimum TLS version.
    "AWS": ("tls_version", "cert_pubkey_alg"),
    "AZURE": ("tls_version", "cert_pubkey_alg"),
    "GCP": ("cert_pubkey_alg",),
}

_Slot = Tuple[int, str]  # (port, segment)
_Value = Tuple[int, str, str, str, bool]  # (port, segment, protocol, attr, fallback)


@dataclass
class _Host:
    values: Dict[_Value, Set[str]] = field(default_factory=dict)
    negotiated: Set[_Slot] = field(default_factory=set)
    tls_seen: Set[_Slot] = field(default_factory=set)
    plaintext: Set[_Slot] = field(default_factory=set)


def _is_plaintext(ep: Any, protocol: str) -> bool:
    """The row shows the service answering without TLS."""
    if ep.scan_error:
        return False
    if protocol == "HTTP":
        # Many TLS ports answer a plain HTTP request with a 400.
        return " 400" not in (ep.tls_version or "")
    return protocol in MOTION_PLAINTEXT_PROTOCOLS or is_starttls_not_offered_row(ep)


def _index(rows: Iterable[Any]) -> Dict[str, _Host]:
    hosts: Dict[str, _Host] = {}
    for ep in rows:
        if not ep.host:
            continue
        host = hosts.setdefault(ep.host, _Host())
        protocol = (ep.protocol or "").upper()
        slot = (ep.port or 0, ep.segment or "")
        if _is_plaintext(ep, protocol):
            host.plaintext.add(slot)
        elif protocol in _TLS:
            # Failed rows too: a failed TLS row is still a TLS service.
            host.tls_seen.add(slot)
        if protocol not in _COMPARED or is_pqc_probe_row(ep):
            continue
        if ep.scan_error and not is_post_handshake_failure(ep):
            continue
        for attr in _COMPARED[protocol]:
            value = getattr(ep, attr)
            if not value or value == "Unknown":
                continue
            if attr == "cert_pubkey_alg" and is_rsa_key_alg(value):
                # Phase 277 D-25: RSA and RSA-PSS are one value. A rescan that
                # now names an id-RSASSA-PSS key RSA-PSS is the same key, not a
                # change; RSA to ECDSA is still reported.
                value = "RSA"
            fallback = attr in _ENGINE_DEPENDENT and bool(ep.sslyze_fallback)
            host.values.setdefault((*slot, protocol, attr, fallback), set()).add(value)
            if attr == "tls_version" and protocol in _TLS:
                host.negotiated.add(slot)
    return hosts


def changed_endpoint_reasons(
    rows_a: Iterable[Any], rows_b: Iterable[Any]
) -> List[Tuple[str, str]]:
    """``(host, reason)`` for every host whose posture differs, sorted by host."""
    hosts_a, hosts_b = _index(rows_a), _index(rows_b)
    out: List[Tuple[str, str]] = []
    for name in sorted(hosts_a.keys() & hosts_b.keys()):
        a, b = hosts_a[name], hosts_b[name]
        by_port: Dict[int, Set[str]] = {}
        lost = (a.negotiated & (b.plaintext - b.tls_seen)) | (
            b.negotiated & (a.plaintext - a.tls_seen))
        for port, _segment in lost:
            by_port.setdefault(port, set()).add("TLS in one scan, plaintext in the other")
        for key in a.values.keys() & b.values.keys():
            if a.values[key] != b.values[key]:
                by_port.setdefault(key[0], set()).add(f"{key[3]} changed")
        if by_port:
            out.append((name, "; ".join(
                (f"port {port}: " if port else "") + ", ".join(
                    sorted(by_port[port], key=_reason_order))
                for port in sorted(by_port)
            )))
    return out


def _reason_order(reason: str) -> int:
    attr = reason.split(" ", 1)[0]
    return _ATTRS.index(attr) if attr in _ATTRS else -1
