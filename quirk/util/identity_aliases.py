"""One-hop host identity aliases for cross-scan finding matching (Phase 249 D-05/D-07).

``remediation_aliases`` in config.yaml maps an OLD host identity to the CURRENT one
(Phase 179 contract: hand-edited, never crashes the scan). This pure, stdlib-only module
validates such a map and applies it exactly one hop.

Rules:
  * IP literals are canonicalised (``2001:DB8::1`` -> ``2001:db8::1``); anything else is
    a hostname, looked up case-insensitively. The mapped VALUE keeps the operator's
    spelling for hostnames, because the current scan's stored host must byte-match it.
  * Self-maps, cycles and chains are dropped with one warning per dropped entry.
  * Nothing here ever raises (T-179-07).
"""

from __future__ import annotations

import ipaddress
from typing import Any, Dict, List, Mapping, Optional, Tuple


def _canon_ip(text: str) -> str:
    try:
        return str(ipaddress.ip_address(text))
    except ValueError:
        return text


def _lookup_key(host: str) -> str:
    """Key form used for matching: canonical IP, else lower-cased hostname."""
    stripped = host.strip()
    try:
        return str(ipaddress.ip_address(stripped))
    except ValueError:
        return stripped.lower()


def _clean(raw: Any) -> Optional[str]:
    if raw is None or isinstance(raw, (dict, list, tuple, set, bytes)):
        return None
    try:
        text = str(raw).strip()
    except Exception:  # noqa: BLE001 - hostile __str__ must not raise
        return None
    return _canon_ip(text) if text else None


def validate_alias_map(raw: Any) -> Tuple[Dict[str, str], List[str]]:
    """Return ``(usable_map, warnings)``; one warning per dropped entry."""
    warnings: List[str] = []
    if not isinstance(raw, Mapping):
        return {}, warnings

    entries: Dict[str, Tuple[str, str]] = {}  # lookup key -> (key, value)
    for k, v in raw.items():
        key, value = _clean(k), _clean(v)
        if key is None or value is None:
            continue
        entries[_lookup_key(key)] = (key, value)

    usable: Dict[str, str] = {}
    for lk, (key, value) in entries.items():
        vk = _lookup_key(value)
        if vk == lk:
            warnings.append(f"remediation_aliases: '{key}' maps to itself; entry ignored")
            continue
        # Cycle: walking from the key returns to it (bounded by map size).
        seen = {lk}
        cur = vk
        cyclic = False
        for _ in range(len(entries) + 1):
            if cur == lk:
                cyclic = True
                break
            if cur in seen or cur not in entries:
                break
            seen.add(cur)
            cur = _lookup_key(entries[cur][1])
        if cyclic:
            warnings.append(
                f"remediation_aliases: '{key}' -> '{value}' is part of a cycle; entry ignored"
            )
            continue
        if vk in entries:
            warnings.append(
                f"remediation_aliases: '{key}' -> '{value}' ignored because '{value}' "
                "is itself an alias key (chains are not followed)"
            )
            continue
        usable[key] = value
    return usable, warnings


def alias_host(host: Any, aliases: Optional[Mapping[str, str]]) -> Any:
    """Apply the alias map to ``host`` exactly once; unknown hosts pass through."""
    if not aliases or not isinstance(host, str):
        return host
    try:
        target = _lookup_key(host)
        for k, v in aliases.items():
            if isinstance(k, str) and isinstance(v, str) and _lookup_key(k) == target:
                return v
    except Exception:  # noqa: BLE001
        return host
    return host
