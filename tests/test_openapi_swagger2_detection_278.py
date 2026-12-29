"""Phase 278 review fixes: a Swagger 2 document is recognised by one shared test."""
from __future__ import annotations

import pytest
import yaml

from quirk.scanner.spec_base_path import _is_swagger2, spec_base_path, spec_servers


@pytest.mark.parametrize("version,expected", [
    ("2.0", True), (" 2.0", True), ("2", True), (2.0, True), (2, True), ("3.0.1", False), (3.0, False),
    (True, False), (False, False), (None, False), ([2], False), ({"a": 2}, False), ("", False),
])
def test_is_swagger2(version, expected):
    assert _is_swagger2(version) is expected


def test_an_unquoted_swagger_version_is_read_as_swagger_2():
    spec = yaml.safe_load("swagger: 2.0\nhost: a.example\nschemes: [http]\nbasePath: /v1\npaths: {}\n")
    assert isinstance(spec["swagger"], float)
    assert [(s.scheme, s.host) for s in spec_servers(spec)] == [("http", "a.example")]
    assert spec_base_path(spec, "a.example") == ("/v1", None)
