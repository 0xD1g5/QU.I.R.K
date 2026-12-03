"""Standing guard: no chaos-lab private key is tracked in git (Phase 246 SECH-06).

Phase 246 untracked every lab key and paired certificate; ``gen_lab_certs.sh``
generates them at bring-up. What this checks:

* **Scan set.** The CONTENTS of every git-TRACKED regular file under
  ``quantum-chaos-enterprise-lab/`` and ``labs/`` (``git ls-files -z``), with no
  extension filter, so a key renamed to ``.txt`` or pasted into a script is seen.
* **Flagged.** Any PEM private-key armor (``PRIVATE KEY``, ``RSA/EC/DSA/
  ENCRYPTED/OPENSSH PRIVATE KEY``, ``PGP PRIVATE KEY BLOCK``), a PuTTY
  ``PuTTY-User-Key-File-`` header, a DER private key (``load_der_private_key``
  parses it, or reports it password-protected), a PKCS#12/PFX structure, or a
  JKS/JCEKS keystore magic, in any file. Phase 246 code review WR-08 widened
  this from PEM armor only.
* **Accepted.** Exactly the blocks pinned in ``ALLOWLIST`` (path -> sha256 of
  the one block that file may carry). Any other private-key marker in an
  allowlisted file is flagged, and the pinned block must stay an
  ``RSA PRIVATE KEY`` whose base64 body is too short to be any real key, so a
  real key pasted into the decoy (encrypted or OpenSSH ones included) still
  trips the gate.
* **Floors.** The scan must see a non-trivial number of files, the allowlisted
  file must actually have been read, and each allowlisted path must still be
  tracked (a stale allowlist fails).
"""
from __future__ import annotations

import base64
import hashlib
import re
import shutil
from pathlib import Path

import pytest

from tests.cli_helpers import run_fork_safe

REPO = Path(__file__).resolve().parent.parent
ROOTS = ("quantum-chaos-enterprise-lab", "labs")

# path -> (reason, sha256 of the single private-key block the file may carry).
ALLOWLIST = {
    "quantum-chaos-enterprise-lab/source/seed.sh": (
        "truncated semgrep decoy, source-scanner target",
        "5904b97ffaad6999ab6dc1b612e087574af8896c0d66a741cc2a7598c1a50f38",
    ),
}

# PEM armor: PRIVATE KEY, RSA/EC/DSA/ENCRYPTED/OPENSSH PRIVATE KEY, and PGP's
# "PRIVATE KEY BLOCK" (whose trailing " BLOCK" defeated the old pattern).
MARKER_RE = re.compile(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----")
BLOCK_RE = re.compile(
    rb"-----BEGIN ([A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?)-----.*?(?:-----END \1-----|\Z)", re.S
)
PUTTY_RE = re.compile(rb"PuTTY-User-Key-File-\d+:")
# Java keystores: JKS 0xFEEDFEED, JCEKS 0xCECECECE.
KEYSTORE_MAGIC = (b"\xfe\xed\xfe\xed", b"\xce\xce\xce\xce")
# PKCS#12 PFX: SEQUENCE { INTEGER 3, ContentInfo { OID pkcs7-data | signedData ...
_PKCS7_OIDS = (b"\x06\x09\x2a\x86\x48\x86\xf7\x0d\x01\x07\x01",
               b"\x06\x09\x2a\x86\x48\x86\xf7\x0d\x01\x07\x02")
# A real RSA key's base64 body is >= ~600 chars (RSA-1024 PKCS#1 is ~608 bytes
# of DER); the decoy is two lines.
DECOY_MAX_DER_BYTES = 200

# Measured 2026-12-02 after the untrack: see 246-05-SUMMARY.md.
FILE_FLOOR = 120


def _tracked() -> list[str]:
    git = shutil.which("git") or "/usr/bin/git"
    r = run_fork_safe([git, "-C", str(REPO), "ls-files", "-z", "--", *ROOTS], check=True)
    return [p for p in r.stdout.split("\0") if p]


def _is_pkcs12(data: bytes) -> bool:
    if not data.startswith(b"\x30"):
        return False
    head = data[:40]
    return b"\x02\x01\x03\x30" in head and any(oid in head for oid in _PKCS7_OIDS)


def _der_private_key(data: bytes) -> bool:
    """True when the bytes are a DER private key (plain or password-protected)."""
    if not data.startswith(b"\x30"):
        return False
    from cryptography.hazmat.primitives.serialization import load_der_private_key

    try:
        load_der_private_key(data, password=None)
    except TypeError:
        return True  # "password was not given but private key is encrypted"
    except Exception:
        return False
    return True


def _pem_blocks(data: bytes) -> list[bytes]:
    return [m.group(0) for m in BLOCK_RE.finditer(data)]


def _private_key_reasons(rel: str, data: bytes) -> list[str]:
    """Why ``data`` (tracked at ``rel``) holds private-key material; [] if clean."""
    reasons: list[str] = []
    pinned = ALLOWLIST.get(rel, (None, None))[1]
    for block in _pem_blocks(data):
        if pinned is None or hashlib.sha256(block).hexdigest() != pinned:
            reasons.append("PEM private-key block")
            break
    if MARKER_RE.search(data) and not _pem_blocks(data):
        reasons.append("PEM private-key marker")
    if PUTTY_RE.search(data):
        reasons.append("PuTTY private key")
    if data[:4] in KEYSTORE_MAGIC:
        reasons.append("Java keystore")
    if _is_pkcs12(data):
        reasons.append("PKCS#12/PFX")
    if _der_private_key(data):
        reasons.append("DER private key")
    return reasons


def _scan() -> tuple[list[str], int, set[str]]:
    offenders: list[str] = []
    seen: set[str] = set()
    count = 0
    for rel in _tracked():
        f = REPO / rel
        if not f.is_file() or f.is_symlink():
            continue
        data = f.read_bytes()
        count += 1
        if rel in ALLOWLIST:
            seen.add(rel)
        reasons = _private_key_reasons(rel, data)
        if reasons:
            offenders.append(f"{rel} ({', '.join(reasons)})")
    return offenders, count, seen


def test_no_tracked_lab_private_key():
    offenders, _, _ = _scan()
    assert not offenders, (
        "Tracked lab file(s) hold a PEM private key; untrack them and let "
        f"scripts/gen_lab_certs.sh generate them: {offenders}"
    )


def _decoy_body(block: bytes) -> bytes:
    lines = block.splitlines()
    return b"".join(line.strip() for line in lines[1:-1])


def test_allowlisted_blocks_are_the_pinned_decoy():
    """WR-08: the allowlist accepts one exact block per file, not "anything
    load_pem_private_key happens to reject" (an ENCRYPTED or OPENSSH key
    raises too). The pinned block must stay a too-short RSA decoy."""
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    for rel, (_reason, digest) in ALLOWLIST.items():
        data = (REPO / rel).read_bytes()
        blocks = _pem_blocks(data)
        assert blocks, f"{rel} no longer contains a decoy block; drop it from ALLOWLIST"
        assert len(blocks) == 1, f"{rel} carries {len(blocks)} private-key blocks, 1 allowed"
        block = blocks[0]
        assert hashlib.sha256(block).hexdigest() == digest, (
            f"{rel}: the private-key block changed; it is no longer the pinned decoy"
        )
        assert block.startswith(b"-----BEGIN RSA PRIVATE KEY-----\n")
        assert block.endswith(b"-----END RSA PRIVATE KEY-----")
        der = base64.b64decode(_decoy_body(block) + b"==", validate=False)
        assert len(der) < DECOY_MAX_DER_BYTES, f"{rel}: decoy body is key-sized"
        with pytest.raises(ValueError):
            load_pem_private_key(block, password=None)


def test_scan_is_not_vacuous():
    _, count, seen = _scan()
    assert count >= FILE_FLOOR, f"only {count} tracked files scanned"
    assert seen == set(ALLOWLIST), f"allowlisted path(s) not read: {set(ALLOWLIST) - seen}"


def test_allowlist_entries_exist():
    tracked = set(_tracked())
    stale = [p for p in ALLOWLIST if p not in tracked]
    assert not stale, f"allowlist entries no longer tracked: {stale}"


def test_detector_flags_private_key_marker():
    assert MARKER_RE.search(b"x\n-----BEGIN RSA PRIVATE KEY-----\n")
    assert MARKER_RE.search(b"-----BEGIN PRIVATE KEY-----")
    assert not MARKER_RE.search(b"-----BEGIN CERTIFICATE-----")


def _real_keys() -> dict[str, bytes]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec, rsa

    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=1024)
    ec_key = ec.generate_private_key(ec.SECP256R1())
    pem, der = serialization.Encoding.PEM, serialization.Encoding.DER
    p8, trad = serialization.PrivateFormat.PKCS8, serialization.PrivateFormat.TraditionalOpenSSL
    none, pw = serialization.NoEncryption(), serialization.BestAvailableEncryption(b"pw")
    from cryptography.hazmat.primitives.serialization import pkcs12

    return {
        "pem-pkcs8": rsa_key.private_bytes(pem, p8, none),
        "pem-rsa": rsa_key.private_bytes(pem, trad, none),
        "pem-ec": ec_key.private_bytes(pem, trad, none),
        "pem-encrypted": rsa_key.private_bytes(pem, p8, pw),
        "pem-openssh": ec_key.private_bytes(pem, serialization.PrivateFormat.OpenSSH, none),
        "der-pkcs8": rsa_key.private_bytes(der, p8, none),
        "der-pkcs1": rsa_key.private_bytes(der, trad, none),
        "der-encrypted": rsa_key.private_bytes(der, p8, pw),
        "pkcs12": pkcs12.serialize_key_and_certificates(b"k", rsa_key, None, None, none),
        "pkcs12-encrypted": pkcs12.serialize_key_and_certificates(b"k", rsa_key, None, None, pw),
        "putty": b"PuTTY-User-Key-File-3: ssh-ed25519\nEncryption: none\n",
        "pgp": b"-----BEGIN PGP PRIVATE KEY BLOCK-----\n\nlQOYBF...\n"
               b"-----END PGP PRIVATE KEY BLOCK-----\n",
        "jks": b"\xfe\xed\xfe\xed\x00\x00\x00\x02",
    }


@pytest.mark.parametrize("kind", sorted(_real_keys()))
def test_detector_flags_every_key_shape(kind):
    """WR-08: DER, PKCS#12, encrypted, OpenSSH, PuTTY, PGP and JKS keys are all
    flagged as a file of their own; the text shapes are also flagged when
    pasted into the allowlisted decoy file (a binary key is a file, not text
    that can be pasted into a shell script)."""
    data = _real_keys()[kind]
    assert _private_key_reasons("labs/x/anything.bin", data), kind
    if kind.startswith(("pem-", "putty", "pgp")):
        decoy = next(iter(ALLOWLIST))
        pasted = (REPO / decoy).read_bytes() + b"\n" + data
        assert _private_key_reasons(decoy, pasted), kind


def test_detector_ignores_certificates():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    import datetime as dt

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "c")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(1)
            .not_valid_before(now).not_valid_after(now + dt.timedelta(days=1))
            .sign(key, hashes.SHA256()))
    for enc in (serialization.Encoding.PEM, serialization.Encoding.DER):
        assert _private_key_reasons("labs/x/c", cert.public_bytes(enc)) == []
