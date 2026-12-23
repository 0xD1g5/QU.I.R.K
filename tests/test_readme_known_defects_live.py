"""Phase 256 D-28: README "Known defects" is derived from live state, not a snapshot.

The rule (``readme_known_defects_violations``):

* if ``SEVERITY_DIVERGENCES``, ``POPULATION_DIVERGENCES`` or
  ``UNBRIDGED_DASHBOARD_TITLES`` is non-empty, README must carry the "other
  findings may also differ" hedge and name every entry; if all three are empty
  the hedge must be absent (the population leg is zero with an empty ledger);
* while the LEDGER row for the custom TLS-designated-ports case is OPEN or
  DEFERRED (the ledger closes rows as DONE, never CLOSED), README must name it;
* while CAL-01 / CAL-02 are unchecked in REQUIREMENTS.md, README must name the
  dashboard's handling of calibration overrides and the scan's stored profile;
* README must carry none of the phrases for cases Phase 256 (or a later
  phase, e.g. 259's firmware CVE reach) fixed;
* README must make no unqualified parity claim.

The 5.29.0 CHANGELOG section stays a frozen snapshot
(tests/test_changelog_5290_section.py); only README tracks live state.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from quirk.dashboard.api.finding_title_bridge import (
    POPULATION_DIVERGENCES,
    SEVERITY_DIVERGENCES,
    UNBRIDGED_DASHBOARD_TITLES,
)
from tests.test_changelog_5280_section import _parity_violations

_ROOT = Path(__file__).resolve().parent.parent
_README = _ROOT / "README.md"
_LEDGER = _ROOT / ".planning" / "LEDGER.md"
_REQUIREMENTS = _ROOT / ".planning" / "REQUIREMENTS.md"

_HEDGE = "other findings may also differ"
_TLS_PORTS_ROW = "261015-xsurf-default-report-deriver-drops-tls-designated-ports"
_TLS_PORTS_PHRASE = "tls-designated ports"
_CALIBRATION_PHRASE = "calibration"
_STILL_OPEN_STATUSES = {"OPEN", "DEFERRED"}

# Cases Phase 256 fixed (or made impossible); none may survive in README.
_FIXED_CASE_PHRASES = (
    "kerberos weak-encryption",
    "dnssec findings",
    "mtls-required tls endpoint",
    "mtls-required",
    "below-high findings",
    "non-rsa certificate keys",
    # Phase 259 (HWCVE-01): SNMP/HTTP/SSH text now reaches CVE correlation.
    "carries no firmware version into cve correlation",
)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def readme_text() -> str:
    return _README.read_text(encoding="utf-8")


def _ledger_status(row_id: str) -> str | None:
    for line in _LEDGER.read_text(encoding="utf-8").splitlines():
        if line.startswith("| " + row_id + " |"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            return cells[1] if len(cells) > 1 else None
    return None


def _requirement_sources() -> list[Path]:
    # The live REQUIREMENTS.md first; at a milestone close it moves to
    # .planning/milestones/vX.Y-REQUIREMENTS.md (newest first), so look there too.
    def _version(p: Path) -> tuple[int, ...]:
        return tuple(int(n) for n in re.findall(r"\d+", p.name.split("-")[0]))

    found = (_ROOT / ".planning" / "milestones").glob("v*-REQUIREMENTS.md")
    archived = [p for _, p in sorted(((_version(p), p) for p in found), reverse=True)]
    return ([_REQUIREMENTS] if _REQUIREMENTS.is_file() else []) + archived


def _requirement_open(req_id: str) -> bool:
    pattern = re.compile(r"^- \[( |x|X)\] \*\*%s\*\*" % re.escape(req_id), re.M)
    for path in _requirement_sources():
        m = pattern.search(path.read_text(encoding="utf-8"))
        if m:
            return m.group(1) == " "
    raise AssertionError(f"{req_id} not found in REQUIREMENTS.md or an archived milestone copy")


def live_divergence_keys() -> list[str]:
    return (list(SEVERITY_DIVERGENCES) + list(POPULATION_DIVERGENCES)
            + list(UNBRIDGED_DASHBOARD_TITLES))


def readme_known_defects_violations(readme: str | None = None) -> list[str]:
    text = readme_text() if readme is None else readme
    norm = _norm(text).lower()
    out: list[str] = []

    keys = live_divergence_keys()
    if keys:
        if _HEDGE not in norm:
            out.append("divergence dicts are non-empty but README lacks the hedge")
        out += [f"README does not name live divergence {k!r}" for k in keys
                if k.lower() not in norm]
    elif _HEDGE in norm:
        out.append("all divergence dicts are empty but README still carries the hedge")

    status = _ledger_status(_TLS_PORTS_ROW)
    assert status is not None, f"LEDGER.md has no row {_TLS_PORTS_ROW}"
    if status in _STILL_OPEN_STATUSES and _TLS_PORTS_PHRASE not in norm:
        out.append("custom TLS-designated ports case is open in the ledger but README omits it")
    if status not in _STILL_OPEN_STATUSES and _TLS_PORTS_PHRASE in norm:
        out.append("custom TLS-designated ports case is closed but README still names it")

    cal_open = _requirement_open("CAL-01") or _requirement_open("CAL-02")
    if cal_open and _CALIBRATION_PHRASE not in norm:
        out.append("CAL-01/CAL-02 are unchecked but README omits the calibration case")
    if not cal_open and _CALIBRATION_PHRASE in norm:
        out.append("CAL-01/CAL-02 are done but README still names the calibration case")

    out += [f"README carries fixed-case phrase {p!r}" for p in _FIXED_CASE_PHRASES if p in norm]
    out += [f"unqualified parity claim: {ln}" for ln in _parity_violations(text)]
    return out


def test_readme_known_defects_match_live_state() -> None:
    assert readme_known_defects_violations() == []


def test_divergence_lists_are_empty() -> None:
    # 256-12 left all three empty; a new entry must also reach README (rule above).
    assert live_divergence_keys() == []


# ---- the rule itself must be falsifiable (self-tests on synthetic READMEs) ----

_GOOD = ("Known defect: merged and notification scores ignore a customized list of "
         "TLS-designated ports, and the dashboard does not apply a scan's calibration "
         "profile and overrides.")
_GOOD_CAL_DONE = ("Known defect: merged and notification scores ignore a customized "
                  "list of TLS-designated ports.")


@pytest.fixture(autouse=True)
def _pin_calibration_open(request, monkeypatch) -> None:
    # The synthetic self-tests below pin CAL-01/CAL-02 open so they stay
    # falsifiable after the live requirements close (Phase 258 close); the live
    # test reads REQUIREMENTS.md unpinned.
    if request.node.name.startswith("test_rule_") and "cal_done" not in request.node.name:
        import tests.test_readme_known_defects_live as me
        monkeypatch.setattr(me, "_requirement_open", lambda req_id: True)
    # Same for the designated-ports ledger row, which closed as DONE in v5.33
    # (267 release prep): the synthetic READMEs below name it as still open.
    if request.node.name.startswith("test_rule_") and "ports_done" not in request.node.name:
        import tests.test_readme_known_defects_live as me
        monkeypatch.setattr(me, "_ledger_status",
                            lambda row_id: "OPEN" if row_id == me._TLS_PORTS_ROW else None)


def test_rule_cal_done_rejects_the_calibration_case(monkeypatch) -> None:
    import tests.test_readme_known_defects_live as me
    monkeypatch.setattr(me, "_requirement_open", lambda req_id: False)
    assert me.readme_known_defects_violations(_GOOD_CAL_DONE) == []
    assert any("still names the calibration case" in x
               for x in me.readme_known_defects_violations(_GOOD))


def test_rule_accepts_a_correct_readme() -> None:
    assert readme_known_defects_violations(_GOOD) == []


def test_rule_rejects_the_hedge_and_fixed_cases() -> None:
    for extra in ("other findings may also differ", "Kerberos weak-encryption findings",
                  "DNSSEC findings", "an HTTP service beside an mTLS-required TLS endpoint",
                  "below-HIGH findings"):
        assert readme_known_defects_violations(_GOOD + " " + extra), extra


def test_rule_rejects_a_missing_remaining_case() -> None:
    assert readme_known_defects_violations("Known defect: none.")
    assert readme_known_defects_violations(_GOOD.replace("TLS-designated ports", "ports"))
    assert readme_known_defects_violations(_GOOD.replace("calibration", "scoring"))


def test_rule_requires_hedge_and_names_when_a_divergence_is_live(monkeypatch) -> None:
    import tests.test_readme_known_defects_live as me
    monkeypatch.setitem(me.POPULATION_DIVERGENCES, "Synthetic finding title", {"ledger": "x"})
    v = me.readme_known_defects_violations(_GOOD)
    assert any("lacks the hedge" in x for x in v)
    assert any("Synthetic finding title" in x for x in v)
    ok = _GOOD + " Synthetic finding title; other findings may also differ."
    assert me.readme_known_defects_violations(ok) == []


def test_rule_ports_done_rejects_the_closed_ports_case(monkeypatch) -> None:
    import tests.test_readme_known_defects_live as me
    monkeypatch.setattr(me, "_requirement_open", lambda req_id: False)
    monkeypatch.setattr(me, "_ledger_status", lambda row_id: "DONE")
    assert any("closed but README still names it" in x
               for x in me.readme_known_defects_violations(_GOOD_CAL_DONE))
    assert me.readme_known_defects_violations("Known defect: none.") == []
