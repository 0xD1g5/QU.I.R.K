"""Phase 263 D-11: every protocol label has a declared CBOM disposition.

The Pass-3 ``else`` of ``build_cbom`` turns any unlisted protocol label into a
``crypto/protocol/tls/*`` component. HTTP/UNKNOWN/ERROR leaked that way for years.
This gate regenerates the label set from source (``ast``) on every run and
requires each label to be one of: ``TLS_FAMILY_PROTOCOLS`` (intentionally takes
the TLS default), ``PROTOCOL_PASS_SKIP_PROTOCOLS`` (skipped in Pass 3, includes
``NON_TLS_TRANSPORT_PROTOCOLS``), an explicit Pass-3 branch label (derived by AST
from ``build_cbom``, never typed here), or ``NON_ASSET_PROTOCOLS`` (Pass 3 skips
those via ``_is_non_inventory_row``). Handling only in Pass 1 or Pass 2 does not
count, because only Pass 3 emits protocol components.

Residual gap: labels built by f-strings or taken from runtime variables
(``protocol=label``) are not seen. CLAUDE.md records that a hand-maintained list
of sites drifts from the real set; this gate shrinks that risk but cannot close
it for dynamically built labels.
"""
from __future__ import annotations

import ast
from pathlib import Path

from quirk.cbom.builder import (
    PROTOCOL_PASS_SKIP_PROTOCOLS,
    TLS_FAMILY_PROTOCOLS,
)
from quirk.intelligence.evidence import NON_ASSET_PROTOCOLS

REPO = Path(__file__).resolve().parent.parent
BUILDER = REPO / "quirk" / "cbom" / "builder.py"
BROKER = REPO / "quirk" / "scanner" / "broker_scanner.py"


def _sources():
    files = [
        p for p in sorted((REPO / "quirk").rglob("*.py"))
        if "__pycache__" not in p.parts and ".venv" not in p.parts
    ]
    files.append(REPO / "run_scan.py")
    return files


def _strs(node):
    """String constants a value expression can evaluate to (const / ternary only)."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.IfExp):
        return _strs(node.body) + _strs(node.orelse)
    return []


def _all_str_constants(node):
    return [
        n.value for n in ast.walk(node)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    ]


def _collect() -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}

    def add(label, path, line):
        if label:
            found.setdefault(label, []).append(f"{path.relative_to(REPO)}:{line}")

    for path in _sources():
        tree = ast.parse(path.read_bytes(), filename=str(path))
        is_broker = path == BROKER
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg == "protocol":
                for s in _strs(node.value):
                    add(s, path, node.value.lineno)
            elif isinstance(node, ast.Assign):
                for tgt in node.targets:
                    name = (
                        tgt.attr if isinstance(tgt, ast.Attribute)
                        else tgt.id if isinstance(tgt, ast.Name) else None
                    )
                    if name == "protocol":
                        for s in _strs(node.value):
                            add(s, path, node.lineno)
        # module-level assignments
        for node in tree.body:
            if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                continue
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = [t.id for t in targets if isinstance(t, ast.Name)]
            value = node.value
            if value is None:
                continue
            if "EMAIL_PORTS" in names and isinstance(value, (ast.List, ast.Tuple)):
                for row in value.elts:
                    if isinstance(row, ast.Tuple) and len(row.elts) > 1:
                        for s in _strs(row.elts[1]):
                            add(s, path, row.lineno)
            if any(n.endswith("_PROTOCOLS") for n in names):
                for s in _all_str_constants(value):
                    add(s, path, node.lineno)
        if is_broker:
            for node in ast.walk(tree):
                # broker target tuples: (host, port, "LABEL", mode) with an int/name port
                if isinstance(node, ast.Tuple) and len(node.elts) >= 3:
                    port = node.elts[1]
                    if (isinstance(port, ast.Constant) and isinstance(port.value, int)) or \
                            isinstance(port, ast.Name):
                        # labels start upper-case; the "plaintext"/"tls" probe-mode
                        # element of the same tuples does not
                        for s in _strs(node.elts[2]):
                            if s[:1].isupper():
                                add(s, path, node.lineno)
                if isinstance(node, ast.arguments):
                    names = [a.arg for a in node.args + node.kwonlyargs]
                    defaults = node.defaults + [d for d in node.kw_defaults if d is not None]
                    for arg, d in zip(names[-len(defaults):] if defaults else [], defaults):
                        if arg == "protocol_label":
                            for s in _strs(d):
                                add(s, path, d.lineno)
    return found


def _pass3_branch_labels() -> set[str]:
    """Labels compared in the Pass-3 if/elif chain whose final else builds protocol/tls."""
    tree = ast.parse(BUILDER.read_text(encoding="utf-8"))
    build = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == "build_cbom"
    )

    def builds_tls_ref(stmts):
        for st in stmts:
            for n in ast.walk(st):
                if isinstance(n, ast.JoinedStr) and any(
                    isinstance(v, ast.Constant) and isinstance(v.value, str)
                    and v.value.startswith("crypto/protocol/tls/")
                    for v in n.values
                ):
                    return True
        return False

    def chain(node):
        """Flatten if/elif into [(test, body)...] and the final else body."""
        tests = []
        while True:
            tests.append(node.test)
            if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
                node = node.orelse[0]
            else:
                return tests, node.orelse

    for n in ast.walk(build):
        if isinstance(n, ast.For):
            for st in n.body:
                if isinstance(st, ast.If):
                    tests, final = chain(st)
                    if builds_tls_ref(final):
                        labels: set[str] = set()
                        for t in tests:
                            for c in ast.walk(t):
                                if isinstance(c, ast.Compare) and isinstance(c.left, ast.Attribute) \
                                        and c.left.attr == "protocol":
                                    for comp in c.comparators:
                                        labels.update(_all_str_constants(comp))
                        return labels
    raise AssertionError("Pass-3 TLS-default chain not found in build_cbom")


def _pass3_calls_non_inventory_guard() -> bool:
    tree = ast.parse(BUILDER.read_text(encoding="utf-8"))
    build = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == "build_cbom"
    )
    for n in ast.walk(build):
        if isinstance(n, ast.For):
            src = ast.unparse(n)
            if "crypto/protocol/ssh/" in src and "_is_non_inventory_row" in src:
                return True
    return False


def test_collected_label_set_is_large_and_includes_known_sources():
    labels = _collect()
    assert len(labels) >= 36, f"only {len(labels)} labels collected"
    for expected in ("SMTPS", "IMAP-STARTTLS", "AMQPS"):
        assert expected in labels, expected


def test_pass3_still_skips_non_inventory_rows():
    assert _pass3_calls_non_inventory_guard()


def test_every_protocol_label_is_classified():
    accepted = (
        set(TLS_FAMILY_PROTOCOLS)
        | set(PROTOCOL_PASS_SKIP_PROTOCOLS)
        | _pass3_branch_labels()
        | set(NON_ASSET_PROTOCOLS)
    )
    labels = _collect()
    missing = {k: v for k, v in labels.items() if k not in accepted}
    assert not missing, (
        "Unclassified protocol labels (would silently become protocol:tls "
        "components in build_cbom Pass 3). Add each to TLS_FAMILY_PROTOCOLS (if it "
        "is TLS) or NON_TLS_TRANSPORT_PROTOCOLS (if it is not) in quirk/cbom/builder.py:\n"
        + "\n".join(f"  {k}: {', '.join(sorted(set(v)))}" for k, v in sorted(missing.items()))
    )
