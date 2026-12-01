"""Phase 241 D-20: the New Scan panel's detail-field keys mirror the backend overlay schema.

``ConnectorsPanel.tsx::CONNECTOR_DETAIL_FIELDS`` hand-copies the key set of
``quirk.dashboard.api.schemas._CONNECTOR_DETAIL_KEY_TYPES``. A key present on
only one side is either a field the server rejects or a setting the operator
cannot reach from the GUI, so any divergence turns this file red.
"""
from __future__ import annotations

import pathlib
import re

import pytest

pytest.importorskip("fastapi")

from quirk.dashboard.api.schemas import _CONNECTOR_DETAIL_KEY_TYPES  # noqa: E402

_PANEL = (
    pathlib.Path(__file__).resolve().parents[1]
    / "src" / "dashboard" / "src" / "components" / "ConnectorsPanel.tsx"
)


def _panel_keys() -> set[str]:
    lines = _PANEL.read_text(encoding="utf-8").splitlines()
    start = next(
        i for i, ln in enumerate(lines) if ln.startswith("const CONNECTOR_DETAIL_FIELDS")
    )
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == "}")
    body = "\n".join(lines[start:end])
    return set(re.findall(r'key: "([a-z0-9_]+)"', body))


def test_panel_detail_keys_mirror_schema():
    panel = _panel_keys()
    schema = set(_CONNECTOR_DETAIL_KEY_TYPES)
    assert len(panel) >= 38, f"only {len(panel)} panel keys parsed"
    assert panel == schema, (
        f"panel-only keys: {sorted(panel - schema)}; "
        f"schema-only keys: {sorted(schema - panel)}"
    )
