---
type: todo
created: 2026-11-07
title: safe_str does not redact 20-character AWS access key ids (AKIA…)
source: Phase 235.3 plan 04 execution note
priority: low
area: quirk/util/safe_exc.py
status: completed
resolves_phase: null
owner: null
---

# safe_str does not redact 20-character AWS access key ids (AKIA…)

## Observed

`quirk/util/safe_exc.py::safe_str` redacts Vault tokens, URL userinfo, auth headers, API-key query params and
secret-shaped runs of 40+ base64 characters. An AWS access key id (`AKIA` / `ASIA` + 16 upper-case alphanumerics,
20 characters) matches none of these, so a botocore error message that quotes the key id passes through into scan
errors and logs. Found while 235.3 plan 04 routed S3/AWS credential failures through `safe_str`.

A key id is not a secret on its own, but it identifies the account and principal, and it does not belong in a
client deliverable.

## Fix sketch

Add `re.compile(r"\b(AKIA|ASIA|AGPA|AIDA|AROA|ANPA|ANVA|AIPA)[A-Z0-9]{16}\b")` to the redaction list, with a test
for a botocore `InvalidAccessKeyId` message.

## Feasibility & Effort

Small: one pattern plus one test. Check that the pattern does not over-redact report text (CBOM ids, hashes).

LEDGER row needed once `chore/master-ledger` merges (`.planning/LEDGER.md` is not on `v5282-open`).

## Resolution (2026-12-10)

Fixed by Phase 260 (SECG-04), PR #131, merge commit 27c4be5f on main. `safe_str` now collapses a message holding a
standalone AKIA/ASIA + 16-character access id to the exception class name (D-09/D-10): `AWS_ACCESS_KEY_ID_RE` at
quirk/util/safe_exc.py:25, listed in `_SENSITIVE_PATTERNS` at :53. Principal ids (AIDA/AROA) and short dummies are
kept, so report text is not over-redacted. The AWS connector's error and EKS/S3 verbose log lines go through
`safe_str`. Fix commit 00f7d1ab; review fix 40b7f746 (both ancestors of main). Test nodes:
tests/test_safe_exc.py::test_safe_str_redacts_standalone_akia_key_id, ::test_safe_str_redacts_standalone_asia_key_id,
::test_safe_str_keeps_short_dummy_key, ::test_safe_str_keeps_principal_ids, ::test_key_id_pattern_alone_ignores_64_hex,
::test_aws_connector_error_log_omits_access_key_id, ::test_aws_eks_and_s3_error_logs_omit_access_id. LEDGER row
261107-safe-str-misses-aws-access-key-ids closed in the Phase 260 close commit.
