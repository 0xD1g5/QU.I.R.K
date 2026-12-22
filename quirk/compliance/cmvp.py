"""CMVP attestation feed — Phase 81.

Public surface:
  - STALENESS_THRESHOLD_DAYS: int = 90 (mirrors QRAMM)
  - is_cmvp_cache_stale(today=None) -> bool
  - coverage_for_algorithm(name) -> list[dict]   (Active modules only)
  - historical_for_algorithm(name) -> list[dict]
  - lapsed_active_certificates(today=None) -> list[str]
  - normalize_for_cmvp_lookup(name) -> str | None
  - refresh_cache(dry_run=False) -> dict
  - CMVPRefreshNetworkError, CMVPRefreshParseError

v4.10-D-01 (permanent invariant): NEVER emit ``"certified": True`` anywhere in
this module. Coverage is purely informational (list of CMVP module names) —
algorithm-name matching alone is insufficient to claim certification. The
CMVP-07 AST gate (Plan 81-04) enforces this at CI.

Cache file: ``quirk/compliance/cmvp_cache.json`` (committed snapshot).
Source URL: NIST CMVP search page (FIPS 140-3 Active modules).
"""
from __future__ import annotations

import csv
import datetime
import json
import logging
import os
import re
import tempfile
import time
from importlib.resources import files as _ir_files
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Module-level constants
# ---------------------------------------------------------------------------

STALENESS_THRESHOLD_DAYS: int = 90  # mirror QRAMM 90-day cadence

CMVP_SEARCH_URL = (
    "https://csrc.nist.gov/projects/cryptographic-module-validation-program"
    "/validated-modules/search"
)
CMVP_CERT_URL = (
    "https://csrc.nist.gov/projects/cryptographic-module-validation-program"
    "/certificate/{n}"
)

_UA = "QU.I.R.K. CMVP refresh (https://github.com/quirk-project/quirk)"
_CACHE_PATH = Path(__file__).parent / "cmvp_cache.json"
_CURATED_CSV_PATH = Path(__file__).parent / "cmvp_curated.csv"

# Module-level cache; populated lazily by _load_cache().
_CACHE: Optional[dict] = None


# ---------------------------------------------------------------------------
# Custom exceptions
# ---------------------------------------------------------------------------

class CMVPRefreshNetworkError(RuntimeError):
    """Raised when the CMVP refresh cannot reach csrc.nist.gov.
    Maps to error code CMVP-REFRESH-NETWORK."""


class CMVPRefreshParseError(RuntimeError):
    """Raised when the CMVP search/cert page does not match expected selectors.
    Maps to error code CMVP-REFRESH-PARSE."""


class _CMVPStatusParseError(CMVPRefreshParseError):
    """A page's Status / Sunset Date value is present but invalid (Phase 263
    D-15). Never masked by the prior-cache fallback, which only covers a page
    that publishes no value at all."""


class CMVPCacheSchemaError(ValueError):
    """Raised by ``_load_cache`` when cmvp_cache.json fails validation.

    Phase 263 D-14: validation used ``assert``, which ``python -O`` strips, so a
    malformed cache could load silently. This is an explicit exception.
    """


# Certificate statuses CSRC publishes (Phase 263 D-14).
CMVP_STATUSES: tuple[str, ...] = ("Active", "Historical", "Revoked")


class CMVPRefreshEmptyError(RuntimeError):
    """Raised when a non-dry-run refresh produced zero modules.

    Phase 243 CR-01: an empty module list is never written over the cache, so
    the existing file and its ``last_verified`` attestation stay untouched.
    Maps to error code CMVP-REFRESH-NO-CHANGES."""


# ---------------------------------------------------------------------------
# Cache loader (runtime assertion validation, per RESEARCH §Cache Schema)
# ---------------------------------------------------------------------------

def _load_cache(force_reload: bool = False) -> dict:
    """Load and validate cmvp_cache.json. Cached at module scope after first call.

    Uses importlib.resources for the read path so the cache file is accessible
    from both source-checkout and wheel installs (STAB-02 / D-08).

    Override hook: if the module-level _CACHE_PATH has been replaced (e.g. by a
    test monkeypatch) we fall back to reading it directly so that unit tests can
    supply a temporary cache without touching the real package resource.
    The write path (refresh_cache) always uses _CACHE_PATH — refresh is a
    developer-only tool intended for source-checkout use (Pitfall 2).
    """
    global _CACHE
    if _CACHE is not None and not force_reload:
        return _CACHE
    # Use _CACHE_PATH directly when it has been patched away from the package
    # default (e.g. in tests); otherwise prefer importlib.resources for
    # wheel-safe resource loading.
    _default_path = Path(__file__).parent / "cmvp_cache.json"
    if _CACHE_PATH != _default_path:
        # Monkeypatched path — must exist; if absent the patch is incorrect,
        # not a signal to fall through to the real production cache (IN-03).
        if not _CACHE_PATH.exists():
            raise FileNotFoundError(
                f"Monkeypatched _CACHE_PATH does not exist: {_CACHE_PATH}"
            )
        _text = _CACHE_PATH.read_text(encoding="utf-8")
    else:
        _text = (
            _ir_files("quirk.compliance")
            .joinpath("cmvp_cache.json")
            .read_text(encoding="utf-8")
        )
    data = json.loads(_text)
    for top in ("last_verified", "source_url", "modules"):
        if top not in data:
            raise CMVPCacheSchemaError(f"cmvp_cache missing {top!r}")
    # parseable ISO date
    try:
        datetime.date.fromisoformat(data["last_verified"])
    except (TypeError, ValueError) as e:
        raise CMVPCacheSchemaError(f"cmvp_cache last_verified not ISO: {e}") from e
    for m in data["modules"]:
        cert = m.get("certificate_number", "?")
        for key in ("certificate_number", "vendor", "name", "fips_level", "algorithms"):
            if key not in m:
                raise CMVPCacheSchemaError(
                    f"cmvp_cache module missing key {key!r} (certificate {cert})"
                )
        if not isinstance(m["algorithms"], list):
            raise CMVPCacheSchemaError(
                f"cmvp_cache module {cert}: algorithms is not a list"
            )
        status = m.get("status")
        if status not in CMVP_STATUSES:
            raise CMVPCacheSchemaError(
                f"cmvp_cache module {cert}: status {status!r} not in {CMVP_STATUSES}"
            )
        if "sunset_date" not in m:
            raise CMVPCacheSchemaError(
                f"cmvp_cache module {cert}: missing 'sunset_date'"
            )
        sunset = m["sunset_date"]
        if sunset is not None:
            try:
                datetime.date.fromisoformat(sunset)
            except (TypeError, ValueError) as e:
                raise CMVPCacheSchemaError(
                    f"cmvp_cache module {cert}: sunset_date {sunset!r} is not ISO: {e}"
                ) from e
        if status != "Active" and sunset is not None:
            raise CMVPCacheSchemaError(
                f"cmvp_cache module {cert}: non-Active module has a sunset_date"
            )
    _CACHE = data
    return _CACHE


def staleness_days(today: Optional[datetime.date] = None) -> int:
    """Return the age of the cache in days (today - last_verified)."""
    reference = today or datetime.date.today()
    last_verified = datetime.date.fromisoformat(_load_cache()["last_verified"])
    return (reference - last_verified).days


def lapsed_active_certificates(
    today: Optional[datetime.date] = None,
) -> list[str]:
    """Phase 263 D-14: certificate numbers of Active modules whose sunset_date
    is strictly before ``today`` (default: resolve_today, honouring
    QUIRK_CI_STALENESS_OVERRIDE_DATE). Test-gate helper; reports never call it.
    """
    if today is None:
        from quirk.util.staleness import resolve_today
        today = resolve_today("CMVP sunset")
    lapsed = []
    for m in _load_cache().get("modules", []):
        sunset = m.get("sunset_date")
        if m.get("status") == "Active" and sunset:
            if datetime.date.fromisoformat(sunset) < today:
                lapsed.append(m["certificate_number"])
    return lapsed


def is_cmvp_cache_stale(today: Optional[datetime.date] = None) -> bool:
    """Phase 81 CMVP-04: True when cache age > STALENESS_THRESHOLD_DAYS.

    Boundary: strict greater-than (matches QRAMM 90-day pattern). Exactly
    90 days is NOT stale.
    """
    return staleness_days(today) > STALENESS_THRESHOLD_DAYS


# ---------------------------------------------------------------------------
# Algorithm name normalization (D-81-R6 / RESEARCH §Algorithm Name Normalization)
# ---------------------------------------------------------------------------

# Map from lowercased QUIRK mode-specific names to CAVP family names used by CMVP.
# Names absent from this map (e.g. ChaCha20-Poly1305) intentionally yield None
# so coverage_for_algorithm() returns [] -> "Not in CMVP catalog".
_FAMILY_MAP: dict[str, Optional[str]] = {
    # symmetric — AES family
    "aes": "AES",
    "aes-128-gcm": "AES",
    "aes-192-gcm": "AES",
    "aes-256-gcm": "AES",
    "aes-128-cbc": "AES",
    "aes-192-cbc": "AES",
    "aes-256-cbc": "AES",
    "aes-128-ctr": "AES",
    "aes-192-ctr": "AES",
    "aes-256-ctr": "AES",
    "aes128-ctr": "AES",
    "aes192-ctr": "AES",
    "aes256-ctr": "AES",
    "aes128-cbc": "AES",
    "aes192-cbc": "AES",
    "aes256-cbc": "AES",
    "aes128-gcm@openssh.com": "AES",
    "aes256-gcm@openssh.com": "AES",
    "aes-cbc": "AES",
    "aes-ctr": "AES",
    "aes-gcm": "AES",

    # legacy symmetric
    "3des": "TripleDES",
    "triple-des": "TripleDES",
    "des-ede3-cbc": "TripleDES",

    # asymmetric / signature — RSA
    "rsa": "RSA",
    "rsa-sha2-256": "RSA",
    "rsa-sha2-512": "RSA",
    "ssh-rsa": "RSA",

    # asymmetric / signature — ECDSA
    "ecdsa": "ECDSA",
    "ecdsa-sha2-nistp256": "ECDSA",
    "ecdsa-sha2-nistp384": "ECDSA",
    "ecdsa-sha2-nistp521": "ECDSA",

    # asymmetric / signature — DSA (legacy)
    "dsa": "DSA",
    "ssh-dss": "DSA",

    # EdDSA
    "ed25519": "EdDSA",
    "ssh-ed25519": "EdDSA",
    "ed448": "EdDSA",

    # KEX / KAS
    "ecdh-sha2-nistp256": "KAS",
    "ecdh-sha2-nistp384": "KAS",
    "ecdh-sha2-nistp521": "KAS",
    "diffie-hellman-group14-sha256": "KAS",
    "diffie-hellman-group16-sha512": "KAS",
    "curve25519-sha256": "KAS",

    # PQC KEMs
    "mlkem768x25519-sha256": "ML-KEM",
    "ml-kem": "ML-KEM",
    "ml-kem-768": "ML-KEM",
    "ml-kem-1024": "ML-KEM",
    "sntrup761x25519-sha512": None,  # not NIST-validated -> []

    # hashes
    "sha-256": "SHS",
    "sha-384": "SHS",
    "sha-512": "SHS",
    "sha-224": "SHS",
    "sha2-256": "SHS",
    "sha2-384": "SHS",
    "sha2-512": "SHS",
    "sha256": "SHS",
    "sha384": "SHS",
    "sha512": "SHS",
    "sha3-256": "SHA-3",
    "sha3-384": "SHA-3",
    "sha3-512": "SHA-3",

    # MACs
    "hmac": "HMAC",
    "hmac-sha2-256": "HMAC",
    "hmac-sha2-512": "HMAC",
    "hmac-sha256": "HMAC",
    "hmac-sha512": "HMAC",

    # DRBG
    "drbg": "DRBG",
    "hash-drbg": "DRBG",
    "hmac-drbg": "DRBG",
    "ctr-drbg": "DRBG",

    # explicitly non-CMVP-approved -> None
    "chacha20-poly1305": None,
    "chacha20": None,
    "chacha20-poly1305@openssh.com": None,
}


def normalize_for_cmvp_lookup(name: str) -> Optional[str]:
    """Map a QU.I.R.K. mode-specific algorithm name to its CMVP CAVP family name.

    Returns None for algorithms not present in the CMVP catalog
    (e.g. ChaCha20-Poly1305, sntrup761). Caller renders "Not in CMVP catalog".
    """
    if not name:
        return None
    key = name.strip().lower()
    # Direct dict lookup first.
    if key in _FAMILY_MAP:
        return _FAMILY_MAP[key]

    # Regex fallbacks — order matters.
    if re.match(r"^aes[-_]?(\d+)?", key):
        return "AES"
    if re.match(r"^(rsa|ssh-rsa)", key):
        return "RSA"
    if re.match(r"^ecdsa", key):
        return "ECDSA"
    # 263 review iteration 2 WR-01: a sized DSA key name (``DSA-1024``) is the
    # DSA family, as the bare name already is through _FAMILY_MAP.
    if re.fullmatch(r"dsa[-_]\d{1,6}", key):
        return "DSA"
    if re.match(r"^ecdh", key):
        return "KAS"
    if re.match(r"^(diffie-hellman|dh-group)", key):
        return "KAS"
    if re.match(r"^(ed25519|ed448|ssh-ed)", key):
        return "EdDSA"
    if re.match(r"^sha3[-_]", key):
        return "SHA-3"
    if re.match(r"^sha[-_]?\d+", key) or re.match(r"^sha2[-_]?\d+", key):
        return "SHS"
    if re.match(r"^hmac", key):
        return "HMAC"
    if re.match(r"^(3des|des-ede3|tripledes|triple-des)", key):
        return "TripleDES"
    if re.match(r"^(hash-|hmac-|ctr-)?drbg", key):
        return "DRBG"
    if re.match(r"^ml-?kem", key):
        return "ML-KEM"
    if re.match(r"^ml-?dsa", key):
        return "ML-DSA"
    if re.match(r"^slh-?dsa", key):
        return "SLH-DSA"

    return None


# ---------------------------------------------------------------------------
# Coverage query
# ---------------------------------------------------------------------------

def _modules_for_family(name: str, statuses: tuple[str, ...]) -> list[dict]:
    """Shared lookup: modules of the given ``statuses`` whose algorithms include
    the CAVP family of ``name``, ordered 140-3 first then module_version desc.

    Matches on ``m.get("status")`` so a module with no status is never Active.
    Never raises; returns [] for unmapped names or an unavailable cache.
    """
    family = normalize_for_cmvp_lookup(name)
    if family is None:
        return []
    try:
        cache = _load_cache()
    except (FileNotFoundError, json.JSONDecodeError, CMVPCacheSchemaError) as e:
        logger.warning("CMVP cache unavailable: %s", e)
        return []
    matches = [
        m for m in cache.get("modules", [])
        if m.get("status") in statuses and family in m.get("algorithms", [])
    ]
    fips_first = [m for m in matches if m.get("fips_level") == "140-3"]
    fips_first.sort(key=lambda m: m.get("module_version", "") or "", reverse=True)
    others = [m for m in matches if m.get("fips_level") != "140-3"]
    others.sort(key=lambda m: m.get("module_version", "") or "", reverse=True)
    return fips_first + others


def coverage_for_algorithm(name: str) -> list[dict]:
    """Return the ACTIVE CMVP modules whose algorithms include the CAVP family
    of ``name``. Phase 263 D-17: Historical and Revoked modules are never
    returned (and a module with no status is not Active). Ordered by:
      1. fips_level == "140-3" first
      2. module_version (descending lexicographic) as a recency proxy

    Returns [] for algorithm names absent from the CMVP catalog
    (e.g. ChaCha20-Poly1305) and for unknown names (never raises).

    The returned dicts contain ONLY informational fields (module name, vendor,
    cert number, fips_level, algorithms list). v4.10-D-01: this function NEVER
    returns a ``"certified"`` flag.
    """
    return _modules_for_family(name, ("Active",))


def historical_for_algorithm(name: str) -> list[dict]:
    """Return HISTORICAL CMVP modules for the family of ``name``, same ordering
    as ``coverage_for_algorithm``. Listed for transparency only: a Historical
    certificate is never current coverage (Phase 263 D-17). v4.10-D-01 still
    holds: no ``"certified"`` key is ever returned.
    """
    return _modules_for_family(name, ("Historical",))


# ---------------------------------------------------------------------------
# Refresh logic
# ---------------------------------------------------------------------------

def _today_iso() -> str:
    return datetime.date.today().isoformat()


def _read_curated_cert_numbers() -> list[str]:
    """Read certificate numbers from cmvp_curated.csv (first column after header)."""
    if not _CURATED_CSV_PATH.exists():
        return []
    nums: list[str] = []
    with _CURATED_CSV_PATH.open() as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            n = (row.get("certificate_number") or "").strip()
            if n:
                nums.append(n)
    return nums


def _fetch_search_index(client) -> list[dict]:
    """Fetch the CMVP search index page and return parsed rows.

    Raises CMVPRefreshParseError if the expected table is absent.
    """
    import httpx  # local import to keep module import cheap
    from bs4 import BeautifulSoup

    resp = client.get(
        CMVP_SEARCH_URL,
        params={
            "SearchMode": "Basic",
            "Standard": "140-3",
            "CertificateStatus": "Active",
            "displayall": "1",
        },
        headers={"User-Agent": _UA},
    )
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")
    table = soup.find("table", id="searchResultsTable")
    if table is None:
        raise CMVPRefreshParseError(
            "searchResultsTable not found in NIST response — page structure may have changed"
        )
    rows: list[dict] = []
    if not table.tbody:
        return rows
    for tr in table.tbody.find_all("tr"):
        link = tr.find("a", id=lambda v: v and v.startswith("cert-number-link"))
        if not link:
            continue
        cert_no = link.get_text(strip=True)
        tds = tr.find_all("td")
        rows.append({
            "certificate_number": cert_no,
            "vendor": tds[1].get_text(strip=True) if len(tds) > 1 else "",
            "name": tds[2].get_text(strip=True) if len(tds) > 2 else "",
            "module_type": tds[3].get_text(strip=True) if len(tds) > 3 else "",
        })
    return rows


# ---------------------------------------------------------------------------
# RVW-022: CAVP algorithm extraction.
#
# CMVP certificate pages come in two shapes, and which one you get varies PER
# CERTIFICATE, not per FIPS level (cert 4523 and cert 4884 are both 140-3; only
# 4523 has the table). The original parser knew only the table shape and
# returned [] for the other, silently emptying the algorithm list of every
# module it could not read.
#
#   Shape A — `table#fips-algo-table`, whose `td.text-nowrap` cells already
#             hold CAVP *family* names ("AES", "SHS", "KTS").
#   Shape B — a `div.row.padrow` field labelled "Approved Algorithms", whose
#             rows hold *variant* names ("AES-CBC", "SHA2-256", "Counter DRBG").
#
# Shape B must be folded to families, because `coverage_for_algorithm()` does an
# exact `family in module["algorithms"]` membership test — storing variants
# would silently make every lookup miss.
#
# The rules below are ordered and evidence-based: every target family on the
# right was observed as a literal cell value in a Shape-A table (cert 4523
# yields AES, CKG, CVL, DRBG, ECDSA, ENT, HMAC, KAS, KBKDF, KDA, KTS, KTS-RSA,
# RSA, SHS), so none of them is invented vocabulary. Order matters: "HMAC DRBG"
# is a DRBG, not an HMAC.
# ---------------------------------------------------------------------------

_CAVP_FAMILY_RULES: tuple[tuple[str, str], ...] = (
    ("drbg", "DRBG"),                    # "Counter DRBG", "HMAC DRBG" — before HMAC
    ("conditioning component", "ENT"),   # SP800-90B entropy conditioning
    ("aes", "AES"),
    ("hmac", "HMAC"),
    ("ecdsa", "ECDSA"),
    ("eddsa", "EdDSA"),
    ("rsa", "RSA"),
    ("kas", "KAS"),
    ("kts", "KTS"),
    ("kda", "KDA"),
    ("kdf sp800-108", "KBKDF"),          # key-based KDF — before the generic KDF rule
    ("kbkdf", "KBKDF"),
    ("kdf", "CVL"),                      # KDF SSH/TLS/IKEv2/SNMP are component validations
    ("sha3-", "SHA-3"),                  # before the generic SHA rule
    ("sha-3", "SHA-3"),
    ("sha", "SHS"),                      # "SHA-1", "SHA2-256"
    ("triple", "TripleDES"),
    ("tdes", "TripleDES"),
    ("ckg", "CKG"),
    ("ent", "ENT"),
)


def _cavp_label_to_family(label: str) -> Optional[str]:
    """Fold a CAVP variant label into its family name, or None if unrecognised.

    Unrecognised labels are dropped rather than guessed — a wrong family silently
    changes which modules a client's report claims cover an algorithm, which is
    worse than omitting one.
    """
    key = (label or "").strip().lower()
    if not key:
        return None
    for needle, family in _CAVP_FAMILY_RULES:
        if key.startswith(needle) or needle in key:
            return family
    return None


# CMVP prints the same family under more than one spelling. `coverage_for_algorithm()`
# matches by exact string against whatever `normalize_for_cmvp_lookup()` returns, so a
# module cached under a non-canonical spelling is silently invisible to that lookup —
# six modules were cached as "Triple-DES" and could never match a 3DES query. Canonical
# spellings here are the ones normalize_for_cmvp_lookup() emits.
_FAMILY_SPELLING_CANON: dict[str, str] = {
    "triple-des": "TripleDES",
    "tripledes": "TripleDES",
    "3des": "TripleDES",
    "sha3": "SHA-3",
    "sha-3": "SHA-3",
}


def _canonical_families(names) -> list[str]:
    """Deduplicate, drop blanks, and fold spelling variants to canonical form."""
    out = set()
    for raw in names:
        name = (raw or "").strip()
        if not name:
            continue
        out.add(_FAMILY_SPELLING_CANON.get(name.lower(), name))
    return sorted(out)


def _extract_algorithms(soup) -> tuple[list[str], str]:
    """Return (family_names, strategy) for a parsed certificate page.

    strategy is "table", "approved-field", or "none". A "none" result means the
    page published no algorithm data this parser can see — the caller must treat
    that as a parse failure, never as "this module has no algorithms".
    """
    algo_table = soup.find("table", id="fips-algo-table")
    if algo_table:
        families = [
            cell.get_text(strip=True)
            for tr in algo_table.find_all("tr")
            for cell in [tr.find("td", class_="text-nowrap")]
            if cell
        ]
        families = _canonical_families(families)
        if families:
            return families, "table"

    for row in soup.select("div.row.padrow"):
        lbl = row.select_one("div.col-md-3")
        if not (lbl and lbl.get_text(strip=True) == "Approved Algorithms"):
            continue
        val = row.select_one("div.col-md-9")
        if val is None:
            continue
        families = set()
        for block in val.select("div.row.striped"):
            name_div = block.select_one("div.row > div.col-md-3")
            if name_div is None:
                continue
            family = _cavp_label_to_family(name_div.get_text(strip=True))
            if family:
                families.add(family)
        families = _canonical_families(families)
        if families:
            return families, "approved-field"

    return [], "none"


def _fetch_cert_detail(client, cert_no: str) -> dict:
    """Fetch a single certificate detail page and return the parsed module dict.

    RVW-022: raises CMVPRefreshParseError when the page publishes no algorithm
    data in either known shape. The previous behaviour — returning an empty
    algorithm list — meant a layout change on NIST's side silently wiped the
    compliance evidence backing a client attestation, with no error anywhere.
    """
    from bs4 import BeautifulSoup

    resp = client.get(
        CMVP_CERT_URL.format(n=cert_no),
        headers={"User-Agent": _UA},
    )
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "lxml")

    def _field_by_label(label: str) -> Optional[str]:
        for row in soup.select("div.row.padrow"):
            lbl = row.select_one("div.col-md-3")
            val = row.select_one("div.col-md-9")
            if lbl and val and lbl.get_text(strip=True) == label:
                return val.get_text(strip=True)
        return None

    name_div = soup.select_one("div.col-md-9#module-name")
    name = name_div.get_text(strip=True) if name_div else (_field_by_label("Module Name") or "")
    standard_div = soup.select_one("div.col-md-9#module-standard")
    standard = (
        standard_div.get_text(" ", strip=True) if standard_div
        else (_field_by_label("Standard") or "")
    )
    fips_level = "140-3" if "140-3" in standard else ("140-2" if "140-2" in standard else "unknown")
    version = _field_by_label("Version") or ""
    overall_level = _field_by_label("Overall Level") or ""

    status = _field_by_label("Status")
    if status is not None and status not in CMVP_STATUSES:
        raise _CMVPStatusParseError(
            f"CMVP certificate {cert_no}: Status {status!r} is not one of "
            f"{CMVP_STATUSES}; re-verify the page at {CMVP_CERT_URL.format(n=cert_no)}"
        )
    sunset_raw = _field_by_label("Sunset Date")
    sunset_date: Optional[str] = None
    if sunset_raw:
        try:
            sunset_date = datetime.datetime.strptime(sunset_raw, "%m/%d/%Y").date().isoformat()
        except ValueError as e:
            raise _CMVPStatusParseError(
                f"CMVP certificate {cert_no}: Sunset Date {sunset_raw!r} is not MM/DD/YYYY"
            ) from e

    algorithms, strategy = _extract_algorithms(soup)
    if strategy == "none":
        raise CMVPRefreshParseError(
            f"CMVP certificate {cert_no}: no algorithm data found. Expected "
            f"either table#fips-algo-table or an 'Approved Algorithms' field. "
            f"Refusing to report this module as having zero algorithms — "
            f"re-verify the page layout at {CMVP_CERT_URL.format(n=cert_no)}"
        )

    return {
        "name": name,
        "module_version": version,
        "fips_level": fips_level,
        "overall_level": overall_level,
        "status": status,
        "sunset_date": sunset_date,
        "algorithms": algorithms,
        "algorithms_source": strategy,
    }


def _atomic_write_json(path: Path, data: dict) -> None:
    """Write JSON atomically: tempfile in same dir, then os.replace."""
    fd, tmp_name = tempfile.mkstemp(
        prefix=".cmvp_cache.", suffix=".json.tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh, indent=2, sort_keys=False)
            fh.write("\n")
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _diff_caches(old: dict, new: dict) -> dict:
    """Compute added/removed/changed certificate numbers between two caches."""
    old_by_cert = {m["certificate_number"]: m for m in old.get("modules", [])}
    new_by_cert = {m["certificate_number"]: m for m in new.get("modules", [])}
    added = sorted(set(new_by_cert) - set(old_by_cert))
    removed = sorted(set(old_by_cert) - set(new_by_cert))
    changed = []
    # 263 review WR-03: a status or sunset move (e.g. Active -> Historical)
    # shrinks coverage, so it must show as Changed, not only an algorithm edit.
    for cert in sorted(set(old_by_cert) & set(new_by_cert)):
        for field in ("algorithms", "status", "sunset_date"):
            if old_by_cert[cert].get(field) != new_by_cert[cert].get(field):
                changed.append(cert)
                break
    return {"added": added, "removed": removed, "changed": changed}


def refresh_cache(dry_run: bool = False) -> dict:
    """Fetch curated CMVP modules from NIST; write/preview cmvp_cache.json.

    Returns:
      - dry_run=True: a diff dict {'added': [...], 'removed': [...], 'changed': [...],
        'status_preserved': [...]} and writes nothing. ``status_preserved`` names
        certificates whose status or sunset date was kept from the prior cache
        because the page had none (logged as a warning in both modes).
      - dry_run=False: the new cache dict; writes cmvp_cache.json atomically.

    Raises:
      CMVPRefreshNetworkError: any httpx transport / HTTP error.
      CMVPRefreshParseError:   expected page structure missing.
      CMVPRefreshEmptyError:   dry_run=False and the refresh produced zero
                               modules; nothing is written.
    """
    try:
        import httpx
    except ImportError as e:  # pragma: no cover
        raise CMVPRefreshNetworkError(f"httpx failed to import (a core dependency; reinstall quirk-scanner): {e}") from e

    curated = _read_curated_cert_numbers()
    if not curated:
        logger.warning("cmvp_curated.csv has no certificate numbers; refresh will be empty")

    # RVW-022: a refresh must never be able to DELETE evidence. Where NIST no
    # longer publishes a module's algorithms in any shape this parser knows,
    # _fetch_cert_detail raises; we then keep the previously-verified list and
    # record the certificate in `preserved`, rather than either aborting the
    # whole refresh or writing an empty list over good data.
    try:
        prior = {m["certificate_number"]: m for m in _load_cache().get("modules", [])}
    except Exception:
        prior = {}
    preserved: list[str] = []
    # 263 review WR-02: certificates whose status/sunset came from the prior
    # cache rather than the page. Logged and returned by the dry-run, never silent.
    status_preserved: list[str] = []

    modules: list[dict] = []
    timeout = httpx.Timeout(15.0, connect=5.0)
    try:
        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            index = {r["certificate_number"]: r for r in _fetch_search_index(client)}
            for cert_no in curated:
                base = index.get(cert_no, {})
                previous = prior.get(cert_no, {})
                try:
                    detail = _fetch_cert_detail(client, cert_no)
                    algorithms = detail.get("algorithms", [])
                except _CMVPStatusParseError:
                    raise
                except CMVPRefreshParseError:
                    previous_algorithms = previous.get("algorithms") or []
                    if not previous_algorithms:
                        # Nothing on the page and nothing to fall back on —
                        # this is a genuine, unrecoverable parse failure.
                        raise
                    logger.warning(
                        "CMVP cert %s: no algorithm data on the page; keeping the "
                        "%d previously-verified algorithms rather than emptying them",
                        cert_no, len(previous_algorithms),
                    )
                    preserved.append(cert_no)
                    detail = {}
                    algorithms = previous_algorithms
                # Phase 263 D-15: status/sunset come from the page; where the page
                # lacks them keep the prior (hand-verified) values, never erase.
                status = detail.get("status") or previous.get("status")
                if status not in CMVP_STATUSES:
                    raise CMVPRefreshParseError(
                        f"CMVP certificate {cert_no}: no Status on the page and no "
                        f"prior cache entry to keep. Refusing to write a module "
                        f"without a status; re-verify by hand on CSRC."
                    )
                if status != "Active":
                    sunset_date = None
                else:
                    sunset_date = detail.get("sunset_date") or previous.get("sunset_date")
                carried = []
                if not detail.get("status"):
                    carried.append("Status")
                if status == "Active" and not detail.get("sunset_date") and sunset_date:
                    carried.append("Sunset Date")
                if carried:
                    logger.warning(
                        "CMVP cert %s: no %s on the page; keeping the prior cached "
                        "value (status=%r, sunset_date=%r). This field was NOT re-read.",
                        cert_no, " / ".join(carried), status, sunset_date,
                    )
                    status_preserved.append(cert_no)
                modules.append({
                    "certificate_number": cert_no,
                    "vendor": base.get("vendor", ""),
                    "name": detail.get("name") or previous.get("name") or base.get("name", ""),
                    "module_version": detail.get("module_version", previous.get("module_version", "")),
                    "fips_level": detail.get("fips_level", previous.get("fips_level", "unknown")),
                    "overall_level": detail.get("overall_level", previous.get("overall_level", "")),
                    "status": status,
                    "sunset_date": sunset_date,
                    "algorithms": algorithms,
                })
                time.sleep(0.1)  # politeness between detail-page requests
    except CMVPRefreshParseError:
        raise
    except httpx.HTTPError as e:
        raise CMVPRefreshNetworkError(
            f"CMVP refresh failed during HTTP fetch: {e}"
        ) from e
    except Exception as e:
        # Re-wrap any other transport-layer failure as a network error.
        if isinstance(e, CMVPRefreshNetworkError):
            raise
        raise CMVPRefreshNetworkError(
            f"Unexpected CMVP refresh failure: {e}"
        ) from e

    new_cache = {
        "schema_version": "1.1",
        "last_verified": _today_iso(),
        "source_url": CMVP_SEARCH_URL,
        "modules": modules,
    }

    if dry_run:
        try:
            old = _load_cache(force_reload=True)
        except (FileNotFoundError, json.JSONDecodeError, CMVPCacheSchemaError):
            old = {"modules": []}
        diff = _diff_caches(old, new_cache)
        diff["status_preserved"] = sorted(status_preserved)
        return diff

    if not modules:
        # Phase 243 CR-01 (RVW-022 class): writing an empty module list would
        # replace verified evidence with nothing and stamp a fresh
        # last_verified on it. Refuse; the existing cache stays untouched.
        raise CMVPRefreshEmptyError(
            "CMVP refresh produced 0 modules; nothing was written and the "
            "existing cache file is unchanged."
        )

    _atomic_write_json(_CACHE_PATH, new_cache)
    # Invalidate the in-memory cache so subsequent calls see the new data.
    global _CACHE
    _CACHE = None
    return new_cache
