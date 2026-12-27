"""Tests for quirk.notify.channels.slack — Phase 101 NOTIFY-03, ISEC-01, ISEC-04.

TDD: RED → GREEN cycle.  Tests written first, then implementation.

Patching strategy: The production code does `from importlib.util import find_spec`
at module top.  Tests must patch `quirk.notify.channels.slack.find_spec` (the
name in the module's namespace), not `importlib.util.find_spec`.
"""
from __future__ import annotations

import importlib
import importlib.util
import logging
import sys
import types

import pytest

from quirk.notify.config import SlackNotifyCfg
from quirk.notify.errors import DeliverySkipped


# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------


def _make_cfg(slack_webhook_env: str = "QUIRK_SLACK_WEBHOOK") -> SlackNotifyCfg:
    return SlackNotifyCfg(
        slack_webhook_env=slack_webhook_env,
        dashboard_base_url="https://quirk.example.com",
    )


def _make_fake_slack_modules():
    """Return (fake_slack_sdk, fake_webhook_mod, FakeWebhookClient) for monkeypatching."""

    class _FakeResponse:
        def __init__(self, status_code: int = 200, body: str = "ok"):
            self.status_code = status_code
            self.body = body

    class _FakeWebhookClient:
        instances: list = []

        def __init__(self, url: str):
            self.url = url
            self.calls: list = []
            _FakeWebhookClient.instances.append(self)

        def send(self, **kwargs):
            self.calls.append(kwargs)
            return _FakeResponse(200, "ok")

    _FakeWebhookClient.instances = []

    fake_slack_sdk = types.ModuleType("slack_sdk")
    fake_webhook_mod = types.ModuleType("slack_sdk.webhook")
    fake_webhook_mod.WebhookClient = _FakeWebhookClient
    fake_slack_sdk.webhook = fake_webhook_mod
    return fake_slack_sdk, fake_webhook_mod, _FakeWebhookClient


def _inject_slack_modules(monkeypatch, fake_slack_sdk, fake_webhook_mod):
    monkeypatch.setitem(sys.modules, "slack_sdk", fake_slack_sdk)
    monkeypatch.setitem(sys.modules, "slack_sdk.webhook", fake_webhook_mod)


# ---------------------------------------------------------------------------
# ISEC-04: graceful skip when slack_sdk is not installed
# ---------------------------------------------------------------------------


def test_graceful_skip_missing_slack_sdk(monkeypatch, caplog):
    """ISEC-04: When find_spec('slack_sdk') is None, a WARNING is logged and
    the function returns without raising ImportError or AttributeError.

    Patch the name in the module's namespace (not importlib.util.find_spec).
    """
    import quirk.notify.channels.slack as slack_mod

    monkeypatch.setattr(slack_mod, "find_spec", lambda name: None)

    with caplog.at_level(logging.WARNING, logger="quirk.notify.channels.slack"):
        from quirk.notify.channels.slack import send_slack
        with pytest.raises(DeliverySkipped) as exc_info:
            send_slack(cfg=_make_cfg(), summary=object())

    assert exc_info.value.reason == "slack_sdk not installed"
    assert "pip install 'quirk-scanner[notify]'" in caplog.text


def test_delivery_skipped_is_not_a_value_error():
    """T-270-19: a skip must never be confused with an SSRF (ValueError) refusal."""
    assert not issubclass(DeliverySkipped, ValueError)


# ---------------------------------------------------------------------------
# Missing env var: skip with WARNING
# ---------------------------------------------------------------------------


def test_skip_when_webhook_env_unset(monkeypatch, caplog):
    """When the slack_webhook_env env var is not set, log a WARNING and raise DeliverySkipped."""
    import quirk.notify.channels.slack as slack_mod

    # Pretend slack_sdk is installed
    monkeypatch.setattr(slack_mod, "find_spec", lambda name: object())
    monkeypatch.delenv("QUIRK_SLACK_WEBHOOK", raising=False)

    with caplog.at_level(logging.WARNING, logger="quirk.notify.channels.slack"):
        from quirk.notify.channels.slack import send_slack
        with pytest.raises(DeliverySkipped) as exc_info:
            send_slack(cfg=_make_cfg("QUIRK_SLACK_WEBHOOK"), summary=object())

    assert exc_info.value.reason == "env var QUIRK_SLACK_WEBHOOK not set"
    log_text = caplog.text
    assert "QUIRK_SLACK_WEBHOOK" in log_text or "not set" in log_text, \
        f"Expected warning about unset env var, got: {log_text}"


# ---------------------------------------------------------------------------
# ISEC-01: SSRF — loopback / metadata IP raises ValueError
# ---------------------------------------------------------------------------


def test_ssrf_loopback_raises_value_error(monkeypatch):
    """ISEC-01: A loopback Slack webhook URL raises ValueError mentioning SSRF."""
    import quirk.notify.channels.slack as slack_mod

    monkeypatch.setattr(slack_mod, "find_spec", lambda name: object())
    monkeypatch.setenv("QUIRK_SLACK_WEBHOOK", "https://127.0.0.1/services/T123/B456/xxx")

    from quirk.notify.channels.slack import send_slack

    with pytest.raises(ValueError, match="SSRF"):
        send_slack(cfg=_make_cfg("QUIRK_SLACK_WEBHOOK"), summary=object())


def test_ssrf_metadata_ip_raises_value_error(monkeypatch):
    """ISEC-01: A cloud metadata IP Slack webhook URL raises ValueError."""
    import quirk.notify.channels.slack as slack_mod

    monkeypatch.setattr(slack_mod, "find_spec", lambda name: object())
    monkeypatch.setenv(
        "QUIRK_SLACK_WEBHOOK",
        "https://169.254.169.254/services/T123/B456/xxx",
    )

    from quirk.notify.channels.slack import send_slack

    with pytest.raises(ValueError, match="SSRF"):
        send_slack(cfg=_make_cfg("QUIRK_SLACK_WEBHOOK"), summary=object())


# ---------------------------------------------------------------------------
# Happy path: WebhookClient.send() is called once
# ---------------------------------------------------------------------------


def test_happy_path_sends_once(monkeypatch):
    """On the happy path, WebhookClient.send() is called exactly once."""
    import quirk.notify.channels.slack as slack_mod

    fake_slack_sdk, fake_webhook_mod, FakeClient = _make_fake_slack_modules()
    _inject_slack_modules(monkeypatch, fake_slack_sdk, fake_webhook_mod)
    monkeypatch.setattr(slack_mod, "find_spec", lambda name: object())
    monkeypatch.setenv(
        "QUIRK_SLACK_WEBHOOK",
        "https://hooks.slack.com/services/T123/B456/token",
    )

    from quirk.notify.payload import DriftSummary
    summary = DriftSummary(
        current_score=70,
        previous_score=80,
        score_delta=-10,
        score_band="MEDIUM",
        new_high=2,
        new_medium=1,
        new_low=0,
        scan_id="2026-05-25T00:00:00",
        dashboard_url="https://quirk.example.com/trends",
    )

    from quirk.notify.channels.slack import send_slack
    send_slack(cfg=_make_cfg("QUIRK_SLACK_WEBHOOK"), summary=summary)

    assert len(FakeClient.instances) == 1, "Expected exactly 1 WebhookClient instance"
    assert len(FakeClient.instances[0].calls) == 1, "Expected exactly 1 send() call"
    call_kwargs = FakeClient.instances[0].calls[0]
    assert "text" in call_kwargs, "send() must be called with a 'text' kwarg"


# ---------------------------------------------------------------------------
# Non-200 response raises RuntimeError
# ---------------------------------------------------------------------------


def test_non_200_response_raises_runtime_error(monkeypatch):
    """A non-200 Slack response raises RuntimeError."""
    import quirk.notify.channels.slack as slack_mod

    class _FailResponse:
        status_code = 400
        body = "bad_token"

    class _FailingClient:
        def __init__(self, url):
            pass

        def send(self, **kwargs):
            return _FailResponse()

    fake_slack_sdk = types.ModuleType("slack_sdk")
    fake_webhook_mod = types.ModuleType("slack_sdk.webhook")
    fake_webhook_mod.WebhookClient = _FailingClient
    _inject_slack_modules(monkeypatch, fake_slack_sdk, fake_webhook_mod)
    monkeypatch.setattr(slack_mod, "find_spec", lambda name: object())
    monkeypatch.setenv(
        "QUIRK_SLACK_WEBHOOK",
        "https://hooks.slack.com/services/T123/B456/token",
    )

    from quirk.notify.payload import DriftSummary
    summary = DriftSummary(
        current_score=70,
        previous_score=80,
        score_delta=-10,
        score_band="MEDIUM",
        new_high=2,
        new_medium=1,
        new_low=0,
        scan_id="2026-05-25T00:00:00",
        dashboard_url=None,
    )

    from quirk.notify.channels.slack import send_slack

    with pytest.raises(RuntimeError, match="400"):
        send_slack(cfg=_make_cfg("QUIRK_SLACK_WEBHOOK"), summary=summary)


# ---------------------------------------------------------------------------
# 270 review WR-04: the real slack_sdk transport must not follow redirects
# ---------------------------------------------------------------------------


def _redirect_rig(monkeypatch):
    """Drive the REAL slack_sdk WebhookClient with the network stubbed.

    getaddrinfo answers a public address so the SSRF check passes; every
    urllib http(s)_open is recorded. The Slack URL answers 302 to the
    cloud-metadata address. Returns the list of URLs opened.
    """
    import email
    import io
    import socket
    import urllib.request
    import urllib.response

    pytest.importorskip("slack_sdk.webhook")
    opened: list[str] = []

    def _fake_open(self, req):
        url = req.full_url
        opened.append(url)
        if "169.254.169.254" in url:
            hdrs = email.message_from_string("Content-Type: text/plain\n\n")
            resp = urllib.response.addinfourl(io.BytesIO(b"IMDS-SECRET"), hdrs, url, 200)
        else:
            hdrs = email.message_from_string(
                "Location: http://169.254.169.254/latest/meta-data/iam/\n"
                "Content-Type: text/plain\n\n"
            )
            resp = urllib.response.addinfourl(io.BytesIO(b""), hdrs, url, 302)
        resp.msg = "Found" if resp.code == 302 else "OK"
        return resp

    monkeypatch.setattr(urllib.request.HTTPHandler, "http_open", _fake_open)
    monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open", _fake_open)
    monkeypatch.setattr(
        "quirk.util.url_allowlist.socket.getaddrinfo",
        lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("3.3.3.3", 0))],
    )
    for var in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.delenv("QUIRK_SERVE_HOST", raising=False)
    monkeypatch.delenv("QUIRK_SERVE_PORT", raising=False)
    monkeypatch.setenv(
        "QUIRK_SLACK_WEBHOOK", "https://hooks.slack.com/services/T1/B1/x"
    )
    return opened


def _summary():
    from quirk.notify.payload import DriftSummary

    return DriftSummary(
        current_score=70, previous_score=80, score_delta=-10,
        new_high=1, new_medium=0, new_low=0,
        score_band="MEDIUM", scan_id="2026-05-25T00:00:00", dashboard_url=None,
    )


def test_slack_redirect_to_metadata_is_not_followed(monkeypatch):
    """WR-04: a 302 from the Slack URL to 169.254.169.254 is never requested."""
    opened = _redirect_rig(monkeypatch)
    from quirk.notify.channels.slack import send_slack

    with pytest.raises(RuntimeError) as exc_info:
        send_slack(cfg=_make_cfg("QUIRK_SLACK_WEBHOOK"), summary=_summary())
    assert not any("169.254.169.254" in u for u in opened), opened
    assert len(opened) >= 1
    assert "302" in str(exc_info.value)
    assert "IMDS-SECRET" not in str(exc_info.value)


def test_real_slack_sdk_still_exposes_the_transport_hook():
    """WR-04 durability: the redirect guard overrides this slack_sdk method.

    If a slack_sdk upgrade renames it, send_slack fails closed (RuntimeError)
    rather than silently following redirects; this test names the cause.
    """
    webhook = pytest.importorskip("slack_sdk.webhook")
    assert callable(getattr(webhook.WebhookClient, "_perform_http_request_internal", None))


def test_real_slack_sdk_delivers_on_200_through_the_guarded_opener(monkeypatch):
    """WR-04: the guarded transport still delivers a plain 200 once."""
    import email
    import io
    import socket
    import urllib.request
    import urllib.response

    pytest.importorskip("slack_sdk.webhook")
    opened: list[str] = []

    def _ok(self, req):
        opened.append(req.full_url)
        hdrs = email.message_from_string("Content-Type: text/plain\n\n")
        resp = urllib.response.addinfourl(io.BytesIO(b"ok"), hdrs, req.full_url, 200)
        resp.msg = "OK"
        return resp

    monkeypatch.setattr(urllib.request.HTTPSHandler, "https_open", _ok)
    monkeypatch.setattr(
        "quirk.util.url_allowlist.socket.getaddrinfo",
        lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("3.3.3.3", 0))],
    )
    for var in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("QUIRK_SLACK_WEBHOOK", "https://hooks.slack.com/services/T1/B1/x")
    from quirk.notify.channels.slack import send_slack

    send_slack(cfg=_make_cfg("QUIRK_SLACK_WEBHOOK"), summary=_summary())
    assert opened == ["https://hooks.slack.com/services/T1/B1/x"]
