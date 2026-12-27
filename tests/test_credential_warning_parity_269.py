"""269 D-06/D-07: the server credential warning and the ConnectorsPanel note
must make the same promise about Vault, and the panel must no longer carry the
old blanket sentence.

The server message is obtained through TestClient, not by grepping jobs.py.
"""
from __future__ import annotations

from pathlib import Path

from tests.test_jobs_popen_env_injection import _post_four_connectors

VAULT_PHRASE = "will be skipped and recorded as missing credentials"
OLD_PANEL_PHRASE = "record a missing-credentials skip for this connector if it can"
PANEL = Path(__file__).resolve().parent.parent / "src/dashboard/src/components/ConnectorsPanel.tsx"


def test_vault_phrase_matches_panel(monkeypatch):
    response = _post_four_connectors(monkeypatch)
    assert response.status_code == 201, response.text
    messages = {w["connector"]: w["message"] for w in response.json()["credential_warnings"]}
    assert VAULT_PHRASE in messages["enable_vault"]
    panel_text = " ".join(PANEL.read_text(encoding="utf-8").split())
    assert VAULT_PHRASE in panel_text


def test_panel_no_longer_carries_the_old_blanket_sentence():
    panel_text = " ".join(PANEL.read_text(encoding="utf-8").split())
    assert OLD_PANEL_PHRASE not in panel_text


# Phase 269 review WR-01: the two warnings fire under DIFFERENT conditions.
# The server counts a token from the submitted form, config.yaml or the
# VAULT_TOKEN env (credential_is_set); the panel sees only the form.  So the
# server warning may be definitive, and the panel note must hedge on a
# server-held token, naming the two server sources it cannot see.
PANEL_SERVER_TOKEN_HEDGE = (
    "Unless a Vault token is already configured on the server "
    "(config.yaml or VAULT_TOKEN), the Vault phase will be skipped"
)


def _post_four_with_server_vault_token(monkeypatch):
    from tests.test_jobs_popen_env_injection import (
        _CRED_ENV_VARS,
        _FOUR_FLAGS,
        _RecordingPopen,
        _app_with_db,
        _patch_probe_available,
    )

    for name in _CRED_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VAULT_TOKEN", "server-held-sentinel-tok")
    monkeypatch.setattr(
        "quirk.dashboard.api.routes.jobs.subprocess.Popen", _RecordingPopen()
    )
    _patch_probe_available(monkeypatch, *_FOUR_FLAGS)
    _app, tc, _Session = _app_with_db()
    return tc.post(
        "/api/jobs",
        json={
            "targets": "example.com",
            "profile": "quick",
            "connectors": {flag: True for flag in _FOUR_FLAGS},
        },
        headers={"X-Quirk-Request": "1"},
    )


def test_server_vault_warning_fires_only_when_no_token_anywhere(monkeypatch):
    """When: the server warns for Vault with no token anywhere, and stays
    silent when only the server holds one (env), with a blank form both times."""
    blank = _post_four_connectors(monkeypatch)
    assert blank.status_code == 201, blank.text
    assert "enable_vault" in {w["connector"] for w in blank.json()["credential_warnings"]}

    held = _post_four_with_server_vault_token(monkeypatch)
    assert held.status_code == 201, held.text
    assert "enable_vault" not in {w["connector"] for w in held.json()["credential_warnings"]}
    assert "server-held-sentinel-tok" not in held.text


def test_panel_vault_note_hedges_on_a_server_held_token():
    """When: the panel note fires on a blank form field alone, so it must not
    state the skip as certain while the server may hold a token."""
    panel_text = " ".join(PANEL.read_text(encoding="utf-8").split())
    assert PANEL_SERVER_TOKEN_HEDGE in panel_text
    assert "is enabled with no token. The Vault phase will be skipped" not in panel_text
