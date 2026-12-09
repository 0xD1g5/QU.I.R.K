"""Phase 259 D-08 / D-10 / HWCVE-04: the /print Hardware PQC Advisory agrees with the CLI.

The dashboard Export PDF prints the React /print page, a second report pipeline beside
quirk/reports/html_renderer.py. The CLI report's ``render_hardware_section`` is canonical
(256 D-01), so the /print copy of each string lives in
``src/dashboard/src/pages/hardware-advisory-strings.ts`` (strings copied per surface, D-10)
and this source-parity gate pins every copy to its Python original, in the style of
tests/test_hardware_state_label_parity.py. No generated artifact is involved.

The row leg reads the hand-written fixture ``tests/fixtures/print_hardware_advisory_rows.json``,
whose devices are in the API ``HardwareFinding`` wire shape that /print consumes. Each device is
mapped explicitly to the dict shape ``render_hardware_section`` consumes, rendered, and its
visible cell texts compared with ``expected_rows``. The vitest file
``src/dashboard/src/pages/__tests__/print-hardware-advisory.test.tsx`` asserts the same
``expected_rows`` against /print, so both surfaces are held to one table.
"""
from __future__ import annotations

import ast
import inspect
import json
import re
import textwrap
from html.parser import HTMLParser
from pathlib import Path

import pytest

from quirk.dashboard.api.schemas import HardwareFinding
from quirk.reports import html_renderer
from quirk.scanner import hw_cve
from quirk.scanner.hardware_tier import TIER_PLANNING_WINDOW

_REPO = Path(__file__).resolve().parents[1]
_TS_STRINGS = "src/dashboard/src/pages/hardware-advisory-strings.ts"
_FIXTURE = _REPO / "tests" / "fixtures" / "print_hardware_advisory_rows.json"


# ---------------------------------------------------------------------------
# TS source extraction
# ---------------------------------------------------------------------------


def _ts_source() -> str:
    return (_REPO / _TS_STRINGS).read_text(encoding="utf-8")


def _ts_string(name: str) -> str:
    match = re.search(rf'export const {name} = "([^"]*)"', _ts_source())
    assert match, f"edit {_TS_STRINGS}: export const {name} = \"...\" is missing"
    return match.group(1)


def _ts_array_block(name: str) -> str:
    ts = _ts_source()
    match = re.search(rf"export const {name}\b[^=]*=\s*([\[{{])", ts)
    assert match, f"edit {_TS_STRINGS}: export const {name} is missing"
    closer = "]" if match.group(1) == "[" else "}"
    start = match.end()
    return ts[start:ts.index(closer, start)]


def _ts_columns() -> list[str]:
    return re.findall(r'"([^"]+)"', _ts_array_block("HARDWARE_ADVISORY_COLUMNS"))


def _ts_tier_order() -> dict[str, int]:
    block = _ts_array_block("TIER_ORDER")
    return {k: int(v) for k, v in re.findall(r'"([^"]+)":\s*(\d+)', block)}


def _py_tier_order() -> dict[str, int]:
    """The TIER_ORDER literal local to render_hardware_section, read from its source."""
    source = textwrap.dedent(inspect.getsource(html_renderer.render_hardware_section))
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "TIER_ORDER" for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError("render_hardware_section no longer defines TIER_ORDER")


# ---------------------------------------------------------------------------
# Rendered-HTML parsing
# ---------------------------------------------------------------------------


class _AdvisoryParser(HTMLParser):
    """Collect header texts, per-row cell texts, and <p> texts with their class."""

    def __init__(self) -> None:
        super().__init__()
        self.headers: list[str] = []
        self.rows: list[list[str]] = []
        self.paragraphs: list[tuple[str, str]] = []
        self.summary = ""
        self._cell: list[str] | None = None
        self._th: list[str] | None = None
        self._p: list[str] | None = None
        self._p_class = ""
        self._in_summary = False

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row: list[str] = []
        elif tag == "td":
            self._cell = []
        elif tag == "th":
            self._th = []
        elif tag == "p":
            self._p = []
            self._p_class = dict(attrs).get("class") or ""
        elif tag == "summary":
            self._in_summary = True

    def handle_endtag(self, tag):
        if tag == "td" and self._cell is not None:
            self._row.append("".join(self._cell))
            self._cell = None
        elif tag == "th" and self._th is not None:
            self.headers.append("".join(self._th))
            self._th = None
        elif tag == "tr" and getattr(self, "_row", None):
            self.rows.append(self._row)
            self._row = []
        elif tag == "p" and self._p is not None:
            self.paragraphs.append((self._p_class, "".join(self._p)))
            self._p = None
        elif tag == "summary":
            self._in_summary = False

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)
        if self._th is not None:
            self._th.append(data)
        if self._p is not None:
            self._p.append(data)
        if self._in_summary:
            self.summary += data


def _parse(html: str) -> _AdvisoryParser:
    parser = _AdvisoryParser()
    parser.feed(html)
    parser.close()
    return parser


# ---------------------------------------------------------------------------
# Fixture: API wire shape -> renderer dict shape (explicit mapping)
# ---------------------------------------------------------------------------

# Keys render_hardware_section reads that the wire carries under the same name.
_SAME_NAME_KEYS = (
    "host", "port", "vendor", "model", "pqc_status", "confidence", "remediation_tier",
    "eol_date", "snmp_version", "bridge_status", "modbus_probe_state", "bacnet_probe_state",
    "cve_matches", "cve_confidence", "cve_attempted", "cve_not_compared", "is_partial_scan",
)


def _load_fixture() -> dict:
    return json.loads(_FIXTURE.read_text(encoding="utf-8"))


def _wire_to_renderer(wire: dict, *, cve_snapshot_stale: bool) -> dict:
    """Map one /api/scan/latest HardwareFinding to the dict the CLI renderer consumes.

    - The renderer derives the Planning Window from ``remediation_tier`` via
      TIER_PLANNING_WINDOW; the wire carries that value as ``remediation``
      (routes/scan.py). Assert they agree rather than dropping ``remediation`` silently.
    - The renderer reads staleness per device (``cve_snapshot_stale``, set by
      html_renderer from ExecutiveContent); the wire carries it scan-level.
    - ``cve_matches`` on the wire are {cve_id, severity, source_url}; the renderer
      reads only ``cve_id``.
    """
    tier = wire["remediation_tier"]
    assert wire["remediation"] == TIER_PLANNING_WINDOW[tier], (
        f"fixture device {wire['host']}: remediation must be the tier's planning window"
    )
    device = {key: wire[key] for key in _SAME_NAME_KEYS}
    device["cve_snapshot_stale"] = cve_snapshot_stale
    return device


@pytest.fixture
def rendered(monkeypatch) -> _AdvisoryParser:
    fixture = _load_fixture()
    # The renderer formats the staleness caveat with the live catalog date; pin it to the
    # fixture's scan-level cve_last_verified so the row leg is independent of re-verification.
    monkeypatch.setitem(hw_cve.CVE_TABLE_META, "last_verified", fixture["cve_last_verified"])
    devices = [
        _wire_to_renderer(w, cve_snapshot_stale=fixture["cve_snapshot_stale"])
        for w in fixture["devices"]
    ]
    return _parse(html_renderer.render_hardware_section(devices))


# ---------------------------------------------------------------------------
# String parity (TS copy == Python original)
# ---------------------------------------------------------------------------


def test_caption_is_a_module_constant_ending_with_the_cnsa_disclaimer():
    caption = html_renderer._HARDWARE_ADVISORY_CAPTION
    assert caption.endswith("not NSA CNSA 2.0 deadlines.")


def test_ts_caption_matches_python():
    assert _ts_string("HARDWARE_ADVISORY_CAPTION") == html_renderer._HARDWARE_ADVISORY_CAPTION, (
        f"edit {_TS_STRINGS} HARDWARE_ADVISORY_CAPTION to match html_renderer._HARDWARE_ADVISORY_CAPTION"
    )


@pytest.mark.parametrize(
    ("ts_name", "py_name"),
    [
        ("CVE_SECTION_NOTE", "_CVE_SECTION_NOTE"),
        ("CVE_STALENESS_CAVEAT", "_CVE_STALENESS_CAVEAT"),
        ("BRIDGE_CAVEAT", "_BRIDGE_CAVEAT"),
        ("OTICS_ABORT_CAVEAT", "_OTICS_ABORT_CAVEAT"),
        ("PARTIAL_SCAN_BANNER", "PARTIAL_SCAN_BANNER"),
    ],
)
def test_ts_string_matches_python(ts_name, py_name):
    assert _ts_string(ts_name) == getattr(html_renderer, py_name), (
        f"edit {_TS_STRINGS} {ts_name} to match html_renderer.{py_name}"
    )


def test_ts_heading_and_not_in_score_text_match_the_cli_summary(rendered):
    heading = _ts_string("HARDWARE_ADVISORY_HEADING")
    not_in_score = _ts_string("NOT_IN_SCORE_TEXT")
    assert rendered.summary.startswith(heading + " ")
    assert rendered.summary.endswith(not_in_score)


def test_ts_staleness_threshold_matches_hw_cve():
    match = re.search(r"export const CVE_STALENESS_THRESHOLD_DAYS = (\d+)\b", _ts_source())
    assert match, f"edit {_TS_STRINGS}: export const CVE_STALENESS_THRESHOLD_DAYS is missing"
    assert int(match.group(1)) == hw_cve.STALENESS_THRESHOLD_DAYS, (
        f"edit {_TS_STRINGS} CVE_STALENESS_THRESHOLD_DAYS to hw_cve.STALENESS_THRESHOLD_DAYS"
    )


def test_ts_aborted_probe_states_match_python():
    states = set(re.findall(r'"([^"]+)"', _ts_array_block("ABORTED_PROBE_STATES")))
    assert states == set(html_renderer._ABORTED_PROBE_STATES), (
        f"edit {_TS_STRINGS} ABORTED_PROBE_STATES to match html_renderer._ABORTED_PROBE_STATES"
    )


def test_ts_columns_match_the_cli_headers(rendered):
    assert len(rendered.headers) == 13
    assert _ts_columns() == rendered.headers, (
        f"edit {_TS_STRINGS} HARDWARE_ADVISORY_COLUMNS to the render_hardware_section <th> order"
    )


def test_ts_tier_order_matches_the_cli():
    assert _ts_tier_order() == _py_tier_order(), (
        f"edit {_TS_STRINGS} TIER_ORDER to match render_hardware_section's TIER_ORDER"
    )


# ---------------------------------------------------------------------------
# Row and caption legs (fixture through the CLI renderer)
# ---------------------------------------------------------------------------


def test_fixture_devices_are_in_the_api_wire_shape():
    wire_fields = set(HardwareFinding.model_fields)
    for wire in _load_fixture()["devices"]:
        assert set(wire) == wire_fields, f"fixture device {wire.get('host')} is not the full wire shape"
        HardwareFinding.model_validate(wire)


def test_fixture_expected_rows_match_the_cli_renderer(rendered):
    expected = _load_fixture()["expected_rows"]
    assert rendered.rows == expected


def test_cli_caption_paragraphs_match_the_ts_strings(rendered):
    fixture = _load_fixture()
    staleness = _ts_string("CVE_STALENESS_CAVEAT").format(
        last_verified=fixture["cve_last_verified"], threshold=hw_cve.STALENESS_THRESHOLD_DAYS,
    )
    texts = [text for _cls, text in rendered.paragraphs]
    assert texts == [
        _ts_string("PARTIAL_SCAN_BANNER"),
        _ts_string("HARDWARE_ADVISORY_CAPTION") + " " + _ts_string("BRIDGE_CAVEAT"),
        _ts_string("OTICS_ABORT_CAVEAT"),
        _ts_string("CVE_SECTION_NOTE"),
        staleness,
    ]
    assert rendered.paragraphs[0][0] == "partial-scan-banner"


def test_caption_hoist_renders_the_caption_verbatim():
    html = html_renderer.render_hardware_section([
        {"remediation_tier": "Tier 3", "vendor": "X", "host": "h", "port": 1},
    ])
    assert html_renderer._HARDWARE_ADVISORY_CAPTION in html
    paragraphs = [text for _cls, text in _parse(html).paragraphs]
    assert paragraphs == [html_renderer._HARDWARE_ADVISORY_CAPTION]


def test_fixture_covers_the_not_compared_cve_state(rendered):
    """259 review WR-05: a device whose version could not be compared renders
    the not-compared text on the CLI, never the no-match text; the vitest leg
    asserts the same row on /print."""
    fixture = _load_fixture()
    not_compared = [
        w for w in fixture["devices"]
        if w["cve_attempted"] and not w["cve_matches"] and (w["cve_not_compared"] or 0) > 0
    ]
    assert not_compared, "fixture lost its not-compared device"
    cells = [row[-1] for row in rendered.rows]
    assert html_renderer._CVE_NOT_COMPARED_TEXT in cells
    assert html_renderer._CVE_NO_MATCH_TEXT in cells
