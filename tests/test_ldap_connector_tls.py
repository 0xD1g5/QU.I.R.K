"""Phase 280.1: the LDAP connectors honour ``ldaps://`` and protect the bind password.

Every test talks to a real loopback listener that records the raw bytes it
received, so "the password was not sent" is read from the wire, never from a
mock's keyword arguments.
"""
from __future__ import annotations

import datetime as dt
import ipaddress
import json
import socket
import ssl
import threading

import pytest

pytest.importorskip("ldap3")

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from ldap3.protocol.rfc4511 import BindResponse, SearchResultDone

from quirk.scanner import adcs_scanner, codesign_scanner, smime_scanner
from quirk.scanner.target_outcome import TargetOutcomes
from tests.ldap_referral_responder import _read_pdu, _result, _send

CANARY = "canary-Pa55-280-1"
BASE = "DC=corp,DC=local"


def _name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def _cert(cn, key, issuer, issuer_key, *, ca=False, sans=()):
    now = dt.datetime.now(dt.timezone.utc)
    builder = (
        x509.CertificateBuilder().subject_name(_name(cn)).issuer_name(_name(issuer))
        .public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=2))
        .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True)
    )
    if sans:
        builder = builder.add_extension(
            x509.SubjectAlternativeName(list(sans)), critical=False)
    return builder.sign(issuer_key, hashes.SHA256())


@pytest.fixture(scope="module")
def pki(tmp_path_factory):
    """A private CA plus a leaf for 127.0.0.1 and a leaf for another name."""
    root = tmp_path_factory.mktemp("pki")
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca = _cert("Test CA", ca_key, "Test CA", ca_key, ca=True)
    (root / "ca.pem").write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    sub_key = ec.generate_private_key(ec.SECP256R1())
    sub = _cert("Issuing CA", sub_key, "Test CA", ca_key, ca=True)
    (root / "issuing.pem").write_bytes(sub.public_bytes(serialization.Encoding.PEM))
    key = ec.generate_private_key(ec.SECP256R1())
    leaf = _cert("two-tier", key, "Issuing CA", sub_key,
                 sans=[x509.IPAddress(ipaddress.ip_address("127.0.0.1"))])
    (root / "two-tier.pem").write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption())
        + leaf.public_bytes(serialization.Encoding.PEM)
        + sub.public_bytes(serialization.Encoding.PEM))
    sans = {
        "ip": [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))],
        "other": [x509.DNSName("elsewhere.example")],
    }
    for label, names in sans.items():
        key = ec.generate_private_key(ec.SECP256R1())
        leaf = _cert(label, key, "Test CA", ca_key, sans=names)
        (root / f"{label}.pem").write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption())
            + leaf.public_bytes(serialization.Encoding.PEM))
    return root


class Directory:
    """Answers binds and searches; with ``certfile`` it speaks TLS only."""

    def __init__(self, certfile=None):
        self.ctx = None
        if certfile:
            self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.ctx.load_cert_chain(certfile)
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.accepts = 0
        self.binds = []
        self.raw = bytearray()       # bytes on the wire (peeked before TLS)
        self.received = bytearray()  # LDAP bytes the server could read
        self._stop = False
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        while not self._stop:
            try:
                conn, _ = self.sock.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            self.accepts += 1
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _recv(self, conn, n):
        chunk = conn.recv(n)
        self.received.extend(chunk)
        return chunk

    def _handle(self, conn):
        conn.settimeout(5)
        try:
            self.raw.extend(conn.recv(4096, socket.MSG_PEEK))
            if self.ctx:
                conn = self.ctx.wrap_socket(conn, server_side=True)
            while True:
                msg = _read_pdu(conn, self._recv)
                if msg is None:
                    return
                mid, name, info = msg
                if name == "bindRequest":
                    self.binds.append(info)
                    _send(conn, mid, "bindResponse", _result(BindResponse, 0))
                elif name == "searchRequest":
                    _send(conn, mid, "searchResDone", _result(SearchResultDone, 0))
                else:
                    return
        except (OSError, IndexError):  # TLS bytes at a plaintext server
            pass
        finally:
            conn.close()

    def close(self):
        self._stop = True
        self.sock.close()
        self.thread.join(2)


@pytest.fixture
def directory():
    made = []

    def make(certfile=None):
        d = Directory(certfile)
        made.append(d)
        return d

    yield make
    for d in made:
        d.close()


def _adcs(target, **kw):
    kw.setdefault("user", "CORP\\svc")
    kw.setdefault("password", CANARY)
    return adcs_scanner.scan_adcs_targets([target], timeout=3, search_base=BASE, **kw)


def _data(rows):
    return [json.loads(r.adcs_scan_json) for r in rows if r.adcs_scan_json]


# --- AD CS with a password ---------------------------------------------------


def test_adcs_ldaps_sends_the_password_only_inside_tls(directory, pki):
    d = directory(pki / "ip.pem")
    rows = _adcs(f"ldaps://127.0.0.1:{d.port}", ca_file=str(pki / "ca.pem"))
    assert [b[1] for b in d.binds] == [CANARY.encode()]
    assert d.raw[0] == 0x16 and CANARY.encode() not in d.raw
    assert not any(x.get("cause") for x in _data(rows))


@pytest.mark.parametrize("shape", ["ldap://127.0.0.1:{}", "127.0.0.1:{}"])
def test_adcs_plain_ldap_with_a_password_is_refused_before_any_connection(
        directory, shape):
    d = directory()
    target = shape.format(d.port)
    outcomes = TargetOutcomes([target])
    rows = _adcs(target, outcomes=outcomes)
    assert d.accepts == 0 and not d.received
    assert [x["cause"] for x in _data(rows)] == ["insecure-transport"]
    assert rows[0].scan_error_category == "invalid_input"
    assert [o.kind for o in outcomes.resolved()] == ["invalid_config"]
    assert CANARY not in rows[0].scan_error


def test_adcs_explicit_override_allows_plain_ldap(directory, caplog):
    d = directory()
    _adcs(f"ldap://127.0.0.1:{d.port}", allow_insecure_password=True)
    assert [b[1] for b in d.binds] == [CANARY.encode()]
    assert "allow_insecure_adcs_password" in caplog.text
    assert CANARY not in caplog.text


def test_adcs_plain_ldap_without_a_password_still_works(directory):
    d = directory()
    rows = _adcs(f"ldap://127.0.0.1:{d.port}", user=None, password=None)
    assert len(d.binds) == 1
    assert not any(x.get("cause") == "insecure-transport" for x in _data(rows))


@pytest.mark.parametrize("leaf, ca", [
    ("ip", None),          # issuer not trusted by this machine
    ("other", "ca.pem"),   # trusted issuer, wrong name
])
def test_adcs_password_is_withheld_when_the_certificate_does_not_verify(
        directory, pki, leaf, ca):
    d = directory(pki / f"{leaf}.pem")
    target = f"ldaps://127.0.0.1:{d.port}"
    outcomes = TargetOutcomes([target])
    rows = _adcs(target, ca_file=str(pki / ca) if ca else None, outcomes=outcomes)
    assert d.binds == [] and not d.received
    assert [x["cause"] for x in _data(rows)] == ["certificate-not-verified"]
    assert [o.kind for o in outcomes.resolved()] == ["unexpected_response"]


def test_adcs_override_accepts_an_unverified_certificate_but_keeps_tls(directory, pki):
    d = directory(pki / "other.pem")
    _adcs(f"ldaps://127.0.0.1:{d.port}", allow_insecure_password=True)
    assert [b[1] for b in d.binds] == [CANARY.encode()]
    assert d.raw[0] == 0x16 and CANARY.encode() not in d.raw


def test_adcs_ca_file_may_hold_only_the_issuing_ca(directory, pki, monkeypatch):
    """Python before 3.13 leaves partial chains off; clear it so 3.14 sees that."""
    real = ssl.create_default_context

    def as_on_311(*a, **k):
        ctx = real(*a, **k)
        ctx.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
        return ctx

    monkeypatch.setattr(ssl, "create_default_context", as_on_311)
    d = directory(pki / "two-tier.pem")
    _adcs(f"ldaps://127.0.0.1:{d.port}", ca_file=str(pki / "issuing.pem"))
    assert [b[1] for b in d.binds] == [CANARY.encode()]


def test_adcs_ca_file_of_the_wrong_type_is_a_named_config_refusal(directory, pki):
    d = directory(pki / "ip.pem")
    rows = _adcs(f"ldaps://127.0.0.1:{d.port}", ca_file=123)
    assert d.accepts == 0
    assert [x["cause"] for x in _data(rows)] == ["ca-file-unusable"]


# --- the real scan passes the settings through -------------------------------


@pytest.mark.parametrize("raw, expected", [
    ({}, False), ({"allow_insecure_adcs_password": True}, True),
    ({"allow_insecure_adcs_password": "true"}, False),
    ({"allow_insecure_adcs_password": "false"}, False),
    ({"allow_insecure_adcs_password": 1}, False),
])
def test_run_scan_passes_the_settings_from_yaml(tmp_path, monkeypatch, raw, expected):
    import pathlib
    import sys

    import yaml

    import run_scan
    template = pathlib.Path(run_scan.__file__).parent / "quirk/config_template.yaml"
    cfg = yaml.safe_load(template.read_text(encoding="utf-8"))
    for key in cfg["connectors"]:
        if key.startswith("enable_"):
            cfg["connectors"][key] = False
    cfg["connectors"].update(
        enable_adcs=True, adcs_targets=["ldaps://127.0.0.1:1"], adcs_user="u",
        adcs_ca_file="/x/ca.pem")
    cfg["security"] = {**(cfg.get("security") or {}), **raw}
    cfg["targets"] = {"cidrs": [], "fqdns": ["127.0.0.1"], "include_ips": [],
                      "exclude_ips": []}
    cfg["scan"]["ports_tls"] = [1]
    cfg["output"].update(directory=str(tmp_path / "out"), db_path=str(tmp_path / "q.db"))
    path = tmp_path / "c.yaml"
    path.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    seen = []
    monkeypatch.setattr(adcs_scanner, "scan_adcs_targets",
                        lambda **k: seen.append(k) or [])
    monkeypatch.setenv("QUIRK_ADCS_PASSWORD", CANARY)
    monkeypatch.setattr(sys, "argv", ["run_scan.py", "--config", str(path)])
    try:
        run_scan.main()
    except SystemExit as exc:
        assert not exc.code
    (kw,) = seen
    assert kw["allow_insecure_password"] is expected
    assert kw["ca_file"] == "/x/ca.pem" and kw["password"] == CANARY


@pytest.mark.parametrize("content", [None, "not a certificate"])
def test_adcs_unusable_ca_file_is_a_named_config_refusal(
        directory, pki, tmp_path, content):
    d = directory(pki / "ip.pem")
    path = tmp_path / "ca.pem"
    if content:
        path.write_text(content)
    rows = _adcs(f"ldaps://127.0.0.1:{d.port}", ca_file=str(path))
    assert d.accepts == 0
    assert [x["cause"] for x in _data(rows)] == ["ca-file-unusable"]
    assert rows[0].scan_error_category == "invalid_input"


def test_adcs_ldaps_never_falls_back_to_plaintext(directory):
    d = directory()  # plaintext server behind an ldaps:// target
    _adcs(f"ldaps://127.0.0.1:{d.port}", allow_insecure_password=True)
    assert d.accepts >= 1 and d.binds == []
    assert CANARY.encode() not in d.raw + d.received


# --- anonymous connectors ----------------------------------------------------


def _anon_adcs(t):
    return _adcs(t, user=None, password=None)


def _smime(t):
    return smime_scanner.scan_smime_targets([t], timeout=3, search_base=BASE)


def _codesign(t):
    return codesign_scanner.scan_codesign_from_ldap([t], timeout=3, search_base=BASE)


@pytest.mark.parametrize("scan", [_anon_adcs, _smime, _codesign])
def test_anonymous_ldaps_uses_tls_and_does_not_need_a_trusted_certificate(
        directory, pki, scan):
    """No secret is sent, and an untrusted certificate is normal on a scanned host."""
    d = directory(pki / "other.pem")
    list(scan(f"ldaps://127.0.0.1:{d.port}"))
    assert d.raw[0] == 0x16
    assert len(d.binds) == 1 and d.binds[0][1] in (b"", None)


@pytest.mark.parametrize("scan", [_anon_adcs, _smime, _codesign])
def test_anonymous_plain_ldap_is_unchanged(directory, scan):
    d = directory()
    list(scan(f"ldap://127.0.0.1:{d.port}"))
    assert d.raw[0] == 0x30 and len(d.binds) == 1


@pytest.mark.parametrize("target, tls", [
    ("ldaps://dc.example", True), ("LDAPS://dc.example:3636", True),
    ("dc.example:636", True), ("dc.example:3269", True),
    ("dc.example", False), ("ldap://dc.example", False),
    ("ldap://dc.example:636", False),
])
def test_which_targets_use_tls(target, tls):
    from quirk.scanner.ldap_transport import target_uses_tls
    assert target_uses_tls(target) is tls


# --- the finding says what happened and what to do ---------------------------


@pytest.mark.parametrize("cause, words", [
    ("insecure-transport", ["not sent", "ldaps://", "allow_insecure_adcs_password"]),
    ("certificate-not-verified", ["not sent", "adcs_ca_file"]),
    ("ca-file-unusable", ["adcs_ca_file"]),
])
def test_finding_names_the_cause_and_the_fix(cause, words):
    from quirk.engine.findings_evaluator import scan_error_findings
    row = adcs_scanner._na_row(
        "dc.example", 389, None, detail="adcs-unreachable|base=x", error="e",
        data={"not_assessed": "all", "cause": cause})
    (finding,) = scan_error_findings(row)
    text = finding["description"] + finding["recommendation"]
    for word in words:
        assert word in text
    assert "the bind failed or no configuration" not in text


# --- certificates returned under an attribute option -------------------------


@pytest.mark.parametrize("key", [
    "userCertificate", "userCertificate;binary", "usercertificate;BINARY"])
@pytest.mark.parametrize("kind", ["smime", "codesign"])
def test_certificate_is_read_whatever_option_the_server_attaches(
        monkeypatch, kind, key):
    """OpenLDAP answers ``userCertificate;binary``; it used to be skipped silently."""
    import pathlib
    der = (pathlib.Path(__file__).parent.parent
           / "quantum-chaos-enterprise-lab/ldaps/certs/codesign-weak.der").read_bytes()
    entry = {"type": "searchResEntry", "dn": "uid=x,dc=a",
             "raw_attributes": {key: [der], "userCertificate" if ";" in key else "cn": []}}
    if kind == "smime":
        monkeypatch.setattr(smime_scanner, "_bind_and_search", lambda *a, **k: iter([entry]))
        rows = _smime("ldap://dc.example")
    else:
        monkeypatch.setattr(
            codesign_scanner, "_bind_and_search_codesign", lambda *a, **k: iter([entry]))
        rows = _codesign("ldap://dc.example")
    assert [(r.severity, r.cert_pubkey_size) for r in rows] == [("HIGH", 1024)]


# --- the opt-out is server policy --------------------------------------------


def test_a_scan_request_cannot_turn_the_protection_off():
    from quirk.dashboard.api.schemas import validate_connectors_overlay
    for key in ("allow_insecure_adcs_password", "adcs_allow_insecure_password"):
        with pytest.raises(ValueError):
            validate_connectors_overlay({key: True})
    assert validate_connectors_overlay({"adcs_ca_file": "/x"}) == {"adcs_ca_file": "/x"}


@pytest.mark.parametrize("raw, expected", [
    (True, True), (False, False), ("false", False), ("true", False), (1, False)])
def test_server_yaml_switch_reaches_a_dashboard_job_only_as_a_real_true(raw, expected):
    from quirk.util import server_settings as ss
    key = "security.allow_insecure_adcs_password"
    value = ss._coerce_yaml(ss.ADMIN_KEYS[key], raw)
    assert value is expected
    block = ss.server_job_block(ss.ResolvedServerSettings({key: value}, {}, None))
    assert block.get("security", {}).get("allow_insecure_adcs_password", False) is expected
