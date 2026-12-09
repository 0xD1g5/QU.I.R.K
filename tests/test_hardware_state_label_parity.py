"""Phase 253 HWSURF-01 — HTML/DOCX parity gate for hardware state labels.

html_renderer.py and docx_renderer.py each hold an independent per-renderer
copy of the probe-state label map, the aborted-state set, the CVE no-match
text and the Modbus/BACnet abort caveat (the established per-renderer-copy
convention). This gate pins the copies equal so one cannot drift from the
other, which is how "aborted_error_response" once reached a report raw.
"""
from __future__ import annotations

from quirk.reports import docx_renderer, html_renderer

_EXPECTED_ABORTED = frozenset({"aborted_anomalous_response", "aborted_error_response"})


def test_aborted_probe_states_match_and_cover_error_response():
    assert html_renderer._ABORTED_PROBE_STATES == _EXPECTED_ABORTED, (
        "edit quirk/reports/html_renderer.py _ABORTED_PROBE_STATES"
    )
    assert docx_renderer._ABORTED_PROBE_STATES == _EXPECTED_ABORTED, (
        "edit quirk/reports/docx_renderer.py _ABORTED_PROBE_STATES"
    )


def test_probe_state_label_maps_are_equal():
    assert html_renderer._PROBE_STATE_LABEL_MAP == docx_renderer._PROBE_STATE_LABEL_MAP, (
        "quirk/reports/html_renderer.py and quirk/reports/docx_renderer.py"
        " _PROBE_STATE_LABEL_MAP differ; edit the stale copy"
    )


def test_every_aborted_state_maps_to_probe_aborted():
    for module in (html_renderer, docx_renderer):
        for state in module._ABORTED_PROBE_STATES:
            assert module._PROBE_STATE_LABEL_MAP.get(state) == "Probe aborted", (
                f"edit {module.__file__} _PROBE_STATE_LABEL_MAP: {state!r}"
                " must map to 'Probe aborted'"
            )


def test_cve_no_match_text_is_equal():
    assert html_renderer._CVE_NO_MATCH_TEXT == "no CVE match in curated catalog", (
        "edit quirk/reports/html_renderer.py _CVE_NO_MATCH_TEXT"
    )
    assert docx_renderer._CVE_NO_MATCH_TEXT == "no CVE match in curated catalog", (
        "edit quirk/reports/docx_renderer.py _CVE_NO_MATCH_TEXT"
    )


def test_cve_not_compared_text_is_equal_and_distinct():
    """259 review WR-05: a device whose version could not be compared has
    its own text on every surface, never the no-match text."""
    assert html_renderer._CVE_NOT_COMPARED_TEXT == "version not compared with curated catalog"
    assert docx_renderer._CVE_NOT_COMPARED_TEXT == html_renderer._CVE_NOT_COMPARED_TEXT
    assert html_renderer._CVE_NOT_COMPARED_TEXT != html_renderer._CVE_NO_MATCH_TEXT


def test_otics_abort_caveat_is_equal():
    assert html_renderer._OTICS_ABORT_CAVEAT == docx_renderer._OTICS_ABORT_CAVEAT, (
        "quirk/reports/html_renderer.py and quirk/reports/docx_renderer.py"
        " _OTICS_ABORT_CAVEAT differ; edit the stale copy"
    )


# ---------------------------------------------------------------------------
# Phase 253-04 — TS legs: the dashboard's pure label module must agree with
# the Python renderers. Source-scan style mirrors
# tests/test_snmp_v3_levels.py::test_label_map_key_set_parity.
# ---------------------------------------------------------------------------

_TS_LABELS = "src/dashboard/src/pages/hardware-badge-labels.ts"


def _ts_source() -> str:
    from pathlib import Path

    return Path(_TS_LABELS).read_text(encoding="utf-8")


def _ts_probe_state_case_labels() -> dict[str, str]:
    """Map each ``case "x":`` inside probeStateLabel to the string literal its
    (possibly fall-through) ``return`` yields. Non-literal returns (the
    ``identified`` case returns the identifiedLabel parameter) are skipped."""
    import re

    ts = _ts_source()
    start = ts.index("export function probeStateLabel")
    body = ts[start:].split("\n}\n", 1)[0]
    labels: dict[str, str] = {}
    pending: list[str] = []
    for line in body.splitlines():
        case = re.search(r'case "([^"]+)":', line)
        if case:
            pending.append(case.group(1))
            continue
        ret = re.search(r'return (.+)$', line.strip())
        if ret and pending:
            literal = re.fullmatch(r'"([^"]*)"', ret.group(1))
            if literal:
                for key in pending:
                    labels[key] = literal.group(1)
            pending = []
    return labels


def test_ts_probe_state_label_covers_every_aborted_state():
    labels = _ts_probe_state_case_labels()
    for state in html_renderer._ABORTED_PROBE_STATES:
        assert labels.get(state) == "Probe aborted", (
            f"edit {_TS_LABELS} probeStateLabel: case {state!r} must return 'Probe aborted'"
        )


def test_ts_cve_no_match_text_matches_python():
    import re

    match = re.search(r'export const CVE_NO_MATCH_TEXT = "([^"]*)"', _ts_source())
    assert match, f"edit {_TS_LABELS}: export const CVE_NO_MATCH_TEXT is missing"
    assert match.group(1) == html_renderer._CVE_NO_MATCH_TEXT, (
        f"edit {_TS_LABELS} CVE_NO_MATCH_TEXT to match html_renderer._CVE_NO_MATCH_TEXT"
    )


def test_ts_cve_not_compared_text_matches_python():
    """259 review WR-05: the dashboard and /print copy of the not-compared text."""
    import re

    match = re.search(r'export const CVE_NOT_COMPARED_TEXT = "([^"]*)"', _ts_source())
    assert match, f"edit {_TS_LABELS}: export const CVE_NOT_COMPARED_TEXT is missing"
    assert match.group(1) == html_renderer._CVE_NOT_COMPARED_TEXT, (
        f"edit {_TS_LABELS} CVE_NOT_COMPARED_TEXT to match html_renderer._CVE_NOT_COMPARED_TEXT"
    )
