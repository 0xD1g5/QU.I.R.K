from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import os
import re
import time
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


def _ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def _now() -> float:
    return time.time()


def cache_dir(output_dir: str) -> str:
    return os.path.join(output_dir, ".cache")


def _write_json(path: str, obj: Any) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)


def _read_json(path: str) -> Any:
    # Phase 72 D-18 / WR-15: corrupt cache file (malformed JSON or invalid
    # UTF-8) returns None instead of raising — caller treats as cache miss.
    # File is intentionally left on disk for forensics (do NOT delete).
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        logger.warning("Cache file %s corrupt — ignoring: %s", path, e)
        return None


def scope_hash(cfg, discovery_mode: str, nmap_extra_args: str = "", ports: Optional[List[int]] = None) -> str:
    t = cfg.targets
    scan = cfg.scan

    # Phase 72 D-19 / WR-16: include connector enable flags in the cache
    # scope hash so toggling enable_email / enable_broker / etc. invalidates
    # the cache. The `_user_set_fields` sidecar (added by D-02 in PLAN 05) is
    # a `frozenset` and not JSON-serializable, so drop it defensively — this
    # is a no-op if D-02 has not landed yet.
    connectors_dict: Dict[str, Any] = {}
    if getattr(cfg, "connectors", None) is not None and dataclasses.is_dataclass(cfg.connectors):
        connectors_dict = dataclasses.asdict(cfg.connectors)
        connectors_dict.pop("_user_set_fields", None)

    parts = {
        "discovery_mode": discovery_mode,
        "fqdns": sorted(t.fqdns or []),
        "cidrs": sorted(t.cidrs or []),
        "include_ips": sorted(t.include_ips or []),
        "exclude_ips": sorted(t.exclude_ips or []),
        "ports": sorted(ports if ports is not None else (scan.ports_tls or [])),
        "include_sni": bool(scan.include_sni),
        "nmap_extra_args": (nmap_extra_args or "").strip(),
        "connectors": connectors_dict,
    }
    raw = json.dumps(parts, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def load_cache(output_dir: str, key: str, ttl_hours: int) -> Optional[Dict[str, Any]]:
    cdir = cache_dir(output_dir)
    path = os.path.join(cdir, f"{key}.json")
    if not os.path.exists(path):
        return None

    obj = _read_json(path)
    if obj is None:
        # Phase 72 D-18: corrupt cache file → treat as cache miss.
        return None
    ts = obj.get("_cached_at", 0)
    age = _now() - float(ts or 0)
    if ttl_hours <= 0:
        # ttl_hours <= 0 means "cache disabled" — never return cached data
        # (D-10 / BLOCK-05). Previously this branch returned obj, which was
        # the opposite of intended semantics.
        return None
    if age <= ttl_hours * 3600:
        return obj
    return None


def save_cache(output_dir: str, key: str, payload: Dict[str, Any]) -> str:
    cdir = cache_dir(output_dir)
    _ensure_dir(cdir)
    payload = dict(payload)
    payload["_cached_at"] = _now()
    path = os.path.join(cdir, f"{key}.json")
    _write_json(path, payload)
    return path


def targets_to_serial(targets: List[Tuple[str, int]]) -> List[Dict[str, Any]]:
    return [{"host": h, "port": int(p)} for h, p in targets]


def serial_to_targets(serial: List[Dict[str, Any]]) -> List[Tuple[str, int]]:
    out: List[Tuple[str, int]] = []
    for item in serial or []:
        h = item.get("host")
        p = item.get("port")
        if h and p is not None:
            out.append((str(h), int(p)))
    return out


def open_ports_to_serial(ports: List["NmapOpenPort"]) -> List[Dict[str, Any]]:
    # Phase 163 D-07: NmapOpenPort is a dataclass, and save_cache's
    # _write_json has no try/except — handing it raw dataclasses raises an
    # uncaught TypeError and kills the scan. Mirrors targets_to_serial.
    return [
        {"host": p.host, "port": int(p.port), "protocol": p.protocol, "service": p.service}
        for p in (ports or [])
    ]


def serial_to_open_ports(serial: List[Dict[str, Any]]) -> List["NmapOpenPort"]:
    # Phase 163 D-07: mirrors serial_to_targets' defensive .get() posture —
    # malformed items are skipped rather than raised on. Function-scoped
    # import keeps quirk/engine/cache.py discovery-agnostic at module scope.
    from quirk.discovery.nmap_parser import NmapOpenPort

    out: List[NmapOpenPort] = []
    for item in serial or []:
        h = item.get("host")
        p = item.get("port")
        proto = item.get("protocol")
        if h and p is not None and proto:
            out.append(NmapOpenPort(host=str(h), port=int(p), protocol=str(proto), service=item.get("service")))
    return out


# Phase 163 / DISC-08 UAT fix: the per-batch discovery cache originally carried
# only `ports`, so the per-host "undetermined" ADVISORY records produced by the
# liveness pre-pass were lost for every batch a resumed scan skipped. That
# understated "Hosts scanned"/"Hosts undetermined" by roughly one batch-size per
# skipped batch and regressed the Phase 145 / DISC-03 / D-04 guarantee that a
# non-responsive host is recorded rather than silently dropped.
#
# These records are plain JSON-safe dicts, not ORM objects: run_scan.py rebuilds
# CryptoEndpoint rows from them on the skip path. Keeping them dict-shaped is
# what lets save_cache's _write_json (which has no try/except) handle them.
_LIVENESS_FIELDS = ("host", "port", "protocol", "scan_error", "scan_error_category")


def liveness_to_serial(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    # Mirrors open_ports_to_serial: project onto a fixed, JSON-safe field set
    # rather than trusting the caller to hand over only primitives.
    return [
        {
            "host": str(r.get("host")),
            "port": int(r.get("port") or 0),
            "protocol": str(r.get("protocol") or "ADVISORY"),
            "scan_error": r.get("scan_error"),
            "scan_error_category": r.get("scan_error_category"),
        }
        for r in (records or [])
        if r.get("host")
    ]


def serial_to_liveness(serial: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    # Mirrors serial_to_open_ports' defensive .get() posture — a malformed item
    # is skipped, never raised on, so a corrupted cache file degrades into a
    # re-probe instead of killing the scan.
    out: List[Dict[str, Any]] = []
    for item in serial or []:
        h = item.get("host")
        if not h:
            continue
        out.append({
            "host": str(h),
            "port": int(item.get("port") or 0),
            "protocol": str(item.get("protocol") or "ADVISORY"),
            "scan_error": item.get("scan_error"),
            "scan_error_category": item.get("scan_error_category"),
        })
    return out


# Phase 277 D-32 (DETECT-15): hosts nmap found alive that have no open port in
# the scanned list. Stored beside the ports of a discovery batch and of the
# whole discovery so a resumed or cached scan names the same hosts in the
# broker notice. Cache files written before this key existed have none, which
# reads as an empty list: no crash, no invented names.
# Review IN-01: \Z, not $ (``$`` also matches before a final newline).
_HOST_NAME_RE = re.compile(r"^[A-Za-z0-9._:%\[\]-]{1,255}\Z")


def hosts_to_serial(hosts: Optional[List[str]]) -> List[str]:
    return [h for h in dict.fromkeys(hosts or []) if isinstance(h, str) and _HOST_NAME_RE.match(h)]


def serial_to_hosts(serial: Any) -> List[str]:
    # Strict reader in the style of serial_to_liveness: anything that is not a
    # list of plausible host names is skipped item by item, never raised on, so
    # a corrupted or hand-edited cache file cannot name an arbitrary string.
    if not isinstance(serial, list):
        return []
    out: List[str] = []
    for item in serial:
        if isinstance(item, str) and _HOST_NAME_RE.match(item) and item not in out:
            out.append(item)
    return out
