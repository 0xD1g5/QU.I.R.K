#Requires -Version 5.1
<#
.SYNOPSIS
    Per-user installer for the QUIRK sensor agent.

.DESCRIPTION
    Installs the QUIRK sensor bundle under %LOCALAPPDATA%\Programs\QUIRK (no admin
    elevation required), enrolls the sensor against a QUIRK console using the provided
    enrollment token, tightens the written sensor config ACL to the current user, and
    registers a daily Windows Scheduled Task that runs 'quirk.exe sensor push' on cadence.

    The enrollment token is accepted as a parameter but is NEVER echoed to the console or
    written to any log file.  Only the persistent push credential (console_api_token)
    written inside the sensor config is retained on disk, and that file is ACL-restricted
    to the current user immediately after enroll.

.PARAMETER ConsoleUrl
    Base URL of the QUIRK console (e.g. https://quirk.example.com).

.PARAMETER EnrollmentToken
    Per-sensor opaque Bearer enrollment token provisioned by 'quirk console enroll'.
    This value is passed to 'quirk.exe sensor enroll --api-token' and is never echoed.

.PARAMETER Segment
    Network segment label written into the sensor config.  Defaults to "windows".

.PARAMETER Time
    Daily trigger time for the Scheduled Task in HH:MM format.  Defaults to "03:00".

.PARAMETER AllowInternalConsole
    When set, passes --allow-internal-console to sensor enroll so the sensor can reach
    a console on a private/RFC1918 network (on-prem/lab).

.PARAMETER AllowInsecureConsole
    When set, passes --allow-insecure-console to sensor enroll so the sensor accepts an
    http:// console URL for a non-loopback host (isolated lab networks).

.PARAMETER SensorId
    The sensor id the console issued with the enrollment token ('quirk console enroll'
    prints it).  Must be a UUID.  Passed to 'quirk.exe sensor enroll --sensor-id' so the
    console recognises this sensor's pushes.  When omitted, the id in a kept sensor.yaml
    (a reinstall after 'uninstall.ps1 -KeepConfig') is reused; with neither, the installer
    refuses, because a randomly generated id is rejected (403) on every push.  A kept
    sensor.yaml with the same id is reused unchanged, so -ConsoleUrl, -EnrollmentToken,
    -Segment and the -Allow* switches must match it; if any differs the installer
    refuses and names it.  Delete the kept sensor.yaml to re-enroll with new settings.

.PARAMETER ScanConfig
    Path to the scan config (a QUIRK config.yaml with assessment, scan, targets and
    output) the scheduled push scans with.  It is copied to
    %LOCALAPPDATA%\Programs\QUIRK\config\scan-config.yaml, ACL-restricted to the current
    user, and the scheduled task passes that absolute path as --scan-config.  When
    omitted, a kept scan-config.yaml is reused; with neither, the installer refuses.
    Its output.db_path must be relative: the push reads the scan DB from its temp output
    directory, and a scan that leaves none there exits 5 without pushing.

.EXAMPLE
    .\install.ps1 -ConsoleUrl https://quirk.example.com -EnrollmentToken <token>  # reinstall after uninstall.ps1 -KeepConfig: reuses the kept sensor id and scan config

.EXAMPLE
    .\install.ps1 -ConsoleUrl https://quirk.example.com -EnrollmentToken <token> -SensorId 4591c0de-1234-4abc-8def-0123456789ab -ScanConfig .\scan.yaml

.EXAMPLE
    .\install.ps1 -ConsoleUrl https://10.0.0.5 -EnrollmentToken <token> -SensorId <sensor-id> -ScanConfig .\scan.yaml -AllowInternalConsole -Time 02:00
#>

[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ConsoleUrl,

    [Parameter(Mandatory = $true)]
    [string]$EnrollmentToken,

    [string]$Segment = "windows",

    [string]$Time = "03:00",

    [ValidatePattern('^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$')][string]$SensorId,

    [string]$ScanConfig,

    [switch]$AllowInternalConsole,

    [switch]$AllowInsecureConsole
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# ---------------------------------------------------------------------------
# Resolve install root and paths
# ---------------------------------------------------------------------------

$InstallDir  = Join-Path $env:LOCALAPPDATA "Programs\QUIRK"
$BundleDir   = Join-Path $InstallDir "quirk"       # quirk\quirk.exe + _internal\
$ExePath     = Join-Path $BundleDir "quirk.exe"
$ConfigDir   = Join-Path $InstallDir "config"
$ConfigPath  = Join-Path $ConfigDir "sensor.yaml"
$ScanConfigPath = Join-Path $ConfigDir "scan-config.yaml"
$TaskName    = "QUIRK Sensor Push"

# ---------------------------------------------------------------------------
# Locate the bundled quirk\ directory relative to this script
#
# Expected zip layout (unpacked by the operator before running install.ps1):
#   <unpack-root>\
#     quirk\          <- onedir bundle (quirk.exe + _internal\)
#     install.ps1
#     uninstall.ps1
#     sensor.sample.yaml
#
# $PSScriptRoot resolves to the directory containing install.ps1.
# ---------------------------------------------------------------------------

$SourceBundle = Join-Path $PSScriptRoot "quirk"

if (-not (Test-Path $SourceBundle -PathType Container)) {
    Write-Error ("Bundle directory not found at '$SourceBundle'. " +
        "Unpack the full quirk-windows-*.zip before running install.ps1.")
    exit 1
}

if (-not (Test-Path (Join-Path $SourceBundle "quirk.exe") -PathType Leaf)) {
    Write-Error "quirk.exe not found inside '$SourceBundle'. The bundle may be corrupt."
    exit 1
}

# ---------------------------------------------------------------------------
# Resolve the sensor id and the scan config before touching the install dir
# (PKG-04, Phase 244 D-06).  -SensorId wins; otherwise reuse the id in a kept
# sensor.yaml; otherwise refuse: an id the console never issued is rejected
# (403) on every push.  The same rule applies to the scan config.
# ---------------------------------------------------------------------------

$ResolvedSensorId = $null
if ($SensorId) {
    $ResolvedSensorId = $SensorId
} elseif (Test-Path $ConfigPath -PathType Leaf) {
    $kept = Select-String -Path $ConfigPath -Pattern '^sensor_id:\s*[''"]?([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})[''"]?\s*$' |
        Select-Object -First 1
    if ($kept) { $ResolvedSensorId = $kept.Matches[0].Groups[1].Value }
}
if (-not $ResolvedSensorId) {
    Write-Error "No sensor id: pass -SensorId (the id the console issued at enrollment) or reinstall with -KeepConfig"
    exit 1
}

$ResolvedScanConfig = $null
if ($ScanConfig) {
    # -LiteralPath: [ ] and * in the operator's path are literal characters, not
    # wildcards, so the result is at most one path (244-REVIEW IN-01).
    $resolved = Resolve-Path -LiteralPath $ScanConfig -ErrorAction SilentlyContinue
    if (-not $resolved -or -not (Test-Path -LiteralPath $resolved.Path -PathType Leaf)) {
        Write-Error "Scan config not found: '$ScanConfig'"
        exit 1
    }
    $ResolvedScanConfig = $resolved.Path
} elseif (-not (Test-Path $ScanConfigPath -PathType Leaf)) {
    Write-Error "No scan config: pass -ScanConfig (a QUIRK config.yaml naming the targets to scan) or reinstall with -KeepConfig"
    exit 1
}

# ---------------------------------------------------------------------------
# Create install directories
# ---------------------------------------------------------------------------

Write-Host "Installing QUIRK sensor to: $InstallDir"

if (-not (Test-Path $InstallDir -PathType Container)) {
    New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
}

if (-not (Test-Path $ConfigDir -PathType Container)) {
    New-Item -ItemType Directory -Path $ConfigDir -Force | Out-Null
}

# ---------------------------------------------------------------------------
# Copy the onedir bundle (quirk\ -> $InstallDir\quirk\)
# ---------------------------------------------------------------------------

Write-Host "Copying bundle from '$SourceBundle' -> '$BundleDir' ..."
if (Test-Path $BundleDir) {
    Remove-Item $BundleDir -Recurse -Force
}
Copy-Item -Path $SourceBundle -Destination $BundleDir -Recurse -Force

# ---------------------------------------------------------------------------
# Enroll the sensor
# Runs: quirk.exe sensor enroll <ConsoleUrl>
#           --segment <Segment>
#           --api-token=<EnrollmentToken>
#           --config <ConfigPath>
#           [--allow-internal-console]
#
# T-118-CFG: $EnrollmentToken must never appear in Write-Host / Write-Output /
# any log stream.  It is passed only as a direct argument to the subprocess.
#
# One argument, "--api-token=<token>", not two: a token that starts with "-"
# (about 1 in 64 minted before quirk/tokens.py) reads to argparse as a new
# option and fails "argument --api-token: expected one argument".
# ---------------------------------------------------------------------------

Write-Host "Enrolling sensor against $ConsoleUrl ..."

$EnrollArgs = @(
    "sensor", "enroll", $ConsoleUrl,
    "--segment", $Segment,
    "--api-token=$EnrollmentToken",
    "--config", $ConfigPath
)
$EnrollArgs += "--sensor-id", $ResolvedSensorId

if ($AllowInternalConsole) {
    $EnrollArgs += "--allow-internal-console"
}

if ($AllowInsecureConsole) {
    $EnrollArgs += "--allow-insecure-console"
}

# A kept sensor.yaml with the same sensor id is reused as-is.  If -ConsoleUrl,
# -EnrollmentToken, -Segment or an -Allow* switch differs from it, sensor enroll
# refuses (exit 1) and names the settings rather than silently dropping them
# (244-REVIEW WR-01).
& $ExePath @EnrollArgs
if ($LASTEXITCODE -ne 0) {
    Write-Error ("Sensor enroll failed (exit $LASTEXITCODE). Check the console URL and token. " +
        "If the error above says the kept sensor.yaml has different settings, delete " +
        "'$ConfigPath' and re-run with -SensorId to re-enroll.")
    exit 1
}

# ---------------------------------------------------------------------------
# Tighten ACL on the written sensor config (T-118-CFG)
# Remove inherited permissions; grant only current user Read+Write.
# ---------------------------------------------------------------------------

if (Test-Path $ConfigPath) {
    Write-Host "Tightening config ACL: $ConfigPath"
    icacls $ConfigPath /inheritance:r /grant:r "${env:USERNAME}:(R,W)" | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "icacls tighten failed (exit $LASTEXITCODE) — sensor config may be readable by others."
    }
}

# ---------------------------------------------------------------------------
# Install the scan config next to sensor.yaml, same ACL (T-244-11)
# ---------------------------------------------------------------------------

if ($ResolvedScanConfig) {
    $srcFull = [System.IO.Path]::GetFullPath($ResolvedScanConfig)
    $dstFull = [System.IO.Path]::GetFullPath($ScanConfigPath)
    if ($srcFull -ne $dstFull) {
        if (Test-Path $ScanConfigPath) {
            # A previous install's copy is read-only to us after icacls; reset it first.
            icacls $ScanConfigPath /reset | Out-Null
        }
        Copy-Item -LiteralPath $ResolvedScanConfig -Destination $ScanConfigPath -Force
    }
} else {
    Write-Host "Reusing kept scan config: $ScanConfigPath"
}
Write-Host "Tightening scan config ACL: $ScanConfigPath"
icacls $ScanConfigPath /inheritance:r /grant:r "${env:USERNAME}:(R,W)" | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Warning "icacls tighten failed (exit $LASTEXITCODE) — scan config may be readable by others."
}

# ---------------------------------------------------------------------------
# Register the Scheduled Task
# Action : quirk.exe sensor push --config <ConfigPath> --scan-config <ScanConfigPath>
# Trigger: daily at $Time
# Context: current user (RunLevel Limited — no admin elevation)
# ---------------------------------------------------------------------------

Write-Host "Registering Scheduled Task '$TaskName' (daily at $Time, current user) ..."

$Action = New-ScheduledTaskAction `
    -Execute $ExePath `
    -Argument "sensor push --config `"$ConfigPath`" --scan-config `"$ScanConfigPath`""

$Trigger = New-ScheduledTaskTrigger -Daily -At $Time

# Register-ScheduledTask defaults to the current-user security principal when no
# -Principal is provided and the shell is not elevated.  -RunLevel Limited ensures
# the task does NOT request admin elevation at runtime (per CONTEXT D-04).
try {
    Register-ScheduledTask `
        -TaskName $TaskName `
        -Action   $Action `
        -Trigger  $Trigger `
        -RunLevel Limited `
        -Force -ErrorAction Stop | Out-Null
} catch {
    Write-Error "Register-ScheduledTask failed: $_"
    exit 1
}

# ---------------------------------------------------------------------------
# Success summary — token deliberately omitted from output
# ---------------------------------------------------------------------------

Write-Host ""
Write-Host "=== QUIRK Sensor Install Complete ==="
Write-Host "  Install dir : $InstallDir"
Write-Host "  Executable  : $ExePath"
Write-Host "  Config      : $ConfigPath"
Write-Host "  Sensor id   : $ResolvedSensorId"
Write-Host "  Scan config : $ScanConfigPath"
Write-Host "  Task name   : $TaskName"
Write-Host "  Cadence     : daily at $Time (current user, no admin required)"
Write-Host ""
Write-Host "Run 'Get-ScheduledTask -TaskName `"$TaskName`"' to confirm the task."
Write-Host "Run uninstall.ps1 to remove the task and installed files."
