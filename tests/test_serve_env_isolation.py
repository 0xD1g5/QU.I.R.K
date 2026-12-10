"""The dashboard's serve() writes its bind address into os.environ; no test may
pass those values on to the next test in the same process (260 review R2-WR-02).

The two tests below run in file order: the first calls serve() with uvicorn
mocked, the second checks that nothing it wrote is still set.
"""
from __future__ import annotations

import os
import sys
import unittest.mock

SERVE_ENV = ("QUIRK_SERVE_HOST", "QUIRK_SERVE_PORT", "QUIRK_DASHBOARD_PORT")


def test_serve_writes_its_bind_address(monkeypatch):
    from quirk.dashboard import server

    monkeypatch.setenv("QUIRK_CONFIG_PATH", "/nonexistent/quirk-test-config.yaml")
    monkeypatch.delenv("QUIRK_API_TOKEN", raising=False)
    mock = unittest.mock.MagicMock()
    mock.run = unittest.mock.MagicMock()
    with unittest.mock.patch.dict(sys.modules, {"uvicorn": mock}):
        server.serve(host="127.0.0.1", port=8512, no_open=True)
    assert os.environ.get("QUIRK_SERVE_HOST") == "127.0.0.1"
    assert os.environ.get("QUIRK_SERVE_PORT") == "8512"


def test_serve_bind_address_does_not_reach_the_next_test():
    leaked = {k: os.environ[k] for k in SERVE_ENV if k in os.environ}
    assert leaked == {}, f"serve() values leaked from an earlier test: {leaked}"
