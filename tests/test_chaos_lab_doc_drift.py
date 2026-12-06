"""LAB-07 (Phase 254, D-02): chaos-lab documentation drift gate (lab tree).

An operator who follows the chaos-lab docs must run commands that parse and
scan what the oracle lists. Five drift items were filed under 261110 (the
999.128 cluster): the core scan config missed six core service ports, the
lab README's profile count was stale, the distributed oracle named the wrong
compose project, segmented-network exec commands lacked the project/profile
flags, compare_discovery.py pointed at a path the prober image never has, and
several oracles cited CLI flags that do not exist.

Every expected set here is derived AT TEST RUN TIME from the source of truth
(docker-compose.yml via yaml.safe_load, lab.sh, distributed-e2e.sh,
.dockerignore, ``git ls-files``) — never from a hand-maintained list. CLAUDE.md
records six separate times a written list of sites drifted from the real set;
a written list is not a safeguard.

Pure file checks, no Docker daemon. Each check is a pure function over text so
``test_retired_patterns_self_check`` can feed it planted good and bad lines.
"""
import re
import subprocess
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
LAB = REPO / "quantum-chaos-enterprise-lab"
COMPOSE_FILE = LAB / "docker-compose.yml"
LAB_README = LAB / "README.md"
CORE_SCAN_CONFIG = LAB / "scan-configs" / "config-lab-core.yaml"
LAB_SH = LAB / "lab.sh"
DIST_E2E = LAB / "scripts" / "distributed-e2e.sh"
DIST_ORACLE = LAB / "expected_results_distributed.md"
SEG_ORACLE = LAB / "expected_results_segmented_network.md"
COMPARE_DISCOVERY = LAB / "segmented-network" / "compare_discovery.py"
DOCKERIGNORE = REPO / ".dockerignore"

SCANNED_SUFFIXES = {".md", ".yml", ".yaml", ".sh", ".py"}

# The exact regex scripts/release_smoke.sh (derive_default_targets) uses to
# read config-lab-core.yaml. If the list is ever split across lines, the
# smoke script silently stops deriving targets.
RELEASE_SMOKE_PORTS_RE = re.compile(r"ports_tls:\s*\[([^\]]*)\]")

# ---------------------------------------------------------------------------
# Retired CLI forms. None of these flags exist on the live CLI
# (`quirk --help`, `quirk sensor push --help`, `quirk sensor merge --help`).
# `quirk sensor export-results --output DIR` IS real, so a bare `--output` is
# only retired on a top-level scan line (`quirk --...` or run_scan.py).
# ---------------------------------------------------------------------------
_SCAN_INVOCATION = re.compile(r"\bquirk\s+--|\brun_scan\.py\b")
_QUIRK_OR_RUN_SCAN = re.compile(r"\bquirk\s+-|\brun_scan\.py\b")

RETIRED_PATTERNS = [
    ("--snmp-community flag", re.compile(r"--snmp-community\b"), None),
    ("run_scan.py --target/--targets", re.compile(r"run_scan\.py\s+--targets?\b"), None),
    ("--ports flag on a scan line", re.compile(r"--ports\b"), _QUIRK_OR_RUN_SCAN),
    ("sensor push --target", re.compile(r"sensor push\s+--target\b"), None),
    ("sensor merge --output-dir", re.compile(r"sensor merge\b[^\n]*--output-dir"), None),
    (
        "--output/--output-dir on a top-level scan line",
        re.compile(r"--output(-dir)?(?![\w-])"),
        _SCAN_INVOCATION,
    ),
]

_BARE_TARGETS_FILE = re.compile(r"\bquirk\s+--targets-file\b")


def retired_hits(line):
    """Return the names of every retired CLI form found on one logical line."""
    hits = []
    for name, pattern, requires in RETIRED_PATTERNS:
        if pattern.search(line) and (requires is None or requires.search(line)):
            hits.append(name)
    if _BARE_TARGETS_FILE.search(line) and "--config" not in line:
        hits.append("quirk --targets-file with no --config")
    return hits


def logical_lines(text):
    """Yield (first_lineno, joined_line), joining backslash continuations."""
    buf = []
    start = None
    for lineno, raw in enumerate(text.splitlines(), 1):
        if start is None:
            start = lineno
        stripped = raw.rstrip()
        if stripped.endswith("\\"):
            buf.append(stripped[:-1])
            continue
        buf.append(raw)
        yield start, " ".join(buf)
        buf = []
        start = None
    if buf:
        yield start, " ".join(buf)


def _lab_tracked_files():
    out = subprocess.run(
        ["git", "ls-files", "quantum-chaos-enterprise-lab"],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    files = [REPO / p for p in out.splitlines() if Path(p).suffix in SCANNED_SUFFIXES]
    assert files, "git ls-files returned no lab-tree docs; the gate would be vacuous"
    return files


def _read(path):
    return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# README profile count
# ---------------------------------------------------------------------------
_UNITS = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight",
    "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen",
    "sixteen", "seventeen", "eighteen", "nineteen",
]
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}


def _number_words():
    words = {w: i for i, w in enumerate(_UNITS)}
    for tens_word, tens in _TENS.items():
        words[tens_word] = tens
        if tens < 50:
            for unit in range(1, 10):
                words["%s-%s" % (tens_word, _UNITS[unit])] = tens + unit
    return words


NUMBER_WORDS = _number_words()
_PROFILE_CLAIM_RE = re.compile(
    r"\b(\d+|[a-z]+(?:-[a-z]+)?)\s+named\s+profiles\b", re.IGNORECASE
)


def profile_count_claims(text):
    """Return [(claim_text, value_or_None)] for every '<N> named profiles'."""
    claims = []
    for m in _PROFILE_CLAIM_RE.finditer(text):
        token = m.group(1)
        if token.isdigit():
            claims.append((m.group(0), int(token)))
        elif token.lower() in NUMBER_WORDS:
            claims.append((m.group(0), NUMBER_WORDS[token.lower()]))
    return claims


def _compose_data():
    return yaml.safe_load(_read(COMPOSE_FILE))


def _compose_profiles():
    profiles = set()
    for svc in (_compose_data().get("services") or {}).values():
        if isinstance(svc, dict):
            profiles.update(str(p) for p in svc.get("profiles") or [])
    return profiles


def _core_service_tcp_host_ports():
    """Published TCP host ports of every compose service with no profiles."""
    ports = {}
    for name, svc in (_compose_data().get("services") or {}).items():
        if not isinstance(svc, dict) or svc.get("profiles"):
            continue
        for entry in svc.get("ports") or []:
            entry = str(entry)
            if entry.endswith("/udp"):
                continue
            parts = entry.split("/")[0].split(":")
            if len(parts) < 2:
                continue
            ports[int(parts[-2])] = name
    return ports


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------
def test_lab_readme_profile_count_matches_compose():
    expected = len(_compose_profiles())
    claims = profile_count_claims(_read(LAB_README))
    assert claims, (
        "quantum-chaos-enterprise-lab/README.md makes no '<N> named profiles' "
        "claim; the gate would be vacuous"
    )
    wrong = [c for c, v in claims if v != expected]
    assert not wrong, (
        "quantum-chaos-enterprise-lab/README.md profile-count claims disagree "
        "with docker-compose.yml (%d profiles): %r" % (expected, wrong)
    )


def test_no_retired_cli_forms_in_lab_tree():
    offenders = []
    for path in _lab_tracked_files():
        for lineno, line in logical_lines(_read(path)):
            for hit in retired_hits(line):
                offenders.append(
                    "%s:%d: [%s] %s"
                    % (path.relative_to(REPO), lineno, hit, line.strip()[:160])
                )
    assert not offenders, (
        "Lab-tree docs cite CLI forms the live CLI does not have; replace with "
        "the config-driven form (`quirk --config <file>`):\n  "
        + "\n  ".join(offenders)
    )


def test_retired_patterns_self_check():
    bad = [
        "python run_scan.py --target 127.0.0.1 --ports 20223",
        "quirk --enable-snmp --snmp-community public",
        "quirk --targets-file t.txt",
        "quirk sensor push --target x:443",
        "quirk sensor merge --output-dir /tmp/m",
        "quirk --targets-file t --config c --output report.html",
        "quirk --config c.yaml --ports 443",
        "python run_scan.py --targets t.txt",
    ]
    good = [
        "quirk --targets-file t.txt --config config.yaml",
        "quirk sensor export-results --output .",
        "`quirk sensor push` has no --target flag",
        "there is no `--output-dir` flag",
        "`run_scan.py --config <path>`",
        "quirk --config config.yaml --enable-snmp",
        "quirk sensor push --config /quirk/sensor.yaml --scan-config /quirk/sensor-config.yaml",
        "quirk sensor merge --db /quirk/console.db",
    ]
    missed = [b for b in bad if not retired_hits(b)]
    flagged = [(g, retired_hits(g)) for g in good if retired_hits(g)]
    assert not missed, "retired patterns failed to flag: %r" % missed
    assert not flagged, "retired patterns wrongly flagged: %r" % flagged
    # Backslash continuations are joined, so a --config on the next line counts.
    joined = list(logical_lines("quirk --targets-file t.txt \\\n  --config c.yaml\n"))
    assert len(joined) == 1 and not retired_hits(joined[0][1])
    # README claim parser understands digits and number words.
    assert profile_count_claims("Thirty named profiles; (30 named profiles + core)") == [
        ("Thirty named profiles", 30),
        ("30 named profiles", 30),
    ]
    assert profile_count_claims("Thirty-one named profiles")[0][1] == 31


def test_core_scan_config_covers_core_service_ports():
    core_ports = _core_service_tcp_host_ports()
    assert core_ports, "no core (profile-less) service publishes a port; vacuous"
    text = _read(CORE_SCAN_CONFIG)
    m = RELEASE_SMOKE_PORTS_RE.search(text)
    assert m, (
        "scripts/release_smoke.sh's one-line regex no longer matches "
        "config-lab-core.yaml's scan.ports_tls; keep the list on one line"
    )
    smoke_ports = {int(p.strip()) for p in m.group(1).split(",") if p.strip()}
    yaml_ports = set(yaml.safe_load(text)["scan"]["ports_tls"])
    assert smoke_ports == yaml_ports
    missing = sorted(
        "%d (%s)" % (p, svc) for p, svc in core_ports.items() if p not in yaml_ports
    )
    assert not missing, (
        "config-lab-core.yaml scan.ports_tls misses core lab service ports: %s"
        % ", ".join(missing)
    )


def _distributed_project_from_lab_sh():
    text = _read(LAB_SH)
    arm = text.split("\n  distributed)", 1)
    assert len(arm) == 2, "lab.sh has no `distributed)` arm"
    m = re.search(r'^\s*PROJECT_NAME="([^"]+)"', arm[1], re.MULTILINE)
    assert m, "lab.sh distributed arm assigns no PROJECT_NAME"
    return m.group(1)


def test_distributed_oracle_names_real_project():
    lab_project = _distributed_project_from_lab_sh()
    m = re.search(r'^PROJECT="([^"]+)"', _read(DIST_E2E), re.MULTILINE)
    assert m, "distributed-e2e.sh assigns no PROJECT"
    assert m.group(1) == lab_project, (
        "lab.sh distributed arm (%s) and distributed-e2e.sh (%s) disagree"
        % (lab_project, m.group(1))
    )
    tokens = re.findall(r"`(quirk-dist[\w-]*)`", _read(DIST_ORACLE))
    assert tokens, "expected_results_distributed.md names no compose project"
    wrong = sorted(set(t for t in tokens if t != lab_project))
    assert not wrong, (
        "expected_results_distributed.md names compose project(s) %r; the real "
        "project is %r" % (wrong, lab_project)
    )


_SEG_COMMAND_RE = re.compile(
    r"docker compose\b[^\n`]*?\b(exec\s+segnet-prober|cp\b[^\n`]*segnet-prober)"
)


def segmented_lines_missing_project(text):
    """Return lines that drive segnet-prober via docker compose without -p chaoslab."""
    bad = []
    for lineno, line in logical_lines(text):
        for m in _SEG_COMMAND_RE.finditer(line):
            if "-p chaoslab" not in m.group(0):
                bad.append((lineno, line.strip()))
                break
    return bad


def test_segmented_exec_commands_carry_project():
    assert segmented_lines_missing_project("docker compose exec segnet-prober nmap x")
    assert not segmented_lines_missing_project(
        "docker compose -p chaoslab --profile segmented-network exec segnet-prober nmap x"
    )
    offenders = []
    seen = 0
    for path in (SEG_ORACLE, COMPARE_DISCOVERY, LAB_README):
        text = _read(path)
        seen += len(_SEG_COMMAND_RE.findall(text))
        for lineno, line in segmented_lines_missing_project(text):
            offenders.append("%s:%d: %s" % (path.relative_to(REPO), lineno, line[:160]))
    assert seen, "no segnet-prober docker compose command found; vacuous"
    assert not offenders, (
        "segnet-prober commands must carry `-p chaoslab --profile "
        "segmented-network` (lab.sh's project; the directory name is not it):\n  "
        + "\n  ".join(offenders)
    )


def _lab_tree_is_dockerignored():
    lines = [ln.strip() for ln in _read(DOCKERIGNORE).splitlines()]
    listed = any(ln.rstrip("/") == "quantum-chaos-enterprise-lab" for ln in lines)
    excepted = any(
        ln.startswith("!") and "quantum-chaos-enterprise-lab" in ln for ln in lines
    )
    return listed and not excepted


def test_no_doc_cites_dockerignored_in_image_path():
    if not _lab_tree_is_dockerignored():
        return  # the path exists in the image again; nothing to police
    offenders = []
    for path in _lab_tracked_files():
        for lineno, line in enumerate(_read(path).splitlines(), 1):
            if "/quirk/quantum-chaos-enterprise-lab/" in line:
                offenders.append("%s:%d: %s" % (path.relative_to(REPO), lineno, line.strip()))
    assert not offenders, (
        "These lines cite /quirk/quantum-chaos-enterprise-lab/, which the "
        "repo-root .dockerignore excludes from every image built from it; "
        "copy the file in with `docker compose cp` instead:\n  "
        + "\n  ".join(offenders)
    )
