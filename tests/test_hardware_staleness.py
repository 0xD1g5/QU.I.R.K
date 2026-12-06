"""Phase 127 — HWCOMPAT-02 staleness gate, override, and boundary tests."""
from __future__ import annotations

import copy
import datetime
import os
from collections.abc import Mapping
from pathlib import Path

import pytest


# ------------ shape helpers (Phase 203, D-02) ------------

# D-02 part 1: ``last_verified`` is a REQUIRED per-entry key. Every entry carried
# one before Phase 203, but nothing *required* it — so a 9th vendor could be added
# without one, silently reintroducing the borrowed-attestation hazard that D-01
# exists to close.
_ENTRY_REQUIRED_KEYS = frozenset(
    {
        "vendor",
        "model_pattern",
        "pqc_status",
        "eol_date",
        "last_verified",
        "source_url",
        "notes",
        # Phase 253 D-13/D-16: a URL-independent document identity per entry.
        "doc_ids",
    }
)


def _missing_entry_keys(matrix: dict) -> dict:
    """Map ``vendor -> missing required keys`` for every deficient entry.

    Returns an empty mapping when every entry carries the full required key set.
    Takes a matrix-shaped dict rather than reading the module global so the rule
    can be exercised against a violating fixture (see the violation tests below)
    — a rule that has never been observed failing is not a safeguard.
    """
    missing: dict = {}
    for entry in matrix["entries"]:
        absent = _ENTRY_REQUIRED_KEYS - set(entry.keys())
        if absent:
            missing[entry.get("vendor", "<entry with no vendor field>")] = absent
    return missing


def _top_level_min_violation(matrix: dict) -> str | None:
    """Return ``None`` when the top-level date equals ``min()`` of the entry dates.

    Otherwise return a self-documenting failure message.

    D-01/D-02 part 2. The top-level ``last_verified`` is a COMPUTED value — the
    oldest per-vendor attestation — never a date bumped in its own right. That is
    what makes the staleness gate structurally unable to read greener than the
    weakest vendor: one vendor's real re-verification can never cover another
    vendor's unverified entry. The answer is regenerated from the entry data on
    every run rather than trusted from a convention.
    """
    observed = datetime.date.fromisoformat(matrix["last_verified"])
    entry_dates = {
        entry["vendor"]: datetime.date.fromisoformat(entry["last_verified"])
        for entry in matrix["entries"]
    }
    expected = min(entry_dates.values())
    if observed == expected:
        return None
    weakest = sorted(v for v, d in entry_dates.items() if d == expected)
    return (
        f"HARDWARE_MATRIX['last_verified'] is {observed.isoformat()} but the oldest "
        f"per-vendor attestation is {expected.isoformat()} "
        f"(held by: {', '.join(weakest)}). "
        f"Fix quirk/scanner/hardware_meta.py: the top-level last_verified is COMPUTED "
        f"as min() of the entries' own last_verified dates and is never bumped "
        f"independently — bumping it would let one vendor's verification cover "
        f"another's unverified entry (Phase 203 D-01)."
    )


# ------------ shape test ------------

def test_hardware_matrix_shape() -> None:
    from quirk.scanner.hardware_meta import HARDWARE_MATRIX, STALENESS_THRESHOLD_DAYS

    required_keys = {"last_verified", "source_url", "entries"}
    assert required_keys.issubset(HARDWARE_MATRIX.keys()), (
        f"HARDWARE_MATRIX missing required keys: "
        f"{required_keys - set(HARDWARE_MATRIX.keys())}"
    )
    datetime.date.fromisoformat(HARDWARE_MATRIX["last_verified"])
    assert isinstance(STALENESS_THRESHOLD_DAYS, int)
    assert STALENESS_THRESHOLD_DAYS == 90
    assert len(HARDWARE_MATRIX["entries"]) >= 8  # D-10 minimum vendor set

    missing = _missing_entry_keys(HARDWARE_MATRIX)
    assert not missing, (
        f"HARDWARE_MATRIX entries missing required keys: {missing}. "
        f"Add them in quirk/scanner/hardware_meta.py — note last_verified became a "
        f"required per-entry key in Phase 203 (D-02), since the top-level date is "
        f"computed from these."
    )


def test_hardware_matrix_top_level_is_min_of_entries() -> None:
    """The top-level attestation cannot read greener than the weakest vendor.

    Phase 203 D-01/D-02. The top-level ``last_verified`` is ``min()`` of the
    per-vendor dates, so a partially-verified catalog keeps the staleness gate
    red rather than borrowing a verified vendor's date to cover an unverified
    one. The invariant is recomputed from the entry data on every run — a
    written convention is not a safeguard.
    """
    from quirk.scanner.hardware_meta import HARDWARE_MATRIX

    violation = _top_level_min_violation(HARDWARE_MATRIX)
    assert violation is None, violation


# ------------ violation detection (Phase 203, D-02 red-proof) ------------
#
# These exist because all 8 real entries shared 2026-06-13 when the invariant was
# written: min() == max() == any entry, so a green result against live data could
# not distinguish a correct implementation from several incorrect ones. Per this
# project's standing rule, an unproven green test is not evidence.


def _fixture(top_level: str, entry_dates: dict, drop_last_verified: str | None = None) -> dict:
    """Build a matrix-shaped dict: {vendor: ISO date}, optionally dropping a key."""
    entries = []
    for vendor, date_str in entry_dates.items():
        entry = {
            "vendor": vendor,
            "model_pattern": vendor,
            "pqc_status": "partial",
            "eol_date": None,
            "last_verified": date_str,
            "source_url": f"https://example.invalid/{vendor}",
            "doc_ids": [{"scheme": "title", "id": "fixture"}],
            "notes": "fixture",
        }
        if vendor == drop_last_verified:
            del entry["last_verified"]
        entries.append(entry)
    return {
        "last_verified": top_level,
        "source_url": "https://example.invalid/",
        "entries": entries,
    }


def test_missing_key_detected_when_entry_omits_last_verified() -> None:
    matrix = _fixture(
        "2026-01-01",
        {"Alpha": "2026-01-01", "Bravo": "2026-02-01", "Ghost": "2026-03-01"},
        drop_last_verified="Ghost",
    )
    missing = _missing_entry_keys(matrix)
    assert "Ghost" in missing
    assert missing["Ghost"] == {"last_verified"}


def test_min_violation_detected_when_top_level_is_newer() -> None:
    """Top-level ahead of the oldest entry — the borrowed-attestation failure."""
    matrix = _fixture(
        "2026-03-01",
        {"Alpha": "2026-01-01", "Bravo": "2026-02-01", "Charlie": "2026-03-01"},
    )
    violation = _top_level_min_violation(matrix)
    assert violation is not None
    assert "2026-01-01" in violation
    assert "Alpha" in violation
    assert "quirk/scanner/hardware_meta.py" in violation


def test_min_violation_detected_when_top_level_is_older() -> None:
    """Guards against ``<=`` written where ``==`` was meant."""
    matrix = _fixture(
        "2025-12-01",
        {"Alpha": "2026-01-01", "Bravo": "2026-02-01"},
    )
    assert _top_level_min_violation(matrix) is not None


def test_no_min_violation_when_dates_diverge_but_top_level_is_oldest() -> None:
    """Divergent-but-consistent — the case that discriminates min() from max().

    This is the shape the real catalog takes AFTER per-vendor verification:
    entries carry different dates and the top-level equals the earliest. Today's
    all-identical live data cannot catch a max()-by-mistake implementation; this
    fixture can.
    """
    matrix = _fixture(
        "2026-01-01",
        {"Alpha": "2026-01-01", "Bravo": "2026-05-05", "Charlie": "2026-09-09"},
    )
    assert _top_level_min_violation(matrix) is None


# ------------ not-stale gate ------------

def test_hardware_matrix_not_stale() -> None:
    from quirk.scanner.hardware_meta import (
        HARDWARE_MATRIX, STALENESS_THRESHOLD_DAYS,
    )
    override = os.environ.get("QUIRK_CI_STALENESS_OVERRIDE_DATE")
    today = (
        datetime.date.fromisoformat(override)
        if override
        else datetime.date.today()
    )
    last_verified = datetime.date.fromisoformat(HARDWARE_MATRIX["last_verified"])
    age = (today - last_verified).days
    assert age <= STALENESS_THRESHOLD_DAYS, (
        f"HARDWARE_MATRIX.last_verified is {age} days old "
        f"(>{STALENESS_THRESHOLD_DAYS}). "
        f"Re-verify against {HARDWARE_MATRIX['source_url']} and bump "
        f"last_verified in quirk/scanner/hardware_meta.py."
    )


# ------------ boundary tests ------------

def test_hardware_staleness_override_fresh() -> None:
    """Override to last_verified + 30 days -> FRESH."""
    from quirk.scanner.hardware_meta import HARDWARE_MATRIX, STALENESS_THRESHOLD_DAYS
    last_verified = datetime.date.fromisoformat(HARDWARE_MATRIX["last_verified"])
    fake_today = last_verified + datetime.timedelta(days=30)
    age = (fake_today - last_verified).days
    assert age <= STALENESS_THRESHOLD_DAYS


def test_hardware_staleness_override_stale() -> None:
    """Override to last_verified + 100 days -> STALE (age > 90)."""
    from quirk.scanner.hardware_meta import HARDWARE_MATRIX, STALENESS_THRESHOLD_DAYS
    last_verified = datetime.date.fromisoformat(HARDWARE_MATRIX["last_verified"])
    fake_today = last_verified + datetime.timedelta(days=100)
    age = (fake_today - last_verified).days
    assert age > STALENESS_THRESHOLD_DAYS


# ------------ doc_ids identity gate (Phase 253, D-16) ------------
#
# Every entry carries ``doc_ids``: a non-empty list of {scheme, id} dicts, each
# scheme drawn from the closed ``DOC_ID_SCHEMES`` set in hardware_meta.py. The
# id is a search key that survives a vendor moving its page (HWCAT-01). Each
# branch of the rule has its own permanent violation test below, so deleting
# any one check turns a test red.


def _doc_id_violations(matrix: dict, schemes: Mapping[str, str]) -> dict[str, list[str]]:
    """Map ``vendor -> [problem, ...]`` for every entry whose doc_ids is invalid.

    Pure: takes a matrix-shaped dict and the scheme set rather than reading the
    module globals, so each branch can be driven by a broken fixture.
    """
    violations: dict[str, list[str]] = {}
    for entry in matrix["entries"]:
        vendor = entry.get("vendor", "<entry with no vendor field>")
        problems: list[str] = []
        if "doc_ids" not in entry:
            problems.append("has no doc_ids key")
        else:
            doc_ids = entry["doc_ids"]
            if not isinstance(doc_ids, list):
                problems.append(f"doc_ids is not a list (got {type(doc_ids).__name__})")
            elif not doc_ids:
                problems.append("doc_ids is empty")
            else:
                for i, item in enumerate(doc_ids):
                    if not isinstance(item, dict):
                        problems.append(f"doc_ids[{i}] is not a dict")
                        continue
                    if "scheme" not in item:
                        problems.append(f"doc_ids[{i}] has no scheme")
                    elif item["scheme"] not in schemes:
                        problems.append(
                            f"doc_ids[{i}] scheme {item['scheme']!r} is not in DOC_ID_SCHEMES"
                        )
                    if "id" not in item:
                        problems.append(f"doc_ids[{i}] has no id")
                    elif not isinstance(item["id"], str):
                        problems.append(f"doc_ids[{i}] id is not a string")
                    elif not item["id"].strip():
                        problems.append(f"doc_ids[{i}] id is blank")
        if problems:
            violations[vendor] = problems
    return violations


def test_hardware_matrix_doc_ids_valid() -> None:
    from quirk.scanner.hardware_meta import DOC_ID_SCHEMES, HARDWARE_MATRIX

    violations = _doc_id_violations(HARDWARE_MATRIX, DOC_ID_SCHEMES)
    assert violations == {}, (
        f"HARDWARE_MATRIX doc_ids problems: {violations}. Fix "
        f"quirk/scanner/hardware_meta.py: every entry needs a non-empty doc_ids "
        f"list of {{'scheme': <one of {sorted(DOC_ID_SCHEMES)}>, 'id': <non-blank "
        f"str>}}, taken only from the entry's recorded source_url and notes "
        f"(Phase 253 D-13..D-16)."
    )


def test_doc_id_schemes_closed_set() -> None:
    from quirk.scanner.hardware_meta import DOC_ID_SCHEMES

    assert set(DOC_ID_SCHEMES) == {"f5-kb", "fortinet-docid", "hpe-docid", "spec", "title"}
    for scheme, description in DOC_ID_SCHEMES.items():
        assert isinstance(description, str) and description.strip(), scheme


def test_f5_entry_carries_both_kb_ids() -> None:
    from quirk.scanner.hardware_meta import HARDWARE_MATRIX

    f5 = next(e for e in HARDWARE_MATRIX["entries"] if e["vendor"] == "F5")
    ids = {d["id"] for d in f5["doc_ids"] if d["scheme"] == "f5-kb"}
    assert {"K000136126", "K000149577"} <= ids


def test_juniper_doc_ids_pin_the_release_the_claim_depends_on() -> None:
    """253-REVIEW IN-09: Juniper's claim is scoped to Junos OS Evolved 25.4R1 (see its notes).

    The page-title id alone ("Post-Quantum Cryptography") matches many Juniper pages and drops
    that scope, so a second title id names the release notes. Both ids are wording the entry
    already records in its source_url and notes (D-15: never a fresh fetch).
    """
    from quirk.scanner.hardware_meta import HARDWARE_MATRIX

    juniper = next(e for e in HARDWARE_MATRIX["entries"] if e["vendor"] == "Juniper")
    titles = [d["id"] for d in juniper["doc_ids"] if d["scheme"] == "title"]
    assert "Post-Quantum Cryptography" in titles
    pinned = [t for t in titles if "Junos OS Evolved 25.4R1" in t]
    assert pinned, titles
    assert "Junos OS Evolved 25.4R1" in juniper["notes"]
    assert "junos-evo-release-notes-25.4r1" in juniper["source_url"]


def test_doc_ids_have_no_runtime_reader() -> None:
    """D-18: nothing in quirk/ reads doc_ids this phase; only the catalog names it."""
    repo = Path(__file__).resolve().parent.parent
    hits = {
        path.relative_to(repo).as_posix()
        for path in (repo / "quirk").rglob("*.py")
        if "__pycache__" not in path.parts and "doc_ids" in path.read_text(encoding="utf-8")
    }
    assert hits == {"quirk/scanner/hardware_meta.py"}, hits


def _valid_doc_id_matrix() -> dict:
    return _fixture("2026-01-01", {"Alpha": "2026-01-01", "Bravo": "2026-01-01"})


def _break_bravo(mutate) -> dict[str, list[str]]:
    """Deep-copy a valid fixture, break Bravo's doc_ids once, return violations."""
    from quirk.scanner.hardware_meta import DOC_ID_SCHEMES

    matrix = copy.deepcopy(_valid_doc_id_matrix())
    assert _doc_id_violations(matrix, DOC_ID_SCHEMES) == {}
    bravo = next(e for e in matrix["entries"] if e["vendor"] == "Bravo")
    mutate(bravo)
    violations = _doc_id_violations(matrix, DOC_ID_SCHEMES)
    assert set(violations) == {"Bravo"}, violations
    return violations


def test_doc_id_violation_missing_doc_ids() -> None:
    v = _break_bravo(lambda e: e.pop("doc_ids"))
    assert v["Bravo"] == ["has no doc_ids key"]


def test_doc_id_violation_doc_ids_not_a_list() -> None:
    v = _break_bravo(lambda e: e.__setitem__("doc_ids", {"scheme": "title", "id": "x"}))
    assert v["Bravo"] == ["doc_ids is not a list (got dict)"]


def test_doc_id_violation_doc_ids_empty() -> None:
    v = _break_bravo(lambda e: e.__setitem__("doc_ids", []))
    assert v["Bravo"] == ["doc_ids is empty"]


def test_doc_id_violation_element_not_a_dict() -> None:
    v = _break_bravo(lambda e: e.__setitem__("doc_ids", ["K000136126"]))
    assert v["Bravo"] == ["doc_ids[0] is not a dict"]


def test_doc_id_violation_element_missing_scheme() -> None:
    v = _break_bravo(lambda e: e["doc_ids"][0].pop("scheme"))
    assert v["Bravo"] == ["doc_ids[0] has no scheme"]


def test_doc_id_violation_element_missing_id() -> None:
    v = _break_bravo(lambda e: e["doc_ids"][0].pop("id"))
    assert v["Bravo"] == ["doc_ids[0] has no id"]


def test_doc_id_violation_id_blank() -> None:
    v = _break_bravo(lambda e: e["doc_ids"][0].__setitem__("id", "   "))
    assert v["Bravo"] == ["doc_ids[0] id is blank"]


def test_doc_id_violation_id_not_a_string() -> None:
    v = _break_bravo(lambda e: e["doc_ids"][0].__setitem__("id", 527690))
    assert v["Bravo"] == ["doc_ids[0] id is not a string"]


def test_doc_id_violation_unknown_scheme() -> None:
    v = _break_bravo(lambda e: e["doc_ids"][0].__setitem__("scheme", "url"))
    assert v["Bravo"] == ["doc_ids[0] scheme 'url' is not in DOC_ID_SCHEMES"]
