"""Phase 277 DETECT-16: a plaintext Redis finding says what the server answered.

Before this change every plaintext Redis row read "Plaintext Redis listener (no
auth)", including a server that answered ``-NOAUTH`` (it demands a password) or
``-DENIED`` (protected mode). The reply kind is now stored on the row by both
writers, as ``REDIS-PLAIN:{port}:{KIND}``, and the finding text follows it.

What is proved here:

* both writers (broker driver, fingerprint stage) store the same detail;
* one title and text per kind, severity HIGH for each, plaintext counter and
  score inputs unchanged, -NOPERM and other error replies still no row;
* a row stored before this change, or one with an unrecognised third part,
  reads "not recorded" and never claims a state;
* closure/ticket, compliance, remediation and Trends/Compare identity is one for
  both titles, old row to new row and back;
* nothing a server says is stored: only three fixed kinds are ever written.

Loopback only, no real network.
"""
from __future__ import annotations

import ast
import socket
import threading
from datetime import datetime
from pathlib import Path

import pytest

from quirk.compliance import (
    COMPLIANCE_MAP,
    FINGERPRINT_TITLE_ALIASES,
    normalize_finding_title,
)
from quirk.dashboard.api.finding_title_bridge import canonical_cli_title
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.trends import finding_key
from quirk.models import CryptoEndpoint
from quirk.scanner.broker_scanner import (
    _detect_redis_plaintext,
    build_redis_plain_endpoint,
    scan_one_redis,
)
from quirk.ticketing.base import TicketingChannel

_REPO = Path(__file__).resolve().parent.parent
OLD_TITLE = "Plaintext Redis listener (no auth)"
NEW_TITLE = "Plaintext Redis listener"
_SCAN_TS = datetime(2026, 12, 28, 9, 0, 0)

REPLIES = {
    "PONG": b"+PONG\r\n",
    "NOAUTH": b"-NOAUTH Authentication required.\r\n",
    "DENIED": b"-DENIED Redis is running in protected mode\r\n",
}


# --------------------------------------------------------------------------
# loopback Redis-like server
# --------------------------------------------------------------------------

class _Redis:
    def __init__(self, reply: bytes):
        self._reply = reply
        self._stop = threading.Event()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(8)
        self._sock.settimeout(0.2)
        self.port = self._sock.getsockname()[1]
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except (socket.timeout, OSError):
                continue
            try:
                conn.settimeout(2)
                buf = b""
                while b"\n" not in buf:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    buf += chunk
                if buf.strip().upper() == b"PING":
                    conn.sendall(self._reply)
            except OSError:
                pass
            finally:
                conn.close()

    def close(self):
        self._stop.set()
        self._sock.close()
        self._thread.join(timeout=5)
        assert not self._thread.is_alive()


@pytest.fixture
def redis_server():
    servers = []

    def _start(reply: bytes) -> int:
        srv = _Redis(reply)
        servers.append(srv)
        return srv.port

    yield _start
    for s in servers:
        s.close()


def _row(detail: str | None, port: int = 6379, host: str = "cache.example"):
    ep = CryptoEndpoint(host=host, port=port, protocol="REDIS-PLAIN")
    ep.service_detail = detail
    ep.scanned_at = _SCAN_TS
    return ep


def _finding(ep) -> dict:
    out = [f for f in derive_report_findings([ep])
           if str(f.get("title", "")).startswith("Plaintext Redis listener")]
    assert len(out) == 1, out
    return out[0]


# --------------------------------------------------------------------------
# the kind helper
# --------------------------------------------------------------------------

def test_reply_kind_writer_and_reader_roundtrip():
    from quirk.util.broker_detail import redis_plain_detail, redis_reply_kind

    for kind in ("PONG", "NOAUTH", "DENIED"):
        assert redis_plain_detail(6379, kind) == f"REDIS-PLAIN:6379:{kind}"
        assert redis_reply_kind(f"REDIS-PLAIN:6379:{kind}") == kind


@pytest.mark.parametrize("value", [
    None, "", "REDIS-PLAIN:6379", "REDIS-PLAIN:6379:", "REDIS-PLAIN:6379:NOPERM",
    "REDIS-PLAIN:6379:noauth", "REDIS-PLAIN:6379:NOAUTH:extra",
    "KAFKA-TLS:9093:NOAUTH", "REDIS-PLAIN:6379:-NOAUTH Authentication required.",
    "REDIS-PLAIN:6379:\x1b[31mNOAUTH", 42, b"REDIS-PLAIN:6379:NOAUTH",
])
def test_reader_treats_anything_else_as_not_recorded(value):
    from quirk.util.broker_detail import redis_reply_kind

    assert redis_reply_kind(value) is None


@pytest.mark.parametrize("junk", [True, "NOPERM", "noauth", "x" * 5000,
                                  "NOAUTH\r\n-ERR", 3, b"NOAUTH"])
def test_writer_never_stores_a_value_outside_the_three_kinds(junk):
    from quirk.util.broker_detail import redis_plain_detail

    assert redis_plain_detail(6379, junk) == "REDIS-PLAIN:6379"


def test_build_endpoint_with_patched_true_gets_no_kind_not_a_crash():
    ep = build_redis_plain_endpoint("h", 6379, session_start=_SCAN_TS, reply_kind=True)
    assert ep.service_detail == "REDIS-PLAIN:6379"


# --------------------------------------------------------------------------
# writer 1: the broker driver, over a real socket
# --------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["PONG", "NOAUTH", "DENIED"])
def test_detect_returns_the_kind_the_server_answered(redis_server, kind):
    port = redis_server(REPLIES[kind])
    assert _detect_redis_plaintext("127.0.0.1", port, timeout=1) == kind


@pytest.mark.parametrize("reply", [
    b"-NOPERM this user has no permissions\r\n", b"-ERR unknown command\r\n",
    b"+OK POP3 ready\r\n", b"*1\r\n$4\r\nPONG\r\n", b"",
])
def test_detect_gives_none_for_every_other_reply(redis_server, reply):
    port = redis_server(reply)
    assert _detect_redis_plaintext("127.0.0.1", port, timeout=1) is None


def test_detect_gives_none_when_nothing_listens():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    assert _detect_redis_plaintext("127.0.0.1", port, timeout=1) is None


@pytest.mark.parametrize("kind", ["PONG", "NOAUTH", "DENIED"])
def test_broker_driver_row_carries_the_kind(redis_server, kind):
    port = redis_server(REPLIES[kind])
    ep = scan_one_redis("127.0.0.1", port, timeout=1, probe_mode="plaintext",
                        session_start=_SCAN_TS)
    assert ep is not None and ep.protocol == "REDIS-PLAIN"
    assert ep.service_detail == f"REDIS-PLAIN:{port}:{kind}"


def test_broker_driver_writes_no_row_for_noperm(redis_server):
    port = redis_server(b"-NOPERM no\r\n")
    assert scan_one_redis("127.0.0.1", port, timeout=1, probe_mode="plaintext") is None


# --------------------------------------------------------------------------
# writer 2: the fingerprint stage hands its kind to the same constructor
# --------------------------------------------------------------------------

def _main_func():
    tree = ast.parse((_REPO / "run_scan.py").read_text(encoding="utf-8"))
    return next(n for n in tree.body
                if isinstance(n, ast.FunctionDef) and n.name == "main")


def test_fingerprint_stage_passes_the_kind_it_holds():
    calls = [n for n in ast.walk(_main_func())
             if isinstance(n, ast.Call)
             and getattr(n.func, "id", None) == "build_redis_plain_endpoint"]
    assert len(calls) == 1
    kw = {k.arg: k.value for k in calls[0].keywords}
    assert "reply_kind" in kw
    assert isinstance(kw["reply_kind"], ast.Name) and kw["reply_kind"].id == "detail"


@pytest.mark.parametrize("kind", ["PONG", "NOAUTH", "DENIED"])
def test_both_writers_store_the_same_detail(redis_server, kind):
    from quirk.scanner.fingerprint import fingerprint_service

    port = redis_server(REPLIES[kind])
    fp = fingerprint_service("127.0.0.1", port, timeout=1)
    assert (fp.proto, fp.detail) == ("REDIS", kind)
    via_fingerprint = build_redis_plain_endpoint(
        "127.0.0.1", port, session_start=_SCAN_TS, reply_kind=fp.detail)
    via_broker = scan_one_redis("127.0.0.1", port, timeout=1,
                                probe_mode="plaintext", session_start=_SCAN_TS)
    assert via_fingerprint.service_detail == via_broker.service_detail == f"REDIS-PLAIN:{port}:{kind}"


# --------------------------------------------------------------------------
# the finished texts
# --------------------------------------------------------------------------

def test_pong_keeps_the_title_and_text_it_always_had():
    f = _finding(_row("REDIS-PLAIN:6379:PONG"))
    assert f["title"] == OLD_TITLE
    assert f["severity"] == "HIGH"
    assert f["description"].startswith("This Redis instance accepts plaintext connections without authentication.")
    assert "readable and writable by any network reachable client" in f["description"]


def test_noauth_says_a_password_is_required_and_crosses_in_clear():
    f = _finding(_row("REDIS-PLAIN:6379:NOAUTH"))
    assert f["title"] == NEW_TITLE
    assert f["severity"] == "HIGH"
    d = f["description"].lower()
    assert "no auth" not in f["title"].lower()
    assert "NOAUTH" in f["description"]
    assert "password" in d and "clear text" in d
    assert "without authentication" not in d
    assert "any network reachable client" not in d
    r = f["recommendation"]
    assert "TLS" in r
    assert "require AUTH" not in r and "AUTH" not in r.replace("TLS", "")


def test_denied_says_protected_mode_refused_and_traffic_is_plaintext():
    f = _finding(_row("REDIS-PLAIN:6379:DENIED"))
    assert f["title"] == NEW_TITLE
    assert f["severity"] == "HIGH"
    d = f["description"].lower()
    assert "protected mode" in d and "refus" in d
    assert "without authentication" not in d
    assert "any network reachable client" not in d
    assert "TLS" in f["recommendation"]


@pytest.mark.parametrize("detail", [
    "REDIS-PLAIN:6379", None, "", "REDIS-PLAIN:6379:NOPERM",
    "REDIS-PLAIN:6379:-NOAUTH x\x1b[2J" + "y" * 400,
])
def test_a_row_without_a_recorded_kind_says_so_and_claims_no_state(detail):
    f = _finding(_row(detail))
    assert f["title"] == NEW_TITLE
    assert f["severity"] == "HIGH"
    d = f["description"].lower()
    assert "not recorded" in d
    assert "without authentication" not in d
    assert "protected mode" not in d
    assert "requires a password" not in d and "asked for a password" not in d
    # nothing from the stored text reaches the finding
    blob = f["title"] + f["description"] + f["recommendation"]
    assert "\x1b" not in blob and "yyyy" not in blob


def test_each_kind_has_its_own_text_and_no_text_echoes_a_reply():
    texts = {k: _finding(_row(f"REDIS-PLAIN:6379:{k}"))["description"]
             for k in ("PONG", "NOAUTH", "DENIED")}
    texts["unknown"] = _finding(_row("REDIS-PLAIN:6379"))["description"]
    assert len(set(texts.values())) == 4


# --------------------------------------------------------------------------
# severity, counter and score inputs do not move
# --------------------------------------------------------------------------

@pytest.mark.parametrize("detail", [
    "REDIS-PLAIN:6379", "REDIS-PLAIN:6379:PONG", "REDIS-PLAIN:6379:NOAUTH",
    "REDIS-PLAIN:6379:DENIED", "REDIS-PLAIN:6379:junk",
])
def test_plaintext_counter_and_score_inputs_do_not_depend_on_the_kind(detail):
    from quirk.intelligence.evidence import build_evidence_summary

    base_ep = _row("REDIS-PLAIN:6379")
    base_f = derive_report_findings([base_ep])
    ep = _row(detail)
    f = derive_report_findings([ep])
    assert [x["severity"] for x in f] == [x["severity"] for x in base_f]
    assert [x.get("category") for x in f] == [x.get("category") for x in base_f]
    a = build_evidence_summary([base_ep], base_f)
    b = build_evidence_summary([ep], f)
    assert a == b


# --------------------------------------------------------------------------
# one identity for both titles, in every direction
# --------------------------------------------------------------------------

def _fp(title, host="cache.example", port=6379):
    return TicketingChannel.compute_fingerprint(
        {"host": host, "port": port, "title": title})


def test_ticket_and_closure_fingerprint_is_one_for_both_titles():
    assert _fp(OLD_TITLE) == _fp(NEW_TITLE)
    # unchanged for a row stored before this change: the old fingerprint is the
    # hash of the old title itself
    import hashlib
    assert _fp(NEW_TITLE) == hashlib.sha256(
        f"cache.example:6379::{OLD_TITLE}".encode()).hexdigest()


def test_normalised_title_and_compliance_group_are_equal():
    assert normalize_finding_title(NEW_TITLE) == OLD_TITLE
    assert normalize_finding_title(OLD_TITLE) == OLD_TITLE
    assert normalize_finding_title(NEW_TITLE, FINGERPRINT_TITLE_ALIASES) == OLD_TITLE
    assert COMPLIANCE_MAP[normalize_finding_title(NEW_TITLE)] == COMPLIANCE_MAP[OLD_TITLE]
    old = _finding(_row("REDIS-PLAIN:6379:PONG"))
    for kind in ("NOAUTH", "DENIED"):
        new = _finding(_row(f"REDIS-PLAIN:6379:{kind}"))
        assert new["compliance"] == old["compliance"] and new["compliance"]


def test_remediation_theme_membership_is_the_same():
    from quirk.intelligence.remediation_persist import _select_constituent_findings
    from quirk.intelligence.remediation import REMEDIATION_CONSTITUENCY

    kind, titles = REMEDIATION_CONSTITUENCY["plaintext-http-exposure"]
    old = _finding(_row("REDIS-PLAIN:6379:PONG"))
    for detail in ("REDIS-PLAIN:6379:NOAUTH", "REDIS-PLAIN:6379:DENIED", "REDIS-PLAIN:6379"):
        new = _finding(_row(detail))
        assert _select_constituent_findings(kind, titles, [new]) == [new]
    assert _select_constituent_findings(kind, titles, [old]) == [old]


@pytest.mark.parametrize("before,after", [
    ("REDIS-PLAIN:6379:NOAUTH", "REDIS-PLAIN:6379:PONG"),
    ("REDIS-PLAIN:6379:PONG", "REDIS-PLAIN:6379:NOAUTH"),
    ("REDIS-PLAIN:6379", "REDIS-PLAIN:6379:NOAUTH"),
    ("REDIS-PLAIN:6379:DENIED", "REDIS-PLAIN:6379"),
    ("REDIS-PLAIN:6379:DENIED", "REDIS-PLAIN:6379:NOAUTH"),
])
def test_a_changed_reply_is_the_same_finding_everywhere(before, after):
    a, b = _finding(_row(before)), _finding(_row(after))
    assert finding_key(a) == finding_key(b)
    assert TicketingChannel.compute_fingerprint(a) == TicketingChannel.compute_fingerprint(b)


def test_trends_and_compare_key_is_one_for_both_titles():
    assert canonical_cli_title(NEW_TITLE) == OLD_TITLE
    assert canonical_cli_title(OLD_TITLE) == OLD_TITLE
    base = {"host": "h", "port": 6379}
    assert finding_key({**base, "title": NEW_TITLE}) == finding_key({**base, "title": OLD_TITLE})


def test_the_alias_does_not_swallow_other_titles():
    for other in ("Plaintext Kafka listener detected", "Plaintext HTTP service detected",
                  "Plaintext AMQP listener detected"):
        assert normalize_finding_title(other) == other
    assert canonical_cli_title("Plaintext Kafka listener detected") is None


# --------------------------------------------------------------------------
# the dashboard Findings list shows the report's title and text
# --------------------------------------------------------------------------

@pytest.mark.parametrize("detail", [
    "REDIS-PLAIN:6379:PONG", "REDIS-PLAIN:6379:NOAUTH", "REDIS-PLAIN:6379:DENIED",
    "REDIS-PLAIN:6379", "REDIS-PLAIN:6379:junk",
])
def test_dashboard_findings_show_the_report_title_and_text(detail):
    from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items

    rep = _finding(_row(detail))
    items = [i for i in derive_dashboard_finding_items([_row(detail)])
             if i.title.startswith("Plaintext Redis listener")]
    assert len(items) == 1
    assert items[0].title == rep["title"]
    assert items[0].description == rep["description"]
    assert items[0].severity == "HIGH"
