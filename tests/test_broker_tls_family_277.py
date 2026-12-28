"""Phase 277 DETECT-17: a TLS broker is named after its own greeting.

Before this change a TLS Redis on an explicitly listed port was stored as
``KAFKA-TLS``: all three drivers probe an override port and the dedupe kept the
first row (Kafka, RabbitMQ, Redis). Now each driver asks the port for its own
family's greeting (Redis PING, Kafka ApiVersions v0, the AMQP header) over TLS,
the dedupe labels the endpoint by the family that answered, and a port nobody
answered keeps today's label with an ``:UNCONFIRMED`` marker.

The drivers and the dedupe are the real ones, against real loopback TLS peers
(tests/broker_tls_helpers.py). sslyze is stubbed in most cases (it takes about
30 s per port); one ``slow`` case runs it for real. Every peer records what it
received, so the tests assert that only the greeting was sent.
"""
from __future__ import annotations

import socket
import ssl
import struct
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import quirk.scanner.broker_scanner as bs
import run_scan
from quirk.engine.findings_evaluator import derive_report_findings
from quirk.models import CryptoEndpoint
from quirk.util.broker_detail import (
    UNCONFIRMED_SENTENCE,
    broker_tls_detail,
    broker_type_unconfirmed,
)
from tests.broker_tls_helpers import AMQP_HEADER, TlsPeer, _make_server_cert

HOST = "127.0.0.1"
TLS12 = {"min_version": ssl.TLSVersion.TLSv1_2, "max_version": ssl.TLSVersion.TLSv1_2}
TLS13 = {"min_version": ssl.TLSVersion.TLSv1_3, "max_version": ssl.TLSVersion.TLSv1_3}
WEAK = "AES128-SHA:AES256-SHA:@SECLEVEL=0"

class _Judges(dict):
    """Looked up at call time so a missing judge fails its own test, not the import."""

    def __getitem__(self, fam):
        return getattr(bs, {"kafka": "_kafka_judge", "amqp": "_amqp_judge", "redis": "_redis_judge"}[fam])

    def items(self):
        return [(f, self[f]) for f in ("kafka", "amqp", "redis")]

    def values(self):
        return [self[f] for f in ("kafka", "amqp", "redis")]

    def __iter__(self):
        return iter(("kafka", "amqp", "redis"))


JUDGES = _Judges()
LABEL = {"kafka": "KAFKA-TLS", "amqp": "AMQPS", "redis": "REDIS-TLS"}

KAFKA_FRAME = struct.pack(
    ">i", 10 + len(bs._KAFKA_PROBE_CLIENT_ID),
) + struct.pack(
    ">hhih", bs._KAFKA_API_VERSIONS_KEY, 0, bs._KAFKA_PROBE_CORRELATION_ID,
    len(bs._KAFKA_PROBE_CLIENT_ID),
) + bs._KAFKA_PROBE_CLIENT_ID
GREETINGS = {KAFKA_FRAME, AMQP_HEADER, b"PING\r\n"}


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _stub_sslyze(tls_version="TLSv1.3", cipher="TLS_AES_256_GCM_SHA384", weak=False):
    """sslyze stand-in: a row for a port something listens on, none otherwise."""
    def fake(host, port, timeout, logger=None, *, outcome=None):
        if not bs._tcp_listening(host, port, 1):
            return None
        ep = CryptoEndpoint(host=host, port=port, protocol="KAFKA-TLS")
        ep.tls_version = tls_version
        ep.cipher_suite = cipher
        ep.tls_pfs_supported = not weak
        ep.tls_weak_ciphers_present = weak
        ep.cert_pubkey_alg = "RSA"
        ep.cert_pubkey_size = 2048
        ep.cert_subject = "CN=localhost"
        ep.cert_issuer = "CN=localhost"
        return ep
    return fake


def _run_drivers(port, *, sslyze=None, timeout=2, host=HOST, ports=None):
    """The three real drivers with one shared override, then the real dedupe.

    Returns ``(written, kept)`` where each is a list of ``(family, row)`` for
    ``port``. Enrichments are stubbed to {} (they have their own tests).
    """
    stub = sslyze or _stub_sslyze()
    ov = {host: list(ports or [port])}
    with patch.object(bs, "_scan_one_sslyze_broker", stub), \
         patch.object(bs, "_scan_one_sslyze_kafka", stub), \
         patch.object(bs, "_enrich_kafka_admin", return_value={}), \
         patch.object(bs, "_enrich_redis_config", return_value={}):
        k = bs.scan_kafka_targets([host], timeout, "standard", port_overrides=ov)
        r = bs.scan_rabbitmq_targets([host], None, None, timeout, port_overrides=ov)
        rd = bs.scan_redis_targets([host], timeout, port_overrides=ov)
    written = [(f, e) for f, rows in (("kafka", k), ("amqp", r), ("redis", rd))
               for e in rows if e.port == port]
    k2, r2, rd2 = run_scan._dedupe_broker_api_error_rows(k, r, rd)
    kept = [e for rows in (k2, r2, rd2) for e in rows if e.port == port]
    return written, kept


def _tls_row(label, port, *, confirmed, host=HOST, cipher="TLS_AES_256_GCM_SHA384",
             version="TLSv1.3"):
    ep = CryptoEndpoint(host=host, port=port, protocol=label, tls_version=version,
                        cipher_suite=cipher, service_detail=f"{label}:{port}")
    if confirmed is not None:
        ep._family_confirmed = confirmed
    return ep


class _RawServer:
    """Accepts TCP and hands each connection to ``handler(conn, index)``."""

    def __init__(self, handler):
        self._sock = socket.socket()
        self._sock.bind((HOST, 0))
        self._sock.listen(8)
        self._sock.settimeout(0.2)
        self.port = self._sock.getsockname()[1]
        self.accepted = 0
        self._stop = threading.Event()
        self._handler = handler
        self._threads = []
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
            idx = self.accepted
            self.accepted += 1
            t = threading.Thread(target=self._run, args=(conn, idx), daemon=True)
            self._threads.append(t)
            t.start()

    def _run(self, conn, idx):
        try:
            self._handler(conn, idx, self._stop)
        except OSError:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._sock.close()
        self._t.join(timeout=3)
        for t in self._threads:
            t.join(timeout=5)


def _drip_handler(tmp_path):
    certfile, keyfile = _make_server_cert(Path(tmp_path))
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(certfile, keyfile)

    def handle(conn, idx, stop):
        conn.settimeout(3)
        s = ctx.wrap_socket(conn, server_side=True)
        for _ in range(40):
            if stop.is_set():
                return
            s.sendall(b"+")
            time.sleep(0.2)
    return handle


# --------------------------------------------------------------------------
# greeting: the truth table
# --------------------------------------------------------------------------
@pytest.mark.parametrize("version", [TLS12, TLS13], ids=["tls12", "tls13"])
@pytest.mark.parametrize("peer_family", ["kafka", "amqp", "redis"])
def test_greeting_truth_table_names_only_the_family_that_answers(peer_family, version):
    with TlsPeer(peer_family, **version) as peer:
        got = {fam: bool(bs._tls_greeting(HOST, peer.port, 2, judge))
               for fam, judge in JUDGES.items()}
    assert got == {fam: fam == peer_family for fam in JUDGES}, got


def test_greeting_silent_peer_answers_no_family_and_ends_in_the_deadline():
    with TlsPeer("silent", **TLS13) as peer:
        t0 = time.monotonic()
        got = {fam: bs._tls_greeting(HOST, peer.port, 1, judge) for fam, judge in JUDGES.items()}
        elapsed = time.monotonic() - t0
    assert got == {"kafka": False, "amqp": False, "redis": False}
    assert elapsed < 3 * 1 + 1.5, elapsed


def test_greeting_client_certificate_required_is_false_and_never_raises():
    for version in (TLS12, TLS13):
        with TlsPeer("redis", require_client_cert=True, **version) as peer:
            for judge in JUDGES.values():
                assert bs._tls_greeting(HOST, peer.port, 2, judge) is False
            row = bs._probe_redis_tls(HOST, peer.port, 2)
        # TLS 1.3 completes client-side, so the row exists with no answer; TLS 1.2
        # fails the handshake and is an error row. Neither raises.
        assert row is not None
        assert getattr(row, "_family_confirmed", False) is False


def test_greeting_refused_port_is_false_without_raising():
    s = socket.socket()
    s.bind((HOST, 0))
    port = s.getsockname()[1]
    s.close()
    for judge in JUDGES.values():
        assert bs._tls_greeting(HOST, port, 1, judge) is False


@pytest.mark.parametrize("family", ["kafka", "amqp", "redis"])
def test_greeting_drivers_set_confirmed_for_own_peer_only(family):
    with TlsPeer(family, **TLS13) as peer:
        written, _kept = _run_drivers(peer.port)
    seen = {f: getattr(e, "_family_confirmed", "absent") for f, e in written}
    assert seen == {f: f == family for f in ("kafka", "amqp", "redis")}, seen


def test_greeting_sends_only_the_greeting_and_no_credential(monkeypatch):
    """Recorded bytes on every peer: the greeting, never AUTH, SASL or Authorization."""
    secret = "s3cr3t-greeting-test-value"
    monkeypatch.setenv("QUIRK_277_BROKER_PW", secret)
    cred = MagicMock(user="admin", pass_env="QUIRK_277_BROKER_PW")
    for family in ("kafka", "amqp", "redis", "silent"):
        with TlsPeer(family, **TLS13) as peer:
            stub = _stub_sslyze()
            ov = {HOST: [peer.port]}
            with patch.object(bs, "_scan_one_sslyze_broker", stub), \
                 patch.object(bs, "_scan_one_sslyze_kafka", stub), \
                 patch.object(bs, "_enrich_kafka_admin", return_value={}), \
                 patch.object(bs, "_enrich_redis_config", return_value={}):
                bs.scan_kafka_targets([HOST], 1, "standard", port_overrides=ov)
                bs.scan_rabbitmq_targets(
                    [HOST], None, None, 1, port_overrides=ov,
                    broker_credentials={"default": cred})
                bs.scan_redis_targets([HOST], 1, port_overrides=ov)
            received = list(peer.received)
        assert received, family
        for chunk in received:
            # A peer of another family stops reading early, so what it recorded
            # may be a prefix of the greeting, never anything else.
            assert any(g.startswith(chunk) for g in GREETINGS), (family, chunk)
            for forbidden in (b"AUTH", b"SASL", b"Authorization", secret.encode()):
                assert forbidden not in chunk


# --------------------------------------------------------------------------
# greeting: connection counts and the weak-suite retry (D-34)
# --------------------------------------------------------------------------
def test_greeting_modern_redis_uses_one_connection_and_one_ping():
    with TlsPeer("redis", **TLS13) as peer:
        ep = bs._probe_redis_tls(HOST, peer.port, 3)
        accepted, received = peer.accepted, list(peer.received)
    assert ep.scan_error is None and ep.tls_version == "TLSv1.3"
    assert ep._family_confirmed is True
    assert accepted == 1 and received == [b"PING\r\n"]


def test_greeting_weak_suite_redis_is_read_on_a_second_connection_with_one_ping():
    with TlsPeer("redis", ciphers=WEAK, **TLS12) as peer:
        ep = bs._probe_redis_tls(HOST, peer.port, 3)
        accepted, failures, received = peer.accepted, peer.handshake_failures, list(peer.received)
    assert ep.scan_error is None, ep.scan_error
    assert ep.protocol == "REDIS-TLS" and ep.tls_version == "TLSv1.2"
    assert "AES" in ep.cipher_suite and "SHA" in ep.cipher_suite
    assert ep._family_confirmed is True
    assert (accepted, failures) == (2, 1)
    assert received == [b"PING\r\n"]


def test_greeting_weak_suite_redis_row_is_written_by_the_driver():
    """D-08: the Redis driver wrote no row at all for this server before."""
    with TlsPeer("redis", ciphers=WEAK, **TLS12) as peer:
        ep = bs.scan_one_redis(HOST, peer.port, 3, probe_mode="tls")
    assert ep is not None and ep.protocol == "REDIS-TLS"
    assert ep.service_detail == f"REDIS-TLS:{peer.port}"
    assert ep._family_confirmed is True


def test_deadline_peer_that_stalls_the_handshake_costs_one_connection():
    with TlsPeer("redis", hang_handshake=True) as peer:
        t0 = time.monotonic()
        ep = bs._probe_redis_tls(HOST, peer.port, 1)
        elapsed = time.monotonic() - t0
        accepted = peer.accepted
    assert accepted == 1
    assert ep.scan_error and ep.tls_version is None
    assert elapsed < 2.5, elapsed


@pytest.mark.parametrize(
    "exc",
    [TimeoutError("timed out"), socket.timeout("timed out"),
     ssl.SSLError("The handshake operation timed out")],
    ids=["TimeoutError", "socket.timeout", "SSLError-timeout-text"],
)
def test_deadline_timeouts_are_never_retried(exc):
    calls = []

    def attempt(host, port, ctx, deadline):
        calls.append(1)
        raise exc

    with patch.object(bs, "_redis_tls_attempt", attempt):
        ep = bs._probe_redis_tls(HOST, 9, 5)
    assert len(calls) == 1
    assert ep.scan_error


def test_deadline_both_attempts_failing_keeps_the_first_error_text():
    texts = iter([ssl.SSLError("first attempt text"), ssl.SSLError("second attempt text")])
    calls = []

    def attempt(host, port, ctx, deadline):
        calls.append(1)
        raise next(texts)

    with patch.object(bs, "_redis_tls_attempt", attempt):
        ep = bs._probe_redis_tls(HOST, 9, 5)
    assert len(calls) == 2
    assert "first attempt text" in ep.scan_error and "second" not in ep.scan_error


def test_deadline_a_non_ssl_error_is_not_retried():
    calls = []

    def attempt(host, port, ctx, deadline):
        calls.append(1)
        raise ConnectionResetError("reset")

    with patch.object(bs, "_redis_tls_attempt", attempt):
        ep = bs._probe_redis_tls(HOST, 9, 5)
    assert len(calls) == 1 and "reset" in ep.scan_error


def test_deadline_the_retry_shares_one_timeout_not_two():
    """First connection: dropped at once (an SSL error). Second: never answers."""
    def handler(conn, idx, stop):
        if idx == 0:
            return
        end = time.monotonic() + 6
        while not stop.is_set() and time.monotonic() < end:
            time.sleep(0.1)

    with _RawServer(handler) as srv:
        t0 = time.monotonic()
        ep = bs._probe_redis_tls(HOST, srv.port, 1.5)
        elapsed = time.monotonic() - t0
        accepted = srv.accepted
    assert accepted <= 2
    assert ep.scan_error
    assert elapsed < 1.5 + 1.0, elapsed


def test_deadline_a_peer_that_drips_one_byte_at_a_time_ends_in_the_timeout(tmp_path):
    with _RawServer(_drip_handler(tmp_path)) as srv:
        t0 = time.monotonic()
        ep = bs._probe_redis_tls(HOST, srv.port, 1.5)
        elapsed = time.monotonic() - t0
        t1 = time.monotonic()
        kafka = bs._tls_greeting(HOST, srv.port, 1.5, bs._kafka_judge)
        elapsed_kafka = time.monotonic() - t1
    assert ep.tls_version and ep._family_confirmed is False
    assert kafka is False
    assert elapsed < 1.5 + 1.0 and elapsed_kafka < 1.5 + 1.0, (elapsed, elapsed_kafka)


def test_deadline_a_peer_that_accepts_and_never_speaks_tls_ends_in_the_timeout():
    def handler(conn, idx, stop):
        end = time.monotonic() + 6
        while not stop.is_set() and time.monotonic() < end:
            time.sleep(0.1)

    with _RawServer(handler) as srv:
        t0 = time.monotonic()
        got = bs._tls_greeting(HOST, srv.port, 1, bs._amqp_judge)
        elapsed = time.monotonic() - t0
    assert got is False and elapsed < 2.5


def test_greeting_functions_take_no_credential_parameter():
    import inspect
    for fn in (bs._tls_greeting, bs._kafka_judge, bs._amqp_judge, bs._redis_judge):
        names = " ".join(inspect.signature(fn).parameters).lower()
        for word in ("security", "credential", "user", "password", "pass", "token"):
            assert word not in names, (fn.__name__, names)


# --------------------------------------------------------------------------
# enrichment waits for the match (D-24)
# --------------------------------------------------------------------------
def _kafka_row(port, peer_probe_mode):
    stub = _stub_sslyze()
    with patch.object(bs, "_scan_one_sslyze_kafka", stub), \
         patch.object(bs, "_enrich_kafka_admin", return_value={"ssl.client.auth": "none"}) as enrich:
        ep = bs.scan_one_kafka(HOST, port, 2, probe_mode=peer_probe_mode)
    return ep, enrich


@pytest.mark.parametrize("probe_mode", ["tls", None], ids=["override-port", "default-route"])
def test_enrichment_kafka_admin_runs_only_after_a_kafka_greeting(probe_mode):
    with TlsPeer("kafka", **TLS13) as peer:
        ep, enrich = _kafka_row(peer.port, probe_mode)
    assert ep._family_confirmed is True
    assert enrich.call_count == 1 and ep._kafka_admin_enrichment == {"ssl.client.auth": "none"}
    for other in ("redis", "amqp", "silent"):
        with TlsPeer(other, **TLS13) as peer:
            ep, enrich = _kafka_row(peer.port, probe_mode)
        assert ep is not None and ep._family_confirmed is False
        assert enrich.call_count == 0, other
        assert not hasattr(ep, "_kafka_admin_enrichment")


@pytest.mark.parametrize("probe_mode", ["tls", None], ids=["override-port", "default-route"])
def test_enrichment_redis_config_runs_only_after_a_redis_greeting(probe_mode):
    with TlsPeer("redis", **TLS13) as peer, \
         patch.object(bs, "_enrich_redis_config", return_value={"tls-protocols": "TLSv1.3"}) as enrich:
        ep = bs.scan_one_redis(HOST, peer.port, 2, probe_mode=probe_mode)
    assert ep._family_confirmed is True and enrich.call_count == 1
    assert ep._redis_config_enrichment == {"tls-protocols": "TLSv1.3"}
    for other in ("kafka", "amqp", "silent"):
        with TlsPeer(other, **TLS13) as peer, \
             patch.object(bs, "_enrich_redis_config", return_value={"x": "y"}) as enrich:
            ep = bs.scan_one_redis(HOST, peer.port, 2, probe_mode=probe_mode)
        assert ep is not None and ep._family_confirmed is False
        assert enrich.call_count == 0, other
        assert not hasattr(ep, "_redis_config_enrichment")


def test_enrichment_unconfirmed_stub_rows_get_none():
    """A row from a stubbed probe carries no answer, so no enrichment (D-24)."""
    row = CryptoEndpoint(host=HOST, port=26380, protocol="REDIS-TLS", tls_version="TLSv1.3")
    row.service_detail = "REDIS-TLS:26380"
    with patch.object(bs, "_probe_redis_tls", return_value=row), \
         patch.object(bs, "_enrich_redis_config", return_value={"a": "b"}) as enrich:
        out = bs.scan_one_redis(HOST, 26380, 2, probe_mode="tls")
    assert out is row and enrich.call_count == 0


def test_greeting_cloud_labels_are_not_asked():
    stub = _stub_sslyze()
    with TlsPeer("amqp", **TLS13) as peer, \
         patch.object(bs, "_scan_one_sslyze_broker", stub), \
         patch.object(bs, "_tls_greeting") as greet:
        az = bs.scan_one_rabbitmq(HOST, peer.port, 2, protocol_label="AMQPS/Azure-ServiceBus")
        sqs = bs.scan_one_rabbitmq(HOST, peer.port, 2, protocol_label="HTTPS/AWS-SQS")
    assert greet.call_count == 0
    assert getattr(az, "_family_confirmed", None) is None
    assert getattr(sqs, "_family_confirmed", None) is None


# --------------------------------------------------------------------------
# explicit default port (the owner asks TLS there once, plaintext once)
# --------------------------------------------------------------------------
def _tasks(driver, port):
    seen = []

    def fake(*a, **kw):
        seen.append((a[0], a[1], kw.get("probe_mode")))
        return None

    if driver == "kafka":
        with patch.object(bs, "scan_one_kafka", fake):
            bs.scan_kafka_targets(["h"], 2, "standard", port_overrides={"h": [port]})
    elif driver == "amqp":
        with patch.object(bs, "scan_one_rabbitmq", fake):
            bs.scan_rabbitmq_targets(["h"], None, None, 2, port_overrides={"h": [port]})
    else:
        with patch.object(bs, "scan_one_redis", fake):
            bs.scan_redis_targets(["h"], 2, port_overrides={"h": [port]})
    return [m for _h, p, m in seen if p == port]


@pytest.mark.parametrize("driver,port", [("kafka", 9092), ("amqp", 5672), ("redis", 6379)])
def test_explicit_default_port_is_probed_once_in_plaintext_and_once_in_tls(driver, port):
    modes = _tasks(driver, port)
    assert sorted(m or "" for m in modes) == ["", "tls"], modes
    assert modes.count(None) == 1


@pytest.mark.parametrize("driver,port", [("kafka", 9093), ("amqp", 5671), ("redis", 6380)])
def test_explicit_default_port_for_a_tls_default_is_not_probed_twice(driver, port):
    assert _tasks(driver, port) == [None]


def test_explicit_default_port_contacts_nothing_the_operator_did_not_list():
    contacted = set()

    def fake(*a, **kw):
        contacted.add(a[1])
        return None

    with patch.object(bs, "scan_one_kafka", fake), patch.object(bs, "scan_one_rabbitmq", fake), \
         patch.object(bs, "scan_one_redis", fake):
        bs.scan_kafka_targets(["h"], 2, "standard", port_overrides={"h": [6379]})
        bs.scan_rabbitmq_targets(["h"], None, None, 2, port_overrides={"h": [6379]})
        bs.scan_redis_targets(["h"], 2, port_overrides={"h": [6379]})
    assert contacted <= {9092, 9093, 9094, 5671, 5672, 6379, 6380}


def test_explicit_default_port_redis_tls_probe_reaches_a_real_tls_redis():
    with TlsPeer("redis", **TLS13) as peer:
        ep = bs.scan_one_redis(HOST, peer.port, 2, probe_mode="tls")
    assert ep.protocol == "REDIS-TLS" and ep._family_confirmed is True


# --------------------------------------------------------------------------
# labels (real drivers, real dedupe)
# --------------------------------------------------------------------------
@pytest.mark.parametrize("version", [TLS12, TLS13], ids=["tls12", "tls13"])
@pytest.mark.parametrize("family", ["redis", "amqp", "kafka"])
def test_label_real_drivers_real_dedupe_name_the_family_that_answered(family, version):
    with TlsPeer(family, **version) as peer:
        written, kept = _run_drivers(peer.port)
    assert len(written) == 3, [f for f, _ in written]
    assert len(kept) == 1
    assert kept[0].protocol == LABEL[family]
    assert kept[0].service_detail == f"{LABEL[family]}:{peer.port}"
    assert not broker_type_unconfirmed(kept[0].service_detail)


def test_label_weak_suite_redis_is_redis_tls_with_its_real_suite():
    """The case the reproduction showed with no Redis row at all."""
    weak = _stub_sslyze("TLSv1.2", "TLS_RSA_WITH_AES_256_CBC_SHA", weak=True)
    with TlsPeer("redis", ciphers=WEAK, **TLS12) as peer:
        written, kept = _run_drivers(peer.port, sslyze=weak, timeout=3)
    assert "redis" in {f for f, _ in written}
    assert len(kept) == 1 and kept[0].protocol == "REDIS-TLS"
    assert kept[0].tls_version == "TLSv1.2"
    assert bs.is_redis_ping_reply(b"+PONG")  # sanity: judge module in use
    from quirk.engine.findings_evaluator import is_weak_broker_cipher
    assert is_weak_broker_cipher(kept[0].cipher_suite)


@pytest.mark.parametrize("peer_kwargs", [
    {"family": "silent"},
    {"family": "redis", "require_client_cert": True},
], ids=["silent", "client-cert-required"])
def test_label_nobody_answers_keeps_todays_label_marks_it_and_keeps_one_row(peer_kwargs):
    fam = peer_kwargs.pop("family")
    with TlsPeer(fam, **TLS13, **peer_kwargs) as peer:
        written, kept = _run_drivers(peer.port, timeout=1)
    assert len(kept) == 1
    row = kept[0]
    assert row.protocol == "KAFKA-TLS"
    assert row.service_detail == f"KAFKA-TLS:{peer.port}:UNCONFIRMED"
    assert broker_type_unconfirmed(row.service_detail)


# --------------------------------------------------------------------------
# labels (synthetic rows through the real dedupe)
# --------------------------------------------------------------------------
def _dedupe(*rows):
    k = [e for e in rows if e.protocol == "KAFKA-TLS"]
    r = [e for e in rows if e.protocol == "AMQPS"]
    rd = [e for e in rows if e.protocol == "REDIS-TLS"]
    k2, r2, rd2 = run_scan._dedupe_broker_api_error_rows(k, r, rd)
    return k2 + r2 + rd2


@pytest.mark.parametrize("port,owner", [(6379, "REDIS-TLS"), (5672, "AMQPS"), (9092, "KAFKA-TLS")])
def test_label_unanswered_explicit_default_port_gets_the_default_owners_label(port, owner):
    rows = [_tls_row("KAFKA-TLS", port, confirmed=False),
            _tls_row("AMQPS", port, confirmed=False),
            _tls_row("REDIS-TLS", port, confirmed=False)]
    out = _dedupe(*rows)
    assert [e.protocol for e in out] == [owner]
    assert out[0].service_detail == f"{owner}:{port}"


@pytest.mark.parametrize("port", [6379, 5672, 9092])
def test_label_explicit_default_port_answered_by_another_family_is_that_family(port):
    rows = [_tls_row("KAFKA-TLS", port, confirmed=False),
            _tls_row("AMQPS", port, confirmed=False),
            _tls_row("REDIS-TLS", port, confirmed=False)]
    owner_fam = {6379: "REDIS-TLS", 5672: "AMQPS", 9092: "KAFKA-TLS"}[port]
    answerer = next(e for e in rows if e.protocol != owner_fam)
    answerer._family_confirmed = True
    out = _dedupe(*rows)
    assert [e.protocol for e in out] == [answerer.protocol]
    assert not broker_type_unconfirmed(out[0].service_detail)


def test_label_owner_row_missing_relabels_a_present_row_to_the_owner():
    row = _tls_row("KAFKA-TLS", 6380, confirmed=False)
    out = _dedupe(row)
    assert [e.protocol for e in out] == ["REDIS-TLS"]
    assert out[0].service_detail == "REDIS-TLS:6380"
    assert _dedupe(out[0])[0].service_detail == "REDIS-TLS:6380"  # idempotent


def test_label_single_row_that_failed_its_greeting_on_a_listed_port_is_marked():
    row = _tls_row("KAFKA-TLS", 25671, confirmed=False)
    out = _dedupe(row)
    assert out == [row]
    assert row.service_detail == "KAFKA-TLS:25671:UNCONFIRMED" and row.protocol == "KAFKA-TLS"
    again = _dedupe(row)
    assert again[0].service_detail == "KAFKA-TLS:25671:UNCONFIRMED"  # idempotent, no double marker


def test_label_default_port_with_no_answer_keeps_its_label_unmarked():
    row = _tls_row("KAFKA-TLS", 9093, confirmed=False)
    out = _dedupe(row)
    assert out[0].service_detail == "KAFKA-TLS:9093"


def test_label_rows_without_the_attribute_read_exactly_as_before():
    a = _tls_row("KAFKA-TLS", 25671, confirmed=None)
    b = _tls_row("AMQPS", 25671, confirmed=None)
    c = _tls_row("REDIS-TLS", 25671, confirmed=None)
    out = _dedupe(a, b, c)
    assert out == [a]
    assert a.service_detail == "KAFKA-TLS:25671" and a.protocol == "KAFKA-TLS"
    lone = _tls_row("REDIS-TLS", 6380, confirmed=None)
    assert _dedupe(lone) == [lone] and lone.service_detail == "REDIS-TLS:6380"


def test_label_two_families_answering_gives_a_fixed_order_one_row():
    for _ in range(3):
        k = _tls_row("KAFKA-TLS", 25000, confirmed=True)
        r = _tls_row("AMQPS", 25000, confirmed=True)
        rd = _tls_row("REDIS-TLS", 25000, confirmed=True)
        assert _dedupe(rd, r, k) == [k]
    k = _tls_row("KAFKA-TLS", 6380, confirmed=True)
    rd = _tls_row("REDIS-TLS", 6380, confirmed=True)
    assert _dedupe(k, rd) == [rd]  # the port's default owner wins between two answers


def test_label_kept_row_still_carries_the_weakest_evidence_and_one_whole_certificate():
    strong = _tls_row("REDIS-TLS", 25001, confirmed=True, cipher="TLS_AES_256_GCM_SHA384")
    strong.cert_pubkey_alg, strong.cert_pubkey_size, strong.cert_subject = "RSA", 4096, "CN=a"
    weak = _tls_row("KAFKA-TLS", 25001, confirmed=False,
                    cipher="TLS_RSA_WITH_AES_256_CBC_SHA", version="TLSv1.2")
    weak.cert_pubkey_alg, weak.cert_pubkey_size, weak.cert_subject = "RSA", 1024, "CN=b"
    out = _dedupe(weak, strong)
    assert out == [strong] and strong.protocol == "REDIS-TLS"
    assert strong.cipher_suite == "TLS_RSA_WITH_AES_256_CBC_SHA"
    assert strong.tls_version == "TLSv1.2"
    assert (strong.cert_pubkey_size, strong.cert_subject) == (1024, "CN=b")


def test_label_api_error_rows_are_still_kept_beside_a_successful_row():
    ok = _tls_row("REDIS-TLS", 25002, confirmed=True)
    err = bs._sslyze_api_error_row(HOST, 25002, "KAFKA-TLS", "TypeError", None)
    k, r, rd = run_scan._dedupe_broker_api_error_rows([err], [], [ok])
    assert (len(k), len(rd)) == (1, 1)


# --------------------------------------------------------------------------
# finding text, both surfaces
# --------------------------------------------------------------------------
def _weak_row(port, *, marked):
    ep = CryptoEndpoint(
        host=HOST, port=port, protocol="KAFKA-TLS", tls_version="TLSv1.2",
        cipher_suite="TLS_RSA_WITH_AES_256_CBC_SHA",
        service_detail=broker_tls_detail("KAFKA-TLS", port, unconfirmed=marked),
    )
    return ep


def _surfaces(ep):
    from quirk.dashboard.api.finding_derivation import derive_dashboard_finding_items
    from quirk.dashboard.api.routes.scan import _derive_motion_findings
    report = [f for f in derive_report_findings([ep]) if f["title"].startswith("Weak cipher")]
    dash = [f for f in derive_dashboard_finding_items([ep]) if f.title.startswith("Weak cipher")]
    motion = _derive_motion_findings([ep])
    return report, dash, motion


def test_label_finding_text_says_unconfirmed_only_for_marked_rows_on_both_surfaces():
    plain_r, plain_d, plain_m = _surfaces(_weak_row(25003, marked=False))
    mark_r, mark_d, mark_m = _surfaces(_weak_row(25003, marked=True))
    assert len(plain_r) == len(mark_r) == 1 and len(plain_d) == len(mark_d) == 1
    assert UNCONFIRMED_SENTENCE not in plain_r[0]["description"]
    assert UNCONFIRMED_SENTENCE in mark_r[0]["description"]
    assert plain_r[0]["description"] in mark_r[0]["description"]
    assert UNCONFIRMED_SENTENCE not in plain_d[0].description
    assert UNCONFIRMED_SENTENCE in mark_d[0].description
    assert UNCONFIRMED_SENTENCE not in plain_m[0].description
    assert UNCONFIRMED_SENTENCE in mark_m[0].description
    for key in ("title", "severity", "host", "port", "protocol", "recommendation"):
        assert plain_r[0][key] == mark_r[0][key], key
    assert plain_d[0].title == mark_d[0].title and plain_d[0].severity == mark_d[0].severity
    assert plain_m[0].title == mark_m[0].title and plain_m[0].severity == mark_m[0].severity


def test_label_marker_reader_ignores_junk():
    for junk in (None, 5, b"KAFKA-TLS:1:UNCONFIRMED", "KAFKA-TLS:x:UNCONFIRMED",
                 "REDIS-PLAIN:1:UNCONFIRMED", "KAFKA-TLS:1:UNCONFIRMED:more", "KAFKA-TLS:1",
                 "KAFKA-TLS:1:unconfirmed"):
        assert broker_type_unconfirmed(junk) is False
    assert broker_type_unconfirmed("AMQPS:5671:UNCONFIRMED") is True


# --------------------------------------------------------------------------
# one case with the real sslyze (D-08: judged by the script that reproduced it)
# --------------------------------------------------------------------------
@pytest.mark.slow
def test_label_weak_suite_redis_with_real_sslyze_and_all_three_real_drivers():
    with TlsPeer("redis", ciphers=WEAK, **TLS12) as peer:
        ov = {HOST: [peer.port]}
        k = bs.scan_kafka_targets([HOST], 5, "standard", port_overrides=ov)
        r = bs.scan_rabbitmq_targets([HOST], None, None, 5, port_overrides=ov)
        rd = bs.scan_redis_targets([HOST], 5, port_overrides=ov)
    k2, r2, rd2 = run_scan._dedupe_broker_api_error_rows(k, r, rd)
    kept = [e for rows in (k2, r2, rd2) for e in rows if e.port == peer.port]
    assert len(kept) == 1 and kept[0].protocol == "REDIS-TLS", [e.protocol for e in kept]
    assert kept[0].tls_version == "TLSv1.2"


# --------------------------------------------------------------------------
# the permissive retry stores a name the weak-cipher rule can read
# --------------------------------------------------------------------------
def test_every_rsa_key_exchange_suite_openssl_offers_is_stored_as_a_weak_name():
    """OpenSSL says AES256-GCM-SHA384 for TLS_RSA_WITH_AES_256_GCM_SHA384; only the
    second is recognised as a suite without forward secrecy."""
    from quirk.engine.findings_evaluator import is_weak_broker_cipher
    from quirk.intelligence.evidence import is_counted_weak_broker_cipher

    suites = bs._permissive_client_context().get_ciphers()
    rsa = [c["name"] for c in suites if c.get("kea") == "kx-rsa"]
    assert len(rsa) >= 6
    for name in rsa:
        stored = bs._stored_suite_name(name)
        assert stored.startswith("TLS_RSA_WITH_"), (name, stored)
        assert is_weak_broker_cipher(stored) and is_counted_weak_broker_cipher(stored)
    for c in suites:
        if c.get("kea") != "kx-rsa":
            assert bs._stored_suite_name(c["name"]) == c["name"]
    assert not [c["name"] for c in suites if c.get("auth") in ("auth-null", "auth-psk", "auth-srp")]


def test_a_redis_that_offers_only_rsa_gcm_gets_the_weak_cipher_finding(tmp_path):
    from quirk.engine.findings_evaluator import derive_report_findings

    with TlsPeer("redis", max_version=ssl.TLSVersion.TLSv1_2,
                 ciphers="AES256-GCM-SHA384") as peer:
        ep = bs._probe_redis_tls("127.0.0.1", peer.port, timeout=5)
    assert ep.cipher_suite == "TLS_RSA_WITH_AES_256_GCM_SHA384"
    ep.service_detail = f"REDIS-TLS:{peer.port}"
    assert "Weak cipher suite on broker TLS endpoint" in {
        f["title"] for f in derive_report_findings([ep])}
