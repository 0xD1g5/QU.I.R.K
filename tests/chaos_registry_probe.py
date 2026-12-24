"""Phase 220 D-04: pure registry-refusal classifier + anonymous control probe.

This module holds the CHECKABLE condition behind the one allowed skip in
``tests/test_chaos_lab_idempotency.py::test_profile_re_up_is_idempotent``: a
skip fires only when a `docker compose up` failure is BOTH (a) a registry
pull refusal that names a specific image, AND (b) accompanied by a
successful anonymous probe against a known-public repo on the SAME
registry — proving the registry itself is reachable and the refusal is
image-specific, not a network/registry-wide outage that would make the
"control" probe meaningless.

Deliberately stdlib-only (re, json, urllib.request, dataclasses) and
contains NO test-framework import and NO skip-marker call of any kind. This
is load bearing: ``tests/test_skip_registry.py``'s AST walker keys skips by
``(file, enclosing qualname)`` inside ``tests/*.py`` files that contain a
recognized skip construct. A helper module with none of those constructs
introduces no new registry key — the actual skip call lives inside
``test_profile_re_up_is_idempotent`` itself (Task 2), which is the only
qualname that needs one.

Phase 245 SUITE-04 (D-09..D-13) adds a second, independent classifier for
three first-`up` infra failures recorded in CI: a registry throttle (PR #95,
``error from registry: retry-after: ..., allowed: 44000/minute``), an apt
mirror outage (PR #97 twice, ``W: Failed to fetch <url>  <network error>``)
and a host port bind (PR #109, ``failed to bind host port ...: address
already in use``). ``first_up_with_infra_retry`` is a pure policy with
injected up/down/sleep callables: an infra failure gets one `down`, a wait
and one retried `up`; a second skippable failure returns a "skip" outcome
naming both classes. A port bind is retried but never skippable, and a
first-up port bind never ends in a skip whatever the retry's class (a retry
that failed on a pull or build never re-tested the port). The apt matcher
keys ONLY on ``W: Failed to fetch`` lines carrying a network error, never on
``E: Unable to locate package`` or ``exit code: 100``, which a misspelled
package on a healthy mirror also prints. The policy only ever covers the
FIRST `up`; the caller's second `up` stays a bare assertion, and the skip
call still lives in the test function. The Phase 220 D-04 functions below
are unchanged and are still checked first by the caller.
"""
from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

# Anonymous-pull control images, one known-public repo per registry this
# project's chaos lab currently pulls from. Verified live against the
# registry v2 API during Phase 220 research (2026-09-30):
#   ghcr.io/github/super-linter:v4.0.0  -> 200
#   quay.io/prometheus/node-exporter:latest -> 200
# docker.io's library/alpine:3.20 is the de-facto standard "is Docker Hub
# up" control and is included for completeness even though this project's
# chaos lab no longer pulls MinIO from Docker Hub.
CONTROL_IMAGES: dict[str, str] = {
    "ghcr.io": "github/super-linter:v4.0.0",
    "quay.io": "prometheus/node-exporter:latest",
    "docker.io": "library/alpine:3.20",
}

# Each registry's v2 Bearer auth realm + `service` parameter differs and is
# NOT reliably `https://<registry>/token` — e.g. quay.io's realm is
# `.../v2/auth`, not `.../token`, and Docker Hub's token host
# (auth.docker.io) differs from its pull host (registry-1.docker.io).
# Verified live 2026-09-30 by reading each registry's 401 `WWW-Authenticate`
# response to `GET https://<host>/v2/` — a Bug A/Bug B-class silent-wrong-
# value trap (see CLAUDE.md §GSD state.* Verb Integrity) caught here by
# actually exercising the quay.io leg against this project's own refused
# image, not by assuming the ghcr.io shape generalizes.
_REALM: dict[str, tuple[str, str]] = {
    "ghcr.io": ("https://ghcr.io/token", "ghcr.io"),
    "quay.io": ("https://quay.io/v2/auth", "quay.io"),
    "docker.io": ("https://auth.docker.io/token", "registry.docker.io"),
}
_MANIFEST_HOST: dict[str, str] = {
    "ghcr.io": "ghcr.io",
    "quay.io": "quay.io",
    "docker.io": "registry-1.docker.io",
}

_REFUSAL_KEYWORDS = re.compile(
    r"unauthorized|denied|not found|manifest unknown", re.IGNORECASE
)

# Matches an image reference appearing on the SAME line as a refusal, or on
# a preceding "Pulling <service> (<image>)..." / "pull access denied for
# <image>" style compose/docker line. Image refs look like
# [registry/]repo/path:tag or [registry/]name:tag (bare docker.io images
# have no registry segment, e.g. "minio/minio:RELEASE...").
_IMAGE_REF = re.compile(
    r"(?P<ref>(?:[a-zA-Z0-9.-]+\.[a-zA-Z0-9.-]+(?::\d+)?/)?"
    r"[a-zA-Z0-9][a-zA-Z0-9._/-]*:[a-zA-Z0-9._-]+)"
)

_PULLING_LINE = re.compile(r"Pulling\s+\S+\s+\((?P<ref>[^)]+)\)")
_DENIED_FOR = re.compile(r"(?:pull access )?denied for (?P<ref>\S+?),")


@dataclass(frozen=True)
class RegistryRefusal:
    image: str
    registry: str
    kind: str  # "unauthorized" | "denied" | "not_found"


def _registry_of(image_ref: str) -> str:
    first_segment = image_ref.split("/", 1)[0]
    if "." in first_segment or ":" in first_segment:
        return first_segment
    return "docker.io"


def _kind_of(line: str) -> str | None:
    lowered = line.lower()
    if "unauthorized" in lowered:
        return "unauthorized"
    if "denied" in lowered:
        return "denied"
    if "not found" in lowered or "manifest unknown" in lowered:
        return "not_found"
    return None


def classify_registry_refusal(output: str) -> RegistryRefusal | None:
    """Classify combined stdout+stderr as a named-image registry refusal, or None.

    Returns None for any failure that does not both (a) match a refusal
    keyword and (b) yield a recoverable image reference — including a
    refusal keyword with no identifiable image (cannot name the image, so
    there is nothing checkable to skip on).
    """
    lines = output.splitlines()
    last_pulling_ref: str | None = None

    for line in lines:
        pulling_match = _PULLING_LINE.search(line)
        if pulling_match:
            last_pulling_ref = pulling_match.group("ref")

        if not _REFUSAL_KEYWORDS.search(line):
            continue

        kind = _kind_of(line)
        if kind is None:
            continue

        # Prefer an image ref on the refusal line itself (e.g. "pull access
        # denied for minio/minio, ...").
        denied_match = _DENIED_FOR.search(line)
        ref: str | None = None
        if denied_match:
            ref = denied_match.group("ref")
        else:
            image_match = _IMAGE_REF.search(line)
            if image_match:
                ref = image_match.group("ref")
            elif last_pulling_ref:
                ref = last_pulling_ref

        if not ref:
            continue

        return RegistryRefusal(image=ref, registry=_registry_of(ref), kind=kind)

    return None


def control_probe(
    registry: str,
    *,
    opener=urllib.request.urlopen,
    timeout: int = 10,
) -> tuple[str | None, int | None]:
    """Anonymously probe a known-public repo on `registry`.

    Returns (control_ref, http_status). control_ref is None (and status
    None) when `registry` has no entry in CONTROL_IMAGES — such a registry
    can never yield a skip. Any network exception also yields status None,
    which also means no skip (should_skip requires status == 200).
    """
    control_ref = CONTROL_IMAGES.get(registry)
    if control_ref is None:
        return None, None

    try:
        realm, service = _REALM.get(registry, (f"https://{registry}/token", registry))
        repo, tag = control_ref.rsplit(":", 1)
        token_url = f"{realm}?service={service}&scope=repository:{repo}:pull"
        token_req = urllib.request.Request(token_url)
        with opener(token_req, timeout=timeout) as resp:
            payload = json.loads(resp.read())
        token = payload.get("token") or payload.get("access_token")

        manifest_host = _MANIFEST_HOST.get(registry, registry)
        manifest_url = f"https://{manifest_host}/v2/{repo}/manifests/{tag}"
        headers = {
            "Accept": ",".join(
                [
                    "application/vnd.oci.image.index.v1+json",
                    "application/vnd.docker.distribution.manifest.list.v2+json",
                    "application/vnd.oci.image.manifest.v1+json",
                    "application/vnd.docker.distribution.manifest.v2+json",
                ]
            ),
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        manifest_req = urllib.request.Request(manifest_url, headers=headers)
        with opener(manifest_req, timeout=timeout) as resp:
            status = getattr(resp, "status", None)
        return control_ref, status
    except Exception:
        return control_ref, None


def should_skip(
    refusal: RegistryRefusal | None, probe: tuple[str | None, int | None]
) -> bool:
    """True only when a named-image refusal is paired with a 200 control probe."""
    if refusal is None:
        return False
    _, status = probe
    return status == 200


def skip_reason(
    refusal: RegistryRefusal, probe: tuple[str | None, int | None]
) -> str:
    control_ref, status = probe
    return (
        f"registry refusal: {refusal.image} refused by {refusal.registry} "
        f"({refusal.kind}); control probe {refusal.registry}/{control_ref} -> "
        f"HTTP {status} (registry reachable, refusal is image-specific) — "
        "see todo 260930 / Phase 220 D-04"
    )


# ---------------------------------------------------------------------------
# Phase 245 SUITE-04: first-up infra-failure classifier + one-retry policy.
# ---------------------------------------------------------------------------

# Matched lines go into a skip reason; cap them so a 1 KB apt line (nine
# "Could not connect" clauses) cannot flood the report.
INFRA_LINE_CAP = 240
_TRUNCATION_MARKER = "..."

# Checked in this order (research Pitfall 7): a port bind anywhere in the
# output wins, because it is the one class that must never be skipped.
_PORT_BIND = re.compile(
    r"failed to bind host port \S+: address already in use"
    r"|port is already allocated",
    re.IGNORECASE,
)
_REGISTRY_THROTTLE = re.compile(
    r"error from registry: retry-after: \S+, allowed: \d+/\w+"
    r"|toomanyrequests",
    re.IGNORECASE,
)
# Outage-only: a fetch warning that names a network-level failure. A 404
# ("W: Failed to fetch ...  404  Not Found") is a real repository change,
# not an outage, and is deliberately not matched.
_APT_MIRROR_OUTAGE = re.compile(
    r"W: Failed to fetch \S+\s+(?:Could not connect to|Unable to connect to"
    r"|Connection failed|Temporary failure resolving|Could not resolve)"
)

_INFRA_MATCHERS: tuple[tuple[str, re.Pattern[str], bool], ...] = (
    ("port_bind", _PORT_BIND, False),
    ("registry_throttle", _REGISTRY_THROTTLE, True),
    ("apt_mirror_outage", _APT_MIRROR_OUTAGE, True),
)

DEFAULT_INFRA_RETRY_WAIT_S = 25


@dataclass(frozen=True)
class InfraFailure:
    kind: str  # "registry_throttle" | "apt_mirror_outage" | "port_bind"
    line: str  # matched line, stripped, truncated to INFRA_LINE_CAP
    skippable: bool  # False only for port_bind (D-12)


@dataclass(frozen=True)
class FirstUpOutcome:
    action: str  # "proceed" | "skip" | "fail"
    result: Any  # the retried `up` result, or None when no retry ran
    reason: str
    # What held the port, captured when an `up` hit port_bind (ledger
    # 261222-ci-chaos-lab-runner-port-443-held). Empty when no snapshot ran.
    diagnostics: str = ""


# ---------------------------------------------------------------------------
# Port-holder snapshot (ledger 261222-ci-chaos-lab-runner-port-443-held)
# ---------------------------------------------------------------------------
#
# A port_bind fails the job by design (D-12) but did not say what held the
# port, so eight CI occurrences named no cause. The snapshot runs commands
# only through an injected ``run(argv)`` callable, like ``control_probe``'s
# ``opener``, so this module still starts no process of its own.

_PORT_IN_LINE = re.compile(
    r"host port \S+?:(\d+)/\w+: address already in use"
    r"|Bind for \S+?:(\d+) failed: port is already allocated",
    re.IGNORECASE,
)
_SS_PID = re.compile(r"pid=(\d+)")


def port_of(output: str) -> int | None:
    """The host port named in a daemon port-in-use error, or None."""
    match = _PORT_IN_LINE.search(output)
    if match is None:
        return None
    return int(match.group(1) or match.group(2))


def _section(
    title: str, run: Callable[[list[str]], Any], argv: list[str]
) -> tuple[str, Any]:
    try:
        result = run(argv)
    except Exception as exc:  # diagnostics must not mask the real failure
        return f"--- {title}: {type(exc).__name__}: {exc}", None
    body = _output_of(result).strip() or "(no output)"
    return f"--- {title} (rc={result.returncode}):\n{body}", result


def port_holder_snapshot(port: int, run: Callable[[list[str]], Any]) -> str:
    """Describe what is listening on ``port``, for a port_bind failure message.

    Tries ``sudo -n ss -ltnpH`` (process names need root), falls back to an
    unprivileged ``ss -ltnH``, then ``ps`` for the owning pids and
    ``docker ps -a``. Does not raise: a failing command becomes a line of text.
    """
    parts = [f"port {port} holder snapshot:"]
    filt = f"sport = :{port}"
    text, res = _section(
        "sudo -n ss -ltnpH", run, ["sudo", "-n", "ss", "-ltnpH", filt]
    )
    parts.append(text)
    if res is None or res.returncode != 0:
        text, res = _section(
            "ss -ltnH (no process names without root)",
            run,
            ["ss", "-ltnH", filt],
        )
        parts.append(text)
    listeners = ""
    if res is not None and res.returncode == 0:
        listeners = (res.stdout or "").strip()
        if not listeners:
            parts.append(f"no listener on port {port} at snapshot time")
    pids = sorted(set(_SS_PID.findall(listeners)), key=int)
    if pids:
        text, _ = _section(
            "ps", run, ["ps", "-o", "pid,ppid,etime,cmd", "-p", ",".join(pids)]
        )
        parts.append(text)
    text, _ = _section(
        "docker ps -a",
        run,
        ["docker", "ps", "-a", "--format", "{{.Names}}\t{{.Status}}\t{{.Ports}}"],
    )
    parts.append(text)
    return "\n".join(parts)


def _cap(line: str, pattern: re.Pattern[str]) -> str:
    """Strip and cap a matched line, never cutting the matched evidence off.

    A long line whose match sits near the start is cut at the tail; a long
    line whose match sits past the cap (e.g. a port bind at the end of a
    daemon error naming a 64-hex endpoint id) is shown from the match on,
    with a leading marker.
    """
    line = line.strip()
    if len(line) <= INFRA_LINE_CAP:
        return line
    budget = INFRA_LINE_CAP - len(_TRUNCATION_MARKER)
    match = pattern.search(line)
    if match is None or match.end() <= budget:
        return line[:budget] + _TRUNCATION_MARKER
    tail = line[match.start():]
    if len(tail) <= budget:
        return _TRUNCATION_MARKER + tail
    return _TRUNCATION_MARKER + tail[: budget - len(_TRUNCATION_MARKER)] + _TRUNCATION_MARKER


def classify_infra_failure(output: str) -> InfraFailure | None:
    """Classify a failed `up`'s combined output as a named infra class, or None.

    Port bind is checked across the whole output first, then the registry
    throttle, then the apt mirror outage. Anything else, including a
    misspelled package on a healthy mirror, returns None.
    """
    lines = output.splitlines()
    for kind, pattern, skippable in _INFRA_MATCHERS:
        for line in lines:
            if pattern.search(line):
                return InfraFailure(
                    kind=kind, line=_cap(line, pattern), skippable=skippable
                )
    return None


def _output_of(result: Any) -> str:
    return f"{result.stdout or ''}\n{result.stderr or ''}"


def first_up_with_infra_retry(
    first: Any,
    up: Callable[[], Any],
    down: Callable[[], Any],
    sleep: Callable[[float], Any],
    *,
    wait_s: int = DEFAULT_INFRA_RETRY_WAIT_S,
    snapshot: Callable[[InfraFailure], str] | None = None,
) -> FirstUpOutcome:
    """Decide what a failed FIRST `up` means (Phase 245 D-10..D-12).

    Unclassified -> "fail" with no further calls. An infra class -> one
    ``down()``, ``sleep(wait_s)``, ``up()``. A successful retry -> "proceed"
    with the retry result. A failed retry after a first-up port bind ->
    "fail" whatever the retry's class. A failed retry after a skippable
    first failure -> "skip" only if the retry is itself skippable,
    otherwise "fail". Never called for, and never classifies, a second `up`.

    ``snapshot`` (optional) is called with the InfraFailure for a port_bind:
    once before ``down()`` (the state when the port was refused) and again if
    the retry also hit port_bind. Its text lands in ``diagnostics``; an
    exception it raises is recorded there and does not change the verdict.
    """
    notes: list[str] = []

    def _snap(label: str, failure: InfraFailure | None) -> None:
        if snapshot is None or failure is None or failure.kind != "port_bind":
            return
        try:
            notes.append(f"[{label}] {snapshot(failure)}")
        except Exception as exc:
            notes.append(f"[{label}] snapshot failed: {type(exc).__name__}: {exc}")

    first_failure = classify_infra_failure(_output_of(first))
    if first_failure is None:
        return FirstUpOutcome(
            action="fail",
            result=None,
            reason="first up failed with no recognised infra class",
        )

    _snap("first up", first_failure)
    down()
    sleep(wait_s)
    retry = up()
    if retry.returncode == 0:
        return FirstUpOutcome(
            action="proceed",
            result=retry,
            reason=f"first up hit {first_failure.kind}; retry succeeded",
            diagnostics="\n".join(notes),
        )

    retry_failure = classify_infra_failure(_output_of(retry))
    retry_kind = retry_failure.kind if retry_failure else "unclassified"
    _snap("retry", retry_failure)
    diagnostics = "\n".join(notes)

    if not first_failure.skippable:
        return FirstUpOutcome(
            action="fail",
            result=retry,
            diagnostics=diagnostics,
            reason=(
                f"first up hit {first_failure.kind} (never skipped); retry "
                f"failed with {retry_kind} (rc={retry.returncode})"
            ),
        )

    if retry_failure is not None and retry_failure.skippable:
        return FirstUpOutcome(
            action="skip",
            result=retry,
            diagnostics=diagnostics,
            reason=(
                f"infra outage on first up: {first_failure.kind}, recurred on "
                f"one retry as {retry_failure.kind}: {retry_failure.line} "
                "— see ledger 261108 / Phase 245 D-10"
            ),
        )

    return FirstUpOutcome(
        action="fail",
        result=retry,
        diagnostics=diagnostics,
        reason=(
            f"first up hit {first_failure.kind}; retry failed with "
            f"{retry_kind} (rc={retry.returncode}), which is not skippable"
        ),
    )
