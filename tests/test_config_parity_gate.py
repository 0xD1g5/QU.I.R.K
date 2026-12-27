"""PARITY-13: every config key has one verified dashboard disposition.

Keys are enumerated at run time from the config dataclasses (D-17), so adding
a key with no entry in ``quirk.config_parity.CONFIG_KEY_DISPOSITIONS`` fails
here. There is no hand-written expected key count: the gate prints its own.
The self-tests mutate copies to prove each guard can fail.
"""
from __future__ import annotations

from dataclasses import dataclass

import pytest

from quirk import config_parity as cp
from quirk.config_parity import (
    CONFIG_KEY_DISPOSITIONS,
    Disposition,
    check_parity,
    count_by_kind,
    enumerate_config_keys,
    section_of,
)

EXPECTED_SECTIONS = {
    "assessment", "scan", "targets", "connectors", "output", "intelligence",
    "security", "report", "notifications", "siem", "ticketing", "console",
    "vertical", "remediation_aliases", "broker_credentials",
}  # fmt: skip


def _live_problems_without_docs() -> list[str]:
    """Problems excluding the docs leg (that is test_yaml_only_reasons_are_documented)."""
    return [p for p in check_parity() if "docs/configuration.md" not in p]


def test_enumeration_is_non_vacuous():
    keys = enumerate_config_keys()
    assert len(keys) >= 100, f"enumeration found only {len(keys)} keys"
    assert EXPECTED_SECTIONS <= {section_of(k) for k in keys}
    assert not [k for k in keys if any(p.startswith("_") for p in k.split("."))]


def test_enumeration_recurses_nested_dataclasses():
    keys = set(enumerate_config_keys())
    assert "scan.timeouts.tls_seconds" in keys
    assert "report.branding.client_name" in keys
    assert "scan.timeouts" not in keys
    assert "report.branding" not in keys


def test_shipped_registry_has_no_problems_and_prints_counts(capsys):
    keys = enumerate_config_keys()
    counts = count_by_kind()
    print(f"parity gate: {len(keys)} keys; dispositions {counts}")
    assert _live_problems_without_docs() == []
    out = capsys.readouterr().out
    assert "parity gate:" in out
    assert sum(counts.values()) == len(keys)


def test_every_key_has_exactly_one_known_kind():
    for key, d in CONFIG_KEY_DISPOSITIONS.items():
        assert d.kind in cp.KINDS, key


def test_planted_dataclass_field_is_named_as_undispositioned():
    @dataclass
    class Planted:
        zz_planted_field: int = 0

    keys = enumerate_config_keys(extra_sections=[("assessment", Planted)])
    assert "assessment.zz_planted_field" in keys
    problems = check_parity(keys=keys)
    assert any(
        "assessment.zz_planted_field" in p and "undispositioned" in p for p in problems
    ), problems


def test_stale_registry_entry_is_rejected():
    registry = dict(CONFIG_KEY_DISPOSITIONS)
    registry["assessment.no_such_key"] = Disposition("yaml-only", "x")
    problems = check_parity(registry=registry)
    assert any("assessment.no_such_key" in p and "stale" in p for p in problems)


def test_new_scan_label_on_missing_model_field_is_rejected():
    registry = dict(CONFIG_KEY_DISPOSITIONS)
    registry["targets.include_ips"] = Disposition(
        "new-scan", "ScanSubmitRequest.no_such_field"
    )
    problems = check_parity(registry=registry)
    assert any("targets.include_ips" in p and "no_such_field" in p for p in problems)


def test_new_scan_label_on_missing_model_is_rejected():
    registry = dict(CONFIG_KEY_DISPOSITIONS)
    registry["targets.include_ips"] = Disposition("new-scan", "NoSuchModel.include_ips")
    assert any("targets.include_ips" in p for p in check_parity(registry=registry))


def test_new_scan_credential_label_with_bad_name_is_rejected():
    registry = dict(CONFIG_KEY_DISPOSITIONS)
    registry["connectors.vault_token"] = Disposition(
        "new-scan", "ScanSubmitRequest.credentials:not_a_credential"
    )
    assert any("connectors.vault_token" in p for p in check_parity(registry=registry))


def test_overlay_label_on_hidden_toggle_is_rejected():
    registry = dict(CONFIG_KEY_DISPOSITIONS)
    registry["connectors.enable_nmap"] = Disposition("connector-overlay", "enable_toggle")
    problems = check_parity(registry=registry)
    assert any("connectors.enable_nmap" in p and "hidden" in p for p in problems)


def test_overlay_detail_label_not_in_detail_types_is_rejected():
    registry = dict(CONFIG_KEY_DISPOSITIONS)
    registry["connectors.enable_aws"] = Disposition(
        "connector-overlay", "_CONNECTOR_DETAIL_KEY_TYPES"
    )
    assert any("connectors.enable_aws" in p for p in check_parity(registry=registry))


def test_overlay_detail_key_missing_from_panel_is_rejected():
    problems = check_parity(panel_text="")
    assert any("ConnectorsPanel.tsx" in p for p in problems)


def test_admin_label_not_in_admin_keys_is_rejected():
    registry = dict(CONFIG_KEY_DISPOSITIONS)
    registry["security.allow_internal_targets"] = Disposition(
        "admin", "ADMIN_KEYS:security.no_such_admin_key"
    )
    problems = check_parity(registry=registry)
    assert any("security.allow_internal_targets" in p for p in problems)


def test_yaml_only_with_blank_reason_is_rejected():
    registry = dict(CONFIG_KEY_DISPOSITIONS)
    registry["vertical"] = Disposition("yaml-only", "   ")
    assert any("vertical" in p and "reason" in p for p in check_parity(registry=registry))


def test_yaml_only_reason_missing_from_docs_is_rejected():
    problems = check_parity(docs_text="nothing documented here")
    docs_problems = [p for p in problems if "docs/configuration.md" in p]
    yaml_keys = [k for k, d in CONFIG_KEY_DISPOSITIONS.items() if d.kind == "yaml-only"]
    assert len(docs_problems) == len(yaml_keys)


def test_yaml_only_reason_must_match_server_settings_source():
    registry = dict(CONFIG_KEY_DISPOSITIONS)
    registry["security.api_token"] = Disposition("yaml-only", "a different reason")
    assert any(
        "security.api_token" in p and "YAML_ONLY_REASONS" in p
        for p in check_parity(registry=registry)
    )


def test_yaml_only_reasons_are_documented():
    """D-20: every yaml-only key and its exact reason appear in docs/configuration.md."""
    text = cp.CONFIGURATION_DOC.read_text(encoding="utf-8")
    missing = [
        k
        for k, d in CONFIG_KEY_DISPOSITIONS.items()
        if d.kind == "yaml-only" and (k not in text or d.target not in text)
    ]
    assert missing == []
    assert check_parity() == []


def _notify_internal_channels() -> set[str]:
    import dataclasses
    import typing

    from quirk.notify.config import NotifyCfg

    out = set()
    for name, hint in typing.get_type_hints(NotifyCfg).items():
        for arg in typing.get_args(hint):
            if dataclasses.is_dataclass(arg) and any(
                f.name == "allow_internal" for f in dataclasses.fields(arg)
            ):
                out.add(name)
    return out


def test_notify_allow_internal_keys_enumerated_and_yaml_only():
    from quirk.util.server_settings import YAML_ONLY_REASONS

    keys = set(enumerate_config_keys())
    for ch in ("email", "webhook", "slack"):
        k = f"notifications.{ch}.allow_internal"
        assert k in keys
        assert CONFIG_KEY_DISPOSITIONS[k].kind == "yaml-only"
        assert CONFIG_KEY_DISPOSITIONS[k].target == YAML_ONLY_REASONS[k]


def test_notify_allow_internal_enumerator_follows_dataclasses():
    got = {
        k.split(".")[1]
        for k in cp._notify_internal_keys()
    }
    assert got == _notify_internal_channels()
    assert got  # derived, non-empty
