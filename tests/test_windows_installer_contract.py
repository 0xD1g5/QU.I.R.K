"""Phase 244 PKG-04 (D-06, D-06a): Windows installer and Windows Sensor E2E contract.

install.ps1 must take ``-SensorId`` (UUID-validated) and ``-ScanConfig`` and pass
them through to ``sensor enroll`` and to the scheduled-task action.  A reinstall
after ``uninstall.ps1 -KeepConfig`` reuses the id in the kept sensor.yaml, and
the installer refuses when no id is available (a random id guarantees a 403 on
every push).

The required ``Windows Sensor E2E (frozen -> Linux-built console)`` job must
install through install.ps1 from the release zip, load a scan config that
``quirk.config.load_config`` accepts, assert a non-empty envelope, and assert
the two negatives exactly (exit 5 for a failed local scan, exit 2 for a bogus
token).

pwsh and Windows are absent from the Linux/macOS runners, so these nodes prove
the text and YAML contract only.  The behaviour itself is proven by the
Windows Sensor E2E job log of a dispatched Python CI run (244-04 SUMMARY).
"""
from __future__ import annotations

import pathlib
import re
import textwrap

import yaml

from quirk.config import load_config

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
INSTALL_PS1 = REPO_ROOT / "packaging" / "windows" / "install.ps1"
CI_FILE = REPO_ROOT / ".github" / "workflows" / "python-ci.yml"

E2E_JOB = "windows-sensor-e2e"
E2E_NAME = "Windows Sensor E2E (frozen -> Linux-built console)"


def _install_src() -> str:
    return INSTALL_PS1.read_text(encoding="utf-8")


def _param_block(src: str) -> str:
    start = src.index("[CmdletBinding()]")
    end = src.index("Set-StrictMode", start)
    return src[start:end]


def _e2e_job() -> dict:
    ci = yaml.safe_load(CI_FILE.read_text(encoding="utf-8"))
    return ci["jobs"][E2E_JOB]


def _e2e_runs() -> list[str]:
    return [s.get("run", "") or "" for s in _e2e_job()["steps"]]


def _e2e_run_text() -> str:
    return "\n".join(_e2e_runs())


# ---------------------------------------------------------------------------
# install.ps1 text contract
# ---------------------------------------------------------------------------


def test_install_ps1_declares_sensor_id_with_uuid_validation():
    src = _install_src()
    params = _param_block(src)
    assert ".PARAMETER SensorId" in src, "install.ps1 help has no .PARAMETER SensorId"
    m = re.search(r"\[ValidatePattern\('([^']+)'\)\]\s*\[string\]\$SensorId\b", params)
    assert m, "install.ps1 param block has no ValidatePattern-guarded [string]$SensorId"
    pattern = m.group(1)
    assert re.fullmatch(pattern, "4591c0de-1234-4abc-8def-0123456789ab")
    assert not re.fullmatch(pattern, "../etc/evil")
    assert not re.fullmatch(pattern, "4591c0de")
    # 244-REVIEW WR-03: 36 chars of hex-and-dash is not a UUID.
    assert not re.fullmatch(pattern, "-" * 36)
    assert not re.fullmatch(pattern, "4591c0de12344abc8def0123456789ab----")
    assert not re.fullmatch(pattern, "4591c0de12344abc8def0123456789ab")
    assert not re.fullmatch(pattern, "-591c0de-1234-4abc-8def-0123456789ab")


def test_install_ps1_kept_sensor_id_regex_is_uuid_shaped():
    """244-REVIEW WR-03: the kept-id Select-String uses the same UUID shape, so a
    kept sensor.yaml with a hex-and-dash id that is not a UUID is not reused."""
    src = _install_src()
    m = re.search(r"Select-String -Path \$ConfigPath -Pattern '\^sensor_id:\\s\*\[''\"\]\?\(([^)]+)\)", src)
    assert m, "install.ps1 has no kept sensor_id Select-String"
    inner = m.group(1)
    assert re.fullmatch(inner, "4591c0de-1234-4abc-8def-0123456789ab")
    assert not re.fullmatch(inner, "-" * 36)
    assert not re.fullmatch(inner, "4591c0de12344abc8def0123456789ab----")


def test_install_ps1_resolves_scan_config_literally():
    """244-REVIEW IN-01: Resolve-Path -Path treats [ ] and * as wildcards, so
    C:\\scans\\[lab]\\scan.yaml read as missing and .\\*.yaml resolved to an
    array. -LiteralPath takes the operator's path as written."""
    src = _install_src()
    assert re.search(r"Resolve-Path\s+-LiteralPath\s+\$ScanConfig\b", src), (
        "install.ps1 resolves -ScanConfig with wildcard expansion"
    )
    assert not re.search(r"Resolve-Path\s+-Path\s+\$ScanConfig\b", src)


def test_install_ps1_declares_scan_config():
    src = _install_src()
    assert ".PARAMETER ScanConfig" in src, "install.ps1 help has no .PARAMETER ScanConfig"
    assert re.search(r"\[string\]\$ScanConfig\b", _param_block(src)), (
        "install.ps1 param block has no [string]$ScanConfig"
    )


def test_install_ps1_passes_sensor_id_to_enroll():
    src = _install_src()
    assert re.search(r'\$EnrollArgs\s*\+=\s*"--sensor-id"\s*,\s*\$\w+', src), (
        "install.ps1 never adds --sensor-id to $EnrollArgs (an installed sensor enrols a "
        "random id and every push 403s)"
    )
    # The id must be added before the enroll call runs.
    assert src.index('"--sensor-id"') < src.index("& $ExePath @EnrollArgs")


def test_install_ps1_task_action_passes_scan_config():
    src = _install_src()
    m = re.search(r'\$ScanConfigPath\s*=\s*Join-Path \$ConfigDir\s+"[^"]+"', src)
    assert m, "install.ps1 does not build $ScanConfigPath with Join-Path $ConfigDir"
    action = src[src.index("New-ScheduledTaskAction"):src.index("New-ScheduledTaskTrigger")]
    arg = re.search(r'-Argument\s+"(.*)"\s*$', action, re.MULTILINE)
    assert arg, "New-ScheduledTaskAction has no -Argument string"
    assert "--scan-config" in arg.group(1), (
        "the scheduled task pushes with no --scan-config, so the local scan cannot load"
    )
    assert "$ScanConfigPath" in arg.group(1)


def test_install_ps1_reuses_kept_sensor_id_or_refuses():
    src = _install_src()
    assert re.search(r"\^sensor_id:\\s\*", src), (
        "install.ps1 does not read sensor_id: from the kept sensor.yaml"
    )
    refusal = re.search(r'Write-Error\s+"No sensor id[^"]*"\s*;?\s*\n?\s*exit 1', src)
    assert refusal, "install.ps1 has no Write-Error + exit 1 refusal for a missing sensor id"


def test_install_ps1_never_echoes_enrollment_token():
    for line in _install_src().splitlines():
        if line.lstrip().startswith("#"):
            continue  # the T-118-CFG comment names the rule, it echoes nothing
        if re.search(r"Write-(Host|Output|Verbose|Information|Warning)", line):
            assert "$EnrollmentToken" not in line, f"token echoed: {line.strip()}"


# ---------------------------------------------------------------------------
# Windows Sensor E2E job shape
# ---------------------------------------------------------------------------


def test_e2e_job_name_and_no_continue_on_error():
    job = _e2e_job()
    assert job["name"] == E2E_NAME
    assert "continue-on-error" not in job
    for step in job["steps"]:
        assert "continue-on-error" not in step, f"step {step.get('name')} has continue-on-error"


def test_e2e_downloads_release_zip_and_runs_install_ps1():
    steps = _e2e_job()["steps"]
    assert any(
        (s.get("with") or {}).get("name") == "quirk-windows-zip"
        and str(s.get("uses", "")).startswith("actions/download-artifact@")
        for s in steps
    ), "the E2E job never downloads the quirk-windows-zip release artifact"
    installs = [
        r for r in _e2e_runs()
        if re.search(r"install\.ps1\b", r) and "-SensorId" in r and "-ScanConfig" in r
    ]
    assert installs, "no E2E step runs install.ps1 with -SensorId and -ScanConfig"


def _scan_cfg_here_string() -> str:
    for run in _e2e_runs():
        m = re.search(r"Set-Content \$scan_cfg[^\n]*@\"\n(.*?)\n\"@", run, re.DOTALL)
        if m:
            return textwrap.dedent(m.group(1))
    raise AssertionError("no step writes $scan_cfg from a here-string")


def test_e2e_scan_config_is_loadable(tmp_path):
    body = _scan_cfg_here_string()
    cfg_path = tmp_path / "e2e-scan-config.yaml"
    cfg_path.write_text(body, encoding="utf-8")
    cfg = load_config(str(cfg_path))
    t = cfg.targets
    n_targets = len(t.fqdns) + len(t.cidrs) + len(t.include_ips)
    assert n_targets >= 1, "the E2E scan config names no target, so the envelope is empty"


def test_e2e_asserts_non_empty_envelope():
    text = _e2e_run_text()
    assert "E2E_ENVELOPE_ENDPOINTS=" in text
    assert re.search(r"-lt 1\b", text), "no step fails when the endpoint count is below 1"


def test_e2e_strict_negative_expects_exit_5():
    run = next((r for r in _e2e_runs() if "-ne 5" in r), None)
    assert run, "no step fails unless a failed local scan exits exactly 5"
    assert "--scan-config" in run and "sensor_pushes" in run, (
        "the exit-5 negative must push with a missing scan config and compare sensor_pushes"
    )


def test_e2e_bogus_token_expects_exit_2():
    run = next((r for r in _e2e_runs() if "bogus-token-reject-me" in r), None)
    assert run, "bogus-token negative step is missing"
    assert re.search(r"\$LASTEXITCODE -ne 2\b", run), (
        "the bogus-token step must fail unless the exit code is exactly 2"
    )
    assert "Programs\\QUIRK\\config\\sensor.yaml" in run, (
        "the bogus-token step must start from the INSTALLED sensor.yaml"
    )


_PS_SCOPES = {"env", "script", "global", "local", "private", "using", "function", "variable"}


def test_no_scope_colon_variable_in_powershell():
    """``"... $sensor_id: ..."`` is a PowerShell ParserError (or, before a name
    character, a silent drive-qualified lookup).  CI run 46733092998 died on
    exactly that before running a single assertion.  Only scope prefixes may
    follow ``$name:``; anything else must be written ``${name}:``."""
    sources = {"install.ps1": _install_src(), "windows-sensor-e2e": _e2e_run_text()}
    bad = []
    for label, src in sources.items():
        for lineno, line in enumerate(src.splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            for m in re.finditer(r"(?<!\{)\$([A-Za-z_]\w*):", line):
                if m.group(1).lower() not in _PS_SCOPES:
                    bad.append(f"{label}:{lineno}: {line.strip()}")
    assert not bad, "PowerShell $name: hazard:\n" + "\n".join(bad)


def test_e2e_exit_code_comment_lists_5():
    assert re.search(r"5=local scan failed", _e2e_run_text()), (
        "the push step's exit-code comment does not name exit 5"
    )
