"""GET /api/scan/latest — returns the most recent scan session's full results."""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from quirk.errors import format_error
from quirk.dashboard.api.middleware.auth import require_auth
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from quirk.dashboard.api._timestamp_utils import stamp_utc_iso
from quirk.dashboard.api.deps import get_db, _default_db_path
from quirk.reports.content_model import SCORE_FAILED_STATEMENT
from quirk.reports.coverage import load_scan_coverage
from quirk.scanner.jwt_scanner import ADVISORY_JWKS_VERIFY_DISABLED
from quirk.scanner import hw_cve  # Phase 142 CVE-01: firmware CVE correlation
# RVW-002: share the report engine's tri-state chain-verification logic rather
# than reimplementing it here. Two implementations of 'did the chain verify?'
# is how the two surfaces drifted apart in the first place.
from quirk.engine.findings_evaluator import _chain_verified, runs_tls_certificate_checks
from quirk.util.broker_detail import UNCONFIRMED_SENTENCE, broker_type_unconfirmed  # Phase 277 DETECT-17
# Phase 265 D-16/D-17: the Motion tab's email rows use the evaluator's own
# predicates and text source, so the two surfaces cannot disagree.
from quirk.engine.findings_evaluator import (
    BROKER_PROTOCOLS,
    BROKER_TLS_PROTOCOLS,
    EMAIL_PROTOCOLS,
    is_non_pfs_email_row,
    is_starttls_downgrade_row,
    is_starttls_not_offered_row,
    starttls_not_offered_text,
)
from quirk.intelligence.evidence import is_unanswered_email_probe
from quirk.util.weak_crypto import has_weak_tls_suite  # Phase 278 A-IN-01
from quirk.scanner.tls_suite_check import weak_suite_text  # Phase 278 D-18/D-45; Phase 279 D-13: the evaluator's text
from quirk.dashboard.api.endpoint_diff import changed_endpoint_reasons
from quirk.dashboard.api.schemas import (
    BurndownBucket,
    CbomComponent,
    CertItem,
    ClosureBurndown,
    CompareEndpoint,
    CompareFinding,
    CompareResponse,
    CompareScanSummary,
    ConfidenceData,
    DarFinding,
    FindingCounts,
    FindingItem,
    HardwareComponent,
    HardwareFinding,
    IdentityFinding,
    MotionFinding,
    PartialFailureEntry,
    RoadmapData,
    RoadmapEdge,
    RoadmapNode,
    ScanCoveragePhase,
    ScanCoverageResponse,
    ScanLatestResponse,
    ScanMeta,
    ScanSession,
    ScoreData,
    SubScores,
    SubscoreDelta,
)
from quirk.dashboard.api.routes.hardware_drift import build_device_lookup, serialize_drift_event
from quirk.models import (
    CryptoEndpoint,
    HardwareDevice,
    HardwareDriftEvent,
    RemediationItem,
    RemediationItemFingerprint,
    ScanClosureState,
    ScanJob,
)
from quirk.dashboard.api.hardware_findings import (
    project_hardware_components,
    project_hardware_findings,
)
from quirk.models_util import scan_hardware_devices
from quirk.intelligence.closure_disclosure import (
    CLOSURE_NOT_RECORDED,
    closure_refusal_from_reason_key,
)
from quirk.intelligence.calibration import (
    calibration_note,
    is_sensor_origin,
    resolve_scan_calibration,
    resolve_sensor_session_calibration,
)
from quirk.intelligence.evidence import build_evidence_summary
from quirk.intelligence.score_lift import compute_item_lifts, compute_projected_score
from quirk.intelligence.scoring import compute_readiness_score
from quirk.intelligence.scan_completion import (
    incomplete_scan_run_ids,
    running_scan_run_ids,
    session_status,
)
from quirk.intelligence.trends import (
    _count_findings_by_bucket,
    index_findings,
    severity_rank,
)
from quirk.engine.findings_evaluator import evaluate_identity_endpoints, evaluate_protocol_service_endpoints
from quirk.util.openapi_rows import display_host, host_without_port, source_label  # Phase 278 D-51
from quirk.util.safe_exc import safe_str
from quirk.util.tls_rows import is_pqc_probe_row  # Phase 257 SCORE-20 (D-20)

logger = logging.getLogger(__name__)


def _resolve_output_dir() -> Path:
    """Resolve QUIRK_OUTPUT_DIR env var with path-traversal guard.

    Phase 75 / WR-15 / D-16 — mirrors Phase 58 / CR-01 precedent in
    quirk/cli/init_cmd.py:21-40 (realpath + CWD-descent + ``..`` reject +
    isdir + readable). Raises ValueError on any guard failure.
    """
    raw = os.environ.get("QUIRK_OUTPUT_DIR", "./quirk-output")
    cwd_real = os.path.realpath(os.getcwd())
    out_real = os.path.realpath(raw)
    if ".." in os.path.normpath(raw).split(os.sep):
        raise ValueError(
            f"QUIRK_OUTPUT_DIR contains traversal segments: {raw!r}"
        )
    if not (out_real.startswith(cwd_real + os.sep) or out_real == cwd_real):
        raise ValueError(
            f"QUIRK_OUTPUT_DIR resolves outside CWD: {raw!r}"
        )
    if not Path(out_real).is_dir():
        raise ValueError(
            f"QUIRK_OUTPUT_DIR is not a directory: {raw!r}"
        )
    if not os.access(out_real, os.R_OK):
        raise ValueError(
            f"QUIRK_OUTPUT_DIR is not readable: {raw!r}"
        )
    return Path(out_real)


router = APIRouter(dependencies=[Depends(require_auth)])

# Phase 38 (D-01) / Phase 256 D-06: SESSION_BRACKET moved to the FastAPI-free
# _timestamp_utils so finding_derivation.py can share it; re-exported here.
from quirk.dashboard.api._timestamp_utils import SESSION_BRACKET  # noqa: E402,F401

# Phase 236 D-10: the derivation block moved to a FastAPI-free module; re-exported
# here so existing importers (and test patches by name lookups on scan) keep working.
from quirk.dashboard.api.finding_derivation import (  # noqa: F401
    _QS_DISPLAY,
    _derive_findings,
    _derive_identity_findings,
    derive_identity_check_states,
    derive_dashboard_finding_items,
    derive_dashboard_scoring_findings,
    finding_by_id_and_title,
    findings_for_endpoint,
)


# Phase 279 D-13: the weak-suite quantum_risk text of a Motion row, by the class weak_suite_text gives.
_WEAK_RISK_BY_CLASS = {"Vulnerable": "quantum-vulnerable", "At Risk": "at risk"}


def _derive_motion_findings(endpoints) -> list[MotionFinding]:
    """Synthesize motion findings from email + broker CryptoEndpoints.

    Mirrors _derive_identity_findings (lines 184-330). Carries protocol labels
    verbatim — does NOT normalize "AMQPS/Azure-ServiceBus" (Phase 35 D-03).
    Per RESEARCH.md Pitfall 5, uses getattr() for cipher_suite/cert_not_after.

    Phase 279 D-13/D-23/D-26/D-29/D-33: a row is judged by the evaluator's own
    predicates and texts where Findings raises something for it: the weak-suite
    verdict (``has_weak_tls_suite`` and ``weak_suite_text``), port-25 stripping,
    non-PFS mail (``is_non_pfs_email_row``) and "STARTTLS not offered". Order for
    one row: weak suite (tested before the rows left out, D-33); the rows left
    out; plaintext; no TLS version ("TLS not confirmed"); stripping, legacy
    broker TLS, non-PFS mail; LOW. The tab still lists every TLS endpoint it saw,
    which Findings does not (a LOW row has no finding), and keeps the legacy-TLS
    broker HIGH that has no finding (D-24, ledger).
    """
    # Phase 265 RESEARCH OQ3: the protocol sets come from findings_evaluator
    # (labels verbatim, e.g. "AMQPS/Azure-ServiceBus").
    BROKER_PLAIN = BROKER_PROTOCOLS - BROKER_TLS_PROTOCOLS
    BROKER_TLS = BROKER_TLS_PROTOCOLS
    MOTION_PROTOS = EMAIL_PROTOCOLS | BROKER_PROTOCOLS
    LEGACY_TLS = {"TLSv1", "TLSv1.0", "TLSv1.1"}

    def _hp(ep) -> tuple:
        return (getattr(ep, "host", ""), int(getattr(ep, "port", 0) or 0))

    # Phase 279 D-13: the TLS rows of one host:port, per kind, as the evaluator groups them, so one text
    # (and one set of names) covers every row of the endpoint whatever their order.
    tls_rows: dict = {}
    for ep in endpoints:
        p = getattr(ep, "protocol", None) or ""
        kind = "broker" if p in BROKER_TLS else "email" if p in EMAIL_PROTOCOLS else None
        if kind:
            tls_rows.setdefault((kind,) + _hp(ep), []).append(ep)

    results: list[MotionFinding] = []
    for ep in endpoints:
        proto = getattr(ep, "protocol", None) or ""
        if proto not in MOTION_PROTOS:
            continue
        port = getattr(ep, "port", 0) or 0
        tls_version = getattr(ep, "tls_version", None) or None
        # Phase 265 D-16: the same predicates as the evaluator's EMAIL-08 and
        # "Mail service does not offer STARTTLS" findings (parity test D-17).
        starttls_warning = is_starttls_downgrade_row(ep)
        not_offered = is_starttls_not_offered_row(ep)
        # Phase 279 D-13/D-33: the weak verdict first. The evaluator raises its HIGH for a row with a stored
        # weak verdict whatever the fallback marker or the answer of the probe says, and a not-offered mail
        # row keeps its own HIGH.
        weak = ((proto in BROKER_TLS or (proto in EMAIL_PROTOCOLS and not not_offered))
                and has_weak_tls_suite(ep))
        if not weak:
            # Phase 246 code review CR-01: a broker TLS row stamped
            # sslyze_fallback == "api_error" with no tls_version (the D-20 sslyze
            # API-error row) assessed no TLS, so it must not read as "<proto> is
            # using TLS". The row and its marker are still persisted and warned
            # about. Keyed on the marker, not scan_error: other broker error rows
            # (e.g. a REDIS-TLS timeout) keep their pre-Phase-246 finding.
            if (proto in BROKER_TLS
                    and getattr(ep, "sslyze_fallback", None) in ("api_error", "no_sslyze_slot", "sslyze_timeout")
                    and not tls_version):
                continue
            # Phase 265 D-16: a refused, timed-out or unreachable mail probe got
            # no answer, so it says nothing about TLS or stripping. It stays a
            # probe record only and gets no Motion row.
            if proto in EMAIL_PROTOCOLS and is_unanswered_email_probe(ep):
                continue
        cipher_suite = getattr(ep, "cipher_suite", None) or None
        cert_dt = getattr(ep, "cert_not_after", None)
        cert_iso = stamp_utc_iso(cert_dt)

        plaintext = proto in BROKER_PLAIN or not_offered

        # Severity rules (per RESEARCH.md §"Pattern 2"):
        if weak:
            text = weak_suite_text(tls_rows.get(("broker" if proto in BROKER_TLS else "email",) + _hp(ep), [ep]))
            severity = "HIGH"
            title = f"{proto} weak cipher suite"
            if text.quantum_risk_class in _WEAK_RISK_BY_CLASS:
                quantum_risk = _WEAK_RISK_BY_CLASS[text.quantum_risk_class]
            else:
                quantum_risk = "n/a (weak suite)" if text.names_recorded else "unknown (suite names not recorded)"
            # D-45 of 278: weak_suite_text validates the stored names; the raw column never reaches the text.
            description = text.description
            remediation = text.recommendation
        elif proto in BROKER_PLAIN:
            severity = "HIGH"
            title = f"{proto} plaintext listener exposed"
            quantum_risk = "n/a (plaintext)"
            description = f"{proto} listener accepts plaintext traffic — credentials and message bodies traverse the network unencrypted."
            remediation = "Disable plaintext listener; require TLS-only with modern ciphers and plan PQC migration."
        elif not_offered:
            severity = "HIGH"
            title = "Mail service does not offer STARTTLS"
            quantum_risk = "n/a (plaintext)"
            description, remediation = starttls_not_offered_text(ep)
        elif not tls_version:
            # Phase 265 D-16: no TLS was negotiated; never call this row "is
            # using TLS". Review WR-04: nor claim the host answered. A stored
            # pre-265 no-route/ENETUNREACH/gaierror row (D-06: not
            # re-interpreted) lands here with a scan_error and no blocker.
            # Phase 279 D-26/D-29: broker TLS rows too, with or without a scan error.
            severity = "INFO"
            title = f"{proto} TLS not confirmed"
            quantum_risk = "unknown (TLS not confirmed)"
            description = f"No TLS session was recorded on the {proto} probe of port {port}."
            if getattr(ep, "scan_error", None):
                description += " The scan recorded an error for this endpoint; see the scan log."
            remediation = "Re-run the scan; if the error repeats, check the server's TLS configuration on this port."
        elif starttls_warning:
            severity = "MEDIUM"
            title = "SMTP STARTTLS susceptible to stripping (port 25)"
            quantum_risk = "depends on negotiated cipher"
            description = "Port 25 SMTP with opportunistic STARTTLS can be downgraded to plaintext by an active attacker (STARTTLS stripping)."
            remediation = "Enforce MTA-STS / DANE, prefer submission on 587 with required STARTTLS, and monitor for downgrade attempts."
        elif proto in BROKER_TLS and tls_version in LEGACY_TLS:
            severity = "HIGH"
            title = f"{proto} legacy TLS version ({tls_version})"
            quantum_risk = "quantum-vulnerable"
            description = f"{proto} endpoint negotiated legacy TLS version {tls_version}, which is deprecated and exposes traffic to known protocol weaknesses."
            remediation = "Upgrade broker/client to TLS 1.2+ (prefer TLS 1.3), disable legacy versions, and plan PQC migration."
        elif proto in EMAIL_PROTOCOLS and is_non_pfs_email_row(ep):
            # Phase 279 D-23: the evaluator's MEDIUM "Non-PFS cipher suite on email TLS endpoint".
            severity = "MEDIUM"
            title = f"{proto} non-PFS cipher suite"
            quantum_risk = "quantum-vulnerable"
            description = (
                f"The {proto} endpoint on port {port} negotiated {tls_version} without forward secrecy, "
                "leaving the key exchange vulnerable to Shor's algorithm on a sufficiently large quantum computer."
            )
            remediation = "Prefer TLS 1.3 AEAD suites (AES-GCM, ChaCha20-Poly1305) and plan migration to ML-KEM (FIPS 203) for key encapsulation."
        else:
            severity = "LOW"
            title = f"{proto} TLS endpoint"
            quantum_risk = "quantum-vulnerable" if cipher_suite and "RSA" in cipher_suite else "quantum-unknown"
            description = f"{proto} is using TLS. Verify cipher suite and certificate strength."
            remediation = "Enforce TLS 1.2+, disable weak ciphers, and plan PQC migration."

        if proto in BROKER_TLS and broker_type_unconfirmed(getattr(ep, "service_detail", None)):
            # Phase 277 D-10/D-23: the description carries the one sentence; the
            # Motion page has no description column, the Finding column shows the title.
            description = f"{description} {UNCONFIRMED_SENTENCE}"

        results.append(MotionFinding(
            host=getattr(ep, "host", "") or "",
            port=port,
            severity=severity,
            title=title,
            protocol=proto,            # verbatim — preserve "AMQPS/Azure-ServiceBus"
            description=description,
            remediation=remediation,
            tls_version=tls_version,
            cipher_suite=cipher_suite,
            cert_not_after=cert_iso,
            quantum_risk=quantum_risk,
            plaintext_exposed=plaintext,
            starttls_warning=starttls_warning,
            source="motion",
        ))

    _severity_order = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}
    results.sort(key=lambda f: _severity_order.get(f.severity, 99))
    return results


# ---- DAR Findings (Phase 39 GAP-04) ----

DAR_PROTOCOLS = {"POSTGRESQL", "MYSQL", "RDS", "S3", "AZURE_BLOB", "KUBERNETES", "VAULT"}


def _derive_dar_findings(endpoints) -> list[DarFinding]:
    """Synthesize DarFinding list from CryptoEndpoints with DAR posture data.

    Mirrors _derive_motion_findings (Phase 36). Per-protocol dispatch handles
    scanner shape variance: POSTGRESQL/MYSQL/RDS use service_detail; S3, AZURE_BLOB,
    KUBERNETES, VAULT use dat_scan_json. POSTGRESQL/MYSQL endpoints with
    scan_error come back as INFO rows (235.3 D-10): "<PROTO> connection failed"
    for a "connection-error:" scan_error, "<PROTO> posture incomplete" (with the
    service_detail remediation) for any other, e.g. insufficient-privilege;
    other protocols with scan_error are skipped.
    Malformed dat_scan_json is tolerated via try/except (V5).
    """
    results: list[DarFinding] = []
    for ep in endpoints:
        proto = (getattr(ep, "protocol", None) or "").upper()
        if proto not in DAR_PROTOCOLS:
            continue
        scan_err = getattr(ep, "scan_error", None)
        if scan_err:
            if proto in {"POSTGRESQL", "MYSQL"}:
                # C-CR-01: only db_connector's "connection-error:" rows are
                # failed connections. "insufficient-privilege" is written
                # AFTER a successful connection (SHOW ssl = on) when the role
                # lacks pg_read_all_stats; its service_detail carries the
                # GRANT remediation, which must reach the operator.
                # Two literal title= f-strings (not one conditional) so the
                # TITLE_IDENTITY_CLASS AST walker sees both templates.
                err = str(scan_err)
                ep_host = getattr(ep, "host", "") or ""
                ep_port = getattr(ep, "port", 0) or 0
                if err.startswith("connection-error"):
                    results.append(DarFinding(
                        host=ep_host, port=ep_port, severity="INFO",
                        title=f"{proto} connection failed",
                        protocol=proto, category="database",
                        encryption_at_rest=None, tls_in_transit=None,
                        source="database", scan_error=err,
                    ))
                else:
                    results.append(DarFinding(
                        host=ep_host, port=ep_port, severity="INFO",
                        title=f"{proto} posture incomplete",
                        protocol=proto, category="database",
                        encryption_at_rest=None, tls_in_transit=None,
                        remediation=getattr(ep, "service_detail", None) or None,
                        source="database", scan_error=err,
                    ))
            continue

        host = getattr(ep, "host", "") or ""
        port = getattr(ep, "port", 0) or 0
        severity = getattr(ep, "severity", None) or "INFO"
        service_detail = getattr(ep, "service_detail", None) or ""
        dat_raw = getattr(ep, "dat_scan_json", None)
        dat: dict = {}
        if dat_raw:
            try:
                dat = json.loads(dat_raw)
            except (json.JSONDecodeError, KeyError, TypeError) as e:
                logger.warning("DAR finding parse skipped: %s", safe_str(e))
                continue

        if proto in {"POSTGRESQL", "MYSQL"}:
            finding = _dar_db(host, port, proto, severity, service_detail)
        elif proto == "RDS":
            finding = _dar_rds(host, port, severity, service_detail)
        elif proto == "S3":
            finding = _dar_s3(host, port, severity, dat)
        elif proto == "AZURE_BLOB":
            finding = _dar_azure_blob(host, port, severity, dat)
        elif proto == "KUBERNETES":
            finding = _dar_k8s(host, port, severity, dat)
        elif proto == "VAULT":
            finding = _dar_vault(host, port, severity, dat)
        else:
            finding = None

        if finding is not None:
            results.append(finding)

    _sev = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3, "INFO": 4}
    results.sort(key=lambda f: _sev.get(f.severity, 99))
    return results


def _dar_db(host, port, proto, severity, service_detail):
    sd = service_detail or ""
    if "ssl-enforced" in sd:
        enc, tls = True, True
    elif "ssl-off" in sd or "plaintext-connections-allowed" in sd:
        enc, tls = False, False
    elif "-weak" in sd or "-ok" in sd:
        enc, tls = True, True
    else:
        enc, tls = None, None
    return DarFinding(
        host=host, port=port, severity=severity,
        title=f"{proto} encryption posture",
        protocol=proto, category="database",
        encryption_at_rest=enc, tls_in_transit=tls,
        source="database",
    )


def _dar_rds(host, port, severity, service_detail):
    sd = service_detail or ""
    if sd == "RDS/none":
        enc, kms = False, None
    elif sd == "RDS/sse-rds":
        enc, kms = True, None
    elif sd == "RDS/sse-kms-aws":
        enc, kms = True, "AWS-managed"
    elif sd == "RDS/sse-kms-cmk":
        enc, kms = True, "CMK"
    else:
        enc, kms = None, None
    return DarFinding(
        host=host, port=port, severity=severity,
        title="RDS encryption-at-rest",
        protocol="RDS", category="database",
        encryption_at_rest=enc, kms_key_id=kms,
        source="database",
    )


# Note: S3/Azure/K8s/Vault helpers receive the parsed dat dict (not service_detail
# from the endpoint object) — these protocols store context in dat_scan_json only.
def _dar_s3(host, port, severity, dat):
    sd = (dat.get("service_detail") or "").lower()
    kms = None
    if sd == "s3/unencrypted":
        enc, mode = False, "none"
    elif sd == "s3/sse-s3":
        enc, mode = True, "SSE-S3"
    elif sd == "s3/sse-kms-aws":
        enc, mode, kms = True, "SSE-KMS", "AWS-managed"
    elif sd == "s3/sse-kms-cmk":
        enc, mode, kms = True, "SSE-KMS", "CMK"
    else:
        enc, mode = None, None
    bucket = dat.get("bucket", "")
    return DarFinding(
        host=host, port=port, severity=severity,
        title=f"S3 bucket {bucket}".strip(),
        protocol="S3", category="object_storage",
        encryption_at_rest=enc, encryption_mode=mode,
        kms_key_id=kms,
        public_access=None,   # not probed by scanner (Pitfall 6)
        versioning=None,      # not probed by scanner
        source="object_storage",
    )


def _dar_azure_blob(host, port, severity, dat):
    key_source = (dat.get("key_source") or "").lower()
    if key_source == "microsoft.keyvault":
        enc, mode = True, "CMK"
    else:
        enc, mode = True, "SSE-S3"
    account = dat.get("account", "")
    container = dat.get("container", "")
    return DarFinding(
        host=host, port=port, severity=severity,
        title=f"Azure Blob {account}/{container}",
        protocol="AZURE_BLOB", category="object_storage",
        encryption_at_rest=enc, encryption_mode=mode,
        source="object_storage",
    )


def _dar_k8s(host, port, severity, dat):
    if "namespace" in dat:
        ns = dat.get("namespace", "")
        counts = dat.get("secret_type_counts", {}) or {}
        secret_type = ", ".join(
            f"{t}:{c}" for t, c in sorted(counts.items(), key=lambda x: -x[1])
        ) or None
        return DarFinding(
            host=host, port=port, severity=severity,
            title=f"K8s secrets in namespace {ns}",
            protocol="KUBERNETES", category="kubernetes",
            namespace=ns or None, secret_type=secret_type,
            source="kubernetes",
        )
    provider = dat.get("provider", "") or ""
    if provider == "EKS":
        cfg = dat.get("encryptionConfig") or []
        encrypted = any(
            "secrets" in (entry.get("resources") or [])
            for entry in cfg if isinstance(entry, dict)
        )
        enc_provider = "EKS/KMS" if encrypted else None
    elif provider == "GKE":
        encrypted = dat.get("current_state") == 2
        enc_provider = "GKE/Cloud-KMS" if encrypted else None
    elif provider == "AKS":
        encrypted = bool(dat.get("kv_kms_enabled"))
        enc_provider = "AKS/Key-Vault" if encrypted else None
    else:
        encrypted, enc_provider = None, None
    return DarFinding(
        host=host, port=port, severity=severity,
        title=f"{provider or 'K8s'} cluster etcd encryption",
        protocol="KUBERNETES", category="kubernetes",
        encryption_at_rest=encrypted, encryption_provider=enc_provider,
        source="kubernetes",
    )


def _dar_vault(host, port, severity, dat):
    if "key_name" in dat:
        mount_type = "transit"
        title = f"Vault transit key: {dat.get('key_type', '')}".strip(": ")
    elif "mount_point" in dat:
        mount_type = "pki"
        title = f"Vault PKI: {dat.get('mount_point', '')}"
    elif "auth_path" in dat:
        mount_type = "auth"
        title = f"Vault auth: {dat.get('auth_type', '')}"
    else:
        mount_type = None
        title = "Vault endpoint"
    return DarFinding(
        host=host, port=port, severity=severity,
        title=title,
        protocol="VAULT", category="vault",
        mount_type=mount_type,
        seal_type=None,       # not probed (Pitfall 4)
        auto_unseal=None,     # not probed (Pitfall 4)
        remediation=dat.get("remediation"),
        source="vault",
    )


# ---- Hardware Findings (Phase 128 HWCOMPAT-07) ----
# Phase 262 D-09: the per-device projection lives in the scoring-free
# quirk/dashboard/api/hardware_findings.py (shared with the fleet route).
# These wrappers only resolve the scan-scoped device list (D-05).


def _derive_hardware_findings(
    db: Session,
    latest_ts: datetime | None = None,
    *,
    scan_run_ids=(),
    push_payload_ids=(),
) -> list[HardwareFinding]:
    """HardwareFinding list for exactly the given scan scope (never the fleet).

    Advisory-only: any DB or mapping error is non-fatal and returns [].
    ``latest_ts`` is accepted for call-site compatibility and unused.
    """
    try:
        devices = scan_hardware_devices(
            db, scan_run_ids=scan_run_ids, push_payload_ids=push_payload_ids,
        )
        return project_hardware_findings(devices)
    except Exception:
        logger.exception("_derive_hardware_findings failed (advisory-only, skipping)")
        return []


def _derive_hw_components(
    db: Session,
    latest_ts: datetime | None = None,
    *,
    scan_run_ids=(),
    push_payload_ids=(),
) -> list[HardwareComponent]:
    """HardwareComponent list for exactly the given scan scope (never the fleet)."""
    try:
        devices = scan_hardware_devices(
            db, scan_run_ids=scan_run_ids, push_payload_ids=push_payload_ids,
        )
        return project_hardware_components(devices)
    except Exception:
        logger.exception("_derive_hw_components failed (advisory-only, skipping)")
        return []



def _qs_for_alg(alg: str) -> str:
    """Map an algorithm string to its quantum-safety display label.

    Phase 70 BLOCK-08 / D-05: lifted to module scope (was a closure inside
    `_derive_cbom`) for direct unit-testability; `except Exception:` narrowed
    to `(KeyError, TypeError, AttributeError)` so unrelated exception types
    propagate to the caller (real bugs surface instead of being silently
    relabeled "Unknown"). Lazy classifier import preserves test-time
    `monkeypatch.setattr("quirk.cbom.classifier.classify_algorithm", ...)`.
    """
    # Lazy import: keeps the dotted-path monkeypatch target authoritative and
    # avoids import-time coupling between this route module and the classifier.
    from quirk.cbom.classifier import classify_algorithm, quantum_safety_label

    try:
        _, nist_level, _ = classify_algorithm(alg)
        raw = quantum_safety_label(nist_level)
    except (KeyError, TypeError, AttributeError) as e:
        logger.warning("classifier failed for alg=%r: %s", alg, e)
        raw = "unknown"
    return _QS_DISPLAY.get(raw, "Unknown")


def _derive_cbom(endpoints: list[CryptoEndpoint]) -> list[CbomComponent]:
    """Build CBOM components from endpoints by aggregating algorithm usage."""
    algo_map: dict[str, dict] = {}  # algorithm -> {quantum_safety, source_systems: set}

    # Phase 263 D-12: rows whose tls_version holds probe detail (HTTP/UNKNOWN) or
    # that are not assets must not surface as a "TLS-<detail>" protocol entry.
    # Function-local imports (never copied sets), matching the classify_algorithm style.
    from quirk.cbom.builder import NON_TLS_TRANSPORT_PROTOCOLS
    from quirk.intelligence.evidence import NON_ASSET_PROTOCOLS

    for ep in endpoints:
        # Normalize segment: accept only str values; anything else (None, mock,
        # unexpected type) is treated as unattributed (None).
        ep_segment: str | None = ep.segment if isinstance(ep.segment, str) else None
        if ep.cert_pubkey_alg:
            alg = ep.cert_pubkey_alg
            qs = _qs_for_alg(alg)
            if alg not in algo_map:
                algo_map[alg] = {
                    "quantum_safety": qs,
                    "key_size": ep.cert_pubkey_size,
                    "type": "signature",
                    "sources": set(),
                    "segments": set(),
                }
            algo_map[alg]["sources"].add(source_label(ep))  # 278 D-51
            algo_map[alg]["segments"].add(ep_segment)

        if (
            ep.tls_version
            and ep.protocol not in NON_TLS_TRANSPORT_PROTOCOLS
            and ep.protocol not in NON_ASSET_PROTOCOLS
        ):
            alg = f"TLS-{ep.tls_version}"
            if alg not in algo_map:
                algo_map[alg] = {
                    "quantum_safety": "Unknown",
                    "key_size": None,
                    "type": "protocol",
                    "sources": set(),
                    "segments": set(),
                }
            algo_map[alg]["sources"].add(source_label(ep))  # 278 D-51
            algo_map[alg]["segments"].add(ep_segment)

        # Parse SSH audit JSON for algorithm inventory
        if ep.ssh_audit_json:
            try:
                ssh_data = json.loads(ep.ssh_audit_json)
            except (json.JSONDecodeError, TypeError, ValueError):
                ssh_data = {}
            _SSH_TYPE = {"kex": "key-exchange", "key": "signature", "enc": "cipher", "mac": "hash"}
            for section, alg_type in _SSH_TYPE.items():
                for entry in ssh_data.get(section, []):
                    alg = entry.get("algorithm") if isinstance(entry, dict) else None
                    if not alg:
                        continue
                    qs = _qs_for_alg(alg)
                    if alg not in algo_map:
                        algo_map[alg] = {
                            "quantum_safety": qs,
                            "key_size": entry.get("keysize"),
                            "type": alg_type,
                            "sources": set(),
                            "segments": set(),
                        }
                    algo_map[alg]["sources"].add(source_label(ep))  # 278 D-51
                    algo_map[alg]["segments"].add(ep_segment)

        # Parse JWT/cloud/container scan JSON for algorithms
        for json_col in (ep.jwt_scan_json, ep.cloud_scan_json):
            if not json_col:
                continue
            try:
                data = json.loads(json_col)
                alg_field = data.get("algorithm") or data.get("alg")
                if alg_field:
                    qs = _qs_for_alg(str(alg_field))
                    if alg_field not in algo_map:
                        algo_map[alg_field] = {
                            "quantum_safety": qs,
                            "key_size": None,
                            "type": "signature",
                            "sources": set(),
                            "segments": set(),
                        }
                    algo_map[alg_field]["sources"].add(source_label(ep))  # 278 D-51
                    algo_map[alg_field]["segments"].add(ep_segment)
            except (json.JSONDecodeError, AttributeError):
                pass

    return [
        CbomComponent(
            algorithm=alg,
            type=info["type"],
            key_size=info.get("key_size"),
            quantum_safety=info["quantum_safety"],
            source_systems=sorted(info["sources"]),
            segment=(
                next(iter(_segs))
                if len(_segs := info.get("segments", set()) - {None}) == 1
                else None
            ),
        )
        for alg, info in sorted(algo_map.items())
    ]


class _ScoreNotComputed(Exception):
    """Internal control flow: the score could not be computed, so no value
    derived from it (lift, projection) is produced. Never leaves this module."""


def _derive_roadmap(
    evidence: dict,
    scoring: dict,
    db: Optional[Session] = None,
    scan_run_id: Optional[str] = None,
    *,
    profile: Optional[str] = None,
    weights: Optional[dict] = None,
    compute_lifts: bool = True,
) -> RoadmapData:
    """Build migration roadmap graph from build_phased_roadmap().

    Phase 181 SURF-03: `db`/`scan_run_id` are optional so every existing
    two-argument call site and test keeps working — with neither supplied,
    every node's `closure_state`/`slug` stay None exactly as before this
    phase. When both are supplied, each node's RAW title (before any
    truncation into the display `id`) is resolved through
    `slug_for_title()` and joined against the scan's persisted
    `RemediationItem` rows. The generated `node_id` above is NEVER used as a
    lookup key — it has no stable identity across responses.

    Phase 201 LIFT-05: `profile` is keyword-only with a `None` default so
    every existing positional/2-arg call site keeps working unchanged.
    Phase 258 D-02: `weights` (the scan's calibration overrides) is keyword-
    only too, and both come from `resolve_scan_calibration` in the caller, so
    the lifts are scored under exactly the calibration the headline uses.
    """
    try:
        from quirk.intelligence.roadmap import build_phased_roadmap
        roadmap = build_phased_roadmap(evidence, scoring)
    except Exception:
        return RoadmapData(nodes=[], edges=[])

    nodes: list[RoadmapNode] = []
    edges: list[RoadmapEdge] = []

    # Phase 181 SURF-03: fetch all closure state for this scan ONCE, before
    # the loop, rather than one query per node. A lookup failure here
    # degrades to "no closure state attached" (empty map) — it must never
    # turn into an empty roadmap or an exception crossing this function.
    state_by_slug: dict[str, str] = {}
    if db is not None and scan_run_id:
        try:
            rows = (
                db.query(RemediationItem)
                .filter(RemediationItem.scan_run_id == scan_run_id)
                .all()
            )
            state_by_slug = {row.slug: row.state for row in rows if row.slug}
        except Exception:
            logger.exception("_derive_roadmap: closure state lookup failed (advisory-only, skipping)")
            state_by_slug = {}

    # build_phased_roadmap returns {"items": [...each with "phase"/"title"/"why"/"timeframe"...], ...}
    items_list = roadmap.get("items", []) if isinstance(roadmap, dict) else []
    timeframe_map = {"NOW": "0-30 days", "NEXT": "31-90 days", "LATER": "90+ days"}

    # Phase 201 LIFT-05: fetch every item's lift ONCE, before the loop, same
    # "fetch once, join by slug, degrade to empty" posture as the closure
    # state lookup above. A lift-computation failure must never empty the
    # roadmap or raise past this function — it is advisory-only.
    lifts_by_slug: dict = {}
    try:
        if not compute_lifts:  # Phase 278 D-32: the score failed, no lift is shown
            raise _ScoreNotComputed()
        lifts_by_slug = compute_item_lifts(
            evidence, items_list, profile=profile, weights=weights,
        )
    except _ScoreNotComputed:
        lifts_by_slug = {}
    except Exception:
        logger.exception("_derive_roadmap: score lift computation failed (advisory-only, skipping)")
        lifts_by_slug = {}

    for item in items_list:
        if not isinstance(item, dict):
            continue
        phase_key = str(item.get("phase", "NOW"))
        title = str(item.get("title", ""))
        node_id = f"{phase_key}-{title[:20].replace(' ', '-').lower()}"

        slug: Optional[str] = None
        closure_state: Optional[str] = None
        try:
            from quirk.intelligence.remediation import slug_for_title
            slug = slug_for_title(title)
        except Exception:
            slug = None
        if slug:
            closure_state = state_by_slug.get(slug)

        nodes.append(RoadmapNode(
            id=node_id,
            title=title,
            timeframe=item.get("timeframe") or timeframe_map.get(phase_key, phase_key),
            why=str(item.get("why", "")),
            phase=phase_key,
            closure_state=closure_state,
            slug=slug,
            score_lift=lifts_by_slug.get(slug) if slug else None,
        ))

    # Add phase-to-phase ordering edges (connect last NOW → first NEXT, last NEXT → first LATER)
    for phase_a, phase_b in [("NOW", "NEXT"), ("NEXT", "LATER")]:
        src_items = [n for n in nodes if n.phase == phase_a]
        tgt_items = [n for n in nodes if n.phase == phase_b]
        if src_items and tgt_items:
            edges.append(RoadmapEdge(source=src_items[-1].id, target=tgt_items[0].id, reason="Phase dependency"))

    return RoadmapData(nodes=nodes, edges=edges)


def lift_context_for_endpoints(
    db: Session,
    endpoints: list[CryptoEndpoint],
    coverage_run_id: Optional[str],
) -> dict[str, int]:
    """Per-slug score lifts for a resolved endpoint set, computed exactly as
    the roadmap surface computes them.

    Phase 264 D-13: this is the SAME pipeline `get_latest_scan` runs to feed
    `_derive_roadmap`'s `compute_item_lifts` call: endpoints ->
    `derive_dashboard_finding_items` -> `build_evidence_summary` ->
    calibration resolution -> `compute_readiness_score` -> raw items via
    `build_phased_roadmap` -> `compute_item_lifts(evidence, items,
    profile=..., weights=...)`. The calibration choice mirrors the headline:
    `resolve_sensor_session_calibration` when the set includes a pushed
    sensor row (`is_sensor_origin`, Phase 264 D-02), else
    `resolve_scan_calibration(db, coverage_run_id)`; a resolver failure
    scores as balanced, as the headline does. The endpoint set comes from the
    caller, normally `_resolve_scan_endpoints`, so the storyline drawer and
    the roadmap score the same rows.

    It is extracted here (rather than threading a return value out of
    `_derive_roadmap`) because `_derive_roadmap`'s 2-argument call sites are
    a pinned pre-existing contract exercised by
    `tests/test_dashboard_closure_burndown.py` and
    `tests/test_roadmap_categorization_unification.py`. Numeric equality with
    `_derive_roadmap`'s node-level `score_lift` is proven by tests that
    compare two live API responses (`tests/test_dashboard_finding_storyline.py`,
    `tests/test_storyline_lift_parity_264.py`).

    Advisory-only, same posture as `_derive_roadmap`'s own lift computation:
    any exception anywhere in this pipeline is `logger.exception`'d and the
    function returns `{}`. A lift-computation failure must never raise past
    this function into a caller that expects only a dict.
    """
    try:
        if not endpoints:
            return {}

        findings = derive_dashboard_finding_items(endpoints)

        # Phase 278 D-32: an evidence failure is not an empty estate; no lift
        # is invented for the storyline.
        try:
            evidence = build_evidence_summary(endpoints, [f.model_dump() for f in findings])
        except Exception:
            logger.exception(
                "lift_context_for_endpoints: evidence building failed; no lifts"
            )
            return {}

        # Phase 258 D-02 / Phase 264 D-02: the headline's calibration choice,
        # never the newest file on disk and never the newest MergeRun.
        try:
            if is_sensor_origin(endpoints):
                cal_profile, cal_weights, _recorded = resolve_sensor_session_calibration(
                    db, endpoints,
                )
            else:
                cal_profile, cal_weights, _recorded = resolve_scan_calibration(
                    db, coverage_run_id,
                )
        except Exception:
            logger.exception(
                "lift_context_for_endpoints: calibration resolution failed; scoring as balanced"
            )
            cal_profile, cal_weights = "balanced", None
        score_raw = compute_readiness_score(
            evidence, profile=cal_profile, weights=cal_weights,
        )

        from quirk.intelligence.roadmap import build_phased_roadmap
        roadmap = build_phased_roadmap(evidence, score_raw)
        items_list = roadmap.get("items", []) if isinstance(roadmap, dict) else []

        return compute_item_lifts(
            evidence, items_list, profile=cal_profile, weights=cal_weights,
        )
    except Exception:
        logger.exception(
            "lift_context_for_endpoints: lift computation failed (advisory-only, skipping)"
        )
        return {}


def lift_context_for_scan(db: Session, scan_run_id: Optional[str]) -> dict[str, int]:
    """Per-slug score lifts for one keyed scan (`scan_run_id` equality).

    RESOLVED (Phase 210 / XSURF-03 / D-09 / D-12, completed by Phase 264
    D-13 / D-14; previously 202-REVIEW.md WR-02(b)): this is now a thin
    wrapper over `lift_context_for_endpoints`. It still returns `{}` for a
    falsy `scan_run_id`, so it is not what the storyline drawer uses any
    more: the drawer resolves its scan through `_resolve_scan_endpoints`
    (the headline's own resolution tree, including the `SESSION_BRACKET`
    fallback for legacy and sensor rows with a NULL `scan_run_id`) and calls
    `lift_context_for_endpoints` directly, so the drawer and the roadmap
    agree for those rows too. See
    `test_storyline_lift_matches_roadmap_for_legacy_null_row` in
    `tests/test_dashboard_finding_storyline.py` and
    `tests/test_storyline_lift_parity_264.py`.

    For a non-NULL `scan_run_id` every matched row carries that key, so
    `is_sensor_origin` is False and the calibration is
    `resolve_scan_calibration(db, scan_run_id)`, exactly as before Phase 264
    (Phase 258 D-02).
    """
    try:
        if not scan_run_id:
            return {}

        endpoints: list[CryptoEndpoint] = (
            db.query(CryptoEndpoint)
            .filter(CryptoEndpoint.scan_run_id == scan_run_id)
            .all()
        )
        if not endpoints:
            return {}
    except Exception:
        logger.exception("lift_context_for_scan: lift computation failed (advisory-only, skipping)")
        return {}
    return lift_context_for_endpoints(db, endpoints, scan_run_id)


def _derive_closure_burndown(db: Session, scan_run_id: Optional[str]) -> Optional[ClosureBurndown]:
    """Build the per-deadline closure burndown payload for `scan_run_id`.

    Advisory-only (Phase 181 SURF-03) — wrapped in try/except so any DB or
    aggregation error is non-fatal and returns None, reusing the
    `_derive_hardware_findings` firewall idiom rather than a parallel guard.

    `compute_burndown` ALWAYS returns all three buckets, even when zero
    `RemediationItemFingerprint` rows exist for the scan (D-35, burndown.py)
    — so an explicit row-existence check here is what prevents a
    zero-filled table being rendered as if it were a measured clean result.
    Zero rows yields `unavailable_reason` and an empty bucket list instead.

    Phase 258 CAL-05 D-10: the scan's persisted `scan_closure_state` row
    decides the payload, never a burndown table beside a refusal:
    - a scan-level refusal key -> no buckets, `unavailable_reason` is the
      `closure_disclosure` sentence the reports print, `refusal_reason_key`
      is the key. 267-02 D-15: read before the fingerprint count, so this
      holds with zero fingerprints too.
    With fingerprints present (zero fingerprints otherwise reads "not
    computed"):
    - no row -> no buckets, "Closure state was not recorded for this scan.";
    - a NULL reason_key (closure ran comparably) -> the buckets below;
    - any other key -> treated as not computed, never a table.
    Comparability is deliberately NOT recomputed at read time: closure.py's
    prior-scan selection picks the newest OTHER scan, which is the wrong
    baseline for an older scan viewed later.
    """
    try:
        if not scan_run_id:
            return ClosureBurndown(
                buckets=[],
                unavailable_reason="Closure state was not computed for this scan.",
            )

        # 267-02 D-15: a stored scan-level refusal is read before the
        # fingerprint count, so a refused scan with no fingerprints gives the
        # same sentence as the CLI report, not the generic "not computed".
        state_row = db.get(ScanClosureState, scan_run_id)
        if state_row is not None and state_row.reason_key is not None:
            refusal = closure_refusal_from_reason_key(state_row.reason_key)
            if refusal:
                return ClosureBurndown(
                    buckets=[],
                    unavailable_reason=refusal["statement"],
                    refusal_reason_key=refusal["reason_key"],
                )

        fingerprint_count = (
            db.query(RemediationItemFingerprint)
            .filter(RemediationItemFingerprint.scan_run_id == scan_run_id)
            .count()
        )
        if fingerprint_count == 0:
            return ClosureBurndown(
                buckets=[],
                unavailable_reason="Closure state was not computed for this scan.",
            )

        if state_row is None:
            return ClosureBurndown(buckets=[], unavailable_reason=CLOSURE_NOT_RECORDED)
        if state_row.reason_key is not None:
            # A scan-level refusal already returned above; any other key is
            # treated as not computed, never a table.
            return ClosureBurndown(
                buckets=[],
                unavailable_reason="Closure state was not computed for this scan.",
            )

        from quirk.intelligence.burndown import compute_burndown
        raw = compute_burndown(db, scan_run_id=scan_run_id)

        buckets = [
            BurndownBucket(
                bucket=bucket_name,
                date=bucket_data.get("date"),
                standard=bucket_data.get("standard"),
                fingerprints=bucket_data.get("fingerprints", 0),
                open=bucket_data.get("open", 0),
                closed=bucket_data.get("closed", 0),
                not_observed=bucket_data.get("not_observed", 0),
                resurfaced=bucket_data.get("resurfaced", 0),
                open_like=bucket_data.get("open_like", 0),
            )
            # Preserve `unmapped` — it is never filtered out (D-35).
            for bucket_name, bucket_data in raw.items()
        ]
        return ClosureBurndown(buckets=buckets)
    except Exception:
        logger.exception("_derive_closure_burndown failed (advisory-only, skipping)")
        return None


def _fetch_session_endpoints_1s(db: Session, ts: datetime) -> list[CryptoEndpoint]:
    """Fetch legacy CryptoEndpoint rows for a session using a 1-second window.

    RVW-003: this is now the *fallback* path, used only for rows written before
    `scan_run_id` existed. It is deliberately restricted to `scan_run_id IS NULL`
    so a legacy window can never absorb rows belonging to a keyed session.

    The 1-second window was always a heuristic and never worked: each scanner
    stage stamps its rows with `datetime.now()` as that stage runs, and a scan's
    stages span many seconds. Keyed sessions use `_fetch_session_endpoints_by_id`.
    """
    return (
        db.query(CryptoEndpoint)
        .filter(
            CryptoEndpoint.scanned_at >= ts,
            CryptoEndpoint.scanned_at < ts + timedelta(seconds=1),
            CryptoEndpoint.scanned_at.isnot(None),
            CryptoEndpoint.scan_run_id.is_(None),
        )
        .all()
    )


def _fetch_session_endpoints_by_id(db: Session, scan_id: str) -> list[CryptoEndpoint]:
    """RVW-003: resolve a scan_id to its endpoints — stored key first, legacy second.

    `scan_id` is a `scan_run_id` for any scan written since RVW-003 (the run's
    `started_utc`, matching ScanJob/ScanCheckpoint). For older rows it is the
    second-precision `scanned_at` string the previous grouping produced, so we
    fall back to the 1-second window for those.
    """
    eps = (
        db.query(CryptoEndpoint)
        .filter(CryptoEndpoint.scan_run_id == scan_id)
        .all()
    )
    if eps:
        return eps
    try:
        ts = datetime.fromisoformat(scan_id)
    except (ValueError, TypeError):
        return []
    return _fetch_session_endpoints_1s(db, ts)


@router.get("/scans", response_model=List[ScanSession])
def list_scans(db: Session = Depends(get_db)) -> List[ScanSession]:
    """GET /api/scans — returns ALL distinct scan sessions, newest first.

    Phase 66 D-01: LIMIT 10 removed — return every session.
    Phase 66 D-02: per-session score computed inline via evidence pipeline.
    Phase 66 D-03: finding counts via _count_findings_by_bucket (237: derived findings).
    Phase 66 D-04: clone data from ScanJob join; fallback to host reconstruction.

    RVW-003: groups by the stored `scan_run_id`, not by a truncated timestamp.
    Truncation could never work — each stage stamps its rows with `datetime.now()`
    as that stage runs, so one scan's rows span many seconds and rendered as
    several history rows, each scored over a fraction of the endpoints. Rows
    predating the column (scan_run_id IS NULL) keep the old second-truncated
    grouping so existing databases still render their history.
    """
    raw_rows = (
        db.query(CryptoEndpoint.scanned_at, CryptoEndpoint.scan_run_id)
        .filter(CryptoEndpoint.scanned_at.isnot(None))
        .all()
    )
    # key -> (count, earliest scanned_at). The scan's start is the representative
    # timestamp; using max() would report a scan as happening at its last stage.
    groups: dict[str, tuple[int, datetime]] = {}
    for row_ts, row_run_id in raw_rows:
        if row_ts is None:
            continue
        # row_ts is a datetime (SQLAlchemy DateTime column); accept str defensively.
        if isinstance(row_ts, str):
            try:
                row_ts = datetime.fromisoformat(row_ts)
            except ValueError:
                continue
        # Phase 75-02 D-05 (WR-05): legacy keys stay parsed-datetime derived
        # (microsecond-truncated) rather than TZ-fragile strftime strings.
        # identity, not instant (SCORE-03/D-05): this key becomes
        # ScanSession.scan_id below for pre-scan_run_id rows — must stay
        # byte-unchanged, never routed through stamp_utc_iso. Found by
        # 184.3-09's run-time source-scan gate; plan 03's hand-derived
        # enumeration of scan.py identity sites did not include it
        # (CLAUDE.md TOOL-04 precedent — a hand-derived list is not a
        # safeguard).
        key = row_run_id or row_ts.replace(microsecond=0).isoformat(sep=" ")
        prev = groups.get(key)
        if prev is None:
            groups[key] = (1, row_ts)
        else:
            groups[key] = (prev[0] + 1, min(prev[1], row_ts))

    # D-09: completion status, two queries per request (not per session).
    # Fail-soft: History must never 500 because of the status query.
    try:
        _incomplete = incomplete_scan_run_ids(db)
        _running = running_scan_run_ids(db)
    except Exception as exc:
        logger.debug("scan status query failed (non-fatal): %s", safe_str(exc))
        _incomplete, _running = set(), set()

    sessions: list[ScanSession] = []
    # Newest first, ordered by the session's earliest endpoint timestamp.
    for ts_str, (cnt, ts) in sorted(
        groups.items(), key=lambda kv: kv[1][1], reverse=True
    ):
        eps = _fetch_session_endpoints_by_id(db, ts_str)

        # Clone data (D-04) — try ScanJob join first, fall back to host reconstruction.
        # RVW-003: for keyed sessions ts_str IS the scan_run_id, so this is now an
        # exact match rather than a prefix guess. Legacy sessions keep the old
        # prefix LIKE, which used ts.isoformat()[:19] (T-separator) because
        # scan_run_id is stored via datetime.isoformat() while the legacy ts_str
        # uses a space separator (Pitfall 2).
        # DASH-06: resolved BEFORE the score computation below.
        job = (
            db.query(ScanJob)
            .filter(ScanJob.scan_run_id == ts_str)
            .first()
        )
        if job is None:
            # identity, not instant (SCORE-03/D-05): prefix LIKE key against
            # stored scan_run_id strings — must stay byte-unchanged, never stamped.
            ts_prefix = ts.isoformat()[:19]  # e.g. "2026-05-14T11:51:54"
            job = (
                db.query(ScanJob)
                .filter(ScanJob.scan_run_id.like(f"{ts_prefix}%"))
                .first()
            )
        job_id: Optional[str] = None
        if job is not None:
            target = job.target
            profile = job.profile
            calibration = job.calibration
            job_id = job.job_id
        else:
            hosts = sorted({display_host(ep.host, ep.protocol) for ep in eps if ep.host})  # 278 D-51
            target = ", ".join(hosts) if hosts else None
            profile = None
            calibration = None

        # Per-session score (D-02). Phase 258 D-02 / D-03 (CAL-02): the score's
        # calibration comes only from the resolver for this session's own
        # scan_run_id: its stored scan_calibration row (profile + overrides),
        # then its ScanJob.calibration (name only), then balanced, with the
        # visible note whenever it is not the stored row. 258 review WR-01: the
        # key is this row's scan_id, the same value the headline (?scan_id=),
        # Compare and Trends resolve on. A legacy session (no scan_run_id) is
        # keyed by its second-truncated timestamp, which matches no stored row
        # and no job, so it scores balanced + note on every surface. It is
        # never resolved through the prefix-matched job above, which can be
        # another scan's. `calibration` above stays the
        # ScanJob clone field (DASH-06 / UI-HIST-01: None for CLI sessions);
        # ScanJob.profile is the scan DEPTH vocabulary and is never a score input.
        # A-05 (258 review WR-04): a session of pushed sensor rows is merged
        # data and scores under a MergeRun's recorded calibration, the same as
        # its headline, Compare and Trends. Phase 264 D-02: the first MergeRun
        # at or after the session's last sensor scan, never the newest one.
        try:
            if is_sensor_origin(eps):
                cal_profile, cal_weights, cal_recorded = resolve_sensor_session_calibration(db, eps)
            else:
                cal_profile, cal_weights, cal_recorded = resolve_scan_calibration(db, ts_str)
        except Exception as exc:
            logger.debug("calibration resolution failed (non-fatal): %s", safe_str(exc))
            cal_profile, cal_weights, cal_recorded = "balanced", None, False
        # 188 review CR-04: None (not 0) is the honest default — a session with
        # no endpoints, or one whose score was not computed, must never surface
        # a fabricated 0/100 in the scan-history list. ScanSession.score is
        # Optional[int] to express this (mirroring CompareScanSummary.score).
        score: Optional[int] = None
        rating = ""
        rating_cap_reason = None
        session_findings: list = []
        score_error = False
        if eps:
            # Phase 264 D-06 (SENSOR-10): one session that fails to score must
            # not fail the whole list. The row stays, flagged score_error, with
            # score None and rating "". Its counts are not trusted, so they
            # fall back to the zero default and the UI renders them as "—".
            try:
                # Phase 228 D-08: one recipe for every dashboard score (184.4 D-07 lineage).
                session_findings = derive_dashboard_finding_items(eps)
                evidence = build_evidence_summary(
                    eps, [f.model_dump() for f in session_findings]
                )
                score_dict = compute_readiness_score(
                    evidence, profile=cal_profile, weights=cal_weights,
                )
                # Phase 188 SCORE-06 / 188 review CR-04: pass the score through
                # UNCHANGED — None means "not computed" and must survive to the
                # scan-history surface (ScanSession.score is Optional[float] as
                # of Phase 199 / TRIAGE-10). Never coerce None to 0: that
                # fabricated a worst-case 0/100 row beside rating "NOT_ASSESSED".
                # The sibling `or 0` coercions that used to live in trends.py
                # (timeline) and merge.py (segment gauges) were removed in
                # Phase 199 / TRIAGE-10 — no fabrication sites remain.
                score = score_dict["score"]
                rating = score_dict.get("rating", "")
                rating_cap_reason = score_dict.get("rating_cap_reason")
            except Exception as exc:
                logger.warning(
                    "list_scans: scoring failed for session %s: %s",
                    ts_str, safe_str(exc),
                )
                session_findings = []
                score = None
                rating = ""
                rating_cap_reason = None
                score_error = True

        # Finding counts (237 D-01/D-02): one count per derived finding, the same
        # derivation the Findings page shows, never the endpoint severity column.
        counts = _count_findings_by_bucket(
            [{"severity": f.severity} for f in session_findings]
        )

        sessions.append(
            ScanSession(
                scan_id=ts_str,
                scanned_at=ts,
                total_endpoints=cnt,
                score=score,
                profile=profile,
                calibration=calibration,
                calibration_profile=cal_profile,
                calibration_recorded=cal_recorded,
                calibration_note=calibration_note(cal_profile, cal_recorded),
                target=target,
                job_id=job_id,
                finding_counts=FindingCounts(
                    high=counts.get("high", 0),
                    medium=counts.get("medium", 0),
                    low=counts.get("low", 0),
                ),
                rating=rating,
                rating_cap_reason=rating_cap_reason,
                status=session_status(ts_str, _incomplete, _running),
                score_error=score_error,
            )
        )
    return sessions


def _cert_expiry_key(c: "CertItem") -> datetime:
    """Return a timezone-aware datetime for sorting; normalises naive datetimes to UTC."""
    dt = c.cert_not_after
    if dt is None:
        return datetime.max.replace(tzinfo=timezone.utc)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _load_partial_failures(db: Session, scan_run_id_str: str) -> list[PartialFailureEntry]:
    """Phase 67 RESUME-02: load partial_failures from scan_checkpoints.error_summary.

    Returns [] if no checkpoints exist (pre-Phase 67 scans or clean scans).
    scan_run_id_str: ISO timestamp string (same as CryptoEndpoint.scanned_at value).
    """
    import json as _json
    try:
        from quirk.models import ScanCheckpoint
        cps = (
            db.query(ScanCheckpoint)
            .filter(
                ScanCheckpoint.scan_run_id == scan_run_id_str,
                ScanCheckpoint.partial_failure == True,  # noqa: E712
            )
            .all()
        )
        result: list[PartialFailureEntry] = []
        for cp in cps:
            if not cp.error_summary:
                continue
            try:
                entries = _json.loads(cp.error_summary)
            except ValueError:
                continue
            if not isinstance(entries, list):
                continue
            for entry in entries:
                # Phase 237 D-05: one bad entry skips only itself; an explicit
                # null coalesces (entry.get(k, default) does not).
                try:
                    result.append(PartialFailureEntry(
                        stage=cp.stage,
                        scanner=entry.get("scanner") or "unknown",
                        error_category=entry.get("error_category") or "exception",
                        error_message=entry.get("error_message") or "",
                        endpoint_count=entry.get("endpoint_count") or 0,
                    ))
                except (ValueError, KeyError, AttributeError, TypeError):
                    continue
        return result
    except Exception:
        return []


def _resolve_scan_endpoints(
    db: Session, scan_id: Optional[str],
) -> tuple[list[CryptoEndpoint], datetime, Optional[str]]:
    """Resolve one scan session's endpoint set, the way the headline does.

    Phase 264 D-13: moved verbatim out of `get_latest_scan` so the storyline
    drawer (`routes/storyline.py`) scores the same rows the roadmap does.
    Returns `(endpoints, latest_ts, coverage_run_id)`:

    - `scan_id` given: exact `scan_run_id` match, then the legacy 1-second
      window over NULL-key rows, then the owning job's lifetime window over
      NULL-key rows; 400 on a non-ISO value, 404 when nothing matches.
      `coverage_run_id` is `scan_id`.
    - `scan_id` omitted: the `MAX(scanned_at)` row of a complete scan; its
      `scan_run_id` when non-NULL, else the `SESSION_BRACKET` window (legacy
      and sensor rows). 404 when there are no rows.
      `coverage_run_id` is that row's `scan_run_id` (None for legacy/sensor).

    Raises the same HTTPExceptions the headline always raised; callers that
    must not fail (the drawer) catch them.
    """
    _coverage_run_id: Optional[str] = None
    if scan_id is not None:
        _coverage_run_id = scan_id
        try:
            target_ts = datetime.fromisoformat(scan_id)
        except ValueError:
            raise HTTPException(status_code=400, detail=format_error("DASHBOARD-004"))
        # RVW-003: resolve by the stored session key first. This is exact, and it
        # collapses the two id spaces that the fallbacks below exist to bridge —
        # a history scan_id and a job's scan_run_id are now the same value.
        endpoints: list[CryptoEndpoint] = (
            db.query(CryptoEndpoint)
            .filter(CryptoEndpoint.scan_run_id == scan_id)
            .all()
        )
        if not endpoints:
            # Legacy rows (scan_run_id IS NULL) — Phase 75-02 D-04 (WR-04):
            # inclusive [start, end] microsecond-precision window. SQLite stores
            # scanned_at with microsecond resolution; compare parsed datetime
            # objects (not formatted strings). Match any row in the same
            # containing second as the query timestamp.
            window_start = target_ts.replace(microsecond=0)
            window_end = target_ts.replace(microsecond=999_999)
            endpoints = (
                db.query(CryptoEndpoint)
                .filter(
                    CryptoEndpoint.scanned_at >= window_start,
                    CryptoEndpoint.scanned_at <= window_end,
                    CryptoEndpoint.scan_run_id.is_(None),
                )
                .all()
            )
        if not endpoints:
            # Phase 121 live-UAT fix: job completion sets selectedScanId to
            # ScanJob.scan_run_id — the run START timestamp. Per-probe
            # scanned_at values are spread across the run and never share
            # that second, so the same-second window (built for history
            # scan_ids, which ARE endpoint-second timestamps) is empty for
            # job scan_ids. Fall back to the owning job's lifetime window.
            # RVW-003: restricted to unkeyed rows — a lifetime window would
            # otherwise absorb endpoints belonging to a concurrent scan.
            job = db.query(ScanJob).filter(ScanJob.scan_run_id == scan_id).first()
            if job is not None and job.started_at is not None:
                job_end = job.completed_at or datetime.now(timezone.utc).replace(tzinfo=None)
                endpoints = (
                    db.query(CryptoEndpoint)
                    .filter(
                        CryptoEndpoint.scanned_at >= job.started_at,
                        CryptoEndpoint.scanned_at <= job_end,
                        CryptoEndpoint.scan_run_id.is_(None),
                    )
                    .all()
                )
        if not endpoints:
            raise HTTPException(status_code=404, detail=format_error("DASHBOARD-005"))
        latest_ts = target_ts
    else:
        # Phase 210 / XSURF-03 / D-09: anchor on MAX(scanned_at) as before,
        # but also read that row's scan_run_id. When it is non-NULL, resolve
        # EXACTLY by scan_run_id equality — mirroring the `scan_id is not
        # None` branch above — so two runs (e.g. 4m26s apart) can no longer
        # merge into one "latest scan". D-01's original rationale (restoring
        # SAML/OIDC findings the old 1-second forward window silently
        # excluded when Kerberos finished last, ISSUE-3 / DEF-v4.4-02) is
        # preserved: the SESSION_BRACKET window still exists below, demoted
        # to a fallback that fires ONLY when the latest row's scan_run_id IS
        # NULL — the legacy case D-10 requires stay reachable, with no
        # migration and no backfill.
        # Phase 237 COUNT-06 (D-08/D-17): skip scans with checkpoint rows but
        # no completed reports checkpoint; NULL run ids (legacy) stay reachable.
        # The explicit scan_id branch above is deliberately unfiltered.
        _latest_q = db.query(CryptoEndpoint.scanned_at, CryptoEndpoint.scan_run_id)
        try:
            _incomplete_ids = incomplete_scan_run_ids(db)
        except Exception as exc:
            logger.debug("completion query failed (non-fatal): %s", safe_str(exc))
            _incomplete_ids = set()
        if _incomplete_ids:
            _latest_q = _latest_q.filter(
                or_(
                    CryptoEndpoint.scan_run_id.is_(None),
                    CryptoEndpoint.scan_run_id.notin_(_incomplete_ids),
                )
            )
        latest_row = _latest_q.order_by(CryptoEndpoint.scanned_at.desc()).first()
        if latest_row is None:
            raise HTTPException(
                status_code=404,
                detail=format_error("DASHBOARD-006"),
            )
        latest_ts, latest_scan_run_id = latest_row
        _coverage_run_id = latest_scan_run_id
        if latest_scan_run_id is not None:
            # Exact resolution — no time window participates. Do NOT AND this
            # with the scanned_at window: a real scan's endpoints can span
            # more than 5 minutes, and combining the two filters would drop
            # rows from the very scan being requested.
            endpoints: list[CryptoEndpoint] = (
                db.query(CryptoEndpoint)
                .filter(CryptoEndpoint.scan_run_id == latest_scan_run_id)
                .all()
            )
        else:
            endpoints = (
                db.query(CryptoEndpoint)
                .filter(
                    CryptoEndpoint.scanned_at >= latest_ts - SESSION_BRACKET,
                    CryptoEndpoint.scanned_at <= latest_ts,
                )
                .all()
            )

    if not endpoints:
        raise HTTPException(status_code=404, detail=format_error("DASHBOARD-006"))

    return endpoints, latest_ts, _coverage_run_id


@router.get("/scan/latest", response_model=ScanLatestResponse)
def get_latest_scan(
    scan_id: Optional[str] = Query(default=None, description="ISO timestamp scan_id to load; omit for latest"),
    segment: Optional[str] = Query(default=None, description="Filter by segment label; omit for all", min_length=1),
    db: Session = Depends(get_db),
) -> ScanLatestResponse:
    """GET /api/scan/latest — returns a scan session's full results.

    Without ?scan_id=: returns the most recent scan (MAX scanned_at).
    With ?scan_id=<ISO timestamp>: returns that specific scan session.
    With ?segment=<label>: filters findings/CBOM to that segment only.
      Omitting the segment param leaves NULL-segment local scans unaffected (Trap T4).

    RESOLVED (Phase 210 / XSURF-03 / D-09 / D-12, completed by Phase 264
    D-13 / D-14; previously 202-REVIEW.md WR-02(b)): the endpoint set comes
    from `_resolve_scan_endpoints`. With no `scan_id` it takes the
    `scan_run_id` of the `MAX(scanned_at)` row and filters by strict
    equality when that value is non-NULL, so distinct runs never merge; the
    `SESSION_BRACKET` window is the fallback for legacy and sensor rows with
    a NULL `scan_run_id` (D-10, no migration, no backfill). The storyline
    drawer resolves its scan through the same function and scores it with
    `lift_context_for_endpoints`, using the same calibration choice as this
    headline, so the drawer's `theme_score_lift` equals this roadmap's
    `score_lift` for the same slug, including legacy and sensor rows.
    """
    endpoints, latest_ts, _coverage_run_id = _resolve_scan_endpoints(db, scan_id)

    # Phase 111 DASH-01: NULL-safe segment filter.
    # Applied BEFORE all _derive_* calls so all views share the same filtered list.
    # The `if segment is not None:` guard is MANDATORY (Trap T4): without it, an
    # omitted `?segment=` param would filter out NULL-segment local scan endpoints.
    if segment is not None:
        endpoints = [ep for ep in endpoints if ep.segment == segment]
    if segment is not None and not endpoints:
        raise HTTPException(status_code=404, detail=format_error("DASHBOARD-006"))

    # Derive findings first — needed by evidence summary
    # Phase 228 D-08: one recipe (dashboard + identity + report service findings).
    findings = derive_dashboard_finding_items(endpoints)

    # Identity findings stay separate for the identity tab (IDENT-02 + IDENT-04)
    identity_findings = _derive_identity_findings(endpoints)
    # Phase 279 D-17: how many checks of each identity protocol did not finish, from the same
    # (segment-filtered) endpoint list. Coverage below stays scan-wide.
    identity_checks = derive_identity_check_states(endpoints)

    # Build evidence summary for intelligence functions
    # Phase 278 D-16/D-32: an evidence failure is not an empty estate. It is
    # logged (never sent) and nothing derived from evidence is computed.
    evidence_failed = False
    try:
        from quirk.intelligence.evidence import build_evidence_summary
        evidence = build_evidence_summary(endpoints, [f.model_dump() for f in findings])
    except Exception:
        logger.exception("scan_latest: evidence building failed; score not computed")
        evidence = {}
        evidence_failed = True

    # Phase 258 D-02 / D-03 / A-03: the calibration comes only from the
    # resolver: the scan's own stored row -> its ScanJob.calibration ->
    # balanced (with the visible note). Never the newest intelligence file on
    # disk, which belongs to whichever scan ran last. `_coverage_run_id` is
    # the real scan_run_id (`response_scan_id` below is MAX(scanned_at) in
    # the no-scan_id branch, which is not the key calibration rows use).
    # A-03 / A-05 (258 review WR-04): pushed sensor rows carry no scan_run_id,
    # so a view that includes them (even mixed with a local scan's rows in
    # the 5-minute bracket, review-2 WR-01) uses the recorded calibration of
    # the first MergeRun at or after the bracket's last sensor row (Phase 264
    # D-02; only the sensor rows set that time) with or without `?segment=`. Rows of one local scan keep that scan's own
    # calibration even under `?segment=`: a query parameter never changes it.
    try:
        if is_sensor_origin(endpoints):
            cal_profile, cal_weights, cal_recorded = resolve_sensor_session_calibration(
                db, endpoints,
            )
        else:
            cal_profile, cal_weights, cal_recorded = resolve_scan_calibration(
                db, _coverage_run_id,
            )
    except Exception:
        logger.exception("scan_latest: calibration resolution failed; scoring as balanced")
        cal_profile, cal_weights, cal_recorded = "balanced", None, False
    cal_note = calibration_note(cal_profile, cal_recorded)

    # Compute score and confidence
    # Phase 278 D-16/D-32: a failure is "not computed" (None), never a 0 or a
    # POOR. The exception is logged here and never reaches the response.
    score_failed = evidence_failed
    score_raw: dict = {}
    confidence_failed = evidence_failed
    confidence_raw: dict = {}
    if not evidence_failed:
        try:
            from quirk.intelligence.scoring import compute_readiness_score
            score_raw = compute_readiness_score(
                evidence, profile=cal_profile, weights=cal_weights,
            )
        except Exception:
            logger.exception("scan_latest: scoring failed; score not computed")
            score_raw = {}
            score_failed = True

        try:
            from quirk.intelligence.confidence import compute_confidence
            confidence_raw = compute_confidence(evidence)
        except Exception:
            logger.exception("scan_latest: confidence failed; confidence not computed")
            confidence_raw = {}
            confidence_failed = True
    not_computed_reason = SCORE_FAILED_STATEMENT if score_failed else None

    subscores_raw = score_raw.get("subscores", {})
    score = ScoreData(
        score=score_raw.get("score"),
        # Phase 194 / D-20: None when genuinely absent is distinguishable from
        # a computed rating. Phase 278 D-16: a live compute exception is the
        # same absence (None plus `not_computed_reason`), not a fabricated band.
        rating=score_raw.get("rating"),
        not_computed_reason=not_computed_reason,
        # SCORE-04 / D-09/D-10 (184.4): pass the cap reason through; None means
        # not capped. Field-by-field construction means an omission here would
        # silently drop it (RESEARCH Pitfall 1) — do not remove.
        rating_cap_reason=score_raw.get("rating_cap_reason"),
        subscores=SubScores(
            hygiene=subscores_raw.get("hygiene"),
            modern_tls=subscores_raw.get("modern_tls"),
            identity_trust=subscores_raw.get("identity_trust"),
            agility_signals=subscores_raw.get("agility_signals"),
            data_at_rest=subscores_raw.get("data_at_rest"),
            data_in_motion=subscores_raw.get("data_in_motion"),   # NEW — fixes silent drop
        ),
        drivers=score_raw.get("drivers", []),
        # Phase 188 SCORE-06 (RQ-3): coverage/version disclosure keys, passed
        # through from compute_readiness_score()'s score_raw dict so the
        # executive dashboard page can render "N of 6 domains assessed" next
        # to the overall gauge (188-04 Task 2).
        domains_assessed=score_raw.get("domains_assessed"),
        domains_total=score_raw.get("domains_total"),
        score_divisor=score_raw.get("score_divisor"),
        coverage_disclosure=score_raw.get("coverage_disclosure"),
        scoring_version=score_raw.get("scoring_version"),
        scoring_version_note=score_raw.get("scoring_version_note"),
        calibration_profile=cal_profile,
        calibration_recorded=cal_recorded,
        # Phase 278 D-16: "scored as <profile>" is false for a score not computed.
        calibration_note=None if score_failed else cal_note,
    )

    confidence = ConfidenceData(
        # Phase 278 D-16/D-32: None (not 0) when confidence could not be
        # computed; rating NO_DATA is the existing "none" value consumers use.
        confidence_score=(
            None if confidence_failed else confidence_raw.get("confidence_score", 0)
        ),
        confidence_rating=(
            "NO_DATA" if confidence_failed
            else confidence_raw.get("confidence_rating", "NO_DATA")
        ),
        # 184.1-06 / SC-3 / D-12: pass the formula-version marker through to the
        # HTTP response so a client can tell which formula produced this score.
        confidence_formula_version=confidence_raw.get("confidence_formula_version"),
        factor_breakdown=confidence_raw.get("factor_breakdown", {}),
    )

    # Derive remaining views
    # Phase 194 DASH-09/D-11/D-12: filter phantom certificates (failed TLS
    # handshakes with no cert_subject, or a recorded scan_error) BEFORE
    # CertItem construction so no consumer of this response ever sees a
    # phantom row. See _is_real_cert_endpoint() for the one-place rule.
    # Phase 257 SCORE-20 (D-20): the PQC probe's extra TLS row (no cert, no
    # error) is not a failed handshake, so it leaves both the list and the
    # excluded_cert_count.
    tls_endpoints = [
        ep for ep in endpoints
        if ep.protocol and ep.protocol.upper() == "TLS" and not is_pqc_probe_row(ep)
    ]
    real_cert_endpoints = [ep for ep in tls_endpoints if _is_real_cert_endpoint(ep)]
    excluded_cert_count = len(tls_endpoints) - len(real_cert_endpoints)
    certificates = [
        CertItem(
            host=ep.host,
            port=ep.port,
            cert_subject=ep.cert_subject,
            cert_issuer=ep.cert_issuer,
            cert_not_after=ep.cert_not_after,
            cert_pubkey_alg=ep.cert_pubkey_alg,
            cert_pubkey_size=ep.cert_pubkey_size,
            quantum_safety=_cert_quantum_safety(ep.cert_pubkey_alg),
        )
        for ep in real_cert_endpoints
    ]
    # Sort certificates by expiry ascending (soonest first, per UI-SPEC)
    certificates.sort(key=_cert_expiry_key)

    cbom_components = _derive_cbom(endpoints)
    # Phase 262 D-05/D-04: hardware is scoped to the resolved scan's own keys.
    # A sensor-origin session is scoped by its endpoints' push_payload_ids
    # ONLY; a local session by `_coverage_run_id` only. 262 review WR-03: the
    # legacy/sensor SESSION_BRACKET window has no scan_run_id filter, so a
    # keyed local scan that finished inside a later push's bracket lands in
    # `endpoints`; deriving run ids from that list attached its hardware to
    # the sensor session. A legacy NULL-key session gets an empty scope and
    # so no hardware.
    if is_sensor_origin(endpoints):
        _hw_run_ids: set = set()
        _hw_push_ids = {ep.push_payload_id for ep in endpoints if ep.push_payload_id}
    else:
        _hw_run_ids = {_coverage_run_id} if _coverage_run_id else set()
        _hw_push_ids = set()
    hardware_devices = _derive_hw_components(  # Phase 134 CBOM-02
        db, latest_ts, scan_run_ids=_hw_run_ids, push_payload_ids=_hw_push_ids,
    )

    # identity, not instant (SCORE-03/D-05): scan_id the UI round-trips back via
    # useScanData.ts:31 — must stay byte-unchanged, never stamped.
    response_scan_id = latest_ts.isoformat() if hasattr(latest_ts, "isoformat") else str(latest_ts)

    # Phase 181 SURF-03: closure/burndown data is scan-scoped. run_scan writes
    # RemediationItem, RemediationItemFingerprint and ScanClosureState keyed by
    # the run's scan_run_id (started_utc), the same key as
    # CryptoEndpoint.scan_run_id. `_coverage_run_id` is that key in both
    # branches. `response_scan_id` is NOT: with no scan_id it is
    # MAX(scanned_at), a different instant, so joining on it read every real
    # scan as "not recorded" (258-07 post-plan fix). Legacy rows with a NULL
    # scan_run_id have no closure rows at all, so None is the honest key.
    _closure_scan_run_id: Optional[str] = _coverage_run_id
    # Phase 278 D-32: no evidence -> no roadmap at all, marked so a page can tell
    # "none" from "not computed". No score -> the roadmap stays (the evidence is
    # good) but carries no lift and no score-derived driver hint.
    if evidence_failed:
        roadmap = RoadmapData(
            nodes=[], edges=[], not_computed_reason=SCORE_FAILED_STATEMENT,
        )
    else:
        roadmap = _derive_roadmap(
            evidence, {} if score_failed else score_raw, db=db,
            scan_run_id=_closure_scan_run_id,
            profile=cal_profile, weights=cal_weights,
            compute_lifts=not score_failed,
        )

    # Phase 201 LIFT-05: projected_score is an independent aggregate
    # simulation, never a sum of the per-node score_lift values above
    # (LIFT-02 non-additivity). `_derive_roadmap` returns `RoadmapData`
    # only — its return type is a pinned pre-existing contract exercised by
    # several 2-arg call sites in tests/test_dashboard_closure_burndown.py
    # and tests/test_roadmap_categorization_unification.py that must keep
    # working unmodified — so the items are re-derived here via the same
    # pure, deterministic `build_phased_roadmap(evidence, score_raw)` rather
    # than threading a tuple back out of `_derive_roadmap`. Degrades to
    # None on any failure; never fabricated.
    projected_score = None
    try:
        if score_failed:
            raise _ScoreNotComputed()
        from quirk.intelligence.roadmap import build_phased_roadmap
        _projection_items = build_phased_roadmap(evidence, score_raw).get("items", [])
        projected_score = compute_projected_score(
            evidence, _projection_items, profile=cal_profile, weights=cal_weights,
        )
    except _ScoreNotComputed:
        projected_score = None
    except Exception:
        logger.exception("scan_latest: score projection failed (advisory-only, skipping)")
        projected_score = None

    # Phase 67 RESUME-02: load partial_failures from scan_checkpoints.
    # CR-02: response_scan_id is MAX(scanned_at) (tz-naive ISO), but scan_checkpoints
    # rows are keyed by scan_run_id = started_utc (tz-aware ISO, different event).
    # Resolve the correct scan_run_id via ScanJob: find the completed ScanJob
    # whose completed_at is closest to latest_ts — its scan_run_id is the checkpoint key.
    # 237 review WR-03: D-14 writes checkpoints for every CLI and scheduled
    # scan under the endpoints' own scan_run_id, so prefer that exact id
    # whenever it has checkpoint rows. The ScanJob +/-30 min window below is
    # only the legacy fallback (it misses scans with no ScanJob and can bind a
    # neighbouring job's checkpoints).
    _checkpoint_scan_run_id: Optional[str] = None
    if _coverage_run_id:
        try:
            from quirk.models import ScanCheckpoint as _ScanCheckpoint
            if (
                db.query(_ScanCheckpoint.scan_run_id)
                .filter(_ScanCheckpoint.scan_run_id == _coverage_run_id)
                .first()
                is not None
            ):
                _checkpoint_scan_run_id = _coverage_run_id
        except Exception as exc:
            logger.debug("checkpoint id lookup failed (non-fatal): %s", safe_str(exc))
    try:
        _latest_ts_naive = latest_ts if isinstance(latest_ts, datetime) else None
        if _checkpoint_scan_run_id is None and _latest_ts_naive is not None:
            # Search window: scan completed within 30 minutes of latest_ts
            _window = timedelta(minutes=30)
            _job = (
                db.query(ScanJob)
                .filter(
                    ScanJob.status == "completed",
                    ScanJob.scan_run_id.isnot(None),
                    ScanJob.completed_at >= _latest_ts_naive - _window,
                    ScanJob.completed_at <= _latest_ts_naive + _window,
                )
                .order_by(ScanJob.completed_at.desc())
                .first()
            )
            if _job and _job.scan_run_id:
                _checkpoint_scan_run_id = _job.scan_run_id
    except Exception:
        pass
    partial_failures = _load_partial_failures(db, _checkpoint_scan_run_id) if _checkpoint_scan_run_id else []

    return ScanLatestResponse(
        meta=ScanMeta(
            scan_id=response_scan_id,
            scan_run_id=_coverage_run_id,  # Phase 268 D-02
            scanned_at=latest_ts if isinstance(latest_ts, datetime) else None,
            total_endpoints=len(endpoints),
            total_findings=len(findings),
        ),
        score=score,
        confidence=confidence,
        findings=findings,
        certificates=certificates,
        cbom_components=cbom_components,
        roadmap=roadmap,
        identity_findings=identity_findings,
        identity_checks=identity_checks,                       # Phase 279 D-17
        motion_findings=_derive_motion_findings(endpoints),   # NEW — Phase 36 DASH-05
        dar_findings=_derive_dar_findings(endpoints),          # Phase 39 GAP-04
        hardware_findings=_derive_hardware_findings(  # Phase 128 HWCOMPAT-07
            db, latest_ts, scan_run_ids=_hw_run_ids, push_payload_ids=_hw_push_ids,
        ),
        hardware_devices=hardware_devices,                     # Phase 134 CBOM-02
        partial_failures=partial_failures,                     # Phase 67 RESUME-02
        burndown=_derive_closure_burndown(db, _closure_scan_run_id),  # Phase 181 SURF-03
        excluded_cert_count=excluded_cert_count,                # Phase 194 DASH-09/D-13
        coverage=_coverage_for(_coverage_run_id),  # Phase 235.3 D-09
        projected_score=projected_score,                        # Phase 201 LIFT-05
        cve_snapshot_stale=hw_cve.is_cve_table_stale(),         # Phase 259 D-09
        cve_last_verified=hw_cve.CVE_TABLE_META["last_verified"],  # Phase 259 D-09
    )


def _is_real_cert_endpoint(ep: Any) -> bool:
    """Phase 194 DASH-09 / D-12: a TLS endpoint is a "real" certificate row
    only if it has a cert_subject AND carries no scan_error. Both halves are
    required — a subject with a scan_error (stale data from a prior probe) is
    still phantom, and a subject-less endpoint is never a certificate at all.
    This is the single named home for the phantom-cert exclusion rule; do
    not duplicate this predicate elsewhere.
    """
    return bool(ep.cert_subject) and not ep.scan_error


def _cert_quantum_safety(algorithm: Optional[str]) -> Optional[str]:
    if not algorithm:
        return None
    try:
        from quirk.cbom.classifier import classify_algorithm, quantum_safety_label
        _, nist_level, _ = classify_algorithm(algorithm)
        raw = quantum_safety_label(nist_level)
        return _QS_DISPLAY.get(raw, "Unknown")
    except Exception:
        return "Unknown"


def _side_not_computed(side: str) -> dict:
    """Phase 278 D-16: a compare side whose evidence or scoring raised.

    These used to raise straight out of /api/compare (a 500 that hid the whole
    comparison). The side now reads score None and rating "" (as /api/scans
    does for a session that fails to score). The caller logs the exception;
    it is never sent.
    """
    logger.exception("compare: scoring failed for side %s; score not computed", side)
    return {"score": None, "rating": "", "subscores": {}, "drivers": [], "failed": True}


@router.get("/compare", response_model=CompareResponse)
def compare_scans(
    a: str = Query(..., description="scan_id of scan A (newer)"),
    b: str = Query(..., description="scan_id of scan B (baseline)"),
    db: Session = Depends(get_db),
) -> CompareResponse:
    """GET /api/compare?a=X&b=Y — return a structured diff between two scan sessions.

    Phase 66 D-07: score delta, subscore deltas, added/removed findings,
    endpoint diff (only_in_a, only_in_b, changed_endpoints).

    Auth: inherited from router-level require_auth (do NOT add per-route — Pitfall 4).
    Error handling:
      - a == b  → HTTP 400 (Cannot compare a scan to itself.)
      - malformed scan_id → HTTP 400 (Invalid scan_id format.)
      - session not found  → HTTP 404
    """
    if a == b:
        raise HTTPException(status_code=400, detail=format_error("DASHBOARD-007"))
    try:
        ts_a = datetime.fromisoformat(a)
        ts_b = datetime.fromisoformat(b)
    except ValueError:
        raise HTTPException(status_code=400, detail=format_error("DASHBOARD-004"))

    # RVW-003: resolve by stored session key (falls back to the legacy 1-second
    # window for rows written before scan_run_id existed). The fromisoformat()
    # calls above remain the format guard — a real scan_run_id IS an ISO
    # timestamp (the run's started_utc), so both id spaces parse identically.
    eps_a = _fetch_session_endpoints_by_id(db, a)
    eps_b = _fetch_session_endpoints_by_id(db, b)
    if not eps_a:
        raise HTTPException(status_code=404, detail=format_error("DASHBOARD-005"))
    if not eps_b:
        raise HTTPException(status_code=404, detail=format_error("DASHBOARD-005"))

    # Scores + subscores (D-07)
    # compute_readiness_score returns subscores as a plain dict — use dict access
    # 184.4-07 (D-07): derive findings PER SIDE so each side's band reflects its
    # own severity — a shared or swapped findings list here would make the
    # comparison lie in a way a mere non-None check would not catch.
    # Phase 228 D-23: /compare now includes identity + service findings too.
    fa = derive_dashboard_scoring_findings(eps_a)
    fb = derive_dashboard_scoring_findings(eps_b)
    # Phase 258 D-02 (CAL-02): each side is scored under ITS OWN scan's
    # calibration from the resolver, so a side's number here equals that
    # scan's headline and history number. Never one side's profile for both.
    # A-05 (258 review WR-04): a side made of pushed sensor rows uses the
    # recorded calibration of the first MergeRun at or after its last sensor
    # scan (Phase 264 D-02), as its headline does.
    if is_sensor_origin(eps_a):
        cal_a = resolve_sensor_session_calibration(db, eps_a)
    else:
        cal_a = resolve_scan_calibration(db, a)
    if is_sensor_origin(eps_b):
        cal_b = resolve_sensor_session_calibration(db, eps_b)
    else:
        cal_b = resolve_scan_calibration(db, b)
    try:
        evidence_a = build_evidence_summary(eps_a, fa)
        sd_a = compute_readiness_score(evidence_a, profile=cal_a[0], weights=cal_a[1])
    except Exception:
        sd_a = _side_not_computed("a")
    try:
        evidence_b = build_evidence_summary(eps_b, fb)
        sd_b = compute_readiness_score(evidence_b, profile=cal_b[0], weights=cal_b[1])
    except Exception:
        sd_b = _side_not_computed("b")
    # Phase 188 SCORE-06 / 188-04 Task 1 (RQ-3): sd_a["score"]/subscores may be
    # None (zero domains assessed / a specific category unassessed). Both
    # CompareScanSummary.score and SubscoreDelta's fields are now
    # Optional[int] -- an unassessed side yields an explicit null delta
    # rather than a coerced-to-zero fabrication (mirrors
    # quirk/intelligence/trends.py's current_score/previous_score/score_delta
    # None-guard pattern).
    score_a = sd_a["score"]
    score_b = sd_b["score"]
    sub_a = sd_a["subscores"]  # dict: {"hygiene": int|None, "modern_tls": int|None, ...}
    sub_b = sd_b["subscores"]

    def _delta(key: str) -> int | None:
        va = sub_a.get(key)
        vb = sub_b.get(key)
        if va is None or vb is None:
            return None
        return int(va) - int(vb)

    subscore_deltas = SubscoreDelta(
        hygiene=_delta("hygiene"),
        modern_tls=_delta("modern_tls"),
        identity_trust=_delta("identity_trust"),
        agility_signals=_delta("agility_signals"),
        data_at_rest=_delta("data_at_rest"),
        data_in_motion=_delta("data_in_motion"),
    )

    # Finding diff (237 D-03/D-04): keyed by trends.finding_key (host, port,
    # canonical title, instance or ""; instance added in 245 COUNT-08) via the
    # shared trends.index_findings; severity is not
    # part of identity. A (host, port) that errored in scan a is excluded from
    # BOTH sides, so it is neither a phantom removal nor a phantom addition
    # (review CR-01/WR-05).
    errored_a = {(ep.host, ep.port) for ep in eps_a if ep.scan_error is not None}
    ka = index_findings(fa, errored_a)
    kb = index_findings(fb, errored_a)

    def _to_compare(f: dict) -> CompareFinding:
        return CompareFinding(
            host=f.get("host") or "",
            protocol=f.get("protocol"),
            severity=f.get("severity") or "INFO",
            port=f.get("port"),
            title=f.get("title"),
            description=f.get("description"),
            instance=f.get("instance"),  # Phase 268 D-12
        )

    def _sort_key(f: dict):
        return (
            severity_rank(f.get("severity")),
            str(f.get("host") or ""),
            f.get("port") if f.get("port") is not None else -1,
            f.get("title") or "",
            f.get("instance") or "",  # Phase 268 D-12
        )

    added_findings = [
        _to_compare(f) for f in sorted((ka[k] for k in ka.keys() - kb.keys()), key=_sort_key)
    ]
    removed_findings = [
        _to_compare(f) for f in sorted((kb[k] for k in kb.keys() - ka.keys()), key=_sort_key)
    ]

    # Endpoint diff: host sets, plus the posture rule in endpoint_diff (Phase
    # 275): one row per host is not enough to compare (a host has many rows).
    hosts_a = {host_without_port(ep) for ep in eps_a if ep.host}  # 278 D-03, D-51
    hosts_b = {host_without_port(ep) for ep in eps_b if ep.host}
    only_in_a = sorted(hosts_a - hosts_b)
    only_in_b = sorted(hosts_b - hosts_a)
    changed_endpoints = [
        CompareEndpoint(host=host, reason=reason)
        for host, reason in changed_endpoint_reasons(eps_a, eps_b)
    ]

    # Scan-pair-scoped hardware lifecycle drift block (Phase 156 HWLC-10/D-04).
    # Advisory-only: a drift-read failure must never turn a working comparison
    # into a 500 (T-156-11).
    hardware_drift: list = []
    try:
        drift_rows = (
            db.query(HardwareDriftEvent)
            .filter(
                HardwareDriftEvent.detected_at > ts_b,
                HardwareDriftEvent.detected_at <= ts_a,
            )
            .order_by(HardwareDriftEvent.detected_at.desc(), HardwareDriftEvent.host)
            .all()
        )
        lookup = build_device_lookup(db)
        hardware_drift = [serialize_drift_event(row, lookup) for row in drift_rows]
    except Exception as exc:
        logger.warning(
            "Hardware drift block skipped in /api/compare (non-fatal): %s", safe_str(exc)
        )
        hardware_drift = []

    # Phase 268 D-08: per-side completion status, same rule as /api/scans
    # (a/b strings straight into session_status). Never 500s Compare, but a
    # status-query failure fails CLOSED for keyed sides (WR-03): their status is
    # unknown, so they read "incomplete" and the client withholds the numbers.
    # NULL-key (legacy/sensor) sides have no completion record to consult and
    # stay "complete", as they do when the lookup works.
    _status_lookup_failed = False
    try:
        _incomplete = incomplete_scan_run_ids(db)
        _running = running_scan_run_ids(db)
    except Exception as exc:
        logger.warning("Compare status lookup failed (keyed sides marked incomplete): %s", safe_str(exc))
        _incomplete, _running = set(), set()
        _status_lookup_failed = True

    def _side_status(side_id: str, side_eps: list) -> str:
        if _status_lookup_failed and any(ep.scan_run_id for ep in side_eps):
            return "incomplete"
        return session_status(side_id, _incomplete, _running)

    # Phase 188 SCORE-06: SubScores fields are Optional[int] (a category may be
    # unassessed) -- pass sub_a/sub_b values through as-is (no int() coercion,
    # which would crash on None) rather than defaulting to 0, so an unassessed
    # category is disclosed as None on this comparison surface too.
    return CompareResponse(
        scan_a=CompareScanSummary(
            scan_id=a, scanned_at=ts_a, score=score_a, subscores=SubScores(
                hygiene=sub_a.get("hygiene"),
                modern_tls=sub_a.get("modern_tls"),
                identity_trust=sub_a.get("identity_trust"),
                agility_signals=sub_a.get("agility_signals"),
                data_at_rest=sub_a.get("data_at_rest"),
                data_in_motion=sub_a.get("data_in_motion"),
            ),
            rating=sd_a.get("rating", ""),
            rating_cap_reason=sd_a.get("rating_cap_reason"),
            calibration_profile=cal_a[0],
            calibration_recorded=cal_a[2],
            # Phase 278 D-16: "scored as ..." is false for a side that failed to score.
            calibration_note=(
                None if sd_a.get("failed") else calibration_note(cal_a[0], cal_a[2])
            ),
            status=_side_status(a, eps_a),
        ),
        scan_b=CompareScanSummary(
            scan_id=b, scanned_at=ts_b, score=score_b, subscores=SubScores(
                hygiene=sub_b.get("hygiene"),
                modern_tls=sub_b.get("modern_tls"),
                identity_trust=sub_b.get("identity_trust"),
                agility_signals=sub_b.get("agility_signals"),
                data_at_rest=sub_b.get("data_at_rest"),
                data_in_motion=sub_b.get("data_in_motion"),
            ),
            rating=sd_b.get("rating", ""),
            rating_cap_reason=sd_b.get("rating_cap_reason"),
            calibration_profile=cal_b[0],
            calibration_recorded=cal_b[2],
            # Phase 278 D-16: "scored as ..." is false for a side that failed to score.
            calibration_note=(
                None if sd_b.get("failed") else calibration_note(cal_b[0], cal_b[2])
            ),
            status=_side_status(b, eps_b),
        ),
        score_delta=(score_a - score_b) if score_a is not None and score_b is not None else None,
        subscore_deltas=subscore_deltas,
        added_findings=added_findings,
        removed_findings=removed_findings,
        endpoints_only_in_a=only_in_a,
        endpoints_only_in_b=only_in_b,
        changed_endpoints=changed_endpoints,
        hardware_drift=hardware_drift,
    )


@router.get("/jobs/{job_id}/result-summary")
def get_job_result_summary(job_id: str, db: Session = Depends(get_db)) -> dict:
    """GET /api/jobs/{job_id}/result-summary — endpoint count for zero-result detection.

    Returns {endpoint_count: int} for the job's own lifetime window
    [started_at, completed_at]. Endpoints carry per-probe scanned_at values
    spread across the whole run, so a same-second window on the run-start
    timestamp (the /api/scan/latest?scan_id= pattern) undercounts to zero
    for any scan longer than one second (live-UAT defect, Phase 121).
    Fail-safe: returns {endpoint_count: 0} when started_at is None rather
    than raising (T-121-I-07 — read-only COUNT bounded to one job window).
    """
    row = db.get(ScanJob, job_id)
    if row is None:
        raise HTTPException(status_code=404, detail=format_error("DASHBOARD-008"))
    if row.started_at is None:
        return {"endpoint_count": 0}
    window_start = row.started_at
    # completed_at is None while the job is still running; bound at "now"
    # (naive UTC to match the DB's naive-UTC scanned_at storage).
    window_end = row.completed_at or datetime.now(timezone.utc).replace(tzinfo=None)
    count = (
        db.query(CryptoEndpoint)
        .filter(
            CryptoEndpoint.scanned_at >= window_start,
            CryptoEndpoint.scanned_at <= window_end,
        )
        .count()
    )
    return {"endpoint_count": count}


def _coverage_response(db_path, scan_run_id) -> ScanCoverageResponse:
    payload = load_scan_coverage(db_path, scan_run_id)
    return ScanCoverageResponse(
        recorded=payload["recorded"],
        ran=payload["ran"],
        skipped=payload["skipped"],
        phases=[ScanCoveragePhase(**entry) for entry in payload["phases"]],
    )


def _coverage_for(scan_run_id: Optional[str]) -> Optional[ScanCoverageResponse]:
    """Phase 235.3 D-09: coverage block for /scan/latest; None on any failure
    (the page must still render) or when no scan_run_id was resolved."""
    if not scan_run_id:
        return None
    try:
        return _coverage_response(_default_db_path(), scan_run_id)
    except Exception as exc:  # noqa: BLE001 - degrade to None, never 500
        logger.debug("coverage load skipped: %s", safe_str(exc))
        return None


@router.get("/scans/{scan_run_id}/coverage", response_model=ScanCoverageResponse)
def get_scan_coverage(scan_run_id: str) -> ScanCoverageResponse:
    """GET /api/scans/{scan_run_id}/coverage — OBS-02 / Phase 192 Plan 09.

    Reads through `quirk.reports.coverage.load_scan_coverage` — the SAME loader
    the report pipeline uses (Plan 07) — so the dashboard and the reports can
    never disagree about which phases ran. No second query against the
    underlying phase-record table here (T-192-33).

    A scan_run_id with no recorded rows returns HTTP 200 with `recorded: false`,
    never a 404 — "this scan predates coverage tracking" is a real, renderable
    answer (D-15).

    Auth: inherited from router-level require_auth (do NOT add per-route).
    """
    db_path = _default_db_path()
    return _coverage_response(db_path, scan_run_id)


@router.get("/jobs/{job_id}/coverage", response_model=ScanCoverageResponse)
def get_job_coverage(job_id: str, db: Session = Depends(get_db)) -> ScanCoverageResponse:
    """GET /api/jobs/{job_id}/coverage — resolves the job's scan_run_id and
    returns the same payload as `get_scan_coverage`. Unknown job_id -> 404
    via DASHBOARD-008, matching `get_job_result_summary`.

    Auth: inherited from router-level require_auth (do NOT add per-route).
    """
    row = db.get(ScanJob, job_id)
    if row is None:
        raise HTTPException(status_code=404, detail=format_error("DASHBOARD-008"))
    db_path = _default_db_path()
    return _coverage_response(db_path, row.scan_run_id)
