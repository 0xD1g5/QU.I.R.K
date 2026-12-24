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
