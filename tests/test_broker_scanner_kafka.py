"""Tests for broker_scanner.py Kafka functions (KAFKA-01..04 + STRUCT-01).

Phase 33 Plan 03: covers scan_kafka_targets, scan_one_kafka, _detect_kafka_plaintext,
_enrich_kafka_admin, _scan_one_sslyze_kafka.

All network calls are mocked — no live network required.
"""
import pytest
from datetime import datetime, timezone
from unittest.mock import patch, MagicMock

pytest.importorskip("quirk.scanner.broker_scanner", reason="Phase 33 Plan 03")

from quirk.scanner.broker_scanner import (
    scan_kafka_targets,
    scan_one_kafka,
    _detect_kafka_plaintext,
    _enrich_kafka_admin,
    _scan_one_sslyze_kafka,
)

# ---------------------------------------------------------------------------
# sslyze enums — imported softly so test collection works when sslyze absent
# ---------------------------------------------------------------------------
try:
    from sslyze import ServerScanStatusEnum, ScanCommandAttemptStatusEnum
    _SSLYZE_ENUMS_AVAILABLE = True
except ImportError:
    _SSLYZE_ENUMS_AVAILABLE = False

    class ServerScanStatusEnum:  # noqa: N801
        COMPLETED = "COMPLETED"
        ERROR_NO_CONNECTIVITY = "ERROR_NO_CONNECTIVITY"

    class ScanCommandAttemptStatusEnum:  # noqa: N801
        COMPLETED = "COMPLETED"
        ERROR = "ERROR"


# ---------------------------------------------------------------------------
# Mock helper constructors
# ---------------------------------------------------------------------------

def _make_mock_sslyze_result(
    tls_version: str = "TLSv1.2",
    cipher: str = "AES256-SHA",
    completed: bool = True,
) -> MagicMock:
    """Build a mock sslyze ServerScanResult for broker scanner tests.

    Mirrors _make_mock_sslyze_result from test_email_scanner.py.
    """
    result = MagicMock()
    if completed:
        result.scan_status = ServerScanStatusEnum.COMPLETED
    else:
        result.scan_status = ServerScanStatusEnum.ERROR_NO_CONNECTIVITY

    # Cipher suite mock — TLS 1.2 path
    suite = MagicMock()
    suite.cipher_suite.name = cipher

    attempt = MagicMock()
    attempt.status = ScanCommandAttemptStatusEnum.COMPLETED
    attempt.result.accepted_cipher_suites = [suite]
    result.scan_result.tls_1_2_cipher_suites = attempt

    # TLS 1.3 cipher suites (empty for defaults)
    attempt_13 = MagicMock()
    attempt_13.status = ScanCommandAttemptStatusEnum.COMPLETED
    attempt_13.result.accepted_cipher_suites = []
    result.scan_result.tls_1_3_cipher_suites = attempt_13

    # Certificate info mock
    cert = MagicMock()
    cert.subject.rfc4514_string.return_value = "CN=kafka.example.com"
    cert.issuer.rfc4514_string.return_value = "CN=TestCA"
    cert.public_key.return_value.key_size = 2048
    cert.signature_hash_algorithm.name = "sha256"

    san_ext = MagicMock()
    san_ext.value.get_values_for_type.return_value = ["kafka.example.com"]
    cert.extensions.get_extension_for_class.return_value = san_ext

    deployment = MagicMock()
    deployment.received_certificate_chain = [cert]

    cert_attempt = MagicMock()
    cert_attempt.status = ScanCommandAttemptStatusEnum.COMPLETED
    cert_attempt.result.certificate_deployments = [deployment]
    result.scan_result.certificate_info = cert_attempt

    return result


def _make_mock_sslyze_scanner(result: MagicMock) -> MagicMock:
    """Return a MagicMock SslyzeScanner whose get_results() yields [result]."""
    scanner = MagicMock()
    scanner.queue_scans.return_value = None
    scanner.get_results.return_value = iter([result])
    return scanner


# ---------------------------------------------------------------------------
# KAFKA-01: sslyze probe returns KAFKA-TLS endpoint
# ---------------------------------------------------------------------------

def test_sslyze_probe_returns_kafka_tls_endpoint():
    """KAFKA-01: _scan_one_sslyze_kafka with mocked SslyzeScanner returns ep.protocol == 'KAFKA-TLS'."""
    mock_result = _make_mock_sslyze_result(tls_version="TLSv1.2", cipher="AES256-SHA")
    mock_scanner_cls = MagicMock()
    mock_scanner = _make_mock_sslyze_scanner(mock_result)
    mock_scanner_cls.return_value = mock_scanner

    with patch("quirk.scanner.broker_scanner.SSLYZE_AVAILABLE", True), \
         patch("quirk.scanner.broker_scanner.SslyzeScanner", mock_scanner_cls), \
         patch("quirk.scanner.broker_scanner.ServerNetworkConfiguration", MagicMock()), \
         patch("quirk.scanner.broker_scanner.ServerNetworkLocation", MagicMock()), \
         patch("quirk.scanner.broker_scanner.ServerScanRequest", MagicMock()), \
         patch("quirk.scanner.broker_scanner.ScanCommand", MagicMock()):
        ep = _scan_one_sslyze_kafka("kafka.example.com", 9093, timeout=5)

    assert ep is not None, "_scan_one_sslyze_kafka must return a CryptoEndpoint on success"
    assert ep.protocol == "KAFKA-TLS", f"Expected protocol='KAFKA-TLS', got {ep.protocol!r}"
    assert ep.host == "kafka.example.com"
    assert ep.port == 9093


# ---------------------------------------------------------------------------
# KAFKA-02: plaintext detection
# ---------------------------------------------------------------------------

def _mock_conn(reply: bytes):
    """A create_connection context manager whose socket replies ``reply`` in one recv."""
    mock_sock = MagicMock()
    mock_sock.recv.side_effect = [reply, b""]
    mock_ctx = MagicMock()
    mock_ctx.__enter__ = MagicMock(return_value=mock_sock)
    mock_ctx.__exit__ = MagicMock(return_value=False)
    return mock_ctx, mock_sock


def test_detect_kafka_plaintext_true_on_connect():
    """KAFKA-02 / SCORE-26 (257 D-36): True when the connected port echoes the
    ApiVersions correlation id in a plausibly-sized Kafka response frame.

    Name kept for docs/UAT-SERIES.md UAT-33-03; a bare connect alone is no
    longer enough (see test_detect_kafka_plaintext_false_on_non_kafka_reply).
    """
    import struct
    from quirk.scanner.broker_scanner import _KAFKA_PROBE_CORRELATION_ID

    ctx, sock = _mock_conn(struct.pack(">ii", 6, _KAFKA_PROBE_CORRELATION_ID))
    with patch("socket.create_connection", return_value=ctx):
        result = _detect_kafka_plaintext("127.0.0.1", 9092)

    assert result is True
    sent = sock.sendall.call_args[0][0]
    size, api_key, api_version = struct.unpack(">ihh", sent[:8])
    assert size == len(sent) - 4
    assert (api_key, api_version) == (18, 0)


def test_detect_kafka_plaintext_false_on_non_kafka_reply():
    """SCORE-26 (257 D-36): a connect that answers with non-Kafka bytes is False."""
    ctx, _sock = _mock_conn(b"-ERR unknown command\r\n")
    with patch("socket.create_connection", return_value=ctx):
        result = _detect_kafka_plaintext("127.0.0.1", 9092)

    assert result is False


def test_detect_kafka_plaintext_false_on_refused():
    """KAFKA-02: _detect_kafka_plaintext returns False on ConnectionRefusedError."""
    with patch("socket.create_connection", side_effect=ConnectionRefusedError()):
        result = _detect_kafka_plaintext("127.0.0.1", 9092)

    assert result is False


# ---------------------------------------------------------------------------
# KAFKA-02: scan_one_kafka on port 9092
# ---------------------------------------------------------------------------

def test_scan_one_kafka_9092_returns_plain_endpoint():
    """KAFKA-02: scan_one_kafka on port 9092 returns ep.protocol == 'KAFKA-PLAIN' when listener detected."""
    with patch("quirk.scanner.broker_scanner._detect_kafka_plaintext", return_value=True):
        ep = scan_one_kafka("kafka.example.com", 9092, timeout=5)

    assert ep is not None, "scan_one_kafka must return endpoint when plaintext detected"
    assert ep.protocol == "KAFKA-PLAIN", f"Expected 'KAFKA-PLAIN', got {ep.protocol!r}"
    assert ep.service_detail == "KAFKA-PLAIN:9092", (
        f"Expected service_detail='KAFKA-PLAIN:9092', got {ep.service_detail!r}"
    )


def test_scan_one_kafka_9092_returns_none_when_no_listener():
    """KAFKA-02: scan_one_kafka on port 9092 returns None when no plaintext listener."""
    with patch("quirk.scanner.broker_scanner._detect_kafka_plaintext", return_value=False):
        ep = scan_one_kafka("kafka.example.com", 9092, timeout=5)

    assert ep is None, "scan_one_kafka must return None when plaintext detection fails"


# ---------------------------------------------------------------------------
# KAFKA-03: scan_kafka_targets profile gating
# ---------------------------------------------------------------------------

def test_scan_kafka_targets_standard_profile_includes_9094():
    """KAFKA-03: scan_kafka_targets(profile='standard') schedules probes on ports 9092, 9093, 9094."""
    probed_ports = []

    def fake_scan_one_kafka(host, port, timeout, logger=None, session_start=None, *, probe_mode=None):
        probed_ports.append(port)
        return None

    with patch("quirk.scanner.broker_scanner.scan_one_kafka", side_effect=fake_scan_one_kafka):
        scan_kafka_targets(["kafka.example.com"], timeout=5, profile="standard")

    assert 9094 in probed_ports, f"Port 9094 not probed in standard profile; probed: {probed_ports}"
    assert {9092, 9093, 9094}.issubset(set(probed_ports)), (
        f"Expected 9092, 9093, 9094 all probed; got {set(probed_ports)}"
    )


def test_scan_kafka_targets_quick_profile_excludes_9094():
    """KAFKA-03: scan_kafka_targets(profile='quick') does NOT probe port 9094."""
    probed_ports = []

    def fake_scan_one_kafka(host, port, timeout, logger=None, session_start=None, *, probe_mode=None):
        probed_ports.append(port)
        return None

    with patch("quirk.scanner.broker_scanner.scan_one_kafka", side_effect=fake_scan_one_kafka):
        scan_kafka_targets(["kafka.example.com"], timeout=5, profile="quick")

    assert 9094 not in probed_ports, f"Port 9094 should NOT be probed in quick profile; probed: {probed_ports}"
    assert set(probed_ports) == {9092, 9093}, (
        f"Expected only 9092 and 9093 for quick profile; got {set(probed_ports)}"
    )


# ---------------------------------------------------------------------------
# KAFKA-04: enrichment absent (library not available)
# ---------------------------------------------------------------------------

def test_enrich_kafka_admin_returns_empty_when_unavailable():
    """KAFKA-04 absent: _enrich_kafka_admin returns {} when KAFKA_AVAILABLE is False."""
    with patch("quirk.scanner.broker_scanner.KAFKA_AVAILABLE", False):
        result = _enrich_kafka_admin("kafka.example.com", 9093)

    assert result == {}, f"Expected empty dict, got {result!r}"


# ---------------------------------------------------------------------------
# KAFKA-04: enrichment present (library available + mocked)
# ---------------------------------------------------------------------------

def test_enrich_kafka_admin_returns_dict_when_available():
    """KAFKA-04 present: _enrich_kafka_admin returns enrichment dict from describe_configs."""
    # Build mock entry with ssl.enabled.protocols
    mock_entry = MagicMock()
    mock_entry.name = "ssl.enabled.protocols"
    mock_entry.value = "TLSv1.2,TLSv1.3"

    mock_resource = MagicMock()
    describe_result = {mock_resource: [mock_entry]}

    mock_admin = MagicMock()
    mock_admin.describe_configs.return_value = describe_result
    mock_admin_cls = MagicMock(return_value=mock_admin)

    mock_config_resource = MagicMock()
    mock_config_resource_type = MagicMock()
    mock_config_resource_type.BROKER = "BROKER"

    with patch("quirk.scanner.broker_scanner.KAFKA_AVAILABLE", True), \
         patch("quirk.scanner.broker_scanner.KafkaAdminClient", mock_admin_cls), \
         patch("quirk.scanner.broker_scanner.ConfigResource", mock_config_resource), \
         patch("quirk.scanner.broker_scanner.ConfigResourceType", mock_config_resource_type):
        result = _enrich_kafka_admin("kafka.example.com", 9093)

    assert "ssl.enabled.protocols" in result, (
        f"Expected ssl.enabled.protocols in enrichment; got {result!r}"
    )
    assert result["ssl.enabled.protocols"] == "TLSv1.2,TLSv1.3"


# ---------------------------------------------------------------------------
# D-08: enrichment swallows exceptions
# ---------------------------------------------------------------------------

def test_enrich_kafka_admin_swallows_exceptions():
    """D-08: KafkaAdminClient.describe_configs raises RuntimeError => _enrich_kafka_admin returns {}."""
    mock_admin = MagicMock()
    mock_admin.describe_configs.side_effect = RuntimeError("connection refused")
    mock_admin_cls = MagicMock(return_value=mock_admin)

    with patch("quirk.scanner.broker_scanner.KAFKA_AVAILABLE", True), \
         patch("quirk.scanner.broker_scanner.KafkaAdminClient", mock_admin_cls), \
         patch("quirk.scanner.broker_scanner.ConfigResource", MagicMock()), \
         patch("quirk.scanner.broker_scanner.ConfigResourceType", MagicMock()):
        result = _enrich_kafka_admin("kafka.example.com", 9093)

    assert result == {}, f"Expected empty dict on exception, got {result!r}"


# ---------------------------------------------------------------------------
# STRUCT-01: session_start propagation
# ---------------------------------------------------------------------------

def test_session_start_propagation():
    """STRUCT-01: scan_one_kafka(host, 9092, session_start=fixed_time) sets ep.scanned_at == fixed_time (naive)."""
    fixed_time = datetime(2026, 1, 1, 12, 0, 0)

    with patch("quirk.scanner.broker_scanner._detect_kafka_plaintext", return_value=True):
        ep = scan_one_kafka("kafka.example.com", 9092, timeout=5, session_start=fixed_time)

    assert ep is not None
    assert ep.scanned_at == fixed_time.replace(tzinfo=None), (
        f"Expected scanned_at={fixed_time.replace(tzinfo=None)!r}, got {ep.scanned_at!r}"
    )


# ---------------------------------------------------------------------------
# Phase 190 / TRIAGE-06: probe_mode decouples plaintext-vs-TLS from port number
# ---------------------------------------------------------------------------

def test_scan_one_kafka_probe_mode_plaintext_on_nondefault_port():
    """probe_mode='plaintext' on port 29092 (non-default) takes the plaintext path
    and returns KAFKA-PLAIN with the actual port interpolated."""
    with patch("quirk.scanner.broker_scanner._detect_kafka_plaintext", return_value=True) as mock_detect:
        ep = scan_one_kafka("kafka.example.com", 29092, timeout=5, probe_mode="plaintext")

    mock_detect.assert_called_once_with("kafka.example.com", 29092)
    assert ep is not None
    assert ep.protocol == "KAFKA-PLAIN"
    assert ep.port == 29092
    assert ep.service_detail == "KAFKA-PLAIN:29092"


def test_scan_one_kafka_probe_mode_tls_on_nondefault_port():
    """probe_mode='tls' on port 29093 (non-default) takes the sslyze path and
    yields KAFKA-TLS, never consulting the port number for routing."""
    with patch(
        "quirk.scanner.broker_scanner._scan_one_sslyze_kafka",
        return_value=None,
    ) as mock_sslyze, \
         patch("quirk.scanner.broker_scanner._detect_kafka_plaintext") as mock_detect:
        ep = scan_one_kafka("kafka.example.com", 29093, timeout=5, probe_mode="tls")

    mock_sslyze.assert_called_once()
    mock_detect.assert_not_called()
    assert ep is None  # sslyze mocked to return None; routing is what's under test


def test_scan_one_kafka_probe_mode_none_matches_legacy_dispatch():
    """probe_mode omitted (None) reproduces the legacy port==9092/9093 dispatch
    byte-for-byte — regression guard for every existing caller/test."""
    with patch("quirk.scanner.broker_scanner._detect_kafka_plaintext", return_value=True):
        ep_9092 = scan_one_kafka("kafka.example.com", 9092, timeout=5)
    assert ep_9092.protocol == "KAFKA-PLAIN"

    with patch("quirk.scanner.broker_scanner._scan_one_sslyze_kafka", return_value=None) as mock_sslyze:
        ep_9093 = scan_one_kafka("kafka.example.com", 9093, timeout=5)
    mock_sslyze.assert_called_once()
    assert ep_9093 is None


def test_scan_one_kafka_unrecognized_probe_mode_raises():
    """An unrecognized probe_mode value raises rather than silently falling through."""
    with pytest.raises(ValueError):
        scan_one_kafka("kafka.example.com", 9092, timeout=5, probe_mode="bogus")


# ---------------------------------------------------------------------------
# Phase 190 / TRIAGE-06: additive per-host port overrides in scan_kafka_targets
# ---------------------------------------------------------------------------

def test_scan_kafka_targets_port_overrides_additive():
    """port_overrides adds the override port to the family defaults (RQ-1) —
    both remain in the probed set, and the override port is probed in BOTH modes."""
    probed = []

    def fake_scan_one_kafka(host, port, timeout, logger=None, session_start=None, *, probe_mode=None):
        probed.append((host, port, probe_mode))
        return None

    with patch("quirk.scanner.broker_scanner.scan_one_kafka", side_effect=fake_scan_one_kafka):
        scan_kafka_targets(
            ["h"], timeout=5, profile="quick", port_overrides={"h": [29092]},
        )

    ports_probed = {p for _, p, _ in probed}
    assert {9092, 9093, 29092}.issubset(ports_probed), f"Expected defaults + override, got {ports_probed}"
    modes_for_override = {m for h, p, m in probed if p == 29092}
    assert modes_for_override == {"plaintext", "tls"}, (
        f"Expected override port probed in both modes, got {modes_for_override}"
    )


def test_scan_kafka_targets_port_overrides_none_matches_today():
    """port_overrides=None reproduces the exact task list from before this change."""
    probed_default = []
    probed_none = []

    def fake_default(host, port, timeout, logger=None, session_start=None, *, probe_mode=None):
        probed_default.append((host, port, probe_mode))
        return None

    with patch("quirk.scanner.broker_scanner.scan_one_kafka", side_effect=fake_default):
        scan_kafka_targets(["h"], timeout=5, profile="quick")

    def fake_none(host, port, timeout, logger=None, session_start=None, *, probe_mode=None):
        probed_none.append((host, port, probe_mode))
        return None

    with patch("quirk.scanner.broker_scanner.scan_one_kafka", side_effect=fake_none):
        scan_kafka_targets(["h"], timeout=5, profile="quick", port_overrides=None)

    assert sorted(probed_default) == sorted(probed_none)
    assert all(mode is None for _, _, mode in probed_default)


def test_scan_kafka_targets_port_overrides_no_duplicate_on_default_port():
    """An override port that duplicates a default port does not produce a duplicate probe."""
    probed = []

    def fake_scan_one_kafka(host, port, timeout, logger=None, session_start=None, *, probe_mode=None):
        probed.append((host, port, probe_mode))
        return None

    with patch("quirk.scanner.broker_scanner.scan_one_kafka", side_effect=fake_scan_one_kafka):
        scan_kafka_targets(["h"], timeout=5, profile="quick", port_overrides={"h": [9092]})

    # Phase 277 D-23: one plaintext probe on the legacy None mode, now plus one
    # TLS probe for the port the operator listed.
    port_9092_hits = [p for p in probed if p[1] == 9092]
    assert sorted(m or "" for _h, _p, m in port_9092_hits) == ["", "tls"], port_9092_hits
    assert [m for _h, _p, m in port_9092_hits].count(None) == 1, (
        "Duplicated default port must stay on the legacy None probe_mode")


def test_scan_kafka_targets_foreign_family_port_no_crash():
    """A foreign-family port (e.g. RabbitMQ's 25671) passed into scan_kafka_targets
    harmlessly probes and finds nothing — no exception, no false endpoint."""
    with patch("quirk.scanner.broker_scanner._detect_kafka_plaintext", return_value=False), \
         patch("quirk.scanner.broker_scanner._scan_one_sslyze_kafka", return_value=None):
        results = scan_kafka_targets(
            ["h"], timeout=5, profile="quick", port_overrides={"h": [25671]},
        )

    assert results == [], f"Expected no endpoints for foreign-family port, got {results}"


# ---------------------------------------------------------------------------
# STRUCT-01: no naked datetime.now() in broker_scanner source
# ---------------------------------------------------------------------------

def test_no_naked_datetime_now_in_broker_scanner():
    """STRUCT-01: every datetime.now() call in broker_scanner.py must be guarded by 'session_start or'."""
    import inspect
    import quirk.scanner.broker_scanner as mod

    src = inspect.getsource(mod)
    code_lines = [ln for ln in src.splitlines() if not ln.lstrip().startswith("#")]
    bad = [ln for ln in code_lines if "datetime.now(" in ln and "session_start or" not in ln]
    assert not bad, f"Naked datetime.now() found in broker_scanner.py: {bad}"


@pytest.mark.parametrize("broken", [None, "tls_1_2_cipher_suites", "tls_1_3_cipher_suites"])
def test_row_says_whether_every_cipher_command_finished(broken):
    """Phase 277: a failed TLS 1.2 or 1.3 cipher command is not a full enumeration."""
    result = _make_mock_sslyze_result()
    suite = MagicMock()
    suite.cipher_suite.name = "TLS_AES_256_GCM_SHA384"
    result.scan_result.tls_1_3_cipher_suites.result.accepted_cipher_suites = [suite]
    if broken:
        getattr(result.scan_result, broken).status = ScanCommandAttemptStatusEnum.ERROR
    with patch("quirk.scanner.broker_scanner.SSLYZE_AVAILABLE", True), \
         patch("quirk.scanner.broker_scanner.SslyzeScanner",
               MagicMock(return_value=_make_mock_sslyze_scanner(result))), \
         patch("quirk.scanner.broker_scanner.ServerNetworkConfiguration", MagicMock()), \
         patch("quirk.scanner.broker_scanner.ServerNetworkLocation", MagicMock()), \
         patch("quirk.scanner.broker_scanner.ServerScanRequest", MagicMock()), \
         patch("quirk.scanner.broker_scanner.ScanCommand", MagicMock()):
        ep = _scan_one_sslyze_kafka("kafka.example.com", 9093, timeout=5)
    assert ep._enumerated is (broken is None)
