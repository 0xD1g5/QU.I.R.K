"""sslyze 6.x / 7.x compatibility shim — Phase 246 / TLSENG-01.

Decision enforcement:
  - D-09: the scan command is chosen by feature detection (hasattr on the
    caller's ScanCommand enum), never by parsing a version string.
  - D-10: ``supported_groups`` (incl. post-quantum groups) is recorded for
    evidence only; no scoring code reads it.
  - D-12/D-19: shared exception classification and fallback-marker vocabulary
    for the TLS, email and broker scanners.
  - D-18: curve names are normalised TO the sslyze 6.x spelling (``X25519``,
    ``X448``, ``brainpoolP256r1``); 7.x ``*tls13`` brainpool aliases are mapped
    and ``curveSM2`` is excluded from the classical list.

This module never imports sslyze. Tests reload scanner modules under a fake
sslyze; the scanner passes its own ``ScanCommand`` enum in, so the fake is
what gets exercised.

Public surface:
  groups_scan_command(scan_command_enum) -> (command, result_attr)
  extract_groups(result, attr) -> (classical_curves, supported_groups)
  classify_sslyze_exception(exc) -> "api_error" | "error"
  classify_sslyze_import_error(exc) -> (reason, exc_type)
  SslyzeOutcome  (reason, exc_type)
  FALLBACK_API_ERROR / FALLBACK_ERROR / FALLBACK_NO_CONNECTIVITY / FALLBACK_UNAVAILABLE /
  FALLBACK_NO_SSLYZE_SLOT / FALLBACK_NOT_CONCLUSIVE / FALLBACK_TIMED_OUT / NOT_ASSESSED_FALLBACKS
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Final

FALLBACK_API_ERROR: Final[str] = "api_error"
FALLBACK_ERROR: Final[str] = "error"
FALLBACK_NO_CONNECTIVITY: Final[str] = "no_connectivity"
FALLBACK_UNAVAILABLE: Final[str] = "unavailable"
# Phase 278 D-57: no sslyze worker was free for this port (the host already holds its share, or the
# process limit is reached), so sslyze never ran. Not the server's doing, unlike no_connectivity.
FALLBACK_NO_SSLYZE_SLOT: Final[str] = "no_sslyze_slot"
# Phase 278 D-64: the sslyze run of this port was started and did not finish within its deadline (a server that
# stalls, or sslyze 6 waiting on a worker thread that died). Not "the port is closed": nothing is known.
FALLBACK_TIMED_OUT: Final[str] = "sslyze_timeout"
# Phase 278 D-64: the reasons for which a broker TLS row has no sslyze result at all, so the port's TLS was not
# assessed. Such a row (no version) is out of the scan-error count and the coverage and is subtracted from the
# Data in Motion gate, exactly like the api-error row (Phase 246 CR-01, WR-01).
NOT_ASSESSED_FALLBACKS: Final[frozenset] = frozenset({"api_error", "no_sslyze_slot", "sslyze_timeout"})
# Phase 278-09b D-61: sslyze connected, but no TLS version command (1.2, 1.3) ended conclusively and no suite
# was accepted (a server limiting connections, a reset or timeout on every probe). Not an observation of the
# port, so the built-in check runs instead; if that fails too, its own blocker or scan_error stands.
FALLBACK_NOT_CONCLUSIVE: Final[str] = "not_conclusive"

# Programming/API-shape errors: the installed sslyze does not match what the
# scanner expects, as opposed to a network or server problem.
_PROGRAMMING_ERRORS: Final = (AttributeError, TypeError, ImportError, NameError)

# sslyze 6.x curve names (nassl _OPENSSL_NID_TO_SECG_ANSI_X9_62 values, which
# sslyze 6.3.1's elliptic-curves plugin reports verbatim). 7.x lower-cases some.
_SIXX_CURVES: Final[tuple[str, ...]] = (
    "X25519", "X448",
    "brainpoolP256r1", "brainpoolP384r1", "brainpoolP512r1",
    "secp160k1", "secp160r1", "secp160r2", "secp192k1", "secp192r1",
    "secp224k1", "secp224r1", "secp256k1", "secp256r1", "secp384r1",
    "secp521r1",
    "sect163k1", "sect163r1", "sect163r2", "sect193r1", "sect193r2",
    "sect233k1", "sect233r1", "sect239k1", "sect283k1", "sect283r1",
    "sect409k1", "sect409r1", "sect571k1", "sect571r1",
)
_CANON: Final[dict[str, str]] = {n.lower(): n for n in _SIXX_CURVES}

_TLS13_SUFFIX: Final[str] = "tls13"
_EXCLUDED_CLASSICAL: Final[frozenset[str]] = frozenset({"curveSM2"})


@dataclass
class SslyzeOutcome:
    """Why a sslyze-backed scan did or did not produce a result."""

    reason: str | None = None
    exc_type: str | None = None


def groups_scan_command(scan_command_enum):
    """Return (command, result_attr) by feature detection (D-09)."""
    if hasattr(scan_command_enum, "SUPPORTED_GROUPS"):
        return scan_command_enum.SUPPORTED_GROUPS, "supported_groups"
    return scan_command_enum.ELLIPTIC_CURVES, "elliptic_curves"


def _canon(name) -> str:
    n = str(name)
    if n.startswith("brainpoolP") and n.endswith(_TLS13_SUFFIX):
        n = n[: -len(_TLS13_SUFFIX)]
    return _CANON.get(n.lower(), n)


def extract_groups(result, attr: str) -> tuple[list[str], list[str]]:
    """Return (classical curves in 6.x spelling, full supported_groups)."""
    if attr == "elliptic_curves":  # sslyze 6.x
        curves = sorted({_canon(c.name) for c in (result.supported_curves or [])})
        return curves, list(curves)
    ec = [str(g) for g in (getattr(result, "supported_elliptic_curve_groups", None) or [])]
    ff = [str(g) for g in (getattr(result, "supported_finite_field_dh_groups", None) or [])]
    pq = [str(g) for g in (getattr(result, "supported_post_quantum_groups", None) or [])]
    classical = sorted({_canon(g) for g in ec if g not in _EXCLUDED_CLASSICAL})
    return classical, sorted(set(ec) | set(ff) | set(pq))


def classify_sslyze_exception(exc: BaseException) -> str:
    """Programming errors -> api_error; everything else -> error."""
    return FALLBACK_API_ERROR if isinstance(exc, _PROGRAMMING_ERRORS) else FALLBACK_ERROR


def classify_sslyze_import_error(
    exc: ImportError | None,
) -> tuple[str, str | None]:
    """(reason, exc_type) for a scanner's failed ``from sslyze import ...``.

    Phase 246 code review WR-02 (D-12 lists ImportError as a programming
    error). sslyze itself not installed (a ModuleNotFoundError naming the
    ``sslyze`` package), or no recorded import error, is ``unavailable``.
    Anything else means sslyze is installed but cannot be imported: a missing
    nassl wheel, a renamed top-level name, an ABI break. That is
    ``api_error``, which writes the marker and warns once per scan, because
    sslyze is a core dependency and this is the silent 5.29.x class.
    """
    if exc is None:
        return FALLBACK_UNAVAILABLE, None
    if isinstance(exc, ModuleNotFoundError) and exc.name == "sslyze":
        return FALLBACK_UNAVAILABLE, None
    return FALLBACK_API_ERROR, type(exc).__name__
