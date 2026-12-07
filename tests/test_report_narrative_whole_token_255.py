"""Phase 255 CLASS-06 (D-23, A-11, A-16): the report narrative matcher reads whole tokens.

``quirk.reports.content_model._classify_finding`` picks the crypto class whose
narrative (``ALGO_IMPACT_MAP``) and remediation (``REMEDIATION_CATALOG``) a
finding gets. Until Phase 255 it was a substring test
(``keyword.upper() in search_text``), so "TLS-designated", "provides",
"includes", "excludes" and "overrides" matched DES and "EdDSA" matched DSA. A
HIGH "HTTP on TLS-designated port" finding got the DES narrative in the
executive report and the dashboard storyline.

The live matcher now matches every keyword as a whole token
(``(?<![A-Z0-9])KEYWORD(?![A-Z0-9])`` on the upper-cased text), with three
explicit compound patterns that keep a classification a reader needs:

* DH matches ``DH``, ``DHE``, ``ECDH`` and ``ECDHE`` (A-11), so forward-secrecy
  texts keep the DH narrative;
* RSA also matches the DNSSEC compounds ``RSAMD5`` / ``RSASHA1`` /
  ``RSASHA256`` / ``RSASHA512`` (an RSA signature over that hash);
* ECDSA also matches the DNSSEC compounds ``ECDSAP256SHA256`` /
  ``ECDSAP384SHA384``.

The corpus gate below re-implements the old substring matcher as a reference
and compares it with the live one over every finding title both surfaces can
emit plus every non-docstring string literal in the two derivation files. The
only allowed differences are ``EXPECTED_CHANGES``; each entry must still differ
(no stale allowlist).
"""
from __future__ import annotations

import ast
import pathlib
from typing import Dict, Optional, Set, Tuple

import pytest

from quirk.engine.findings_evaluator import _build_finding
from quirk.reports.content_model import (
    _ALGO_KEYWORDS,
    REMEDIATION_CATALOG,
    _classify_finding,
)
from quirk.scanner.dnssec_scanner import DNSSEC_ALG_MAP
from tests.fixtures.chaos_lab_findings import (
    collect_dashboard_titles,
    collect_emitted_titles,
)

_ROOT = pathlib.Path(__file__).resolve().parents[1]
_EVALUATOR = _ROOT / "quirk/engine/findings_evaluator.py"
_DERIVATION = _ROOT / "quirk/dashboard/api/finding_derivation.py"

# The title is assigned after _build_finding (findings_evaluator.py
# _postprocess_findings), so the AST title collectors never see it (A-11).
POST_HOC_TITLE = "HTTP on TLS-designated port"

_RISK_SEVERITIES = frozenset({"CRITICAL", "HIGH", "MEDIUM"})


def _old_classify(finding: Dict[str, object]) -> Optional[str]:
    """Reference copy of the substring matcher live at 964364d3 (pre-Phase 255)."""
    severity = str(finding.get("severity", "")).upper()
    if severity not in _RISK_SEVERITIES:
        return None
    search_text = " ".join([
        str(finding.get("title", "")),
        str(finding.get("description", "")),
        str(finding.get("category", "")),
        str(finding.get("check_id", "")),
    ]).upper()
    for keyword in _ALGO_KEYWORDS:
        if keyword.upper() in search_text:
            return keyword
    return None


def _high(title: str = "", description: str = "", check_id: str = "") -> Dict[str, object]:
    return {
        "severity": "HIGH",
        "title": title,
        "description": description,
        "check_id": check_id,
    }


# ---------------------------------------------------------------------------
# Behaviour
# ---------------------------------------------------------------------------


def test_tls_designated_title_is_not_des():
    assert _classify_finding(_high(POST_HOC_TITLE)) is None


@pytest.mark.parametrize(
    "word", ["designated", "provides", "includes", "excludes", "overrides"]
)
def test_des_word_fragments_do_not_classify_as_des(word):
    text = f"This service {word} a configuration value."
    assert _classify_finding(_high("Configuration note", text)) != "DES"


def test_eddsa_is_not_dsa():
    text = "Sign tokens with an asymmetric algorithm (ES256 or EdDSA)"
    assert _classify_finding(_high(text)) != "DSA"


@pytest.mark.parametrize(
    "text",
    [
        "ECDHE without TLS 1.3 provides forward secrecy",
        "Restrict cipher suites to ECDHE/DHE forward-secret suites",
        "DHE_EXPORT cipher offered",
        "ECDH key agreement observed",
    ],
)
def test_dh_compounds_still_classify_as_dh(text):
    assert _classify_finding(_high(text)) == "DH"


@pytest.mark.parametrize(
    "finding, expected",
    [
        (_high("3DES cipher suite"), "3DES"),
        (_high("Weak cipher: DES-CBC-SHA"), "DES"),
        (_high("RSA-2048 key"), "RSA"),
        (_high("Weak SAML signing certificate: ECDSA-224"), "ECDSA"),
        (_high("Code-signing certificate expired", check_id="CODESIGN_EXPIRY"), "CODESIGN_EXPIRY"),
        (_high("DNSSEC: RSASHA1", "RSASHA1 (algorithm 5) uses SHA-1 which is collision-vulnerable"), "RSA"),
        (_high("DNSSEC: RSAMD5", "RSAMD5 (algorithm 1) uses MD5 which is broken"), "RSA"),
        (_high("DNSSEC: ECDSAP256SHA256"), "ECDSA"),
        ({"severity": "LOW", "title": "3DES cipher suite"}, None),
    ],
)
def test_intended_classifications_kept(finding, expected):
    assert _classify_finding(finding) == expected


def test_build_finding_recommendation_follows_class():
    built = _build_finding(
        severity="HIGH",
        host="h",
        port=443,
        title=POST_HOC_TITLE,
        description="A plaintext HTTP service responded on a port expected to be TLS/HTTPS.",
        recommendation="Correct service configuration (enable TLS).",
    )
    assert built["recommendation"] != REMEDIATION_CATALOG["DES"]
    assert built["recommendation"] == "Correct service configuration (enable TLS)."


# ---------------------------------------------------------------------------
# Corpus gate
# ---------------------------------------------------------------------------

# Representative description/recommendation texts, pinned here so the gate
# does not depend on the exact current wording in the source files.
_REPRESENTATIVE_TEXTS = (
    "ECDHE without TLS 1.3 provides forward secrecy but the key exchange is "
    "still broken by Shor's algorithm.",
    "This email TLS endpoint advertises ECDHE but operates below TLS 1.3.",
    "Restrict cipher suites to ECDHE/DHE forward-secret suites and disable "
    "static RSA key exchange.",
    "Sign tokens with an asymmetric algorithm (ES256 or EdDSA) and publish "
    "only the public key.",
    "The container image inventory includes a cryptographic library that "
    "should be tracked for lifecycle and CVE exposure.",
)


def _docstring_nodes(tree: ast.AST) -> Set[int]:
    ids: Set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            body = node.body
            if (
                body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)
            ):
                ids.add(id(body[0].value))
    return ids


def _string_literals(path: pathlib.Path) -> Set[str]:
    """Every str constant in *path* (f-string literal parts included), docstrings excluded."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    skip = _docstring_nodes(tree)
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and id(node) not in skip
        and node.value.strip()
    }


def _dnssec_weak_map_keys() -> Set[str]:
    """Keys of the module-level ``_DNSSEC_WEAK_MAP`` in findings_evaluator.py
    (read by AST, as before; moved there by 256-06 D-04)."""
    tree = ast.parse(_EVALUATOR.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "_DNSSEC_WEAK_MAP" for t in node.targets
        ):
            assert isinstance(node.value, ast.Dict)
            return {k.value for k in node.value.keys if isinstance(k, ast.Constant)}
    raise AssertionError("_DNSSEC_WEAK_MAP not found in findings_evaluator.py")


def _dnssec_title(alg: str) -> str:
    # Mirrors findings_evaluator.py: f"DNSSEC: {alg.replace('-', ' ').replace('_', ' ')}"
    # on the upper-cased algorithm name (A-16 / N2).
    alg = alg.upper()
    return f"DNSSEC: {alg.replace('-', ' ').replace('_', ' ')}"


def _corpus() -> Dict[str, str]:
    """text -> origin label ('finding title', 'representative text', 'literal')."""
    corpus: Dict[str, str] = {}

    def add(text: str, origin: str) -> None:
        corpus.setdefault(text, origin)

    for title in collect_emitted_titles():
        add(title, "evaluator title")
    for title in collect_dashboard_titles():
        add(title, "dashboard title")
    add(POST_HOC_TITLE, "post-hoc title")
    weak_keys = _dnssec_weak_map_keys()
    for alg in weak_keys | {name for name, _sev in DNSSEC_ALG_MAP.values()}:
        add(_dnssec_title(alg), "dnssec title")
    for text in _REPRESENTATIVE_TEXTS:
        add(text, "representative text")
    for path in (_EVALUATOR, _DERIVATION):
        for text in _string_literals(path):
            add(text, "literal")
    return corpus


# text -> (old class, new class). Each entry is listed with its reason in
# 255-03-SUMMARY.md. Finding texts first, then non-finding literals.
EXPECTED_CHANGES: Dict[str, Tuple[Optional[str], Optional[str]]] = {
    # Finding texts: the defect, plus word fragments that were never algorithms.
    POST_HOC_TITLE: ("DES", None),
    "Sign tokens with an asymmetric algorithm (ES256 or EdDSA) and publish only the public key.": (
        "DSA",
        None,
    ),
    (
        "The container image inventory includes a cryptographic library that "
        "should be tracked for lifecycle and CVE exposure."
    ): ("DES", None),
    # Non-finding literals (dict keys, attribute names, an exception message).
    "description": ("DES", None),
    "codesign_scan_json": ("DES", None),
    "tls_designated_ports": ("DES", None),
    "_build_finding requires a non-empty description": ("DES", None),
}


def test_whole_token_changes_only_expected_classifications():
    corpus = _corpus()
    # Non-vacuity: the corpus is the real surface, not an empty walk.
    assert len(corpus) >= 200, len(corpus)
    assert "DNSSEC: RSAMD5" in corpus
    assert POST_HOC_TITLE in corpus

    unexpected = {}
    for text in sorted(corpus):
        old = _old_classify(_high(text))
        new = _classify_finding(_high(text))
        if text in EXPECTED_CHANGES:
            continue
        if old != new:
            unexpected[text[:160]] = (old, new, corpus[text])
    assert not unexpected, f"unexpected classification changes: {unexpected}"

    stale = {}
    for text, (old_expected, new_expected) in EXPECTED_CHANGES.items():
        old = _old_classify(_high(text))
        new = _classify_finding(_high(text))
        if (old, new) != (old_expected, new_expected) or old == new:
            stale[text[:160]] = {"recorded": (old_expected, new_expected), "actual": (old, new)}
    assert not stale, f"stale or wrong EXPECTED_CHANGES entries: {stale}"
