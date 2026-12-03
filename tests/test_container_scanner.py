"""Tests for container/binary scanner (SCAN-04).

Tests mock subprocess.run to avoid requiring syft binary.
Scanner module: quirk/scanner/container_scanner.py
"""
import json
import pytest
from unittest.mock import patch, MagicMock

from quirk.scanner.container_scanner import scan_container_image, scan_container_targets

SAMPLE_SYFT_OUTPUT = {
    "artifacts": [
        {"name": "openssl", "version": "3.0.2", "type": "deb", "purl": "pkg:deb/ubuntu/openssl@3.0.2"},
        {"name": "libssl3", "version": "3.0.2", "type": "deb", "purl": "pkg:deb/ubuntu/libssl3@3.0.2"},
        {"name": "curl", "version": "7.81.0", "type": "deb", "purl": "pkg:deb/ubuntu/curl@7.81.0"},
        {"name": "zlib", "version": "1.2.11", "type": "deb", "purl": "pkg:deb/ubuntu/zlib@1.2.11"},
        {"name": "cryptography", "version": "42.0.5", "type": "python", "purl": "pkg:pypi/cryptography@42.0.5"},
    ],
    "source": {"type": "image", "target": {"userInput": "python:3.12-slim"}}
}


def test_syft_not_found():
    """If syft binary is absent, must return empty list (per D-10)."""
    with patch("shutil.which", return_value=None):
        endpoints = scan_container_image("python:3.12-slim", timeout=60)
        assert endpoints == []


def test_allowlist_filter():
    """Only crypto libraries from allowlist must produce CryptoEndpoint rows."""
    mock_proc = MagicMock()
    mock_proc.stdout = json.dumps(SAMPLE_SYFT_OUTPUT)
    mock_proc.returncode = 0

    with patch("shutil.which", return_value="/usr/bin/syft"), \
         patch("subprocess.run", return_value=mock_proc):
        endpoints = scan_container_image("python:3.12-slim", timeout=60)
        # openssl, libssl3, cryptography pass filter; curl, zlib do not
        assert len(endpoints) == 3
        names = {ep.cipher_suite for ep in endpoints}
        assert "openssl" in names
        assert "libssl3" in names
        assert "cryptography" in names
        assert "curl" not in names


def test_container_endpoint_fields():
    """Each container CryptoEndpoint must have correct protocol and fields (per D-09)."""
    mock_proc = MagicMock()
    mock_proc.stdout = json.dumps(SAMPLE_SYFT_OUTPUT)
    mock_proc.returncode = 0

    with patch("shutil.which", return_value="/usr/bin/syft"), \
         patch("subprocess.run", return_value=mock_proc):
        endpoints = scan_container_image("python:3.12-slim", timeout=60)
        for ep in endpoints:
            assert ep.protocol == "CONTAINER"
            assert ep.host == "python:3.12-slim"
            assert ep.port == 0
            assert ep.container_scan_json is not None


def test_syft_json_parse_error():
    """Invalid syft output must return empty list, not raise."""
    mock_proc = MagicMock()
    mock_proc.stdout = "not valid json"
    mock_proc.returncode = 1

    with patch("shutil.which", return_value="/usr/bin/syft"), \
         patch("subprocess.run", return_value=mock_proc):
        endpoints = scan_container_image("bad-image", timeout=60)
        assert endpoints == []


# --- 235.3 P-15: per-image outcomes -----------------------------------------
import subprocess

from quirk.scanner.target_outcome import (
    TargetOutcomeContractError,
    TargetOutcomes,
)


def _proc(stdout, rc=0):
    p = MagicMock()
    p.stdout = stdout
    p.returncode = rc
    return p


def _run_one(image, proc=None, side_effect=None):
    sink = TargetOutcomes([image])
    kw = {"side_effect": side_effect} if side_effect else {"return_value": proc}
    with patch("shutil.which", return_value="/usr/bin/syft"), \
         patch("subprocess.run", **kw):
        rows = scan_container_targets([image], outcomes=sink)
    return rows, sink.resolved()[0]


def test_outcome_answered_with_artifacts():
    rows, o = _run_one("img:1", _proc(json.dumps(SAMPLE_SYFT_OUTPUT)))
    assert o.kind == "answered" and rows


def test_outcome_answered_zero_artifacts():
    rows, o = _run_one("img:1", _proc(json.dumps({"artifacts": []})))
    assert o.kind == "answered" and rows == []


def test_outcome_unreachable_nonzero_exit_non_json():
    rows, o = _run_one("img:1", _proc("boom", rc=1))
    assert o.kind == "unreachable" and rows == [] and not o.row_emitted


def test_outcome_unreachable_timeout():
    rows, o = _run_one("img:1", side_effect=subprocess.TimeoutExpired("syft", 1))
    assert o.kind == "unreachable" and rows == []


def test_outcome_unreachable_when_image_scan_raises():
    sink = TargetOutcomes(["img:1"])
    with patch("quirk.scanner.container_scanner.scan_container_image",
               side_effect=RuntimeError("pull failed")):
        rows = scan_container_targets(["img:1"], outcomes=sink)
    assert rows == []
    o = sink.resolved()[0]
    assert o.kind == "unreachable" and "pull failed" in o.detail


def test_outcome_mixed_two_images():
    sink = TargetOutcomes(["good:1", "bad:1"])
    procs = [_proc(json.dumps({"artifacts": []})), _proc("nope", rc=1)]
    with patch("shutil.which", return_value="/usr/bin/syft"), \
         patch("subprocess.run", side_effect=procs):
        scan_container_targets(["good:1", "bad:1"], outcomes=sink)
    assert [o.kind for o in sink.resolved()] == ["answered", "unreachable"]


class _Log:
    def __init__(self):
        self.lines = []

    def v(self, msg):
        self.lines.append(str(msg))


_USER_PART_REFS = [
    "user:hunter2@registry.example.com/img:1",
    "user@a.example/x",
    "user@a.example:443/x",
    "user:hunter2@a.example/x;y",
    "-user:hunter2@a.example/x",
    "user:hunter2@a.example/x#",
]


@pytest.mark.parametrize("ref", _USER_PART_REFS)
def test_outcome_credentials_redacted_in_resolved(ref):
    sink = TargetOutcomes([ref])
    log = _Log()
    with patch("shutil.which", return_value="/usr/bin/syft"), \
         patch("subprocess.run", return_value=_proc("x", rc=1)) as run:
        rows = scan_container_targets([ref], outcomes=sink, logger=log)
    # a user part in the registry part is not a plain registry reference (refused before syft runs)
    assert run.call_count == 0
    # the outcome display label is shared across connectors and keeps a bare user name
    # (tracked as a deferred ledger row); a password never reaches it
    assert "hunter2" not in repr(sink.resolved()), sink.resolved()
    for text in (repr(rows), "\n".join(log.lines)):
        assert "hunter2" not in text, text
        assert "user" not in text.lower(), text
    assert rows, "a refused reference still returns its in-band error row"
    for row in rows:
        assert "@" not in row.host and "hunter2" not in repr(vars(row)), row


def test_syft_failure_log_lines_carry_no_user_part(caplog):
    import quirk.scanner.container_scanner as mod
    from quirk.util.subprocess_input import ValidationResult

    ref = "user:hunter2@a.example/x:1"
    sink = TargetOutcomes([ref])
    with patch.object(mod, "validate_image_ref", return_value=ValidationResult(True, "", "")), \
         patch("shutil.which", return_value="/usr/bin/syft"), \
         patch("subprocess.run", return_value=_proc("not json", rc=1)):
        with caplog.at_level("DEBUG"):
            scan_container_targets([ref], outcomes=sink)
    assert "hunter2" not in caplog.text, caplog.text
    assert "hunter2" not in repr(sink.resolved())


def test_outcome_contract_violation_propagates():
    sink = TargetOutcomes(["not-this-target"])
    with patch("shutil.which", return_value="/usr/bin/syft"), \
         patch("subprocess.run", return_value=_proc(json.dumps({"artifacts": []}))):
        with pytest.raises(TargetOutcomeContractError):
            scan_container_targets(["img:1"], outcomes=sink)


def test_outcomes_none_unchanged():
    with patch("shutil.which", return_value="/usr/bin/syft"), \
         patch("subprocess.run", return_value=_proc(json.dumps(SAMPLE_SYFT_OUTPUT))):
        rows = scan_container_targets(["img:1"])
    assert len(rows) == 3


# --- 235.3 review A-WR-07: syft non-zero exit with parseable JSON -----------

def test_outcome_nonzero_exit_with_valid_json_keeps_findings_answered():
    rows, o = _run_one("img:1", _proc(json.dumps(SAMPLE_SYFT_OUTPUT), rc=1))
    assert len(rows) == 3 and all(not r.scan_error for r in rows)
    assert o.kind == "answered" and o.row_emitted is False


def test_outcome_nonzero_exit_json_without_artifacts_is_unreachable_no_row():
    rows, o = _run_one("img:1", _proc(json.dumps({"errors": ["pull failed"]}), rc=1))
    assert rows == []
    assert o.kind == "unreachable" and o.row_emitted is False
    assert "status 1" in o.detail


def test_outcome_nonzero_exit_findings_survive_alongside_answered_image():
    """The failing image's findings must not be flagged row_emitted (which
    would suppress its target_unanswered row) -- it answered, so no row."""
    sink = TargetOutcomes(["good:1", "partial:1"])
    procs = [_proc(json.dumps({"artifacts": []})),
             _proc(json.dumps(SAMPLE_SYFT_OUTPUT), rc=2)]
    with patch("shutil.which", return_value="/usr/bin/syft"), \
         patch("subprocess.run", side_effect=procs):
        rows = scan_container_targets(["good:1", "partial:1"], outcomes=sink)
    assert len(rows) == 3
    assert [o.kind for o in sink.resolved()] == ["answered", "answered"]


def test_outcome_invalid_input_is_row_emitted():
    sink = TargetOutcomes(["--privileged"])
    rows = scan_container_targets(["--privileged"], outcomes=sink)
    assert len(rows) == 1 and rows[0].scan_error_category == "invalid_input"
    o = sink.resolved()[0]
    # Phase 247 D-20 (SCORE-14): an invalid image ref is a config refusal.
    assert o.kind == "invalid_config" and o.row_emitted is True


def test_outcome_invalid_input_detail_is_not_type_prefixed():
    """235.3 review A-IN-01: safe_str() on a plain str gave 'str: <code>'."""
    sink = TargetOutcomes(["--privileged"])
    scan_container_targets(["--privileged"], outcomes=sink)
    detail = sink.resolved()[0].detail
    assert not detail.startswith("str:")
    assert detail.startswith("rejected: ")
