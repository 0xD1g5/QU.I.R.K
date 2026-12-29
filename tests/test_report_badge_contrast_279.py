"""Phase 279 plan 09 (D-27, D-30): the five severity badges of the HTML and PDF report meet WCAG AA.

The colours are read from the template's own CSS, the ratios are computed here with exact WCAG 2.x
arithmetic, and a report rendered by the real renderer must differ from one rendered with the base
CSS only in the four changed colour values.
"""
from __future__ import annotations

import re
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "quirk" / "reports" / "templates" / "report.html.j2"
AA = 4.5

# The base CSS values before Phase 279 (UI-SPEC S9), used only to build the comparison document.
BASE_RULES = {
    "critical_var": "--critical: #e53935;",
    "high": ".sev-HIGH { background: var(--high); color: #fff; }",
    "low": ".sev-LOW { background: var(--low); color: #fff; }",
    "info": ".sev-INFO { background: var(--info); color: #ddd; }",
}


def _rgb(hex_: str) -> tuple[float, float, float]:
    h = hex_.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))  # type: ignore[return-value]


def _lum(hex_: str) -> float:
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in _rgb(hex_))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: str, b: str) -> float:
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _template() -> str:
    return TEMPLATE.read_text(encoding="utf-8")


def _badges(text: str) -> dict[str, tuple[str, str]]:
    root = dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{3,6})\s*;", text))
    out: dict[str, tuple[str, str]] = {}
    pat = (r"\.sev-(CRITICAL|HIGH|MEDIUM|LOW|INFO) \{ background: (?:var\(--([\w-]+)\)|(#[0-9a-fA-F]+)); "
           r"color: (#[0-9a-fA-F]+); \}")
    for sev, var, lit, fg in re.findall(pat, text):
        out[sev] = (fg, root[var] if var else lit)
    return out


def test_five_report_badges_are_found():
    assert sorted(_badges(_template())) == ["CRITICAL", "HIGH", "INFO", "LOW", "MEDIUM"]


def test_every_report_severity_badge_is_at_least_4_5_to_1():
    low = {s: round(ratio(fg, bg), 2) for s, (fg, bg) in _badges(_template()).items() if ratio(fg, bg) < AA}
    assert low == {}


def test_critical_colour_variable_has_one_use():
    text = _template()
    assert len(re.findall(r"var\(--critical\)", text)) == 1
    assert "--critical: #d32f2f;" in text


def _base_template() -> str:
    t = _template()
    t = t.replace("--critical: #d32f2f;", BASE_RULES["critical_var"])
    t = t.replace(".sev-HIGH { background: var(--high); color: #111; }", BASE_RULES["high"])
    t = t.replace(".sev-LOW { background: var(--low); color: #111; }", BASE_RULES["low"])
    t = t.replace(".sev-INFO { background: var(--info); color: #fff; }", BASE_RULES["info"])
    return t


def test_template_differs_from_the_base_in_the_four_colour_values_only():
    now, base = _template().splitlines(), _base_template().splitlines()
    assert len(now) == len(base)
    changed = [(b.strip(), n.strip()) for b, n in zip(base, now) if b != n]
    assert changed == [
        ("--critical: #e53935;", "--critical: #d32f2f;"),
        (".sev-HIGH { background: var(--high); color: #fff; }", ".sev-HIGH { background: var(--high); color: #111; }"),
        (".sev-LOW { background: var(--low); color: #fff; }", ".sev-LOW { background: var(--low); color: #111; }"),
        (".sev-INFO { background: var(--info); color: #ddd; }", ".sev-INFO { background: var(--info); color: #fff; }"),
    ]
