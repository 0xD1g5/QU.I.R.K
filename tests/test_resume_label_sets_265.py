"""Phase 265 DETECT-11 (D-11, D-12): a resumed scan restores every email and
broker row, using the label sets the scanners themselves export.

Before this change the resume branch of ``run_scan.main`` filtered the restored
rows against literals the scanners never emit (``"SMTP"``, ``"EMAIL"``,
``"KAFKA"``, ``"REDIS"``, bare ``"AMQP"``). It kept 1 of 6 email labels, 0 of
the Kafka and Redis labels, and dropped ``AMQP-PLAIN``; the broker
``BROKER/...`` ADVISORY rows were flushed with the broker stage but never
restored at all. ``_restore_broker_email_rows`` now filters on
``EMAIL_PROTOCOL_LABELS`` and the three broker ``*_PROTOCOL_LABELS`` sets.

The drift guard below follows the Phase 182-07 lesson: it does not trust a
hand-written list of emitted labels. It walks the scanners' source with ``ast``
on every run and requires every emitted protocol literal to be in an exported
set, and it asserts it collected enough labels to not be blind.

Mutation proof (recorded in 265-05-SUMMARY.md): dropping ``"AMQP-PLAIN"`` from
``RABBIT_PROTOCOL_LABELS`` turns the drift guard and the restore cases red.
"""
from __future__ import annotations

import ast
from datetime import datetime, timedelta
from pathlib import Path

import pytest

import run_scan
from quirk.models import CryptoEndpoint
from quirk.scanner.broker_scanner import (
    KAFKA_PROTOCOL_LABELS,
    RABBIT_PROTOCOL_LABELS,
    REDIS_PROTOCOL_LABELS,
)
from quirk.scanner.email_scanner import EMAIL_PROTOCOL_LABELS

_REPO_ROOT = Path(__file__).resolve().parent.parent
_RUN_SCAN_PATH = _REPO_ROOT / "run_scan.py"
_EMAIL_SRC = _REPO_ROOT / "quirk" / "scanner" / "email_scanner.py"
_BROKER_SRC = _REPO_ROOT / "quirk" / "scanner" / "broker_scanner.py"

_SCAN_TS = datetime(2026, 12, 22, 10, 0, 0)

_EMAIL_LABELS = [
    "SMTP-STARTTLS", "SMTPS", "IMAP-STARTTLS", "IMAPS", "POP3-STARTTLS", "POP3S",
]
_KAFKA = ["KAFKA-TLS", "KAFKA-PLAIN"]
_RABBIT = ["AMQPS", "AMQP-PLAIN", "AMQPS/Azure-ServiceBus", "HTTPS/AWS-SQS"]
_REDIS = ["REDIS-TLS", "REDIS-PLAIN"]
_BROKER_ADVISORIES = [
    "BROKER/cleartext-mgmt-api", "BROKER/credential-probe", "BROKER/target-unreached",
]


def _rows():
    rows = []
    port = 20000
    for label in _EMAIL_LABELS + _KAFKA + _RABBIT + _REDIS:
        port += 1
        rows.append(CryptoEndpoint(
            host="mq.example", port=port, protocol=label,
            service_detail=f"{label}:{port}", scanned_at=_SCAN_TS,
        ))
    for detail in _BROKER_ADVISORIES:
        port += 1
        rows.append(CryptoEndpoint(
            host="mq.example", port=port, protocol="ADVISORY",
            service_detail=detail, scanned_at=_SCAN_TS,
        ))
    # Neither of these may be restored into an email/broker list.
    rows.append(CryptoEndpoint(
        host="mq.example", port=30001, protocol="ADVISORY",
        service_detail="JWT/jwks-verify-disabled", scanned_at=_SCAN_TS,
    ))
    rows.append(CryptoEndpoint(
        host="mq.example", port=443, protocol="TLS", tls_version="TLSv1.3",
        scanned_at=_SCAN_TS,
    ))
    return rows


def _assert_restored(result):
    email, kafka, rabbit, redis = result
    assert sorted(e.protocol for e in email) == sorted(_EMAIL_LABELS)
    assert sorted(e.protocol for e in kafka) == sorted(_KAFKA)
    assert sorted(e.protocol for e in redis) == sorted(_REDIS)
    rabbit_protocols = sorted(e.protocol for e in rabbit if e.protocol != "ADVISORY")
    assert rabbit_protocols == sorted(_RABBIT)
    advisories = sorted(e.service_detail for e in rabbit if e.protocol == "ADVISORY")
    assert advisories == sorted(_BROKER_ADVISORIES)
    everything = email + kafka + rabbit + redis
    assert not any(e.protocol == "TLS" for e in everything)
    assert not any(
        (e.service_detail or "").startswith("JWT/") for e in everything
    )


def test_restore_helper_keeps_every_label_and_broker_advisory():
    _assert_restored(run_scan._restore_broker_email_rows(_rows()))


def test_restore_helper_empty_input():
    assert run_scan._restore_broker_email_rows([]) == ([], [], [], [])


def test_restore_through_scratch_sqlite_with_resume_query_shape(tmp_path):
    from quirk.db import get_session, init_db

    db_path = str(tmp_path / "resume-265.db")
    init_db(db_path)
    with get_session(db_path) as session:
        for ep in _rows():
            session.add(ep)
        session.commit()
    with get_session(db_path) as session:
        resumed = (
            session.query(CryptoEndpoint)
            .filter(
                CryptoEndpoint.scanned_at >= _SCAN_TS,
                CryptoEndpoint.scanned_at < _SCAN_TS + timedelta(seconds=1),
            )
            .all()
        )
        assert len(resumed) == len(_rows())
        result = run_scan._restore_broker_email_rows(resumed)
        _assert_restored(result)


def test_restored_plaintext_broker_rows_reach_report_findings():
    from quirk.engine.findings_evaluator import derive_report_findings

    email, kafka, rabbit, redis = run_scan._restore_broker_email_rows(_rows())
    findings = derive_report_findings(email + kafka + rabbit + redis)
    by_proto = {}
    for f in findings:
        by_proto.setdefault(f.get("protocol"), []).append(f)
    for label in ("KAFKA-PLAIN", "AMQP-PLAIN", "REDIS-PLAIN"):
        src = next(e for e in kafka + rabbit + redis if e.protocol == label)
        hits = [
            f for f in findings
            if f.get("host") == src.host and f.get("port") == src.port
            and f.get("severity") == "HIGH"
        ]
        assert hits, f"no HIGH finding for restored {label} row {src.host}:{src.port}"


def test_email_label_set_pins():
    from quirk.engine import findings_evaluator
    from quirk.intelligence import evidence

    assert set(findings_evaluator.EMAIL_PROTOCOLS) == set(EMAIL_PROTOCOL_LABELS)
    assert set(evidence._EMAIL_PROBE_PROTOCOLS) == set(EMAIL_PROTOCOL_LABELS)
    assert set(EMAIL_PROTOCOL_LABELS) == set(_EMAIL_LABELS)


def test_broker_label_set_pins():
    from quirk.engine import findings_evaluator

    union = KAFKA_PROTOCOL_LABELS | RABBIT_PROTOCOL_LABELS | REDIS_PROTOCOL_LABELS
    assert set(findings_evaluator.BROKER_PROTOCOLS) == set(union)


# ---------------------------------------------------------------------------
# Drift guard: regenerate the emitted label set from scanner source each run.
# ---------------------------------------------------------------------------

def _str_const(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _module_str_constants(tree):
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            tgt = node.targets[0]
            val = _str_const(node.value)
            if isinstance(tgt, ast.Name) and val is not None:
                out[tgt.id] = val
    return out


def _collect_emitted_labels(path: Path, *, email_ports: bool, task_tuples: bool):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    consts = _module_str_constants(tree)
    found = set()

    def _resolve(node):
        val = _str_const(node)
        if val is not None:
            return val
        if isinstance(node, ast.Name) and node.id in consts:
            return consts[node.id]
        return None

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg in ("protocol", "protocol_label"):
                    val = _resolve(kw.value)
                    if val is not None:
                        found.add(val)
        elif isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Attribute) and tgt.attr == "protocol":
                    val = _resolve(node.value)
                    if val is not None:
                        found.add(val)
            if (
                email_ports
                and any(isinstance(t, ast.Name) and t.id == "EMAIL_PORTS" for t in node.targets)
                and isinstance(node.value, ast.List)
            ):
                for row in node.value.elts:
                    if isinstance(row, ast.Tuple) and len(row.elts) >= 2:
                        val = _str_const(row.elts[1])
                        if val is not None:
                            found.add(val)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            args = node.args
            positional = args.posonlyargs + args.args
            defaults = list(zip(positional[len(positional) - len(args.defaults):], args.defaults))
            defaults += [
                (a, d) for a, d in zip(args.kwonlyargs, args.kw_defaults) if d is not None
            ]
            for arg, default in defaults:
                if arg.arg in ("protocol", "protocol_label"):
                    val = _str_const(default)
                    if val is not None:
                        found.add(val)
        elif task_tuples and isinstance(node, ast.Tuple) and len(node.elts) == 4:
            # (host, port, label, mode) task tuples in broker_scanner.
            val = _str_const(node.elts[2])
            if val is not None:
                found.add(val)
    found.discard("ADVISORY")
    found.discard("")
    return found


def test_every_emitted_scanner_label_is_in_an_exported_set():
    emitted = _collect_emitted_labels(_EMAIL_SRC, email_ports=True, task_tuples=False)
    emitted |= _collect_emitted_labels(_BROKER_SRC, email_ports=False, task_tuples=True)
    exported = (
        EMAIL_PROTOCOL_LABELS | KAFKA_PROTOCOL_LABELS
        | RABBIT_PROTOCOL_LABELS | REDIS_PROTOCOL_LABELS
    )
    # Not blind: 6 email + 8 broker labels exist today.
    assert len(emitted) >= 14, sorted(emitted)
    missing = emitted - exported
    assert not missing, f"emitted but not exported (resume would drop them): {sorted(missing)}"
    # And every exported label is actually emitted somewhere (no dead members).
    assert exported <= emitted, sorted(exported - emitted)


# ---------------------------------------------------------------------------
# Structural: the resume branch really calls the helper, and its outputs reach
# the broker evidence list and the endpoints assembly.
# ---------------------------------------------------------------------------

def _main_func():
    tree = ast.parse(_RUN_SCAN_PATH.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == "main":
            return node
    raise AssertionError("main() not found in run_scan.py")


_RESTORED_NAMES = ["email_endpoints", "kafka_endpoints", "rabbit_endpoints", "redis_endpoints"]


def _names_in(node):
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def test_resume_branch_calls_helper_and_unpacks_four_lists():
    main = _main_func()
    calls = [
        n for n in ast.walk(main)
        if isinstance(n, ast.Assign)
        and isinstance(n.value, ast.Call)
        and isinstance(n.value.func, ast.Name)
        and n.value.func.id == "_restore_broker_email_rows"
    ]
    assert len(calls) == 1, "resume branch must call _restore_broker_email_rows exactly once"
    (assign,) = calls
    assert isinstance(assign.targets[0], ast.Tuple)
    assert [t.id for t in assign.targets[0].elts] == _RESTORED_NAMES
    assert [_names_in(a) for a in assign.value.args] == [{"_resumed_endpoints"}]


def test_restored_names_reach_evidence_list_and_endpoints_assembly():
    main = _main_func()
    broker_lists = [
        n for n in ast.walk(main)
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "all_broker_eps" for t in n.targets)
    ]
    assert broker_lists
    for n in broker_lists:
        assert {"kafka_endpoints", "rabbit_endpoints", "redis_endpoints"} <= _names_in(n.value)
    assembly = [
        n for n in ast.walk(main)
        if isinstance(n, ast.Assign)
        and any(isinstance(t, ast.Name) and t.id == "endpoints" for t in n.targets)
        and "inventory_endpoints" in _names_in(n.value)
    ]
    assert len(assembly) == 1
    assert set(_RESTORED_NAMES) <= _names_in(assembly[0].value)


def _reads_row_protocol(node):
    """True for ``getattr(x, "protocol", ...)`` or ``x.protocol``: a compare on
    a row's stored protocol label. The fingerprint loop's ``proto == "REDIS"``
    compares a Fingerprint.proto value (265-02), not a row label, and is
    deliberately out of scope."""
    for n in ast.walk(node):
        if isinstance(n, ast.Attribute) and n.attr == "protocol":
            return True
        if (
            isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
            and n.func.id == "getattr" and len(n.args) >= 2
            and _str_const(n.args[1]) == "protocol"
        ):
            return True
    return False


def test_no_stale_literal_protocol_filters_in_main():
    main = _main_func()
    stale = {"EMAIL", "KAFKA", "REDIS", "SMTP", "AMQP"}
    offenders = []
    for n in ast.walk(main):
        if not isinstance(n, ast.Compare) or not _reads_row_protocol(n.left):
            continue
        for c in [n.left, *n.comparators]:
            vals = []
            if isinstance(c, (ast.Tuple, ast.List, ast.Set)):
                vals = [_str_const(e) for e in c.elts]
            else:
                vals = [_str_const(c)]
            offenders += [(n.lineno, v) for v in vals if v in stale]
    assert not offenders, offenders
    assert "_broker_email_protocols" not in _RUN_SCAN_PATH.read_text(encoding="utf-8")
