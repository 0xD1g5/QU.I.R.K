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
import shutil
from pathlib import Path

import yaml

from tests.cli_helpers import run_fork_safe

REPO = Path(__file__).resolve().parent.parent
# Absolute git path: run_fork_safe refuses a bare command name (a PATH lookup
# falls back to the fork() path that crashes on macOS, 164-FINDING-fork-crash).
_GIT = shutil.which("git") or "/usr/bin/git"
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

# `quirk serve` takes --port, --host, --no-open and --insecure; it finds the
# canonical DB itself. A dated history sentence ("... until 2026-09-14 ...")
# may quote the retired form, so a line with `until <date>` is exempt.
_SERVE_LINE_LIVE = re.compile(r"^(?!.*\buntil \d{4}-\d{2}-\d{2}).*\bquirk\s+serve\b")

RETIRED_PATTERNS = [
    ("--snmp-community flag", re.compile(r"--snmp-community\b"), None),
    ("run_scan.py --target/--targets", re.compile(r"run_scan\.py\s+--targets?\b"), None),
    ("--ports flag on a scan line", re.compile(r"--ports\b"), _QUIRK_OR_RUN_SCAN),
    ("sensor push --target", re.compile(r"sensor push\s+--target\b"), None),
    ("quirk serve --db-path", re.compile(r"--db-path\b"), _SERVE_LINE_LIVE),
    ("sensor merge --output-dir", re.compile(r"sensor merge\b[^\n]*--output-dir"), None),
    (
        "--output/--output-dir on a top-level scan line",
        re.compile(r"--output(-dir)?(?![\w-])"),
        _SCAN_INVOCATION,
    ),
]

_BARE_TARGETS_FILE = re.compile(r"\bquirk\s+--targets-file\b")


# A flag named right after "no" is a negative statement ("takes no
# `--output-dir`"), not an invocation (254-04: UAT-163-02/-04 steps say so).
_NEGATED_BEFORE = re.compile(r"\bno\s+`?$")


def _affirmative_match(pattern, line):
    return any(
        not _NEGATED_BEFORE.search(line[: m.start()]) for m in pattern.finditer(line)
    )


def retired_hits(line):
    """Return the names of every retired CLI form found on one logical line."""
    hits = []
    for name, pattern, requires in RETIRED_PATTERNS:
        if _affirmative_match(pattern, line) and (requires is None or requires.search(line)):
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
    out = run_fork_safe(
        [_GIT, "-C", str(REPO), "ls-files", "quantum-chaos-enterprise-lab"], check=True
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
            entry = re.sub(r"\$\{[A-Za-z_][A-Za-z0-9_]*:-([^}]*)\}", r"\1", entry)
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
        "# from the host:  quirk serve --db-path quirk-output/quirk.db",
        "#   quirk serve --db-path quirk-output/quirk.db",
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
        "**`quirk serve` has no `--db-path` flag** (its only options are `--port`)",
        "`quirk serve --db-path quirk-output/quirk.db` until 2026-09-14 — that command exits 2",
        "quirk serve --port 8000",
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
    # Precondition, asserted rather than silently passed: if the lab tree is ever
    # shipped in the image again, revisit this check instead of letting it pass vacuously.
    assert _lab_tree_is_dockerignored(), (
        ".dockerignore no longer excludes quantum-chaos-enterprise-lab; revisit this check"
    )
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


# ---------------------------------------------------------------------------
# LAB-07 part B (254-04, D-01..D-03): labs/, docs/chaos-lab.md, UAT steps
# ---------------------------------------------------------------------------
CHAOS_LAB_GUIDE = REPO / "docs" / "chaos-lab.md"
UAT_SERIES = REPO / "docs" / "UAT-SERIES.md"

# Same fence anchor tests/test_chaos_lab_config_example_loads.py uses.
_CORE_EXAMPLE_RE = re.compile(r"```yaml\n# config-lab-core\.yaml\n(.*?)```", re.DOTALL)

# A case's Prerequisites/Steps block runs from its label line (inclusive,
# 254-CONTEXT A-06: UAT-Q-53-01's hit sits on the label line itself) to the
# next `**Label:**` line or `### ` heading. Header history, Notes, Results and
# Pass Criteria are never scanned, so dated history is never rewritten.
_UAT_BLOCK_START = re.compile(r"^\*\*(Prerequisites|Steps):\*\*")
_UAT_BLOCK_END = re.compile(r"^(\*\*[A-Za-z][^*\n]*:\*\*|### )")
_UAT_HEADING = re.compile(r"^### (UAT-[\w.-]+)")

# 254-CONTEXT A-02: in UAT-SERIES a bare `quirk --targets-file` is a valid
# interactive-wizard invocation (the scope decision recorded for D-03); only
# cases that drive the lab expecting an unattended scan were fixed, after an
# audit of every occurrence. So the UAT leg drops that one pattern.
_UAT_EXCLUDED_HITS = {"quirk --targets-file with no --config"}


def _labs_doc_files():
    out = run_fork_safe(
        [_GIT, "-C", str(REPO), "ls-files", "labs"], check=True
    ).stdout
    files = [
        REPO / p
        for p in out.splitlines()
        if Path(p).name in ("README.md", "expected_results.md")
    ]
    assert files, "git ls-files found no labs/*/README.md or expected_results.md; vacuous"
    return files


def uat_step_blocks(text):
    """Return [(case_id, label, [(lineno, line), ...])] for every
    Prerequisites/Steps block, label line included."""
    blocks = []
    case_id = None
    current = None
    for lineno, line in enumerate(text.splitlines(), 1):
        heading = _UAT_HEADING.match(line)
        start = _UAT_BLOCK_START.match(line)
        if current is not None and (heading or start or _UAT_BLOCK_END.match(line)):
            blocks.append(current)
            current = None
        if heading:
            case_id = heading.group(1)
        if start:
            current = (case_id, start.group(1), [(lineno, line)])
        elif current is not None:
            current[2].append((lineno, line))
    if current is not None:
        blocks.append(current)
    return blocks


def uat_step_offenders(text):
    """Retired CLI forms and project-less segnet-prober commands inside
    Prerequisites/Steps blocks only."""
    offenders = []
    for case_id, label, lines in uat_step_blocks(text):
        block_text = "\n".join(line for _, line in lines)
        first = lines[0][0]
        for rel, line in logical_lines(block_text):
            hits = [h for h in retired_hits(line) if h not in _UAT_EXCLUDED_HITS]
            for hit in hits:
                offenders.append(
                    "%s %s :%d [%s] %s" % (case_id, label, first + rel - 1, hit, line.strip()[:160])
                )
        for rel, line in segmented_lines_missing_project(block_text):
            offenders.append(
                "%s %s :%d [segnet-prober without -p chaoslab] %s"
                % (case_id, label, first + rel - 1, line[:160])
            )
    return offenders


def _core_example_ports(text):
    m = _CORE_EXAMPLE_RE.search(text)
    assert m, "docs/chaos-lab.md has no ```yaml fence starting `# config-lab-core.yaml`"
    return list(yaml.safe_load(m.group(1))["scan"]["ports_tls"])


def test_no_retired_cli_forms_in_labs():
    offenders = []
    for path in _labs_doc_files():
        for lineno, line in logical_lines(_read(path)):
            for hit in retired_hits(line):
                offenders.append(
                    "%s:%d: [%s] %s"
                    % (path.relative_to(REPO), lineno, hit, line.strip()[:160])
                )
    assert not offenders, (
        "labs/ docs cite CLI forms the live CLI does not have (a bare "
        "`quirk --targets-file` starts the interactive wizard); use "
        "`quirk --targets-file <file> --config <config.yaml>`:\n  "
        + "\n  ".join(offenders)
    )


def test_no_retired_cli_forms_in_chaos_lab_guide():
    offenders = []
    text = _read(CHAOS_LAB_GUIDE)
    for lineno, line in logical_lines(text):
        for hit in retired_hits(line):
            offenders.append("docs/chaos-lab.md:%d: [%s] %s" % (lineno, hit, line.strip()[:160]))
    for lineno, line in segmented_lines_missing_project(text):
        offenders.append("docs/chaos-lab.md:%d: [segnet-prober without -p chaoslab] %s" % (lineno, line[:160]))
    assert not offenders, (
        "docs/chaos-lab.md cites CLI forms the live CLI does not have:\n  "
        + "\n  ".join(offenders)
    )


def test_no_retired_cli_forms_in_uat_steps():
    text = _read(UAT_SERIES)
    blocks = uat_step_blocks(text)
    steps = [b for b in blocks if b[1] == "Steps"]
    assert len(steps) > 500, (
        "the UAT block extractor found only %d Steps blocks; it has stopped "
        "matching docs/UAT-SERIES.md and the gate would be vacuous" % len(steps)
    )
    offenders = uat_step_offenders(text)
    assert not offenders, (
        "UAT Prerequisites/Steps cite CLI forms the live CLI does not have; "
        "rewrite the steps (never the Result line) to the real CLI:\n  "
        + "\n  ".join(offenders)
    )


def test_chaos_lab_core_example_equals_config():
    doc_ports = _core_example_ports(_read(CHAOS_LAB_GUIDE))
    file_ports = list(yaml.safe_load(_read(CORE_SCAN_CONFIG))["scan"]["ports_tls"])
    assert file_ports, "config-lab-core.yaml has an empty scan.ports_tls; vacuous"
    assert doc_ports == file_ports, (
        "docs/chaos-lab.md §3.1's config-lab-core.yaml example lists ports_tls "
        "%r, but quantum-chaos-enterprise-lab/scan-configs/config-lab-core.yaml "
        "lists %r" % (doc_ports, file_ports)
    )


def test_lab07_part_b_self_check():
    """Planted cases for the labs/, guide and UAT legs (254-04)."""
    allowed = [
        # docs/UAT-SERIES.md ~:19927 negative statement
        "`run_scan.py` takes no positional targets and no `--output-dir` — targets come from",
        # header history at :658 (outside any Steps block in the real file)
        "scheduler_cmd drops --target/--output from run_scan subprocess (unrecognized arguments)",
        # reworded labs/email/README.md comment
        "# a targets-file run alone will not reach the lab's",
    ]
    flagged = [
        "quirk sensor merge --output-dir /tmp/x",
        "python run_scan.py --host localhost --output /tmp/r.html",
    ]
    # The negation exemption is per match: an affirmative use on the same
    # line is still caught.
    flagged.append("run_scan.py takes no `--output-dir`; quirk --config c --output-dir x")
    wrongly = [(a, retired_hits(a)) for a in allowed if retired_hits(a)]
    missed = [f for f in flagged if not retired_hits(f)]
    assert not wrongly, "allowed lines wrongly flagged: %r" % wrongly
    assert not missed, "retired lines not flagged: %r" % missed

    planted = "\n".join([
        "**Last Updated:** 2026-01-01 — run_scan.py --target x --ports 443 was retired",
        "",
        "### UAT-900-01: planted",
        "",
        "**Prerequisites:** run `python run_scan.py --target localhost` first",
        "",
        "**Steps:**",
        "1. Run: `quirk sensor merge --output-dir /tmp/m`",
        "2. Run: `docker compose exec segnet-prober nmap x`",
        "3. Run: `quirk --targets-file t.txt`",
        "",
        "**Expected:** nothing; `run_scan.py --targets t` in Expected is not scanned",
        "**Notes:** quirk --snmp-community public was the old form",
        "**Result:** - [x] PASS  - [ ] FAIL  - [ ] SKIP",
    ])
    blocks = uat_step_blocks(planted)
    assert [(b[0], b[1]) for b in blocks] == [
        ("UAT-900-01", "Prerequisites"),
        ("UAT-900-01", "Steps"),
    ]
    offenders = uat_step_offenders(planted)
    joined = "\n".join(offenders)
    assert "run_scan.py --target/--targets" in joined and ":5 " in joined  # label line counts
    assert "sensor merge --output-dir" in joined
    assert "segnet-prober without -p chaoslab" in joined
    assert "targets-file" not in joined  # A-02: wizard form allowed in UAT
    assert "snmp-community" not in joined  # Notes never scanned
    assert len(offenders) == 3, offenders

    example = "```yaml\n# config-lab-core.yaml\nscan:\n  ports_tls: [443, 8443]\n```\n"
    assert _core_example_ports(example) == [443, 8443]
