"""Agentless hardware device fingerprinting — Phase 127 (HWCOMPAT-01).

Reads the SSH banner already stored in ``CryptoEndpoint.service_detail`` by
``ssh_scanner.py`` (D-03), probes HTTP management interfaces best-effort (D-04),
matches against ``HARDWARE_MATRIX``, assigns a confidence grade (D-05), and
returns ``List[HardwareDevice]`` — including never-suppressed ``vendor=Unknown``
rows (D-06).

Hardware findings are advisory-only: no counter is added to SCORE_WEIGHTS and
``compute_readiness_score()`` is not modified (D-01).

Phase 127 — HWCOMPAT-01.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import urllib.request
import urllib.error
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, date as _date, timezone
from typing import Callable, Dict, List, Optional, Set

from quirk.models import CryptoEndpoint, HardwareDevice
from quirk.scanner.hardware_meta import HARDWARE_MATRIX
from quirk.logging_util import Logger
from quirk.util.no_redirect import _NoRedirectHandler
from quirk.util.safe_exc import safe_str

_LOG = logging.getLogger(__name__)

# HTTP management probe: candidate ports and paths (D-04)
_HTTP_MGMT_PORTS = (443, 8443, 8080, 80)
_HTTP_MGMT_PATHS = ("/api/system/info", "/mgmt/", "/")

# Read a bounded body slice to avoid consuming large responses (T-127-04)
_BODY_SLICE = 4096

# ---------------------------------------------------------------------------
# Phase 140 BRIDGE-04 D-03: sensor-local /24 gateway pre-check.
#
# Replicates the pairing predicate from the cbom bridge module's
# _detect_crypto_bridges as a SCOPED LOCAL helper — the scanner layer must
# never depend on the cbom layer (cross-layer import direction prohibited,
# RESEARCH Open Question 2). This is
# a pre-filtering optimization only; it makes NO cross-device promotion
# decision (that stays console-side in _confirm_upstream_mitigation, 140-02).
# ---------------------------------------------------------------------------
_BRIDGE_PQC_CAPABLE: frozenset[str] = frozenset({"partial", "supported"})
_BRIDGE_LEGACY_STATUS: frozenset[str] = frozenset({"unsupported", "vendor-silent", "unknown"})

# Bound the stored bridge_evidence_json size before writing (V5 input
# validation) — an oversized/malicious ARP table must not bloat the DB row.
_BRIDGE_EVIDENCE_MAX_BYTES = 8192


def _match_matrix(text: str) -> Optional[dict]:
    """Return the first HARDWARE_MATRIX entry whose model_pattern matches *text*.

    Uses ``re.search`` with ``re.IGNORECASE`` on a bounded string.
    Returns None if no entry matches.
    """
    if not text:
        return None
    for entry in HARDWARE_MATRIX.get("entries", []):
        pattern = entry.get("model_pattern", "")
        if not pattern:
            continue
        try:
            if re.search(pattern, text, re.IGNORECASE):
                return entry
        except re.error:
            # Malformed pattern — skip silently (T-127-04 guard)
            continue
    return None


def _matrix_token(entry: dict, text: str) -> Optional[str]:
    """Return the text *entry*'s model_pattern matched in *text*, or None."""
    pattern = entry.get("model_pattern", "")
    try:
        m = re.search(pattern, text or "", re.IGNORECASE) if pattern else None
    except re.error:
        m = None
    return m.group(0) if m else None


def matrix_pqc(entry: dict, text: str) -> tuple[str, str]:
    """Return ``(pqc_status, confidence)`` for a matched HARDWARE_MATRIX entry.

    Phase 259 D-07: the one rule for the catalog PQC status, used by
    fingerprinting (``_apply_entry``) and the bulk SNMP sweep
    (``apply_matrix_pqc_status``). Pure: reads *entry* and *text* only.

    Confidence per D-05:
    - ``high``   — the matched text contains a digit, or is multi-token /
      hyphenated / underscored (e.g. "Cisco-1.25", "iLO5", "BIG-IP",
      "Palo Alto")
    - ``medium`` — a bare vendor token matched, or nothing matched
    """
    token = _matrix_token(entry, text)
    if token is None:
        confidence = "medium"
    elif re.search(r"\d", token):
        confidence = "high"
    elif len(token.split()) > 1 or "-" in token or "_" in token:
        confidence = "high"
    else:
        confidence = "medium"
    return entry.get("pqc_status", "unknown"), confidence


def _apply_entry(device: HardwareDevice, entry: dict, method: str, body: str = "") -> None:
    """Populate device fields from a matched HARDWARE_MATRIX entry.

    ``pqc_status`` and ``confidence`` come from ``matrix_pqc`` (D-07); this
    function adds vendor, fingerprint_method and the model capture.
    Caller is responsible for setting ``fingerprint_method``.
    """
    device.vendor = entry.get("vendor", "Unknown")
    combined = body if body else (device.raw_banner or "")
    device.pqc_status, device.confidence = matrix_pqc(entry, combined)
    device.fingerprint_method = method

    token = _matrix_token(entry, combined)
    if token is not None:
        # Capture model from matched group when a version token is present
        device.model = token if token != device.vendor else None


def apply_matrix_pqc_status(row, text: Optional[str]) -> bool:
    """Set only ``pqc_status`` and ``confidence`` on *row* from HARDWARE_MATRIX.

    Phase 259 D-07, for the bulk SNMP sweep: the same rule as fingerprinting
    (``matrix_pqc``), but narrow. It acts only when the row's pqc_status is
    None / '' / 'unknown' and the row's vendor equals the matched entry's
    vendor, and never touches vendor, model or fingerprint_method, so a
    banner/HTTP identity is never overridden (Phase 252 D-06, T-259-11).
    Returns True when it set the status.
    """
    if getattr(row, "pqc_status", None) not in (None, "", "unknown"):
        return False
    entry = _match_matrix(text or "")
    if entry is None or getattr(row, "vendor", None) != entry.get("vendor"):
        return False
    row.pqc_status, row.confidence = matrix_pqc(entry, text or "")
    return True


def apply_eol_date(device: HardwareDevice) -> None:
    """Populate ``device.eol_date`` from the curated EOL catalog (D-16).

    Deliberately independent of ``HARDWARE_MATRIX`` — every matrix entry
    hardcodes ``eol_date: None`` (Phase 155-01), so this is the single
    authoritative source for end-of-life dates. ``correlate_eol()`` already
    parses catalog ISO strings into ``datetime.date`` objects; this function
    assigns that value directly with NO local re-parsing of the raw date
    string (RESEARCH.md Pitfall 5 — a stray ``str`` reaching
    ``assign_tier()``'s ``eol_date < _PQC_WINDOW_START`` comparison raises
    ``TypeError``).

    D-18: populating a real pre-2030 ``eol_date`` intentionally flips the
    affected device to "Tier N/A" via the pre-existing Phase 128
    ``assign_tier()`` override — this is expected downstream behavior, not a
    bug introduced here.

    A catalog lookup failure must never break a scan: any exception is
    logged at debug level and ``device.eol_date`` is left as ``None``.
    """
    try:
        from quirk.scanner.hardware_eol import correlate_eol

        result = correlate_eol(
            getattr(device, "vendor", None), getattr(device, "model", None)
        )
        device.eol_date = result.eol_date
    except Exception as e:  # pragma: no cover - defensive, catalog must not break scans
        _LOG.debug("apply_eol_date failed: %s", safe_str(e))
        device.eol_date = None


def _probe_http_mgmt(host: str, port: int, timeout: int) -> Optional[dict]:
    """Best-effort HTTP management interface probe (D-04).

    GETs candidate paths on a single port. Parses response headers and a
    bounded body slice for vendor tokens.

    Phase 154 (D-07) three-outcome contract:
    - A vendor match on any path: ``{"entry": <HARDWARE_MATRIX entry>,
      "body": <matched text>, "responded": True}``.
    - Any HTTP response received (on any path) but no vendor token matched:
      ``{"entry": None, "body": "", "responded": True}`` — this is a real
      observation (D-07: "responded, unmatched" must not be conflated with
      "could not probe").
    - No response at all on any path/port (connection refused, timeout,
      SSL error, etc.): ``None``.

    Body slice is bounded to ``_BODY_SLICE`` bytes (T-127-04).
    """
    scheme = "https" if port in (443, 8443) else "http"
    responded = False
    for path in _HTTP_MGMT_PATHS:
        url = f"{scheme}://{host}:{port}{path}"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "QUIRK-HW/1.0"})
            ctx = None
            if scheme == "https":
                import ssl
                ctx = ssl.create_default_context()
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
            # Redirects are never followed: a 3xx is a response from this
            # host, and its Location (possibly another host) is not fetched.
            handlers = [_NoRedirectHandler]
            if ctx is not None:
                handlers.append(urllib.request.HTTPSHandler(context=ctx))
            opener = urllib.request.build_opener(*handlers)
            with opener.open(req, timeout=timeout) as resp:
                responded = True
                # Collect headers into a single searchable string
                header_text = " ".join(
                    f"{k}: {v}" for k, v in resp.headers.items()
                )
                body_raw = resp.read(_BODY_SLICE)
                body_text = body_raw.decode(errors="ignore")
                combined = header_text + " " + body_text

                entry = _match_matrix(combined)
                if entry:
                    return {"entry": entry, "body": combined, "responded": True}
        except urllib.error.HTTPError as exc:
            if 300 <= exc.code < 400:
                responded = True
            continue
        except Exception:
            # Any error (connection refused, timeout, SSL, HTTP error, etc.)
            # is silently swallowed — D-04: best-effort, fail to Unknown.
            continue
    if responded:
        return {"entry": None, "body": "", "responded": True}
    return None


def _subnet_24(ip: str) -> str:
    """Return the /24 prefix of *ip*, or *ip* unchanged for non-IPv4 addresses.

    Duplicated verbatim from ``quirk.cbom.bridge._subnet_24`` — do not import
    across the scanner/cbom layer boundary (see module-level comment above).
    """
    parts = ip.split(".")
    if len(parts) == 4 and all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
        return ".".join(parts[:3])
    return ip


# 259 review WR-02: the documented firmware precedence, sysDescr > HTTP body >
# SSH banner. The rank of the source that filled a row's reading is kept in
# memory on the row (``_FIRMWARE_RANK_ATTR``; it is not a column).
FIRMWARE_SOURCE_RANK = {"banner": 1, "http": 2, "sysdescr": 3}
_FIRMWARE_RANK_ATTR = "_quirk_firmware_source_rank"


def fill_firmware_from_text(
    row, text: Optional[str], *, source: str = "sysdescr"
) -> bool:
    """Fills ``firmware_os_family`` / ``firmware_version`` from device text
    (Phase 259 D-01 / A-01). Returns True when it set anything.

    Reads ``(family, version)`` with ``hw_cve.extract_os_version`` (bounded
    stdlib extractor; values come only from its version charset, T-259-09).
    ``source`` is ``"sysdescr"``, ``"http"`` or ``"banner"``; the precedence
    is sysDescr > HTTP > SSH banner (``FIRMWARE_SOURCE_RANK``).

    - A reading from a HIGHER-ranked source than the one that filled the row
      replaces the stored reading as a (family, version) pair (WR-02): a
      different family brings its own version (or none); the same family
      keeps the stored version only when the new text carries none, since
      that version was read from text naming the same family (A-01).
    - A reading from a same-or-lower-ranked source only fills empty fields:
      the family when the row has none, and the version when the row has none
      AND the text's family equals the row's family after the family step. A
      version read from one OS is therefore never stored under another OS's
      family (a PAN-OS sysDescr followed by a FortiGate HTTP body leaves the
      version empty).
    - A row whose reading was not filled in this process (a persisted row,
      a sensor row) has no recorded source and is only ever filled, never
      replaced.
    - A stored version with no family is never given a family from other
      text (A-01): the row is left alone unless a higher-ranked reading
      replaces the pair.

    Callers wrap this in ``except AttributeError`` for unmigrated ORM rows,
    like every other optional-column write here.
    """
    from quirk.scanner.hw_cve import extract_os_version

    family, version = extract_os_version(text)
    if not family:
        return False
    rank = FIRMWARE_SOURCE_RANK[source]
    stored_family = getattr(row, "firmware_os_family", None) or None
    stored_version = getattr(row, "firmware_version", None) or None
    if stored_family or stored_version:
        stored_rank = getattr(row, _FIRMWARE_RANK_ATTR, None)
        if stored_rank is None:
            stored_rank = max(FIRMWARE_SOURCE_RANK.values())
    else:
        stored_rank = 0

    if rank > stored_rank:
        if family != stored_family:
            new_pair = (family, version)
        else:
            new_pair = (family, version or stored_version)
        setattr(row, _FIRMWARE_RANK_ATTR, rank)
        if new_pair == (stored_family, stored_version):
            return False
        row.firmware_os_family, row.firmware_version = new_pair
        return True

    if stored_version and not stored_family:
        # Iteration-2 IN-04 (A-01): a stored version with no family (e.g. a
        # sensor row whose invalid family console ingest nulled, WR-04) is
        # never paired with a family read from other text; only a
        # higher-ranked reading replaces it, as a pair (above).
        return False
    changed = False
    if not stored_family:
        row.firmware_os_family = family
        changed = True
    if (
        version
        and not stored_version
        and row.firmware_os_family == family
    ):
        row.firmware_version = version
        changed = True
    return changed


def _snmp_enabled(cfg) -> bool:
    """Phase 252 D-01: True only when ``cfg.connectors.enable_snmp`` is truthy.

    Fails closed: ``cfg=None`` or a cfg with no connectors means no SNMP.
    """
    connectors = getattr(cfg, "connectors", None) if cfg is not None else None
    return bool(getattr(connectors, "enable_snmp", False))


def _snmp_can_send(cfg) -> bool:
    """Phase 252 review WR-04: SNMP is enabled AND pysnmp is importable.

    Without pysnmp no packet is sent, so callers must record nothing (D-02:
    ``snmp_version`` stays None, "never attempted") rather than ``"none"``.
    The flag is read at call time: CI has no pysnmp and tests patch it.
    """
    if not _snmp_enabled(cfg):
        return False
    from quirk.scanner import snmp_scanner as _snmp_mod

    return bool(getattr(_snmp_mod, "_PYSNMP_AVAILABLE", False))


def _local_gateway_candidates(devices: List[HardwareDevice]) -> List[HardwareDevice]:
    """D-03 sensor-local pre-check: flag PQC-capable gateway devices sharing a
    /24 subnet with a legacy backend, scoped to this sensor's own scan batch.

    This is a pre-filtering optimization only — it performs NO cross-device
    promotion decision (that stays console-side in
    ``quirk.cbom.bridge._confirm_upstream_mitigation``, plan 140-02). If a
    sensor's local batch misses a cross-sensor pair, that device simply never
    gets probed and stays ``partial_only`` — no correctness regression.
    """
    subnet_to_devices: dict[str, list[int]] = {}
    for i, dev in enumerate(devices):
        prefix = _subnet_24(getattr(dev, "host", "") or "")
        subnet_to_devices.setdefault(prefix, []).append(i)

    gateway_indices: set[int] = set()
    for _prefix, indices in subnet_to_devices.items():
        if len(indices) < 2:
            continue
        pqc_indices = [
            i for i in indices
            if (devices[i].pqc_status or "").lower() in _BRIDGE_PQC_CAPABLE
        ]
        legacy_indices = [
            i for i in indices
            if (devices[i].pqc_status or "").lower() in _BRIDGE_LEGACY_STATUS
        ]
        if pqc_indices and legacy_indices:
            gateway_indices.update(pqc_indices)

    return [devices[i] for i in sorted(gateway_indices)]


def _confirm_bridge_evidence(device: HardwareDevice, timeout: int, cfg=None) -> None:
    """Walk *device*'s (a pre-check-flagged gateway candidate's) ARP table and
    persist raw evidence into ``bridge_evidence_json``/``bridge_confirmed_at``
    ONLY when the walk returned a non-empty table (BRIDGE-02).

    Zero cross-device promotion decision happens here — pure per-device
    evidence collection; the console decides promotion in the cbom bridge
    module's ``_confirm_upstream_mitigation`` (plan 140-02). Stores only
    IP/MAC/OID
    facts — never the community string or USM passphrase (T-140-03). Bounds
    the stored JSON size before writing (V5 input validation / T-140-04).
    """
    try:
        from quirk.scanner.snmp_scanner import resolve_snmp_community, walk_arp_table

        host = getattr(device, "host", "")
        _connectors = getattr(cfg, "connectors", None) if cfg is not None else None
        _v3_creds_map = getattr(_connectors, "snmp_v3_credentials", None) or {}
        # Phase 193 review CR-03: documented "default" fallback for the
        # dashboard's single-slot SNMPv3 credential (applies to any host
        # lacking a host-specific entry).
        _v3_cred = _v3_creds_map.get(host) or _v3_creds_map.get("default")

        # Phase 252 D-03: shared resolver (explicit config > env > "public").
        # The community is never logged or stored (T-140-03).
        _snmp_community = resolve_snmp_community(_connectors)
        raw_entries = walk_arp_table(
            host, community=_snmp_community, timeout=timeout, v3_credential=_v3_cred
        )
        if not raw_entries:
            return  # D-05: silently stays partial_only — no evidence collected

        # Rule 1 fix (140-05 empirical validation): walk_arp_table returns
        # (ip, mac) tuples, but the console-side reader
        # (quirk.cbom.bridge._has_sufficient_evidence, plan 140-02) only
        # recognizes {"target_ip": ..., "mac": ...} dicts — a tuple/list-shaped
        # payload silently never matches, so upstream_mitigated could never be
        # reached from real sensor-collected evidence. Normalize to the dict
        # shape the reader expects.
        entries = [{"target_ip": ip, "mac": mac} for ip, mac in raw_entries]

        payload = json.dumps(entries)
        if len(payload.encode("utf-8")) > _BRIDGE_EVIDENCE_MAX_BYTES:
            # Truncate oversized evidence before persisting (V5 input validation).
            while entries and len(json.dumps(entries).encode("utf-8")) > _BRIDGE_EVIDENCE_MAX_BYTES:
                entries = entries[: len(entries) // 2] if len(entries) > 1 else []
            if not entries:
                return  # still oversized after truncation — reject silently
            payload = json.dumps(entries)

        device.bridge_evidence_json = payload
        device.bridge_confirmed_at = datetime.now(timezone.utc).replace(tzinfo=None)
    except Exception as exc:
        _LOG.debug(
            "Bridge-evidence ARP walk %s failed: %s", getattr(device, "host", "?"), safe_str(exc)
        )


class _OtProbeCache:
    """One per fingerprint_hardware / check-in call; a per-host lock covers
    Modbus and BACnet so no two OT probes against one host overlap; each
    (host, kind) is probed at most once and its result or exception is reused
    (D-15). Different hosts never share a lock, so they still probe
    concurrently (D-16).
    """

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._host_locks: Dict[str, threading.Lock] = {}
        self._results: Dict[tuple, tuple] = {}

    def get_or_probe(self, host: str, kind: str, probe_fn: Callable[[str], dict]) -> dict:
        with self._guard:
            lock = self._host_locks.setdefault(host, threading.Lock())
        with lock:
            key = (host, kind)
            if key not in self._results:
                try:
                    self._results[key] = (probe_fn(host), None)
                except Exception as exc:  # noqa: BLE001 - stored and re-raised
                    self._results[key] = (None, exc)
            result, exc = self._results[key]
        if exc is not None:
            raise exc
        return dict(result)


def fingerprint_one(
    ep: CryptoEndpoint,
    timeout: int = 3,
    logger: Optional[Logger] = None,
    cfg=None,
    confirmed_open_ports: Optional[Dict[str, Set[int]]] = None,
    ot_only: bool = False,
    skip_http_mgmt: bool = False,
    *,
    ot_probe_cache: Optional["_OtProbeCache"] = None,
) -> HardwareDevice:
    """Fingerprint a single ``CryptoEndpoint`` against the HARDWARE_MATRIX.

    Returns a ``HardwareDevice`` for every input endpoint including
    ``vendor="Unknown"`` rows (D-06 — Unknown rows are never suppressed).

    Pipeline:
    1. Read SSH banner from ``ep.service_detail`` (D-03).
    2. Match against HARDWARE_MATRIX; assign confidence grade (D-05).
    3. If banner yielded no known vendor, probe HTTP management interfaces (D-04).
    4. Return device — never raises (exceptions are logged via safe_str).

    Phase 154 (HWLC-01/02): independently of the above, when ``ep`` carries a
    ``ssh_audit_json`` payload (populated by ``ssh_scanner.py``'s ssh-audit
    subprocess path — see ``ssh_scanner.py:64``), the first SHA256 host-key
    fingerprint found in its ``"fingerprints"`` array is stored verbatim on
    ``device.ssh_host_key_fingerprint`` and ``device.match_confidence`` is
    upgraded from the ``"low"`` baseline to ``"high"``. This extraction is
    unconditional — it runs regardless of whether Steps 1-5 identified a
    known vendor. ``match_confidence="low"`` does NOT mean "non-SSH device":
    it also covers SSH-reachable targets where ssh-audit was unavailable or
    failed and ``ssh_scanner.py`` fell back to a raw-socket banner grab
    (``ssh_scanner.py:83-89``), which performs no key exchange and leaves
    ``ep.ssh_audit_json`` as ``None`` (RESEARCH §1).

    Args:
        cfg: Optional ``AppConfig``. When present, ``cfg.connectors.
            snmp_v3_credentials`` drives the Step 3 SNMPv3-first fallback
            ladder (Phase 139 SNMPV3-02). Step 3 runs only when
            ``cfg.connectors.enable_snmp`` is true (Phase 252 D-01; absent cfg
            fails closed) and uses the resolved SNMP community.
        confirmed_open_ports: Optional ``dict[host -> set(open TCP ports)]``
            built from the existing port/service scan (Phase 141 Plan 08,
            D-04). Used by Step 4 to gate Modbus fingerprinting on the
            target HOST's port 502 having already been confirmed open —
            never on the SSH-classified endpoint's own port.
        ot_only: Phase 141 Plan 11. When ``True``, restricts the waterfall to
            Steps 4/5 (Modbus/BACnet) — skipping Steps 2 (HTTP management)
            and 3 (SNMP) — for supplemental OT-only hosts that have no
            SSH/IT-management endpoint at all, honoring D-04/D-05's
            minimal-footprint posture against fragile fieldbus gear.
        skip_http_mgmt: Phase 159 HWLC-13. When ``True``, skips only Step 2
            (HTTP management probe) while leaving Step 3 (SNMP) reachable.
            Used by check-in re-probes of ``snmp``-method devices so the
            identifying probe family runs without a redundant HTTP-management
            sweep. Default ``False`` preserves current behavior byte-for-byte
            for every existing caller.
        ot_probe_cache: Keyword-only per-call ``_OtProbeCache`` that
            serialises and de-duplicates Modbus/BACnet probes per host
            (Phase 252 D-15/D-16). ``None`` uses a private cache.
    """
    # Default: Unknown device — always returned on any code path (D-06)
    # match_confidence="low" is the Phase 154 D-05 baseline — every device
    # carries it unless the SSH host-key extraction below upgrades it to
    # "high". probe_status="success" is the Phase 154 D-07 baseline — every
    # device carries it unless the end-of-try / except-handler logic below
    # downgrades it to "failed".
    device = HardwareDevice(
        host=getattr(ep, "host", ""),
        port=getattr(ep, "port", 0),
        vendor="Unknown",
        pqc_status="unknown",
        confidence="unknown",
        fingerprint_method="unknown",
        scanned_at=datetime.now(timezone.utc).replace(tzinfo=None),
        raw_banner=getattr(ep, "service_detail", None),
        match_confidence="low",
        probe_status="success",
    )

    # ── Phase 154 D-07 operative rule ────────────────────────────────────
    # probe_status = "failed" iff the fingerprint attempt obtained no
    # observation from any probe step — i.e. the outer `except Exception`
    # fired, OR all of: no SSH banner, no HTTP response received, no SNMP
    # sysDescr, and no Modbus/BACnet probe_state other than "no_response".
    # Otherwise probe_status = "success" — including the honest "responded
    # but vendor='Unknown'" case, which D-07 forbids conflating with
    # failure.
    observed = False

    try:
        banner = getattr(ep, "service_detail", "") or ""

        # ── Step 1: SSH banner match (D-03) ─────────────────────────────
        if banner:
            observed = True
            device.fingerprint_method = "ssh_banner"
            entry = _match_matrix(banner)
            if entry:
                _apply_entry(device, entry, method="ssh_banner", body=banner)
            else:
                # Banner present but no matrix match → low confidence (D-05)
                device.confidence = "low"

        # ── SSH host-key fingerprint (Phase 154 D-01/D-02) ──────────────
        # Independent of Step 1's match outcome and NOT gated on
        # device.vendor == "Unknown" — a correctly-identified Cisco device
        # must still get its fingerprint (RESEARCH §1). ssh_scanner.py's
        # ssh-audit subprocess path already produced this data; we only
        # extract the SHA256 host-key fingerprint it already computed,
        # verbatim, no reformatting/re-hashing.
        ssh_audit_raw = getattr(ep, "ssh_audit_json", None)
        if ssh_audit_raw:
            try:
                audit_data = json.loads(ssh_audit_raw)
            except (TypeError, ValueError, AttributeError) as exc:
                _LOG.debug(
                    "Malformed ssh_audit_json for %s:%s: %s",
                    getattr(ep, "host", "?"),
                    getattr(ep, "port", "?"),
                    safe_str(exc),
                )
                audit_data = None
            if audit_data:
                for fp in audit_data.get("fingerprints", []):
                    if fp.get("hash_alg") == "SHA256" and fp.get("hash"):
                        try:
                            device.ssh_host_key_fingerprint = fp["hash"]
                            device.match_confidence = "high"
                        except AttributeError:
                            # ORM columns not yet migrated — skip assignment
                            pass
                        break

        # ── Step 2: HTTP management probe (D-04) ────────────────────────
        # Only attempt if the SSH banner path did not already identify a known vendor.
        # This avoids redundant network calls when the banner is sufficient.
        # Phase 141 Plan 11: skipped entirely for ot_only supplemental
        # endpoints (minimal-footprint, D-04/D-05) — these are bare fieldbus
        # devices with no SSH/IT-management endpoint at all.
        # Phase 259 D-01: response bodies kept, in probe order, for the
        # firmware fill below (sysDescr > HTTP > SSH banner).
        _http_bodies: list = []
        if device.vendor == "Unknown" and not ot_only and not skip_http_mgmt:
            host = getattr(ep, "host", "")
            for port in _HTTP_MGMT_PORTS:
                result = _probe_http_mgmt(host, port, timeout)
                if result:
                    observed = True
                    _http_bodies.append(result.get("body"))
                    if result.get("entry"):
                        _apply_entry(
                            device,
                            result["entry"],
                            method="http_mgmt",
                            body=result["body"],
                        )
                        break  # First match wins
                    # Responded but unmatched (D-07) — a real observation;
                    # do NOT break, keep trying remaining ports.

        # ── Step 3: SNMP probe (Phase 133 SNMP-01 / D-01/D-02) ─────────────
        # Only attempt if SSH banner + HTTP mgmt both failed to identify a known vendor.
        # Phase 141 Plan 11: skipped entirely for ot_only supplemental
        # endpoints (minimal-footprint, D-04/D-05).
        # WR-04: with pysnmp missing nothing is sent, so nothing is recorded.
        _snmp_raw = None
        if device.vendor == "Unknown" and not ot_only and _snmp_can_send(cfg):
            from quirk.scanner.snmp_scanner import (
                resolve_snmp_community,
                snmp_answered,
                v3_success_outcome,
                probe_snmp_target,
                parse_sysdescr as _parse_sd,
                SNMP_MODE_V2C,
                SNMP_MODE_V3_FAILED,
                SNMP_MODE_V3_PROTOCOL_MISMATCH,
                SNMP_MODE_NONE,
            )
            host = getattr(ep, "host", "")

            # Phase 139 SNMPV3-02: v3 -> v2c -> none fallback ladder. A
            # per-host credential (cfg.connectors.snmp_v3_credentials)
            # triggers a v3 attempt first; the outcome dictates whether v2c
            # still runs and which distinct snmp_version state is recorded
            # (D-02 protocol-mismatch vs D-03 failed-fell-back vs plain v2c).
            _connectors = getattr(cfg, "connectors", None) if cfg is not None else None
            _v3_creds_map = getattr(_connectors, "snmp_v3_credentials", None) or {}
            # Phase 193 review CR-03: documented "default" fallback for the
            # dashboard's single-slot SNMPv3 credential (applies to any host
            # lacking a host-specific entry).
            _v3_cred = _v3_creds_map.get(host) or _v3_creds_map.get("default")
            # Phase 252 D-03: resolved once; never logged (T-140-03).
            _community = resolve_snmp_community(_connectors)

            _snmp_version_label = None
            _snmp_result = None

            if _v3_cred is not None:
                _v3_result = probe_snmp_target(
                    host, version="v3", v3_credential=_v3_cred, timeout=timeout
                )
                if _v3_result.get("snmp_version_used") == "v3":
                    # SUCCESS — never collapse noAuthNoPriv into authPriv (D-02/Pitfall 3).
                    _snmp_result = _v3_result
                    (
                        _snmp_version_label,
                        device.snmp_auth_protocol,
                        device.snmp_priv_protocol,
                    ) = v3_success_outcome(
                        _v3_result.get("snmp_security_level"), _v3_cred
                    )
                    # Do NOT run the v2c fallback on v3 success.
                elif _v3_result.get("snmp_v3_failure_kind") == "protocol-mismatch":
                    # D-02: target offered only weaker-than-configured protocols.
                    # Distinct crypto-hygiene state takes precedence over the
                    # benign v2c fallback outcome; still probe v2c for continuity.
                    _snmp_version_label = SNMP_MODE_V3_PROTOCOL_MISMATCH
                    _snmp_result = probe_snmp_target(host, community=_community, timeout=timeout)
                else:
                    # Generic v3 failure (auth-failed or unset). v3 WAS
                    # configured and attempted, so a v2c success must not
                    # masquerade as an intentional v2c-only scan (D-03).
                    _snmp_version_label = SNMP_MODE_V3_FAILED
                    _snmp_result = probe_snmp_target(host, community=_community, timeout=timeout)
            else:
                _snmp_result = probe_snmp_target(host, community=_community, timeout=timeout)
                # WR-05: the same "answered" predicate as the bulk sweep.
                _snmp_version_label = (
                    SNMP_MODE_V2C if snmp_answered(_snmp_result) else SNMP_MODE_NONE
                )

            _raw = _snmp_result.get("snmp_sysdescr") if _snmp_result else None
            _snmp_raw = _raw
            if snmp_answered(_snmp_result):
                observed = True  # sysName/sysObjectID alone is still an answer
            if _raw:
                _parsed = _parse_sd(_raw)
                if _parsed.get("vendor") and _parsed["vendor"] != "Unknown":
                    device.vendor = _parsed["vendor"]
                    device.model = _parsed.get("model")
                    device.fingerprint_method = "snmp"
                    device.confidence = "medium"
                    # Attempt HARDWARE_MATRIX match for pqc_status
                    _entry = _match_matrix(_raw)
                    if _entry:
                        _apply_entry(device, _entry, method="snmp", body=_raw)
            # Store raw SNMP fields; ORM columns added in Plan 133-02 / 139-01
            try:
                device.snmp_sysdescr = _raw
                device.snmp_sysname = _snmp_result.get("snmp_sysname") if _snmp_result else None
                device.snmp_sysobjectid = (
                    _snmp_result.get("snmp_sysobjectid") if _snmp_result else None
                )
                device.snmp_vendor = (
                    _parsed.get("vendor", "Unknown")
                    if _raw
                    else None
                )
                device.snmp_version = _snmp_version_label
            except AttributeError:
                # ORM columns not yet migrated — skip assignment
                pass

        # ── Phase 259 D-01 / A-01: firmware version + OS family ─────────
        # Precedence SNMP sysDescr (Step 3) > HTTP body (Step 2) > SSH banner
        # (Step 1), by source rank (WR-02): the sweep's later sysDescr
        # replaces an HTTP/banner reading stored here. Vendor, model,
        # pqc_status and confidence are not touched here.
        try:
            for _fw_text, _fw_source in (
                (_snmp_raw, "sysdescr"),
                *((_b, "http") for _b in _http_bodies),
                (banner, "banner"),
            ):
                fill_firmware_from_text(device, _fw_text, source=_fw_source)
        except AttributeError:
            # ORM columns not yet migrated — skip assignment
            pass

        # ── Step 4: Modbus/TCP probe (Phase 141 OTICS-01 / D-01/D-04) ────
        # NOT gated on device.vendor == "Unknown" — the trigger is the
        # opt-in enable_modbus flag plus host-level confirmed-open-port-502
        # evidence (D-04, locked in 141-CONTEXT.md L38-42), never
        # vendor-identification state (D-01). Both raw modbus_* fields and
        # any first-match-wins headline promotion are independent of
        # whether Steps 1-3 already identified a vendor.
        #
        # Port 502 must already have been confirmed open for THIS HOST by the
        # existing port/service scan (target_expander.py injects (host, 502)
        # into the candidate list when enable_modbus is set; run_scan.py's
        # fingerprint stage confirms it open and threads a host->open-ports
        # map in via confirmed_open_ports). This is NOT Step 5's flag-only
        # gate: BACnet's flag-only gate is a UDP-transport-specific D-04
        # exception, while Modbus is TCP and D-04 demands real confirmed-open
        # evidence for it by name. An earlier version of this gate keyed on
        # the SSH endpoint's own port equaling 502, which was structurally
        # unsatisfiable — fingerprint_hardware only ever receives
        # SSH-classified endpoints, whose port is never 502.
        _cache = ot_probe_cache or _OtProbeCache()
        _connectors = getattr(cfg, "connectors", None) if cfg is not None else None
        _enable_modbus = getattr(_connectors, "enable_modbus", False)
        _host = getattr(ep, "host", "")
        _open_ports = (confirmed_open_ports or {}).get(_host, set())
        if _enable_modbus and 502 in _open_ports:
            from quirk.scanner.modbus_scanner import probe_modbus_target

            _modbus_result = _cache.get_or_probe(_host, "modbus", probe_modbus_target)
            if _modbus_result.get("modbus_probe_state") not in (None, "no_response"):
                observed = True
            try:
                device.modbus_vendor = _modbus_result.get("modbus_vendor")
                device.modbus_model = _modbus_result.get("modbus_model")
                device.modbus_firmware = _modbus_result.get("modbus_firmware")
                device.modbus_probe_state = _modbus_result.get("modbus_probe_state")
            except AttributeError:
                # ORM columns not yet migrated — skip assignment
                pass
            if device.vendor == "Unknown" and _modbus_result.get("modbus_vendor"):
                device.vendor = _modbus_result["modbus_vendor"]
                device.model = _modbus_result.get("modbus_model")
                device.fingerprint_method = "modbus"
                device.confidence = "medium"

        # ── Step 5: BACnet/IP probe (Phase 141 OTICS-02 / D-01/D-04) ─────
        # Gated by enable_bacnet only — the directed-unicast Who-Is/I-Am
        # round-trip is its own confirmed-open signal for this UDP-only
        # protocol (bacnet_scanner's D-04 reinterpretation); no prior
        # port-open evidence is required or available. NOT gated on
        # device.vendor == "Unknown" (D-01, same rationale as Step 4).
        _enable_bacnet = getattr(_connectors, "enable_bacnet", False)
        if _enable_bacnet:
            from quirk.scanner.bacnet_scanner import probe_bacnet_target

            _bacnet_result = _cache.get_or_probe(_host, "bacnet", probe_bacnet_target)
            if _bacnet_result.get("bacnet_probe_state") not in (None, "no_response"):
                observed = True
            try:
                device.bacnet_vendor = _bacnet_result.get("bacnet_vendor")
                device.bacnet_model = _bacnet_result.get("bacnet_model")
                device.bacnet_firmware = _bacnet_result.get("bacnet_firmware")
                device.bacnet_probe_state = _bacnet_result.get("bacnet_probe_state")
            except AttributeError:
                # ORM columns not yet migrated — skip assignment
                pass
            # D-03: first-match-wins — only promote headline if Modbus (Step 4)
            # did not already claim it.
            if device.vendor == "Unknown" and _bacnet_result.get("bacnet_vendor"):
                # Phase 147 DRAIN-02 (decision D-147-02-A) — resolve the raw
                # numeric vendorID/model-name to real vendor/product-family
                # names BEFORE hw_cve.correlate_device() is ever called, so
                # its ("Johnson Controls", "Facility Explorer") key becomes
                # reachable. Resolution is deliberately here at the call
                # site, never inside correlate_device() itself (hw_cve.py's
                # documented contract, RESEARCH.md Pitfall 3). Unrecognized
                # vendor/model values fall back to the raw string exactly as
                # before — no regression for unresolved devices.
                from quirk.scanner.bacnet_vendors import (
                    resolve_bacnet_model_family,
                    resolve_bacnet_vendor,
                )

                _raw_bacnet_vendor = _bacnet_result["bacnet_vendor"]
                _raw_bacnet_model = _bacnet_result.get("bacnet_model")
                device.vendor = (
                    resolve_bacnet_vendor(_raw_bacnet_vendor) or _raw_bacnet_vendor
                )
                device.model = (
                    resolve_bacnet_model_family(device.vendor, _raw_bacnet_model)
                    or _raw_bacnet_model
                )
                device.fingerprint_method = "bacnet"
                device.confidence = "medium"

        # ── Phase 155 HWLC-09 (D-16/D-18): populate eol_date from the
        # curated catalog at the single terminal point where every
        # fingerprint path (SSH banner, HTTP mgmt, SNMP, Modbus, BACnet)
        # has converged — no subsequent _apply_entry call can overwrite it.
        apply_eol_date(device)

        # ── Phase 154 D-07: honest success/failed classification ─────────
        device.probe_status = "success" if observed else "failed"

    except Exception as e:
        if logger:
            logger.v(
                f"HW {getattr(ep, 'host', '?')}:{getattr(ep, 'port', '?')} "
                f"fingerprint error: {safe_str(e)}"
            )
        try:
            device.probe_status = "failed"
        except AttributeError:
            # ORM column not yet migrated — skip assignment
            pass
        # Never re-raise — always return device (D-06)

    return device


def fingerprint_hardware(
    endpoints: List[CryptoEndpoint],
    timeout: int = 3,
    logger: Optional[Logger] = None,
    cfg=None,
    confirmed_open_ports: Optional[Dict[str, Set[int]]] = None,
    ot_only: bool = False,
) -> List[HardwareDevice]:
    """Fingerprint a batch of ``CryptoEndpoint`` objects concurrently.

    Mirrors ``scan_ssh_targets`` concurrency pattern (ThreadPoolExecutor).
    Returns exactly one ``HardwareDevice`` per input endpoint (D-06).
    ``vendor=Unknown`` rows are never dropped.

    Args:
        endpoints: Pre-scanned SSH endpoints with ``service_detail`` set.
        timeout:   Per-probe timeout in seconds (default 3 s).
        logger:    Optional structured logger for verbose output.
        cfg:       Optional ``AppConfig`` — forwarded to ``fingerprint_one``
                   so Step 3's SNMPv3-first ladder (Phase 139) can look up
                   per-host credentials.
        confirmed_open_ports: Optional ``dict[host -> set(open TCP ports)]``
                   built from the existing port/service scan (Phase 141 Plan
                   08, D-04); forwarded to ``fingerprint_one`` so Step 4's
                   Modbus gate can check host-level confirmed-open-502
                   evidence.
        ot_only: Phase 141 Plan 11 — forwarded to ``fingerprint_one`` so
                   supplemental OT-only endpoints skip Steps 2/3 (minimal
                   footprint per D-04/D-05).

    Returns:
        List of ``HardwareDevice`` rows, same length as ``endpoints``.
    """
    results: List[HardwareDevice] = []

    if not endpoints:
        return results

    if logger:
        logger.stamp(f"Starting hardware fingerprint: {len(endpoints)} endpoints")

    _cache = _OtProbeCache()
    with ThreadPoolExecutor(max_workers=min(8, len(endpoints))) as ex:
        futures = {
            ex.submit(
                fingerprint_one, ep, timeout, logger, cfg, confirmed_open_ports,
                ot_only, ot_probe_cache=_cache,
            ): ep
            for ep in endpoints
        }
        for f in as_completed(futures):
            results.append(f.result())

    # ── Phase 140 BRIDGE-04 D-03: sensor-local gateway pre-check + ARP walk ──
    # Targeted, not run for every SNMP-enabled device — only gateway
    # candidates the local /24 pre-check flags get the extra ARP-table walk.
    _gateway_candidates = _local_gateway_candidates(results)
    if _snmp_can_send(cfg) and not ot_only:
        for _gw in _gateway_candidates:
            _confirm_bridge_evidence(_gw, timeout=timeout, cfg=cfg)

    if logger:
        identified = sum(1 for d in results if d.vendor != "Unknown")
        logger.stamp(
            f"hardware fingerprint complete: {identified}/{len(results)} identified"
        )

    return results


def check_in_fingerprint_devices(
    known_devices: List[HardwareDevice],
    cfg=None,
    timeout: int = 3,
    logger: Optional[Logger] = None,
) -> List[HardwareDevice]:
    """Re-probe already-known devices via only their identifying probe family.

    Phase 159 HWLC-13 (D-159-B): a lightweight "check-in" re-probe that skips
    the discovery/port-scan stage entirely. ``known_devices`` is expected to
    be the output of ``models_util.latest_successful_hardware_devices()`` —
    one row per ``(host, port)``, the most recent successful observation.

    Dispatch is per ``known.fingerprint_method``:
      - ``"ssh_banner"``: re-runs ``scan_ssh_one()`` to get a fresh banner,
        then the full waterfall via ``fingerprint_one()``.
      - ``"snmp"``: synthetic endpoint, ``skip_http_mgmt=True`` so only the
        identifying SNMP probe (Step 3) runs.
      - ``"modbus"``: synthetic endpoint, seeds ``confirmed_open_ports`` from
        the known row's own port-502 evidence (D-159-C) and passes
        ``ot_only=True``. Skipped entirely if ``enable_modbus`` is off
        (D-159-E) — never force-enabled.
      - ``"bacnet"``: synthetic endpoint, ``ot_only=True``. Skipped entirely
        if ``enable_bacnet`` is off (D-159-E) — never force-enabled.
      - ``"http_mgmt"``, ``"unknown"``, ``None``, or any unrecognized value:
        synthetic endpoint, full waterfall (no skip flags).

    Synthetic endpoints use the known device's OWN host/port (D-159-D) —
    never ``port=0`` — since ``(host, port)`` is the drift-reconciliation
    identity key.

    Every returned device has ``is_partial_scan = True`` set. A probe
    exception for one device is logged and does not abort the batch — the
    function is deliberately serial (no ThreadPoolExecutor); check-in fleets
    are small and serial keeps the failure mode simple.

    Args:
        known_devices: Rows from ``latest_successful_hardware_devices()``.
        cfg: Optional ``AppConfig`` — forwarded to ``fingerprint_one`` and
            used to read ``cfg.connectors.enable_modbus``/``enable_bacnet``/
            ``enable_snmp`` (Phase 252 D-01: ``snmp``-method devices are
            skipped when SNMP is off or pysnmp is missing, WR-08).
        timeout: Per-probe timeout in seconds (default 3 s).
        logger: Optional structured logger for verbose output.

    Returns:
        List of re-probed ``HardwareDevice`` rows — may be shorter than
        ``known_devices`` when snmp/modbus/bacnet devices are skipped due to
        a disabled connector flag.
    """
    from quirk.scanner.ssh_scanner import scan_ssh_one

    results: List[HardwareDevice] = []
    if not known_devices:
        return results

    _connectors = getattr(cfg, "connectors", None) if cfg is not None else None
    _enable_modbus = getattr(_connectors, "enable_modbus", False)
    _enable_bacnet = getattr(_connectors, "enable_bacnet", False)
    # WR-08: like the disabled case, pysnmp missing is a skip, not a failed row.
    _enable_snmp = _snmp_can_send(cfg)
    _cache = _OtProbeCache()

    for known in known_devices:
        try:
            method = getattr(known, "fingerprint_method", None)
            host = getattr(known, "host", "")
            port = getattr(known, "port", 0)

            if method == "ssh_banner":
                ep = scan_ssh_one(host, port, timeout, logger)
                device = fingerprint_one(ep, timeout, logger, cfg, ot_probe_cache=_cache)
            elif method == "snmp":
                if not _enable_snmp:
                    if logger:
                        logger.v(
                            f"Check-in skip {host}:{port} — snmp device but SNMP "
                            f"cannot send (enable_snmp off or pysnmp missing)"
                        )
                    continue
                ep = CryptoEndpoint(host=host, port=port, service_detail="")
                device = fingerprint_one(
                    ep, timeout, logger, cfg, skip_http_mgmt=True, ot_probe_cache=_cache
                )
            elif method == "modbus":
                if not _enable_modbus:
                    if logger:
                        logger.v(
                            f"Check-in skip {host}:{port} — modbus device but "
                            f"enable_modbus is off"
                        )
                    continue
                ep = CryptoEndpoint(host=host, port=port, service_detail="")
                device = fingerprint_one(
                    ep,
                    timeout,
                    logger,
                    cfg,
                    confirmed_open_ports={host: {502}},
                    ot_only=True,
                    ot_probe_cache=_cache,
                )
            elif method == "bacnet":
                if not _enable_bacnet:
                    if logger:
                        logger.v(
                            f"Check-in skip {host}:{port} — bacnet device but "
                            f"enable_bacnet is off"
                        )
                    continue
                ep = CryptoEndpoint(host=host, port=port, service_detail="")
                device = fingerprint_one(ep, timeout, logger, cfg, ot_only=True, ot_probe_cache=_cache)
            else:
                # "http_mgmt", "unknown", None, or any unrecognized value —
                # full waterfall via a synthetic empty-banner endpoint.
                ep = CryptoEndpoint(host=host, port=port, service_detail="")
                device = fingerprint_one(ep, timeout, logger, cfg, ot_probe_cache=_cache)

            try:
                device.is_partial_scan = True
            except AttributeError:
                # ORM column not yet migrated — skip assignment
                pass
            # D-14: tier computed exactly as a full scan does.
            apply_eol_date(device)
            from quirk.scanner.hardware_tier import assign_tier

            device.remediation_tier = assign_tier(device)
            results.append(device)
        except Exception as exc:
            if logger:
                logger.v(
                    f"Check-in re-probe error for "
                    f"{getattr(known, 'host', '?')}:{getattr(known, 'port', '?')}: "
                    f"{safe_str(exc)}"
                )
            continue

    return results
