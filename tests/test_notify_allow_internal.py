"""Phase 270 NOTIFY-08 (D-01, D-04): per-channel ``allow_internal`` matrix.

Default / explicit False refuse 10.0.0.5 and 127.0.0.1; True delivers to both
through a stub transport; True STILL refuses cloud-metadata addresses and
hostnames. No real network or SMTP: every transport is a stub.
"""
from __future__ import annotations

import smtplib
import sys
import types
import urllib.request

import pytest

from quirk.notify.config import EmailNotifyCfg, SlackNotifyCfg, WebhookNotifyCfg

INTERNAL = ["10.0.0.5", "127.0.0.1"]
METADATA = ["169.254.169.254", "metadata.google.internal"]
CHANNELS = ["slack", "email", "webhook"]


@pytest.fixture(autouse=True)
def _no_console_self_endpoint(monkeypatch):
    # RESEARCH Pitfall 10: the console self-endpoint check runs first.
    monkeypatch.delenv("QUIRK_SERVE_HOST", raising=False)
    monkeypatch.delenv("QUIRK_SERVE_PORT", raising=False)


class _Rig:
    """Per-channel send harness: ``send(host, **cfg_kw)``, ``sent`` = hosts reached."""

    def __init__(self, channel, monkeypatch):
        self.channel = channel
        self.mp = monkeypatch
        self.sent: list[str] = []
        getattr(self, f"_setup_{channel}")()

    # -- slack ------------------------------------------------------------
    def _setup_slack(self):
        import quirk.notify.channels.slack as slack_mod

        sent = self.sent

        class _Client:
            def __init__(self, url):
                self.url = url

            def send(self, text=None, **_kw):
                sent.append(self.url)
                return types.SimpleNamespace(status_code=200, body="ok")

        sdk = types.ModuleType("slack_sdk")
        wh = types.ModuleType("slack_sdk.webhook")
        wh.WebhookClient = _Client
        sdk.webhook = wh
        self.mp.setitem(sys.modules, "slack_sdk", sdk)
        self.mp.setitem(sys.modules, "slack_sdk.webhook", wh)
        self.mp.setattr(slack_mod, "find_spec", lambda name: object())

    # -- webhook ----------------------------------------------------------
    def _setup_webhook(self):
        sent = self.sent

        class _Resp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        class _Opener:
            def open(self, req, timeout=None):
                sent.append(req.full_url)
                return _Resp()

        self.mp.setattr(urllib.request, "build_opener", lambda *a, **k: _Opener())

    # -- email ------------------------------------------------------------
    def _setup_email(self):
        sent = self.sent

        class _SMTP:
            def __init__(self, host, port, **_kw):
                sent.append(host)

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def ehlo(self):
                pass

            def starttls(self, **_kw):
                pass

            def login(self, *a):
                pass

            def sendmail(self, *a):
                pass

        self.mp.setattr(smtplib, "SMTP", _SMTP)
        self.mp.setattr(smtplib, "SMTP_SSL", _SMTP)

    # -- drive ------------------------------------------------------------
    def send(self, host, **cfg_kw):
        if self.channel == "slack":
            self.mp.setenv("QUIRK_T_SLACK", f"https://{host}/services/T0/B0/tok")
            from quirk.notify.channels.slack import send_slack

            from quirk.notify.payload import DriftSummary

            summary = DriftSummary(
                current_score=70, previous_score=80, score_delta=-10, score_band="MEDIUM",
                new_high=2, new_medium=1, new_low=0, scan_id="s", dashboard_url="https://d.example.com",
            )
            send_slack(SlackNotifyCfg(slack_webhook_env="QUIRK_T_SLACK", **cfg_kw), summary)
        elif self.channel == "webhook":
            self.mp.setenv("QUIRK_T_HOOK", f"https://{host}/hook")
            from quirk.notify.channels.webhook import send_webhook

            send_webhook(WebhookNotifyCfg(url_env="QUIRK_T_HOOK", **cfg_kw), {"a": 1})
        else:
            from quirk.notify.channels.email import send_email

            cfg = EmailNotifyCfg(
                smtp_host=host, smtp_from="q@example.com", recipients=["a@example.com"], **cfg_kw
            )
            send_email(cfg, "s", "b")


@pytest.mark.parametrize("host", INTERNAL)
@pytest.mark.parametrize("ch", CHANNELS)
def test_default_refuses_internal(monkeypatch, ch, host):
    rig = _Rig(ch, monkeypatch)
    with pytest.raises(ValueError, match="SSRF"):
        rig.send(host)
    assert rig.sent == []


@pytest.mark.parametrize("host", INTERNAL)
@pytest.mark.parametrize("ch", CHANNELS)
def test_allow_internal_false_refuses_internal(monkeypatch, ch, host):
    rig = _Rig(ch, monkeypatch)
    with pytest.raises(ValueError, match="SSRF"):
        rig.send(host, allow_internal=False)
    assert rig.sent == []


@pytest.mark.parametrize("host", INTERNAL)
@pytest.mark.parametrize("ch", CHANNELS)
def test_allow_internal_true_accepts_internal(monkeypatch, ch, host):
    rig = _Rig(ch, monkeypatch)
    rig.send(host, allow_internal=True)
    assert len(rig.sent) == 1
    assert host in rig.sent[0]


@pytest.mark.parametrize("host", METADATA)
@pytest.mark.parametrize("ch", CHANNELS)
def test_allow_internal_true_still_refuses_metadata(monkeypatch, ch, host):
    rig = _Rig(ch, monkeypatch)
    with pytest.raises(ValueError, match="SSRF"):
        rig.send(host, allow_internal=True)
    assert rig.sent == []
