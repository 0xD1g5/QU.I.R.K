"""Offline checks of the chaos lab's split DNSSEC servers (Phase 282, ORACLE-07, D-11).

``bind9-dnssec`` keeps the parent and the four child zones on one server, so a scan
there cannot tell a DS query sent to the parent from one sent to the child. The
split set serves the parent, the children and a resolver from three servers with
their own addresses. These tests need no Docker; the live proof is the scan
recorded in the phase evidence (``ds_queried`` equals the parent's address).
"""
from __future__ import annotations

import datetime
import hashlib
import os
import re
import shutil
import subprocess
from pathlib import Path

import dns.dnssec
import dns.name
import dns.rdatatype
import dns.zone
import pytest
import yaml

from tests.cli_helpers import run_fork_safe

REPO = Path(__file__).resolve().parent.parent
LAB = REPO / "quantum-chaos-enterprise-lab"
SPLIT = LAB / "bind9-split"
ZONES = SPLIT / "zones"
PARENT = "chaos.local"
CHILDREN = ("weak", "safe", "broken", "unsigned")
SIGNED = ("weak", "safe", "broken")
PARENT_IP, CHILD_IP, RESOLVER_IP, PROBER_IP = "10.90.0.10", "10.90.0.11", "10.90.0.12", "10.90.0.20"
EXPIRY_FLOOR = int(datetime.datetime(2090, 1, 1, tzinfo=datetime.timezone.utc).timestamp())
T = dns.rdatatype

# sha256 of the five files in bind9/zones at 55debfa6b: the split must not touch them.
ORIGINAL_ZONES = {
    "broken.chaos.local.zone": "903ea30f5907fb37960f08ac0dc50bd61765c5049ffa6184279428a08b19e25e",
    "chaos.local.zone": "c37fe00b71533c0683291f53b91536a1e531ad5c61eb4e376ed7fcecdfc95b31",
    "safe.chaos.local.zone": "5d8d3f130becccca890e52fe126c869878c086e26619d8c1e6012f1ee3e4e791",
    "unsigned.chaos.local.zone": "e40ac9b956025464c2fbd09d9534daaa400efae02f8279c124be55a2b207c367",
    "weak.chaos.local.zone": "9caf992dbfe9705f2801dfc8b78ad3a22bf4885284d6783ac3e24f69f6aedeb8",
}


class _AllowAll(dns.dnssec.Policy):
    """The weak zone is signed with RSASHA1 and has a SHA-1 DS on purpose."""

    def ok_to_sign(self, key):
        return True

    def ok_to_validate(self, key):
        return True

    def ok_to_create_ds(self, algorithm):
        return True

    def ok_to_validate_ds(self, algorithm):
        return True


POLICY = _AllowAll()


def _load(zone: str) -> dns.zone.Zone:
    path = ZONES / f"{zone}.zone"
    return dns.zone.from_text(
        path.read_text(encoding="utf-8"), origin=zone + ".", relativize=False, check_origin=False
    )


def _zone_names(conf: Path) -> list[str]:
    return re.findall(r'^\s*zone\s+"([^"]+)"', conf.read_text(encoding="utf-8"), re.M)


# --- the original set is untouched (D-11) ---------------------------------------


def test_original_zone_directory_is_unchanged():
    zones = LAB / "bind9" / "zones"
    got = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in zones.iterdir()}
    assert got == ORIGINAL_ZONES


# --- server configs ---------------------------------------------------------------


def test_parent_config_serves_only_the_parent_zone():
    assert _zone_names(SPLIT / "parent.conf") == [PARENT]


def test_child_config_serves_only_the_four_child_zones():
    assert sorted(_zone_names(SPLIT / "child.conf")) == sorted(f"{c}.{PARENT}" for c in CHILDREN)


def test_resolver_serves_no_zone_and_stubs_the_parent():
    text = (SPLIT / "resolver.conf").read_text(encoding="utf-8")
    zones = re.findall(r'zone\s+"([^"]+)"\s*\{([^}]*)\}', text)
    assert [z for z, _ in zones] == [PARENT]
    body = zones[0][1]
    assert "static-stub" in body
    assert PARENT_IP in body and CHILD_IP not in body


def test_zone_files_on_disk_match_the_configs():
    names = {p.name for p in ZONES.iterdir()}
    assert names == {f"{z}.zone" for z in [PARENT, *(f"{c}.{PARENT}" for c in CHILDREN)]}


# --- zone data ---------------------------------------------------------------------


def test_parent_delegates_every_child_with_glue_at_the_child_server():
    zone = _load(PARENT)
    for child in CHILDREN:
        cname = dns.name.from_text(f"{child}.{PARENT}.")
        ns = zone.get_rdataset(cname, T.NS)
        assert ns is not None, f"no delegation for {child}"
        target = dns.name.from_text(f"ns1.{child}.{PARENT}.")
        assert [r.target for r in ns] == [target]
        glue = zone.get_rdataset(target, T.A)
        assert glue is not None and [r.address for r in glue] == [CHILD_IP]
    apex_ns = zone.get_rdataset(zone.origin, T.NS)
    assert apex_ns is not None


@pytest.mark.parametrize("name", CHILDREN)
def test_child_zone_does_not_hold_the_ds(name):
    zone = _load(f"{name}.{PARENT}")
    assert zone.get_rdataset(zone.origin, T.DS) is None


@pytest.mark.parametrize("name", SIGNED)
def test_ds_matches_the_child_key_except_for_broken(name):
    parent = _load(PARENT)
    child = _load(f"{name}.{PARENT}")
    owner = dns.name.from_text(f"{name}.{PARENT}.")
    ds = parent.get_rdataset(owner, T.DS)
    assert ds is not None and len(ds) == 1
    record = list(ds)[0]
    keys = child.get_rdataset(child.origin, T.DNSKEY)
    ksks = [k for k in keys if k.flags & 1]
    assert len(ksks) == 1
    if name == "broken":
        assert record.key_tag not in {dns.dnssec.key_id(k) for k in keys}
        return
    digest, algo = (1, "SHA1") if name == "weak" else (2, "SHA256")
    assert record.digest_type == digest
    expected = dns.dnssec.make_ds(owner, ksks[0], algo, policy=POLICY)
    assert (record.key_tag, record.algorithm, record.digest) == (
        expected.key_tag,
        expected.algorithm,
        expected.digest,
    )


def test_unsigned_child_has_no_ds_in_the_parent():
    parent = _load(PARENT)
    assert parent.get_rdataset(dns.name.from_text(f"unsigned.{PARENT}."), T.DS) is None


@pytest.mark.parametrize("name", SIGNED)
def test_no_signature_expires_before_2089(name):
    zone = _load(f"{name}.{PARENT}")
    sigs = [r for _, rds in zone.iterate_rdatasets() if rds.rdtype == T.RRSIG for r in rds]
    assert sigs
    assert all(s.expiration >= EXPIRY_FLOOR for s in sigs)


def test_child_servers_address_is_in_every_child_zone():
    for child in CHILDREN:
        zone = _load(f"{child}.{PARENT}")
        a = zone.get_rdataset(dns.name.from_text(f"ns1.{child}.{PARENT}."), T.A)
        assert a is not None and [r.address for r in a] == [CHILD_IP]


def test_generator_reads_the_bind_pin_and_names_the_split():
    text = (SPLIT / "generate-zones.sh").read_text(encoding="utf-8")
    assert "../bind9/Dockerfile" in text
    assert "separate" in text.lower()


def _tracked_private_keys(repo: Path, directory: str) -> list[str]:
    """Tracked files under directory named like, or holding, a private key."""
    names = subprocess.run(
        ["git", "-C", str(repo), "ls-files", directory],
        capture_output=True, check=True, close_fds=False,
    ).stdout.decode()
    assert names.strip(), f"no tracked file under {directory}"
    found = {n for n in names.splitlines() if re.fullmatch(r"K.+\.(private|key)", Path(n).name)}
    # --cached reads the committed content, not the working tree. Exit 1 means no match.
    grep = subprocess.run(
        ["git", "-C", str(repo), "grep", "--cached", "-l", "-E",
         "-e", "Private-key-format:|-----BEGIN [A-Z ]*PRIVATE KEY-----", "--", directory],
        capture_output=True, close_fds=False,
    )
    assert grep.returncode in (0, 1), grep.stderr.decode()
    return sorted(found | set(grep.stdout.decode().splitlines()))


def test_no_private_key_material_in_the_split_directory():
    for path in SPLIT.rglob("*"):
        if path.is_file():
            assert not re.fullmatch(r"K.+\.(private|key)", path.name), path
            assert b"Private-key-format:" not in path.read_bytes(), path
    assert _tracked_private_keys(REPO, "quantum-chaos-enterprise-lab/bind9-split") == []


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("notes.txt", "Private-key-format: v1.3\n"),
        ("notes.txt", "-----BEGIN EC PRIVATE" + " KEY-----\n"),
        ("Kweak.chaos.local.+005+00001.private", "x\n"),
        ("Kweak.chaos.local.+005+00001.key", "x\n"),
    ],
)
def test_tracked_key_check_sees_a_planted_key(tmp_path, name, content):
    """282 review IN-04: the old check searched file NAMES for a content marker."""
    (tmp_path / "split").mkdir()
    (tmp_path / "split" / name).write_text(content)
    (tmp_path / "split" / "ok.zone").write_text("safe IN DNSKEY 257 3 13 abc\n")
    for args in (["init", "-q"], ["add", "-f", "split"]):
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True, close_fds=False)
    (tmp_path / "split" / name).write_text("clean in the working tree\n")  # the index still has it
    assert _tracked_private_keys(tmp_path, "split") == [f"split/{name}"]


# --- the generator replaces the zone set whole or not at all (282 review WR-05) -----

_ZONE_FILES = [f"{z}.zone" for z in [PARENT, *(f"{c}.{PARENT}" for c in CHILDREN)]]

# ``docker run`` stand-in: runs the container script here, with /out as the mounted directory.
_STUB_DOCKER = """#!/bin/sh
while [ $# -gt 0 ]; do
  case "$1" in
    -v) out=${2%:/out}; shift ;;
    -e) export "$2"; shift ;;
    -c) script=$2; shift ;;
  esac
  shift
done
printf '%s' "$script" | sed "s#/out#$out#g" > "$STUB_DIR/container.sh"
exec sh -eu "$STUB_DIR/container.sh"
"""
_STUB_TOOLS = {
    # Prints the key name and writes K<zone>.key, like dnssec-keygen.
    "dnssec-keygen": 'n=$(cat "$STUB_DIR/n" 2>/dev/null || echo 100); n=$((n + 7)); echo $n > "$STUB_DIR/n"\n'
    'for z; do :; done\nk="K$z.+013+$n"; echo "$z. IN DNSKEY stub $n" > "$k.key"; echo "$k"\n',
    # -f <out> <in> <zsk>
    "dnssec-signzone": 'while [ $# -gt 0 ]; do case "$1" in -f) f=$2; i=$3; shift;; esac; shift; done\n'
    'cat "$i" > "$f"; echo "; signed" >> "$f"\n',
    "dnssec-dsfromkey": 'k=${2%.key}; echo "z. IN DS ${k##*+} 13 2 stub"\n',
    "named-checkzone": '[ -s "$2" ]\n',
    "chown": "exit 0\n",
}


def _run_generator(tmp_path: Path, *, fail_tool: str | None = None, fail_match: str = ""):
    split = tmp_path / "bind9-split"
    split.mkdir()
    shutil.copy2(SPLIT / "generate-zones.sh", split / "generate-zones.sh")
    (tmp_path / "bind9").mkdir()
    shutil.copy2(LAB / "bind9" / "Dockerfile", tmp_path / "bind9" / "Dockerfile")
    out = tmp_path / "zones"
    out.mkdir()
    for name in _ZONE_FILES:
        (out / name).write_text(f"old {name}\n")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "docker").write_text(_STUB_DOCKER)
    for tool, body in _STUB_TOOLS.items():
        fail = f'case "$*" in *{fail_match}*) echo stub-failure >&2; exit 1;; esac\n' if tool == fail_tool else ""
        (bindir / tool).write_text("#!/bin/sh\n" + fail + body)
    for path in bindir.iterdir():
        path.chmod(0o755)
    env = {
        "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}",
        "ZONES_OUT": str(out),
        "STUB_DIR": str(tmp_path),
        "TMPDIR": str(tmp_path),
    }
    result = run_fork_safe(["/bin/sh", str(split / "generate-zones.sh")], env=env, timeout=60)
    return {p.name: p.read_text() for p in out.iterdir()}, result


def test_generator_success_replaces_all_five_zones(tmp_path):
    got, result = _run_generator(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert sorted(got) == sorted(_ZONE_FILES)
    assert [n for n in _ZONE_FILES if got[n].startswith("old ")] == []


@pytest.mark.parametrize(
    ("tool", "match"),
    [
        ("dnssec-signzone", "safe.chaos.local"),
        ("dnssec-dsfromkey", "safe.chaos.local"),
        ("named-checkzone", "unsigned.chaos.local"),
        ("chown", "zone"),
    ],
)
def test_failed_generator_run_leaves_every_zone_as_it_was(tmp_path, tool, match):
    got, result = _run_generator(tmp_path, fail_tool=tool, fail_match=match)
    assert result.returncode != 0
    assert got == {name: f"old {name}\n" for name in _ZONE_FILES}


# --- compose wiring (D-11) ---------------------------------------------------------

COMPOSE = LAB / "docker-compose.yml"
SCAN_CONFIG = LAB / "dnssec-split-scan-config.yaml"
SPLIT_SERVICES = {
    "dnssec-parent": PARENT_IP,
    "dnssec-child": CHILD_IP,
    "dnssec-resolver": RESOLVER_IP,
    "dnssec-prober": PROBER_IP,
}

# bind9-dnssec as it stood at 55debfa6b; the split must leave it alone (D-11).
BIND9_DNSSEC_AT_55DEBFA6B = {
    "build": {"context": "./bind9", "dockerfile": "Dockerfile"},
    "profiles": ["dnssec"],
    "ports": ["15353:53/udp", "15353:53/tcp"],
    "healthcheck": {
        "test": [
            "CMD-SHELL",
            "dig +short @127.0.0.1 weak.chaos.local SOA | grep -q . && dig +short @127.0.0.1 chaos.local SOA | grep -q .",
        ],
        "interval": "10s",
        "timeout": "5s",
        "retries": 5,
        "start_period": "15s",
    },
}


def _services() -> dict:
    return yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]


def _address(svc: dict) -> tuple[str, str]:
    nets = svc["networks"]
    assert isinstance(nets, dict) and len(nets) == 1, nets
    (name, cfg), = nets.items()
    return name, cfg["ipv4_address"]


def test_split_services_exist_in_profile_dnssec():
    services = _services()
    for name in SPLIT_SERVICES:
        assert name in services, f"no compose service {name}"
        assert services[name].get("profiles") == ["dnssec"], name


def test_split_services_have_distinct_static_addresses_in_one_network():
    services = _services()
    seen = {name: _address(services[name]) for name in SPLIT_SERVICES}
    assert {n for n, _ in seen.values()} and len({n for n, _ in seen.values()}) == 1
    assert {name: ip for name, (_, ip) in seen.items()} == SPLIT_SERVICES
    net = next(iter(seen.values()))[0]
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    subnets = [c["subnet"] for c in compose["networks"][net]["ipam"]["config"]]
    assert subnets == ["10.90.0.0/24"]


def test_no_split_service_publishes_a_host_port():
    services = _services()
    for name in SPLIT_SERVICES:
        assert not services[name].get("ports"), name


def test_split_servers_mount_their_own_config_and_zones():
    services = _services()
    for name, conf in (
        ("dnssec-parent", "parent.conf"),
        ("dnssec-child", "child.conf"),
        ("dnssec-resolver", "resolver.conf"),
    ):
        vols = [str(v) for v in services[name]["volumes"]]
        assert any(v.startswith(f"./bind9-split/{conf}:/etc/bind/named.conf") for v in vols), vols
        assert services[name]["platform"] == "linux/amd64"
        assert services[name]["healthcheck"]["test"], name
    for name in ("dnssec-parent", "dnssec-child"):
        vols = [str(v) for v in services[name]["volumes"]]
        assert any(v.startswith("./bind9-split/zones:/etc/bind/zones") for v in vols), vols


def test_server_image_matches_the_bind9_dockerfile_pin():
    pin = re.search(
        r"^FROM\s+(\S+)", (LAB / "bind9" / "Dockerfile").read_text(encoding="utf-8"), re.M
    ).group(1)
    services = _services()
    for name in ("dnssec-parent", "dnssec-child", "dnssec-resolver"):
        assert services[name]["image"] == pin, name


def test_healthchecks_need_an_answer_line():
    services = _services()
    for name in ("dnssec-parent", "dnssec-child", "dnssec-resolver"):
        test = " ".join(services[name]["healthcheck"]["test"])
        assert "dig +short" in test and "grep -q '^[^;]'" in test, name


@pytest.mark.parametrize("name", ["dnssec-parent", "dnssec-child", "dnssec-resolver"])
def test_healthcheck_fails_when_named_does_not_answer(tmp_path, name):
    """282 review WR-06: a refused query makes ``dig +short`` print a ``;;`` line to stdout."""
    kind, command = _services()[name]["healthcheck"]["test"]
    assert kind == "CMD-SHELL"
    dig = tmp_path / "dig"
    env = {"PATH": f"{tmp_path}{os.pathsep}/usr/bin:/bin"}
    codes = {}
    for case, body in {
        "up": 'echo "ns1. admin. 1 2 3 4 5"',
        "refused": 'echo ";; communications error to 127.0.0.1#53: connection refused"\nexit 9',
    }.items():
        dig.write_text(f"#!/bin/sh\n{body}\n")
        dig.chmod(0o755)
        codes[case] = run_fork_safe(["/bin/sh", "-c", command.replace("$$", "$")], env=env).returncode
    assert codes["up"] == 0
    assert codes["refused"] != 0


def test_child_healthcheck_fails_when_any_one_child_zone_is_missing(tmp_path):
    """282 review IN-01: runs the real check command against a stub ``dig``."""
    kind, command = _services()["dnssec-child"]["healthcheck"]["test"]
    assert kind == "CMD-SHELL"
    dig = tmp_path / "dig"
    dig.write_text(  # like dig +short: exit 0 and no output on SERVFAIL
        '#!/bin/sh\ncase "$*" in *" $DOWN.chaos.local "*) ;; *) echo "ns1. admin. 1 2 3 4 5" ;; esac\n'
    )
    dig.chmod(0o755)
    codes = {}
    for down in ("none", *CHILDREN):
        env = {"PATH": f"{tmp_path}{os.pathsep}/usr/bin:/bin", "DOWN": down}
        codes[down] = run_fork_safe(["/bin/sh", "-c", command.replace("$$", "$")], env=env).returncode
    assert codes.pop("none") == 0
    assert {down: code != 0 for down, code in codes.items()} == {c: True for c in CHILDREN}


def test_starting_the_prober_by_name_brings_up_all_three_servers():
    """282 review IN-03: follow depends_on, as compose does for ``up dnssec-prober``."""
    services = _services()
    seen: set[str] = set()
    todo = ["dnssec-prober"]
    while todo:
        name = todo.pop()
        for dep, cfg in (services[name].get("depends_on") or {}).items():
            assert cfg["condition"] == "service_healthy", (name, dep)
            if dep not in seen:
                seen.add(dep)
                todo.append(dep)
    assert seen == {"dnssec-parent", "dnssec-child", "dnssec-resolver"}


def test_addresses_agree_across_compose_configs_and_scan_config():
    resolver = (SPLIT / "resolver.conf").read_text(encoding="utf-8")
    assert f"server-addresses {{ {PARENT_IP}; }}" in resolver
    cfg = yaml.safe_load(SCAN_CONFIG.read_text(encoding="utf-8"))
    assert cfg["connectors"]["dnssec_resolver"] == RESOLVER_IP
    assert cfg["connectors"]["enable_dnssec"] is True
    assert set(cfg["connectors"]["dnssec_targets"]) == {f"{c}.{PARENT}" for c in CHILDREN}
    services = _services()
    assert _address(services["dnssec-resolver"])[1] == RESOLVER_IP


def test_prober_uses_sensor_dockerfile_and_mounts_the_scan_config_read_only():
    svc = _services()["dnssec-prober"]
    assert svc["build"]["context"] == ".."
    assert svc["build"]["dockerfile"] == "quantum-chaos-enterprise-lab/sensor.Dockerfile"
    vols = [str(v) for v in svc["volumes"]]
    assert "./dnssec-split-scan-config.yaml:/scan-config.yaml:ro" in vols
    assert not any("quirk-output" in v for v in vols), vols
    assert svc["cap_add"] == ["NET_RAW"]
    assert not svc.get("privileged")
    assert not any("docker.sock" in v for v in vols)
    assert svc["depends_on"]["dnssec-resolver"]["condition"] == "service_healthy"


def test_scan_config_writes_inside_the_container_only():
    cfg = yaml.safe_load(SCAN_CONFIG.read_text(encoding="utf-8"))
    assert cfg["output"]["directory"].startswith("/tmp/")
    assert cfg["output"]["db_path"].startswith("/tmp/")
    assert "docker compose -p chaoslab --profile dnssec exec dnssec-prober" in SCAN_CONFIG.read_text(
        encoding="utf-8"
    )


def test_original_bind9_dnssec_service_is_unchanged():
    assert _services()["bind9-dnssec"] == BIND9_DNSSEC_AT_55DEBFA6B


def test_state_check_requires_every_split_server_and_the_prober():
    from tests.chaos_lab_state import EXPECTED_STATE

    assert EXPECTED_STATE["dnssec"] == {
        "bind9-dnssec": "healthy",
        "dnssec-parent": "healthy",
        "dnssec-child": "healthy",
        "dnssec-resolver": "healthy",
        "dnssec-prober": "running",
    }
