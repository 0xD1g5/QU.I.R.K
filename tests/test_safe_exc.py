"""Phase 59 LEAK-01: safe_str credential-scrubbing unit corpus.

Decision enforcement:
  - LEAK-01: safe_str returns class-name-only when message matches any
    _SENSITIVE_PATTERNS regex; returns f'{ClassName}: {msg}' otherwise.

Public surface under test:
  quirk.util.safe_exc.safe_str(exc) -> str
"""
from __future__ import annotations

import pytest

from quirk.util.safe_exc import safe_str


def test_safe_str_default() -> None:
    result = safe_str(ValueError("some message"))
    assert result.startswith("ValueError")


def test_safe_str_scrubs_vault_token() -> None:
    exc = Exception("request to https://vault:8200?token=s.AbCdEfGhIjKlMnOpQrSt1234")
    assert safe_str(exc) == "Exception"


def test_safe_str_scrubs_connection_password() -> None:
    exc = Exception("cannot connect: postgresql://user:secret123@db:5432/mydb")
    assert safe_str(exc) == "Exception"


def test_safe_str_scrubs_gcp_adc() -> None:
    exc = Exception("File not found: /home/user/.config/gcloud/application_default_credentials.json")
    assert safe_str(exc) == "Exception"


def test_safe_str_scrubs_authorization_header() -> None:
    exc = Exception("HTTP 401: Authorization: Bearer abcdef.xyz123.token456")
    assert safe_str(exc) == "Exception"


def test_safe_str_scrubs_long_base64() -> None:
    exc = Exception("aws_secret=AKIAIOSFODNN7EXAMPLE0123456789abcdefghijkl")
    assert safe_str(exc) == "Exception"


def test_safe_str_benign_passthrough() -> None:
    result = safe_str(ConnectionRefusedError("[Errno 111] Connection refused"))
    assert result.startswith("ConnectionRefusedError:")
    assert "Connection refused" in result


def test_safe_str_handles_str_raise() -> None:
    class _BoomStr(Exception):
        def __str__(self) -> str:  # noqa: D401
            raise RuntimeError("boom")

    assert safe_str(_BoomStr()) == "_BoomStr"


# ---------------------------------------------------------------------------
# Phase 93 D-08: new credential shape corpus (API-key header, query-param, Basic)
# ---------------------------------------------------------------------------

def test_safe_str_scrubs_x_api_key_header() -> None:
    exc = Exception("X-Api-Key: QUIRK_SENTINEL_CRED_d41d8cd9")
    assert safe_str(exc) == "Exception"


def test_safe_str_scrubs_x_auth_token_header() -> None:
    exc = Exception("X-Auth-Token: QUIRK_SENTINEL_CRED_d41d8cd9")
    assert safe_str(exc) == "Exception"


def test_safe_str_scrubs_query_param_api_key() -> None:
    exc = Exception("https://api.host/v1?api_key=QUIRK_SENTINEL_CRED_d41d8cd9")
    assert safe_str(exc) == "Exception"


def test_safe_str_scrubs_query_param_token() -> None:
    exc = Exception("https://api.host/v1?token=QUIRK_SENTINEL_CRED_d41d8cd9")
    assert safe_str(exc) == "Exception"


def test_safe_str_scrubs_http_basic_credential() -> None:
    exc = Exception("Authorization: Basic dXNlcjpwYXNzd29yZA==")
    assert safe_str(exc) == "Exception"


def test_safe_str_scrubs_x_api_key_case_insensitive() -> None:
    exc = Exception("x-api-key: QUIRK_SENTINEL_CRED_d41d8cd9")
    assert safe_str(exc) == "Exception"


# ---------------------------------------------------------------------------
# Phase 260 SECG-04 (D-09, D-10): AWS access key id redaction
# ---------------------------------------------------------------------------

def test_safe_str_redacts_standalone_akia_key_id() -> None:
    exc = Exception("request signed with key=AKIAIOSFODNN7EXAMPLE was rejected")
    assert safe_str(exc) == "Exception"


def test_safe_str_redacts_standalone_asia_key_id() -> None:
    exc = Exception("temporary credential ASIAIOSFODNN7EXAMPLE has expired")
    assert safe_str(exc) == "Exception"


def test_safe_str_keeps_short_dummy_key() -> None:
    # 16-char harness dummy (tests/test_connector_coverage_e2e.py) is not a key id.
    msg = "access key AKIAHARNESSDUMMY was rejected"
    assert safe_str(Exception(msg)) == f"Exception: {msg}"


def test_key_id_pattern_alone_ignores_64_hex() -> None:
    # The 40+ run pattern already collapses a 64-char digest, so this control
    # is asserted against the new pattern alone: it is upper-case only.
    from quirk.util.safe_exc import AWS_ACCESS_KEY_ID_RE

    digest = "0" * 20 + "akia" + "0123456789abcdef" + "0" * 24
    assert len(digest) == 64
    assert AWS_ACCESS_KEY_ID_RE.search(digest) is None
    # The 64-char run alone cannot go red under re.IGNORECASE (the embedded
    # "akia" has no word boundary on either side), so also pin a word-bounded
    # lower-case 20-char token: only case-sensitivity keeps it unmatched.
    assert AWS_ACCESS_KEY_ID_RE.search(f"digest {digest[20:40]} ok") is None


def test_safe_str_keeps_32_hex_digest() -> None:
    msg = "object etag d41d8cd98f00b204e9800998ecf8427e did not match"
    assert safe_str(Exception(msg)) == f"Exception: {msg}"


@pytest.mark.parametrize(
    "principal_id",
    ["AIDAIOSFODNN7EXAMPLE", "AROAIOSFODNN7EXAMPLE"],
)
def test_safe_str_keeps_principal_ids(principal_id: str) -> None:
    # D-10: AIDA (user) / AROA (role) are principal ids, not access keys.
    msg = f"principal {principal_id} is not authorized"
    assert safe_str(Exception(msg)) == f"Exception: {msg}"


def test_aws_connector_error_log_omits_access_key_id(capsys) -> None:
    """SC4 log-line leg: the real ACM scan-error log line carries no key id.

    quirk.logging_util.Logger writes via print(), so capsys (not caplog) is
    the capture point (RESEARCH A3 fallback).
    """
    from botocore.exceptions import ClientError

    from quirk.logging_util import Logger
    from quirk.scanner.aws_connector import _scan_acm

    key_id = "AKIAIOSFODNN7EXAMPLE"

    class _Session:
        def client(self, name: str):
            raise ClientError(
                {
                    "Error": {
                        "Code": "InvalidClientTokenId",
                        "Message": f"The security token {key_id} is invalid.",
                    }
                },
                "ListCertificates",
            )

    results = _scan_acm(_Session(), Logger(verbose=True))
    out = capsys.readouterr().out
    assert results == []
    assert "ACM scan error: ClientError" in out, out
    assert key_id not in out, out


# ---------------------------------------------------------------------------
# 260 review WR-04: the EKS and S3 verbose log lines are scrubbed as well
# ---------------------------------------------------------------------------

_LEAKY_ID = "AKIAIOSFODNN7EXAMPLE"


def _client_error(op: str):
    from botocore.exceptions import ClientError

    return ClientError(
        {"Error": {"Code": "AccessDenied", "Message": f"The security token {_LEAKY_ID} is invalid."}},
        op,
    )


class _LeakyBucket(dict):
    def get(self, *args, **kwargs):
        raise _client_error("ListBuckets")


class _FailedFutureExecutor:
    """Stand-in pool whose every task finished with an exception."""

    def __init__(self, *args, **kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def submit(self, fn, *args, **kwargs):
        from concurrent.futures import Future

        fut: Future = Future()
        fut.set_exception(_client_error("GetBucketEncryption"))
        return fut


def _eks_session(*, fail_client: bool):
    class _Paginator:
        def paginate(self):
            return [{"clusters": ["c1"]}]

    class _Client:
        def get_paginator(self, name):
            return _Paginator()

        def describe_cluster(self, name):
            raise _client_error("DescribeCluster")

    class _Session:
        def client(self, name, **kwargs):
            if fail_client:
                raise _client_error("ListClusters")
            return _Client()

    return _Session()


def _s3_session(*, buckets, encryption_exc=None):
    class _Client:
        def list_buckets(self):
            return {"Buckets": buckets}

        def get_bucket_encryption(self, Bucket):
            raise encryption_exc

    class _Session:
        def client(self, name, **kwargs):
            return _Client()

    return _Session()


@pytest.mark.parametrize("case, expected", [
    ("eks-cluster", "EKS cluster scan error for c1: ClientError"),
    ("eks-scan", "EKS encryption scan error: ClientError"),
    ("s3-encryption-client-error", "S3 get_bucket_encryption error for b1: ClientError"),
    ("s3-encryption-other-error", "S3 get_bucket_encryption error for b1: RuntimeError"),
    ("s3-endpoint-build", "S3 endpoint build error for bucket {}: ClientError"),
    ("s3-endpoint-task", "S3 endpoint task crashed for bucket {'Name': 'b1'}: ClientError"),
], ids=["eks-cluster", "eks-scan", "s3-encryption-client-error", "s3-encryption-other-error",
        "s3-endpoint-build", "s3-endpoint-task"])
def test_aws_eks_and_s3_error_logs_omit_access_id(capsys, monkeypatch, case, expected) -> None:
    import quirk.scanner.aws_connector as aws
    from quirk.logging_util import Logger

    logger = Logger(verbose=True)
    if case == "eks-cluster":
        aws._scan_eks_encryption(_eks_session(fail_client=False), logger)
    elif case == "eks-scan":
        aws._scan_eks_encryption(_eks_session(fail_client=True), logger)
    elif case == "s3-encryption-client-error":
        aws._scan_s3_encryption(
            _s3_session(buckets=[{"Name": "b1"}], encryption_exc=_client_error("GetBucketEncryption")),
            logger,
        )
    elif case == "s3-encryption-other-error":
        aws._scan_s3_encryption(
            _s3_session(buckets=[{"Name": "b1"}],
                        encryption_exc=RuntimeError(f"token {_LEAKY_ID} refused")),
            logger,
        )
    elif case == "s3-endpoint-build":
        aws._scan_s3_encryption(_s3_session(buckets=[_LeakyBucket()]), logger)
    else:
        monkeypatch.setattr(aws, "ThreadPoolExecutor", _FailedFutureExecutor)
        aws._scan_s3_encryption(_s3_session(buckets=[{"Name": "b1"}]), logger)

    out = capsys.readouterr().out
    assert expected in out, out
    assert _LEAKY_ID not in out, out
