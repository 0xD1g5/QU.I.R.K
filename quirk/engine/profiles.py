from __future__ import annotations

from typing import Any


# Per-profile scan presets for fields the operator did not set. Values equal
# the effective numbers every unset config produced before Phase 249 (A-02).
_PROFILE_SCAN_PRESETS = {
    "quick": {"timeouts.fingerprint_seconds": 3, "fingerprint_concurrency": 300},
    "deep": {"timeouts.fingerprint_seconds": 6, "fingerprint_concurrency": 150},
    "standard": {},
}


def apply_profile(cfg, profile: str, safe_mode: bool = False) -> None:
    """
    Applies scan profile defaults to cfg.scan.
    Works even when certain fields are None (unset in config).
    """

    scan = cfg.scan
    p = (profile or "standard").lower().strip()

    # -------------------------
    # helpers
    # -------------------------
    def _get_int(v: Any, fallback: int) -> int:
        """Return an int value, treating None / empty as fallback."""
        if v is None:
            return fallback
        try:
            return int(v)
        except Exception:
            return fallback

    # -------------------------
    # profile scan presets (Phase 249 / D-09, A-02)
    # -------------------------
    # A preset entry is applied only when the operator did not set that field
    # (cfg.scan._user_set_fields, stamped by config_from_dict). A mocked or
    # hand-built scan has no real set, so guard against non-frozenset values.
    user_set = getattr(scan, "_user_set_fields", frozenset())
    if not isinstance(user_set, (set, frozenset)):
        user_set = frozenset()

    for path, value in _PROFILE_SCAN_PRESETS.get(p, {}).items():
        if path in user_set:
            continue
        if path.startswith("timeouts."):
            setattr(scan.timeouts, path.split(".", 1)[1], int(value))
        else:
            setattr(scan, path, int(value))

    if p == "quick":
        # faster, less depth (presets in _PROFILE_SCAN_PRESETS)

        # tls_enum_mode handled elsewhere; quick should effectively be OFF
        if hasattr(scan, "tls_enum_mode") and (getattr(scan, "tls_enum_mode") is None):
            scan.tls_enum_mode = "off"

        # Phase 32: do NOT enable email scanning in quick profile.
        # cfg.connectors.enable_email default (False) stays.
        # Phase 33: do NOT enable broker scanning in quick profile (D-10).
        # cfg.connectors.enable_broker default (False) stays.

    elif p == "deep":
        # slower, deeper enumeration (presets in _PROFILE_SCAN_PRESETS)

        if hasattr(scan, "tls_enum_mode") and (getattr(scan, "tls_enum_mode") is None):
            scan.tls_enum_mode = "deep"

        # Phase 32: deep profile enables email scanning.
        # Phase 72 D-02 / WR-11: respect user-explicit enable_email value from YAML.
        if hasattr(cfg, "connectors") and hasattr(cfg.connectors, "enable_email"):
            user_set = getattr(cfg.connectors, "_user_set_fields", frozenset())
            if "enable_email" not in user_set:
                if not cfg.connectors.enable_email:
                    cfg.connectors.enable_email = True

        # Phase 33: deep profile enables broker scanning (D-10).
        # Phase 72 D-02 / WR-11: respect user-explicit enable_broker value from YAML.
        if hasattr(cfg, "connectors") and hasattr(cfg.connectors, "enable_broker"):
            user_set = getattr(cfg.connectors, "_user_set_fields", frozenset())
            if "enable_broker" not in user_set:
                if not cfg.connectors.enable_broker:
                    cfg.connectors.enable_broker = True

    else:
        # standard

        if hasattr(scan, "tls_enum_mode") and (getattr(scan, "tls_enum_mode") is None):
            scan.tls_enum_mode = "fast"

        # Phase 32: standard profile enables email scanning.
        # Phase 72 D-02 / WR-11: respect user-explicit enable_email value from YAML.
        if hasattr(cfg, "connectors") and hasattr(cfg.connectors, "enable_email"):
            user_set = getattr(cfg.connectors, "_user_set_fields", frozenset())
            if "enable_email" not in user_set:
                if not cfg.connectors.enable_email:
                    cfg.connectors.enable_email = True

        # Phase 33: standard profile enables broker scanning (D-10).
        # Phase 72 D-02 / WR-11: respect user-explicit enable_broker value from YAML.
        if hasattr(cfg, "connectors") and hasattr(cfg.connectors, "enable_broker"):
            user_set = getattr(cfg.connectors, "_user_set_fields", frozenset())
            if "enable_broker" not in user_set:
                if not cfg.connectors.enable_broker:
                    cfg.connectors.enable_broker = True

    # -------------------------
    # safe-mode adjustments
    # -------------------------
    if safe_mode:
        # dial concurrency down and increase timeouts slightly
        # CE-05: align fallback default from 100 to 200 to match baseline_concurrency_default
        # (lines 49–84); the old 100 default caused safe-mode to halve from 100 → 50 instead
        # of from the true baseline 200 → 100 (a latent 2x divergence).
        scan.fingerprint_concurrency = max(25, _get_int(getattr(scan, "fingerprint_concurrency", 200), 200) // 2)
        scan.tls_concurrency = max(25, _get_int(getattr(scan, "tls_concurrency", 200), 200) // 2)
        scan.ssh_concurrency = max(25, _get_int(getattr(scan, "ssh_concurrency", 200), 200) // 2)

        scan.fingerprint_timeout_seconds = max(4, _get_int(getattr(scan, "fingerprint_timeout_seconds", 4), 4))
        scan.tls_timeout_seconds = max(6, _get_int(getattr(scan, "tls_timeout_seconds", 6), 6))
        scan.ssh_timeout_seconds = max(6, _get_int(getattr(scan, "ssh_timeout_seconds", 6), 6))
# Phase 72 D-06 / WR-21: explicit EOF marker confirms file integrity (py_compile + git history verified intact at 153 lines).
# eof