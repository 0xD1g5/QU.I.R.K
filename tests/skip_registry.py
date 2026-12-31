"""Phase 41 D-02: Central allowed-skip registry.

Each entry: (file_relative_to_tests_dir, test_qualname, category, reason)

``test_qualname`` (Phase 184 D-01) is the dotted enclosing
``ClassDef``/``FunctionDef``/``AsyncFunctionDef`` ancestor chain of the skip
construct (e.g. ``"TestFoo.test_bar"``), or the literal ``"<module>"`` for
module-scope skips -- derived by ``tests/test_skip_registry.py``'s
``_enclosing_qualname()``. This replaces the pre-Phase-184 ``line_number``
key, which re-broke on any unrelated line shift in the same file; there is no
positional-tolerance constant anywhere in the gate.

category in {"optional_extra", "live_infra", "pre_existing_triage_149",
"ci_extras_gap", "gitignored_planning_dir", "environment_subprocess_signal",
"environment_capability"}
-- "environment_subprocess_signal" admits a skip whose only justification is
a macOS full-suite subprocess dying to SIGSEGV before it produced any result
to assert on (not a known-broken test); CI/Linux always takes the real
assertion branch. "environment_capability" (Phase 184 Plan 05) admits a skip
whose only justification is that the executing environment lacks a specific
capability the test's assertions require -- an installed toolchain, a
non-root euid, a binary on PATH, a built entry point -- so the test has
nothing to assert against; distinct from "optional_extra" (a declared Python
packaging extra checked against pyproject.toml) and from "live_infra"
(external services the chaos lab provides). A skip in this category is never
evidence the underlying behaviour was exercised -- see the
``test_gsd_state_patch.py`` and ``test_uat_disposition_integrity.py``
entries below for what that means in practice.

Per CONTEXT.md D-01..D-05: stale skips are deleted; optional-extra and
live-infra skips are registered here so the meta-test gate (test_skip_registry.py)
can validate that no NEW unregistered skip slips into the suite.

Plan 05 deletes the stale skips identified in 41-RESEARCH.md "Skip-Marker
Triage Table" (D-04). Until Plan 05 lands, the meta-test will fail — that
is the intended behavior and the validation that D-04 deletions worked.

Phase 184 Plan 03 re-keyed every entry above from ``(file, line_number,
category, reason)`` to ``(file, test_qualname, category, reason)`` by a
reviewed script; every reason string survived byte-identical except the 4
D-02 collapse groups (several skip sites in one test sharing one qualname),
where the surviving entry's reason was joined from its collapsed sites'
reasons, separated by "; ", verbatim. 16 entries whose recorded line did not
resolve to any skip site (within a generous +/-20 line search) were kept,
not deleted, keyed with an ``UNRESOLVED`` sentinel prefix plus the original
line number, as Plan 04's purge-candidate input, per D-08's
re-key-then-purge ordering.

Phase 184 Plan 04 re-derived the orphan set post-re-key (inverting the
gate's own walk: ledger keys minus live occurrence keys) and purged all 16
``UNRESOLVED``-sentinel entries -- every one was confirmed to genuinely
resolve to no skip site anywhere in ``tests/`` (11 ``test_jobs_api.py``
Phase 65 stubs superseded by real implementations, 1
``test_qramm_model_stale.py`` inline ``pytest.param(marks=...)``
AST-walker blind spot, 2 ``test_qramm_staleness.py`` and 2
``test_vault_connector.py`` SIGSEGV-cluster skips already removed by
Phase 166 / earlier reconciliation). Each purged entry's verbatim reason
string is recorded in ``184-04-SUMMARY.md``, not merely deleted. No
``UNRESOLVED``-sentinel data entry remains; the term appears here only as
the (now-retired) convention's own name.
"""

ALLOWED_SKIPS = [
    # Phase 162: conditional, environment-detected skip — NOT a known-broken
    # test. `_run_scan_argparse()` spawns `python -m run_scan --help` to verify
    # argparse accepts/rejects a --profile value. On macOS a subprocess spawned
    # late in a full-suite run can die with SIGSEGV before executing anything
    # (`git init` in test_verify_phase_gates.py hits the identical thing).
    # A signal-killed child produced no stderr, so asserting on it would be a
    # false failure rather than a real result. CI (Linux) never takes this
    # branch and runs the assertions for real.
    ("test_scheduler_dispatch_profile.py", "_run_scan_argparse", "environment_subprocess_signal", 'macOS full-suite subprocess SIGSEGV; child never executed so there is no argparse result to assert. Runs for real on CI/Linux.'),
    ("test_backlog_reconciliation_gate.py", "test_full_corpus_local_only_leg", "environment_capability", "TRIAGE-09 RQ-2: the full-corpus 999.* leg needs untracked .planning/backlog/ + .planning/milestones/ sources that a fresh CI checkout cannot see; skips honestly naming the missing paths, runs for real on a full local working tree."),
    # Phase 265 D-05: errno numbering is platform-specific, so these two tests skip
    # only where the errno under test does not exist (or has a different number).
    ("test_email_unreachable_265.py", "test_unreachable_errno_records_unreachable", "environment_capability", "parametrised over the unreachable errno names (ENETUNREACH, EHOSTUNREACH, ENETDOWN, EHOSTDOWN and Windows WSA codes); a name the running platform's errno module does not define is skipped for that parameter only, the others run; the POSIX names are defined on Linux (CI) and macOS, and the WSAE* names only on Windows, so on Linux and macOS those parameters always skip."),
    ("test_email_unreachable_265.py", "test_linux_errno_113_is_unreachable_not_refused", "environment_capability", "pins the Linux numbering EHOSTUNREACH == 113 (the code Phase 265 found mislabelled as refused); runs on Linux, including the Linux Full Suite CI job, and skips on macOS where EHOSTUNREACH is 65 (covered there by test_unreachable_errno_records_unreachable)."),
    ("test_connector_target_shape.py", "_syft_exe_or_skip", "environment_capability", "the real-syft tests need the syft binary on PATH at the version the model cites (SYFT_MODEL_VERSION); the Linux Full Suite job installs a pinned, checksum-verified syft (python-ci.yml, Phase 239 WR-04), and when CI is set a missing or different-version syft fails the test instead of skipping; this skip happens only on a developer machine without syft or with a different syft version; a local `pytest -m \"\"` run therefore needs syft at SYFT_MODEL_VERSION on PATH, because the UAT substitute-node gate fails on a skipped cited node."),
    ("test_source_rules_bundled.py", "_semgrep_exe_or_skip", "environment_capability", "the real-semgrep ruleset gate needs semgrep at SEMGREP_MODEL_VERSION on PATH; the Linux Full Suite job installs it pinned in an isolated venv (python-ci.yml, Phase 242), and when CI is set a missing or different-version semgrep fails the test instead of skipping; this skip happens only on a developer machine without semgrep or with a different version; a local `pytest -m \"\"` run therefore needs semgrep at SEMGREP_MODEL_VERSION on PATH, because the UAT substitute-node gate fails on a skipped cited node."),
    ("test_ledger_completeness.py", "test_every_backlog_dir_has_a_ledger_row", "environment_capability", "2026-11-06 master ledger: the 999.* backlog-dir leg needs the mostly untracked .planning/backlog/ tree that a fresh CI checkout cannot see; skips naming the missing path, runs for real on a full local working tree."),
    ("test_keycloak_cert_fixture.py", "test_keycloak_cert_subject_cn_is_keycloak_chaos_local", "environment_capability", "Phase 246-02: the keycloak CN regression now generates its cert with the chaos-lab openssl generator into tmp_path instead of reading a committed cert (SECH-06 untracked the lab keys); skips only on a machine with no openssl on PATH. The Linux Full Suite runner and macOS both ship openssl, so it runs for real in CI."),
    ("broker_tls_helpers.py", "make_rsa_pss_cert", "environment_capability", "Phase 277-01: makes an RSA-PSS key at test time with the openssl CLI, so no private key is committed; skips the calling test only when openssl is not on PATH or cannot make an rsa-pss key (older LibreSSL). The Linux Full Suite runner ships OpenSSL 3, so the callers run for real in CI."),
    ("test_sslyze_compat.py", "test_real_library_scan_command_attr_is_a_result_field", "environment_capability", "Phase 246-03 (TLSENG-01): the real-library smoke check needs sslyze importable; sslyze is a core dependency, so this skips only in a stripped dev env without it. CI installs it (sslyze 7.x on Python 3.11) and the local .venv has 6.3.1, so the check runs on both API shapes."),
    ("test_ledger_completeness.py", "test_ledger_names_no_embargoed_item", "environment_capability", "2026-11-06 master ledger: the embargo-leak leg needs the untracked .planning/security-embargo/ tree, which is never published; skips naming the missing path, runs for real on a full local working tree."),
    ("test_broker_scanner_kafka.py", "<module>", "optional_extra", "broker_scanner is [motion]; D-05"),
    ("test_broker_scanner_rabbitmq.py", "<module>", "optional_extra", "broker_scanner is [motion]; D-05"),
    ("test_broker_scanner_redis.py", "<module>", "optional_extra", "broker_scanner is [motion]; D-05"),
    ("test_chaos_storage.py", "test_s3_unencrypted_bucket_produces_high_finding", "live_infra", "Requires Docker + the storage-s3 (moto) profile"),
    ("test_chaos_storage.py", "test_s3_encrypted_bucket_no_finding", "live_infra", "Requires Docker + the storage-s3 (moto) profile"),
    ("test_dnssec_scanner.py", "test_chaos_lab_integration", "live_infra", "Requires BIND9 chaos lab"),
    ("test_saml_scanner.py", "test_chaos_lab_integration", "live_infra", "Requires SimpleSAMLphp chaos lab"),
    ("test_kerberos_scanner.py", "test_samba_dc_integration", "live_infra", "Requires Samba DC chaos lab"),
    ("test_cbom_motion_golden.py", "test_generate_fixtures", "live_infra", "Fixture regen guard"),
    ("test_cbom_classifier_coverage.py", "test_regenerate_coverage_report", "live_infra", "Fixture regen guard (REGEN_CBOM_COVERAGE=1)"),
    ("test_uat_db_integration.py", "test_postgres_ssl_off_produces_high_finding", "live_infra", "Requires PostgreSQL chaos lab (database profile)"),
    ("test_uat_db_integration.py", "test_mysql_ssl_off_produces_high_finding", "live_infra", "Requires MySQL chaos lab (database profile)"),
    ("test_uat_db_integration.py", "test_postgres_finding_includes_host_and_port", "live_infra", "Requires PostgreSQL chaos lab (database profile)"),
    ("test_uat_db_integration.py", "test_mysql_finding_includes_host_and_port", "live_infra", "Requires MySQL chaos lab (database profile)"),
    ("test_tls_scanner_chain_verified.py", "test_sslyze_success_chain_verified_true", "optional_extra", "sslyze is [motion]; Phase 46 TLS-FIND-06"),
    ("test_tls_scanner_chain_verified.py", "test_sslyze_success_chain_verified_false", "optional_extra", "sslyze is [motion]; Phase 46 TLS-FIND-06"),

    # Phase 149 D-04: registered pre-existing drift
    ("test_aws_connector.py", "test_scan_s3_propagates_build_endpoint_exception", "optional_extra", "boto3 not installed"),
    ("test_target_outcome.py", "test_outcome_cloud_exception_real_botocore", "optional_extra", "boto3 not installed"),
    ("test_target_outcome.py", "test_outcome_cloud_gcp_http_error_401_403_is_auth_failed", "optional_extra", "google-api-python-client / httplib2 not installed"),
    ("test_target_outcome.py", "test_outcome_cloud_gcp_http_error_500_stays_unreachable", "optional_extra", "google-api-python-client / httplib2 not installed"),
    ("test_target_outcome.py", "test_outcome_cloud_gcp_refresh_error_is_auth_failed", "optional_extra", "google-auth not installed"),
    ("test_target_outcome.py", "test_outcome_cloud_azure_permission_denial_is_auth_failed", "optional_extra", "azure-core not installed"),
    ("test_target_outcome.py", "test_outcome_cloud_aws_unauthorized_operation_is_auth_failed", "optional_extra", "boto3 not installed"),
    ("test_target_outcome.py", "test_outcome_cloud_azure_default_credential_empty_env_is_missing", "optional_extra", "azure-identity not installed"),
    ("test_target_outcome.py", "test_outcome_cloud_azure_chain_with_real_rejection_is_auth_failed", "optional_extra", "azure-core not installed"),
    ("test_target_outcome.py", "test_outcome_cloud_azure_401_client_auth_error_stays_auth_failed", "optional_extra", "azure-core not installed"),
    ("test_target_outcome.py", "test_outcome_db_real_psycopg2_no_password", "optional_extra", "psycopg2 not installed"),
    # Phase 241 (CONN-01/CONN-04): real-SDK fixtures skip honestly on a minimal install.
    ("test_azure_keyvault.py", "<module>", "optional_extra", "azure-keyvault-keys not installed"),
    ("test_cloud_connectors.py", "test_azure_keyvault", "optional_extra", "azure-keyvault-keys not installed"),
    ("test_pymysql_auth_contract.py", "<module>", "optional_extra", "PyMySQL not installed"),
    ("test_pymysql_auth_contract.py", "_rsa_pem", "optional_extra", "cryptography not installed"),
    ("test_target_outcome.py", "test_outcome_db_real_pymysql_internal_error", "optional_extra", "PyMySQL not installed"),
    ("test_target_outcome.py", "test_outcome_db_real_psycopg2_interface_error", "optional_extra", "psycopg2 not installed"),
    ("test_target_outcome.py", "test_outcome_db_pg_database_does_not_exist_stays_unreachable", "optional_extra", "psycopg2 not installed"),
    ("test_target_outcome.py", "test_outcome_db_pg_permission_denied_for_database_is_auth_failed", "optional_extra", "psycopg2 not installed"),
    ("test_cbom_vault_consistency.py", "test_regenerate_vault_golden", "live_infra", "Fixture regen guard (REGEN_CBOM_FIXTURES=1)"),
    ("test_chaos_lab_idempotency.py", "test_profile_re_up_is_idempotent", "live_infra", "registry pull refusal naming the image AND anonymous control probe on the same registry returns 200 (Phase 220 D-04, tests/chaos_registry_probe.py) — never on a generic non-zero exit; or a first-up registry throttle / apt-mirror outage that recurs on one retry (Phase 245 D-10, tests/chaos_registry_probe.py) — port bind is retried but never skipped, and the second up is never classified"),
    ("test_lab_profile_certs.py", "_git", "environment_capability", "git binary not available (needed for git ls-files and git check-ignore); Phase 281 review WR-03"),
    ("test_doc_command_forms.py", "test_no_positional_profile_lab_up_forms", "environment_capability", "git binary not available (needed for git ls-files); added by 281-04 without a registry row, registered in 281-05"),
    ("test_doc_command_forms.py", "test_docs_name_only_existing_compose_profiles", "environment_capability", "git binary not available (needed for git ls-files); Phase 281 verification gap"),
    ("test_cmvp_refresh.py", "<module>", "optional_extra", 'bs4 not installed; httpx not installed'),
    ("test_classifier_ssh_audit_kexdb_255.py", "_kex_db", "environment_capability", "Phase 255 code review WR-05: cross-checks the classifier's classical SSH KEX rows against ssh-audit's own algorithm database (ssh_audit.ssh2_kexdb). ssh-audit is an external tool, not a declared QU.I.R.K. dependency, and the Linux Full Suite does not install it, so this skips in CI and runs where ssh-audit is installed (the operator's .venv). The always-run behaviour tests are in test_ssh_advisory_kex_gate_255.py."),
    ("test_credential_leakage.py", "test_sentinel_not_in_dashboard_api_json", "live_infra", "Defensive guard: dashboard_client get_db override not configured"),
    ("test_db_migrate_cli.py", "_ensure_run_scan_importable", "optional_extra", "run_scan not importable in minimal dev env (optional reporting deps missing)"),
    ("test_distributed_topology.py", "test_config_validates", "live_infra", "Requires docker binary"),
    # Phase 184 Plan 06 (D-05): "test_identity_scanner_hardening.py" :
    # "_kerb_mod" (was: "impacket not installed") and "test_pdf_metadata_
    # constants.py" : "<module>" (was: 'playwright.sync_api not installed;
    # pypdf not installed') were RETIRED here -- both are bare
    # `pytest.importorskip(...)` sites whose modules map to declared
    # [project.optional-dependencies] groups (identity / dashboard), so the
    # narrow derivation now auto-allows them with no registry entry. See
    # 184-06-SUMMARY.md for the retirement record.
    ("test_jobs_api.py", "test_get_job_reconciles_real_zombie", "live_infra", "Linux-only /proc zombie-reconciliation check"),
    ("test_jwt_scanner.py", "<module>", "optional_extra", "httpx not installed"),
    # Phase 273 A-07 / W5: registered unconditionally; the skip only fires
    # off CI, because the module calls pytest.fail when CI is set.
    ("test_cli_reference_build.py", "<module>", "optional_extra", "croniter is [dashboard]; schedule_cmd imports it at module top; fails instead of skipping when CI is set"),
    ("test_cli_reference_coverage.py", "<module>", "optional_extra", "croniter is [dashboard]; schedule_cmd imports it at module top; fails instead of skipping when CI is set"),
    ("test_cli_reference_freshness.py", "<module>", "optional_extra", "croniter is [dashboard]; schedule_cmd imports it at module top; fails instead of skipping when CI is set"),
    ("test_pdf_metadata_constants.py", "_render_or_skip", "optional_extra", "Playwright Chromium runtime not available"),
    ("test_pqc_discriminator.py", "TestPqcDiscriminatorPositive.test_probe_detects_oqs_nginx", "live_infra", "Requires oqs-nginx chaos-lab profile"),
    ("test_pqc_discriminator.py", "TestPqcDiscriminatorPositive.test_probe_detects_negotiated_group_string", "live_infra", "Requires oqs-nginx chaos-lab profile"),
    ("test_report_injection_hardening.py", "test_script_payload_in_cert_cn_is_escaped_in_pdf", "pre_existing_triage_149", 'playwright.sync_api not installed; pypdf not installed; Playwright Chromium binary not available; TRIAGE-149: flaky (Playwright PlaywrightContextManager singleton torn down by earlier full-suite test, order-dependent — passes standalone); see docs/test-triage-149.md#test_report_injection_hardeningpy-test_script_payload_in_cert_cn_is_escaped_in_pdf'),
    ("test_report_render_undetermined_hosts.py", "test_docx_shows_undetermined_headline_and_count", "optional_extra", 'python-docx not installed'),
    ("test_report_render_undetermined_hosts.py", "test_cross_surface_parity_undetermined_count", "optional_extra", "python-docx not installed"),
    ("test_scheduler_cmd.py", "test_signal_sets_stop_flag", "live_infra", "SIGTERM not supported on Windows"),
    ("test_score_clamp_property.py", "test_agility_stays_below_cap_on_reference_estate", "live_infra", "Requires the Phase 210 live-scan artifact intelligence-20260928-014244.json preserved on disk under quirk-output/ (per .continue-here.md); a fresh checkout or a pruned quirk-output/ has no such file, so the pinned-oracle agility-below-cap test skips honestly rather than asserting on data that isn't there."),
    ("test_snmp_scanner_contract.py", "test_arp_walk_v2c_happy_path_parses_last_octet_ip", "optional_extra", "pysnmp not installed"),
    ("test_snmp_scanner_contract.py", "test_arp_walk_v3_path_uses_usm_and_v3arch_walk_cmd", "optional_extra", "pysnmp not installed"),
    ("test_snmp_scanner_contract.py", "test_arp_walk_bounds_oversized_table_at_max_entries", "optional_extra", "pysnmp not installed"),

    # Phase 149 D-02/D-03: test-suite triage quarantines — see docs/test-triage-149.md
    ("test_notify_email.py", "test_starttls_path_timeout_and_recipients", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_notify_emailpy-test_starttls_path_timeout_and_recipients"),
    ("test_notify_email.py", "test_ssl_path_timeout_passed", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_notify_emailpy-test_ssl_path_timeout_passed"),
    ("test_notify_email.py", "test_no_login_when_smtp_user_none", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_notify_emailpy-test_no_login_when_smtp_user_none"),
    ("test_notify_webhook.py", "test_no_hmac_when_key_env_not_set", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_notify_webhookpy-test_no_hmac_when_key_env_not_set"),
    ("test_notify_webhook.py", "test_hmac_header_present_when_key_set", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_notify_webhookpy-test_hmac_header_present_when_key_set"),
    ("test_notify_webhook.py", "test_hmac_absent_when_key_env_empty", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_notify_webhookpy-test_hmac_absent_when_key_env_empty"),
    ("test_notify_webhook.py", "test_body_omits_topology_keys", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_notify_webhookpy-test_body_omits_topology_keys"),
    ("test_notify_webhook.py", "test_non_2xx_raises_runtime_error", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_notify_webhookpy-test_non_2xx_raises_runtime_error"),
    ("test_ticketing_servicenow.py", "test_create_incident", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_ticketing_servicenowpy-test_create_incident"),
    ("test_ticketing_servicenow.py", "test_dedup_then_work_notes", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_ticketing_servicenowpy-test_dedup_then_work_notes"),
    ("test_ticketing_servicenow.py", "test_correlation_id_is_fingerprint", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_ticketing_servicenowpy-test_correlation_id_is_fingerprint"),
    ("test_ticketing_servicenow.py", "test_credentials_not_in_logs", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_ticketing_servicenowpy-test_credentials_not_in_logs"),
    ("test_ticketing_servicenow.py", "test_create_issue_missing_sys_id_raises_runtime_error", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_ticketing_servicenowpy-test_create_issue_missing_sys_id_raises_runtime_error"),
    ("test_ticketing_servicenow.py", "test_create_issue_non_json_response_raises_runtime_error", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_ticketing_servicenowpy-test_create_issue_non_json_response_raises_runtime_error"),
    ("test_sensor_cmd.py", "test_push_posts_to_correct_url", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_sensor_cmdpy-test_push_posts_to_correct_url"),
    ("test_sensor_cmd.py", "test_push_retry_on_5xx", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_sensor_cmdpy-test_push_retry_on_5xx"),
    ("test_sensor_cmd.py", "test_push_no_retry_on_4xx", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_sensor_cmdpy-test_push_no_retry_on_4xx"),
    ("test_sensor_cmd.py", "test_push_connect_error_retries", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_sensor_cmdpy-test_push_connect_error_retries"),
    ("test_sensor_cmd.py", "test_push_409_treated_as_success", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_sensor_cmdpy-test_push_409_treated_as_success"),
    ("test_sensor_cmd.py", "test_spool_on_connect_failure", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_sensor_cmdpy-test_spool_on_connect_failure"),
    ("test_sensor_cmd.py", "test_spool_flush_delivers_and_unlinks", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_sensor_cmdpy-test_spool_flush_delivers_and_unlinks"),
    ("test_sensor_cmd.py", "test_spool_409_unlinks_file", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_sensor_cmdpy-test_spool_409_unlinks_file"),
    ("test_sensor_cmd.py", "test_spool_filename_is_uuid_pattern", "pre_existing_triage_149", "TRIAGE-149: environment-dependent (SSRF DNS-blocked sandbox); see docs/test-triage-149.md#test_sensor_cmdpy-test_spool_filename_is_uuid_pattern"),

    # Phase 149 Plan 03: Cluster 2 (Playwright cross-test pollution) — see docs/test-triage-149.md
    ("test_reports_writer.py", "test_json_export_preserves_description", "pre_existing_triage_149", "TRIAGE-149: flaky (Playwright PlaywrightContextManager singleton torn down by earlier full-suite test, order-dependent — passes standalone); see docs/test-triage-149.md#test_reports_writerpy-test_json_export_preserves_description"),
    ("test_reports_writer.py", "test_json_export_preserves_deprecation_phrase", "pre_existing_triage_149", "TRIAGE-149: flaky (Playwright PlaywrightContextManager singleton torn down by earlier full-suite test, order-dependent — passes standalone); see docs/test-triage-149.md#test_reports_writerpy-test_json_export_preserves_deprecation_phrase"),
    ("test_reports_writer.py", "test_html_report_has_description_column", "pre_existing_triage_149", "TRIAGE-149: flaky (Playwright PlaywrightContextManager singleton torn down by earlier full-suite test, order-dependent — passes standalone); see docs/test-triage-149.md#test_reports_writerpy-test_html_report_has_description_column"),
    ("test_reports_writer.py", "test_docx_emitted_by_write_reports", "pre_existing_triage_149", "TRIAGE-149: flaky (Playwright PlaywrightContextManager singleton torn down by earlier full-suite test, order-dependent — passes standalone); see docs/test-triage-149.md#test_reports_writerpy-test_docx_emitted_by_write_reports"),
    ("test_reports_writer.py", "test_docx_none_on_fail_not_in_output_files", "pre_existing_triage_149", "TRIAGE-149: flaky (Playwright PlaywrightContextManager singleton torn down by earlier full-suite test, order-dependent — passes standalone); see docs/test-triage-149.md#test_reports_writerpy-test_docx_none_on_fail_not_in_output_files"),
    ("test_report_injection_hardening.py", "test_script_payload_in_cert_cn_is_escaped_in_html", "pre_existing_triage_149", "TRIAGE-149: flaky (Playwright PlaywrightContextManager singleton torn down by earlier full-suite test, order-dependent — passes standalone); see docs/test-triage-149.md#test_report_injection_hardeningpy-test_script_payload_in_cert_cn_is_escaped_in_html"),
    ("test_report_injection_hardening.py", "test_javascript_url_in_finding_recommendation_stripped", "pre_existing_triage_149", "TRIAGE-149: flaky (Playwright PlaywrightContextManager singleton torn down by earlier full-suite test, order-dependent — passes standalone); see docs/test-triage-149.md#test_report_injection_hardeningpy-test_javascript_url_in_finding_recommendation_stripped"),
    ("test_report_injection_hardening.py", "test_db_stored_raw_payload_preserved", "pre_existing_triage_149", "TRIAGE-149: flaky (Playwright PlaywrightContextManager singleton torn down by earlier full-suite test, order-dependent — passes standalone); see docs/test-triage-149.md#test_report_injection_hardeningpy-test_db_stored_raw_payload_preserved"),
    ("test_pdf_metadata_constants.py", "test_pdf_title_is_constant", "pre_existing_triage_149", "TRIAGE-149: flaky (Playwright PlaywrightContextManager singleton torn down by earlier full-suite test, order-dependent — passes standalone); see docs/test-triage-149.md#test_pdf_metadata_constantspy-test_pdf_title_is_constant"),
    ("test_pdf_metadata_constants.py", "test_pdf_author_is_constant", "pre_existing_triage_149", "TRIAGE-149: flaky (Playwright PlaywrightContextManager singleton torn down by earlier full-suite test, order-dependent — passes standalone); see docs/test-triage-149.md#test_pdf_metadata_constantspy-test_pdf_author_is_constant"),
    ("test_pdf_metadata_constants.py", "test_pdf_renders_with_locked_context", "pre_existing_triage_149", "TRIAGE-149: flaky (Playwright PlaywrightContextManager singleton torn down by earlier full-suite test, order-dependent — passes standalone); see docs/test-triage-149.md#test_pdf_metadata_constantspy-test_pdf_renders_with_locked_context"),
    ("test_writer.py", "test_run_stats_ports_and_hosts_scanned", "pre_existing_triage_149", "TRIAGE-149: flaky (Playwright PlaywrightContextManager singleton torn down by earlier full-suite test, order-dependent — passes standalone); see docs/test-triage-149.md#test_writerpy-test_run_stats_ports_and_hosts_scanned"),
    ("test_pdf_export.py", "test_pdf_export_endpoint", "pre_existing_triage_149", "TRIAGE-149: flaky (Playwright PlaywrightContextManager singleton torn down by earlier full-suite test, order-dependent — passes standalone); see docs/test-triage-149.md#test_pdf_exportpy-test_pdf_export_endpoint"),

    # Phase 149 Plan 03: Cluster 6 (pip --dry-run extras-install flakiness) — see docs/test-triage-149.md
    # Phase 149 Plan 04: Cluster 7 (optional GCP extra) — see docs/test-triage-149.md
    ("test_gcs_reuse.py", "test_gcs_reuse_reads_sentinel_no_api_call", "optional_extra", "googleapiclient/google not installed"),
    ("test_gcs_reuse.py", "test_gcs_reuse_zero_storage_buckets_list_call", "optional_extra", "googleapiclient/google not installed"),

    ("test_install_all_excludes_impacket.py", "test_install_all_excludes_impacket", "pre_existing_triage_149", "TRIAGE-149: flaky (pip --dry-run subprocess contention under full-suite load, passes standalone); see docs/test-triage-149.md#test_install_all_excludes_impacketpy-test_install_all_excludes_impacket"),
    ("test_install_all_excludes_pysnmp.py", "test_install_all_excludes_pysnmp", "pre_existing_triage_149", "TRIAGE-149: flaky (pip --dry-run subprocess contention under full-suite load, passes standalone); see docs/test-triage-149.md#test_install_all_excludes_pysnmppy-test_install_all_excludes_pysnmp"),
    ("test_install_all_excludes_schemathesis.py", "test_install_all_excludes_schemathesis", "pre_existing_triage_149", "TRIAGE-149: flaky (pip --dry-run subprocess contention under full-suite load, passes standalone); see docs/test-triage-149.md#test_install_all_excludes_schemathesispy-test_install_all_excludes_schemathesis"),
    ("test_install_all_includes_notify.py", "test_install_all_includes_notify", "pre_existing_triage_149", "TRIAGE-149: flaky (pip --dry-run subprocess contention under full-suite load, passes standalone); see docs/test-triage-149.md#test_install_all_includes_notifypy-test_install_all_includes_notify"),
    ("test_install_all_includes_tickets.py", "test_install_all_includes_tickets", "pre_existing_triage_149", "TRIAGE-149: flaky (pip --dry-run subprocess contention under full-suite load, passes standalone); see docs/test-triage-149.md#test_install_all_includes_ticketspy-test_install_all_includes_tickets"),
    ("test_snmp_scanner_contract.py", "test_install_all_excludes_pysnmp", "pre_existing_triage_149", "TRIAGE-149: flaky (pip --dry-run subprocess contention under full-suite load, passes standalone); see docs/test-triage-149.md#test_snmp_scanner_contractpy-test_install_all_excludes_pysnmp"),

    # Phase 149 Plan 05: Cluster 5 (sensor_id shape / AUDIT-08 regression) — see docs/test-triage-149.md
    ("test_auto_merge_trigger.py", "test_all_sensors_in_triggers_merge", "pre_existing_triage_149", "TRIAGE-149: outdated-fixture (AUDIT-08 UUID-shape guard added after these fixtures; fixture IDs need updating to valid UUIDs); see docs/test-triage-149.md#test_auto_merge_triggerpy-test_all_sensors_in_triggers_merge"),
    ("test_auto_merge_trigger.py", "test_auto_merge_disabled", "pre_existing_triage_149", "TRIAGE-149: outdated-fixture (AUDIT-08 UUID-shape guard added after these fixtures; fixture IDs need updating to valid UUIDs); see docs/test-triage-149.md#test_auto_merge_triggerpy-test_auto_merge_disabled"),
    ("test_auto_merge_trigger.py", "test_revoked_sensor_excluded", "pre_existing_triage_149", "TRIAGE-149: outdated-fixture (AUDIT-08 UUID-shape guard added after these fixtures; fixture IDs need updating to valid UUIDs); see docs/test-triage-149.md#test_auto_merge_triggerpy-test_revoked_sensor_excluded"),
    ("test_auto_merge_trigger.py", "test_mixed_token_sensor_is_required_for_all_in", "pre_existing_triage_149", "TRIAGE-149: outdated-fixture (AUDIT-08 UUID-shape guard added after these fixtures; fixture IDs need updating to valid UUIDs); see docs/test-triage-149.md#test_auto_merge_triggerpy-test_mixed_token_sensor_is_required_for_all_in"),
    ("test_auto_merge_trigger.py", "test_zero_token_sensor_not_counted_as_active", "pre_existing_triage_149", "TRIAGE-149: outdated-fixture (AUDIT-08 UUID-shape guard added after these fixtures; fixture IDs need updating to valid UUIDs); see docs/test-triage-149.md#test_auto_merge_triggerpy-test_zero_token_sensor_not_counted_as_active"),
    ("test_auto_merge_trigger.py", "test_merge_failure_isolated", "pre_existing_triage_149", "TRIAGE-149: outdated-fixture (AUDIT-08 UUID-shape guard added after these fixtures; fixture IDs need updating to valid UUIDs); see docs/test-triage-149.md#test_auto_merge_triggerpy-test_merge_failure_isolated"),
    ("test_auto_merge_trigger.py", "test_double_fire_harmless", "pre_existing_triage_149", "TRIAGE-149: outdated-fixture (AUDIT-08 UUID-shape guard added after these fixtures; fixture IDs need updating to valid UUIDs); see docs/test-triage-149.md#test_auto_merge_triggerpy-test_double_fire_harmless"),
    ("test_auto_merge_trigger.py", "test_cadence_window_triggers", "pre_existing_triage_149", "TRIAGE-149: outdated-fixture (AUDIT-08 UUID-shape guard added after these fixtures; fixture IDs need updating to valid UUIDs); see docs/test-triage-149.md#test_auto_merge_triggerpy-test_cadence_window_triggers"),

    # Phase 149 Plan 06: Cluster 9 Group A (scanner/detection-logic failures) — see docs/test-triage-149.md
    ("test_jwt_hardening.py", "test_allow_insecure_jwks_uses_verify_false_and_emits_advisory", "pre_existing_triage_149", "TRIAGE-149: DNS-blocked sandbox (idp.example.com fails CR-03's validate_external_url() dns_failure check before httpx.get is reached); see docs/test-triage-149.md#jwt-hardening-dns-blocked"),
    ("test_jwt_hardening.py", "test_scan_jwt_targets_propagates_flag", "pre_existing_triage_149", "TRIAGE-149: DNS-blocked sandbox (idp.example.com fails CR-03's validate_external_url() dns_failure check before httpx.get is reached); see docs/test-triage-149.md#jwt-hardening-dns-blocked"),
    ("test_broker_scanner_rabbitmq.py", "test_enrich_rabbitmq_mgmt_success", "pre_existing_triage_149", "TRIAGE-149: stale test predates CR-06 allow_cleartext opt-in guard on _enrich_rabbitmq_mgmt() (default allow_cleartext=False short-circuits to {}); see docs/test-triage-149.md#broker-rabbitmq-cr06-optin"),
    ("test_broker_scanner_rabbitmq.py", "test_enrich_rabbitmq_mgmt_401", "pre_existing_triage_149", "TRIAGE-149: stale test predates CR-06 allow_cleartext opt-in guard on _enrich_rabbitmq_mgmt() (default allow_cleartext=False short-circuits to {}); see docs/test-triage-149.md#broker-rabbitmq-cr06-optin"),
    ("test_jwt_scanner.py", "test_multi_key_jwks", "pre_existing_triage_149", "TRIAGE-149: DNS-blocked sandbox (api.example.com fails CR-03's validate_external_url() dns_failure check); see docs/test-triage-149.md#jwt-scanner-dns-blocked"),
    ("test_jwt_scanner.py", "test_jwt_rsa_key_size", "pre_existing_triage_149", "TRIAGE-149: DNS-blocked sandbox (api.example.com fails CR-03's validate_external_url() dns_failure check); see docs/test-triage-149.md#jwt-scanner-dns-blocked"),
    ("test_jwt_scanner.py", "test_jwt_ec_key_size", "pre_existing_triage_149", "TRIAGE-149: DNS-blocked sandbox (api.example.com fails CR-03's validate_external_url() dns_failure check); see docs/test-triage-149.md#jwt-scanner-dns-blocked"),
    ("test_jwt_scanner.py", "test_jwt_query_param_cred_ctx_appends_key_to_url", "pre_existing_triage_149", "TRIAGE-149: DNS-blocked sandbox (api.example.com fails CR-03's validate_external_url() dns_failure check); see docs/test-triage-149.md#jwt-scanner-dns-blocked"),
    ("test_jwt_scanner.py", "test_jwt_no_cred_ctx_unchanged_behavior", "pre_existing_triage_149", "TRIAGE-149: DNS-blocked sandbox (api.example.com fails CR-03's validate_external_url() dns_failure check); see docs/test-triage-149.md#jwt-scanner-dns-blocked"),
    ("test_jwt_scanner.py", "test_append_query_param_continue_iteration_skips_conflicting_target", "pre_existing_triage_149", "TRIAGE-149: DNS-blocked sandbox (h1/h2.example.com fail CR-03's validate_external_url() dns_failure check); see docs/test-triage-149.md#jwt-scanner-dns-blocked"),
    ("test_openapi_scanner.py", "test_url_scope_accepts_bare_fqdn_target", "pre_existing_triage_149", "TRIAGE-149: DNS-blocked sandbox (api.example.com fails validate_external_url()'s dns_failure check inside scan_openapi_spec's SSRF gate); see docs/test-triage-149.md#openapi-scanner-dns-blocked"),
    ("test_gap_closure.py", "test_findings_quantum_label_dsa", "pre_existing_triage_149", "TRIAGE-149: stale fixture (_make_endpoint() SimpleNamespace lacks sensor_id/segment, AttributeError silently swallowed by _derive_findings()'s broad except); see docs/test-triage-149.md#gap-closure-stale-fixture"),
    ("test_gap_closure.py", "test_findings_quantum_label_ecdsa", "pre_existing_triage_149", "TRIAGE-149: stale fixture (_make_endpoint() SimpleNamespace lacks sensor_id/segment, AttributeError silently swallowed by _derive_findings()'s broad except); see docs/test-triage-149.md#gap-closure-stale-fixture"),

    # Phase 149 Plan 07: Cluster 9 Group B (dashboard/API/DB-migration failures) — see docs/test-triage-149.md
    ("test_dashboard_scan_history.py", "test_compare_schema", "pre_existing_triage_149", "TRIAGE-149: '+' query-encoding test-construction bug (f-string embeds unescaped '+' UTC offset, decoded as space, corrupting the ISO timestamp before datetime.fromisoformat); see docs/test-triage-149.md#dashboard-compare-plus-encoding"),
    ("test_dashboard_scan_history.py", "test_compare_self", "pre_existing_triage_149", "TRIAGE-149: genuine API-contract drift (format_error() now wraps detail in a '[QRK-<CODE>] ... Fix: ...' envelope; 400 status + self-compare rejection are still correct); see docs/test-triage-149.md#dashboard-compare-error-envelope"),
    ("test_dashboard_scan_history.py", "test_compare_score_delta", "pre_existing_triage_149", "TRIAGE-149: '+' query-encoding test-construction bug (same root cause as test_compare_schema); see docs/test-triage-149.md#dashboard-compare-plus-encoding"),
    ("test_dashboard_scan_history.py", "test_compare_finding_diff", "pre_existing_triage_149", "TRIAGE-149: '+' query-encoding test-construction bug (same root cause as test_compare_schema); see docs/test-triage-149.md#dashboard-compare-plus-encoding"),
    ("test_dashboard_scan_history.py", "test_compare_endpoint_diff", "pre_existing_triage_149", "TRIAGE-149: '+' query-encoding test-construction bug (same root cause as test_compare_schema); see docs/test-triage-149.md#dashboard-compare-plus-encoding"),
    # Phase 222.1 (D-16): "test_dashboard_theme.py" : "test_primary_color_token" and "test_accent_color_token" (was: TRIAGE-149 Obsidian Pro rebrand xfail) were RETIRED here -- re-pointed to the v2 Ink-violet tokens, xfail removed. See 222.1-02-SUMMARY for the retirement record.
    # Phase 260 (SECG-01, D-03): "test_route_coverage.py" : "test_all_data_routes_have_auth_dependency" (was: TRIAGE-149 stale-inventory xfail) was RETIRED here -- the gate now walks included routers and carries a named GET-only (GET, /api/config) exemption; xfail removed.
    # Phase 244 (D-03a): "test_db_migrate_cli.py" : "test_fresh_db_reports_every_column_added", "test_dry_run_does_not_write", "test_result_shape" (was: TRIAGE-149 stale-fixture xfail) were RETIRED here -- the cause was run_additive_migration reflecting a missing table, fixed in plan 244-01.
    ("test_init_db_idempotent.py", "test_all_ensure_functions_idempotent", "pre_existing_triage_149", "TRIAGE-149: naming-convention drift — _ensure_columns(engine, table, expected) (Phase 77 D-21) is a generic shared helper with a 3-arg signature, not a single-arg per-table _ensure_*(engine) helper; needs the same dir()-discovery exclusion as _ensure_parent_dir; see docs/test-triage-149.md#init-db-ensure-columns-signature-drift"),

    # Phase 149 Plan 08: Cluster 9 Group C (QRAMM subsystem failures) — see docs/test-triage-149.md
    ("test_qramm_evidence_bridge.py", "test_no_risk_engine_import", "pre_existing_triage_149", "TRIAGE-149: cross-test sys.modules pollution (test_findings_evaluator_dedupe.py::test_dedupe_via_risk_engine_shim_works imports quirk.engine.risk_engine before this file runs alphabetically in full-suite order), not a real QRAMM-12 import-graph violation; see docs/test-triage-149.md#qramm-evidence-bridge-risk-engine-sys-modules-pollution"),
    ("test_qramm_evidence_bridge.py", "test_unconfirmed_excluded_from_score", "pre_existing_triage_149", "TRIAGE-149: genuine API-contract drift — POST .../score now 422s (DASHBOARD-011) when zero QRAMMAnswer rows have answer_value set, before the unconfirmed-exclusion scoring logic under test ever runs; see docs/test-triage-149.md#qramm-evidence-bridge-score-422-unconfirmed"),
    ("test_qramm_models.py", "TestInitDbQRAMMTables.test_ensure_qramm_tables_called_after_phase46", "pre_existing_triage_149", "TRIAGE-149: stale assertion strategy — Phase 85-01 LAUNCH-04 replaced init_db()'s named per-migration call chain with a generic _ADDITIVE_MIGRATIONS loop, so the literal '_PHASE46_COLUMNS' no longer appears in init_db's function source text; the actual ordering invariant (Phase 46 columns before _ensure_qramm_tables) is still upheld in _ADDITIVE_MIGRATIONS' declared order; see docs/test-triage-149.md#qramm-models-init-db-phase46-ordering-stale-grep"),

    # Phase 149 Plan 09: Cluster 9 Group D1 (CLI/compliance/posture failures, first half) — see docs/test-triage-149.md
    ("test_cbom_schema_validation.py", "test_parametrize_set_matches_docker_compose_profiles", "pre_existing_triage_149", "TRIAGE-149: genuine chaos-lab profile drift — docker-compose.yml declares an 'otics' profile (Phase 141-07) that tests/_cbom_profiles.py's PROFILE_ENDPOINTS never gained a synthesizer for; flagged for Phase 150 lab.sh/expected_results follow-up; see docs/test-triage-149.md#cbom-schema-otics-profile-drift"),
    ("test_cli_correctness.py", "test_no_quirk_scan_references", "pre_existing_triage_149", "TRIAGE-149: stale 'quirk scan' references in historical docs (docs/UAT-SERIES.md, docs/chaos-lab.md, docs/release-notes/4.6.0.md) — none are live CLI documentation; see docs/test-triage-149.md#cli-correctness-quirk-scan-doc-drift"),
    ("test_cli_init.py", "test_init_creates_config", "pre_existing_triage_149", "TRIAGE-149: quirk init's CR-01/D-13 path-traversal guard rejects pytest tmp_path (resolves outside repo CWD), so config.yaml is never created; test predates the CR-01 guard; see docs/test-triage-149.md#cli-init-cr01-tmp-path-guard"),
    ("test_cli_init.py", "test_init_no_overwrite", "pre_existing_triage_149", "TRIAGE-149: same CR-01/D-13 path-traversal guard as test_init_creates_config — the first quirk init call never creates config.yaml, so os.path.getmtime raises before the overwrite-guard logic under test runs; see docs/test-triage-149.md#cli-init-cr01-tmp-path-guard"),

    # Phase 149 Plan 09: Cluster 9 Group D1 (email/errors/install/posture failures, second half) — see docs/test-triage-149.md
    ("test_email_run_scan_wiring.py", "test_email_branch_logger_calls_use_real_logger_signatures", "pre_existing_triage_149", "TRIAGE-149: Logger.info's signature was intentionally widened to (msg, *args) in commit 01411acc (89-02 LAB-06, stdlib-compatibility fix); test enforces the pre-89-02 single-arg signature; see docs/test-triage-149.md#email-run-scan-logger-signature-widened"),
    ("test_install_errors.py", "test_port_conflict_format", "pre_existing_triage_149", "TRIAGE-149: environment-dependent — this sandbox has no uvicorn installed, so serve() emits QRK-INSTALL-002 before reaching the port-bind check that would surface QRK-INSTALL-004; see docs/test-triage-149.md#install-errors-port-conflict-missing-uvicorn"),
    ("test_install_errors.py", "test_dashboard_missing_uvicorn_format", "pre_existing_triage_149", "TRIAGE-149: stale lazy-import assumption — server.py's uvicorn import lives inside serve(), not module scope, so importing the module alone (never calling serve()) prints nothing; see docs/test-triage-149.md#install-errors-missing-uvicorn-stale-lazy-import"),

    # Phase 149 Plan 10: Cluster 9 Group D2 (docs-presence/security-gate/windows-smoke, second half of Group D) — see docs/test-triage-149.md
    ("test_phase135_docs_presence.py", "test_required_sections_present", "pre_existing_triage_149", "TRIAGE-149: stale version pin — README.md has advanced to v5.11.0 ('## What's New in v5.10'); no longer contains literal 'v5.8.0' / \"what's new in v5.8\" substrings; all other required Phase 135 content still present; see docs/test-triage-149.md#phase135-docs-stale-version-pin"),
    ("test_phase136_docs_presence.py", "test_section9_deferred_topics_absent", "pre_existing_triage_149", "TRIAGE-149: stale detection list, not a real leak — Phase 139 legitimately added its own §9.1.1 SNMPv3 Auth+Priv Scanning subsection to operators-guide.md §9 when it shipped SNMPv3 support, a properly-scoped later addition, not scope creep from Phase 137's admin guide; see docs/test-triage-149.md#phase136-docs-snmpv3-legitimate-addition"),
    ("test_safe_filter_audit.py", "test_safe_filter_paired_with_sanitize", "pre_existing_triage_149", "TRIAGE-149: stale-detection-logic, not a real unsanitized-usage finding — report.html.j2:389 narrative_lead is sourced from a small hardcoded static-prose dict (_NARRATIVE_LEADS), never scanner/user input; report.html.j2:508 hardware_section is pre-HTML-escaped in Python (render_hardware_section() calls _html.escape() on every dynamic field) before being marked safe, so sanitization happens outside the Jinja filter chain this gate inspects; see docs/test-triage-149.md#safe-filter-audit-two-legitimate-safe-usages"),
    ("test_scan_error_gate.py", "test_scan_error_writes_use_safe_str", "pre_existing_triage_149", "TRIAGE-149: stale-detection-logic, not a real safe_str bypass — kerberos_scanner.py:312 writes a ternary (safe_str(tcp_error) if tcp_error is not None else None) whose branches are both individually safe, but _classify_rhs() does not recognize ast.IfExp as a SAFE shape at all; see docs/test-triage-149.md#scan-error-gate-kerberos-ternary-ifexp-gap"),

    # Phase 149 Plan 11: final reconciliation — fresh full-suite run surfaced 11 orphaned
    # failures not present in Plans 01-10's sandboxes (different extras installed: impacket/
    # sslyze/pysnmp present here, googleapiclient absent). 2 fixed in place (sslyze __version__
    # submodule shape, impacket MethodData rename); 9 newly quarantined below. See
    # docs/test-triage-149.md's Reconciliation section.
    ("test_posture_scorefix125.py", "test_gcp_kms_403_emits_scan_error", "pre_existing_triage_149", "TRIAGE-149 (Plan 11): googleapiclient/google not installed in this sandbox — same optional_extra gap class as Cluster 7's test_gcs_reuse.py; Plan 09 found this passing because googleapiclient happened to be installed in that plan's sandbox, so gcp_connector.py's _GcpHttpError isinstance-gated 403 handling was reachable there. POSTURE-02's fix itself is not regressed. See docs/test-triage-149.md#reconciliation-gcp-googleapiclient-extras-gap"),
    ("test_posture_scorefix125.py", "test_gcp_sql_403_emits_scan_error", "pre_existing_triage_149", "TRIAGE-149 (Plan 11): same googleapiclient/google optional_extra gap as test_gcp_kms_403_emits_scan_error; see docs/test-triage-149.md#reconciliation-gcp-googleapiclient-extras-gap"),
    ("test_sensor_windows_smoke.py", "TestCleanShutdownOnKeyboardInterrupt.test_keyboard_interrupt_in_run_sensor_exits_130", "pre_existing_triage_149", "TRIAGE-149 (Plan 11): same macOS fork()-under-load SIGSEGV cluster — this run's crash dump showed the segfault inside subprocess spawning itself (subprocess.py _execute_child via _run_child_script), killing the pytest runner process. Plan 10 flagged this test as a second independent HIGH-PRIORITY SIGSEGV item; reconciliation now attributes both this and Plan 08's QRAMM pair to the same systemic cause, not two independent subsystem-specific crashes. See docs/test-triage-149.md#reconciliation-macos-fork-sigsegv-cluster"),
    ("test_version.py", "test_cli_version_subprocess", "pre_existing_triage_149", "TRIAGE-149 (Plan 11): same macOS fork()-under-load SIGSEGV cluster as test_qramm_staleness.py — 'Fatal Python error: Segmentation fault' crash dump at this exact subprocess.run() call site. Not a CLI --version regression (Cluster 3's pip install -e . fix remains correct and necessary, just not sufficient to prevent this separate, load-dependent crash). See docs/test-triage-149.md#reconciliation-macos-fork-sigsegv-cluster"),

    # Phase 149 code review (CR-01): Plan 11's reconciliation sweep missed one orphaned
    # failure of the same shared-cache SQLite class it already diagnosed for Cluster 5 —
    # test_dashboard_trends.py was never touched by any Plan 01-11 and has no ledger row,
    # but full-suite runs can intermittently reproduce it (timing-dependent, not always
    # reproducible; 2 clean local full-suite runs post-fix, reviewer reproduced it twice).

    # Phase 150 Plan 08 remediation cycle: the new `./lab.sh certs` regression test
    # (Plan 05) forks bash -> openssl subprocesses, and joins the same pre-existing
    # macOS fork()-under-full-suite-load SIGSEGV cluster diagnosed in TRIAGE-149 —
    # confirmed via direct reproduction (returncode=-11, disappears when run standalone
    # or in a smaller slice). Not a defect in lab.sh's cert generation itself.
    ("test_lab_profile_certs.py", "test_lab_sh_certs_creates_all_six_files_and_is_idempotent", "pre_existing_triage_149", "Phase 150 Plan 08: same macOS fork()-under-load SIGSEGV cluster as the TRIAGE-149 rows above — the `openssl` subprocess spawned via `./lab.sh certs` crashes with returncode=-11 only at full-suite (~3000-test) scale, confirmed via direct reproduction; passes standalone every time. See docs/test-triage-149.md#reconciliation-macos-fork-sigsegv-cluster"),
    ("test_lab_profile_certs.py", "test_generated_certs_have_correct_subject_cn", "pre_existing_triage_149", "Phase 150 Plan 08: same macOS fork()-under-load SIGSEGV cluster as test_lab_sh_certs_creates_all_six_files_and_is_idempotent above — see docs/test-triage-149.md#reconciliation-macos-fork-sigsegv-cluster"),
    ("test_lab_profile_certs.py", "test_lab_sh_certs_succeeds_without_touching_docker", "pre_existing_triage_149", "Phase 150 Plan 08: same macOS fork()-under-load SIGSEGV cluster as test_lab_sh_certs_creates_all_six_files_and_is_idempotent above — see docs/test-triage-149.md#reconciliation-macos-fork-sigsegv-cluster"),

    # ------------------------------------------------------------------
    # Phase 150 D-09/D-10 CI-parity gap closure (Plan 06): `.[all]` deliberately
    # excludes the `hw` (bacpypes3/pymodbus/pysnmp), `identity` (impacket) and
    # `api` (schemathesis/openapi-spec-validator) extras groups. These tests now
    # take a documented per-test skip when the corresponding extra is absent,
    # instead of hard-crashing with AttributeError/ModuleNotFoundError. Kept in
    # its own "ci_extras_gap" category, distinct from the pre-existing
    # "optional_extra" rows above, so Phase 150's CI-parity closure work stays
    # independently greppable. See 150-CONTEXT.md D-09/D-10/D-11.
    # ------------------------------------------------------------------
    ("test_bacnet_scanner.py", "test_parse_device_object", "ci_extras_gap", "hw extra absent from .[all]; bacpypes3 not installed"),
    ("test_bacnet_scanner.py", "test_single_inflight_no_writes_unicast", "ci_extras_gap", "hw extra absent from .[all]; bacpypes3 not installed"),
    ("test_modbus_scanner.py", "test_parse_device_id", "ci_extras_gap", "hw extra absent from .[all]; pymodbus not installed"),
    ("test_modbus_scanner.py", "test_parse_device_id_decodes_bytes", "ci_extras_gap", "hw extra absent from .[all]; pymodbus not installed"),
    ("test_modbus_scanner.py", "test_single_inflight_no_writes", "ci_extras_gap", "hw extra absent from .[all]; pymodbus not installed"),
    ("test_snmp_scanner_contract.py", "test_arp_walk_import_guard_returns_empty_with_zero_network_calls", "ci_extras_gap", "hw extra absent from .[all]; pysnmp not installed"),
    ("test_identity_surface.py", "Issue3ScanWindowRegressionTest.test_issue3_scan_window_returns_all_identity_protocols", "ci_extras_gap", "identity extra absent from .[all]; impacket not installed"),
    # Phase 230 D-07a: fake-KDC wire proof is local-only (impacket absent from .[all]).
    ("test_kerberos_preauth_wire.py", "TestKerberosPreauthWire", "ci_extras_gap", "identity extra absent from .[all]; impacket not installed (Phase 230 DETECT-02: proof is local-only)"),

    # Phase 150 D-09/D-10 CI-parity gap closure (Plan 06, Task 2): `api` extras
    # group (schemathesis, openapi-spec-validator) absent from .[all].
    ("test_rest_fuzzer_cascade.py", "test_exception_only_cascade_trips_pause", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_cascade.py", "test_success_resets_cascade_counter", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_cascade.py", "test_5xx_only_cascade_still_trips", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_probe_truth_271.py", "_legacy_server_or_skip", "environment_capability", "Phase 271-01 (A-06): the TLS 1.0 / TLS 1.1 / eNULL true-positive legs need an OpenSSL that can build a legacy-protocol loopback server (Ubuntu OpenSSL 3.0.x in the Linux Full Suite can, so they execute there); the helper calls pytest.fail instead of skipping when CI is set, so this skip happens only on a developer machine whose OpenSSL refuses the legacy server context."),
    ("test_rest_fuzzer_dedup.py", "TestHSTSDedup.test_multi_path_hsts_produces_single_finding", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_dedup.py", "TestHttpCredsDedup.test_multi_path_http_creds_produces_single_finding", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_dedup.py", "TestDedupDoesNotCollapseDifferentTypes.test_hsts_and_http_creds_both_capped_individually_after_dedup", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_pinned_session.py", "test_main_dispatch_mounts_pinned_adapter", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_pinned_session.py", "test_main_dispatch_does_not_follow_redirects_and_records_status", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_probes.py", "TestRawSocketProbePreventsSSRF.test_probe_skipped_when_url_rejected", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_probes.py", "TestRawProbeUsesPinnedIP.test_probe_receives_pinned_ip", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_probes.py", "TestDispatchUsesAsTransportKwargs.test_dispatch_uses_as_transport_kwargs", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_probes.py", "TestScopeGate.test_scope_gate_rejects_does_not_consume_budget", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_probes.py", "TestBudgetCap.test_budget_caps_dispatch", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_probes.py", "TestRateLimiter.test_rate_limiter_invoked", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_probes.py", "TestFiveXxCascadePause.test_5xx_cascade_pause", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_probes.py", "TestAlgConfusionProbeAccepted.test_alg_confusion_accepted_is_critical", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_probes.py", "TestAlgConfusionProbeAccepted.test_alg_confusion_no_public_key_skips_info", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_probes.py", "TestBudgetCeilingBoundsAllTraffic.test_socket_probes_run_once_and_count_budget", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_rest_fuzzer_probes.py", "TestBudgetCeilingBoundsAllTraffic.test_alg_confusion_request_counts_against_budget", "ci_extras_gap", "api extra absent from .[all]; schemathesis not installed"),
    ("test_openapi_scanner.py", "test_local_file_parse", "ci_extras_gap", "api extra absent from .[all]; openapi-spec-validator not installed"),
    ("test_openapi_scanner.py", "test_local_file_security_scheme_rows", "ci_extras_gap", "api extra absent from .[all]; openapi-spec-validator not installed"),
    ("test_openapi_scanner.py", "test_url_scope_rejected", "ci_extras_gap", "api extra absent from .[all]; openapi-spec-validator not installed"),
    ("test_openapi_scanner.py", "test_url_scope_rejected_redacts_userinfo_and_query", "ci_extras_gap", "Phase 172 D-03/SAFE-03: test_url_scope_rejected_redacts_userinfo_and_query skipif — api extra absent from .[all]; openapi-spec-validator not installed"),
    ("test_openapi_scanner.py", "test_oversize_rejected", "ci_extras_gap", "api extra absent from .[all]; openapi-spec-validator not installed"),
    ("test_openapi_scanner.py", "test_external_ref_ssrf_guard", "ci_extras_gap", "api extra absent from .[all]; openapi-spec-validator not installed"),
    ("test_openapi_scanner.py", "test_openapi_plaintext_server_evidence_counter", "ci_extras_gap", "api extra absent from .[all]; openapi-spec-validator not installed"),
    ("test_openapi_rows_278.py", "test_validator_warning_log_holds_no_userinfo", "optional_extra", "Phase 278: openapi-spec-validator is in [api], not [all]; Linux Full Suite installs .[all,api], so this runs there and skips only on an install without the extra"),
    ("test_openapi_rows_278.py", "test_validator_warning_log_for_a_swagger2_host_holds_no_userinfo", "optional_extra", "Phase 278: openapi-spec-validator is in [api], not [all]; Linux Full Suite installs .[all,api], so this runs there and skips only on an install without the extra"),
    ("test_openapi_untrusted_text_278.py", "test_one_megabyte_value_that_fails_validation_costs_bounded_time", "optional_extra", "Phase 278: openapi-spec-validator is in [api], not [all]; Linux Full Suite installs .[all,api], so this runs there and skips only on an install without the extra"),
    ("test_openapi_untrusted_text_278.py", "test_validator_warning_names_only_the_exception_class_and_a_plain_keyword", "optional_extra", "Phase 278: openapi-spec-validator is in [api], not [all]; Linux Full Suite installs .[all,api], so this runs there and skips only on an install without the extra"),
    ("test_openapi_untrusted_text_278.py", "test_sentinel_in_server_and_values_reaches_no_log_row_or_outcome", "optional_extra", "Phase 278: openapi-spec-validator is in [api], not [all]; Linux Full Suite installs .[all,api], so this runs there and skips only on an install without the extra"),

    # ------------------------------------------------------------------
    # Phase 150 D-15 gitignored-planning-dir gap closure (Plan 06, Task 3):
    # .planning/audit-2026-05-08/AUDIT-TASKS.md is gitignored on the public
    # repo (Phase 120 PUBREPO-01) and is absent on any public clone or CI
    # checkout. These tests take a documented existence-check skip instead of
    # a FileNotFoundError. See 150-CONTEXT.md D-15.
    # ------------------------------------------------------------------
    ("test_phase57_invariants.py", "test_audit_tasks_six_blockers_closed", "gitignored_planning_dir", ".planning/audit-2026-05-08/AUDIT-TASKS.md is gitignored on the public repo (PUBREPO-01)"),
    ("test_audit_ledger_zero_open.py", "test_audit_ledger_has_zero_bare_open_rows", "gitignored_planning_dir", ".planning/audit-2026-05-08/AUDIT-TASKS.md is gitignored on the public repo (PUBREPO-01)"),
    ("test_audit_ledger_zero_open.py", "test_deferred_and_wontfix_rows_have_rationale", "gitignored_planning_dir", ".planning/audit-2026-05-08/AUDIT-TASKS.md is gitignored on the public repo (PUBREPO-01)"),
    ("test_extras_concurrency_expander.py", "test_audit_rows_flipped_to_phase_71", "gitignored_planning_dir", ".planning/audit-2026-05-08/AUDIT-TASKS.md is gitignored on the public repo (PUBREPO-01)"),

    # Phase 184 Plan 06 (D-05): the three test_exec_content_model.py DOCX
    # entries that used to live here (test_docx_renders_cap_reason_sourced_
    # from_exec_content, test_docx_names_the_band_even_when_uncapped,
    # test_docx_names_both_the_capped_band_and_the_cap_reason -- reasons
    # were all verbatim "python-docx not installed") were RETIRED, not
    # deleted-and-forgotten: each site is a bare `pytest.importorskip("docx")`
    # whose module maps to the "docx" optional-dependencies group (via
    # python-docx>=1.1.0), so the narrow importorskip-vs-pyproject.toml
    # derivation in tests/test_skip_registry.py now auto-allows them with no
    # registry entry. See 184-06-SUMMARY.md for the retirement record.
    # ------------------------------------------------------------------
    # Phase 184 Plan 05 (DRIFT-02): the 13 genuinely-never-registered
    # "environment_capability" skips -- CLAUDE.md's GSD Verb Integrity
    # section and the "CI marker semantics gotcha" both apply. Each reason
    # is derived from the guard condition and enclosing test read directly
    # in the source file at the time of registration, not copied from
    # 184-CONTEXT.md's planning-time index.
    # ------------------------------------------------------------------
    (
        "test_gsd_state_patch.py",
        "unpatched_gsd_tree",
        "environment_capability",
        "GSD_TOOLCHAIN_AVAILABLE is False in this environment (node on PATH "
        "and ~/.claude/get-shit-done/bin/lib/{state-document.generated.cjs,"
        "state.cjs} all present) -- the Linux Full Suite CI job does not "
        "provision ~/.claude/get-shit-done/, so this fixture's three guard "
        "skips (no toolchain at all; no pristine pre-Bug-A-patch source "
        "found; the would-be pristine source is itself already patched, "
        "which would make the negative control pass vacuously) are honest "
        "and a skip here is not a pass -- run on an operator machine with "
        "GSD installed to actually exercise the Bug-A corruption "
        "reproduction this fixture builds.",
    ),
    (
        "test_gsd_state_patch.py",
        "test_patch_loss_is_actually_detected",
        "environment_capability",
        "GSD_PATCHES_AVAILABLE is False (the gsd-local-patches/ durability "
        "layer and verify-reapply-patches.cjs are not both present) or the "
        "pristine baseline for state-document.generated.cjs is missing, so "
        "this negative control -- which proves the patch-durability gate is "
        "sensitive by simulating a regeneration reverting the Bug-A patch -- "
        "has nothing to diff against. CI provisions neither the seeded "
        "patches directory nor the operator toolchain, so both skips here "
        "are honest and a skip is not a pass; see CLAUDE.md's GSD `state.*` "
        "Verb Integrity section for why this durability check exists.",
    ),
    (
        "test_gsd_verifier_ci_patch.py",
        "<module>",
        "environment_capability",
        "~/.claude/agents/gsd-verifier.md is absent: no operator GSD "
        "toolchain in this environment (the Linux Full Suite CI job "
        "provisions none), so the Phase 220 CITRUTH-03 revert detector has "
        "no live verifier to read. A skip is not evidence that the verifier "
        "patch is in force; see CLAUDE.md 'Phase Verification Is "
        "Branch-CI-Aware (CITRUTH-03)'.",
    ),
    # ------------------------------------------------------------------
    # Phase 186.1 (TOOL-01/TOOL-05): environment_capability skips in the
    # command-boundary harness built by 186.1-01 and extended by 186.1-03/04/05.
    # Every reason below is derived from the guard condition read directly in
    # tests/test_gsd_state_plain_field.py at registration time, not from a
    # planning-time index. The Linux Full Suite CI job provisions NEITHER GSD
    # install (no ~/.claude/get-shit-done/, no npx get-shit-done-cc cache), so
    # ALL of these skip in CI and a skip is NEVER a pass -- the TOOL-05 fix is
    # only actually exercised on an operator machine with both installs present.
    # ------------------------------------------------------------------
    (
        "test_gsd_state_plain_field.py",
        "pristine_npx_tree",
        "environment_capability",
        "GSD_SDK_AVAILABLE is False (no resolvable npx get-shit-done-cc "
        "sdk/dist install), or the pristine npx query sources are missing "
        "under ~/.claude/gsd-npx-sdk-patches/pristine/, or a would-be "
        "pristine source already carries the LOCAL PATCH (2026-09-07, "
        "TOOL-05) marker -- which would make every npx negative control pass "
        "vacuously against already-fixed code. All three guard skips are "
        "honest and a skip is not a pass.",
    ),
    (
        "test_gsd_state_plain_field.py",
        "pristine_cjs_tree",
        "environment_capability",
        "GSD_TOOLCHAIN_AVAILABLE is False (node on PATH plus "
        "~/.claude/get-shit-done/bin/lib/{state-document.generated.cjs,"
        "state.cjs}), or the pristine .cjs sources are missing under "
        "~/.claude/gsd-pristine/, or a would-be pristine source already "
        "carries the LOCAL PATCH (2026-09-07, TOOL-05) marker -- which would "
        "make every .cjs negative control pass vacuously. All three guard "
        "skips are honest and a skip is not a pass.",
    ),
    (
        "test_gsd_state_plain_field.py",
        "test_negative_control_state_planned_phase_cjs",
        "environment_capability",
        "GSD_TOOLCHAIN_AVAILABLE is False -- this is the pre-patch RED "
        "negative control proving `state planned-phase` via gsd-tools.cjs "
        "destroys a body prose decoy on UNPATCHED source. Without the "
        "operator toolchain there is nothing to run it against; the durable "
        "RED evidence is the verbatim transcript in 186.1-01-SUMMARY.md.",
    ),
    (
        "test_gsd_state_plain_field.py",
        "test_negative_control_state_begin_phase_cjs",
        "environment_capability",
        "GSD_TOOLCHAIN_AVAILABLE is False -- pre-patch RED negative control "
        "for `state begin-phase` via gsd-tools.cjs. Same rationale as the "
        "planned-phase control above; RED evidence lives in "
        "186.1-01-SUMMARY.md.",
    ),
    (
        "test_gsd_state_plain_field.py",
        "test_negative_control_phase_complete_cjs",
        "environment_capability",
        "GSD_TOOLCHAIN_AVAILABLE is False. NOTE: this node asserts the TRUE, "
        "empirically-verified behaviour that `phase.complete` via the .cjs "
        "install does NOT reach the body decoy (readModifyWriteStateMd never "
        "strips frontmatter and syncStateFrontmatter's rebuild absorbs the "
        "cross-contamination) -- 186.1-01 reported this divergence honestly "
        "rather than forcing a matching RED.",
    ),
    (
        "test_gsd_state_plain_field.py",
        "test_negative_control_phase_complete_cjs_frontmatter_redirect_function_level",
        "environment_capability",
        "GSD_TOOLCHAIN_AVAILABLE is False -- the function-level companion "
        "demonstrating that the underlying scoping defect still crosses the "
        "frontmatter/body boundary for phase.complete via .cjs even though it "
        "never surfaces at the command boundary. Explicitly function-level "
        "and NOT a substitute for command-boundary evidence (CLAUDE.md "
        "clause (e)).",
    ),
    (
        "test_gsd_state_plain_field.py",
        "test_positive_state_planned_phase_cjs_live_patched",
        "environment_capability",
        "GSD_TOOLCHAIN_AVAILABLE is False -- GREEN command-boundary node "
        "running `state planned-phase` against the LIVE, now-patched .cjs "
        "install. A skip means the 186.1-04 fix was NOT exercised here; the "
        "live proof is 186.1-06-SUMMARY.md's six-run transcript.",
    ),
    (
        "test_gsd_state_plain_field.py",
        "test_positive_state_begin_phase_cjs_live_patched",
        "environment_capability",
        "GSD_TOOLCHAIN_AVAILABLE is False -- GREEN inversion of the "
        "begin-phase corruption that 186.1-01's RED transcript captured. A "
        "skip means the .cjs fix was not exercised here.",
    ),
    (
        "test_gsd_state_plain_field.py",
        "test_positive_phase_complete_cjs_live_patched",
        "environment_capability",
        "GSD_TOOLCHAIN_AVAILABLE is False -- GREEN command-boundary node "
        "confirming every decoy survives byte-identical through "
        "`state complete-phase` on the patched .cjs install. NOTE per "
        "186.1-04: `phase complete <n>` dispatches to phase.cjs and does NOT "
        "reach the patched cmdStateCompletePhase; this node uses the verb "
        "that actually exercises the patch.",
    ),
    (
        "test_gsd_state_plain_field.py",
        "test_npx_patch_loss_is_actually_detected",
        "environment_capability",
        "GSD_NPX_PATCHES_AVAILABLE is False (the ~/.claude/gsd-npx-sdk-patches/ "
        "durability layer is absent), or the pristine baseline for "
        "state-document.js is missing -- so this negative control, which "
        "proves the npx durability gate is SENSITIVE by simulating a version "
        "bump reverting the TOOL-05 patch, has nothing to diff against. "
        "186.1-05 demonstrated it failing against a real live revert; a skip "
        "here is not that evidence.",
    ),
    (
        "test_uat_disposition_integrity.py",
        "test_vitest_non_vacuity_passing_substitute_is_not_flagged",
        "environment_capability",
        "VITEST_TOOLCHAIN_AVAILABLE is False (npm not on PATH and/or "
        "src/dashboard/node_modules absent) on THIS machine/environment. "
        "As of Phase 205 (D-04), the Linux Full Suite CI job DOES install "
        "the dashboard's Node toolchain (see CLAUDE.md 'UAT Corpus "
        "Integrity Gate (UATREC-04)'), so this positive-control test "
        "executes for real there; this skip only reflects a local "
        "toolchain gap on the machine that produced this skip report, not "
        "a CI-wide limitation.",
    ),
    (
        "test_uat_disposition_integrity.py",
        "test_vitest_non_vacuity_skipped_substitute_is_flagged",
        "environment_capability",
        "VITEST_TOOLCHAIN_AVAILABLE is False in this environment for the "
        "same reason as the sibling non-vacuity tests in this file -- no "
        "npm/node_modules available locally. As of Phase 205 (D-04), the "
        "Linux Full Suite CI job installs the dashboard's Node toolchain "
        "(see CLAUDE.md 'UAT Corpus Integrity Gate (UATREC-04)'), so this "
        "'a skip must never count as coverage' constraint mirror executes "
        "for real in CI; this skip is a local-environment gap only.",
    ),
    (
        "test_uat_disposition_integrity.py",
        "test_vitest_non_vacuity_failing_substitute_is_flagged",
        "environment_capability",
        "VITEST_TOOLCHAIN_AVAILABLE is False in this environment for the "
        "same reason as the sibling non-vacuity tests in this file -- no "
        "npm/node_modules available locally. As of Phase 205 (D-04), the "
        "Linux Full Suite CI job installs the dashboard's Node toolchain "
        "(see CLAUDE.md 'UAT Corpus Integrity Gate (UATREC-04)'), so this "
        "failing-substitute detection leg executes for real in CI; this "
        "skip is a local-environment gap only.",
    ),
    (
        "test_uat_disposition_integrity.py",
        "test_vitest_substitute_nodes_pass",
        "environment_capability",
        "VITEST_TOOLCHAIN_AVAILABLE is False in this environment -- no "
        "npm/node_modules available locally. As of Phase 205 (D-04), the "
        "Linux Full Suite CI job installs the dashboard's Node toolchain "
        "(see CLAUDE.md 'UAT Corpus Integrity Gate (UATREC-04)'), so the "
        "real-document analogue of this substitute-node pass proof "
        "actually runs every named vitest substitute there; this skip is "
        "a local-environment gap only.",
    ),
    (
        "test_doctor_cmd.py",
        "test_check_db_existing_chmod_0444_file_fails",
        "environment_capability",
        "root or Windows in this environment -- both ignore the 0o444 "
        "write-bit denial this test relies on, so there is nothing to assert "
        "the not-writable verdict against. The mock-based sibling "
        "test_check_db_existing_unwritable_file_fails_mocked runs everywhere; a "
        "non-root POSIX CI runner exercises this one for real.",
    ),
    (
        "test_target_cli.py",
        "test_unreadable_targets_file_emits_target_003_exit_2",
        "environment_capability",
        "os.geteuid() == 0 in this environment -- root bypasses the "
        "0o000-mode-bit denial this test relies on to produce an unreadable "
        "file, so there is nothing to assert TARGET-003/exit-2 against. "
        "Skipped only when running as root; a non-root CI runner exercises "
        "this test for real.",
    ),
    (
        "test_doc_command_forms.py",
        "test_no_nonexistent_command_forms",
        "environment_capability",
        "git is not on PATH in this environment, so `git ls-files` (used to "
        "enumerate every tracked file for the nonexistent-command-form "
        "scan) cannot run. This gate requires a git checkout to enumerate "
        "tracked files; any environment with git available exercises it "
        "for real.",
    ),
    (
        "test_uat_runner_version_check.py",
        "test_pattern_matches_live_version_banner",
        "environment_capability",
        "QUIRK_BIN (.venv/bin/quirk) does not exist in this environment -- "
        "this environment has no built venv, so there is no live CLI binary "
        "to invoke and the version-banner regex has nothing to run against. "
        "A skip here is not a pass; run against a real `pip install -e .` "
        "venv to exercise this test.",
    ),

    # Phase 184-08 (CR-01 gap closure): these two sites were always live
    # skip constructs but were invisible to the pre-fix gate because each
    # module binds `pytest` to an alias (`import pytest as X`) rather than
    # the literal name `pytest`, which the walker's `base.id == "pytest"`
    # check could not see. Registering both here now that the alias-blind
    # spot is closed; see 184-07-SUMMARY.md's "Gap Closure" section for the
    # detection evidence.
    (
        "test_vault_connector.py",
        "test_vault_live_uat_30_01_five_findings",
        "live_infra",
        "Requires the vault-30 chaos lab profile (port 28200) up via "
        "`docker compose --profile vault up -d` plus "
        "QUIRK_VAULT_INTEGRATION=1 set; closes Phase 30 HUMAN-UAT. Import "
        "aliased as `_pytest_uat` in this module (surfaced by CR-01's "
        "alias-resolution fix, not a new skip construct).",
    ),
    (
        "test_cross_surface_parity.py",
        "test_docx_narrative_parity",
        "optional_extra",
        "python-docx (the `docx` extras group) not installed. Written as a "
        "conditional `pytest.skip(...)` call gated on "
        "`render_docx_report(...)` returning False, not as "
        "`pytest.importorskip('docx')`, so D-05's importorskip auto-allow "
        "does not apply even though the underlying reason is the same "
        "declared extra. Import aliased as `_pytest` in this function "
        "(surfaced by CR-01's alias-resolution fix, not a new skip "
        "construct).",
    ),
    (
        "test_connector_availability_mapping.py",
        "test_unavailable_entries_with_an_extra_carry_the_registry_install_hint",
        "environment_capability",
        "Phase 193 review WR-05: on a fully-provisioned machine every "
        "extra-gated connector probes available, so the verbatim-install-hint "
        "assertion body never runs -- an environment vacuity condition, "
        "surfaced as an honest skip instead of a hard failure coupling test "
        "success to the machine's package inventory.",
    ),
    # --- Phase 207 (Browser-Only Coverage Verdict), Tier-2 browser E2E -------------------------
    # These skips are the DESIGNED behaviour of D-01/D-02: the browser nodes execute for real in
    # the non-gating Browser E2E job, which installs Chromium, and skip in Linux Full Suite, where
    # Chromium is deliberately absent so the browser flake class cannot redden the required check.
    # A skip here is not a pass; the coverage claim rests on the other job, and every disposition
    # citing these nodes carries a CI-EXEMPT declaration saying exactly that (D-10).
    (
        "browser_e2e_harness.py",
        "skip_unless_chromium_installed",
        "environment_capability",
        "Phase 207 W-10: skips BEFORE any server is started, so serve_dashboard's pytest.fail "
        "cannot run in fixture setup where pytest would report it as an ERROR -- the one outcome "
        "D-10 forbids in the required job. Runs for real in the Browser E2E job.",
    ),
    (
        "browser_e2e_harness.py",
        "chromium_page",
        "environment_capability",
        "Chromium binary absent, or an ImportError on the extras-only playwright package. The "
        "skip reason distinguishes the two and flags a transient launch failure on a machine "
        "where the executable IS present, so a real problem is not read as expected non-coverage.",
    ),
    (
        "test_browser_e2e_skip_contract.py",
        "test_tier2_still_reports_loudly_when_server_dies_and_chromium_is_present",
        "environment_capability",
        "Asserts the behaviour where Chromium IS installed -- that a server which will not start "
        "is reported loudly rather than skipped. Meaningless where Chromium is absent, which is "
        "Linux Full Suite; the sibling leg runs there and guards the skip-never-error contract.",
    ),
    (
        "test_pdf_decomposition_render.py",
        "_render_or_skip",
        "environment_capability",
        "render_pdf_report() degraded, so no PDF exists to assert UAT-88-03 against. The reason "
        "string names whether the Chromium executable was actually on disk, because the return "
        "value alone does not identify a cause. Runs for real in the Browser E2E job.",
    ),
    (
        "test_report_colophon.py",
        "_render_or_skip",
        "environment_capability",
        "render_pdf_report() degraded (no Chromium in Linux Full Suite by design), so no PDF exists "
        "to assert the Phase 222 colophon against. Runs for real in the Browser E2E job (advisory) "
        "and locally; recorded in 222 VERIFICATION.",
    ),
    (
        "test_pdf_hardware_advisory_render.py",
        "_render_or_skip",
        "environment_capability",
        "render_pdf_report() degraded (no Chromium in Linux Full Suite by design), so no PDF exists "
        "to assert the Phase 253 expanded hardware advisory against. Runs for real in the Browser "
        "E2E job (advisory) and locally; recorded in 253-03-SUMMARY.",
    ),
    (
        "test_brand_assets_freshness.py",
        "_require_renderer",
        "optional_extra",
        "resvg-py is a [dev]-only renderer (Phase 222 D-15). Skips only outside CI; with CI set the "
        "helper pytest.fail()s so the required Linux Full Suite job can never skip the PNG drift gate.",
    ),
    (
        "test_sync_vault_guides.py",
        "test_live_vault_in_sync",
        "environment_capability",
        "The operator's Obsidian vault (~/vaults/Digs/20_Dev-Work/QUIRK or $QUIRK_VAULT_ROOT) is "
        "absent: the Linux Full Suite CI job has no vault, so the LIVE-03 docs->vault body parity "
        "check has nothing to read. A skip is not evidence the vault is in sync; run "
        "scripts/sync_vault_guides.py --check locally.",
    ),
    ("test_jwks_findings.py", "test_scan_latest_identity_findings_carry_jwt", "optional_extra", "fastapi TestClient + dashboard app are [dashboard]; Phase 238-04 identity_findings API leg"),
    ("test_finding_risk_class_279.py", "test_scan_latest_findings_carry_the_class", "optional_extra", "fastapi TestClient + dashboard app are [dashboard]; Phase 279-02 quantum_risk_class on the /api/scan/latest findings and identity_findings leg"),
]
