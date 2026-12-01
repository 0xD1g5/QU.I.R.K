"""Tests for quirk/util/subprocess_input.py — subprocess input validators (Phase 57 / CR-02, CR-03).

Covers:
  validate_repo_path:
    - Existing directory → ok=True
    - Shell metacharacters → shell_metachar
    - Path traversal ('..') → path_traversal
    - Non-existent path → nonexistent_path
    - Leading dash → leading_dash
    - Empty string → path_traversal (first check: '..' in "" is False, "" == "" is True)

  validate_image_ref:
    - Legitimate OCI refs → ok=True
    - dir:/ prefix → invalid_image_ref
    - file:// prefix → invalid_image_ref
    - Leading dash → leading_dash
    - Shell metacharacters → shell_metachar
    - Empty string → invalid_image_ref

  Both helpers:
    - Return ValidationResult instance
    - redacted_preview <= 32 chars, no control chars
"""
import pytest

from quirk.util.subprocess_input import (
    validate_repo_path,
    validate_image_ref,
    ValidationResult,
    RC_SHELL_METACHAR,
    RC_PATH_TRAVERSAL,
    RC_NONEXISTENT_PATH,
    RC_INVALID_IMAGE_REF,
    RC_LEADING_DASH,
    RC_IMAGE_REF_NOT_PLAIN,
    RC_PATH_SHAPED_REF,  # Phase 123 SSRF-03 — does not exist yet; import fails until Plan 02
)


# ---------------------------------------------------------------------------
# validate_repo_path — parametrized behaviour
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("path,expected_ok,expected_reason", [
    # Shell metacharacters
    ("/path/with spaces and; rm -rf", False, RC_SHELL_METACHAR),
    ("/tmp/pipe|attack", False, RC_SHELL_METACHAR),
    ("/tmp/amp&attack", False, RC_SHELL_METACHAR),
    ("/tmp/dollar$HOME", False, RC_SHELL_METACHAR),
    ("/tmp/backtick`whoami`", False, RC_SHELL_METACHAR),
    # Path traversal
    ("../../etc/passwd", False, RC_PATH_TRAVERSAL),
    ("../something", False, RC_PATH_TRAVERSAL),
    # Empty string — path_traversal (p == "" check)
    ("", False, RC_PATH_TRAVERSAL),
    # Non-existent path (no metachar, no traversal, not leading dash, just missing)
    ("/nonexistent/xyz123abc987", False, RC_NONEXISTENT_PATH),
    # Leading dash
    ("-config=evil", False, RC_LEADING_DASH),
], ids=[
    "metachar_semicolon_space",
    "metachar_pipe",
    "metachar_amp",
    "metachar_dollar",
    "metachar_backtick",
    "traversal_dotdot_relative",
    "traversal_single_dotdot",
    "empty_string",
    "nonexistent_path",
    "leading_dash",
])
def test_validate_repo_path_rejected(path, expected_ok, expected_reason):
    result = validate_repo_path(path)
    assert result.ok == expected_ok
    assert result.reason == expected_reason
    assert len(result.redacted_preview) <= 32
    for ch in result.redacted_preview:
        assert ord(ch) >= 0x20, f"Control char 0x{ord(ch):02x} in preview"


def test_validate_repo_path_existing_dir(tmp_path):
    """An existing directory with no metacharacters should be accepted."""
    result = validate_repo_path(str(tmp_path))
    assert result.ok is True
    assert result.reason == ""
    assert result.redacted_preview == ""


# ---------------------------------------------------------------------------
# validate_image_ref — parametrized behaviour
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("ref,expected_ok,expected_reason", [
    # Valid OCI-style refs
    ("registry.example.com/myimage:1.2.3", True, ""),
    ("alpine:latest", True, ""),
    ("ghcr.io/org/repo:sha-abc123", True, ""),
    ("docker.io/library/nginx@sha256:abc123", True, ""),
    # dir:/ prefix
    ("dir:/", False, RC_INVALID_IMAGE_REF),
    # file:// prefix
    ("file:///etc/passwd", False, RC_INVALID_IMAGE_REF),
    # Leading dash
    ("-q --output=evil", False, RC_LEADING_DASH),
    # Shell metacharacters
    ("alpine; rm -rf /", False, RC_SHELL_METACHAR),
    ("alpine`whoami`", False, RC_SHELL_METACHAR),
    # Empty string
    ("", False, RC_INVALID_IMAGE_REF),
    # Phase 123 SSRF-03: path-shaped refs must be rejected (RED until Plan 02)
    ("etc/passwd", False, RC_PATH_SHAPED_REF),
    ("home/user/.ssh/id_rsa", False, RC_PATH_SHAPED_REF),
    ("tmp/evil", False, RC_PATH_SHAPED_REF),
    # Phase 123: valid refs with registry authority still pass
    ("registry.io/img:latest", True, ""),
    ("localhost/img:tag", True, ""),
    ("localhost:5000/img", True, ""),
    ("docker.io/library/nginx", True, ""),
    # source-scheme prefixes listed by syft's help text
    ("oci-archive:/x.tar", False, RC_INVALID_IMAGE_REF),
    ("oci-dir:/x", False, RC_INVALID_IMAGE_REF),
    ("singularity:/x.sif", False, RC_INVALID_IMAGE_REF),
    ("docker:alpine", False, RC_INVALID_IMAGE_REF),
    ("containerd:alpine", False, RC_INVALID_IMAGE_REF),
    ("snap:x", False, RC_INVALID_IMAGE_REF),
    ("image:a.example/x", False, RC_INVALID_IMAGE_REF),
    ("IMAGE:a.example/x", False, RC_INVALID_IMAGE_REF),
    ("Image:a.example/x", False, RC_INVALID_IMAGE_REF),
    # prefixes are matched in any letter case
    ("DIR:/x", False, RC_INVALID_IMAGE_REF),
    ("Dir:/x", False, RC_INVALID_IMAGE_REF),
    ("File:/x", False, RC_INVALID_IMAGE_REF),
    ("OCI-ARCHIVE:/x.tar", False, RC_INVALID_IMAGE_REF),
    ("Docker:alpine", False, RC_INVALID_IMAGE_REF),
    # registry-type scheme words before an explicit registry are not plain references
    ("registry:a.example/x", False, RC_IMAGE_REF_NOT_PLAIN),
    ("oci-model-registry:ai/llama", False, RC_IMAGE_REF_NOT_PLAIN),
    # added refused schemes, not-plain forms and plain controls
    ("local-file:x.tar", False, RC_INVALID_IMAGE_REF),
    ("LOCAL-FILE:x.tar", False, RC_INVALID_IMAGE_REF),
    ("Local-File:x.tar", False, RC_INVALID_IMAGE_REF),
    ("local-directory:d", False, RC_INVALID_IMAGE_REF),
    ("LOCAL-DIRECTORY:d", False, RC_INVALID_IMAGE_REF),
    ("Local-Directory:d", False, RC_INVALID_IMAGE_REF),
    ("daemon:alpine", False, RC_INVALID_IMAGE_REF),
    ("DAEMON:alpine", False, RC_INVALID_IMAGE_REF),
    ("Daemon:alpine", False, RC_INVALID_IMAGE_REF),
    ("pull:alpine", False, RC_INVALID_IMAGE_REF),
    ("PULL:alpine", False, RC_INVALID_IMAGE_REF),
    ("Pull:alpine", False, RC_INVALID_IMAGE_REF),
    ("containers-storage:alpine", False, RC_INVALID_IMAGE_REF),
    ("CONTAINERS-STORAGE:alpine", False, RC_INVALID_IMAGE_REF),
    ("Containers-Storage:alpine", False, RC_INVALID_IMAGE_REF),
    ("registry:a.example/x", False, RC_IMAGE_REF_NOT_PLAIN),
    ("REGISTRY:a.example/x", False, RC_IMAGE_REF_NOT_PLAIN),
    ("Registry:a.example/x", False, RC_IMAGE_REF_NOT_PLAIN),
    ("oci-registry:a.example/x", False, RC_IMAGE_REF_NOT_PLAIN),
    ("OCI-REGISTRY:a.example/x", False, RC_IMAGE_REF_NOT_PLAIN),
    ("Oci-Registry:a.example/x", False, RC_IMAGE_REF_NOT_PLAIN),
    ("oci-model:a.example/x", False, RC_IMAGE_REF_NOT_PLAIN),
    ("OCI-MODEL:a.example/x", False, RC_IMAGE_REF_NOT_PLAIN),
    ("Oci-Model:a.example/x", False, RC_IMAGE_REF_NOT_PLAIN),
    ("oci-model-registry:a.example/x", False, RC_IMAGE_REF_NOT_PLAIN),
    ("OCI-MODEL-REGISTRY:a.example/x", False, RC_IMAGE_REF_NOT_PLAIN),
    ("Oci-Model-Registry:a.example/x", False, RC_IMAGE_REF_NOT_PLAIN),
    ("registry:2", True, ""),
    ("oci-registry:alpine", True, ""),
    ("oci-model:alpine", True, ""),
    ("oci-model-registry:alpine", True, ""),
    ("foo:a.example/x", False, RC_IMAGE_REF_NOT_PLAIN),
    ("a.example:5000:6000/x", False, RC_IMAGE_REF_NOT_PLAIN),
    ("registry:5000/x", True, ""),
    ("Registry:5000/x", True, ""),
    ("a.example:5000/x", True, ""),
    ("regs.example:/app", True, ""),
    ("docker.io/library/registry:2", True, ""),
    ("a.example/x@sha256:abababababababababababababababababababababababababababababababab", True, ""),
], ids=[
    "valid_registry_tag",
    "valid_alpine",
    "valid_ghcr_sha",
    "valid_digest",
    "dir_prefix",
    "file_prefix",
    "leading_dash",
    "metachar_semicolon",
    "metachar_backtick",
    "empty_string",
    "path_shaped_etc_passwd",
    "path_shaped_home",
    "path_shaped_tmp",
    "valid_registry_io",
    "valid_localhost_img",
    "valid_localhost_port",
    "valid_dockerio_library",
    "oci_archive_prefix",
    "oci_dir_prefix",
    "singularity_prefix",
    "docker_prefix",
    "containerd_prefix",
    "snap_prefix",
    "image_scheme",
    "image_scheme_upper",
    "image_scheme_title",
    "dir_prefix_upper",
    "dir_prefix_mixed",
    "file_prefix_mixed",
    "oci_archive_prefix_upper",
    "docker_prefix_mixed",
    "registry_prefix_not_plain",
    "model_registry_prefix_not_plain",
    "added_scheme_1_lower",
    "added_scheme_1_upper",
    "added_scheme_1_title",
    "added_scheme_2_lower",
    "added_scheme_2_upper",
    "added_scheme_2_title",
    "added_scheme_3_lower",
    "added_scheme_3_upper",
    "added_scheme_3_title",
    "added_scheme_4_lower",
    "added_scheme_4_upper",
    "added_scheme_4_title",
    "storage_scheme_lower",
    "storage_scheme_upper",
    "storage_scheme_title",
    "not_plain_scheme_1_lower",
    "not_plain_scheme_1_upper",
    "not_plain_scheme_1_title",
    "not_plain_scheme_2_lower",
    "not_plain_scheme_2_upper",
    "not_plain_scheme_2_title",
    "not_plain_scheme_3_lower",
    "not_plain_scheme_3_upper",
    "not_plain_scheme_3_title",
    "not_plain_scheme_4_lower",
    "not_plain_scheme_4_upper",
    "not_plain_scheme_4_title",
    "plain_scheme_word_tag_1",
    "plain_scheme_word_tag_2",
    "plain_scheme_word_tag_3",
    "plain_scheme_word_tag_4",
    "not_plain_port_1",
    "not_plain_port_2",
    "plain_scheme_word_host_port_1",
    "plain_scheme_word_host_port_2",
    "plain_host_port",
    "plain_empty_port",
    "plain_library_path",
    "plain_digest_ref",
])
def test_validate_image_ref(ref, expected_ok, expected_reason):
    result = validate_image_ref(ref)
    assert result.ok == expected_ok
    assert result.reason == expected_reason
    if not expected_ok:
        assert len(result.redacted_preview) <= 32
        for ch in result.redacted_preview:
            assert ord(ch) >= 0x20, f"Control char 0x{ord(ch):02x} in preview"


def test_source_scheme_prefixes_are_stored_lowercase():
    from quirk.util import subprocess_input

    assert subprocess_input._LOCAL_REF_PREFIXES
    for prefix in subprocess_input._LOCAL_REF_PREFIXES:
        assert prefix == prefix.lower(), prefix


def test_source_scheme_prefix_count_and_storage_selector():
    from quirk.util import subprocess_input

    assert "containers-storage:" in subprocess_input._LOCAL_REF_PREFIXES
    assert len(subprocess_input._LOCAL_REF_PREFIXES) == 18


# ---------------------------------------------------------------------------
# redacted_preview quality
# ---------------------------------------------------------------------------

def test_redacted_preview_max_length_repo_path():
    """redacted_preview must not exceed 32 chars even for 200-char attack inputs."""
    long_input = "/tmp/../" + "a" * 200
    result = validate_repo_path(long_input)
    assert not result.ok
    assert len(result.redacted_preview) <= 32


def test_redacted_preview_control_char_stripping():
    """Control characters in input are stripped from redacted_preview."""
    ref_with_ctrl = "dir:/\x00\x01\x07evil"
    result = validate_image_ref(ref_with_ctrl)
    assert not result.ok
    for ch in result.redacted_preview:
        assert ord(ch) >= 0x20, f"Control char 0x{ord(ch):02x} in preview"


# ---------------------------------------------------------------------------
# Type assertions
# ---------------------------------------------------------------------------

def test_validate_repo_path_returns_validation_result(tmp_path):
    """validate_repo_path must return a ValidationResult instance."""
    result = validate_repo_path(str(tmp_path))
    assert isinstance(result, ValidationResult)


def test_validate_image_ref_returns_validation_result():
    """validate_image_ref must return a ValidationResult instance."""
    result = validate_image_ref("alpine:latest")
    assert isinstance(result, ValidationResult)


# ---------------------------------------------------------------------------
# Review GAP4: a refused image reference must not echo registry credentials.
# ---------------------------------------------------------------------------

_DIGEST64 = "ab" * 32


@pytest.mark.parametrize("ref", [
    "user:hunter2@registry.example.com/img:1",
    "USER:hunter2@registry.example.com/img:1",
    "user@a.example/x",
    "user@a.example:443/x",
    "USER@A.EXAMPLE/x",
    "hunter2@a.example/x",
    "user:hunter2@a.example:443/x",
    "user:hunter2@host",
    "user@host",
])
def test_image_ref_with_user_part_is_not_plain(ref):
    res = validate_image_ref(ref)
    assert not res.ok and res.reason == RC_IMAGE_REF_NOT_PLAIN, res
    assert "hunter2" not in res.redacted_preview, res
    assert "user" not in res.redacted_preview.lower(), res
    assert "@" not in res.redacted_preview, res


@pytest.mark.parametrize("ref,reason", [
    ("user:hunter2@a.example/x;y", RC_SHELL_METACHAR),
    ("-user:hunter2@a.example/x", RC_LEADING_DASH),
    ("dir:user:hunter2@a.example/x", RC_INVALID_IMAGE_REF),
    ("user:hunter2@a.example/x y", RC_SHELL_METACHAR),
    ("user:hunter2@a.example/x#", RC_INVALID_IMAGE_REF),
])
def test_every_refusal_branch_drops_the_user_part(ref, reason):
    res = validate_image_ref(ref)
    assert not res.ok and res.reason == reason, res
    assert "hunter2" not in res.redacted_preview, res


def test_refusal_preview_keeps_a_digest():
    res = validate_image_ref("a.ex/x@sha256:abcdef;")
    assert not res.ok and res.reason == RC_SHELL_METACHAR, res
    assert "@sha256:abcdef" in res.redacted_preview, res


def test_refusal_preview_keeps_a_digest_after_a_user_part():
    res = validate_image_ref("user:hunter2@a.ex/x@sha256:abcdef;")
    assert not res.ok, res
    assert "hunter2" not in res.redacted_preview, res
    assert "@sha256:abcdef" in res.redacted_preview, res


@pytest.mark.parametrize("ref", [
    f"a.example/x@sha256:{_DIGEST64}",
    f"a.example:5000/x:1@sha256:{_DIGEST64}",
    f"docker.io/library/nginx@sha256:{_DIGEST64}",
    "nginx@sha256:abc123",
])
def test_digest_references_stay_accepted(ref):
    assert validate_image_ref(ref).ok, ref


def test_a_redaction_helper_is_exported():
    import quirk.util.subprocess_input as mod

    assert hasattr(mod, "redact_image_ref_userinfo")
    redact = mod.redact_image_ref_userinfo
    assert redact("user:hunter2@a.example/x") == "a.example/x"
    assert redact(f"a.example/x@sha256:{_DIGEST64}") == f"a.example/x@sha256:{_DIGEST64}"
    assert redact("alpine:latest") == "alpine:latest"


@pytest.mark.parametrize("ref", [
    "user:hunter2@sha256:5000/img",
    "user:hunter2@sha512:5000/img:1",
])
def test_redaction_covers_registry_host_variant_b(ref):
    res = validate_image_ref(ref)
    assert not res.ok, res
    assert "hunter2" not in res.redacted_preview, res


def test_redaction_helper_covers_registry_host_variant_b():
    from quirk.util.subprocess_input import redact_image_ref_userinfo

    assert redact_image_ref_userinfo("user:hunter2@sha256:5000/img") == "sha256:5000/img"


@pytest.mark.parametrize("ref,expected", [
    ("u:hunter2/w@sha256:5000/img", "sha256:5000/img"),
    ("u:hunter2/w@sha512:5000/img:1", "sha512:5000/img:1"),
    (f"u:hunter2/w@a.ex/x@sha256:{_DIGEST64}", f"a.ex/x@sha256:{_DIGEST64}"),
])
def test_redaction_when_the_user_part_holds_a_slash(ref, expected):
    from quirk.util.subprocess_input import redact_image_ref_userinfo

    assert redact_image_ref_userinfo(ref) == expected
    res = validate_image_ref(ref)
    assert "hunter2" not in res.redacted_preview, res


@pytest.mark.parametrize("raw", [
    "https://example.invalid/org/repo.git",
    "http://127.0.0.1:20006/x/y",
    "ssh://git@example.invalid/x.git",
    "git://example.invalid/x",
    "git+ssh://example.invalid/x",
    "file:///tmp/x",
    "git@example.invalid:org/repo.git",
    "deploy@build-host:src/app",
])
def test_repo_path_url_forms_are_refused(raw):
    r = validate_repo_path(raw)
    assert r.ok is False
    assert r.reason == "url_not_supported"
    assert r.redacted_preview == "<url>"


@pytest.mark.parametrize("raw", ["C:/repo", "/tmp/x@y:z", "./a@b", "src"])
def test_repo_path_local_shapes_are_not_urls(raw):
    assert validate_repo_path(raw).reason != "url_not_supported"


def test_repo_path_leading_dash_precedes_url_check():
    assert validate_repo_path("--config=https://evil/rules.yml").reason == "leading_dash"
