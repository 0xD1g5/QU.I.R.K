"""Tests for quirk.validate — artifact validation."""
import json
import time
from pathlib import Path

import pytest

from quirk.validate import validate_run, _latest_intelligence


STAMP = "20260401-120000"


def _create_intelligence_json(path: Path) -> None:
    """Create a minimal valid intelligence JSON."""
    data = {
        "intelligence_version": "4.0.0",
        "assessment": {"name": "Test"},
        "evidence_summary": {},
        "score": {
            "total": 75,
            "subscores": {},
            "drivers": ["driver1"],
        },
        "confidence": {
            "confidence": 80,
            "confidence_factors": [],
        },
        "roadmap": [],
        "calibration": {
            "profile": "balanced",
            "resolved": {},
        },
    }
    path.write_text(json.dumps(data), encoding="utf-8")


def _create_all_artifacts(output_dir: Path, stamp: str = STAMP) -> None:
    """Create all artifacts that writer.py produces."""
    output_dir.mkdir(parents=True, exist_ok=True)
    _create_intelligence_json(output_dir / f"intelligence-{stamp}.json")
    (output_dir / f"findings-{stamp}.json").write_text("[]")
    (output_dir / f"executive-summary-{stamp}.md").write_text("# Exec")
    (output_dir / f"technical-findings-{stamp}.md").write_text("# Tech")
    (output_dir / f"scorecard-{stamp}.md").write_text("# Score")
    (output_dir / f"roadmap-{stamp}.md").write_text("# Roadmap")
    (output_dir / f"run-stats-{stamp}.json").write_text("{}")
    (output_dir / f"cbom-{stamp}.cdx.json").write_text("{}")
    (output_dir / f"cbom-{stamp}.cdx.xml").write_text("<bom/>")


def test_validate_run_passes_on_complete_output(tmp_path):
    _create_all_artifacts(tmp_path)
    result = validate_run(tmp_path)
    assert result.ok is True, f"Expected pass, got errors: {result.errors}"
    assert result.errors == []


def test_validate_run_fails_on_missing_findings(tmp_path):
    _create_all_artifacts(tmp_path)
    (tmp_path / f"findings-{STAMP}.json").unlink()
    result = validate_run(tmp_path)
    assert result.ok is False
    assert any("findings-" in e for e in result.errors)


def test_validate_run_fails_on_missing_intelligence(tmp_path):
    result = validate_run(tmp_path)
    assert result.ok is False
    assert any("intelligence" in e.lower() for e in result.errors)


def test_latest_intelligence_uses_mtime(tmp_path):
    # Create two files with slightly different stamps and mtime
    older = tmp_path / "intelligence-20260401-120000.json"
    newer = tmp_path / "intelligence-20260401-120001.json"
    _create_intelligence_json(older)
    time.sleep(0.05)  # ensure mtime differs
    _create_intelligence_json(newer)
    result = _latest_intelligence(tmp_path)
    assert result is not None
    assert result.name == "intelligence-20260401-120001.json"


# ---------------------------------------------------------------------------
# Phase 258 Plan 06 (CAL-06, D-11): quirk.validate accepts the writer's own
# output. Since Phase 201 the writer emits intelligence.roadmap as
# build_phased_roadmap()'s dict ({"roadmap_version", "item_count",
# "phase_counts", "items": [...]}), but the validator still demanded a list, so
# `python -m quirk.validate` failed on every fresh scan. The validator now
# accepts that dict (requiring a list `items`) and still the legacy list. The
# end-to-end tests validate every intelligence-*.json a fresh scan writes.
# ---------------------------------------------------------------------------

from quirk.validate import _validate_intelligence  # noqa: E402


def _intel_with_roadmap(roadmap):
    data = {
        "intelligence_version": "5.32.0",
        "assessment": {"name": "Test"},
        "evidence_summary": {},
        "score": {"total": 75, "subscores": {}, "drivers": []},
        "confidence": {"confidence": 80, "confidence_factors": {}},
        "roadmap": roadmap,
        "calibration": {"profile": "balanced", "overrides_applied": False},
    }
    return data


def _errors_for(roadmap):
    errors, warnings = [], []
    _validate_intelligence(_intel_with_roadmap(roadmap), errors, warnings)
    return errors


def test_roadmap_dict_the_writer_emits_is_accepted():
    roadmap = {
        "roadmap_version": "1",
        "item_count": 0,
        "phase_counts": {"NOW": 0, "NEXT": 0, "LATER": 0},
        "items": [],
    }
    assert _errors_for(roadmap) == []


def test_roadmap_dict_with_only_items_is_accepted():
    assert _errors_for({"items": [{"title": "x"}]}) == []


def test_legacy_roadmap_list_is_still_accepted():
    assert _errors_for([]) == []
    assert _errors_for([{"title": "x"}]) == []


@pytest.mark.parametrize("roadmap", [{"items": "x"}, {"items": None}, {}])
def test_roadmap_dict_without_a_list_items_names_the_field(roadmap):
    errors = _errors_for(roadmap)
    assert any("intelligence.roadmap.items" in e for e in errors), errors


@pytest.mark.parametrize("roadmap", ["x", 3, None])
def test_roadmap_neither_list_nor_dict_is_an_error(roadmap):
    errors = _errors_for(roadmap)
    assert any("intelligence.roadmap" in e for e in errors), errors


def _assert_every_intelligence_file_validates(output_dir: Path):
    result = validate_run(output_dir)
    assert result.errors == [], result.errors
    assert result.ok is True
    intel_files = sorted(output_dir.glob("intelligence-*.json"))
    assert intel_files, "the writer wrote no intelligence-*.json"
    for path in intel_files:
        intel = json.loads(path.read_text(encoding="utf-8"))
        # Non-vacuous: this is the writer's dict shape, with items.
        assert isinstance(intel["roadmap"], dict)
        assert isinstance(intel["roadmap"]["items"], list)
        errors, warnings = [], []
        _validate_intelligence(intel, errors, warnings)
        assert errors == [], (path.name, errors)


def test_write_reports_output_validates_with_zero_errors(tmp_path):
    """write_reports (real evidence, scoring, roadmap) on fixture endpoints
    persisted in a scratch DB, into a tmp output dir."""
    from types import SimpleNamespace

    from quirk.db import get_session, init_db
    from quirk.models import CryptoEndpoint
    from quirk.reports.writer import write_reports

    scan_run_id = "2026-12-08T00:00:00+00:00"
    db_path = str(tmp_path / "quirk.db")
    out = tmp_path / "out"
    init_db(db_path)

    def _ep(host):
        return CryptoEndpoint(
            host=host, port=443, protocol="TLS", tls_version="TLSv1.2",
            cipher_suite="TLS_ECDHE_RSA_WITH_AES_256_GCM_SHA384",
            cert_pubkey_alg="RSA", cert_pubkey_size=2048,
            cert_sig_alg="sha256WithRSAEncryption",
            cert_subject=f"CN={host}", cert_issuer="CN=Example CA",
            scan_run_id=scan_run_id,
        )

    with get_session(db_path) as s:
        s.add_all([_ep("a.example.com"), _ep("b.example.com")])
        s.commit()

    cfg = SimpleNamespace(
        output=SimpleNamespace(directory=str(out), db_path=db_path),
        assessment=SimpleNamespace(
            name="Validate Fixture", report_owner="Tester",
            data_classification="Internal", timezone="UTC",
        ),
        intelligence=SimpleNamespace(profile="balanced", calibration_overrides=None),
    )
    write_reports(
        cfg, [_ep("a.example.com"), _ep("b.example.com")], [],
        run_stats={"started_utc": scan_run_id}, closure_counters={},
    )
    _assert_every_intelligence_file_validates(out)


@pytest.mark.slow
def test_fresh_fixture_scan_output_validates_with_zero_errors(tmp_path, monkeypatch):
    """A real in-process run_scan.main() against a loopback TLS stub (scratch
    DB and output dir via the shared hermetic harness), twice, then
    quirk.validate over the output and every intelligence file it wrote."""
    from tests import connector_coverage_harness as h

    h.scrub_cloud_env(monkeypatch)
    with h.tls_stub(tmp_path) as port:
        cfg_path = h.build_config(tmp_path, {
            "targets": {"include_ips": ["127.0.0.1"], "fqdns": [], "cidrs": [], "exclude_ips": []},
            "scan": {"ports_tls": [port], "timeout_seconds": 3},
            "security": {"allow_internal_targets": True},
        })
        db_path = str(tmp_path / "quirk.db")
        h.run_scan_in_process(cfg_path, db_path)
        time.sleep(1.1)  # distinct second-resolution stamp for the second run
        h.run_scan_in_process(cfg_path, db_path)

    out = tmp_path / "out"
    assert len(list(out.glob("intelligence-*.json"))) == 2
    _assert_every_intelligence_file_validates(out)
