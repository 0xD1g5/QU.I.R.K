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
