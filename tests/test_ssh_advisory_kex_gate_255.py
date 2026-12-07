"""Phase 255-06 (CLASS-04): the SSH quantum planning advisory is gated on the
offered key exchange.

D-18 / A-01: an SSH row whose stored ssh_audit_json offers a hybrid
post-quantum KEX (classified KEM, NIST level >= 1) gets no advisory; a
classical-only KEX list gets the INFO advisory naming what was observed; a
row with no usable ssh_audit_json keeps the advisory with "not observed"
wording. D-19: host keys never gate it. D-20: the recommendation is sourced
(OpenSSH 9.9 / 10.0) and still cites FIPS 203. A-04 / C4: the evaluator's
builder import is function-local, so every module imports in a fresh process.
"""
from __future__ import annotations

import json
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from quirk.engine.findings_evaluator import evaluate_endpoints

TITLE = "SSH quantum planning advisory"


def _cfg():
    cfg = MagicMock()
    cfg.scan.ports_tls = []
    return cfg


def _ssh_json(kex, key=("ssh-ed25519",)):
    return json.dumps({
        "kex": [{"algorithm": k} for k in kex],
        "key": [{"algorithm": k} for k in key],
        "enc": [],
        "mac": [],
    })


def _row(ssh_audit_json=None, *, omit_attr=False):
    if omit_attr:
        return SimpleNamespace(host="10.0.0.20", port=22, protocol="SSH",
                               scan_error=None)
    return SimpleNamespace(host="10.0.0.20", port=22, protocol="SSH",
                           scan_error=None, ssh_audit_json=ssh_audit_json)


def _advisories(row):
    return [f for f in evaluate_endpoints(_cfg(), [row])
            if f.get("title") == TITLE]


@pytest.mark.parametrize("kex", [
    ["mlkem768x25519-sha256", "curve25519-sha256"],
    ["sntrup761x25519-sha512@openssh.com"],
    ["x25519mlkem768"],
])
def test_hybrid_kex_suppresses_advisory(kex):
    assert _advisories(_row(_ssh_json(kex))) == []


def test_host_key_does_not_gate_advisory():
    row = _row(_ssh_json(["mlkem768x25519-sha256"], key=("ssh-rsa",)))
    assert _advisories(row) == []


def test_classical_kex_keeps_info_advisory_naming_observed_kex():
    row = _row(_ssh_json(["curve25519-sha256", "ecdh-sha2-nistp256",
                          "diffie-hellman-group14-sha256"]))
    adv = _advisories(row)
    assert len(adv) == 1
    assert adv[0]["severity"] == "INFO"
    assert "curve25519-sha256" in adv[0]["description"]
    assert "not observed" not in adv[0]["description"]


@pytest.mark.parametrize("row", [
    _row(None),
    _row(omit_attr=True),
    _row("{not json"),
    _row(json.dumps({"kex": []})),
    _row(_ssh_json(["kex-strict-s-v00@openssh.com", "ext-info-s"])),
    _row("null"),
    _row("[]"),
    _row(json.dumps({"kex": [1, None, {"algorithm": 5}, {}]})),
], ids=["none", "no-attr", "invalid-json", "empty-kex", "pseudo-only",
        "json-null", "json-list", "non-str-entries"])
def test_unobserved_kex_keeps_advisory_with_not_observed_wording(row):
    adv = _advisories(row)
    assert len(adv) == 1
    assert adv[0]["severity"] == "INFO"
    desc = adv[0]["description"]
    assert "not observed" in desc
    assert "ssh-audit" in desc


def test_pseudo_entries_filtered_from_listed_names():
    row = _row(_ssh_json(["curve25519-sha256", "kex-strict-s-v00@openssh.com",
                          "ext-info-s"]))
    adv = _advisories(row)
    assert len(adv) == 1
    desc = adv[0]["description"]
    assert "curve25519-sha256" in desc
    assert "kex-strict" not in desc
    assert "ext-info" not in desc


@pytest.mark.parametrize("row", [
    _row(None),
    _row(_ssh_json(["curve25519-sha256"])),
], ids=["unobserved", "classical"])
def test_recommendation_is_sourced(row):
    adv = _advisories(row)
    assert len(adv) == 1
    rec = adv[0]["recommendation"]
    assert "FIPS 203" in rec
    assert "OpenSSH 9.9" in rec
    assert "10.0" in rec
    assert "when OpenSSH support lands" not in rec


@pytest.mark.parametrize("module", [
    "quirk.engine.findings_evaluator",
    "quirk.cbom.builder",
    "quirk.intelligence.evidence",
])
def test_import_order_fresh_processes(module):
    proc = subprocess.run([sys.executable, "-c", f"import {module}"],
                          capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


# ---------------------------------------------------------------------------
# Code review WR-01: hybrid PQC KEX names from ssh-audit's algorithm database
# (ssh_audit/ssh2_kexdb.py, ssh-audit 3.x) are recognised, and a KEX list the
# classifier cannot rate is never described as classical-only.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("kex", [
    ["mlkem768nistp256-sha256"],
    ["mlkem1024nistp384-sha384"],
    ["x25519-kyber-512r3-sha256-d00@amazon.com"],
    ["x25519-kyber512-sha512@aws.amazon.com"],
    ["ecdh-nistp256-kyber-512r3-sha256-d00@openquantumsafe.org"],
    ["ecdh-nistp384-kyber-768r3-sha384-d00@openquantumsafe.org"],
    ["ecdh-nistp521-kyber-1024r3-sha512-d00@openquantumsafe.org"],
])
def test_ssh_audit_db_hybrid_kex_suppresses_advisory(kex):
    assert _advisories(_row(_ssh_json(kex + ["curve25519-sha256"]))) == []
    assert _advisories(_row(_ssh_json(kex))) == []


@pytest.mark.parametrize("kex", [
    ["vendor-pq-kex-sha256@example.com"],
    ["curve25519-sha256", "vendor-pq-kex-sha256@example.com"],
], ids=["unknown-only", "classical-plus-unknown"])
def test_unrecognised_kex_is_not_described_as_classical(kex):
    adv = _advisories(_row(_ssh_json(kex)))
    assert len(adv) == 1
    desc = adv[0]["description"]
    assert "only classical" not in desc
    assert "not recognised as post-quantum" in desc
    assert "vendor-pq-kex-sha256@example.com" in desc
    assert "not observed" not in desc
