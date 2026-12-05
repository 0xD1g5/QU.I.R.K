"""CFG-01 / D-01: run_scan.py reads scan.timeouts.*_seconds for DNSSEC/SAML/Kerberos.

Structural wiring check: no harness drives run_scan's phases. The old code read
non-existent ``connectors.*_timeout`` attributes and always got the default 10.
"""
import ast
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
SRC = (REPO / "run_scan.py").read_text(encoding="utf-8")

CASES = [
    ("scan_dnssec_targets", "cfg.scan.timeouts.dnssec_seconds"),
    ("scan_saml_targets", "cfg.scan.timeouts.saml_seconds"),
    ("scan_kerberos_targets", "cfg.scan.timeouts.kerberos_seconds"),
]


@pytest.mark.parametrize("func,expected", CASES)
def test_timeout_keyword_reads_scan_timeouts(func, expected):
    tree = ast.parse(SRC)
    calls = [
        n for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and getattr(n.func, "id", getattr(n.func, "attr", "")) == func
    ]
    assert calls, f"{func} call not found in run_scan.py"
    for call in calls:
        kws = [kw for kw in call.keywords if kw.arg == "timeout"]
        assert kws, f"{func} call passes no timeout= keyword"
        assert ast.unparse(kws[0].value) == expected


@pytest.mark.parametrize("dead", ["dnssec_timeout", "saml_timeout", "kerberos_timeout"])
def test_no_dead_connectors_timeout_read(dead):
    assert f'"{dead}"' not in SRC
