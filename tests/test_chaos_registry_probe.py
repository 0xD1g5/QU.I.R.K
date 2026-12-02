"""Phase 220 D-04: unit tests for the checkable registry-refusal skip condition.

No Docker, no network, no pytest.skip in this module — see
tests/chaos_registry_probe.py's module docstring for why that matters to
tests/test_skip_registry.py's AST walker.
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path
from types import SimpleNamespace

from tests.chaos_registry_probe import (
    CONTROL_IMAGES,
    RegistryRefusal,
    classify_registry_refusal,
    control_probe,
    should_skip,
    skip_reason,
)

# Verbatim-ish refusal text from the todo
# (.planning/todos/pending/260930-minio-images-withdrawn-from-quay-chaos-lab-cannot-pull-in-ci.md),
# reproduced as the first real-world fixture.
TODO_GHCR_STDERR = (
    "Pulling minio (ghcr.io/0xd1g5/minio:RELEASE.2025-09-07T16-13-09Z)...\n"
    "Error response from daemon: unauthorized: access to the requested "
    "resource is not authorized\n"
)


def test_classify_unauthorized_recovers_image_and_registry() -> None:
    refusal = classify_registry_refusal(TODO_GHCR_STDERR)
    assert refusal is not None
    assert refusal.image == "ghcr.io/0xd1g5/minio:RELEASE.2025-09-07T16-13-09Z"
    assert refusal.registry == "ghcr.io"
    assert refusal.kind == "unauthorized"


def test_classify_docker_hub_denied() -> None:
    output = (
        "Pulling minio (minio/minio:RELEASE.2025-09-07T16-13-09Z)...\n"
        "pull access denied for minio/minio, repository does not exist or "
        "may require 'docker login'\n"
    )
    refusal = classify_registry_refusal(output)
    assert refusal is not None
    assert refusal.registry == "docker.io"
    assert refusal.kind == "denied"
    assert refusal.image.startswith("minio/minio")


def test_classify_manifest_unknown() -> None:
    output = (
        "Pulling mc (ghcr.io/0xd1g5/mc:RELEASE.2024-11-21T17-21-54Z)...\n"
        "manifest unknown: not found: manifest unknown\n"
    )
    refusal = classify_registry_refusal(output)
    assert refusal is not None
    assert refusal.kind == "not_found"
    assert refusal.registry == "ghcr.io"


def test_classify_generic_failure_returns_none() -> None:
    assert classify_registry_refusal("Error: port is already allocated\n") is None
    assert classify_registry_refusal("exit code 1\n") is None
    assert (
        classify_registry_refusal(
            "healthcheck for container XYZ timed out after 60s\n"
        )
        is None
    )


def test_classify_refusal_keyword_without_image_returns_none() -> None:
    # "unauthorized" appears, but no image ref is recoverable from this text.
    assert classify_registry_refusal("unauthorized\n") is None


def _fake_opener(token_payload: dict, status: int):
    class _Resp:
        def __init__(self, body: bytes, status: int):
            self._body = body
            self.status = status

        def read(self) -> bytes:
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    calls = {"n": 0}

    def opener(req, timeout=10):
        calls["n"] += 1
        if calls["n"] == 1:
            # token exchange
            return _Resp(json.dumps(token_payload).encode(), 200)
        # manifest fetch
        return _Resp(b"{}", status)

    return opener, calls


def test_control_probe_returns_200_on_success() -> None:
    opener, calls = _fake_opener({"token": "abc"}, 200)
    ref, status = control_probe("ghcr.io", opener=opener)
    assert ref == CONTROL_IMAGES["ghcr.io"]
    assert status == 200
    assert calls["n"] == 2


def test_control_probe_returns_non_200_status() -> None:
    opener, _ = _fake_opener({"token": "abc"}, 404)
    ref, status = control_probe("ghcr.io", opener=opener)
    assert status == 404


def test_control_probe_network_exception_returns_none_status() -> None:
    def opener(req, timeout=10):
        raise OSError("network unreachable")

    ref, status = control_probe("ghcr.io", opener=opener)
    assert ref == CONTROL_IMAGES["ghcr.io"]
    assert status is None


def test_control_probe_uses_registry_specific_auth_realm() -> None:
    """Regression: quay.io's Bearer realm is .../v2/auth, not .../token.

    A naive f"https://{registry}/token" guess returns 404 on quay.io and
    silently makes every quay.io control probe status None forever (no
    skip would ever fire for the registry this project actually hits) --
    caught live 2026-09-30 running this against the real refused MinIO
    image, not by inference from the ghcr.io interfaces example.
    """
    seen_urls: list[str] = []

    def opener(req, timeout=10):
        seen_urls.append(req.full_url)
        if len(seen_urls) == 1:

            class _TokenResp:
                def read(self):
                    return json.dumps({"token": "x"}).encode()

                def __enter__(self):
                    return self

                def __exit__(self, *exc):
                    return False

            return _TokenResp()

        class _ManifestResp:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        return _ManifestResp()

    control_probe("quay.io", opener=opener)
    assert seen_urls[0].startswith("https://quay.io/v2/auth?")
    assert seen_urls[1].startswith("https://quay.io/v2/prometheus/node-exporter/manifests/")


def test_control_probe_unknown_registry_returns_none_none() -> None:
    def opener(req, timeout=10):  # pragma: no cover - must never be called
        raise AssertionError("opener should not be invoked for unknown registry")

    ref, status = control_probe("example.invalid", opener=opener)
    assert ref is None
    assert status is None


def test_should_skip_true_only_when_refusal_and_control_200() -> None:
    refusal = RegistryRefusal(image="ghcr.io/0xd1g5/minio:tag", registry="ghcr.io", kind="unauthorized")
    assert should_skip(refusal, (CONTROL_IMAGES["ghcr.io"], 200)) is True


def test_should_skip_false_when_control_not_200() -> None:
    refusal = RegistryRefusal(image="ghcr.io/0xd1g5/minio:tag", registry="ghcr.io", kind="unauthorized")
    assert should_skip(refusal, (CONTROL_IMAGES["ghcr.io"], 503)) is False
    assert should_skip(refusal, (CONTROL_IMAGES["ghcr.io"], None)) is False


def test_should_skip_false_when_refusal_is_none() -> None:
    assert should_skip(None, (CONTROL_IMAGES["ghcr.io"], 200)) is False


def test_skip_reason_names_image_registry_control_and_status() -> None:
    refusal = RegistryRefusal(image="ghcr.io/0xd1g5/minio:tag", registry="ghcr.io", kind="unauthorized")
    reason = skip_reason(refusal, (CONTROL_IMAGES["ghcr.io"], 200))
    assert "ghcr.io/0xd1g5/minio:tag" in reason
    assert "ghcr.io" in reason
    assert CONTROL_IMAGES["ghcr.io"] in reason
    assert "200" in reason
    assert "unauthorized" in reason


# ---------------------------------------------------------------------------
# Phase 245 SUITE-04 (D-09..D-13): first-up infra-failure classifier, the
# one-retry policy, and the AST guard that keeps the second `up` a hard
# assertion. Fixtures under tests/fixtures/chaos_infra/ are real CI log
# excerpts (PR #95, PR #97 x2, PR #109) plus one locally recorded near-miss
# (a misspelled package on a healthy mirror). New names are imported inside
# each node so the Phase 220 nodes above keep running on their own.
# ---------------------------------------------------------------------------

_TESTS_DIR = Path(__file__).resolve().parent
_INFRA_FIXTURES = _TESTS_DIR / "fixtures" / "chaos_infra"
_APT_LINE_START = re.compile(r"^(?:#\d+ )?(?:[\d.]+ )?W: Failed to fetch ")

THROTTLE_TEXT = (
    " ae4ce04d0e1c Downloading 28.23MB\n"
    "error from registry: retry-after: 245.332µs, allowed: 44000/minute\n"
)
APT_TEXT = (
    "#8 61.41 W: Failed to fetch http://archive.ubuntu.com/ubuntu/dists/"
    "bionic/InRelease  Could not connect to archive.ubuntu.com:80 "
    "(91.189.91.82), connection timed out\n"
    "#8 61.42 E: Unable to locate package openssh-server\n"
)
PORT_TEXT = (
    "Error response from daemon: failed to set up container networking: "
    "driver failed programming external connectivity on endpoint "
    "chaoslab-smime-openldap-1 (8a9e): failed to bind host port "
    "0.0.0.0:38900/tcp: address already in use\n"
)
GENERIC_TEXT = "service x exited with code 2\nsomething else went wrong\n"


def _fixture(name: str) -> str:
    return (_INFRA_FIXTURES / name).read_text(encoding="utf-8")


def _proc(returncode: int, stdout: str = "", stderr: str = ""):
    return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)


class _Recorder:
    """Fake up/down/sleep callables that record their call order."""

    def __init__(self, retry_result) -> None:
        self.calls: list[tuple] = []
        self._retry_result = retry_result

    def up(self):
        self.calls.append(("up",))
        return self._retry_result

    def down(self) -> None:
        self.calls.append(("down",))

    def sleep(self, seconds) -> None:
        self.calls.append(("sleep", seconds))


def _run_policy(first, retry, *, wait_s: int = 7):
    from tests.chaos_registry_probe import first_up_with_infra_retry

    rec = _Recorder(retry)
    outcome = first_up_with_infra_retry(
        first, up=rec.up, down=rec.down, sleep=rec.sleep, wait_s=wait_s
    )
    return outcome, rec


# --- classifier against the recorded fixtures ------------------------------


def test_classify_registry_throttle_fixture() -> None:
    from tests.chaos_registry_probe import classify_infra_failure

    found = classify_infra_failure(
        _fixture("registry_throttle_pr95_46320741596_a1.txt")
    )
    assert found is not None
    assert found.kind == "registry_throttle"
    assert found.skippable is True
    assert "allowed: 44000/minute" in found.line


def test_classify_apt_outage_bionic_fixture() -> None:
    from tests.chaos_registry_probe import classify_infra_failure

    found = classify_infra_failure(
        _fixture("apt_outage_bionic_pr97_46419271866_a1.txt")
    )
    assert found is not None
    assert found.kind == "apt_mirror_outage"
    assert found.skippable is True
    assert _APT_LINE_START.match(found.line), found.line


def test_classify_apt_outage_jammy_fixture() -> None:
    from tests.chaos_registry_probe import classify_infra_failure

    found = classify_infra_failure(
        _fixture("apt_outage_jammy_pr97_46419271866_a2.txt")
    )
    assert found is not None
    assert found.kind == "apt_mirror_outage"
    assert found.skippable is True
    assert _APT_LINE_START.match(found.line), found.line


def test_classify_port_bind_fixture() -> None:
    from tests.chaos_registry_probe import classify_infra_failure

    found = classify_infra_failure(
        _fixture("port_bind_pr109_46816757417_a1.txt")
    )
    assert found is not None
    assert found.kind == "port_bind"
    assert found.skippable is False
    assert "address already in use" in found.line


def test_near_miss_fixture_is_not_classified() -> None:
    from tests.chaos_registry_probe import classify_infra_failure

    text = _fixture("apt_near_miss_local_typo.txt")
    # The near-miss shares the apt failure tail with the real outages.
    assert "Unable to locate package" in text
    assert "exit code: 100" in text
    assert classify_infra_failure(text) is None


def test_apt_404_is_not_an_outage() -> None:
    from tests.chaos_registry_probe import classify_infra_failure

    text = (
        "#8 3.1 W: Failed to fetch http://archive.ubuntu.com/ubuntu/dists/"
        "xenial/InRelease  404  Not Found [IP: 1.2.3.4 80]\n"
        "#8 3.2 E: Unable to locate package x\n"
    )
    assert classify_infra_failure(text) is None


def test_generic_failure_is_not_classified() -> None:
    from tests.chaos_registry_probe import classify_infra_failure

    assert classify_infra_failure(GENERIC_TEXT) is None
    assert classify_infra_failure("") is None


def test_port_bind_wins_over_throttle() -> None:
    from tests.chaos_registry_probe import classify_infra_failure

    # Throttle first in the text: the port bind must still win (fail-closed).
    found = classify_infra_failure(THROTTLE_TEXT + APT_TEXT + PORT_TEXT)
    assert found is not None
    assert found.kind == "port_bind"
    assert found.skippable is False


def test_port_is_already_allocated_is_port_bind() -> None:
    from tests.chaos_registry_probe import classify_infra_failure

    found = classify_infra_failure(
        "Error response from daemon: Bind for 0.0.0.0:3890 failed: "
        "port is already allocated\n"
    )
    assert found is not None
    assert found.kind == "port_bind"
    assert found.skippable is False


def test_toomanyrequests_is_registry_throttle() -> None:
    from tests.chaos_registry_probe import classify_infra_failure

    found = classify_infra_failure(
        "Error response from daemon: toomanyrequests: You have reached your "
        "unauthenticated pull rate limit.\n"
    )
    assert found is not None
    assert found.kind == "registry_throttle"
    assert found.skippable is True


def test_matched_line_is_truncated() -> None:
    from tests.chaos_registry_probe import INFRA_LINE_CAP, classify_infra_failure

    long_line = (
        "#8 61.41 W: Failed to fetch http://archive.ubuntu.com/ubuntu/dists/"
        "bionic/InRelease  "
        + "Could not connect to archive.ubuntu.com:80 (91.189.91.82), "
        "connection timed out " * 10
    )
    assert len(long_line) > INFRA_LINE_CAP
    found = classify_infra_failure(long_line + "\n")
    assert found is not None
    assert len(found.line) == INFRA_LINE_CAP
    assert found.line.endswith("...")

    short = classify_infra_failure(THROTTLE_TEXT)
    assert short is not None
    assert short.line == (
        "error from registry: retry-after: 245.332µs, allowed: 44000/minute"
    )


# --- the one-retry policy (fake callables, no Docker) ---------------------


def test_policy_unclassified_first_fails_without_any_call() -> None:
    outcome, rec = _run_policy(_proc(1, GENERIC_TEXT), _proc(0))
    assert outcome.action == "fail"
    assert rec.calls == []


def test_policy_retry_runs_down_sleep_up_in_order() -> None:
    outcome, rec = _run_policy(_proc(1, THROTTLE_TEXT), _proc(0), wait_s=7)
    assert rec.calls == [("down",), ("sleep", 7), ("up",)]
    assert outcome.action == "proceed"


def test_policy_default_wait_is_25_seconds() -> None:
    from tests.chaos_registry_probe import first_up_with_infra_retry

    rec = _Recorder(_proc(0))
    first_up_with_infra_retry(
        _proc(1, "", THROTTLE_TEXT), up=rec.up, down=rec.down, sleep=rec.sleep
    )
    assert ("sleep", 25) in rec.calls


def test_policy_infra_then_success_proceeds_with_retry_result() -> None:
    retry = _proc(0, "all up")
    outcome, _ = _run_policy(_proc(1, THROTTLE_TEXT), retry)
    assert outcome.action == "proceed"
    assert outcome.result is retry


def test_policy_throttle_then_apt_outage_skips_naming_both() -> None:
    outcome, rec = _run_policy(_proc(1, THROTTLE_TEXT), _proc(1, "", APT_TEXT))
    assert outcome.action == "skip"
    assert "registry_throttle" in outcome.reason
    assert "apt_mirror_outage" in outcome.reason
    assert "W: Failed to fetch http://archive.ubuntu.com" in outcome.reason
    assert "261108" in outcome.reason
    assert len([c for c in rec.calls if c == ("up",)]) == 1


def test_policy_apt_then_apt_skips() -> None:
    outcome, _ = _run_policy(_proc(1, APT_TEXT), _proc(1, APT_TEXT))
    assert outcome.action == "skip"
    assert "apt_mirror_outage" in outcome.reason


def test_policy_skippable_then_unclassified_fails() -> None:
    outcome, rec = _run_policy(_proc(1, THROTTLE_TEXT), _proc(1, GENERIC_TEXT))
    assert outcome.action == "fail"
    assert rec.calls == [("down",), ("sleep", 7), ("up",)]


def test_policy_skippable_then_port_bind_fails() -> None:
    outcome, _ = _run_policy(_proc(1, APT_TEXT), _proc(1, PORT_TEXT))
    assert outcome.action == "fail"
    assert "port_bind" in outcome.reason


def test_policy_port_bind_then_port_bind_fails() -> None:
    outcome, rec = _run_policy(_proc(1, PORT_TEXT), _proc(1, PORT_TEXT))
    assert outcome.action == "fail"
    assert rec.calls == [("down",), ("sleep", 7), ("up",)]


def test_policy_port_bind_then_throttle_fails() -> None:
    # D-12: a retry that failed on a pull never re-tested the port.
    outcome, _ = _run_policy(_proc(1, PORT_TEXT), _proc(1, THROTTLE_TEXT))
    assert outcome.action == "fail"


def test_policy_port_bind_then_apt_outage_fails() -> None:
    outcome, _ = _run_policy(_proc(1, PORT_TEXT), _proc(1, APT_TEXT))
    assert outcome.action == "fail"


def test_policy_port_bind_then_success_proceeds() -> None:
    retry = _proc(0)
    outcome, _ = _run_policy(_proc(1, PORT_TEXT), retry)
    assert outcome.action == "proceed"
    assert outcome.result is retry


def test_policy_fail_after_retry_carries_retry_result() -> None:
    retry = _proc(1, GENERIC_TEXT)
    outcome, _ = _run_policy(_proc(1, THROTTLE_TEXT), retry)
    assert outcome.action == "fail"
    assert outcome.result is retry


# --- AST guards ------------------------------------------------------------

_FORBIDDEN_AFTER_SECOND_UP = {
    "classify_infra_failure",
    "first_up_with_infra_retry",
    "classify_registry_refusal",
    "control_probe",
    "should_skip",
    "skip_reason",
    "pytest.skip",
}


def _call_name(call: ast.Call) -> str:
    func = call.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        if isinstance(func.value, ast.Name):
            return f"{func.value.id}.{func.attr}"
        return func.attr
    return ""


def _idempotency_test_fn() -> ast.FunctionDef:
    tree = ast.parse(
        (_TESTS_DIR / "test_chaos_lab_idempotency.py").read_text(encoding="utf-8")
    )
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.FunctionDef)
            and node.name == "test_profile_re_up_is_idempotent"
        ):
            return node
    raise AssertionError("test_profile_re_up_is_idempotent not found")


def _second_up_line(fn: ast.FunctionDef) -> int:
    for node in ast.walk(fn):
        if (
            isinstance(node, ast.Assign)
            and any(isinstance(t, ast.Name) and t.id == "r2" for t in node.targets)
            and isinstance(node.value, ast.Call)
            and _call_name(node.value) == "_up"
        ):
            return node.lineno
    raise AssertionError("no `r2 = _up(...)` statement found")


def test_second_up_is_never_classified() -> None:
    fn = _idempotency_test_fn()
    r2_line = _second_up_line(fn)
    calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)]
    late = [
        (_call_name(c), c.lineno)
        for c in calls
        if c.lineno >= r2_line and _call_name(c) in _FORBIDDEN_AFTER_SECOND_UP
    ]
    assert late == [], f"classification/skip at or after the second up: {late}"
    policy_lines = [
        c.lineno for c in calls if _call_name(c) == "first_up_with_infra_retry"
    ]
    assert policy_lines, "the first-up retry policy is never called"
    assert all(line < r2_line for line in policy_lines)


def test_registry_refusal_check_still_runs_before_infra_policy() -> None:
    fn = _idempotency_test_fn()
    calls = [n for n in ast.walk(fn) if isinstance(n, ast.Call)]
    refusal = [c.lineno for c in calls if _call_name(c) == "classify_registry_refusal"]
    policy = [c.lineno for c in calls if _call_name(c) == "first_up_with_infra_retry"]
    assert refusal and policy
    assert max(refusal) < min(policy)


def test_helper_module_has_no_pytest_import_or_skip() -> None:
    tree = ast.parse(
        (_TESTS_DIR / "chaos_registry_probe.py").read_text(encoding="utf-8")
    )
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert all(a.name.split(".")[0] != "pytest" for a in node.names)
        if isinstance(node, ast.ImportFrom):
            assert (node.module or "").split(".")[0] != "pytest"
        if isinstance(node, ast.Call):
            assert not _call_name(node).endswith("skip"), ast.dump(node)
