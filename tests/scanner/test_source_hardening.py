"""Tests for Phase 57 / CR-02 / HARDEN-SCAN-03: source_scanner argv-injection guard."""
from unittest.mock import patch, MagicMock
import pytest

from quirk.scanner.source_scanner import scan_source_repo, source_label
from quirk.scanner.target_outcome import redact_target

URL_DETAIL = (
    "URLs are not supported; clone the repository and list the local directory in source_targets"
)


@pytest.mark.parametrize("bad_path,expected_reason", [
    ("../../etc/passwd", "path_traversal"),
    ("/tmp/x; rm -rf /", "shell_metachar"),
    ("/tmp/$(whoami)", "shell_metachar"),
    ("--config=https://evil/rules.yml", "leading_dash"),
    ("-config=evil", "leading_dash"),
    ("", "path_traversal"),
    ("https://example.invalid/org/repo.git", URL_DETAIL),
    ("http://127.0.0.1:20006/x/y", URL_DETAIL),
    ("ssh://git@example.invalid/x.git", URL_DETAIL),
    ("git://example.invalid/x", URL_DETAIL),
    ("git+ssh://example.invalid/x", URL_DETAIL),
    ("file:///tmp/x", URL_DETAIL),
    ("git@example.invalid:org/repo.git", URL_DETAIL),
    ("deploy@build-host:src/app", URL_DETAIL),
])
def test_rejects_malicious_repo_path_no_subprocess(bad_path, expected_reason):
    with patch("subprocess.run") as mock_run, \
         patch("shutil.which", return_value="/usr/bin/semgrep"):
        endpoints = scan_source_repo(bad_path, timeout=120)
        mock_run.assert_not_called()
        assert len(endpoints) == 1
        ep = endpoints[0]
        assert ep.protocol == "SOURCE"
        assert ep.scan_error_category == "invalid_input"
        assert ep.scan_error == expected_reason
        assert ep.host == source_label(bad_path)
        assert len(ep.host) <= 64


def test_rejects_nonexistent_path():
    with patch("subprocess.run") as mock_run, \
         patch("shutil.which", return_value="/usr/bin/semgrep"):
        endpoints = scan_source_repo("/no/such/path/abc123xyz", timeout=120)
        mock_run.assert_not_called()
        assert endpoints[0].scan_error == "nonexistent_path"


def test_valid_path_uses_argv_terminator(tmp_path):
    # Create a real directory so validate_repo_path passes
    proc = MagicMock()
    proc.returncode = 0
    proc.stdout = '{"results": []}'
    proc.stderr = ""
    with patch("shutil.which", return_value="/usr/bin/semgrep"), \
         patch("subprocess.run", return_value=proc) as mock_run:
        scan_source_repo(str(tmp_path), timeout=120)
        assert mock_run.call_count == 1
        argv = mock_run.call_args.args[0]
        assert "--" in argv
        # `--` must appear immediately before the repo_path (last positional)
        assert argv[-2] == "--"
        assert argv[-1] == str(tmp_path)


def _argv_for(tmp_path):
    proc = MagicMock()
    proc.returncode = 0
    proc.stdout = '{"results": []}'
    proc.stderr = ""
    with patch("shutil.which", return_value="/usr/bin/semgrep"), \
         patch("subprocess.run", return_value=proc) as mock_run:
        scan_source_repo(str(tmp_path), timeout=120)
        return mock_run.call_args.args[0]


def test_argv_is_offline_and_uses_the_bundled_rules_dir(tmp_path):
    import os
    argv = _argv_for(tmp_path)
    assert "--json" in argv
    assert "--metrics=off" in argv
    assert "--disable-version-check" in argv
    cfg = argv[argv.index("--config") + 1]
    norm = os.path.normpath(cfg).replace(os.sep, "/")
    assert norm.endswith("rules/crypto")
    assert os.path.isdir(cfg)
    assert any(f.endswith(".yaml") for f in os.listdir(cfg))
    assert argv[-2] == "--" and argv[-1] == str(tmp_path)
    assert not any(a.startswith("p/") for a in argv)


def test_source_scanner_names_no_registry_ruleset():
    from pathlib import Path
    import quirk.scanner.source_scanner as mod
    text = Path(mod.__file__).read_text(encoding="utf-8")
    assert "p/cryptography" not in text
    assert '"p/' not in text
