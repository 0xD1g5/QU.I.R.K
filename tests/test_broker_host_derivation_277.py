"""Phase 277 DETECT-15: probe broker-only hosts, name the rest, send them no secrets.

Task 1 (this top half): a host that run_scan adds to the broker host list only
because the scan saw one of its ports open is *speculative*. Nobody named it as a
broker, so:

- D-22 (security): it is never sent a credential, an Authorization header or a
  RabbitMQ management request, and no cleartext or credential advisory names it,
  also with ``allow_cleartext_broker_probe`` on. Enforced where the credential is
  looked up (``scan_rabbitmq_targets``), not only where the host list is built.
- D-21 / D-31: a TLS row of any of the three families on such a host is kept only
  when that family's own greeting was answered; otherwise one verbose log line and
  no row, so an ordinary HTTPS server on 9093, 9094, 5671 or 6380 changes neither
  rows nor score.

The three drivers are the real ones. The default ports cannot be bound safely, so
``_Net`` redirects ``socket.create_connection`` for a made-up host name and a
default port to a loopback peer on a free port, and refuses everything else: no
test here reaches a real network.
"""
from __future__ import annotations

import socket
import ssl
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

import quirk.scanner.broker_scanner as bs
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.intelligence.confidence import compute_confidence
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.scoring import compute_readiness_score
from quirk.models import CryptoEndpoint
from tests.broker_tls_helpers import HTTP_400, TlsPeer

LOOP = "127.0.0.1"
KNOWN = "tls.test"        # a host the operator's scan found a TLS port on
ADDED = "added.test"      # a host added only because a port was open
TLS13 = {"min_version": ssl.TLSVersion.TLSv1_3, "max_version": ssl.TLSVersion.TLSv1_3}
TLS12 = {"min_version": ssl.TLSVersion.TLSv1_2, "max_version": ssl.TLSVersion.TLSv1_2}

_REAL_CONNECT = socket.create_connection


def _n(host):
    """The test's own host normaliser (the code under test has its own)."""
    return str(host).strip().strip("[]").strip().lower()


# --------------------------------------------------------------------------
# network stand-ins
# --------------------------------------------------------------------------
class _Net:
    """Route (host, port) pairs to loopback peers; refuse every other connection.

    ``attempts`` lists every (normalised host, port) the code under test tried.
    """

    def __init__(self, routes=None):
        self.routes = {(_n(h), p): peer for (h, p), peer in (routes or {}).items()}
        self.attempts = []
        self._patch = None

    def _connect(self, address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, *a, **kw):
        host, port = address[0], int(address[1])
        self.attempts.append((_n(host), port))
        peer = self.routes.get((_n(host), port))
        if peer is None:
            raise ConnectionRefusedError(f"no route for {host}:{port} in this test")
        return _REAL_CONNECT((LOOP, peer), timeout=timeout)

    def __enter__(self):
        self._patch = patch.object(socket, "create_connection", self._connect)
        self._patch.start()
        return self

    def __exit__(self, *exc):
        self._patch.stop()

    def tried(self, host, port):
        return (_n(host), port) in self.attempts


class _Listener:
    """A plain TCP listener that records how many connections came and what they sent."""

    def __init__(self, reply=None):
        self._sock = socket.socket()
        self._sock.bind((LOOP, 0))
        self._sock.listen(8)
        self._sock.settimeout(0.2)
        self.port = self._sock.getsockname()[1]
        self.accepted = 0
        self.received = []
        self._reply = reply
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    def _loop(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self.accepted += 1
            try:
                conn.settimeout(1.0)
                self.received.append(conn.recv(4096))
                if self._reply:
                    conn.sendall(self._reply(self.received[-1]))
            except OSError:
                pass
            finally:
                conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._sock.close()
        self._t.join(timeout=3)


def _redis_plain_reply(request):
    return b"+PONG\r\n" if request.startswith(b"PING") else b"-ERR\r\n"


def _stub_sslyze(api_error=False):
    """sslyze stand-in: a row for a port something listens on, none otherwise.

    With ``api_error`` it behaves like an sslyze that failed on a listening port:
    no row, ``FALLBACK_API_ERROR`` in the outcome.
    """
    def fake(host, port, timeout, logger=None, *, outcome=None):
        if not bs._tcp_listening(host, port, 1):
            return None
        if api_error:
            outcome.reason = bs.FALLBACK_API_ERROR
            outcome.exc_type = "StubApiError"
            return None
        ep = CryptoEndpoint(host=host, port=port, protocol="KAFKA-TLS")
        ep.tls_version = "TLSv1.3"
        ep.cipher_suite = "TLS_AES_256_GCM_SHA384"
        ep.tls_pfs_supported = True
        ep.tls_weak_ciphers_present = False
        ep.cert_pubkey_alg = "RSA"
        ep.cert_pubkey_size = 2048
        ep.cert_subject = "CN=localhost"
        ep.cert_issuer = "CN=localhost"
        return ep
    return fake


def _cred(user="admin", env="QUIRK_277_06_PW"):
    return SimpleNamespace(user=user, pass_env=env)


def _run(routes, hosts, spec, *, sslyze=None, security=None, creds=None,
         overrides=None, timeout=2, logger=None, mgmt_recorder=None):
    """The three real drivers over ``hosts``; enrichments are recorded, not run."""
    stub = sslyze or _stub_sslyze()
    admin = MagicMock(return_value={})
    redis_cfg = MagicMock(return_value={})
    patches = [
        patch.object(bs, "_scan_one_sslyze_broker", stub),
        patch.object(bs, "_scan_one_sslyze_kafka", stub),
        patch.object(bs, "_enrich_kafka_admin", admin),
        patch.object(bs, "_enrich_redis_config", redis_cfg),
    ]
    if mgmt_recorder is not None:
        patches.append(patch.object(bs, "_enrich_rabbitmq_mgmt", mgmt_recorder))
    with _Net(routes) as net:
        for p in patches:
            p.start()
        try:
            k = bs.scan_kafka_targets(
                hosts, timeout, "standard", logger=logger, port_overrides=overrides,
                speculative_hosts=spec)
            r = bs.scan_rabbitmq_targets(
                hosts, None, None, timeout, logger=logger, security=security,
                broker_credentials=creds, port_overrides=overrides,
                speculative_hosts=spec)
            rd = bs.scan_redis_targets(
                hosts, timeout, logger=logger, security=security,
                port_overrides=overrides, speculative_hosts=spec)
        finally:
            for p in reversed(patches):
                p.stop()
    return SimpleNamespace(k=k, r=r, rd=rd, net=net, admin=admin, redis_cfg=redis_cfg)


def _rows(res, host=None):
    out = [e for e in res.k + res.r + res.rd if e.protocol != "ADVISORY"]
    return [e for e in out if host is None or e.host == host]


def _advisories(res, host):
    return [e for e in res.r if e.protocol == "ADVISORY" and e.host == host]


# --------------------------------------------------------------------------
# D-22: the credential rule (security)
# --------------------------------------------------------------------------
@pytest.mark.parametrize("allow_internal", [True, False], ids=["internal-on", "internal-off"])
@pytest.mark.parametrize("cleartext", [True, False], ids=["cleartext-on", "cleartext-off"])
def test_credential_negative_speculative_host_gets_nothing_and_listed_host_still_does(
    monkeypatch, cleartext, allow_internal,
):
    """A real listener on 15672 for each host: the added one is never connected to."""
    monkeypatch.setenv("QUIRK_277_06_PW", "s3cr3t-277-06")
    security = SimpleNamespace(
        allow_cleartext_broker_probe=cleartext, allow_internal_targets=allow_internal)
    # the guard against a test that proves nothing: the opt-in really is as named
    assert security.allow_cleartext_broker_probe is cleartext
    creds = {"default": _cred(), f"{ADDED}:15672": _cred("added-user")}
    with _Listener() as known_mgmt, _Listener() as added_mgmt:
        res = _run(
            {(KNOWN, 15672): known_mgmt.port, (ADDED, 15672): added_mgmt.port},
            [KNOWN, ADDED], [ADDED], security=security, creds=creds)
        added_connections = added_mgmt.accepted
        known_requests = list(known_mgmt.received)
    assert added_connections == 0
    assert not res.net.tried(ADDED, 15672)
    assert _advisories(res, ADDED) == []
    # the same settings on the host the operator's scan found keep working
    known_adv = {a.service_detail for a in _advisories(res, KNOWN)}
    assert bs.ADVISORY_BROKER_CREDENTIAL in known_adv          # password set, as before
    if cleartext:
        assert bs.ADVISORY_BROKER_CLEARTEXT in known_adv
        assert known_requests and b"Authorization: Basic" in known_requests[0]
    else:
        assert bs.ADVISORY_BROKER_CLEARTEXT not in known_adv
        assert known_requests == []


def test_management_request_recorder_sees_no_call_for_a_speculative_host(monkeypatch):
    """No call to the management helper at all for the added host, so no header is built."""
    monkeypatch.setenv("QUIRK_277_06_PW", "s3cr3t-277-06")
    security = SimpleNamespace(allow_cleartext_broker_probe=True, allow_internal_targets=True)
    assert security.allow_cleartext_broker_probe is True
    recorder = MagicMock(return_value={})
    res = _run({}, [KNOWN, ADDED], [ADDED], security=security,
               creds={"default": _cred()}, mgmt_recorder=recorder)
    called_for = [c.args[0] for c in recorder.call_args_list]
    assert called_for == [KNOWN]
    assert _advisories(res, ADDED) == []


@pytest.mark.parametrize(
    "spelling, host_in_list",
    [("ADDED.TEST", "added.test"), (" Added.Test ", "added.test"),
     ("[::1]", "::1"), ("::1", "[::1]"), ("[FE80::1]", "fe80::1")],
    ids=["upper-case", "padded-mixed-case", "brackets-on-spec", "brackets-on-host", "ipv6-case"],
)
def test_speculative_host_is_matched_in_the_normalised_form(monkeypatch, spelling, host_in_list):
    monkeypatch.setenv("QUIRK_277_06_PW", "s3cr3t-277-06")
    security = SimpleNamespace(allow_cleartext_broker_probe=True)
    recorder = MagicMock(return_value={})
    res = _run({}, [host_in_list], [spelling], security=security,
               creds={"default": _cred()}, mgmt_recorder=recorder)
    assert recorder.call_args_list == []
    assert _advisories(res, host_in_list) == []


def test_speculative_hosts_default_keeps_every_host_as_before(monkeypatch):
    """Without the parameter the management loop still covers every host (no regression)."""
    monkeypatch.setenv("QUIRK_277_06_PW", "s3cr3t-277-06")
    security = SimpleNamespace(allow_cleartext_broker_probe=True)
    recorder = MagicMock(return_value={})
    _run({}, [KNOWN, ADDED], None, security=security,
         creds={"default": _cred()}, mgmt_recorder=recorder)
    assert [c.args[0] for c in recorder.call_args_list] == [KNOWN, ADDED]


# --------------------------------------------------------------------------
# D-21: nothing answered, nothing recorded
# --------------------------------------------------------------------------
def test_speculative_host_with_every_default_port_closed_has_no_row():
    res = _run({}, [KNOWN, ADDED], [ADDED])
    assert _rows(res, ADDED) == []
    assert _rows(res, KNOWN) == []


def test_speculative_6380_that_never_completes_a_handshake_leaves_no_error_row():
    """The error row a stalled 6380 gives an existing host is not written for a guessed one."""
    with TlsPeer("redis", hang_handshake=True) as hung_a, TlsPeer("redis", hang_handshake=True) as hung_b:
        res = _run({(KNOWN, 6380): hung_a.port, (ADDED, 6380): hung_b.port},
                   [KNOWN, ADDED], [ADDED], timeout=1)
    known = [e for e in _rows(res, KNOWN) if e.port == 6380]
    assert len(known) == 1 and known[0].protocol == "REDIS-TLS" and known[0].scan_error
    assert [e for e in _rows(res, ADDED) if e.port == 6380] == []


def test_speculative_host_keeps_a_port_the_operator_listed_for_it():
    """A listed port is not a guess: ordinary HTTPS on a listed 9093 keeps the row as today."""
    with TlsPeer("silent", fixed_answer=HTTP_400, **TLS13) as https:
        res = _run({(ADDED, 9093): https.port}, [ADDED], [ADDED], overrides={ADDED: [9093]})
    # all three drivers ask a listed port (the run's dedupe keeps one row)
    assert "KAFKA-TLS" in [e.protocol for e in _rows(res, ADDED) if e.port == 9093]


# --------------------------------------------------------------------------
# D-31: ordinary HTTPS is not a broker (one test per port)
# --------------------------------------------------------------------------
def _evidence(rows):
    companion = CryptoEndpoint(
        host="10.277.6.9", port=443, protocol="TLS", tls_version="TLSv1.3",
        tls_supported_versions="TLSv1.3", cert_subject="CN=ok.example",
        cert_issuer="CN=Real CA", cert_pubkey_alg="RSA", cert_pubkey_size=2048,
        chain_verified=True)
    eps = [companion, *rows]
    ev = build_evidence_summary(eps, [])
    findings = sorted(
        (f["title"], f["severity"], f.get("host"), f.get("port"))
        for f in derive_report_findings(eps))
    return findings, compute_readiness_score(ev)["score"], compute_confidence(ev)


def _signature(rows):
    return sorted((e.host, e.port, e.protocol, bool(e.scan_error)) for e in rows)


@pytest.mark.parametrize("port", [9093, 9094, 5671, 6380])
def test_https_peer_on_a_guessed_host_changes_nothing_on_port(port):
    logger = MagicMock()
    with TlsPeer("silent", fixed_answer=HTTP_400, **TLS13) as https:
        with_added = _run({(ADDED, port): https.port}, [KNOWN, ADDED], [ADDED], logger=logger)
        # the control: the same peer on a host the operator's scan found IS a row today
        control = _run({(ADDED, port): https.port}, [KNOWN, ADDED], None)
    without = _run({}, [KNOWN], None)
    assert _rows(with_added) == []
    assert _rows(control, ADDED), "control must show the row this rule removes"
    assert _signature(_rows(with_added)) == _signature(_rows(without))
    assert _evidence(_rows(with_added)) == _evidence(_rows(without))
    lines = [c.args[0] for c in logger.v.call_args_list if f"{ADDED}:{port}" in c.args[0]]
    assert len(lines) == 1, lines
    assert with_added.admin.call_count == 0 and with_added.redis_cfg.call_count == 0


@pytest.mark.parametrize("version", [TLS12, TLS13], ids=["tls12", "tls13"])
@pytest.mark.parametrize("family, port", [("redis", 6380), ("kafka", 9093), ("amqp", 5671)])
def test_https_peer_class_broker_demanding_a_client_certificate_leaves_no_row(family, port, version):
    logger = MagicMock()
    with TlsPeer(family, require_client_cert=True, **version) as peer:
        res = _run({(ADDED, port): peer.port}, [ADDED], [ADDED], logger=logger)
    assert [e for e in _rows(res, ADDED) if e.port == port] == []
    lines = [c.args[0] for c in logger.v.call_args_list if f"{ADDED}:{port}" in c.args[0]]
    assert len(lines) == 1, lines
    assert res.admin.call_count == 0 and res.redis_cfg.call_count == 0


@pytest.mark.parametrize("family, port", [("kafka", 9093), ("amqp", 5671)])
def test_https_peer_sslyze_api_error_still_asks_the_greeting_on_a_guessed_host(family, port):
    api_error = _stub_sslyze(api_error=True)
    with TlsPeer("silent", fixed_answer=HTTP_400, **TLS13) as https:
        known = _run({(KNOWN, port): https.port}, [KNOWN], None, sslyze=api_error)
        added = _run({(ADDED, port): https.port}, [ADDED], [ADDED], sslyze=api_error)
    assert [e.scan_error for e in _rows(known, KNOWN) if e.port == port], "existing host keeps the error row"
    assert [e for e in _rows(added, ADDED) if e.port == port] == []
    with TlsPeer(family, **TLS13) as real:
        answered = _run({(ADDED, port): real.port}, [ADDED], [ADDED], sslyze=api_error)
    kept = [e for e in _rows(answered, ADDED) if e.port == port]
    assert len(kept) == 1 and kept[0].scan_error and kept[0]._family_confirmed is True


# --------------------------------------------------------------------------
# a real broker on a guessed host is a row, enrichment needs the confirmed family
# --------------------------------------------------------------------------
@pytest.mark.parametrize(
    "family, port, label",
    [("kafka", 9093, "KAFKA-TLS"), ("amqp", 5671, "AMQPS"), ("redis", 6380, "REDIS-TLS")],
)
def test_speculative_host_with_a_real_tls_broker_gets_its_row(family, port, label):
    with TlsPeer(family, **TLS13) as peer:
        res = _run({(ADDED, port): peer.port}, [ADDED], [ADDED])
    kept = [e for e in _rows(res, ADDED) if e.port == port and e.protocol == label]
    assert len(kept) == 1 and kept[0]._family_confirmed is True
    if family == "kafka":
        assert res.admin.call_count == 1       # confirmed family: enrichment runs
    if family == "redis":
        assert res.redis_cfg.call_count == 1


def test_speculative_host_with_a_real_plaintext_redis_gets_its_row():
    with _Listener(reply=_redis_plain_reply) as redis:
        res = _run({(ADDED, 6379): redis.port}, [ADDED], [ADDED])
    assert [(e.protocol, e.port) for e in _rows(res, ADDED)] == [("REDIS-PLAIN", 6379)]


# ==========================================================================
# Task 2 (D-01, D-02, D-03, D-22): derive the hosts, name the rest
# ==========================================================================
import struct  # noqa: E402

import run_scan  # noqa: E402
from quirk.compliance import COMPLIANCE_MAP, UNMAPPED_TITLES  # noqa: E402
from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items  # noqa: E402
from quirk.db import get_session  # noqa: E402
from quirk.scanner.target_outcome import (  # noqa: E402
    ADVISORY_ONLY_ERROR_CATEGORIES,
    LIVENESS_PREPASS_CATEGORIES,
    is_advisory_only_error_row,
)
from tests import connector_coverage_harness as harness  # noqa: E402

NOTICE_TITLE = "Broker scanner did not probe some target hosts"
NOTICE_CATEGORY = "broker_hosts_not_probed"
NOTICE_RECOMMENDATION = (
    "Name any host that should be checked for message brokers in "
    "connectors.broker_targets (host, or host:port for a non-default port), "
    "then re-scan."
)


def _notice_text(hosts_text, n):
    return (
        f"{n} target host(s) were not probed for message brokers: {hosts_text}. "
        "No open port was found on them among the ports this scan checked, so "
        "the broker scanner did not contact them. To probe a broker-only host, "
        "name it in connectors.broker_targets (host, or host:port for a "
        "non-default port)."
    )


def _early_text(hosts_text, n):
    """Review D-40: the notice of a scan that ended before the broker phase."""
    return (
        f"{n} target host(s) were not probed for message brokers: {hosts_text}. "
        "The scan ended before the broker check because no host had an open port "
        "among the ports it checked, so connectors.broker_targets was not probed "
        "either. Add the broker's port to the scanned ports (scan.ports_tls), then re-scan."
    )


# --------------------------------------------------------------------------
# the host derivation (pure)
# --------------------------------------------------------------------------
def test_derive_keeps_todays_hosts_first_then_adds_open_hosts_in_target_order():
    base = ["tls-a", "explicit-b"]
    targets = [("zeta", 9092), ("tls-a", 443), ("alpha", 5672), ("dead", 9092),
               ("zeta", 5672), ("alpha", 6379)]
    open_ports = {"tls-a": {443}, "zeta": {9092}, "alpha": {5672}}
    hosts, spec, not_probed = run_scan._derive_broker_hosts(base, open_ports, targets)
    assert hosts == ["tls-a", "explicit-b", "zeta", "alpha"]
    assert spec == ["zeta", "alpha"]
    assert not_probed == ["dead"]
    assert hosts[:len(base)] == base


def test_derive_never_names_a_broker_targets_host_even_with_nothing_open():
    hosts, spec, not_probed = run_scan._derive_broker_hosts(
        ["named.example"], {}, [("named.example", 9092), ("other", 9092)])
    assert hosts == ["named.example"] and spec == []
    assert not_probed == ["other"]


def test_derive_a_cidr_adds_only_the_members_with_an_open_port():
    targets = [(f"10.77.0.{i}", p) for i in range(1, 6) for p in (9092, 5672)]
    hosts, spec, not_probed = run_scan._derive_broker_hosts(
        [], {"10.77.0.2": {9092}, "10.77.0.4": {5672}}, targets)
    assert hosts == spec == ["10.77.0.2", "10.77.0.4"]
    assert not_probed == ["10.77.0.1", "10.77.0.3", "10.77.0.5"]


@pytest.mark.parametrize("known, target", [("Host.Example", "host.example"),
                                           ("[::1]", "::1"), ("::1", "[::1]")])
def test_derive_does_not_add_a_host_the_list_already_has_in_another_spelling(known, target):
    hosts, spec, not_probed = run_scan._derive_broker_hosts(
        [known], {target: {9092}}, [(target, 9092)])
    assert hosts == [known] and spec == [] and not_probed == []


def test_derive_empty_inputs():
    assert run_scan._derive_broker_hosts([], None, None) == ([], [], [])
    assert run_scan._derive_broker_hosts(["a"], {}, []) == (["a"], [], [])


def test_derive_a_host_with_an_empty_port_set_is_not_open():
    assert run_scan._derive_broker_hosts([], {"c": set()}, [("c", 9092)]) == ([], [], ["c"])


# --------------------------------------------------------------------------
# the notice (row, text, findings, resume)
# --------------------------------------------------------------------------
def test_notice_text_names_ten_then_and_n_more_and_nothing_when_nothing_was_left_out():
    assert run_scan._build_broker_not_probed_advisory([]) is None
    names = [f"h{i:02d}" for i in range(13)]
    row = run_scan._build_broker_not_probed_advisory(names)
    assert row.host == "broker-scanner" and row.port == 0 and row.protocol == "ADVISORY"
    assert row.scan_error_category == NOTICE_CATEGORY
    assert row.scan_error == _notice_text(", ".join(names[:10]) + " and 3 more", 13)
    one = run_scan._build_broker_not_probed_advisory(["x"])
    assert one.scan_error == _notice_text("x", 1)


def test_email_notice_text_is_unchanged_by_the_shared_listing_helper():
    names = [f"h{i:02d}" for i in range(12)]
    assert run_scan._email_not_probed_text(names) == (
        "12 target host(s) were not probed for mail: "
        + ", ".join(names[:10]) + " and 2 more. "
        "None of their scanned ports answered, so the email scanner had no "
        "evidence they are live. To probe a mail-only host, add its mail ports "
        "25, 465, 587, 143, 993, 110 and 995 to scan.ports_tls."
    )


def _confidence_headline(evidence):
    """The confidence the reader sees: score and rating.

    Every ADVISORY row (the liveness pre-pass, the email notice, this one) is
    counted in ``totals.endpoints`` on purpose (evidence.py), the denominator of
    the ``unknown_ratio`` factor. With UNKNOWN rows present that factor, and the
    uncapped sum behind a ceiling, can move in the last digit; the headline is
    the claim made here, and the SUMMARY lists the limit.
    """
    out = compute_confidence(evidence)
    return out["confidence_score"], out["confidence_rating"]


def _notice_row():
    return run_scan._build_broker_not_probed_advisory(["idle.test"])


def _companion():
    return CryptoEndpoint(
        id=27761, host="10.277.6.9", port=443, protocol="TLS",
        tls_version="TLSv1.3", tls_supported_versions="TLSv1.3",
        cert_subject="CN=ok.example", cert_issuer="CN=Real CA",
        cert_pubkey_alg="RSA", cert_pubkey_size=2048, chain_verified=True)


def test_notice_category_is_advisory_only_and_visible_not_hidden():
    from quirk.engine.findings_evaluator import COVERAGE_SKIP_ADVISORY_CATEGORIES
    assert NOTICE_CATEGORY in ADVISORY_ONLY_ERROR_CATEGORIES
    assert NOTICE_CATEGORY not in COVERAGE_SKIP_ADVISORY_CATEGORIES
    assert NOTICE_CATEGORY not in LIVENESS_PREPASS_CATEGORIES
    assert is_advisory_only_error_row(_notice_row()) is True
    assert NOTICE_TITLE in UNMAPPED_TITLES and NOTICE_TITLE not in COMPLIANCE_MAP


def test_notice_is_one_info_coverage_gap_on_the_report_and_on_the_dashboard():
    rows = [_notice_row(), _companion()]
    rep = [f for f in derive_report_findings(rows) if f["title"] == NOTICE_TITLE]
    dash = [f for f in derive_dashboard_finding_items(rows) if f.title == NOTICE_TITLE]
    assert [(f["severity"], f["category"], f["host"], f["port"]) for f in rep] == [
        ("INFO", "coverage_gap", "broker-scanner", 0)]
    assert rep[0]["description"] == _notice_row().scan_error
    assert rep[0]["recommendation"] == NOTICE_RECOMMENDATION
    assert [(f.severity, f.category) for f in dash] == [("INFO", "coverage_gap")]
    assert dash[0].description == rep[0]["description"]
    assert dash[0].remediation == NOTICE_RECOMMENDATION


def test_notice_moves_no_score_confidence_error_count_or_probe_error_rate():
    with_row = build_evidence_summary([_notice_row(), _companion()], [])
    without = build_evidence_summary([_companion()], [])
    assert with_row["probe_error"] == without["probe_error"]
    assert with_row["probe_error"]["count"] == 0
    assert with_row["scan_error"] == without["scan_error"]
    assert compute_confidence(with_row) == compute_confidence(without)
    assert (compute_readiness_score(with_row)["score"]
            == compute_readiness_score(without)["score"])


@pytest.mark.parametrize("word", ["safe", "clean", "passed"])
def test_notice_never_calls_a_host_that_was_not_probed_safe(word):
    f = [x for x in derive_report_findings([_notice_row()]) if x["title"] == NOTICE_TITLE][0]
    assert word not in (f["title"] + " " + f["recommendation"] + " " + f["description"]).lower()


def test_notice_survives_a_resume_once_in_the_rabbit_list_and_never_in_the_email_list():
    mail = run_scan._build_email_not_probed_advisory(["m.test"])
    email, kafka, rabbit, redis = run_scan._restore_broker_email_rows(
        [mail, _notice_row(), _companion()])
    assert [e.scan_error_category for e in email] == ["email_hosts_not_probed"]
    assert [e.scan_error_category for e in rabbit] == [NOTICE_CATEGORY]
    assert kafka == [] and redis == []


# --------------------------------------------------------------------------
# main(): the broker phase over a real scan (real drivers, sockets redirected)
# --------------------------------------------------------------------------
class _Plain:
    """A plaintext Kafka or AMQP stand-in that answers only its own greeting."""

    def __init__(self, kind):
        self.kind = kind
        self.accepted = 0
        self.received = []
        self._sock = socket.socket()
        self._sock.bind((LOOP, 0))
        self._sock.listen(8)
        self._sock.settimeout(0.2)
        self.port = self._sock.getsockname()[1]
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()

    def _loop(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self.accepted += 1
            threading.Thread(target=self._one, args=(conn,), daemon=True).start()

    def _one(self, conn):
        try:
            conn.settimeout(0.4)
            try:
                data = conn.recv(512)
            except socket.timeout:
                data = b""
            self.received.append(data)
            if (self.kind == "kafka" and len(data) >= 12
                    and struct.unpack(">h", data[4:6])[0] == 18):
                conn.sendall(struct.pack(">ii", 4, struct.unpack(">i", data[8:12])[0]))
            elif self.kind == "amqp" and data.startswith(b"AMQP"):
                conn.sendall(b"AMQP\x00\x01\x00\x00")
            elif self.kind == "amqp":
                # RabbitMQ answers bytes that are not its header with its own
                # header, which the fingerprint stage reads as "not TLS".
                conn.sendall(b"AMQP\x00\x00\x09\x01")
            else:
                # An answer that is not a TLS record: the port is open and not
                # TLS, so the fingerprint stage files it as UNKNOWN, not as a
                # TLS candidate.
                conn.sendall(b"\x00" * 8)
        except OSError:
            pass
        finally:
            conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._sock.close()
        self._t.join(timeout=3)


def _install_nmap_stubs(monkeypatch, nmap, calls):
    """Stand in for both nmap entry points; nmap itself is never started.

    ``nmap`` is ``{"up": [...], "open": [(host, port), ...], "liveness_raises": bool,
    "sweep_raises": bool}``. Every call is recorded in ``calls``.
    """
    from quirk.discovery.nmap_parser import NmapHostStatus, NmapOpenPort
    import quirk.discovery.nmap_provider as provider

    def boom(*a, **kw):
        raise AssertionError("a subprocess was started: nmap must never run in this test")

    monkeypatch.setattr(provider, "subprocess", SimpleNamespace(
        run=boom, Popen=boom, TimeoutExpired=Exception))

    def liveness(*a, **kw):
        targets = list(kw["targets"])
        calls["liveness"].append(targets)
        if nmap.get("liveness_raises"):
            raise RuntimeError("liveness check unavailable")
        # "extra_up": addresses nmap reports although they were not asked for
        # (a name that resolves to an excluded address, say)
        return [NmapHostStatus(host=h, up=h in nmap["up"], reason="stub")
                for h in targets + list(nmap.get("extra_up", ()))]

    def sweep(*a, **kw):
        targets = list(kw["targets"])
        calls["sweep"].append(targets)
        if nmap.get("sweep_raises") or set(targets) & set(nmap.get("sweep_raises_for", ())):
            raise RuntimeError("sweep failed")
        return [NmapOpenPort(host=h, port=p, protocol="tcp", service=None)
                for h, p in nmap["open"] if h in targets]

    monkeypatch.setattr(run_scan, "run_nmap_liveness_check", liveness)
    monkeypatch.setattr(run_scan, "run_nmap_discovery", sweep)
    monkeypatch.setattr(run_scan, "is_extra_available", lambda key: True)


def _scan_main(tmp_path, monkeypatch, *, fqdns, routes, ports_tls=(443, 9092, 5672),
               connectors=None, security=None, broker_credentials=None,
               broker_targets=None, nmap=None, argv_extra=(), db_arg=None,
               cidrs=(), exclude_ips=()):
    """One in-process run_scan.main() with every socket redirected to loopback.

    TLS scanning of the 443 candidates is stubbed (it would need real sslyze);
    the broker drivers are the real ones, wrapped only to record what they get.
    """
    cfg_path = harness.build_config(tmp_path, {
        "targets": {"fqdns": list(fqdns), "include_ips": [], "cidrs": list(cidrs),
                    "exclude_ips": list(exclude_ips)},
        "scan": {"ports_tls": list(ports_tls),
                 "timeouts": {"fingerprint_seconds": 1, "broker_seconds": 2}},
        "connectors": dict({"enable_email": False, "enable_modbus": False},
                           **({"enable_nmap": True} if nmap is not None else {}),
                           **({"broker_targets": broker_targets} if broker_targets else {}),
                           **(connectors or {})),
        "security": dict(security or {}),
        **({"broker_credentials": broker_credentials} if broker_credentials else {}),
    })
    calls = {}

    def _spy(name):
        real = getattr(run_scan, name)

        def wrapper(*a, **kw):
            calls[name] = dict(kw, _args=a)
            return real(*a, **kw)
        return wrapper

    for name in ("scan_kafka_targets", "scan_rabbitmq_targets", "scan_redis_targets"):
        monkeypatch.setattr(run_scan, name, _spy(name))
    monkeypatch.setattr(run_scan, "scan_tls_targets", lambda *a, **kw: [])
    stub = _stub_sslyze()
    monkeypatch.setattr(bs, "_scan_one_sslyze_broker", stub)
    monkeypatch.setattr(bs, "_scan_one_sslyze_kafka", stub)
    nmap_calls = {"liveness": [], "sweep": []}
    if nmap is not None:
        _install_nmap_stubs(monkeypatch, nmap, nmap_calls)
    monkeypatch.chdir(tmp_path)
    db = str(tmp_path / "quirk.db")
    monkeypatch.setattr(
        run_scan.sys, "argv",
        ["run_scan.py", "--config", cfg_path, "--db-path", db_arg or db, *argv_extra])
    net = _Net(routes)
    with net:
        try:
            run_scan.main()
        except SystemExit:
            pass
    rows, report, dash = [], [], []
    with get_session(db) as session:
        eps = session.query(CryptoEndpoint).all()
        rows = [(e.host, e.port, e.protocol, e.scan_error_category, e.scan_error,
                 e.service_detail) for e in eps]
        report = derive_report_findings(eps)
        dash = derive_dashboard_finding_items(eps)
        evidence = build_evidence_summary(eps, [])
        without = build_evidence_summary(
            [e for e in eps if e.scan_error_category != NOTICE_CATEGORY], [])
    phase_db = db_arg or db
    return SimpleNamespace(
        net=net, rows=rows, report=report, dash=dash, calls=calls, db=db,
        nmap_calls=nmap_calls, cfg_path=cfg_path, phase_db=phase_db,
        phases={r["phase_name"]: r for r in harness.phase_rows(phase_db)},
        phase_rows=harness.phase_rows(phase_db),
        evidence=evidence, evidence_without_notice=without)


@pytest.fixture(scope="module")
def broker_only_scan(tmp_path_factory):
    """tls.test (HTTPS 443), kafka.test (only 9092), amqp.test (only 5672), idle.test (nothing).

    allow_cleartext_broker_probe is ON and a `default` RabbitMQ credential is
    configured; a management listener stands on 15672 of every host.
    """
    tmp = tmp_path_factory.mktemp("broker-only")
    mp = pytest.MonkeyPatch()
    mp.setenv("QUIRK_277_06_PW", "s3cr3t-277-06")
    try:
        with TlsPeer("silent", fixed_answer=HTTP_400, **TLS13) as https, \
             _Plain("kafka") as kafka, _Plain("amqp") as amqp, \
             _Listener() as m_tls, _Listener() as m_kafka, _Listener() as m_amqp, \
             _Listener() as m_idle:
            scan = _scan_main(
                tmp, mp,
                fqdns=["tls.test", "kafka.test", "amqp.test", "idle.test"],
                routes={
                    ("tls.test", 443): https.port,
                    ("kafka.test", 9092): kafka.port,
                    ("amqp.test", 5672): amqp.port,
                    ("tls.test", 15672): m_tls.port,
                    ("kafka.test", 15672): m_kafka.port,
                    ("amqp.test", 15672): m_amqp.port,
                    ("idle.test", 15672): m_idle.port,
                },
                security={"allow_cleartext_broker_probe": True,
                          "allow_internal_targets": True},
                broker_credentials={"default": {"user": "admin",
                                                "pass_env": "QUIRK_277_06_PW"}},
            )
            scan.mgmt = {
                "tls.test": list(m_tls.received), "kafka.test": list(m_kafka.received),
                "amqp.test": list(m_amqp.received), "idle.test": list(m_idle.received),
            }
            scan.mgmt_accepted = {
                "tls.test": m_tls.accepted, "kafka.test": m_kafka.accepted,
                "amqp.test": m_amqp.accepted, "idle.test": m_idle.accepted,
            }
            scan.kafka_plain_greetings = list(kafka.received)
        return scan
    finally:
        mp.undo()


def test_main_probes_a_host_with_only_9092_open_and_its_finding_is_on_both_surfaces(broker_only_scan):
    s = broker_only_scan
    assert ("kafka.test", 9092, "KAFKA-PLAIN") in {r[:3] for r in s.rows}
    rep = [f for f in s.report if f.get("host") == "kafka.test" and f.get("port") == 9092
           and f["title"].startswith("Plaintext")]
    dash = [f for f in s.dash if f.host == "kafka.test" and f.port == 9092
            and f.title.startswith("Plaintext")]
    assert [f["severity"] for f in rep] == ["HIGH"], rep
    assert [f.severity for f in dash] == ["HIGH"], dash
    assert rep[0]["title"] == dash[0].title


def test_main_probes_a_host_with_only_5672_open_and_its_finding_is_on_both_surfaces(broker_only_scan):
    s = broker_only_scan
    assert ("amqp.test", 5672, "AMQP-PLAIN") in {r[:3] for r in s.rows}
    rep = [f for f in s.report if f.get("host") == "amqp.test" and f.get("port") == 5672
           and f["title"].startswith("Plaintext")]
    dash = [f for f in s.dash if f.host == "amqp.test" and f.port == 5672
            and f.title.startswith("Plaintext")]
    assert [f["severity"] for f in rep] == ["HIGH"], rep
    assert [f.severity for f in dash] == ["HIGH"], dash
    assert rep[0]["title"] == dash[0].title


def test_main_hands_the_drivers_the_added_hosts_as_speculative_and_no_other(broker_only_scan):
    calls = broker_only_scan.calls
    for name in ("scan_kafka_targets", "scan_rabbitmq_targets", "scan_redis_targets"):
        assert calls[name]["hosts"] == ["tls.test", "kafka.test", "amqp.test"], name
        assert calls[name]["speculative_hosts"] == ["kafka.test", "amqp.test"], name
        assert "idle.test" not in calls[name]["hosts"]


def test_main_credential_and_management_request_go_to_the_tls_host_only_with_the_opt_in_on(
    broker_only_scan,
):
    """The whole phase, the real three drivers, allow_cleartext_broker_probe on and a
    `default` credential set: the management request goes to the TLS host only."""
    s = broker_only_scan
    assert s.mgmt_accepted["tls.test"] >= 1                       # control: it did go there
    assert b"Authorization: Basic" in s.mgmt["tls.test"][0]
    for added in ("kafka.test", "amqp.test", "idle.test"):
        assert s.mgmt_accepted[added] == 0, added
        assert not s.net.tried(added, 15672), added
    advisories = {(r[0], r[5]) for r in s.rows if r[2] == "ADVISORY" and r[5]}
    assert ("tls.test", bs.ADVISORY_BROKER_CLEARTEXT) in advisories
    assert ("tls.test", bs.ADVISORY_BROKER_CREDENTIAL) in advisories
    assert not [a for a in advisories if a[0] in ("kafka.test", "amqp.test", "idle.test")]


def test_main_names_the_host_with_nothing_open_once_and_it_is_not_an_error(broker_only_scan):
    s = broker_only_scan
    notice = [r for r in s.rows if r[3] == NOTICE_CATEGORY]
    assert len(notice) == 1
    host, port, proto, _cat, text, _detail = notice[0]
    assert (host, port, proto) == ("broker-scanner", 0, "ADVISORY")
    assert text == _notice_text("idle.test", 1)
    for findings in (
        [(f["title"], f["severity"], f.get("category")) for f in s.report],
        [(f.title, f.severity, f.category) for f in s.dash],
    ):
        assert findings.count((NOTICE_TITLE, "INFO", "coverage_gap")) == 1
    assert s.evidence["probe_error"] == s.evidence_without_notice["probe_error"]
    assert s.evidence["scan_error"] == s.evidence_without_notice["scan_error"]
    assert _confidence_headline(s.evidence) == _confidence_headline(s.evidence_without_notice)
    assert (compute_readiness_score(s.evidence)["score"]
            == compute_readiness_score(s.evidence_without_notice)["score"])
    assert s.phases["broker_scanning"]["status"] == "ran"


def test_main_only_default_broker_ports_were_tried_on_the_added_hosts(broker_only_scan):
    """D-03: no port outside the drivers' defaults is probed (the fingerprint
    stage's own ports aside), and nothing was tried on a host with nothing open."""
    tried = set(broker_only_scan.net.attempts)
    broker_ports = {9092, 9093, 9094, 5672, 5671, 6379, 6380}
    added = {p for h, p in tried if h in ("kafka.test", "amqp.test")}
    assert added <= broker_ports | {443}, added
    assert not {p for h, p in tried if h == "idle.test"} - {443, 9092, 5672}


@pytest.mark.parametrize("how", ["disabled", "missing-extra"])
def test_main_with_the_connector_off_or_the_extra_missing_has_no_notice_and_no_probe(
    tmp_path, monkeypatch, how,
):
    if how == "missing-extra":
        monkeypatch.setattr(bs, "KAFKA_AVAILABLE", False)
    with _Plain("kafka") as kafka:
        s = _scan_main(
            tmp_path, monkeypatch, fqdns=["kafka.test", "idle.test"],
            routes={("kafka.test", 9092): kafka.port},
            connectors={"enable_broker": how != "disabled"})
    assert not [r for r in s.rows if r[3] == NOTICE_CATEGORY]
    assert not [f for f in s.report if f["title"] == NOTICE_TITLE]
    assert not [f for f in s.dash if f.title == NOTICE_TITLE]
    assert s.calls == {}
    tried_ports = {p for _h, p in s.net.attempts}
    assert not tried_ports & {9093, 9094, 5671, 6379, 6380, 15672}
    phase = s.phases["broker_scanning"]
    assert phase["status"] == "skipped"
    assert phase["reason"] == ("disabled-by-config" if how == "disabled" else "missing-extra")


def test_main_a_scan_with_no_open_host_skips_the_broker_phase_and_keeps_the_notice(
    tmp_path, monkeypatch,
):
    s = _scan_main(tmp_path, monkeypatch, fqdns=["idle.test", "idle2.test"], routes={})
    phase = s.phases["broker_scanning"]
    assert (phase["status"], phase["reason"]) == ("skipped", "no-eligible-targets")
    assert phase["detail"] == (
        "no target host with an open port, no TLS-scanned host and "
        "connectors.broker_targets is empty")
    assert s.calls == {}
    notice = [r for r in s.rows if r[3] == NOTICE_CATEGORY]
    assert len(notice) == 1 and notice[0][4] == _notice_text("idle.test, idle2.test", 2)
    assert [f.title for f in s.dash].count(NOTICE_TITLE) == 1
    assert [f["title"] for f in s.report].count(NOTICE_TITLE) == 1


def test_main_a_broker_targets_host_with_nothing_open_is_probed_not_named(tmp_path, monkeypatch):
    s = _scan_main(tmp_path, monkeypatch, fqdns=["idle.test", "named.test"], routes={},
                   broker_targets=["named.test"])
    assert not [r for r in s.rows if r[3] == NOTICE_CATEGORY and "named.test" in (r[4] or "")]
    notice = [r for r in s.rows if r[3] == NOTICE_CATEGORY]
    assert len(notice) == 1 and notice[0][4] == _notice_text("idle.test", 1)
    assert s.calls["scan_kafka_targets"]["hosts"] == ["named.test"]
    assert s.calls["scan_kafka_targets"]["speculative_hosts"] == []


def test_divergence_family_emits_the_broker_notice_on_both_surfaces():
    """The divergence gate excludes coverage_gap from its legs, so the family's
    both-surfaces expectation is asserted here (as for the email notice)."""
    from tests.fixtures.divergence_rows import FAMILY_ROWS

    rows = FAMILY_ROWS["broker_hosts_not_probed"]()
    assert [f["severity"] for f in derive_report_findings(rows) if f["title"] == NOTICE_TITLE] == ["INFO"]
    assert [f.severity for f in derive_dashboard_finding_items(rows) if f.title == NOTICE_TITLE] == ["INFO"]


# ==========================================================================
# Task 3 (D-32, D-35): hosts nmap found alive with nothing open
# ==========================================================================
import json  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402
from pathlib import Path  # noqa: E402

NMAP_PORTS = (9092, 5672)


def _nmap(tmp_path, monkeypatch, *, hosts, up, open_ports=(), routes=None,
          nmap_extra=None, **kw):
    spec = dict({"up": set(up), "open": list(open_ports)}, **(nmap_extra or {}))
    return _scan_main(
        tmp_path, monkeypatch, fqdns=hosts, routes=routes or {}, ports_tls=NMAP_PORTS,
        nmap=spec, **kw)


def _broker_rows(s):
    return [r for r in s.phase_rows if r["phase_name"] == "broker_scanning"]


def _notice_rows(s):
    return [r for r in s.rows if r[3] == NOTICE_CATEGORY]


def _cache_files(tmp_path):
    return sorted(Path(tmp_path, "out", ".cache").glob("*.json"))


def test_nmap_a_host_that_answered_with_nothing_open_is_named_once_a_dead_host_is_not(
    tmp_path, monkeypatch,
):
    with _Plain("kafka") as kafka:
        s = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test", "c.test"],
                  up={"a.test", "b.test"}, open_ports=[("a.test", 9092)],
                  routes={("a.test", 9092): kafka.port})
    notice = _notice_rows(s)
    assert len(notice) == 1 and notice[0][4] == _notice_text("b.test", 1)
    # c.test did not answer the liveness check: it has its own row, not this notice
    assert [r[0] for r in s.rows if r[3] == "liveness_skip"] == ["c.test"]
    assert s.calls["scan_kafka_targets"]["hosts"] == ["a.test"]
    assert s.calls["scan_kafka_targets"]["speculative_hosts"] == ["a.test"]
    assert ("a.test", 9092, "KAFKA-PLAIN") in {r[:3] for r in s.rows}
    assert [f.title for f in s.dash].count(NOTICE_TITLE) == 1
    assert [f["title"] for f in s.report].count(NOTICE_TITLE) == 1


def test_nmap_a_broker_targets_host_that_answered_with_nothing_open_is_probed_not_named(
    tmp_path, monkeypatch,
):
    with _Plain("kafka") as kafka:
        s = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"],
                  up={"a.test", "b.test"}, open_ports=[("a.test", 9092)],
                  routes={("a.test", 9092): kafka.port}, broker_targets=["b.test"])
    assert _notice_rows(s) == []
    assert s.calls["scan_kafka_targets"]["hosts"] == ["b.test", "a.test"]   # listed host first
    assert s.calls["scan_kafka_targets"]["speculative_hosts"] == ["a.test"]


@pytest.mark.parametrize("how", ["disabled", "missing-extra"])
def test_nmap_connector_off_or_extra_missing_names_nobody_when_the_scan_runs_on(
    tmp_path, monkeypatch, how,
):
    if how == "missing-extra":
        monkeypatch.setattr(bs, "KAFKA_AVAILABLE", False)
    with _Plain("kafka") as kafka:
        s = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"],
                  up={"a.test", "b.test"}, open_ports=[("a.test", 9092)],
                  routes={("a.test", 9092): kafka.port},
                  connectors={"enable_broker": how != "disabled"})
    assert _notice_rows(s) == []
    assert [f.title for f in s.dash].count(NOTICE_TITLE) == 0
    assert s.calls == {}


def test_nmap_excluded_hosts_are_never_probed_by_the_sweep_or_named(tmp_path, monkeypatch):
    s = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test", "x.test"],
              up={"a.test", "b.test", "x.test"}, exclude_ips=["x.test"],
              nmap_extra={"extra_up": ["x.test"]})
    assert all("x.test" not in batch for batch in s.nmap_calls["liveness"])
    detail = _broker_rows(s)[0]["detail"]
    assert "x.test" not in detail and "a.test, b.test" in detail


def test_nmap_a_full_slash_24_names_ten_hosts_and_counts_the_rest(tmp_path, monkeypatch):
    hosts = [f"192.0.2.{i}" for i in range(1, 255)]
    s = _nmap(tmp_path, monkeypatch, hosts=[], cidrs=["192.0.2.0/24"], up=set(hosts))
    assert _broker_rows(s)[0]["detail"] == _early_text(
        ", ".join(hosts[:10]) + " and 244 more", 254)


# ---- the early end (D-35) ------------------------------------------------
def test_nmap_nothing_open_anywhere_ends_early_and_the_notice_is_the_phase_detail(
    tmp_path, monkeypatch, capsys,
):
    s = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test", "c.test"],
              up={"a.test", "b.test"}, broker_targets=["a.test"])
    out = capsys.readouterr().out
    expected = _early_text("a.test, b.test", 2)      # also the broker_targets host
    assert expected in out.replace("\n", " ") or expected in out
    rows = _broker_rows(s)
    assert len(rows) == 1
    assert (rows[0]["status"], rows[0]["reason"]) == ("skipped", "no-eligible-targets")
    assert rows[0]["detail"] == expected
    # the scan ended before any connector or broker stage, and stored no endpoint
    assert s.calls == {}
    assert s.rows == []
    assert [r["phase_name"] for r in s.phase_rows] == ["broker_scanning"]


def test_nmap_early_end_with_no_responding_host_says_so_and_names_nobody(tmp_path, monkeypatch, capsys):
    s = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"], up=set())
    rows = _broker_rows(s)
    assert (rows[0]["status"], rows[0]["reason"]) == ("skipped", "no-eligible-targets")
    assert "no responding host was recorded" in rows[0]["detail"]
    assert "a.test" not in rows[0]["detail"] and "b.test" not in rows[0]["detail"]
    assert "not probed for message brokers" not in capsys.readouterr().out
    assert s.rows == []


@pytest.mark.parametrize("how, reason, detail_has", [
    ("disabled", "disabled-by-config", "enable_broker is false"),
    ("missing-extra", "missing-extra", "kafka-python not installed"),
])
def test_nmap_early_end_with_the_connector_off_or_the_extra_missing_keeps_the_usual_reason(
    tmp_path, monkeypatch, capsys, how, reason, detail_has,
):
    if how == "missing-extra":
        monkeypatch.setattr(bs, "KAFKA_AVAILABLE", False)
    s = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"], up={"a.test", "b.test"},
              connectors={"enable_broker": how != "disabled"})
    rows = _broker_rows(s)
    assert (rows[0]["status"], rows[0]["reason"]) == ("skipped", reason)
    assert detail_has in rows[0]["detail"]
    assert "a.test" not in rows[0]["detail"]
    assert "not probed for message brokers" not in capsys.readouterr().out
    assert s.rows == []


def test_nmap_failed_liveness_check_names_nobody_and_failed_sweep_names_its_hosts_not(
    tmp_path, monkeypatch,
):
    # the liveness check failed: nobody is known to have responded
    s = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"], up={"a.test", "b.test"},
              nmap_extra={"liveness_raises": True})
    assert "no responding host was recorded" in _broker_rows(s)[0]["detail"]
    assert s.nmap_calls["sweep"] == [["a.test", "b.test"]]   # it swept everything, as before

    # one sweep batch failed: its hosts' ports were not read, so they are not named;
    # its error row stays, and the scan runs on because another batch found a port
    monkeypatch.setattr(run_scan, "_MAX_HOSTS_PER_CIDR", 2)
    with _Plain("kafka") as kafka:
        s2 = _nmap(tmp_path / "second", monkeypatch,
                   hosts=["a.test", "b.test", "c.test", "d.test"],
                   up={"a.test", "b.test", "c.test", "d.test"},
                   open_ports=[("a.test", 9092)], routes={("a.test", 9092): kafka.port},
                   nmap_extra={"sweep_raises_for": {"c.test"}}) if (tmp_path / "second").mkdir() is None else None
    notice = _notice_rows(s2)
    assert len(notice) == 1 and notice[0][4] == _notice_text("b.test", 1)
    assert [r[0] for r in s2.rows if r[3] == "discovery_exception"] == ["discovery-batch-2"]


# ---- the readers (T-277-29) -----------------------------------------------
def _seed_earlier_complete_scan(db_path):
    from quirk.db import init_db
    init_db(db_path)
    when = datetime(2026, 12, 1, 9, 0, 0)
    with get_session(db_path) as session:
        for i, host in enumerate(("10.277.0.1", "10.277.0.2")):
            session.add(CryptoEndpoint(
                host=host, port=443, protocol="TLS", tls_version="TLSv1.2",
                cert_subject=f"CN=h{i}", cert_issuer="CN=Real CA", cert_pubkey_alg="RSA",
                cert_pubkey_size=2048, chain_verified=True, scanned_at=when,
                scan_run_id="2026-12-01T09:00:00+00:00"))
        session.commit()


def _reader_snapshot(db_path, monkeypatch, job_id=None):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from quirk.dashboard.api.app import create_app
    from quirk.dashboard.api.deps import get_db
    from quirk.merge.scan import _assemble_union
    from quirk.models import QRAMMAnswer, QRAMMSession
    from quirk.qramm.evidence_bridge import populate_cvi_suggestions
    from quirk.qramm.questions import QRAMM_QUESTIONS

    engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    snap = {}
    db = Session()
    try:
        snap["merge"] = sorted((e.host, e.port, e.protocol, e.scan_run_id) for e in _assemble_union(db))
        qs = QRAMMSession(org_name="277-06", created_at=datetime.now(timezone.utc),
                          updated_at=datetime.now(timezone.utc), status="draft")
        db.add(qs)
        db.flush()
        for q in (q for q in QRAMM_QUESTIONS if q["dimension"] == "CVI"):
            db.add(QRAMMAnswer(session_id=qs.id, question_number=q["question_number"],
                               dimension="CVI", practice_area=q["practice_area"]))
        db.commit()
        populate_cvi_suggestions(qs.id, db)
        snap["qramm"] = sorted(
            (a.question_number, a.suggested_answer, a.evidence_source)
            for a in db.query(QRAMMAnswer).filter(QRAMMAnswer.session_id == qs.id).all())
    finally:
        db.close()

    app = create_app()

    def _get_db():
        d = Session()
        try:
            yield d
        finally:
            d.close()

    app.dependency_overrides[get_db] = _get_db
    monkeypatch.setattr("quirk.dashboard.api.routes.scan._default_db_path", lambda: str(db_path))
    client = TestClient(app, headers={"X-Quirk-Request": "1"})
    latest = client.get("/api/scan/latest").json()
    snap["latest"] = {"scan_id": latest["meta"]["scan_id"], "score": latest["score"],
                      "n_findings": len(latest["findings"]),
                      "n_certs": len(latest["certificates"])}
    if job_id:
        snap["result_summary"] = client.get(f"/api/jobs/{job_id}/result-summary").json()
        snap["coverage"] = client.get(f"/api/jobs/{job_id}/coverage").json()
    return snap


@pytest.mark.parametrize("reader", ["merge", "qramm", "latest", "result_summary", "coverage"])
def test_nmap_early_end_moves_no_reader_and_serves_the_row(tmp_path, monkeypatch, reader):
    from quirk.models import ScanJob

    db = str(tmp_path / "quirk.db")
    _seed_earlier_complete_scan(db)
    before = _reader_snapshot(db, monkeypatch)
    assert before["merge"] and before["latest"]["n_certs"] == 2     # the readers see the earlier scan
    started = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=1)
    s = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"], up={"a.test", "b.test"})
    finished = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=1)
    run_id = _broker_rows(s)[0]["scan_run_id"]
    with get_session(db) as session:
        session.add(ScanJob(job_id="job-277-06", status="completed", target="a.test",
                            profile="standard", calibration="balanced",
                            started_at=started, completed_at=finished, scan_run_id=run_id))
        session.commit()
    after = _reader_snapshot(db, monkeypatch, job_id="job-277-06")
    if reader in ("merge", "qramm", "latest"):
        assert after[reader] == before[reader]
    elif reader == "result_summary":
        assert after["result_summary"] == {"endpoint_count": 0}
    else:
        cov = after["coverage"]
        assert cov["recorded"] is True and (cov["ran"], cov["skipped"]) == (0, 1)
        assert cov["phases"][0]["phase_name"] == "broker_scanning"
        assert cov["phases"][0]["status"] == "skipped"
        assert cov["phases"][0]["reason"] == "no-eligible-targets"
        assert cov["phases"][0]["detail"] == _early_text("a.test, b.test", 2)
    with get_session(db) as session:
        assert session.query(CryptoEndpoint).filter(
            CryptoEndpoint.scan_run_id == run_id).count() == 0


def test_nmap_early_end_row_lands_in_the_db_path_database_and_in_no_other(tmp_path, monkeypatch):
    from quirk.db import init_db
    other = str(tmp_path / "dashboard.db")
    init_db(other)
    s = _nmap(tmp_path, monkeypatch, hosts=["a.test"], up={"a.test"}, db_arg=other)
    mine = [r for r in harness.phase_rows(other) if r["phase_name"] == "broker_scanning"]
    assert len(mine) == 1 and mine[0]["detail"] == _early_text("a.test", 1)
    assert harness.phase_rows(s.db) == []


# ---- resume and the caches (D-32) -----------------------------------------
def test_nmap_resume_from_a_completed_batch_names_the_same_hosts_and_leaves_one_row(
    tmp_path, monkeypatch,
):
    first = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"], up={"a.test", "b.test"})
    run_id = _broker_rows(first)[0]["scan_run_id"]
    second = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"], up={"a.test", "b.test"},
                   argv_extra=("--resume-scan-id", run_id))
    assert second.nmap_calls == {"liveness": [], "sweep": []}      # batch 1 was not swept again
    rows = _broker_rows(second)
    assert len(rows) == 1 and rows[0]["detail"] == _early_text("a.test, b.test", 2)


def test_nmap_resume_names_the_current_hosts_in_the_one_row_and_a_new_open_port_replaces_it(
    tmp_path, monkeypatch,
):
    first = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"], up={"a.test", "b.test"})
    run_id = _broker_rows(first)[0]["scan_run_id"]
    for cache in _cache_files(tmp_path):                            # force a fresh sweep
        cache.unlink()
    second = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test", "c.test"],
                   up={"a.test", "b.test", "c.test"}, argv_extra=("--resume-scan-id", run_id))
    rows = _broker_rows(second)
    assert len(rows) == 1 and rows[0]["detail"] == _early_text("a.test, b.test, c.test", 3)
    for cache in _cache_files(tmp_path):
        cache.unlink()
    with _Plain("kafka") as kafka:
        third = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"],
                      up={"a.test", "b.test"}, open_ports=[("a.test", 9092)],
                      routes={("a.test", 9092): kafka.port},
                      argv_extra=("--resume-scan-id", run_id))
    rows = _broker_rows(third)
    assert len(rows) == 1
    assert (rows[0]["status"], rows[0]["reason"]) == ("ran", None)    # the row says what the phase did
    assert _notice_rows(third)[0][4] == _notice_text("b.test", 1)


def test_nmap_whole_discovery_cache_names_the_same_hosts_and_an_old_cache_names_nobody(
    tmp_path, monkeypatch,
):
    with _Plain("kafka") as kafka:
        routes = {("a.test", 9092): kafka.port}
        first = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"],
                      up={"a.test", "b.test"}, open_ports=[("a.test", 9092)],
                      routes=routes, argv_extra=("--cache",))
        assert _notice_rows(first)[0][4] == _notice_text("b.test", 1)
        whole = [p for p in _cache_files(tmp_path) if "targets" in json.loads(p.read_text())]
        assert len(whole) == 1
        # served from the discovery cache: no sweep, the same notice
        second = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"],
                       up={"a.test", "b.test"}, open_ports=[("a.test", 9092)],
                       routes=routes, argv_extra=("--cache", "--resume"))
        assert second.nmap_calls == {"liveness": [], "sweep": []}
        assert _notice_rows(second)[-1][4] == _notice_text("b.test", 1)
        seen = len(_notice_rows(second))      # the DB is shared by these runs, so count
        # a cache file written before this key existed: no crash, nobody invented
        data = json.loads(whole[0].read_text())
        data.pop("responded_no_open")
        whole[0].write_text(json.dumps(data))
        old = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"],
                    up={"a.test", "b.test"}, open_ports=[("a.test", 9092)],
                    routes=routes, argv_extra=("--cache", "--resume"))
        assert len(_notice_rows(old)) == seen      # no notice added: nobody invented
        # a corrupted entry is skipped, a good one kept
        data["responded_no_open"] = ["b.test", 7, {"x": 1}, "bad name!", "x" * 300, None]
        whole[0].write_text(json.dumps(data))
        bad = _nmap(tmp_path, monkeypatch, hosts=["a.test", "b.test"],
                    up={"a.test", "b.test"}, open_ports=[("a.test", 9092)],
                    routes=routes, argv_extra=("--cache", "--resume"))
        assert len(_notice_rows(bad)) == seen + 1
        assert _notice_rows(bad)[-1][4] == _notice_text("b.test", 1)


def test_nmap_cache_readers_are_strict():
    from quirk.engine.cache import hosts_to_serial, serial_to_hosts
    assert serial_to_hosts(None) == [] and serial_to_hosts("b.test") == [] and serial_to_hosts({"a": 1}) == []
    assert serial_to_hosts(["a.test", "a.test", 3, "", "two words", "[::1]", "10.0.0.1"]) == [
        "a.test", "[::1]", "10.0.0.1"]
    assert hosts_to_serial(["a.test", "a.test", None, "bad name"]) == ["a.test"]
