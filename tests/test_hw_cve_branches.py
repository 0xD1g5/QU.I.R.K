"""Phase 259 HWCVE-02 (D-05 / A-02 / D-06 / D-11): multi-branch CVE entries.

CVE-2021-0283 is re-entered from the Juniper-authored CNA record
(cveawg.mitre.org/api/cve/CVE-2021-0283) plus NVD with every Junos branch.
The matrix below is the SC2 proof: one affected version per CNA branch matches,
and every fixed release the CNA ``solutions`` text names does not.

Matching is on parsed components, never string prefix: ``15.1X49`` is its own
branch and never matches ``15.1``. An entry with ``affected_branches`` and no
matching branch does not match and never takes the vendor-only "medium" path.
"""
from __future__ import annotations

import datetime
import json

import pytest

from quirk.scanner import hw_cve
from quirk.scanner.hw_cve import CVE_TABLE, CVE_TABLE_META, correlate_device

CVE_ID = "CVE-2021-0283"


def _entry_0283() -> dict:
    for entry in CVE_TABLE[("Juniper", "Junos")]:
        if entry["cve_id"] == CVE_ID:
            return entry
    raise AssertionError("CVE-2021-0283 missing from CVE_TABLE")


def _junos(version: str):
    return correlate_device("Juniper", None, version, os_family="Junos")


def _ids(result) -> list:
    return [m["cve_id"] for m in result.matches]


# One affected version per CNA branch (22 branches).
AFFECTED_PER_BRANCH = [
    ("12.3", "12.3R12-S18"),
    ("15.1", "15.1R7-S9"),
    ("16.1", "16.1R7"),
    ("16.2", "16.2R3-S2"),
    ("17.1", "17.1R2-S12"),
    ("17.2", "17.2R3-S4"),
    ("17.3", "17.3R3-S11"),
    ("17.4", "17.4R3-S5"),
    ("18.1", "18.1R3-S12"),
    ("18.2", "18.2R3-S8"),
    ("18.3", "18.3R3-S4"),
    ("18.4", "18.4R2-S8"),
    ("19.1", "19.1R3-S5"),
    ("19.2", "19.2R1-S6"),
    ("19.3", "19.3R2-S6"),
    ("19.4", "19.4R3-S4"),
    ("20.1", "20.1R2-S1"),
    ("20.2", "20.2R3-S1"),
    ("20.3", "20.3R2"),
    ("20.4", "20.4R2"),
    ("21.1", "21.1R1"),
    ("21.2", "21.2R1"),
]

# R-line rows (more specific than the bare branch).
AFFECTED_R_LINES = [
    "18.4R3-S8",
    "19.2R2",
    "19.2R2-S1",
    "19.2R3-S2",
    "19.3R3-S2",
    "20.1R3",
]

# Every fixed release in the CNA solutions text, plus 21.3R1.
FIXED_RELEASES = [
    "12.3R12-S19", "15.1R7-S10", "17.3R3-S12", "18.1R3-S13", "18.3R3-S5",
    "18.4R2-S9", "18.4R3-S9", "19.1R3-S6", "19.2R1-S7", "19.2R3-S3",
    "19.3R2-S7", "19.3R3-S3", "19.4R3-S5", "20.1R2-S2", "20.1R3-S1",
    "20.2R3-S2", "20.3R3", "20.4R2-S1", "20.4R3", "21.1R1-S1", "21.1R2",
    "21.2R1-S1", "21.2R2", "21.3R1",
]


def test_cna_branch_matrix_covers_all_22_branches():
    assert len(AFFECTED_PER_BRANCH) == 22
    assert len({b for b, _ in AFFECTED_PER_BRANCH}) == 22


@pytest.mark.parametrize("branch,version", AFFECTED_PER_BRANCH)
def test_affected_version_per_cna_branch_matches(branch, version):
    result = _junos(version)
    assert CVE_ID in _ids(result), (branch, version)
    assert result.confidence == "high"


@pytest.mark.parametrize("version", AFFECTED_R_LINES)
def test_affected_r_line_versions_match(version):
    result = _junos(version)
    assert CVE_ID in _ids(result), version
    assert result.confidence == "high"


@pytest.mark.parametrize("version", FIXED_RELEASES)
def test_fixed_release_does_not_match(version):
    result = _junos(version)
    assert CVE_ID not in _ids(result), version
    assert result.not_compared == 0, version


def test_19_2r2_s1_matches_via_gap_line():
    """19.2R2 has no fixed release on its line (CNA lists only 19.2R1-S7
    and 19.2R3-S3); NVD's CPE list names 19.2R2-S1 vulnerable."""
    result = _junos("19.2R2-S1")
    assert _ids(result) == [CVE_ID]
    assert result.confidence == "high"


@pytest.mark.parametrize("version", ["15.1F6-S12", "15.1F7", "15.1A1"])
def test_nvd_sourced_15_1_f_and_a_rows_match(version):
    result = _junos(version)
    assert CVE_ID in _ids(result), version


@pytest.mark.parametrize("version", ["15.1X49-D200", "15.1X49-D200.3"])
def test_x49_train_never_matches_15_1_branch(version):
    """Parsed components, never string prefix: 15.1X49 is not branch 15.1.
    No branch matches, so the device is not affected and not 'not compared'."""
    result = _junos(version)
    assert result.matches == []
    assert result.confidence is None
    assert result.not_compared == 0


@pytest.mark.parametrize("version", ["18.4R2-S10", "19.2R3-S4"])
def test_later_service_releases_do_not_match(version):
    result = _junos(version)
    assert CVE_ID not in _ids(result)


def test_21_3r1_not_a_medium_match():
    """No 21.3 branch row: the entry must not fall into the vendor-only
    medium path (A-02 / T-259-06)."""
    result = _junos("21.3R1")
    assert result.matches == []
    assert result.confidence is None


@pytest.mark.parametrize("version", ["21.4R3-S5-EVO", "garbage"])
def test_unparseable_version_never_matches(version):
    result = _junos(version)
    assert result.matches == []
    assert result.confidence is None
    assert result.not_compared == 1


def test_no_firmware_never_matches():
    result = _junos(None)
    assert result.matches == []
    assert result.not_compared == 1


def test_model_key_alone_never_reaches_junos_entries():
    """259 review WR-03 / A-01: network-OS entries are reached through the
    OS family only; a model named "Junos" with no family matches nothing."""
    result = correlate_device("Juniper", "Junos", "19.2R2-S1")
    assert result.matches == []
    assert _ids(_junos("19.2R2-S1")) == [CVE_ID]


def test_most_specific_branch_wins():
    """18.4R3-S8: the bare 18.4 row's fix (18.4R2-S9) would call it not
    affected; the 18.4R3 row (fixed 18.4R3-S9) is more specific and wins."""
    assert CVE_ID in _ids(_junos("18.4R3-S8"))
    assert CVE_ID not in _ids(_junos("18.4R3-S9"))


def test_fixed_type_mismatch_is_not_compared(monkeypatch):
    """A branch whose fixed release is on a different release type than the
    device is counted as not compared, never as a match."""
    fake = dict(_entry_0283())
    fake["affected_branches"] = [{"branch": "15.1F", "fixed": "15.1R7-S10"}]
    monkeypatch.setitem(CVE_TABLE, ("Juniper", "Junos"), [fake])
    result = _junos("15.1F6")
    assert result.matches == []
    assert result.not_compared == 1


def test_entry_0283_shape():
    entry = _entry_0283()
    assert entry["affected_before"] is None
    branches = entry["affected_branches"]
    names = [b["branch"] for b in branches]
    assert len(names) == len(set(names))
    for required in ("12.3", "15.1", "15.1F", "15.1A", "18.4R3", "19.2R2",
                     "19.2R3", "21.2R2"):
        assert required in names
    by_name = {b["branch"]: b["fixed"] for b in branches}
    assert by_name["19.2R2"] is None
    assert by_name["15.1F"] is None and by_name["15.1A"] is None
    assert by_name["16.1"] is None
    assert entry["severity"] == "HIGH"
    assert entry["published"] == "2021-07-15"


# ---------------- D-11: per-entry last_verified ----------------


def _all_entries():
    for (vendor, model), entries in CVE_TABLE.items():
        for entry in entries:
            yield vendor, model, entry


def test_every_entry_has_explicit_iso_last_verified():
    for vendor, model, entry in _all_entries():
        value = entry.get("last_verified")
        assert value, (vendor, model, entry["cve_id"])
        datetime.date.fromisoformat(value)


def test_untouched_entries_keep_2026_12_06():
    """Every entry other than CVE-2021-0283 carries its latest re-verification
    date (never bump a date without re-verification). 259-02 left these five
    at their 254-02 date, 2026-12-06; 261-09 re-read all six against NVD on
    2026-12-10; 267 D-01 re-read all six again on 2026-12-23 and
    Phase 274 on 2026-12-27; Phase 280 on 2026-12-29. The node name is
    historical and kept because UAT-259-04 and
    docs/uat-disposition-ledger.jsonl cite it."""
    for _vendor, _model, entry in _all_entries():
        if entry["cve_id"] == CVE_ID:
            continue
        assert entry["last_verified"] == "2026-12-29", entry["cve_id"]


def test_0283_last_verified_is_259_02_reverification_date():
    """259-02 read the CNA record and NVD (2026-12-09); 261-09 re-read NVD,
    the CNA record and JSA11200 on 2026-12-10; 267 D-01 re-read NVD and the
    CNA record on 2026-12-23 (JSA11200 not re-read); Phase 274 re-read all
    three on 2026-12-27 and Phase 280 on 2026-12-29. Node name kept for the
    UAT-259-04 citation."""
    assert _entry_0283()["last_verified"] == "2026-12-29"


def test_cve_builder_requires_explicit_last_verified():
    with pytest.raises(TypeError):
        hw_cve._cve("CVE-0000-0000", "HIGH", "x", affected_before="1.0",
                    published="2020-01-01")


# ---------------- D-06: status_report ----------------


def _status_json(capsys) -> dict:
    hw_cve.status_report("json", today=datetime.date(2026, 12, 9))
    return json.loads(capsys.readouterr().out)


def test_status_json_rows_carry_both_keys(capsys):
    payload = _status_json(capsys)
    assert payload["last_verified"] == CVE_TABLE_META["last_verified"]
    for row in payload["entries"]:
        assert "affected_before" in row
        assert isinstance(row["affected_branches"], list)
        assert row["affected_branches"]


def test_status_json_0283_row_is_multi_branch(capsys):
    payload = _status_json(capsys)
    row = next(r for r in payload["entries"] if r["cve_id"] == CVE_ID)
    assert row["affected_before"] is None
    assert row["affected_branches"] == _entry_0283()["affected_branches"]


def test_status_json_single_range_row_wraps_affected_before(capsys):
    payload = _status_json(capsys)
    row = next(
        r for r in payload["entries"] if r["cve_id"] == "CVE-2017-12240"
    )
    assert row["affected_before"] == "15.7"
    assert row["affected_branches"] == [{"branch": None, "fixed": "15.7"}]


def test_status_text_prints_one_row_per_branch(capsys):
    hw_cve.status_report("text", today=datetime.date(2026, 12, 9))
    out = capsys.readouterr().out
    assert "Branch" in out
    rows_0283 = [line for line in out.splitlines() if CVE_ID in line]
    assert len(rows_0283) == len(_entry_0283()["affected_branches"])
    assert any("19.2R2" in line and "no fix (all affected)" in line for line in rows_0283)
    # 259 review IN-02: no bare "None" cell; a vendor-only entry says so.
    assert not any(" None " in line for line in out.splitlines())
    vendor_only = [line for line in out.splitlines() if "CVE-2017-16744" in line]
    assert len(vendor_only) == 1 and "vendor match" in vendor_only[0]


def test_cve_status_cli_text_lists_each_branch(capsys, monkeypatch):
    """D-06 at the CLI: ``quirk cve status`` (text) keeps its staleness
    summary and exit code and also prints one row per CVE-2021-0283 branch.
    259-02 found the CLI text path printed only the summary."""
    from quirk.cli import cve_cmd

    monkeypatch.setenv(
        "QUIRK_CI_STALENESS_OVERRIDE_DATE", CVE_TABLE_META["last_verified"]
    )
    with pytest.raises(SystemExit) as excinfo:
        cve_cmd.run_cve_status("text")
    assert excinfo.value.code == 0
    out = capsys.readouterr().out
    assert "CVE Source" in out and "FRESH" in out
    assert "Branch" in out
    rows_0283 = [line for line in out.splitlines() if CVE_ID in line]
    branches = _entry_0283()["affected_branches"]
    assert len(rows_0283) == len(branches)
    for row, branch in zip(rows_0283, branches):
        assert row.split()[3:5] == ["HIGH", branch["branch"]]
