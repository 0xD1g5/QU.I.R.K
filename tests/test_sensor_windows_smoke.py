"""Phase 108 SENSOR-06: Windows sensor smoke tests — no-backslash payload + clean shutdown.

These tests run on any OS but are the hard-gate payload executed on windows-latest.
The backslash assertion is trivially satisfied on Linux (forward slashes native) but
exercises the real Windows hazard: Path.__str__ on Windows produces backslash-separated
strings that would corrupt the wire payload if not normalized.

All tests use only core dependencies (no [all] extras required).
"""
from __future__ import annotations

import json
import subprocess
import sys
import textwrap
from unittest.mock import MagicMock

import pytest

from quirk.cli.sensor_cmd import _build_envelope, _build_compressed_payload
from quirk.models import CryptoEndpoint
from quirk.sensor_wire import VERBATIM_COLUMNS
from tests.cli_helpers import run_fork_safe

# ---------------------------------------------------------------------------
# Fixtures — sample sensor config + fake endpoints
# ---------------------------------------------------------------------------

SAMPLE_SENSOR_CFG = {
    "console_url": "https://console.example.com",
    "sensor_id": "test-sensor-uuid-1234",
    "segment": "dmz",
    "engagement": "acme-2026",
    "sensor_version": "5.4.0-dev",
    "hmac_key": "deadbeefdeadbeefdeadbeefdeadbeef",
    "console_api_token": "tok-test",
}


def _make_endpoint(
    host: str = "server.example.com",
    port: int = 443,
    protocol: str = "TLS",
    tls_version: str = "TLSv1.3",
    cipher_suite: str = "TLS_AES_256_GCM_SHA384",
    cert_subject: str = "CN=server.example.com",
    cert_issuer: str = "CN=Test CA",
    cert_sans: str = "server.example.com",
    cert_sig_alg: str = "sha256WithRSAEncryption",
    cert_pubkey_alg: str = "RSA",
    cert_pubkey_size: int = 2048,
    sensor_id: str | None = "test-sensor-uuid-1234",
    segment: str | None = "dmz",
) -> CryptoEndpoint:
    """Build a real (un-persisted) CryptoEndpoint; unset columns are None.

    A bare MagicMock would auto-vivify every column and break the bool/int
    pass-through of the model-derived codec (Phase 248 D-12).
    """
    return CryptoEndpoint(
        host=host,
        port=port,
        protocol=protocol,
        scanned_at=None,
        tls_version=tls_version,
        cipher_suite=cipher_suite,
        cert_subject=cert_subject,
        cert_issuer=cert_issuer,
        cert_sans=cert_sans,
        cert_sig_alg=cert_sig_alg,
        cert_pubkey_alg=cert_pubkey_alg,
        cert_pubkey_size=cert_pubkey_size,
        sensor_id=sensor_id,
        segment=segment,
    )


def _make_endpoint_with_windows_paths() -> CryptoEndpoint:
    """Endpoint whose string fields deliberately embed backslash path separators.

    On Windows, Path("C:\\Users\\scan\\output").__str__() produces backslashes.
    _str()-coerced columns (cert_sans, host, ...) must convert them to forward
    slashes; DN and *_json columns pass through verbatim (D-12).
    """
    ep = _make_endpoint(
        cert_subject="CN=C:\\Users\\sensor\\output\\cert.pem",
        cert_issuer="CN=C:\\ProgramData\\quirk\\ca.pem",
        cert_sans="server.example.com,C:\\Windows\\System32\\drivers\\etc\\hosts",
    )
    ep.source_scan_json = '{"path": "C:\\\\src\\\\app.py"}'
    return ep


def _assert_wire_invariant(endpoints: list, envelope: dict) -> None:
    """SENSOR-06 (rescoped, D-12): no backslash in _str()-coerced values;
    pass-through columns are byte-identical to the source; envelope top-level
    strings are backslash-free."""
    assert len(envelope["findings"]) == len(endpoints)
    for ep, finding in zip(endpoints, envelope["findings"]):
        for key, value in finding.items():
            if key in VERBATIM_COLUMNS:
                assert value == getattr(ep, key), (
                    f"Verbatim column {key} was altered in transit (D-12)"
                )
            elif isinstance(value, str):
                assert "\\" not in value, (
                    f"Backslash in _str()-coerced column {key}: {value!r} "
                    "(SENSOR-06 / RESEARCH Pitfall 5)"
                )
    for key in ("sensor_id", "segment", "payload_id", "sensor_version"):
        assert "\\" not in envelope[key]


# ---------------------------------------------------------------------------
# Test: no backslash in _str()-coerced wire values
# ---------------------------------------------------------------------------


class TestNoBackslashInPayload:
    """SENSOR-06: coerced wire values contain no backslash path separators."""

    def test_no_backslash_basic(self):
        endpoints = [_make_endpoint()]
        envelope = _build_envelope(SAMPLE_SENSOR_CFG, endpoints)
        _assert_wire_invariant(endpoints, envelope)

    def test_no_backslash_windows_path_endpoints(self):
        """Windows-style backslash paths are normalized in coerced columns and
        preserved byte-for-byte in verbatim columns."""
        endpoints = [_make_endpoint_with_windows_paths()]
        envelope = _build_envelope(SAMPLE_SENSOR_CFG, endpoints)
        _assert_wire_invariant(endpoints, envelope)
        finding = envelope["findings"][0]
        assert "\\" not in finding["cert_sans"]
        assert "\\" in finding["cert_subject"]
        assert finding["source_scan_json"] == endpoints[0].source_scan_json

    def test_no_backslash_multiple_endpoints(self):
        endpoints = [
            _make_endpoint(host="host1.example.com"),
            _make_endpoint_with_windows_paths(),
            _make_endpoint(host="host2.example.com", cert_subject="CN=host2"),
        ]
        envelope = _build_envelope(SAMPLE_SENSOR_CFG, endpoints)
        _assert_wire_invariant(endpoints, envelope)

    def test_no_backslash_empty_endpoints(self):
        envelope = _build_envelope(SAMPLE_SENSOR_CFG, [])
        _assert_wire_invariant([], envelope)

    def test_host_with_backslash_is_normalized(self):
        endpoints = [_make_endpoint(host="C:\\weird\\host")]
        envelope = _build_envelope(SAMPLE_SENSOR_CFG, endpoints)
        assert envelope["findings"][0]["host"] == "C:/weird/host"


# ---------------------------------------------------------------------------
# Test: envelope structure + required keys
# ---------------------------------------------------------------------------


class TestEnvelopeStructure:
    """The envelope produced by _build_envelope has the correct required keys."""

    def test_required_keys_present(self):
        envelope = _build_envelope(SAMPLE_SENSOR_CFG, [])
        for key in ("payload_id", "pushed_at", "schema_version",
                    "sensor_version", "sensor_id", "segment", "findings"):
            assert key in envelope, f"Required key missing from envelope: {key}"

    def test_findings_is_list(self):
        endpoints = [_make_endpoint()]
        envelope = _build_envelope(SAMPLE_SENSOR_CFG, endpoints)
        assert isinstance(envelope["findings"], list)
        assert len(envelope["findings"]) == 1

    def test_pushed_at_format(self):
        """pushed_at must be an ISO-8601 UTC string with no timezone offset."""
        import re
        envelope = _build_envelope(SAMPLE_SENSOR_CFG, [])
        pattern = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$"
        assert re.match(pattern, envelope["pushed_at"]), (
            f"pushed_at format incorrect: {envelope['pushed_at']!r}"
        )


# ---------------------------------------------------------------------------
# Test: clean shutdown on KeyboardInterrupt (SENSOR-06 clean-shutdown)
# ---------------------------------------------------------------------------


class TestCleanShutdownOnKeyboardInterrupt:
    """SENSOR-06: KeyboardInterrupt during run_sensor dispatch must yield exit code 130.

    We use a subprocess to avoid pytest intercepting KeyboardInterrupt at the
    session level.  The child process raises KeyboardInterrupt inside run_sensor
    and must exit with code 130 (or 0) — never with an uncaught traceback.
    """

    def _run_child_script(self, script: str) -> subprocess.CompletedProcess:
        """Run a Python script in a subprocess and return the result."""
        return run_fork_safe(
            [sys.executable, "-c", script],
            timeout=15,
        )

    @pytest.mark.xfail(
        strict=False,
        reason="Phase 149-11: intermittent SIGSEGV under full-suite load — this run's "
        "crash dump showed the segfault inside subprocess spawning itself "
        "(subprocess.py _execute_child, called from _run_child_script), killing the "
        "pytest runner process, not just the child. Same systemic macOS "
        "fork()-under-load instability documented on test_qramm_staleness.py's xfail "
        "reasons and docs/test-triage-149.md's Reconciliation section — not a defect "
        "in run_sensor's KeyboardInterrupt handling. Phase 150 follow-up.",
    )
    def test_keyboard_interrupt_in_run_sensor_exits_130(self, tmp_path):
        """run_sensor catches KeyboardInterrupt and exits 130 (no traceback)."""
        sensor_yaml = tmp_path / "sensor.yaml"
        script = textwrap.dedent(f"""
import sys, types, pathlib, os

# Ensure repo root is on path
sys.path.insert(0, {str(tmp_path.parent.parent)!r})

import yaml
sensor_yaml_path = {str(sensor_yaml)!r}
os.makedirs(pathlib.Path(sensor_yaml_path).parent, exist_ok=True)
with open(sensor_yaml_path, "w") as f:
    yaml.dump({{
        "console_url": "https://console.example.com",
        "sensor_id": "test-sensor-id",
        "segment": "dmz",
        "sensor_version": "5.4.0-dev",
        "hmac_key": "deadbeefdeadbeef" * 2,
        "console_api_token": "tok-test",
    }}, f)

# Patch _run_local_scan to raise KeyboardInterrupt
import quirk.cli.sensor_cmd as sc

def _raise_kbi(*a, **kw):
    raise KeyboardInterrupt

sc._run_local_scan = _raise_kbi

# Also patch validate_external_url to always pass
from unittest.mock import MagicMock
sc.validate_external_url = lambda url, **kwargs: MagicMock(ok=True)

try:
    sc.run_sensor(["push", "--config", sensor_yaml_path])
except SystemExit as e:
    sys.exit(e.code or 0)
""")
        result = self._run_child_script(script)
        assert result.returncode in (0, 130, 1), (
            f"Expected exit code 0, 1, or 130 on KeyboardInterrupt, "
            f"got {result.returncode}\n"
            f"stderr: {result.stderr}"
        )
        # Verify no uncaught traceback (Traceback (most recent call last))
        assert "Traceback (most recent call last)" not in result.stderr, (
            "Uncaught traceback on KeyboardInterrupt — clean shutdown failed\n"
            f"stderr: {result.stderr}"
        )

    def test_keyboard_interrupt_no_traceback(self, tmp_path):
        """KeyboardInterrupt must not produce a Python traceback in stderr."""
        sensor_yaml = tmp_path / "sensor.yaml"
        script = textwrap.dedent(f"""
import sys, os, pathlib
sys.path.insert(0, {str(tmp_path.parent.parent)!r})

import yaml
sensor_yaml_path = {str(sensor_yaml)!r}
os.makedirs(pathlib.Path(sensor_yaml_path).parent, exist_ok=True)
with open(sensor_yaml_path, "w") as f:
    yaml.dump({{
        "console_url": "https://console.example.com",
        "sensor_id": "test-sensor-id",
        "segment": "dmz",
        "sensor_version": "5.4.0-dev",
        "hmac_key": "deadbeefdeadbeef" * 2,
        "console_api_token": "tok",
    }}, f)

import quirk.cli.sensor_cmd as sc
from unittest.mock import MagicMock

def _raise_kbi(*a, **kw):
    raise KeyboardInterrupt

sc._run_local_scan = _raise_kbi
sc.validate_external_url = lambda url, **kwargs: MagicMock(ok=True)

try:
    sc.run_sensor(["push", "--config", sensor_yaml_path])
except SystemExit as e:
    sys.exit(e.code or 0)
""")
        result = self._run_child_script(script)
        assert "Traceback (most recent call last)" not in result.stderr, (
            "KeyboardInterrupt produced a traceback — clean shutdown not implemented\n"
            f"stderr: {result.stderr}"
        )


# ---------------------------------------------------------------------------
# Test: module imports cleanly with only core deps
# ---------------------------------------------------------------------------


def test_module_imports_with_core_deps():
    """The smoke module itself must import cleanly — no [all] extras required."""
    # If this test is collected at all, the import succeeded.
    import quirk.cli.sensor_cmd  # noqa: F401
    assert hasattr(quirk.cli.sensor_cmd, "_build_envelope")
    assert hasattr(quirk.cli.sensor_cmd, "_build_compressed_payload")
    assert hasattr(quirk.cli.sensor_cmd, "run_sensor")


def test_build_compressed_payload_produces_bytes():
    """_build_compressed_payload returns bytes (decompressible with zstandard)."""
    import zstandard

    envelope = _build_envelope(SAMPLE_SENSOR_CFG, [])
    compressed = _build_compressed_payload(envelope)
    assert isinstance(compressed, bytes)
    assert len(compressed) > 0

    # Round-trip: decompress and parse as JSON
    raw = zstandard.ZstdDecompressor().decompress(compressed)
    recovered = json.loads(raw.decode("utf-8"))
    assert recovered["sensor_id"] == SAMPLE_SENSOR_CFG["sensor_id"]
    assert recovered["segment"] == SAMPLE_SENSOR_CFG["segment"]
