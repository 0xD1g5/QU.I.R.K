"""Phase 258 Plan 06 (CAL-05 CLI half, D-09; CAL-01 D-01) — the CLI technical
report renders the remediation burndown, or the closure refusal instead of it,
and the scan-time report scores with the calibration run_scan records.

Before 258, ``write_reports`` derived ``_closure_refusal`` / ``_burndown`` only
after ``build_tech_markdown`` had already run, and never passed them to it, so
``technical-findings-*.md`` carried neither the burndown table nor the refusal
sentence even though HTML/DOCX/PDF (which read ``exec_content``) did. D-09
moves the derivation above the markdown build; ``exec_content`` reuses the same
two objects (Phase 181: one derivation, never two).

D-01: writer.py and executive.py score with ``calibration_from_cfg(cfg)``, the
exact (profile, overrides) run_scan records in ``scan_calibration``.

All tests use a scratch SQLite DB and output dir under ``tmp_path``.
"""
from __future__ import annotations

import glob
import json
import os
from unittest.mock import patch

from tests.test_burndown_writer_load import (
    CURRENT_SCAN_RUN_ID,
    _e2e_cfg,
    _e2e_endpoint,
    _run_write_reports,
    _seed_burndown_db,
)

REFUSAL_SENTENCE = "Closure not computed: scan scope differs from the prior scan."
TABLE_HEADER = "| Bucket | Deadline | Standard | Open | Closed | Not Observed | Resurfaced |"

# Real calibration_overrides weight keys (the 258-04 harness C1 input).
OVERRIDES = {"agility_rsa_only_penalty": 20.0, "identity_expiring_ratio": 20.0}


def _tech_md(outdir) -> str:
    paths = glob.glob(os.path.join(str(outdir), "technical-findings-*.md"))
    assert len(paths) == 1, paths
    with open(paths[0], encoding="utf-8") as fh:
        return fh.read()


def _intelligence(outdir) -> dict:
    paths = glob.glob(os.path.join(str(outdir), "intelligence-*.json"))
    assert len(paths) == 1, paths
    with open(paths[0], encoding="utf-8") as fh:
        return json.load(fh)


def _spy_write(cfg, endpoints, closure_counters):
    """Run write_reports (stubbed scoring) and capture what build_tech_markdown
    received and the exec_content the writer built."""
    from quirk.reports import content_model as _cm
    from quirk.reports import technical as _tech

    captured = {}
    real_bec = _cm.build_exec_content
    real_btm = _tech.build_tech_markdown

    def _bec(*a, **kw):
        captured["exec_content"] = real_bec(*a, **kw)
        return captured["exec_content"]

    def _btm(*a, **kw):
        captured["tech_kwargs"] = kw
        return real_btm(*a, **kw)

    with (
        patch("quirk.reports.writer.build_exec_content", side_effect=_bec),
        patch("quirk.reports.writer.build_tech_markdown", side_effect=_btm),
    ):
        _run_write_reports(cfg, endpoints, closure_counters=closure_counters)
    return captured


class TestCliBurndownOrRefusal:
    def test_comparable_scan_renders_burndown_table(self, tmp_path):
        db_path = str(tmp_path / "quirk.db")
        _seed_burndown_db(db_path)
        cfg = _e2e_cfg(tmp_path, db_path)
        _spy_write(cfg, [_e2e_endpoint(CURRENT_SCAN_RUN_ID)], {})

        md = _tech_md(tmp_path)
        assert "## Remediation Burndown" in md
        assert TABLE_HEADER in md
        # The seeded fingerprint is a weak-tls-cipher open item: a bucket row.
        assert any(
            line.startswith("| key_establishment |")
            or line.startswith("| digital_signature |")
            or line.startswith("| unmapped |")
            for line in md.splitlines()
        ), md
        assert "Closure not computed" not in md

    def test_refused_scan_renders_refusal_and_no_table(self, tmp_path):
        db_path = str(tmp_path / "quirk.db")
        _seed_burndown_db(db_path)
        cfg = _e2e_cfg(tmp_path, db_path)
        _spy_write(
            cfg, [_e2e_endpoint(CURRENT_SCAN_RUN_ID)], {"refused_scope_mismatch": 1}
        )

        md = _tech_md(tmp_path)
        assert "## Remediation Burndown" in md
        assert REFUSAL_SENTENCE in md
        assert TABLE_HEADER not in md
        assert "| Bucket |" not in md

    def test_exec_content_reuses_the_objects_the_markdown_rendered(self, tmp_path):
        for counters in ({}, {"refused_scope_mismatch": 1}):
            outdir = tmp_path / ("refused" if counters else "comparable")
            outdir.mkdir()
            db_path = str(outdir / "quirk.db")
            _seed_burndown_db(db_path)
            cfg = _e2e_cfg(outdir, db_path)
            captured = _spy_write(cfg, [_e2e_endpoint(CURRENT_SCAN_RUN_ID)], counters)

            kw = captured["tech_kwargs"]
            ec = captured["exec_content"]
            assert "burndown" in kw and "closure_refusal" in kw
            # Same objects, not equal copies: one derivation (Phase 181 rule).
            assert ec.burndown is kw["burndown"]
            assert ec.closure_refusal is kw["closure_refusal"]
            if counters:
                assert kw["closure_refusal"]["statement"] == REFUSAL_SENTENCE
                assert kw["burndown"] == {}
            else:
                assert kw["closure_refusal"] == {}
                assert kw["burndown"]


class TestReportScoresWithRecordedCalibration:
    def _cfg(self, tmp_path):
        db_path = str(tmp_path / "quirk.db")
        _seed_burndown_db(db_path)
        cfg = _e2e_cfg(tmp_path, db_path)
        cfg.intelligence.profile = "strict"
        cfg.intelligence.calibration_overrides = dict(OVERRIDES)
        return cfg

    def test_intelligence_score_uses_profile_and_overrides(self, tmp_path):
        from quirk.intelligence.evidence import build_evidence_summary
        from quirk.intelligence.scoring import compute_readiness_score
        from quirk.reports.writer import write_reports

        cfg = self._cfg(tmp_path)
        endpoints = [_e2e_endpoint(CURRENT_SCAN_RUN_ID)]
        write_reports(cfg, endpoints, [], closure_counters={})

        evidence = build_evidence_summary(endpoints, [])
        expected = compute_readiness_score(evidence, profile="strict", weights=OVERRIDES)
        without = compute_readiness_score(evidence, profile="strict", weights=None)
        # Non-vacuous: the overrides move this estate's score.
        assert expected["score"] != without["score"]

        intel = _intelligence(tmp_path)
        assert intel["score"]["total"] == expected["score"]
        assert intel["calibration"] == {"profile": "strict", "overrides_applied": True}

    def test_every_writer_and_executive_score_call_gets_calibration_from_cfg(
        self, tmp_path
    ):
        from quirk.intelligence.calibration import calibration_from_cfg
        from quirk.intelligence import scoring as _scoring
        from quirk.intelligence import score_lift as _lift
        from quirk.reports.writer import write_reports

        cfg = self._cfg(tmp_path)
        # A non-canonical profile spelling: calibration_from_cfg normalises it,
        # a raw cfg read would not.
        cfg.intelligence.profile = " Strict "
        want = calibration_from_cfg(cfg)
        assert want == ("strict", OVERRIDES)

        calls = []

        def _wrap(name, real):
            def _f(*a, **kw):
                calls.append((name, kw.get("profile"), kw.get("weights")))
                return real(*a, **kw)
            return _f

        with (
            patch("quirk.reports.writer.compute_readiness_score",
                  side_effect=_wrap("writer.score", _scoring.compute_readiness_score)),
            patch("quirk.reports.executive.compute_readiness_score",
                  side_effect=_wrap("exec.score", _scoring.compute_readiness_score)),
            patch("quirk.reports.writer.compute_item_lifts",
                  side_effect=_wrap("writer.lifts", _lift.compute_item_lifts)),
            patch("quirk.reports.writer.compute_projected_score",
                  side_effect=_wrap("writer.projected", _lift.compute_projected_score)),
        ):
            write_reports(cfg, [_e2e_endpoint(CURRENT_SCAN_RUN_ID)], [], closure_counters={})

        names = {c[0] for c in calls}
        assert {"writer.score", "writer.lifts", "writer.projected"} <= names, calls
        for name, profile, weights in calls:
            assert (profile, weights) == want, (name, profile, weights)
