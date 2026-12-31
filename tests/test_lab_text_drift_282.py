"""Phase 282 (ORACLE-08, ORACLE-10; D-13, D-14): lab text gates.

Three facts that drifted and are cheap to check without Docker:

1. The oracle, guide and lab README name findings by the title the evaluator
   emits, not by the retired titles the 261012 drift todo listed.
2. The gRPC lab's version text (grpc-go version, go directive) equals what
   ``labs/grpc-tls/go.mod`` says. Every expected value is parsed from go.mod
   at run time.
3. The operator-built ``labs/grpc-tls/grpc-tls`` binary is gitignored while
   the sources next to it are not.

S/MIME text must also carry a measured result, not an "unverified-live" note.
"""
import re
import shutil
from pathlib import Path

from tests.cli_helpers import run_fork_safe

REPO = Path(__file__).resolve().parent.parent
LAB = REPO / "quantum-chaos-enterprise-lab"
ORACLE = LAB / "expected_results_v4.md"
LAB_README = LAB / "README.md"
GUIDE = REPO / "docs" / "chaos-lab.md"
GRPC_DIR = REPO / "labs" / "grpc-tls"
GO_MOD = GRPC_DIR / "go.mod"
DOCKERFILE = GRPC_DIR / "Dockerfile"

_GIT = shutil.which("git") or "/usr/bin/git"

# Titles the drift todo (261012) recorded as wrong. The code emits the
# "Plaintext ... listener" forms (broker evaluator).
RETIRED_TITLES = [
    "Kafka plaintext listener detected",
    "AMQP plaintext listener detected",
    "Redis plaintext listener (no authentication)",
    "Weak cipher suite on database TLS endpoint",
]
RETIRED_FUZZ_TAGS = ["HSTS_MISSING", "HTTP_ONLY_CRED", "ALG_CONFUSION"]


def _read(path):
    return path.read_text(encoding="utf-8")


def retired_title_hits(text):
    """Return retired finding titles named as findings in text.

    A line that says the title never existed (it contains 'None of that' or
    'no scanner' history) is not a hit.
    """
    hits = []
    for line in text.splitlines():
        lowered = line.lower()
        if "none of that" in lowered or "neither finding title" in lowered:
            continue
        for title in RETIRED_TITLES:
            if title in line:
                hits.append(title)
    return hits


def test_retired_title_check_self_check():
    assert retired_title_hits('risk: "Kafka plaintext listener detected" (HIGH)')
    assert not retired_title_hits('risk: "Plaintext Kafka listener detected" (HIGH)')
    assert not retired_title_hits("None of that exists: 'Weak cipher suite on database TLS endpoint'")


def test_no_retired_finding_titles_in_lab_text():
    offenders = []
    for path in (ORACLE, LAB_README, GUIDE):
        for title in retired_title_hits(_read(path)):
            offenders.append("%s: %s" % (path.relative_to(REPO), title))
    assert not offenders, "retired finding titles still named: %r" % offenders


def test_fuzz_tags_are_not_finding_names_in_oracle_tables():
    """Oracle table rows name fuzz findings by the lower-case kind the code emits."""
    offenders = []
    for lineno, line in enumerate(_read(ORACLE).splitlines(), 1):
        if not line.startswith("|"):
            continue
        for tag in RETIRED_FUZZ_TAGS:
            if tag in line:
                offenders.append("expected_results_v4.md:%d: %s" % (lineno, tag))
    assert not offenders, offenders


def _go_mod_versions():
    text = _read(GO_MOD)
    grpc = re.search(r"google\.golang\.org/grpc\s+(v\d+\.\d+\.\d+)", text)
    go = re.search(r"^go\s+(\d+\.\d+(?:\.\d+)?)\s*$", text, re.MULTILINE)
    assert grpc and go, "go.mod no longer carries a grpc require and a go directive"
    return grpc.group(1), go.group(1)


def _grpc_oracle_section():
    text = _read(ORACLE)
    start = text.index("## Profile: grpc-tls")
    nxt = text.find("\n## ", start + 5)
    return text[start : nxt if nxt != -1 else len(text)]


def _readme_grpc_row():
    rows = [ln for ln in _read(LAB_README).splitlines() if ln.startswith("| grpc-tls ")]
    assert len(rows) == 1, "expected one grpc-tls row in the lab README, got %d" % len(rows)
    return rows[0]


def _grpc_texts():
    return {
        "oracle": _grpc_oracle_section(),
        "readme": _readme_grpc_row(),
        "dockerfile": _read(DOCKERFILE),
    }


def test_grpc_version_text_matches_go_mod():
    grpc_ver, go_ver = _go_mod_versions()
    problems = []
    for name, text in _grpc_texts().items():
        for found in re.findall(r"grpc(?:-go)?\s+(v\d+\.\d+\.\d+)", text):
            if found != grpc_ver:
                problems.append("%s names grpc %s, go.mod has %s" % (name, found, grpc_ver))
        for found in re.findall(r"\bgo (?:directive )?`?(\d+\.\d+\.\d+)", text):
            if found != go_ver:
                problems.append("%s names go %s, go.mod has %s" % (name, found, go_ver))
    texts = _grpc_texts()
    assert grpc_ver in texts["oracle"], "oracle no longer states the grpc version"
    assert not problems, problems


def test_guide_grpc_section_lists_the_self_signed_finding():
    text = _read(GUIDE)
    start = text.index("### 3.31 grpc-tls Profile")
    end = text.find("\n### ", start + 5)
    section = text[start : end if end != -1 else len(text)]
    assert re.search(r"self-signed", section, re.IGNORECASE), (
        "guide 3.31 omits the HIGH self-signed certificate finding"
    )
    assert "returns 1 MEDIUM RSA-2048" not in section, "guide 3.31 still says the scan has only one MEDIUM finding"


def test_smime_text_carries_a_measured_result():
    for path in (GUIDE, ORACLE):
        assert "unverified-live" not in _read(path), (
            "%s still says the S/MIME rows are unverified-live" % path.relative_to(REPO)
        )


def _check_ignore(rel):
    result = run_fork_safe([_GIT, "-C", str(REPO), "check-ignore", "-q", rel], check=False)
    return result.returncode == 0


def test_grpc_binary_is_ignored_but_sources_are_not():
    assert _check_ignore("labs/grpc-tls/grpc-tls"), "the built binary is not gitignored"
    assert not _check_ignore("labs/grpc-tls/main.go"), "main.go must stay tracked"
    assert not _check_ignore("labs/grpc-tls/go.mod"), "go.mod must stay tracked"


def test_every_lab_doc_gives_the_measured_snmp_confidence():
    """The v2c vendor comes from the sysDescr text, so the scan reports medium, not high."""
    docs = {
        "readme": LAB_README,
        "guide": REPO / "docs" / "chaos-lab.md",
        "oracle": REPO / "quantum-chaos-enterprise-lab" / "expected_results_hwcompat.md",
    }
    for name, path in docs.items():
        text = _read(path).replace("`", "")
        found = re.findall(r"fingerprint_method=snmp,?\s+confidence=(\w+)", text)
        assert found, "%s no longer states the SNMP confidence" % name
        assert set(found) == {"medium"}, (name, found)
