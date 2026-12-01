# Git / Source Code Connector Setup

QU.I.R.K.'s source code connector drives semgrep against local source-code checkouts (for
example a Git working copy) using QU.I.R.K.'s own bundled crypto ruleset for Python, Go and Java.
It scans directories on the scan host's filesystem; it does not clone repositories. Local
directories only: URLs are refused.

The ruleset ships inside the package (`quirk/scanner/rules/crypto`), so the scan runs offline and
never asks the Semgrep registry for anything.

## Prerequisites

- semgrep installed. The connector looks for `semgrep` on your `PATH`. QU.I.R.K. does not install
  it; it is tested with semgrep 1.187.0:

  ```bash
  # Via pip
  pip install semgrep

  # Via pipx
  pipx install semgrep
  ```

- The repository must already exist as a directory on the scan host's local filesystem. Clone
  it yourself first if needed.

## config.yaml Snippet

```yaml
connectors:
  enable_source: true
  source_targets:
    - "/path/to/local/repo"              # existing local directory
    - "/srv/checkouts/another-repo"      # another existing local directory
```

Each entry in `source_targets` is passed to semgrep as the scan path after QU.I.R.K. validates
it. Target values are handled like every other connector's. Entries that start with `-`, contain
`..` or shell metacharacters, or are not an existing directory are rejected and reported as an
`invalid_input` error instead of being scanned. A URL (`http://`, `https://`, `ssh://`) or a
`user@host:path` value is refused with the message "URLs are not supported; clone the repository
and list the local directory in source_targets". Clone first, then list the clone.

## What Gets Scanned

The bundled rules (`quirk/scanner/rules/crypto`) cover Python, Go and Java and flag weak hashes
(MD5, SHA-1), weak ciphers (DES, 3DES, RC4), ECB mode and similar cryptographic anti-patterns.
They are heuristic, pattern-based rules: a match is a finding to review, not proof of an
exploitable weakness, and a clean result does not prove the code is free of weak crypto.

semgrep decides which files it reads. Inside a git repository it scans only git-tracked files, it
honours `.gitignore` and `.semgrepignore`, and it skips files larger than 1 MB. Untracked or
ignored files, and oversized files, produce no findings.

## How the Scan Works

QU.I.R.K. calls semgrep offline against the bundled rules directory:

```
semgrep --json --metrics=off --disable-version-check --config <package>/quirk/scanner/rules/crypto -- <repo_path>
```

Each entry from the `results` list becomes one QU.I.R.K. endpoint record with:
- The bundled rule id (for example `quirk.python.weak-hash.md5`) as the cipher suite
- The file path and line number (`path:line`) as the location
- The full semgrep result JSON stored in `source_scan_json`

The default scan timeout is **300 seconds** per repository; raise `scan.timeouts.source_seconds`
in `config.yaml` to change it. semgrep may also create `~/.semgrep` for its own state.

## Failed targets

A target for which semgrep produced only errors reads as failed, not as a clean scan. If every
target fails, the source phase is recorded as failed. If some targets fail, the phase is recorded
as ran with partial failures. If semgrep cannot load the bundled ruleset, the target is recorded as
failed with an error saying the bundled ruleset could not be loaded.

## Graceful Degradation

If semgrep is not found on `PATH`, the source phase is skipped with reason `missing-binary`: Scan
Coverage reads Not assessed, one `missing_binary` advisory row is recorded and counted as a scan
error, and `quirk doctor` warns that semgrep is configured but missing. Install it with
`pip install semgrep` or `pipx install semgrep`.

All other scanners (TLS, SSH, cloud, container) continue to run normally. Install semgrep and
re-run to include source code results.

## Troubleshooting

| Symptom | Likely Cause | Fix |
|---------|--------------|-----|
| Source coverage reads Not assessed (skipped: missing-binary) | semgrep not on PATH | Run `which semgrep`; if not found, run `pip install semgrep` |
| `invalid_input` / `nonexistent_path` error for a target | The entry is a URL or a path that is not an existing directory | Clone the repository first and list the local directory in `source_targets` |
| Failed target: the bundled ruleset could not be loaded | semgrep could not load the bundled ruleset | Check the semgrep version (tested with 1.187.0) and reinstall quirk-scanner |
| A file you expected is not reported | semgrep scans git-tracked files only, honours `.gitignore` / `.semgrepignore`, and skips files over 1 MB | Track the file, adjust the ignore files, or split the file |
| Scan times out | Large monorepo exceeding 300s | Raise `scan.timeouts.source_seconds`, or point `source_targets` at a specific subdirectory instead of the repo root |
