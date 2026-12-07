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


# ---------------------------------------------------------------------------
# Code review IN-02: "ssh-audit was unavailable" only when there is no
# ssh-audit output at all; output that ran but held no usable key exchange
# list says so. A truncated name list says how many names were left out.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("row", [
    _row(None),
    _row(omit_attr=True),
    _row(""),
], ids=["none", "no-attr", "empty-string"])
def test_absent_ssh_audit_output_says_unavailable(row):
    desc = _advisories(row)[0]["description"]
    assert "ssh-audit was unavailable" in desc
    assert "ssh-audit ran" not in desc


@pytest.mark.parametrize("row", [
    _row("{not json"),
    _row(json.dumps({"kex": []})),
    _row(_ssh_json(["kex-strict-s-v00@openssh.com", "ext-info-s"])),
    _row("null"),
    _row("[]"),
], ids=["invalid-json", "empty-kex", "pseudo-only", "json-null", "json-list"])
def test_unusable_ssh_audit_output_is_not_called_unavailable(row):
    desc = _advisories(row)[0]["description"]
    assert "unavailable" not in desc
    assert "ssh-audit ran" in desc
    assert "not observed" in desc


def test_truncated_classical_list_counts_omitted_names():
    kex = ["curve25519-sha256", "ecdh-sha2-nistp256", "ecdh-sha2-nistp384",
           "ecdh-sha2-nistp521", "diffie-hellman-group14-sha256"]
    desc = _advisories(_row(_ssh_json(kex)))[0]["description"]
    assert "and 2 more" in desc
    assert "ecdh-sha2-nistp521" not in desc


def test_three_names_are_not_marked_truncated():
    kex = ["curve25519-sha256", "ecdh-sha2-nistp256", "ecdh-sha2-nistp384"]
    desc = _advisories(_row(_ssh_json(kex)))[0]["description"]
    assert "more" not in desc


def test_truncated_unrecognised_list_counts_omitted_names():
    kex = [f"vendor-kex-{i}@example.com" for i in range(4)]
    desc = _advisories(_row(_ssh_json(kex)))[0]["description"]
    assert "and 1 more" in desc


# ---------------------------------------------------------------------------
# Code review WR-05 (iteration 2): every classical KEX name in ssh-audit's
# database has a level-0 row, so stock classical servers read "only
# classical" and the hedge is kept for names that are genuinely unknown.
# ---------------------------------------------------------------------------

# OpenSSH 8.x sshd default KexAlgorithms (sshd_config(5)), plus the strict-KEX
# pseudo-entry a patched server adds.
_OPENSSH_8_DEFAULT = [
    "curve25519-sha256", "curve25519-sha256@libssh.org",
    "ecdh-sha2-nistp256", "ecdh-sha2-nistp384", "ecdh-sha2-nistp521",
    "diffie-hellman-group-exchange-sha256",
    "diffie-hellman-group16-sha512", "diffie-hellman-group18-sha512",
    "diffie-hellman-group14-sha256", "kex-strict-s-v00@openssh.com",
]
# OpenSSH 9.x default with its hybrid entry, and the same list with the
# hybrid removed (a 9.x server configured classical-only).
_OPENSSH_9_DEFAULT = ["sntrup761x25519-sha512@openssh.com"] + _OPENSSH_8_DEFAULT
_OPENSSH_9_CLASSICAL = [k for k in _OPENSSH_9_DEFAULT if "sntrup" not in k]
# Chaos lab ssh-weak profile (expected_results_v4.md, port 20022).
_SSH_WEAK_LAB = ["diffie-hellman-group1-sha1", "diffie-hellman-group14-sha1",
                 "diffie-hellman-group-exchange-sha1"]


@pytest.mark.parametrize("kex", [
    _OPENSSH_8_DEFAULT, _OPENSSH_9_CLASSICAL, _SSH_WEAK_LAB,
    ["curve448-sha512", "diffie-hellman-group15-sha512",
     "diffie-hellman-group17-sha512", "ecdh-sha2-brainpoolp256r1@genua.de",
     "ecdh-sha2-1.3.132.0.10", "diffie-hellman-group-exchange-sha512@ssh.com"],
], ids=["openssh-8-default", "openssh-9-classical-only", "chaos-ssh-weak",
        "other-classical-families"])
def test_stock_classical_kex_reads_only_classical(kex):
    adv = _advisories(_row(_ssh_json(kex)))
    assert len(adv) == 1
    desc = adv[0]["description"]
    assert "offers only classical key exchange" in desc
    assert "not recognised" not in desc


def test_openssh_9_default_with_hybrid_has_no_advisory():
    assert _advisories(_row(_ssh_json(_OPENSSH_9_DEFAULT))) == []


@pytest.mark.parametrize("kex,unknown", [
    (["sntrup4591761x25519-sha512@tinyssh.org"],
     "sntrup4591761x25519-sha512@tinyssh.org"),
    (_OPENSSH_8_DEFAULT + ["vendor-kex-sha256@example.com"],
     "vendor-kex-sha256@example.com"),
], ids=["withdrawn-sntrup", "classical-plus-one-unknown"])
def test_one_genuinely_unknown_name_keeps_the_hedge(kex, unknown):
    desc = _advisories(_row(_ssh_json(kex)))[0]["description"]
    assert "not recognised as post-quantum" in desc
    assert unknown in desc
    assert "diffie-hellman-group18-sha512" not in desc
