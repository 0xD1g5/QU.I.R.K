"""Phase 250 / PARITY-10 / D-04, A-07: OpenAPI spec by upload or URL, never a path.

Security gates under test: upload cap/parse/external-$ref, server-chosen stored
name, URL scheme/userinfo/host-scope/trusted-targets/SSRF, mutual exclusion,
and no orphan spec file after any 422. No test touches the network: the DNS-
resolving ``validate_external_url`` is monkeypatched everywhere a URL is used.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from quirk.config import load_config
from quirk.dashboard.api.app import create_app
from quirk.dashboard.api.connector_availability import (
    ConnectorAvailability,
    probe_all_connectors,
)
from quirk.dashboard.api.deps import get_db
from quirk.dashboard.api import openapi_spec_input as osi
from quirk.util.server_config import ServerSecurity
from quirk.util.url_allowlist import ValidationResult
from tests.conftest import make_isolated_memory_engine

SPEC = {"openapi": "3.0.0", "info": {"title": "t", "version": "1"}, "paths": {}}
HDR = {"X-Quirk-Request": "1"}


class _FakeProc:
    pid = 99999
    returncode = None

    def poll(self):
        return None


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


@pytest.fixture
def tc(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "quirk.dashboard.api.routes.jobs.subprocess.Popen",
        lambda *a, **k: _FakeProc(),
    )
    real = probe_all_connectors()
    forced = {
        flag: ConnectorAvailability(
            flag=flag, available=True, reason="",
            install_hint=e.install_hint, category=e.category, label=e.label,
        )
        for flag, e in real.items()
    }
    monkeypatch.setattr(
        "quirk.dashboard.api.connector_availability.probe_all_connectors",
        lambda: forced,
    )
    engine = make_isolated_memory_engine()
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def dns_ok(monkeypatch):
    calls = []

    def _ok(url, allow_internal=False):
        calls.append((url, allow_internal))
        return ValidationResult(True, "", "")

    monkeypatch.setattr("quirk.util.url_allowlist.validate_external_url", _ok)
    return calls


def _post(tc, **extra):
    body = {"targets": "api.example.com", "profile": "quick", **extra}
    return tc.post("/api/jobs", json=body, headers=HDR)


def _job_dir(resp) -> Path:
    import quirk.dashboard.api.routes.jobs as jobs_module

    return jobs_module._job_output_dir(resp.json()["job_id"])


def _spec_files(tmp_path) -> list:
    return list(tmp_path.glob("**/openapi-spec.*"))


def _upload(raw: bytes, filename: str = "spec.json") -> dict:
    return {"filename": filename, "content_b64": _b64(raw)}


# ------------------------------------------------------------ upload happy path


def test_json_upload_stored_with_server_chosen_name(tc, tmp_path):
    r = _post(tc, openapi_spec_upload=_upload(
        json.dumps(SPEC).encode(), "../../etc/passwd.json"))
    assert r.status_code == 201, r.text
    stored = _job_dir(r) / "openapi-spec.json"
    assert stored.is_file()
    assert json.loads(stored.read_text()) == SPEC
    cfg = yaml.safe_load((_job_dir(r) / "config.yaml").read_text())
    assert cfg["scan"]["openapi_spec_path"] == str(stored.resolve())
    assert Path(cfg["scan"]["openapi_spec_path"]).is_absolute()
    assert "passwd" not in cfg["scan"]["openapi_spec_path"]
    assert load_config(str(_job_dir(r) / "config.yaml")).scan.openapi_spec_path
    assert len(_spec_files(tmp_path)) == 1


def test_yaml_upload_stored_as_yaml(tc):
    r = _post(tc, openapi_spec_upload=_upload(yaml.safe_dump(SPEC).encode(), "s.yml"))
    assert r.status_code == 201, r.text
    assert (_job_dir(r) / "openapi-spec.yaml").is_file()
    cfg = yaml.safe_load((_job_dir(r) / "config.yaml").read_text())
    assert cfg["scan"]["openapi_spec_path"].endswith("openapi-spec.yaml")


def test_no_spec_means_no_scan_key(tc):
    r = _post(tc)
    assert r.status_code == 201, r.text
    cfg = yaml.safe_load((_job_dir(r) / "config.yaml").read_text())
    assert "openapi_spec_path" not in cfg["scan"]


# ------------------------------------------------------------ upload refusals


def _assert_422_no_file(r, tmp_path, field="openapi_spec_upload"):
    assert r.status_code == 422, r.text
    assert field in r.text
    assert _spec_files(tmp_path) == []


def test_oversize_decoded_is_422(tc, tmp_path):
    big = json.dumps({"x": "a" * (osi.MAX_UPLOAD_BYTES + 1)}).encode()
    assert len(big) > osi.MAX_UPLOAD_BYTES
    _assert_422_no_file(_post(tc, openapi_spec_upload=_upload(big)), tmp_path)


def test_exactly_cap_boundary_one_byte_over(tc, tmp_path):
    pad = osi.MAX_UPLOAD_BYTES - len(b'{"x": ""}') + 1
    raw = json.dumps({"x": "a" * pad}).encode()
    assert len(raw) == osi.MAX_UPLOAD_BYTES + 1
    _assert_422_no_file(_post(tc, openapi_spec_upload=_upload(raw)), tmp_path)


def test_b64_longer_than_max_length_rejected_before_decode(tc, tmp_path, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("decoded despite oversize base64")

    monkeypatch.setattr(osi.base64, "b64decode", boom)
    r = _post(tc, openapi_spec_upload={
        "filename": "s.json", "content_b64": "A" * (osi.MAX_UPLOAD_B64_CHARS + 4)})
    _assert_422_no_file(r, tmp_path)


def test_invalid_base64_is_422(tc, tmp_path):
    r = _post(tc, openapi_spec_upload={"filename": "s", "content_b64": "!!!notb64"})
    _assert_422_no_file(r, tmp_path)


@pytest.mark.parametrize("raw", [b"[1, 2, 3]", b"just a scalar", b"- a\n- b\n"])
def test_non_mapping_is_422(tc, tmp_path, raw):
    _assert_422_no_file(_post(tc, openapi_spec_upload=_upload(raw)), tmp_path)


def test_duplicate_yaml_keys_422_without_echo(tc, tmp_path):
    raw = b"openapi: 3.0.0\nSECRETMARKER: 1\nSECRETMARKER: 2\n"
    r = _post(tc, openapi_spec_upload=_upload(raw))
    _assert_422_no_file(r, tmp_path)
    assert "SECRETMARKER" not in r.text


@pytest.mark.parametrize("ref", [
    "http://169.254.169.254/latest", "./other.yaml#/x", "../up.json"])
def test_external_ref_is_422_without_echo(tc, tmp_path, ref):
    spec = {**SPEC, "components": {"schemas": {"A": {"$ref": ref}}}}
    r = _post(tc, openapi_spec_upload=_upload(json.dumps(spec).encode()))
    _assert_422_no_file(r, tmp_path)
    assert ref not in r.text
    assert "169.254" not in r.text


def test_internal_ref_is_allowed(tc):
    spec = {**SPEC, "components": {"schemas": {"A": {"$ref": "#/components/schemas/B"}}}}
    r = _post(tc, openapi_spec_upload=_upload(json.dumps(spec).encode()))
    assert r.status_code == 201, r.text


def test_upload_model_forbids_extra_keys(tc, tmp_path):
    up = {**_upload(json.dumps(SPEC).encode()), "path": "/etc/passwd"}
    _assert_422_no_file(_post(tc, openapi_spec_upload=up), tmp_path)


def test_no_openapi_spec_path_request_field(tc, tmp_path):
    """A raw path key is ignored (extra=ignore): no spec key reaches the YAML."""
    r = _post(tc, openapi_spec_path="/etc/passwd")
    assert r.status_code == 201, r.text
    cfg = yaml.safe_load((_job_dir(r) / "config.yaml").read_text())
    assert "openapi_spec_path" not in cfg["scan"]


# ------------------------------------------------------------ mutual exclusion


def test_url_and_upload_together_is_422(tc, tmp_path, dns_ok):
    r = _post(tc, openapi_spec_url="https://api.example.com/o.json",
              openapi_spec_upload=_upload(json.dumps(SPEC).encode()))
    assert r.status_code == 422, r.text
    assert _spec_files(tmp_path) == []


# ------------------------------------------------------------ URL gates


@pytest.mark.parametrize("bad", [
    "ftp://api.example.com/o.json",
    "https://user:pw@api.example.com/o.json",
    "https://user@api.example.com/o.json",
    "/etc/openapi.json",
    "file:///etc/passwd",
    "api.example.com/openapi.json",
    "https:///nohost",
])
def test_bad_url_shape_is_422(tc, dns_ok, bad):
    r = _post(tc, openapi_spec_url=bad)
    assert r.status_code == 422, r.text
    assert "openapi_spec_url" in r.text
    assert dns_ok == []


def test_url_host_not_in_targets_is_422(tc, dns_ok):
    r = _post(tc, openapi_spec_url="https://evil.example.net/o.json")
    assert r.status_code == 422, r.text
    assert "openapi_spec_url" in r.text
    assert dns_ok == []


def test_url_host_covered_only_by_cidr_is_422(tc, dns_ok):
    r = _post(tc, targets="10.0.0.0/24", openapi_spec_url="https://10.0.0.5/o.json")
    assert r.status_code == 422, r.text
    assert "openapi_spec_url" in r.text


def test_url_host_untrusted_is_422(tc, dns_ok, monkeypatch):
    monkeypatch.setattr(
        "quirk.util.server_config.load_server_security",
        lambda db=None: ServerSecurity(False, ["api.example.com"], None),
    )
    # target trusted, but give a spec URL on another host that is also a
    # target only via a second token the policy does not trust
    r = _post(tc, targets="api.example.com", openapi_spec_url="https://other.example.com/o")
    assert r.status_code == 422, r.text
    assert "openapi_spec_url" in r.text


def test_url_trusted_targets_refusal_text(monkeypatch):
    monkeypatch.setattr("quirk.util.url_allowlist.validate_external_url",
                        lambda u, allow_internal=False: ValidationResult(True, "", ""))
    with pytest.raises(osi.SpecInputError) as ei:
        osi.validate_spec_url_policy(
            "https://api.example.com/o", ["api.example.com"],
            ["192.0.2.0/24"], False)
    assert ei.value.field == "openapi_spec_url"
    assert "trusted" in ei.value.message


def test_url_refused_by_ssrf_guard_is_422(tc, monkeypatch, tmp_path):
    monkeypatch.setattr(
        "quirk.util.url_allowlist.validate_external_url",
        lambda u, allow_internal=False: ValidationResult(False, "internal_ip", "https://api…"),
    )
    r = _post(tc, openapi_spec_url="https://api.example.com/o.json")
    assert r.status_code == 422, r.text
    assert "openapi_spec_url" in r.text
    assert _spec_files(tmp_path) == []


def test_url_accepted_lands_in_job_yaml(tc, dns_ok):
    r = _post(tc, openapi_spec_url="https://API.example.com/o.json")
    assert r.status_code == 201, r.text
    cfg = yaml.safe_load((_job_dir(r) / "config.yaml").read_text())
    assert cfg["scan"]["openapi_spec_path"] == "https://API.example.com/o.json"
    assert dns_ok and dns_ok[0][1] is False  # allow_internal sourced from server policy


def test_ssrf_guard_receives_server_allow_internal(tc, monkeypatch):
    seen = []
    monkeypatch.setattr(
        "quirk.util.url_allowlist.validate_external_url",
        lambda u, allow_internal=False: (seen.append(allow_internal)
                                          or ValidationResult(True, "", "")),
    )
    monkeypatch.setattr(
        "quirk.util.server_config.load_server_security",
        lambda db=None: ServerSecurity(True, [], None),
    )
    r = _post(tc, openapi_spec_url="https://api.example.com/o.json")
    assert r.status_code == 201, r.text
    assert seen == [True]


# ------------------------------------------------------------ preview lockstep


def _preview(tc, **params):
    q = {"targets": "api.example.com", "profile": "quick", **params}
    return tc.get("/api/config/effective", params=q)


def _scan_field(resp, name):
    for sec in resp.json()["sections"]:
        if sec["name"] == "scan":
            for f in sec["fields"]:
                if f["name"] == name:
                    return f["value"]
    return None


def test_preview_url_shows_url(tc, dns_ok):
    r = _preview(tc, openapi_spec_url="https://api.example.com/o.json")
    assert r.status_code == 200, r.text
    assert _scan_field(r, "openapi_spec_path") == "https://api.example.com/o.json"


def test_preview_invalid_url_same_message_as_submit(tc, dns_ok):
    bad = "https://evil.example.net/o.json"
    pr = _preview(tc, openapi_spec_url=bad)
    sr = _post(tc, openapi_spec_url=bad)
    assert pr.status_code == sr.status_code == 422
    msg = osi.http_detail(osi.SpecInputError("openapi_spec_url", ""))[0]["loc"]
    assert msg == ["body", "openapi_spec_url"]
    assert sr.json()["detail"][0]["msg"] in pr.text


def test_preview_upload_name_shows_label(tc):
    r = _preview(tc, openapi_spec_upload_name="spec.yaml")
    assert r.status_code == 200, r.text
    assert _scan_field(r, "openapi_spec_path") == "uploaded file: spec.yaml"


def test_preview_has_no_content_parameter(tc):
    from quirk.dashboard.api.routes import config as config_routes
    import inspect

    params = inspect.signature(config_routes.get_effective_config).parameters
    assert not [p for p in params if "content" in p or p.endswith("_b64")]
    assert "openapi_spec_upload_name" in params


def test_preview_and_submit_share_one_url_gate():
    import quirk.dashboard.api.routes.config as c
    import quirk.dashboard.api.routes.jobs as j

    assert c.validate_spec_url_policy is j.validate_spec_url_policy


# ------------------------------------------------- CR-01: YAML alias refusal


def _alias_bomb(levels: int = 16) -> bytes:
    """Each level references the previous one twice: 2**levels expansion."""
    lines = ["openapi: 3.0.0", "l0: &l0 [x, x]"]
    for i in range(1, levels + 1):
        lines.append(f"l{i}: &l{i} [*l{i - 1}, *l{i - 1}]")
    return ("\n".join(lines) + "\n").encode()


def test_alias_bomb_refused_quickly_by_decoder():
    import time

    raw = _alias_bomb()
    assert len(raw) < 1024
    start = time.monotonic()
    with pytest.raises(osi.SpecInputError) as exc:
        osi.decode_spec_upload(_b64(raw))
    assert time.monotonic() - start < 2.0
    assert exc.value.field == "openapi_spec_upload"
    assert "alias" in exc.value.message


@pytest.mark.parametrize("raw", [
    b"openapi: 3.0.0\nx: &a [*a]\n",
    b"openapi: 3.0.0\nx: &a {y: *a}\n",
])
def test_self_referencing_alias_is_422_from_decoder(raw):
    with pytest.raises(osi.SpecInputError) as exc:
        osi.decode_spec_upload(_b64(raw))
    assert exc.value.field == "openapi_spec_upload"


@pytest.mark.parametrize("raw", [
    _alias_bomb(),
    b"openapi: 3.0.0\nx: &a [*a]\n",
])
def test_alias_upload_is_422_via_post(tc, tmp_path, raw):
    _assert_422_no_file(_post(tc, openapi_spec_upload=_upload(raw)), tmp_path)


def test_plain_anchor_without_alias_still_parses():
    raw, ext = osi.decode_spec_upload(_b64(b"openapi: 3.0.0\nx: &a [1]\n"))
    assert ext == "yaml"


def test_collect_refs_survives_cycles_and_shared_nodes():
    from quirk.scanner.openapi_scanner import _collect_refs

    cyc: list = []
    cyc.append(cyc)
    assert _collect_refs({"a": cyc, "b": {"$ref": "#/x"}}) == ["#/x"]
    node: object = {"$ref": "#/y"}
    for _ in range(60):
        node = [node, node]
    assert _collect_refs({"a": node}) == ["#/y"]
    deep: object = {"$ref": "#/z"}
    for _ in range(5000):
        deep = {"k": deep}
    assert _collect_refs(deep) == ["#/z"]
