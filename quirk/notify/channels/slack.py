"""quirk.notify.channels.slack — Slack incoming-webhook delivery (Phase 101 NOTIFY-03).

Security controls:
  ISEC-01: validate_external_url() called at delivery time, before any connection.
           Redirects are refused (_NoRedirectHandler, 270 review WR-04), so a
           3xx cannot send the request to an address the check never saw.
  ISEC-04: slack_sdk is an optional extra ([notify]).  A missing slack_sdk is
           caught via find_spec(), logs an advisory WARNING and raises DeliverySkipped
           (audited 'skipped') — no ImportError.

Local-import shadow trap guard (MEMORY note):
  The `from slack_sdk.webhook import WebhookClient` import MUST live inside the
  dedicated send_slack() helper, AFTER the find_spec gate.  It must never appear
  at module top level or inside a branch of a larger function.
"""
from __future__ import annotations

import logging
import os
import re
import types
import urllib.request
from importlib.util import find_spec

from quirk.notify.errors import DeliverySkipped
from quirk.notify.payload import like_for_like_line
from quirk.util.no_redirect import _NoRedirectHandler
from quirk.util.url_allowlist import validate_external_url

logger = logging.getLogger(__name__)

# Same shape as quirk.util.server_settings._ENV_NAME_RE (the admin-layer check).
_ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_INVALID_ENV_NAME_REASON = "configured webhook env var name is invalid or not set"


def send_slack(cfg, summary) -> None:
    """Send a Slack notification via the incoming-webhook URL.

    Args:
        cfg: SlackNotifyCfg — env-var name for the webhook URL + optional
             dashboard_base_url.
        summary: DriftSummary — shared content model built by build_drift_summary().

    Raises:
        DeliverySkipped: When slack_sdk is missing or the webhook env var is
            unset; the dispatcher audits this as ``skipped``, not ``ok``.
        ValueError: When the webhook URL fails SSRF validation (ISEC-01).
        RuntimeError: When Slack's API returns a non-200 status code.
    """
    # ISEC-04: skip gracefully if slack_sdk is not installed
    if find_spec("slack_sdk") is None:
        logger.warning(
            "Slack notification skipped — slack_sdk not installed; "
            "run `pip install 'quirk-scanner[notify]'` to enable"
        )
        raise DeliverySkipped("slack_sdk not installed")

    # Resolve the webhook URL from the named env var.
    # 270 review WR-01: a webhook URL pasted into slack_webhook_env is a secret,
    # so the configured value is echoed only when it is a valid env-var NAME.
    env_name = cfg.slack_webhook_env
    if not isinstance(env_name, str) or not _ENV_NAME_RE.match(env_name):
        logger.warning(
            "Slack notification skipped — %s", _INVALID_ENV_NAME_REASON
        )
        raise DeliverySkipped(_INVALID_ENV_NAME_REASON)
    url = os.environ.get(env_name, "")
    if not url:
        logger.warning(
            "Slack notification skipped — env var %r not set",
            env_name,
        )
        raise DeliverySkipped(f"env var {env_name} not set")

    # ISEC-01: SSRF validation at delivery time, before any connection
    result = validate_external_url(url, allow_internal=cfg.allow_internal)
    if not result.ok:
        raise ValueError(
            f"SSRF blocked ({result.reason}) for Slack webhook URL"
        )

    # Lazy import — AFTER find_spec gate, inside this dedicated helper only.
    # This placement is the shadow-trap-safe pattern: no other branch of any
    # enclosing function references WebhookClient, so the name is never made
    # function-local for branches that run before this import.
    from slack_sdk.webhook import WebhookClient  # noqa: PLC0415

    client = _no_redirect_client(WebhookClient, url)
    text = _format_slack_text(summary)
    response = client.send(text=text)

    if response.status_code != 200:
        raise RuntimeError(
            f"Slack webhook returned HTTP {response.status_code}: {response.body}"
        )


def _no_redirect_client(client_cls, url: str):
    """Build a WebhookClient whose transport refuses HTTP redirects (270 review WR-04).

    slack_sdk posts through ``urllib.request.urlopen``, whose default opener
    follows 3xx responses to a ``Location`` that ``validate_external_url`` never
    saw. The real client's ``_perform_http_request_internal`` is replaced on
    this instance with one that opens through ``_NoRedirectHandler``, the same
    guard the webhook channel uses. A redirect then surfaces as an HTTP 3xx
    response, and ``send_slack`` raises (audited ``failed``). Retries, proxy
    settings and the response shape stay slack_sdk's own.

    If a slack_sdk release drops that method, sending fails closed with a
    RuntimeError rather than silently following redirects again. Stand-in
    classes (not from ``slack_sdk``) are returned unchanged.
    """
    client = client_cls(url)
    if not str(getattr(client_cls, "__module__", "")).startswith("slack_sdk"):
        return client
    if not callable(getattr(client, "_perform_http_request_internal", None)):
        raise RuntimeError(
            "slack_sdk transport hook not found; refusing to send without the "
            "redirect guard"
        )
    client._perform_http_request_internal = types.MethodType(
        _perform_without_redirects, client
    )
    return client


def _perform_without_redirects(client, url: str, req):
    """slack_sdk ``_perform_http_request_internal`` with redirects refused."""
    from slack_sdk.webhook.webhook_response import WebhookResponse  # noqa: PLC0415

    if not url.lower().startswith("http"):
        raise ValueError("Slack webhook URL must use http or https")
    handlers = [_NoRedirectHandler, urllib.request.HTTPSHandler(context=client.ssl)]
    if client.proxy is not None:
        if not isinstance(client.proxy, str):
            raise ValueError("Slack webhook proxy must be a string")
        handlers.insert(
            0, urllib.request.ProxyHandler({"http": client.proxy, "https": client.proxy})
        )
    opener = urllib.request.build_opener(*handlers)
    http_resp = opener.open(req, timeout=client.timeout)
    try:
        charset = http_resp.headers.get_content_charset() or "utf-8"
        body = http_resp.read().decode(charset)
    finally:
        http_resp.close()
    return WebhookResponse(
        url=url, status_code=http_resp.status, body=body, headers=http_resp.headers
    )


def _format_slack_text(summary) -> str:
    """Format a human-readable Slack message from a DriftSummary.

    The Slack channel receives a human-readable text message (unlike the webhook
    channel which sends to_integration_payload() machine-readable JSON).
    Host/port/protocol topology MAY appear here — Slack is an operator-controlled
    channel, not an integration endpoint.
    """
    score_str = (
        str(summary.current_score) if summary.current_score is not None else "N/A"
    )
    prev_str = (
        str(summary.previous_score) if summary.previous_score is not None else "N/A"
    )
    delta_str = (
        f"{summary.score_delta:+d}" if summary.score_delta is not None else "N/A"
    )

    scan_errors = getattr(summary, "scan_errors_new_count", 0)
    # D-21: an outage-only alert must not imply new HIGH findings.
    label = (
        "QUIRK Scan-Coverage Alert"
        if summary.new_high == 0 and scan_errors > 0
        else "QUIRK Quantum-Readiness Alert"
    )
    lines = [
        f"*{label}* — Score Band: {summary.score_band}",
        f"Score: {score_str} (was {prev_str}, delta {delta_str})",
        f"New findings — HIGH: {summary.new_high}  MEDIUM: {summary.new_medium}"
        f"  LOW: {summary.new_low}",
    ]

    if scan_errors > 0:
        lines.append(
            f"Scan errors: {scan_errors} new (a connector or target stopped answering)"
        )

    # 258 review WR-05: a delta across two calibrations says so.
    change_note = getattr(summary, "calibration_change_note", None)
    if change_note:
        lines.append(change_note)
    # 258 review-2 WR-02: the delta the score trigger tested.
    like_line = like_for_like_line(summary)
    if like_line:
        lines.append(like_line)

    if summary.dashboard_url:
        lines.append(f"Dashboard: {summary.dashboard_url}")

    return "\n".join(lines)
