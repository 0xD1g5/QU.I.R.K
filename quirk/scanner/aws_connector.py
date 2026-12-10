"""AWS cloud connector for cryptographic resource enumeration (SCAN-06).

Scans ACM certificates, KMS keys, CloudFront distributions, and ELB listeners.
Uses ambient credential resolution only — no credentials stored in this module.
Degrades gracefully when boto3 is not installed.
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import List, Optional

from quirk.models import CryptoEndpoint
from quirk.scanner.target_outcome import (
    OUTCOME_ANSWERED,
    TargetOutcomeContractError,
    outcome_for_cloud_exception,
)
from quirk.util.safe_exc import safe_str

# Phase 72 D-08: KMS key states that cannot encrypt new data — skip during scan.
_KMS_SKIP_STATES = frozenset({"Disabled", "PendingDeletion", "PendingImport", "Unavailable"})

# ---------------------------------------------------------------------------
# boto3 optional import (D-15, D-17)
# ---------------------------------------------------------------------------
try:
    import boto3
    BOTO3_AVAILABLE = True
except ImportError:
    boto3 = None  # type: ignore[assignment]
    BOTO3_AVAILABLE = False

# ---------------------------------------------------------------------------
# KMS KeySpec -> (algorithm, key_size) mapping
# ---------------------------------------------------------------------------
KMS_KEY_SPEC_MAP = {
    "RSA_2048": ("RSA", 2048),
    "RSA_3072": ("RSA", 3072),
    "RSA_4096": ("RSA", 4096),
    "ECC_NIST_P256": ("ECDSA", 256),
    "ECC_NIST_P384": ("ECDSA", 384),
    "ECC_NIST_P521": ("ECDSA", 521),
    "ECC_SECG_P256K1": ("ECDSA", 256),
    "SYMMETRIC_DEFAULT": ("AES", 256),
    "HMAC_224": ("HMAC", 224),
    "HMAC_256": ("HMAC", 256),
    "HMAC_384": ("HMAC", 384),
    "HMAC_512": ("HMAC", 512),
    "SM2": ("SM2", 256),
}


def aws_target_label(service: str, region: str, endpoint_url: Optional[str]) -> str:
    """Label-contract helper (Phase 235.3 D-05): pure, builds the target label.

    ONLY the scan closure calls this, to build ``TargetOutcomes`` expected. The
    scanners here record against ``outcomes.sole_target()`` and never recompute a
    label, so an empty account cannot produce a phantom ``target_unanswered`` row.
    """
    if service == "s3":
        return f"s3:{endpoint_url or region}"
    return f"{service}:{region}"


def _note_answered(note) -> None:
    if note is not None:
        note(OUTCOME_ANSWERED, "", False)


def _note_failure(note, exc, row_emitted: bool = False) -> None:
    if note is not None:
        kind, detail = outcome_for_cloud_exception(exc)
        note(kind, detail, row_emitted)



def _scan_acm(session, logger, *, _note=None) -> List[CryptoEndpoint]:
    """Enumerate ACM certificates using paginator (pitfall: must use paginator, not list_certificates directly)."""
    results: List[CryptoEndpoint] = []
    try:
        client = session.client("acm")
        paginator = client.get_paginator("list_certificates")
        for page in paginator.paginate():
            for cert_summary in page.get("CertificateSummaryList", []):
                arn = cert_summary.get("CertificateArn", "")
                # Phase 72 D-07 (WR-01): empty / whitespace ARNs come from malformed
                # listing responses; degrade gracefully like Phase 71 D-11.
                if not arn or not arn.strip():
                    if logger:
                        logger.v("ACM cert with empty ARN — skipping")
                    continue
                try:
                    detail = client.describe_certificate(CertificateArn=arn).get("Certificate", {})
                    key_alg = detail.get("KeyAlgorithm", "")
                    ep = CryptoEndpoint(
                        host=arn,
                        port=0,
                        protocol="AWS",
                        cert_pubkey_alg=key_alg,
                        cloud_scan_json=json.dumps(detail, default=str),
                        service_detail="ACM",
                    )
                    results.append(ep)
                except Exception as exc:
                    if logger:
                        logger.v(f"ACM describe_certificate failed for {arn}: {safe_str(exc)}")
        _note_answered(_note)
    except TargetOutcomeContractError:
        raise
    except Exception as exc:
        _note_failure(_note, exc)
        if logger:
            logger.v(f"ACM scan error: {safe_str(exc)}")
    return results


def _scan_rds_encryption(session, logger, *, _note=None) -> List[CryptoEndpoint]:
    """Detect RDS instance encryption-at-rest posture (DB-03).

    Derives service_detail from StorageEncrypted + KmsKeyId fields
    (NOT StorageEncryptionType -- that field does not exist in the boto3 API):
      RDS/none         -- StorageEncrypted == False -> HIGH finding
      RDS/sse-rds      -- StorageEncrypted True, KmsKeyId absent/empty
      RDS/sse-kms-aws  -- StorageEncrypted True, KmsKeyId with alias/aws/ pattern
      RDS/sse-kms-cmk  -- StorageEncrypted True, KmsKeyId present (customer-managed)
    """
    results: List[CryptoEndpoint] = []
    try:
        client = session.client("rds")
        paginator = client.get_paginator("describe_db_instances")
        for page in paginator.paginate():
            for db in page.get("DBInstances", []):
                db_id = db.get("DBInstanceIdentifier", "unknown")
                db_arn = db.get("DBInstanceArn", db_id)
                try:
                    encrypted = db.get("StorageEncrypted", False)
                    kms_key = str(db.get("KmsKeyId") or "").strip()

                    if not encrypted:
                        service_detail = "RDS/none"
                        severity = "HIGH"
                    elif not kms_key:
                        service_detail = "RDS/sse-rds"
                        severity = None
                    elif "alias/aws/" in kms_key:
                        service_detail = "RDS/sse-kms-aws"
                        severity = None
                    else:
                        service_detail = "RDS/sse-kms-cmk"
                        severity = None

                    db_port = int((db.get("Endpoint") or {}).get("Port") or 5432)
                    ep = CryptoEndpoint(
                        host=db_arn,
                        port=db_port,
                        protocol="RDS",
                        service_detail=service_detail,
                        scanned_at=datetime.now(timezone.utc).replace(tzinfo=None),
                    )
                    if severity:
                        ep.severity = severity
                    results.append(ep)

                except Exception as exc:
                    if logger:
                        logger.v(f"RDS instance scan error for {db_id}: {safe_str(exc)}")
        _note_answered(_note)
    except TargetOutcomeContractError:
        raise
    except Exception as exc:
        _note_failure(_note, exc)
        if logger:
            logger.v(f"RDS scan error: {safe_str(exc)}")
    return results


def _scan_eks_encryption(session, logger, session_start=None) -> List[CryptoEndpoint]:
    """Detect EKS cluster etcd encryption status (K8S-01 EKS path).

    Uses describe_cluster.encryptionConfig — an AWS management plane field, NOT a K8s API
    resource. The kubernetes Python client cannot retrieve this; only boto3 can.

    Severity ladder:
        encryptionConfig absent OR empty list            → HIGH/EKS/unencrypted
        encryptionConfig has resources=['secrets']       → EKS/encrypted:{keyArn} (no severity)
        encryptionConfig present but no secrets entry    → HIGH/EKS/unencrypted

    ISSUE-3: session_start threaded so all endpoints from a scan share scanned_at timestamp.
    """
    results: List[CryptoEndpoint] = []
    ts = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)
    try:
        client = session.client("eks")
        paginator = client.get_paginator("list_clusters")
        for page in paginator.paginate():
            for cluster_name in page.get("clusters", []):
                try:
                    resp = client.describe_cluster(name=cluster_name)
                    cluster = resp.get("cluster", {})
                    # Pitfall 3: handle both "encryptionConfig: []" and absent key.
                    enc_cfg = cluster.get("encryptionConfig", []) or []
                    if not enc_cfg:
                        # No encryption providers configured — single unencrypted finding.
                        ep = CryptoEndpoint(
                            host=f"aws://eks/{cluster_name}",
                            port=0,
                            protocol="KUBERNETES",
                            service_detail="EKS/unencrypted",
                            dat_scan_json=json.dumps(
                                {
                                    "cluster": cluster_name,
                                    "provider": "EKS",
                                    "encryptionConfig": enc_cfg,
                                },
                                default=str,
                            ),
                            scanned_at=ts,
                        )
                        ep.severity = "HIGH"
                        results.append(ep)
                    else:
                        # Phase 72 D-10 (WR-14): iterate full enc_cfg list, emit one
                        # finding per provider entry (EKS allows multiple providers).
                        for cfg in enc_cfg:
                            entry_resources = cfg.get("resources") or []
                            encrypts_secrets = "secrets" in entry_resources
                            if encrypts_secrets:
                                kms_key = (cfg.get("provider") or {}).get("keyArn", "")
                                service_detail = f"EKS/encrypted:{kms_key}"
                                severity = None
                            else:
                                service_detail = "EKS/unencrypted"
                                severity = "HIGH"
                            ep = CryptoEndpoint(
                                host=f"aws://eks/{cluster_name}",
                                port=0,
                                protocol="KUBERNETES",
                                service_detail=service_detail,
                                dat_scan_json=json.dumps(
                                    {
                                        "cluster": cluster_name,
                                        "provider": "EKS",
                                        "encryptionConfig": cfg,
                                    },
                                    default=str,
                                ),
                                scanned_at=ts,
                            )
                            if severity:
                                ep.severity = severity
                            results.append(ep)
                except Exception as exc:
                    if logger:
                        logger.v(f"EKS cluster scan error for {cluster_name}: {safe_str(exc)}")
    except Exception as exc:
        if logger:
            logger.v(f"EKS encryption scan error: {safe_str(exc)}")
    return results


def _scan_s3_encryption(
    session,
    logger,
    session_start=None,
    endpoint_url=None,
    *,
    outcomes=None,
) -> List[CryptoEndpoint]:
    """Detect S3 bucket encryption posture per bucket (STOR-01).

    Per D-06 severity ladder:
      ServerSideEncryptionConfigurationNotFoundError → HIGH/S3/unencrypted
      Empty Rules / SSEAlgorithm 'none'              → HIGH/S3/unencrypted
      SSEAlgorithm 'AES256'                          → S3/sse-s3 (no severity)
      SSEAlgorithm 'aws:kms' + alias/aws/s3 or absent KeyID → MEDIUM/S3/sse-kms-aws
      SSEAlgorithm 'aws:kms' + customer KeyID        → S3/sse-kms-cmk (no severity)

    Uses ThreadPoolExecutor(max_workers=10) per D-06. list_buckets is NOT a paginator
    (raises OperationNotPageableError); call it directly. ServerSideEncryptionConfiguration-
    NotFoundError is NOT a scan error — it IS the unencrypted detection path.

    Args:
        session: boto3 Session (or MagicMock in tests).
        logger: optional logger with .v() method.
        session_start: timezone-aware datetime; falls back to now() when absent (ISSUE-3).
        endpoint_url: optional MinIO/LocalStack endpoint override (D-08, Phase 28 chaos lab).
        outcomes: optional TargetOutcomes sink (Phase 235.3 D-05); one outcome is recorded
            against ``outcomes.sole_target()``. None keeps the previous behaviour.
    """
    # Phase 72 D-11 (WR-19): ThreadPoolExecutor / as_completed now imported at module scope.
    from botocore.exceptions import ClientError

    if not BOTO3_AVAILABLE:
        if logger:
            logger.v("boto3 failed to import (a core dependency; reinstall quirk-scanner) — S3 scanning unavailable")
        return []

    results: List[CryptoEndpoint] = []
    ts = (session_start or datetime.now(timezone.utc)).replace(tzinfo=None)
    recorded = False

    try:
        client_kwargs = {}
        if endpoint_url:
            client_kwargs["endpoint_url"] = endpoint_url
        client = session.client("s3", **client_kwargs)

        # list_buckets is NOT a paginator — calling get_paginator() raises OperationNotPageableError.
        buckets = client.list_buckets().get("Buckets", []) or []
        # D-03: list_buckets answered (even with zero buckets); per-bucket errors below
        # are inside an answered account and are never reclassified.
        if outcomes is not None:
            outcomes.answered(outcomes.sole_target())
            recorded = True

        def _classify(bucket_name: str):
            """Returns dict {service_detail, severity} or None to skip the bucket."""
            try:
                resp = client.get_bucket_encryption(Bucket=bucket_name)
                rules = (resp.get("ServerSideEncryptionConfiguration", {}) or {}).get("Rules", []) or []
                if not rules:
                    return {"service_detail": "S3/unencrypted", "severity": "HIGH"}
                rule = rules[0].get("ApplyServerSideEncryptionByDefault", {}) or {}
                algo = str(rule.get("SSEAlgorithm", "") or "").strip()
                kms_key = str(rule.get("KMSMasterKeyID") or "").strip()
                if algo == "AES256":
                    return {"service_detail": "S3/sse-s3", "severity": None}
                if algo == "aws:kms":
                    if not kms_key or "alias/aws/s3" in kms_key:
                        return {"service_detail": "S3/sse-kms-aws", "severity": "MEDIUM"}
                    return {"service_detail": "S3/sse-kms-cmk", "severity": None}
                # SSEAlgorithm "none" or unknown → unencrypted
                return {"service_detail": "S3/unencrypted", "severity": "HIGH"}
            except ClientError as exc:
                code = (exc.response or {}).get("Error", {}).get("Code", "") if hasattr(exc, "response") else ""
                if code == "ServerSideEncryptionConfigurationNotFoundError":
                    # Detection path — NOT a scan error
                    return {"service_detail": "S3/unencrypted", "severity": "HIGH"}
                if logger:
                    logger.v(f"S3 get_bucket_encryption error for {bucket_name}: {safe_str(exc)}")
                return None
            except Exception as exc:
                if logger:
                    logger.v(f"S3 get_bucket_encryption error for {bucket_name}: {safe_str(exc)}")
                return None

        def _build_endpoint(bucket):
            try:
                name = bucket.get("Name", "") if isinstance(bucket, dict) else ""
                if not name:
                    return None
                classification = _classify(name)
                if classification is None:
                    return None
                ep = CryptoEndpoint(
                    host=f"arn:aws:s3:::{name}",
                    port=0,
                    protocol="S3",
                    service_detail=classification["service_detail"],
                    dat_scan_json=json.dumps(
                        {"bucket": name, **classification}, default=str
                    ),
                    scanned_at=ts,
                )
                if classification["severity"]:
                    ep.severity = classification["severity"]
                return ep
            except Exception as exc:
                if logger:
                    logger.v(f"S3 endpoint build error for bucket {bucket!r}: {safe_str(exc)}")
                return None

        # Phase 72 D-09 (WR-13): as_completed + per-future .result() so _build_endpoint
        # failures are logged at WARNING and don't silently drop results.
        with ThreadPoolExecutor(max_workers=10) as executor:
            futures = {executor.submit(_build_endpoint, bucket): bucket for bucket in buckets}
            for f in as_completed(futures):
                bucket = futures[f]
                try:
                    ep = f.result()
                except Exception as exc:
                    if logger:
                        logger.v(f"S3 endpoint task crashed for bucket {bucket!r}: {safe_str(exc)}")
                    continue
                if ep is not None:
                    results.append(ep)

    except TargetOutcomeContractError:
        raise
    except Exception as exc:
        if outcomes is not None and not recorded:
            kind, detail = outcome_for_cloud_exception(exc)
            outcomes.record(outcomes.sole_target(), kind, detail)
        if logger:
            logger.v(f"S3 scan error: {safe_str(exc)}")

    return results


def _scan_kms(session, logger, *, _note=None) -> List[CryptoEndpoint]:
    """Enumerate KMS keys and map their KeySpec to algorithm/size."""
    results: List[CryptoEndpoint] = []
    try:
        client = session.client("kms")
        paginator = client.get_paginator("list_keys")
        for page in paginator.paginate():
            for key_entry in page.get("Keys", []):
                key_id = key_entry.get("KeyId", "")
                try:
                    metadata = client.describe_key(KeyId=key_id).get("KeyMetadata", {})
                    # Phase 72 D-08 (WR-02): skip keys in non-encrypting states; these
                    # cannot encrypt new data and pollute the scorecard.
                    state = metadata.get("KeyState")
                    if state in _KMS_SKIP_STATES:
                        if logger:
                            logger.info(f"KMS key {key_id} skipped (state={state})")
                        continue
                    arn = metadata.get("Arn", key_id)
                    # KeySpec preferred; fall back to CustomerMasterKeySpec for older keys
                    key_spec = metadata.get("KeySpec") or metadata.get("CustomerMasterKeySpec", "")
                    alg_name, key_size = KMS_KEY_SPEC_MAP.get(key_spec, (key_spec, None))
                    ep = CryptoEndpoint(
                        host=arn,
                        port=0,
                        protocol="AWS",
                        cert_pubkey_alg=alg_name,
                        cert_pubkey_size=key_size,
                        cloud_scan_json=json.dumps(metadata, default=str),
                        service_detail="KMS",
                    )
                    results.append(ep)
                except Exception as exc:
                    if logger:
                        logger.v(f"KMS describe_key failed for {key_id}: {safe_str(exc)}")
        _note_answered(_note)
    except TargetOutcomeContractError:
        raise
    except Exception as exc:
        try:
            from botocore.exceptions import ClientError as _BotoClientError
            _IAM_CODES = frozenset({"AccessDeniedException", "AccessDenied", "UnauthorizedOperation"})
            if isinstance(exc, _BotoClientError) and exc.response["Error"]["Code"] in _IAM_CODES:
                err_msg = f"aws-iam-denied:kms:{safe_str(exc)}"
                _note_failure(_note, exc, row_emitted=True)
                if logger:
                    logger.v(err_msg)
                results.append(CryptoEndpoint(
                    host="aws://kms",
                    port=0,
                    protocol="AWS",
                    scan_error=err_msg,
                ))
            else:
                _note_failure(_note, exc)
                if logger:
                    logger.v(f"KMS scan error: {safe_str(exc)}")
        except ImportError:
            _note_failure(_note, exc)
            if logger:
                logger.v(f"KMS scan error: {safe_str(exc)}")
    return results


def _scan_cloudfront(session, logger, *, _note=None) -> List[CryptoEndpoint]:
    """Enumerate CloudFront distributions and capture minimum TLS protocol version."""
    results: List[CryptoEndpoint] = []
    try:
        client = session.client("cloudfront")
        paginator = client.get_paginator("list_distributions")
        for page in paginator.paginate():
            dist_list = page.get("DistributionList", {})
            for item in dist_list.get("Items", []):
                arn = item.get("ARN", "")
                viewer_cert = item.get("ViewerCertificate", {})
                min_proto = viewer_cert.get("MinimumProtocolVersion", "")
                dist_data = {
                    "ARN": arn,
                    "Id": item.get("Id", ""),
                    "ViewerCertificate": viewer_cert,
                }
                ep = CryptoEndpoint(
                    host=arn,
                    port=443,
                    protocol="AWS",
                    tls_version=min_proto,
                    cloud_scan_json=json.dumps(dist_data, default=str),
                    service_detail="CloudFront",
                )
                results.append(ep)
        _note_answered(_note)
    except TargetOutcomeContractError:
        raise
    except Exception as exc:
        _note_failure(_note, exc)
        if logger:
            logger.v(f"CloudFront scan error: {safe_str(exc)}")
    return results


def _scan_elbv2(session, logger, *, _note=None) -> List[CryptoEndpoint]:
    """Enumerate ELBv2 load balancers and their HTTPS listener SSL policies."""
    results: List[CryptoEndpoint] = []
    try:
        client = session.client("elbv2")
        lb_paginator = client.get_paginator("describe_load_balancers")
        for lb_page in lb_paginator.paginate():
            for lb in lb_page.get("LoadBalancers", []):
                lb_arn = lb.get("LoadBalancerArn", "")
                try:
                    listeners_resp = client.describe_listeners(LoadBalancerArn=lb_arn)
                    for listener in listeners_resp.get("Listeners", []):
                        if listener.get("Protocol") not in ("HTTPS", "TLS"):
                            continue
                        listener_arn = listener.get("ListenerArn", "")
                        listener_port = listener.get("Port", 443)
                        ssl_policy = listener.get("SslPolicy", "")
                        ep = CryptoEndpoint(
                            host=listener_arn,
                            port=listener_port,
                            protocol="AWS",
                            tls_version=ssl_policy,
                            cloud_scan_json=json.dumps(listener, default=str),
                            service_detail="ELBv2",
                        )
                        results.append(ep)
                except Exception as exc:
                    if logger:
                        logger.v(f"ELBv2 describe_listeners failed for {lb_arn}: {safe_str(exc)}")
        _note_answered(_note)
    except TargetOutcomeContractError:
        raise
    except Exception as exc:
        _note_failure(_note, exc)
        if logger:
            logger.v(f"ELBv2 scan error: {safe_str(exc)}")
    return results


def scan_aws_targets(
    region: str,
    profile: Optional[str] = None,
    logger=None,
    *,
    outcomes=None,
) -> List[CryptoEndpoint]:
    """Enumerate AWS cryptographic resources and return as CryptoEndpoint list.

    Scans: ACM certificates, KMS keys, CloudFront distributions, ELBv2 HTTPS listeners.

    Args:
        region: AWS region name (e.g. "us-east-1").
        profile: Optional AWS named profile from ~/.aws/credentials.
        logger: Optional logger with .v() method.
        outcomes: optional TargetOutcomes sink (Phase 235.3 D-05). AWS is ONE target:
            answered if any sub-service answered, otherwise the highest-priority
            failure. Recorded against ``outcomes.sole_target()``. None = unchanged.

    Returns:
        List of CryptoEndpoint instances. Empty list if boto3 not installed.
    """
    if not BOTO3_AVAILABLE:
        if logger:
            logger.v("boto3 failed to import (a core dependency; reinstall quirk-scanner) — AWS scanning unavailable")
        return []
    notes: list = []

    def _note(kind, detail="", row_emitted=False):
        notes.append((kind, detail, row_emitted))

    try:
        session = boto3.Session(region_name=region, profile_name=profile)
    except Exception as exc:
        if outcomes is None:
            raise
        kind, detail = outcome_for_cloud_exception(exc)
        outcomes.record(outcomes.sole_target(), kind, detail)
        return []
    collector = _note if outcomes is not None else None
    results: List[CryptoEndpoint] = []
    results.extend(_scan_kms(session, logger, _note=collector))
    results.extend(_scan_cloudfront(session, logger, _note=collector))
    results.extend(_scan_elbv2(session, logger, _note=collector))
    results.extend(_scan_acm(session, logger, _note=collector))
    results.extend(_scan_rds_encryption(session, logger, _note=collector))
    if outcomes is not None:
        target = outcomes.sole_target()
        if any(k == OUTCOME_ANSWERED for k, _d, _r in notes):
            outcomes.answered(target)
        else:
            for kind, detail, row_emitted in notes:
                outcomes.record(target, kind, detail, row_emitted=row_emitted)
    return results
